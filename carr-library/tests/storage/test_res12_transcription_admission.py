"""Synthetic recovery boundaries for managed transcription snapshots (no model/runtime)."""
from contextlib import contextmanager
import os
from pathlib import Path

import pytest
from carr_library import transcription_backup as backup
from carr_library.audio.jobs import project_lock


def _job(root, token='a'):
    job = root / backup.DIRECTORY / (token * 32)
    (job / 'logs').mkdir(parents=True)
    return job


@pytest.mark.parametrize('value', [10**400, -(10**400), float('inf'), float('nan'), -1, True, '0'])
def test_invalid_time_is_domain_error(value):
    with pytest.raises(ValueError, match='finite nonnegative time'):
        backup._finite(value, 'segment start')


@pytest.mark.parametrize('value', [0, 1, 0.125])
def test_finite_time_retained(value):
    assert backup._finite(value, 'segment start') == value


def test_cancelled_jobs_skip_filesystem(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail('A cancelled operation accessed the namespace')
    monkeypatch.setattr(backup, 'optional_present', forbidden)
    with pytest.raises(InterruptedError):
        backup._jobs(tmp_path, cancelled=lambda: True)


def test_cancel_after_missing_namespace(tmp_path, monkeypatch):
    stopped = False
    def absent(path):
        nonlocal stopped
        stopped = True
        return False
    monkeypatch.setattr(backup, 'optional_present', absent)
    with pytest.raises(InterruptedError):
        backup._jobs(tmp_path, cancelled=lambda: stopped)


def test_empty_walk_honors_cancel(tmp_path):
    job = tmp_path / 'empty'
    job.mkdir()
    with pytest.raises(InterruptedError):
        backup._walk(job, cancelled=lambda: True)


def test_cancel_after_final_directory_read(tmp_path, monkeypatch):
    job = tmp_path / 'empty'
    job.mkdir()
    original = backup._plain
    stopped = False
    def observed(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(backup, '_plain', observed)
    with pytest.raises(InterruptedError):
        backup._walk(job, cancelled=lambda: stopped)


def test_cancel_after_empty_inventory(tmp_path, monkeypatch):
    _job(tmp_path)
    stopped = False
    def inventory(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return {}, {}, {}
    monkeypatch.setattr(backup, '_inventory', inventory)
    with pytest.raises(InterruptedError):
        backup.state_paths(tmp_path, cancelled=lambda: stopped)


def test_guard_cancelled_before_creating_lock(tmp_path):
    job = _job(tmp_path)
    with pytest.raises(InterruptedError):
        with backup.snapshot_guard(tmp_path, cancelled=lambda: True):
            pytest.fail('cancelled guard handed off')
    assert not (job.parent / '.render.lock').exists()
    assert not (job / 'logs' / '.worker-v5.lock').exists()


def test_guard_cancel_after_native_worker_lock(tmp_path, monkeypatch):
    first, second = _job(tmp_path, 'a'), _job(tmp_path, 'b')
    stopped, locks = False, []
    @contextmanager
    def observed(root, *, lock_name='.render.lock'):
        nonlocal stopped
        with project_lock(root, lock_name=lock_name) as path:
            locks.append(Path(root))
            if lock_name == '.worker-v5.lock':
                stopped = True
            yield path
    monkeypatch.setattr(backup, 'project_lock', observed)
    with pytest.raises(InterruptedError):
        with backup.snapshot_guard(tmp_path, cancelled=lambda: stopped):
            pytest.fail('cancelled guard handed off')
    assert locks == [first.parent, first / 'logs']
    # Native locks must actually have been released, including the namespace.
    with project_lock(first.parent), project_lock(first / 'logs', lock_name='.worker-v5.lock'), project_lock(second / 'logs', lock_name='.worker-v5.lock'):
        pass


def test_normal_guard_holds_and_releases_native_locks(tmp_path):
    job = _job(tmp_path)
    with backup.snapshot_guard(tmp_path):
        with pytest.raises(RuntimeError):
            with project_lock(job.parent):
                pytest.fail('namespace was not locked')
        with pytest.raises(RuntimeError):
            with project_lock(job / 'logs', lock_name='.worker-v5.lock'):
                pytest.fail('worker was not locked')
    with project_lock(job.parent), project_lock(job / 'logs', lock_name='.worker-v5.lock'):
        pass


def _link_fixture(root, monkeypatch, *, mismatch=False, stop=None):
    job = _job(root)
    prefix = 'results/verified-v43/' + 'a' * 24
    stage = '.transactions/staging-' + 'b' * 32 + '/000001.part'
    target = 'result.txt'
    source = job / prefix / stage
    source.parent.mkdir(parents=True)
    source.write_bytes('Синтетичний текст'.encode('utf-8'))
    final = job / prefix / target
    try:
        os.link(source, final)
    except OSError as exc:
        pytest.skip(f'Native hard links unavailable: {exc}')
    st = source.stat()
    identity = [st.st_dev, st.st_ino, st.st_size + int(mismatch), st.st_mtime_ns]
    files = {prefix + '/' + stage: (source, st), prefix + '/' + target: (final, final.stat())}
    intents = {prefix + '/.transactions/' + 'b'*32 + '.json': {'entries': [{'stage': stage, 'path': target, 'identity': identity}]}}
    def inventory(*args, **kwargs):
        if stop is not None:
            stop[0] = True
        return {}, files, intents
    monkeypatch.setattr(backup, '_inventory', inventory)
    return job, source, final


def test_real_crash_link_pair(tmp_path, monkeypatch):
    job, source, final = _link_fixture(tmp_path, monkeypatch)
    expected = frozenset(p.relative_to(tmp_path).as_posix() for p in (source, final))
    assert backup.internal_link_pairs(tmp_path) == {expected}
    assert source.read_bytes() == final.read_bytes()


def test_real_crash_link_pair_mismatched_identity(tmp_path, monkeypatch):
    _link_fixture(tmp_path, monkeypatch, mismatch=True)
    with pytest.raises(ValueError, match='captured intent'):
        backup.internal_link_pairs(tmp_path)


def test_cancel_before_crash_link_pair_admission(tmp_path, monkeypatch):
    stop = [False]
    _, source, final = _link_fixture(tmp_path, monkeypatch, stop=stop)
    with pytest.raises(InterruptedError):
        backup.internal_link_pairs(tmp_path, cancelled=lambda: stop[0])
    assert source.read_bytes() == final.read_bytes()
    assert source.stat().st_nlink == 2


def test_cancel_after_empty_link_inventory(tmp_path, monkeypatch):
    _job(tmp_path)
    stopped = False
    def inventory(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return {}, {}, {}
    monkeypatch.setattr(backup, '_inventory', inventory)
    with pytest.raises(InterruptedError):
        backup.internal_link_pairs(tmp_path, cancelled=lambda: stopped)


def test_library_alias_admission_passes_cancellation(tmp_path, monkeypatch):
    from carr_library import library_backup
    _, source, final = _link_fixture(tmp_path, monkeypatch)
    names = [p.relative_to(tmp_path).as_posix() for p in (source, final)]
    inventory = {name: backup._stamp(p.stat()) for name, p in zip(names, (source, final))}
    received = []
    stopped = False
    class Adapter:
        is_state_path = staticmethod(backup.is_state_path)

        @staticmethod
        def internal_link_pairs(root, *, cancelled=lambda: False):
            nonlocal stopped
            received.append(cancelled)
            stopped = True
            return backup.internal_link_pairs(root, cancelled=cancelled)
    monkeypatch.setattr(library_backup, '_transcription_adapter', lambda: Adapter())
    cancel = lambda: stopped
    with pytest.raises(InterruptedError):
        library_backup._check_internal_links(tmp_path, inventory, cancelled=cancel)
    assert received == [cancel]


def test_library_alias_admission_preserves_valid_pair(tmp_path, monkeypatch):
    from carr_library import library_backup
    _, source, final = _link_fixture(tmp_path, monkeypatch)
    inventory = {p.relative_to(tmp_path).as_posix(): backup._stamp(p.stat()) for p in (source, final)}
    monkeypatch.setattr(library_backup, '_transcription_adapter', lambda: backup)
    library_backup._check_internal_links(tmp_path, inventory)
    assert source.stat().st_nlink == 2


def test_native_walk_preserves_declared_link_geometry(tmp_path, monkeypatch):
    job, source, final = _link_fixture(tmp_path, monkeypatch)
    files = backup._walk(job, cancelled=lambda: False)
    assert set(files) == {source.relative_to(job).as_posix(), final.relative_to(job).as_posix()}
    assert all(info.st_nlink == 2 for _, info in files.values())

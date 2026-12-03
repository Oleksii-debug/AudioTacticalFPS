"""Media backup inventory, bounded re-admission and cooperative Stop."""
from contextlib import contextmanager, ExitStack
from pathlib import Path

import pytest

from carr_library.audio import media_backup as backup


JOB = 'a' * 32


def namespace(root):
    path = root / backup.DIRECTORY
    path.mkdir()
    return path


def put(path, data=b'{}'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.mark.parametrize('present', [False, True])
def test_inventory_cancelled_before_root_lookup(tmp_path, monkeypatch, present):
    if present:
        namespace(tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail('root lookup after Stop')
    monkeypatch.setattr(backup, 'local_path', forbidden)
    with pytest.raises(InterruptedError):
        backup.state_paths(tmp_path, cancelled=lambda: True)


def test_cancelled_when_optional_namespace_disappears(tmp_path, monkeypatch):
    stop = False
    def absent(path):
        nonlocal stop
        stop = True
        return False
    monkeypatch.setattr(backup, 'optional_present', absent)
    with pytest.raises(InterruptedError):
        backup.state_paths(tmp_path, cancelled=lambda: stop)


def test_absent_guard_honors_stop_during_lookup(tmp_path, monkeypatch):
    stop = False
    def absent(path):
        nonlocal stop
        stop = True
        return False
    monkeypatch.setattr(backup, 'optional_present', absent)
    with pytest.raises(InterruptedError):
        with backup.snapshot_guard(tmp_path, cancelled=lambda: stop):
            pytest.fail('guard admitted after Stop')


@pytest.mark.parametrize('stop_at', ['.state.lock', '.render.lock', '.control.lock'])
def test_stop_after_native_lock_acquire_unwinds_all(tmp_path, monkeypatch, stop_at):
    directory = namespace(tmp_path)
    job = directory / JOB
    if stop_at != '.state.lock':
        job.mkdir()
    stop = False
    native = backup.project_lock
    entered = []
    @contextmanager
    def observed(root, *, lock_name='.render.lock'):
        nonlocal stop
        with native(root, lock_name=lock_name) as path:
            entered.append(lock_name)
            if lock_name == stop_at:
                stop = True
            yield path
    monkeypatch.setattr(backup, 'project_lock', observed)
    with pytest.raises(InterruptedError):
        with backup.snapshot_guard(tmp_path, cancelled=lambda: stop):
            pytest.fail('guard admitted after Stop')
    assert entered[-1] == stop_at
    with ExitStack() as held:
        held.enter_context(native(directory, lock_name='.state.lock'))
        if job.exists():
            held.enter_context(native(job))
            held.enter_context(native(job, lock_name='.control.lock'))


@pytest.mark.parametrize('limit, names, message', [
    ('MAX_FILES', ['.checkpoint-aaaaaaaa', '.checkpoint-bbbbbbbb', '.checkpoint-cccccccc'], 'entry allowance'),
    ('MAX_JOBS', ['a'*32, 'b'*32, 'c'*32], 'job count'),
])
def test_validation_rechecks_namespace_budget(tmp_path, monkeypatch, limit, names, message):
    directory = namespace(tmp_path)
    original = backup.state_paths
    monkeypatch.setattr(backup, limit, 2)
    def inventory(root, **kwargs):
        admitted = original(root, **kwargs)
        for name in names:
            if name.startswith('.'):
                put(directory / name)
            else:
                (directory / name).mkdir()
        return admitted
    monkeypatch.setattr(backup, 'state_paths', inventory)
    def forbidden(*args, **kwargs):
        pytest.fail('producer called before namespace budget was enforced')
    monkeypatch.setattr(backup, 'read_definition', forbidden)
    with pytest.raises(ValueError, match=message):
        backup.validate_state_tree(None, tmp_path)


@pytest.mark.parametrize('phase', ['definition', 'state-read', 'state-validate', 'results', 'control-read'])
def test_validation_stops_before_next_producer_phase(tmp_path, monkeypatch, phase):
    directory = namespace(tmp_path)
    job = directory / JOB
    for name in ('definition.json', 'job.json', 'control.json'):
        put(job / name)
    stop = False
    calls = []
    def observe(label, answer):
        nonlocal stop
        assert not stop, f'{label} invoked after Stop'
        calls.append(label)
        if label == phase:
            stop = True
        return answer
    monkeypatch.setattr(backup, 'read_definition', lambda path: observe('definition', {'inputs': []}))
    monkeypatch.setattr(backup, 'read_json', lambda path, **kw: observe(
        'control-read' if path.name == 'control.json' else 'state-read', {}))
    monkeypatch.setattr(backup, 'validate_job', lambda *args: observe('state-validate', {'completed': 0, 'status': 'prepared', 'total': 0}))
    monkeypatch.setattr(backup, 'verified_results', lambda *args, **kw: observe('results', ()))
    monkeypatch.setattr(backup, 'validate_control', lambda *args: observe('control-validate', None))
    with pytest.raises(InterruptedError):
        backup.validate_state_tree(None, tmp_path, cancelled=lambda: stop)
    assert calls[-1] == phase


def test_presets_stop_before_validation(tmp_path, monkeypatch):
    put(namespace(tmp_path) / 'presets.json')
    stop = False
    def read(*args, **kwargs):
        nonlocal stop
        stop = True
        return {}
    def forbidden(*args, **kwargs):
        pytest.fail('preset validation after Stop')
    monkeypatch.setattr(backup, 'read_json', read)
    monkeypatch.setattr(backup, 'validate_presets', forbidden)
    with pytest.raises(InterruptedError):
        backup.validate_state_tree(None, tmp_path, cancelled=lambda: stop)


def test_inventory_retains_only_typed_paths(tmp_path):
    directory = namespace(tmp_path)
    job = directory / JOB
    files = [put(directory / 'presets.json'), put(job / 'definition.json'), put(job / 'job.json'),
             put(job / 'inputs' / '000000.media', b'original'),
             put(job / 'results' / '000000' / 'receipt.json'),
             put(job / 'results' / '000000' / '000000-example.wav', b'output')]
    put(directory / '.prepare-aaaaaaaa' / 'partial')
    put(job / '.work-bbbbbbbb' / 'partial')
    put(job / '.checkpoint-cccccccc')
    with backup.snapshot_guard(tmp_path):
        assert backup.state_paths(tmp_path) == tuple(sorted(files))
    assert all(path.exists() for path in files)


def test_empty_namespace_is_valid_when_not_cancelled(tmp_path):
    assert backup.state_paths(tmp_path) == ()
    with backup.snapshot_guard(tmp_path):
        backup.validate_state_tree(None, tmp_path)


def test_initial_inventory_budget_remains_enforced(tmp_path, monkeypatch):
    directory = namespace(tmp_path)
    for i in range(3):
        put(directory / ('.checkpoint-' + str(i)*8))
    monkeypatch.setattr(backup, 'MAX_FILES', 2)
    with pytest.raises(ValueError, match='entry allowance'):
        backup.state_paths(tmp_path)

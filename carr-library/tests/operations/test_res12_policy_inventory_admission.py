"""Portable policy: final Stop callbacks cannot approve an obsolete inventory."""
from contextlib import contextmanager
import json
import os
from types import SimpleNamespace

import pytest
from carr_library.operations import policy_backup as policy
from carr_library.operations.models import ResourceLimits, ResourceStateError


def payload(slots=2):
    return json.dumps({'schema': 'carr-resource-policy/1',
                       'limits': ResourceLimits(cpu_slots=slots).to_dict()}).encode()


def write_policy(root, slots=2):
    path = root / policy.FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload(slots))
    return path


def replace_policy(path):
    stage = path.with_name('.pending-replacement')
    stage.write_bytes(payload(3))
    os.replace(stage, path)


@pytest.mark.parametrize('initial', ['missing-directory', 'empty-directory', 'existing-policy'])
def test_last_inventory_probe_cannot_hide_a_new_or_replaced_policy(tmp_path, monkeypatch, initial):
    path = tmp_path / policy.FILENAME
    ready = False
    if initial == 'missing-directory':
        lookup = policy.optional_present
        def observe(directory):
            nonlocal ready
            result = lookup(directory)
            if directory == path.parent:
                ready = True
            return result
        monkeypatch.setattr(policy, 'optional_present', observe)
    else:
        path.parent.mkdir(parents=True)
        if initial == 'existing-policy':
            path.write_bytes(payload())
        scandir = policy.os.scandir
        @contextmanager
        def observe(directory):
            nonlocal ready
            with scandir(directory) as entries:
                yield entries
            if directory == path.parent:
                ready = True
        monkeypatch.setattr(policy.os, 'scandir', observe)
    mutated = False
    def stop():
        nonlocal mutated
        if ready and not mutated:
            mutated = True
            if initial == 'existing-policy':
                replace_policy(path)
            else:
                write_policy(tmp_path, 3)
        return False
    with pytest.raises(ResourceStateError, match='changed'):
        policy.state_paths(tmp_path, cancelled=stop)
    assert mutated and path.read_bytes() == payload(3)
    assert not (tmp_path / 'runtime').exists()
    assert policy.state_paths(tmp_path) == (path,)


@pytest.mark.parametrize('mutation', ['replace', 'remove', 'edit', 'unknown-file'])
def test_validation_rejects_changes_after_decode(tmp_path, monkeypatch, mutation):
    path = write_policy(tmp_path)
    decoded = False
    original = policy.decode_policy
    def decode(raw):
        nonlocal decoded
        result = original(raw)
        decoded = True
        return result
    monkeypatch.setattr(policy, 'decode_policy', decode)
    mutated = False
    def stop():
        nonlocal mutated
        if decoded and not mutated:
            mutated = True
            if mutation == 'replace':
                replace_policy(path)
            elif mutation == 'remove':
                path.unlink()
            elif mutation == 'edit':
                info = path.stat()
                path.write_bytes(payload(3))
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
            else:
                (path.parent / 'unregistered.json').write_bytes(b'{}')
        return False
    with pytest.raises((ResourceStateError, ValueError), match='changed|Unregistered'):
        policy.validate_state_tree(None, tmp_path, cancelled=stop)
    assert mutated and not (tmp_path / 'runtime').exists()
    if mutation == 'remove':
        assert not path.exists()
    else:
        assert path.read_bytes() == payload(2 if mutation == 'unknown-file' else 3)


def test_guard_does_not_yield_after_same_path_replacement(tmp_path, monkeypatch):
    from carr_library.operations.broker import ResourceBroker
    path = write_policy(tmp_path)
    released = []
    @contextmanager
    def gate(deadline, cancelled):
        replace_policy(path)
        try:
            yield
        finally:
            released.append(True)
    monkeypatch.setattr(ResourceBroker, 'for_app', lambda *args, **kwargs: SimpleNamespace(_gate=gate))
    with pytest.raises(ResourceStateError, match='changed'):
        with policy.snapshot_guard(tmp_path):
            pytest.fail('guard admitted a replaced policy')
    assert released == [True] and path.read_bytes() == payload(3)


def test_stable_policy_remains_read_only_and_transients_are_inert(tmp_path):
    path = write_policy(tmp_path)
    before = path.read_bytes()
    (path.parent / '.pending-synthetic').write_bytes(b'not exported')
    assert policy.state_paths(tmp_path) == (path,)
    policy.validate_state_tree(None, tmp_path)
    assert path.read_bytes() == before and not (tmp_path / 'runtime').exists()


def test_stop_takes_precedence_over_late_inventory_change(tmp_path, monkeypatch):
    path = write_policy(tmp_path)
    ready = False
    scandir = policy.os.scandir
    @contextmanager
    def observe(directory):
        nonlocal ready
        with scandir(directory) as entries:
            yield entries
        if directory == path.parent:
            ready = True
    monkeypatch.setattr(policy.os, 'scandir', observe)
    def stop():
        if ready:
            replace_policy(path)
        return ready
    with pytest.raises(InterruptedError, match='cancelled'):
        policy.state_paths(tmp_path, cancelled=stop)
    assert path.read_bytes() == payload(3) and not (tmp_path / 'runtime').exists()


@pytest.mark.parametrize('method', ['validate', 'guard'])
def test_absent_policy_handoff_rejects_late_publication(tmp_path, monkeypatch, method):
    original = policy.state_paths
    admitted = False
    def paths(*args, **kwargs):
        nonlocal admitted
        result = original(*args, **kwargs)
        admitted = True
        return result
    monkeypatch.setattr(policy, 'state_paths', paths)
    mutated = False
    def stop():
        nonlocal mutated
        if admitted and not mutated:
            mutated = True
            write_policy(tmp_path, 3)
        return False
    with pytest.raises(ResourceStateError, match='changed'):
        if method == 'validate':
            policy.validate_state_tree(None, tmp_path, cancelled=stop)
        else:
            with policy.snapshot_guard(tmp_path, cancelled=stop):
                pytest.fail('guard admitted a stale empty policy inventory')
    assert mutated and (tmp_path / policy.FILENAME).read_bytes() == payload(3)
    assert not (tmp_path / 'runtime').exists()


@pytest.mark.parametrize('method', ['paths', 'validate', 'guard'])
@pytest.mark.parametrize('failure', ['stop', 'validation', 'iteration', 'cleanup-only'])
def test_policy_scan_preserves_primary_error_and_closes_once(tmp_path, monkeypatch, method, failure):
    import errno

    path = write_policy(tmp_path)
    if failure == 'validation':
        path = path.rename(path.with_name('unregistered.json'))
    original = path.read_bytes()
    scandir = policy.os.scandir
    active = False
    closes = []

    class Scanner:
        def __enter__(self):
            nonlocal active
            self.inner = scandir(path.parent)
            active = True
            return self

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'iteration':
                raise OSError(errno.EIO, 'primary scan failure')
            return next(self.inner)

        def __exit__(self, *args):
            self.inner.close()
            closes.append(True)
            raise OSError(errno.ENOSPC, 'synthetic scanner cleanup failure')

    def scan(directory):
        return Scanner() if directory == path.parent else scandir(directory)

    def stop():
        return active and failure == 'stop'

    expected = {'stop': InterruptedError, 'validation': ValueError,
                'iteration': OSError, 'cleanup-only': OSError}[failure]
    with monkeypatch.context() as patch:
        patch.setattr(policy.os, 'scandir', scan)
        with pytest.raises(expected) as caught:
            if method == 'paths':
                policy.state_paths(tmp_path, cancelled=stop)
            elif method == 'validate':
                policy.validate_state_tree(None, tmp_path, cancelled=stop)
            else:
                with policy.snapshot_guard(tmp_path, cancelled=stop):
                    pytest.fail('guard admitted a failed scan')
    error = caught.value
    if failure == 'stop':
        assert 'cancelled' in str(error)
    elif failure == 'validation':
        assert 'Unregistered' in str(error)
    elif failure == 'iteration':
        assert error.errno == errno.EIO
    else:
        assert error.errno == errno.ENOSPC
    if failure != 'cleanup-only':
        assert any('Resource policy directory scanner close also failed' in note
                   for note in getattr(error, '__notes__', ()))
    assert closes == [True]
    assert path.read_bytes() == original
    assert not (tmp_path / 'runtime').exists()

    if failure == 'validation':
        path = path.rename(path.with_name('resources.json'))
    assert policy.state_paths(tmp_path) == (path,)
    policy.validate_state_tree(None, tmp_path)
    assert path.read_bytes() == original
    assert not (tmp_path / 'runtime').exists()

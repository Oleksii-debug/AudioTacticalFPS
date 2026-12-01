"""Real resource-record publication plus bounded Windows sharing faults."""
from pathlib import Path

import pytest

from carr_library.operations import _state


@pytest.mark.parametrize('code', [5, 32, 33])
def test_transient_windows_sharing_retries_the_same_flushed_stage(tmp_path, monkeypatch, code):
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    real_replace = _state.jobs.replace_json_file
    attempts, sleeps = [], []
    def replace(stage, destination, **expected):
        raw = Path(stage).read_bytes()
        attempts.append((Path(stage), raw, Path(stage).stat().st_ino))
        if len(attempts) <= 2:
            failure = PermissionError('Synthetic Windows sharing conflict')
            failure.winerror = code
            raise failure
        return real_replace(stage, destination, **expected)
    monkeypatch.setattr(_state.jobs, 'replace_json_file', replace)
    monkeypatch.setattr(_state.time, 'sleep', sleeps.append)
    _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert _state.read_json(target) == {'value': 'new'}
    assert len(attempts) == 3 and len(set(attempts)) == 1
    assert sleeps == [.01, .02]
    assert not tuple(tmp_path.glob('.pending-*'))


def test_exhausted_sharing_retry_preserves_the_original_and_cleans_only_its_stage(tmp_path, monkeypatch):
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    original = target.read_bytes()
    calls, sleeps = [], []
    def fail(stage, destination, **expected):
        calls.append(Path(stage))
        failure = PermissionError('Synthetic persistent sharing conflict')
        failure.winerror = 32
        raise failure
    monkeypatch.setattr(_state.jobs, 'replace_json_file', fail)
    monkeypatch.setattr(_state.time, 'sleep', sleeps.append)
    with pytest.raises(PermissionError):
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert len(calls) == 7 and len(set(calls)) == 1
    assert sleeps == [.01, .02, .04, .08, .16, .32]
    assert target.read_bytes() == original and not tuple(tmp_path.glob('.pending-*'))


def test_unrelated_publication_error_has_no_retry_or_destination_removal(tmp_path, monkeypatch):
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    original = target.read_bytes()
    calls = []
    def fail(stage, destination, **expected):
        calls.append(stage)
        raise PermissionError('Synthetic unrelated denial')
    monkeypatch.setattr(_state.jobs, 'replace_json_file', fail)
    monkeypatch.setattr(_state.time, 'sleep', lambda seconds: pytest.fail('Unrelated denial was retried.'))
    with pytest.raises(PermissionError):
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert len(calls) == 1 and target.read_bytes() == original
    assert not tuple(tmp_path.glob('.pending-*'))


def test_create_only_policy_never_replaces_existing_or_linked_records(tmp_path):
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    original = target.read_bytes()
    with pytest.raises(FileExistsError):
        _state.atomic_json(target, {'value': 'new'})
    alias = tmp_path / 'alias.json'
    _state.os.link(target, alias)
    with pytest.raises(ValueError):
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    with pytest.raises(ValueError):
        _state.read_json(target)
    assert target.read_bytes() == alias.read_bytes() == original


@pytest.mark.parametrize('change', ['destination', 'stage', 'removed-destination'])
def test_sharing_retry_refuses_changed_publication_identity(tmp_path, monkeypatch, change):
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    calls = []
    def fail(stage, destination, **expected):
        calls.append(Path(stage))
        if change == 'destination':
            replacement = tmp_path / 'replacement.json'
            replacement.write_text('{"value":"other writer"}', encoding='utf-8')
            _state.os.replace(replacement, destination)
        elif change == 'removed-destination':
            Path(destination).unlink()
        else:
            Path(stage).write_text('{"value":"changed stage"}', encoding='utf-8')
        failure = PermissionError('Synthetic sharing conflict with changed identity')
        failure.winerror = 32
        raise failure
    monkeypatch.setattr(_state.jobs, 'replace_json_file', fail)
    monkeypatch.setattr(_state.time, 'sleep', lambda seconds: None)
    with pytest.raises(ValueError, match='changed before publication retry'):
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert len(calls) == 1
    if change == 'destination':
        assert _state.read_json(target) == {'value': 'other writer'}
    elif change == 'removed-destination':
        assert not target.exists()
    else:
        assert _state.read_json(target) == {'value': 'old'}
    assert not tuple(tmp_path.glob('.pending-*'))


def test_disk_full_before_publication_preserves_old_record(tmp_path, monkeypatch):
    import errno
    target = tmp_path / 'policy.json'
    _state.atomic_json(target, {'value': 'old'})
    original = target.read_bytes()
    calls = []
    def fail(descriptor):
        raise OSError(errno.ENOSPC, 'Synthetic disk full during flush')
    monkeypatch.setattr(_state.os, 'fsync', fail)
    monkeypatch.setattr(_state.jobs, 'replace_json_file', lambda *args, **kwargs: calls.append((args, kwargs)))
    with pytest.raises(OSError) as exc:
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert exc.value.errno == errno.ENOSPC
    assert target.read_bytes() == original
    assert calls == [] and not tuple(tmp_path.glob('.pending-*'))


def test_replace_true_with_missing_target_does_not_overwrite_late_arrival(tmp_path, monkeypatch):
    target = tmp_path / 'policy.json'
    calls = []
    def fail(stage, destination, **expected):
        calls.append(Path(stage))
        Path(destination).write_text('{"value":"late arrival"}', encoding='utf-8')
        failure = PermissionError('Synthetic sharing conflict with late destination')
        failure.winerror = 32
        raise failure
    monkeypatch.setattr(_state.jobs, 'replace_json_file', fail)
    monkeypatch.setattr(_state.time, 'sleep', lambda seconds: None)
    with pytest.raises(ValueError, match='changed before publication retry'):
        _state.atomic_json(target, {'value': 'new'}, replace=True)
    assert len(calls) == 1
    assert _state.read_json(target) == {'value': 'late arrival'}
    assert not tuple(tmp_path.glob('.pending-*'))

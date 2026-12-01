"""Atomic status/receipt publication regressions; no ASR inference."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest
from scripts import supplied_asr_v43_bridge as bridge


def sharing_error(code=32):
    error = PermissionError('synthetic Windows sharing violation')
    error.winerror = code
    return error


@pytest.mark.parametrize('code', [5, 32, 33])
def test_retry_keeps_exact_stage_and_target(tmp_path, monkeypatch, code):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    original = os.replace
    attempts = []
    def replace(src, dst):
        attempts.append((Path(src), Path(src).read_bytes(), Path(src).stat().st_ino))
        assert target.read_bytes() == b'{"done":0}'
        if len(attempts) == 1:
            raise sharing_error(code)
        return original(src, dst)
    monkeypatch.setattr(bridge.os, 'replace', replace)
    monkeypatch.setattr(bridge, 'sleep', lambda _: None)
    digest = bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert digest == sha256(target.read_bytes()).hexdigest()
    assert json.loads(target.read_bytes()) == {'done': 1}
    assert list(tmp_path.iterdir()) == [target]


def mutate(path, case):
    if case == 'same_size':
        data = path.read_bytes()
        path.write_bytes(b'x' * len(data))
    elif case == 'different_size':
        path.write_bytes(b'changed content with a different size')
    elif case == 'replace':
        replacement = path.with_name(path.name + '.other')
        replacement.write_bytes(path.read_bytes())
        replacement.replace(path)
    elif case == 'delete':
        path.unlink()
    elif case == 'appear':
        path.write_bytes(b'concurrent new target')
    else:
        raise AssertionError(case)


@pytest.mark.parametrize('which,case', [
    ('stage', 'same_size'), ('stage', 'different_size'), ('stage', 'replace'), ('stage', 'delete'),
    ('target', 'same_size'), ('target', 'different_size'), ('target', 'replace'), ('target', 'delete'),
    ('target', 'appear'),
])
def test_retry_never_overwrites_after_binding_changes(tmp_path, monkeypatch, which, case):
    target = tmp_path / 'job_status.json'
    if case != 'appear':
        target.write_bytes(b'{"done":0}')
    original = os.replace
    attempts, changed = [], []
    def replace(src, dst):
        # The mutation helper itself uses os.replace for file replacement.
        if Path(dst) != target or Path(src).suffix == '.other':
            return original(src, dst)
        attempts.append(Path(src))
        if len(attempts) == 1:
            victim = Path(src) if which == 'stage' else target
            mutate(victim, case)
            changed.append(victim.read_bytes() if victim.exists() else None)
            raise sharing_error()
        return original(src, dst)
    monkeypatch.setattr(bridge.os, 'replace', replace)
    monkeypatch.setattr(bridge, 'sleep', lambda _: None)
    with pytest.raises((ValueError, FileNotFoundError)):
        bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 1
    if which == 'target':
        assert (target.read_bytes() if target.exists() else None) == changed[0]
    else:
        assert target.read_bytes() == b'{"done":0}'
        # A foreign replacement at the stage name must not be deleted.
        if case == 'replace':
            assert attempts[0].read_bytes() == changed[0]


def test_retry_does_not_follow_replaced_parent(tmp_path, monkeypatch):
    parent = tmp_path / 'job'
    parent.mkdir()
    target = parent / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    displaced = tmp_path / 'displaced'
    original = os.replace
    attempts = []
    def replace(src, dst):
        if Path(dst) != target:
            return original(src, dst)
        attempts.append(Path(src))
        if len(attempts) == 1:
            parent.rename(displaced)
            parent.mkdir()
            target.write_bytes(b'foreign destination')
            Path(src).write_bytes(b'foreign stage')
            raise sharing_error()
        return original(src, dst)
    monkeypatch.setattr(bridge.os, 'replace', replace)
    monkeypatch.setattr(bridge, 'sleep', lambda _: None)
    with pytest.raises(ValueError):
        bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 1
    assert target.read_bytes() == b'foreign destination'
    assert attempts[0].read_bytes() == b'foreign stage'
    assert (displaced / target.name).read_bytes() == b'{"done":0}'


def test_exhausted_retry_keeps_previous_checkpoint(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'old')
    attempts, delays = [], []
    def denied(src, dst):
        attempts.append(Path(src))
        raise sharing_error()
    monkeypatch.setattr(bridge.os, 'replace', denied)
    monkeypatch.setattr(bridge, 'sleep', delays.append)
    with pytest.raises(PermissionError):
        bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 7 and len(set(attempts)) == 1
    assert delays == [0.01, 0.02, 0.04, 0.08, 0.16, 0.32]
    assert target.read_bytes() == b'old'
    assert list(tmp_path.iterdir()) == [target]


def test_unrelated_permission_error_is_not_retried(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'old')
    attempts = []
    def denied(src, dst):
        attempts.append(Path(src))
        raise sharing_error(123)
    monkeypatch.setattr(bridge.os, 'replace', denied)
    monkeypatch.setattr(bridge, 'sleep', lambda _: pytest.fail('must not sleep'))
    with pytest.raises(PermissionError):
        bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 1
    assert target.read_bytes() == b'old'
    assert list(tmp_path.iterdir()) == [target]


def test_existing_hard_link_is_not_replaced(tmp_path):
    original = tmp_path / 'other.json'
    original.write_bytes(b'foreign')
    target = tmp_path / 'job_status.json'
    os.link(original, target)
    with pytest.raises(ValueError):
        bridge.publish_json(target, {'done': 1})
    assert original.read_bytes() == target.read_bytes() == b'foreign'
    assert os.path.samefile(original, target)


def test_destination_change_during_stage_read_is_rejected(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'old')
    read = bridge.bounded_bytes
    def read_and_change(path, maximum):
        data = read(path, maximum)
        if path.name.startswith('.checkpoint-'):
            target.write_bytes(b'concurrent destination')
        return data
    monkeypatch.setattr(bridge, 'bounded_bytes', read_and_change)
    with pytest.raises(ValueError):
        bridge.publish_json(target, {'done': 1})
    assert target.read_bytes() == b'concurrent destination'


def test_successful_rename_does_not_unlink_a_foreign_new_stage(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    original = os.replace
    foreign = []
    def replace(src, dst):
        original(src, dst)
        Path(src).write_bytes(b'foreign new stage')
        foreign.append(Path(src))
    monkeypatch.setattr(bridge.os, 'replace', replace)
    bridge.publish_json(target, {'done': 1})
    assert foreign[0].read_bytes() == b'foreign new stage'
    assert json.loads(target.read_bytes()) == {'done': 1}


def test_parallel_callbacks_serialize_their_status_updates(tmp_path, monkeypatch):
    from threading import Event, Thread
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    original = os.replace
    first_at_replace, release, second_entered, second_finished = (Event() for _ in range(4))
    errors = []
    def replace(src, dst):
        if json.loads(Path(src).read_bytes())['done'] == 1:
            first_at_replace.set()
            if not release.wait(5):
                raise RuntimeError('test barrier timed out')
        return original(src, dst)
    monkeypatch.setattr(bridge.os, 'replace', replace)
    def writer(done):
        try:
            if done == 2:
                second_entered.set()
            bridge.publish_json(target, {'done': done})
        except BaseException as exc:
            errors.append(exc)
        finally:
            if done == 2:
                second_finished.set()
    first, second = Thread(target=writer, args=(1,)), Thread(target=writer, args=(2,))
    first.start()
    try:
        assert first_at_replace.wait(5)
        second.start()
        assert second_entered.wait(5)
        assert not second_finished.wait(.2)
    finally:
        release.set()
        first.join(5)
        if second.ident is not None:
            second.join(5)
    assert not first.is_alive() and not second.is_alive()
    assert errors == []
    assert json.loads(target.read_bytes()) == {'done': 2}


def test_destination_same_size_change_with_identical_metadata_is_rejected(tmp_path, monkeypatch):
    """Windows can expose unchanged timestamps after a same-size write."""
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    original_binding = bridge._checkpoint_binding
    original_replace = os.replace
    stable = original_binding(target)
    attempts = []
    def binding(path):
        value = original_binding(path)
        if Path(path) == target and value is not None:
            # Model the actual coarse/unchanged Windows stat observation.
            return stable
        return value
    def replace(src, dst):
        attempts.append(Path(src))
        if len(attempts) == 1:
            target.write_bytes(b'{"done":9}')
            raise sharing_error()
        return original_replace(src, dst)
    monkeypatch.setattr(bridge, '_checkpoint_binding', binding)
    monkeypatch.setattr(bridge.os, 'replace', replace)
    monkeypatch.setattr(bridge, 'sleep', lambda _: None)
    with pytest.raises(ValueError, match='changed before publication'):
        bridge.publish_json(target, {'done': 1})
    assert len(attempts) == 1
    assert target.read_bytes() == b'{"done":9}'


def test_destination_content_limit_is_checked_before_stage_creation(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'old status beyond a reduced test limit')
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 16)
    with pytest.raises(ValueError, match='byte allowance'):
        bridge.publish_json(target, {'done': 1})
    assert target.read_bytes() == b'old status beyond a reduced test limit'
    assert list(tmp_path.iterdir()) == [target]

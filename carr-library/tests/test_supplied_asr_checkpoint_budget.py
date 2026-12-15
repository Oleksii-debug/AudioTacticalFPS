"""The writer must not create checkpoints that its bounded reader rejects."""
from hashlib import sha256

import pytest

from scripts import supplied_asr_v43_bridge as bridge


@pytest.mark.parametrize('character', ['a', 'ї', '😀'])
@pytest.mark.parametrize('existing', [False, True])
def test_oversized_checkpoint_preserves_destination(tmp_path, monkeypatch, character, existing):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 64)
    target = tmp_path / 'job_status.json'
    old = bridge.canonical({'done': 1})
    if existing:
        target.write_bytes(old)
    # The character count can fit while UTF-8 bytes exceed the limit.
    value = {'text': character * (64 // len(character.encode('utf-8')) + 1)}
    assert len(bridge.canonical(value)) > bridge.MAX_RESULT_BYTES
    with pytest.raises(ValueError, match='byte allowance'):
        bridge.publish_json(target, value)
    assert sorted(tmp_path.iterdir()) == ([target] if existing else [])
    if existing:
        assert target.read_bytes() == old
        assert bridge.publish_json(target, {'done': 2}) == sha256(b'{"done":2}').hexdigest()


@pytest.mark.parametrize('slack', [0, 1])
@pytest.mark.parametrize('existing', [False, True])
def test_checkpoint_at_or_below_limit_roundtrips(tmp_path, monkeypatch, slack, existing):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 64)
    target = tmp_path / 'job_status.json'
    if existing:
        target.write_bytes(b'{"done":1}')
    value = {'text': 'ї' * 26 + 'a' * (1 - slack)}
    expected = bridge.canonical(value)
    assert len(expected) == bridge.MAX_RESULT_BYTES - slack
    assert bridge.publish_json(target, value) == sha256(expected).hexdigest()
    assert bridge.bounded_bytes(target, bridge.MAX_RESULT_BYTES) == expected
    assert list(tmp_path.iterdir()) == [target]


def test_oversized_checkpoint_rejected_before_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 64)
    def no_stage(*args, **kwargs):
        pytest.fail('A rejected checkpoint must not create a temporary file.')
    monkeypatch.setattr(bridge, 'NamedTemporaryFile', no_stage)
    with pytest.raises(ValueError, match='byte allowance'):
        bridge.publish_json(tmp_path / 'job_status.json', {'text': 'a' * 65})


def test_actual_completion_limit(tmp_path):
    target = tmp_path / 'completion-v1.json'
    overhead = len(bridge.canonical({'payload': ''}))
    value = {'payload': 'a' * (bridge.MAX_RESULT_BYTES - overhead)}
    expected = bridge.canonical(value)
    assert len(expected) == 16 * 1024**2
    bridge.publish_json(target, value)
    assert bridge.bounded_bytes(target, bridge.MAX_RESULT_BYTES) == expected
    value['payload'] += 'a'
    with pytest.raises(ValueError, match='byte allowance'):
        bridge.publish_json(target, value)
    assert bridge.bounded_bytes(target, bridge.MAX_RESULT_BYTES) == expected
    assert list(tmp_path.iterdir()) == [target]


def nested(depth, kind):
    value = 'Українська / English [\"{\\}]'
    for i in range(depth - 1):
        value = [value] if kind == 'array' or (kind == 'mixed' and i % 2) else {'child': value}
    return {'root': value}


@pytest.mark.parametrize('kind', ['object', 'array', 'mixed'])
@pytest.mark.parametrize('existing', [False, True])
def test_depth_rejected_before_publication(tmp_path, monkeypatch, kind, existing):
    target = tmp_path / 'job_status.json'
    old = bridge.canonical({'done': 1})
    if existing:
        target.write_bytes(old)
    value = nested(bridge.MAX_JSON_DEPTH + 1, kind)
    with pytest.raises(ValueError, match='nested too deeply'):
        bridge.strict_worker_json(bridge.canonical(value))
    with pytest.raises(ValueError, match='nested too deeply'):
        bridge.publish_json(target, value)
    assert list(tmp_path.iterdir()) == ([target] if existing else [])
    if existing:
        assert target.read_bytes() == old
        assert bridge.publish_json(target, {'done': 2}) == sha256(b'{"done":2}').hexdigest()


@pytest.mark.parametrize('kind', ['object', 'array', 'mixed'])
@pytest.mark.parametrize('depth', [31, 32])
def test_depth_boundary_roundtrip(tmp_path, kind, depth):
    target = tmp_path / 'job_status.json'
    value = nested(depth, kind)
    expected = bridge.canonical(value)
    assert bridge.publish_json(target, value) == sha256(expected).hexdigest()
    actual = bridge.bounded_bytes(target, bridge.MAX_RESULT_BYTES)
    assert actual == expected
    assert bridge.strict_worker_json(actual) == value


@pytest.mark.parametrize('value', [[], 42, None, 'text', True])
def test_non_object_rejected_without_staging(tmp_path, monkeypatch, value):
    def no_stage(*args, **kwargs):
        pytest.fail('A non-object checkpoint must not create a temporary file.')
    monkeypatch.setattr(bridge, 'NamedTemporaryFile', no_stage)
    with pytest.raises(ValueError, match='transcription object'):
        bridge.publish_json(tmp_path / 'job_status.json', value)
    assert not list(tmp_path.iterdir())


def test_extreme_depth_controlled_error(tmp_path):
    value = nested(2000, 'object')
    with pytest.raises(ValueError, match='nested too deeply'):
        bridge.publish_json(tmp_path / 'job_status.json', value)
    assert not list(tmp_path.iterdir())


def test_string_brackets_do_not_consume_depth(tmp_path):
    value = {'text': '[{\\\"' * 2048 + 'Україна'}
    target = tmp_path / 'job_status.json'
    bridge.publish_json(target, value)
    assert bridge.strict_worker_json(target.read_bytes()) == value


def test_reader_cancellation_preserved():
    data = bridge.canonical({'text': 'a' * 200000})
    calls = 0
    def cancel():
        nonlocal calls
        calls += 1
        if calls == 3:
            raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError, match='cancelled'):
        bridge.strict_worker_json(data, check_active=cancel)
    assert calls == 3

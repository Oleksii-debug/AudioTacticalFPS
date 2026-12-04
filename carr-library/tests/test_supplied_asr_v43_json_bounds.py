"""Bound the standalone bridge's JSON admission without model execution."""
import json

import pytest

from scripts import supplied_asr_v43_bridge as bridge


def nested(depth, kind):
    inner = b'0'
    for _ in range(depth - 1):
        inner = b'[' + inner + b']' if kind == 'array' else b'{"x":' + inner + b'}'
    return b'{"extra":' + inner + b'}'


@pytest.mark.parametrize('kind', ['array', 'object'])
@pytest.mark.parametrize('depth', [1, 31, 32])
def test_bridge_accepts_bounded_json(kind, depth):
    raw = nested(depth, kind)
    assert bridge.strict_worker_json(raw) == json.loads(raw)


@pytest.mark.parametrize('kind', ['array', 'object'])
@pytest.mark.parametrize('depth', [33, 100, 2000])
def test_bridge_rejects_excessive_depth_before_decoding(kind, depth):
    with pytest.raises(ValueError, match='nested too deeply'):
        bridge.strict_worker_json(nested(depth, kind))


def test_quoted_delimiters_and_escaped_quotes_are_not_depth():
    value = {'text': 'Українська English ' + '[{' * 100 + '\\"' + '}]' * 100}
    assert bridge.strict_worker_json(json.dumps(value, ensure_ascii=False).encode()) == value


@pytest.mark.parametrize('raw', [b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}',
                                b'{"a":"\\ud800"}', b'[]', b'{"a":[}', b'\xff'])
def test_previous_strict_json_contract_is_preserved(raw):
    with pytest.raises(ValueError):
        bridge.strict_worker_json(raw)


def test_parser_checks_its_own_byte_allowance(monkeypatch):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 8)
    assert bridge.strict_worker_json(b'{"a": 1}') == {'a': 1}
    with pytest.raises(ValueError, match='byte allowance'):
        bridge.strict_worker_json(b'{"a": 10}')


def test_cancel_before_decode_and_during_scan(monkeypatch):
    calls = []
    def active():
        calls.append(None)
        if len(calls) == 3:
            raise InterruptedError('stop')
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled JSON scan reached the decoder.')
    monkeypatch.setattr(bridge.json, 'loads', forbidden)
    with pytest.raises(InterruptedError, match='stop'):
        bridge.strict_worker_json(b'{"text":"' + b'x' * 140000 + b'"}', check_active=active)
    assert len(calls) == 3


def test_cancel_after_decode_before_return():
    calls = []
    def active():
        calls.append(None)
        if len(calls) == 4:
            raise InterruptedError('stop')
    with pytest.raises(InterruptedError, match='stop'):
        bridge.strict_worker_json(b'{"text":"ok"}', check_active=active)
    assert len(calls) == 4

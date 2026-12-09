import json

import pytest

from carr_library.audio import engines, model_manifest
from carr_library.reader import narration as n


def rules(count):
    return (n.PronunciationRule(str(i), 'за́мок') for i in range(count))


@pytest.mark.parametrize('count', [0, 1, 999, 1000])
def test_exact_count(count):
    result = n.validate_pronunciation_rules(rules(count))
    assert len(result) == count
    assert tuple(r.written for r in result) == tuple(map(str, range(count)))


@pytest.mark.parametrize('kind', ['count', 'duplicate', 'type', 'size'])
def test_reject_before_consuming_next_rule(kind):
    def source():
        if kind == 'count':
            yield from rules(n.MAX_RULES + 1)
        elif kind == 'duplicate':
            yield n.PronunciationRule('A', 'а')
            yield n.PronunciationRule('A', 'б')
        elif kind == 'type':
            yield None
        else:
            for i in range(17):
                yield n.PronunciationRule(str(i), 'а' * 4000)
        pytest.fail('Consumed beyond the first invalid rule')
    with pytest.raises(ValueError):
        n.validate_pronunciation_rules(source())


@pytest.mark.parametrize('invalid', [None, 42, False])
def test_invalid_iterable(invalid):
    with pytest.raises(ValueError):
        n.validate_pronunciation_rules(invalid)


def test_character_boundary():
    items = [n.PronunciationRule(str(i), 'а' * 4000) for i in range(16)]
    remaining = n.MAX_RULE_CHARACTERS - sum(len(r.written) + len(r.spoken) for r in items)
    items.append(n.PronunciationRule('x', 'б' * (remaining - 1)))
    assert n.validate_pronunciation_rules(iter(items)) == tuple(items)
    with pytest.raises(ValueError):
        n.validate_pronunciation_rules(iter(items + [n.PronunciationRule('y', '')]))


@pytest.mark.parametrize('phase', ['entry', 'serialize', 'environment', 'worker', 'decode', 'last_row'])
def test_cancelled_worker_boundaries(monkeypatch, phase):
    stopped = phase == 'entry'
    calls = []
    dumps, loads, body = json.dumps, json.loads, n._body

    def cancel():
        nonlocal stopped
        stopped = True

    def serialize(*a, **kw):
        calls.append('serialize')
        result = dumps(*a, **kw)
        if phase == 'serialize':
            cancel()
        return result

    def env():
        calls.append('environment')
        if phase == 'environment':
            cancel()
        return {}

    def run(*a, **kw):
        calls.append('worker')
        if phase == 'worker':
            cancel()
        return b'{"matches":[]}' if phase != 'last_row' else b'{"matches":[[0,1,"b",0]]}'

    def decode(*a, **kw):
        calls.append('decode')
        result = loads(*a, **kw)
        if phase == 'decode':
            cancel()
        return result

    def check_body(value):
        result = body(value)
        if phase == 'last_row':
            cancel()
        return result

    rule = n.PronunciationRule('a', 'b', regex=True)
    monkeypatch.setattr(n.json, 'dumps', serialize)
    monkeypatch.setattr(n.json, 'loads', decode)
    monkeypatch.setattr(n, '_body', check_body)
    monkeypatch.setattr(engines, '_run', run)
    monkeypatch.setattr(model_manifest, 'offline_environment', env)
    with pytest.raises(InterruptedError):
        n._pattern_matches('a', [(0, rule)], timeout=1, cancelled=lambda: stopped)
    expected = ['serialize', 'environment', 'worker', 'decode']
    assert calls == expected[:{'entry': 0, 'serialize': 1, 'environment': 2, 'worker': 3, 'decode': 4, 'last_row': 4}[phase]]


@pytest.mark.parametrize('reply', [None, 'text', bytearray(b'{"matches":[]}'), b'', b'\xff'])
def test_invalid_worker_wire(monkeypatch, reply):
    monkeypatch.setattr(engines, '_run', lambda *a, **kw: reply)
    monkeypatch.setattr(model_manifest, 'offline_environment', lambda: {})
    rule = n.PronunciationRule('a', 'b', regex=True)
    with pytest.raises(ValueError):
        n._pattern_matches('a', [(0, rule)], timeout=1, cancelled=lambda: False)


@pytest.mark.parametrize('rows', [[], [[0, 5, 'за́мок', 0]], [[0, 0, 'Ім’я', 0], [1, 5, '2026', 0]]])
def test_exact_worker_rows(monkeypatch, rows):
    monkeypatch.setattr(engines, '_run', lambda *a, **kw: json.dumps({'matches': rows}, ensure_ascii=False).encode())
    monkeypatch.setattr(model_manifest, 'offline_environment', lambda: {})
    rule = n.PronunciationRule('.*', 'за́мок', regex=True)
    assert n._pattern_matches('замок 2026', [(0, rule)], timeout=1, cancelled=lambda: False) == rows

"""Preserve control signals from SQLite's native progress callback."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import presentation


@pytest.mark.parametrize('signal', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('phase, cadence', [('CREATE', 32), ('CREATE', 1), ('INSERT', 1), ('SELECT', 1)])
def test_excerpt_native_progress_preserves_signal_and_retry(monkeypatch, signal, phase, cadence):
    connect = sqlite3.connect
    active = None
    opened = []
    closed = []
    sentinel = signal('native progress interruption')
    armed = True
    calls = 0

    class Connection:
        def __init__(self):
            self.inner = connect(':memory:')
            opened.append(self)

        def execute(self, sql, *args):
            nonlocal active
            active = sql.split()[0]
            try:
                return self.inner.execute(sql, *args)
            finally:
                active = None

        def set_progress_handler(self, callback, interval):
            # Force callback delivery even for short native VM statements.
            return self.inner.set_progress_handler(callback, cadence)

        def close(self):
            self.inner.close()
            closed.append(self)

    monkeypatch.setattr(presentation.sqlite3, 'connect', lambda *args: Connection())

    def check():
        nonlocal calls
        if armed and active == phase:
            calls += 1
            raise sentinel if calls == 1 else AssertionError('callback invoked again after interruption')

    raw = 'background '*5000 + 'Kelvin archive. ' + 'tail '*5000
    before = sha256(raw.encode()).hexdigest()
    with pytest.raises(signal) as caught:
        presentation._lexical_focus(raw, 0, len(raw), 'Kelvin archive', 360, check)
    assert caught.value is sentinel
    assert calls == 1
    assert opened == closed
    with pytest.raises(sqlite3.ProgrammingError):
        closed[0].inner.execute('SELECT 1')
    armed = False
    left, right = presentation._lexical_focus(raw, 0, len(raw), 'Kelvin archive', 360, check)
    assert raw[left:right] == 'Kelvin archive'
    assert sha256(raw.encode()).hexdigest() == before
    assert len(opened) == 2 and opened == closed


def test_question_fallback_focuses_actual_content_not_function_words():
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search
    from carr_library.search.presentation import presentation_span
    raw = 'is ' * 1500 + 'The railway bridge was repaired.' + ' tail' * 1500
    passage = Passage('w', 'work', 'edition', 'r', 'p', 1, 0, len(raw),
                      raw, sha256(raw.encode()).hexdigest())
    query = 'Where is the railway bridge?'
    hit, = search('w', [passage], query, question_fallback=True)
    assert hit['question_fallback'] is True
    start, end = presentation_span(raw, hit, query, 'short')
    assert 'railway bridge' in raw[start:end]
    assert 0 < start < end <= len(raw)


@pytest.mark.parametrize('side', ['left', 'right'])
@pytest.mark.parametrize('mode', ['short', 'thematic'])
def test_stop_during_long_unicode_cluster_expansion(monkeypatch, side, mode):
    """Stop promptly during an extended combining run, then retry exact offsets."""
    from unicodedata import category
    calls = 0
    armed = True
    sentinel = TimeoutError('Stop during boundary expansion')

    def counted_category(char):
        nonlocal calls
        calls += 1
        return category(char)

    def check():
        if armed and calls >= 10:
            raise sentinel

    monkeypatch.setattr(presentation, 'category', counted_category)
    cluster = 'a' + '\u0301' * 200_000
    raw = cluster + 'needle' if side == 'left' else 'needle' + cluster
    start = raw.index('needle')
    hit = dict(start=start, end=start + 6, raw_quote='needle')
    before = sha256(raw.encode()).hexdigest()
    with pytest.raises(TimeoutError) as caught:
        presentation.presentation_span(raw, hit, 'needle', mode, check=check)
    assert caught.value is sentinel
    assert 10 <= calls <= 256
    armed = False
    assert presentation.presentation_span(raw, hit, 'needle', mode, check=check) == (0, len(raw))
    assert sha256(raw.encode()).hexdigest() == before


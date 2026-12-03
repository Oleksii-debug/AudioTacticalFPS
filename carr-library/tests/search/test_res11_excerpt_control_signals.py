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

"""Regression: source-exact NFC highlights, sparse maps and native cancellation."""
from hashlib import sha256
import sqlite3
from unicodedata import normalize

import pytest

from carr_library.search import literal, presentation


def _hit(raw):
    return dict(start=0, end=len(raw), raw_quote=raw, matched_terms=['Kelvin', 'archive'])


@pytest.mark.parametrize('padding', [7000, 8000])
@pytest.mark.parametrize('mode', ['short', 'thematic'])
def test_nfc_ascii_transition_keeps_original_quote(padding, mode):
    phrase = 'Kelvin  archive'
    raw = 'background '*padding + '\r\n\t' + phrase + '. ' + 'tail '*400
    digest = sha256(raw.encode()).hexdigest()
    assert len(raw) >= literal._LONG_ASCII and not raw.isascii()
    assert normalize('NFC', raw).isascii()
    left, right = presentation.presentation_span(raw, _hit(raw), 'Kelvin archive', mode)
    witness = raw.index(phrase)
    assert 0 <= left <= witness < witness + len(phrase) <= right <= len(raw)
    assert phrase in raw[left:right]
    assert 'Kelvin' not in raw[left:right]
    assert sha256(raw.encode()).hexdigest() == digest
    assert right - left <= (presentation.SHORT_CHARS if mode == 'short' else presentation.THEMATIC_CHARS)


@pytest.mark.parametrize('raw', ['a  b\r\n\tc', '  a b  ', 'a\t b\n\n', 'abc', ''])
def test_sparse_reverse_admits_exact_boundaries_only(raw):
    _, offsets, _ = literal._ascii_mapped(raw, lambda: None)
    inverse = presentation._reverse_offsets(offsets, len(raw), lambda: None)
    expected = {offsets[i]: i for i in range(offsets.length + 1)}
    for position in range(-1, len(raw) + 2):
        if position in expected:
            assert inverse[position] == expected[position]
        else:
            with pytest.raises(KeyError):
                inverse[position]


def test_sparse_reverse_does_not_expand_to_per_character_map():
    raw = 'a'*100_000 + '  ' + 'b'*100_000
    _, offsets, _ = literal._ascii_mapped(raw, lambda: None)
    inverse = presentation._reverse_offsets(offsets, len(raw), lambda: None)
    assert not isinstance(inverse, (dict, literal._CompactOffsets))
    assert inverse[0] == 0
    assert inverse[len(raw)] == offsets.length
    with pytest.raises(KeyError):
        inverse[100_001]


@pytest.mark.parametrize('raw,query,phrase', [
    ('Передмова. Історична пам’ять. Кінець.', 'історична', 'Історична'),
    ('Úvod. Dejiny cafe\u0301. Koniec.', 'café', 'cafe\u0301'),
    ('Start. Kelvin archive. End.', 'Kelvin archive', 'Kelvin archive'),
])
def test_existing_highlight_routes_stay_source_exact(raw, query, phrase):
    left, right = presentation.presentation_span(raw, _hit(raw), query, 'short')
    assert phrase in raw[left:right]


def test_sqlite_native_progress_propagates_original_cancellation(monkeypatch):
    connect = sqlite3.connect
    active = False
    closed = False
    sentinel = TimeoutError('cancelled during SQLite excerpt work')

    class Connection:
        def __init__(self):
            self.inner = connect(':memory:')

        def execute(self, *args):
            nonlocal active
            active = True
            try:
                return self.inner.execute(*args)
            finally:
                active = False

        def set_progress_handler(self, *args):
            return self.inner.set_progress_handler(*args)

        def close(self):
            nonlocal closed
            closed = True
            self.inner.close()

    monkeypatch.setattr(presentation.sqlite3, 'connect', lambda *args: Connection())

    def check():
        if active:
            raise sentinel

    raw = 'Kelvin archive '*20_000
    with pytest.raises(TimeoutError) as caught:
        presentation.presentation_span(raw, _hit(raw), 'Kelvin archive', 'short', check=check)
    assert caught.value is sentinel
    assert closed

"""Reader-sidecar admission, including exact UTF-8 and bounded numeric values."""
import json
from types import SimpleNamespace
from contextlib import contextmanager
import sqlite3

import pytest
from carr_library.reader import appearance, publication_state, reading_desk


def position_bytes(**changes):
    row = dict(publication_sha256='a'*64, kind='epub', duration=10,
               position=2.5, updated_at='2026-11-30T12:00:00.000000Z')
    row.update(changes)
    return json.dumps({'schema': 'carr-publication-reading/1', 'positions': [row]}).encode('utf-8')


@pytest.mark.parametrize('encoding', ['utf-16', 'utf-16-le', 'utf-16-be', 'utf-32', 'utf-32-le', 'utf-32-be', 'utf-8-sig'])
def test_publication_requires_exact_utf8(encoding):
    with pytest.raises(ValueError):
        publication_state.decode_positions(position_bytes().decode().encode(encoding))


@pytest.mark.parametrize('field', ['duration', 'position'])
@pytest.mark.parametrize('value', [10**400, -(10**400), True, float('inf'), float('nan')])
def test_publication_invalid_number_is_controlled(field, value):
    with pytest.raises(ValueError):
        publication_state.decode_positions(position_bytes(**{field: value}))


def test_publication_deep_json_is_controlled():
    with pytest.raises(ValueError):
        publication_state.decode_positions(b'[' * 5000 + b'0' + b']' * 5000)


@pytest.mark.parametrize('kind,duration,position', [('epub', 10, 0), ('daisy', 10.5, 10.5), ('epub', .000001, .000001), ('daisy', 365*86400, 1)])
def test_publication_valid_boundaries(kind, duration, position):
    rows = publication_state.decode_positions(position_bytes(kind=kind, duration=duration, position=position))
    assert rows['a'*64]['position'] == position


@pytest.mark.parametrize('points', [10**400, -(10**400), True, float('inf'), float('nan'), 3.9, 144.1])
def test_font_invalid_points_are_controlled(points):
    with pytest.raises(ValueError):
        appearance.ReaderFont('Synthetic face', points)


@pytest.mark.parametrize('points', [4, 12.5, 144])
def test_font_valid_points(points):
    assert appearance.ReaderFont('Synthetic face', points).points == points


@pytest.mark.parametrize('raw', ['\x00' + 'x'*1000, 'abc\x00' + 'ї'*1000, 'abc\x00', 'abc\x00xyz'])
def test_reader_rejects_embedded_nul_before_raw_transfer(monkeypatch, raw):
    # SQLite's length(TEXT) stops at the first NUL. Keep the actual page query
    # and page method; stub only the surrounding library authority boundary.
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE page(revision, ordinal, physical, printed, verified, digest, raw)')
    db.execute('INSERT INTO page VALUES (?, ?, ?, ?, ?, ?, ?)', ('r', 1, None, None, 0, 'a'*64, raw))
    queries = []
    db.set_trace_callback(queries.append)
    budget = SimpleNamespace(check=lambda: None)
    @contextmanager
    def read(*args):
        yield db, budget
    desk = object.__new__(reading_desk.ReadingDesk)
    desk.library = SimpleNamespace(_search_read=read)
    desk.workspace, desk.timeout, desk.cancelled = 'w', 60, lambda: False
    desk.identity, desk.metadata = SimpleNamespace(revision='r'), object()
    desk._header = lambda _: (desk.identity, desk.metadata)
    locator = object()
    monkeypatch.setattr(reading_desk, '_locator', lambda row: locator)
    monkeypatch.setattr(reading_desk, 'MAX_PAGE_CHARACTERS', 16)
    desk.pages = (SimpleNamespace(locator=locator, text_sha256='a'*64),)
    try:
        with pytest.raises(ValueError, match='damaged'):
            desk.page(1)
        assert not any('SELECT raw FROM page' in sql for sql in queries), queries
    finally:
        db.close()

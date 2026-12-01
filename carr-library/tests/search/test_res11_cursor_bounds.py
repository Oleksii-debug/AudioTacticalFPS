"""Untrusted continuation metadata must be safe before SQLite binding."""
from base64 import urlsafe_b64encode
import json
import sqlite3

import pytest

from carr_library.search.pagination import SCHEMA, decode_cursor, encode_cursor


def record():
    return dict(schema=SCHEMA, binding='a' * 64, snapshot='b' * 64,
                position=['видання😀', 1, 2, 0],
                display=['видання😀', 'revision', 2, 0, 5])


def wire(row):
    # ASCII escaping deliberately permits constructing hostile surrogate input.
    return urlsafe_b64encode(json.dumps(row, ensure_ascii=True).encode('ascii')).decode('ascii')


@pytest.mark.parametrize('field,index', [('position', 1), ('position', 2),
    ('position', 3), ('display', 2), ('display', 3), ('display', 4)])
def test_overflow_is_rejected_before_sqlite(field, index):
    row = record()
    row[field][index] = 2**63
    if (field, index) == ('display', 3):
        row[field][4] = 2**63 + 1
    with pytest.raises(ValueError, match='continuation'):
        decode_cursor(wire(row))


@pytest.mark.parametrize('field,index', [('position', 0), ('display', 0), ('display', 1)])
@pytest.mark.parametrize('surrogate', ['\ud800', '\udfff'])
def test_unpaired_surrogates_are_rejected(field, index, surrogate):
    row = record()
    row[field][index] = 'source' + surrogate
    with pytest.raises(ValueError, match='continuation'):
        decode_cursor(wire(row))


@pytest.mark.parametrize('value', [True, False, -1, 1.0, '1', None])
def test_existing_invalid_page_id_contract(value):
    row = record()
    row['position'][2] = value
    with pytest.raises(ValueError, match='continuation'):
        decode_cursor(wire(row))


@pytest.mark.parametrize('maximum', [1, 2**63 - 1])
def test_valid_unicode_and_native_integer_roundtrip(maximum):
    row = record()
    row['position'][1:3] = [maximum, maximum]
    row['display'][2] = maximum
    restored = decode_cursor(encode_cursor(row))
    assert restored == row
    with sqlite3.connect(':memory:') as db:
        assert db.execute('SELECT ?, ?, ?', restored['position'][:3]).fetchone() == tuple(row['position'][:3])


def test_native_sqlite_error_mechanism():
    with sqlite3.connect(':memory:') as db:
        with pytest.raises(OverflowError):
            db.execute('SELECT ?', (2**63,))
        with pytest.raises(UnicodeEncodeError):
            db.execute('SELECT ?', ('\ud800',))


def test_no_partial_match_offset_and_no_display_remain_valid():
    row = record()
    row['position'][3] = None
    row['display'] = None
    assert decode_cursor(encode_cursor(row)) == row

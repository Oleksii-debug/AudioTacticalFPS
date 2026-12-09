from dataclasses import replace
import json
import pytest
from carr_library.reader import reading_state as rs

STAMP = '2026-12-01T10:00:00.123456Z'

def location(index=1, edition='book'):
    return rs.ReadingLocation('w', edition, 'r1', 'logical_segment', index, 'a'*64, 'b'*64)

@pytest.mark.parametrize('digits', ['０１２３４５６７８９', '٠١٢٣٤٥٦٧٨٩', '०१२३४५६७८९'])
@pytest.mark.parametrize('field', ['year', 'year_first', 'year_last'])
def test_timestamp_ascii(digits, field):
    year = STAMP[:4]
    translation = str.maketrans('0123456789', digits)
    start, end = {'year': (0,4), 'year_first': (0,1), 'year_last': (3,4)}[field]
    malformed = year[:start] + year[start:end].translate(translation) + year[end:] + STAMP[4:]
    with pytest.raises(ValueError):
        rs._timestamp(malformed)

@pytest.mark.parametrize('stamp', [STAMP, '0001-01-01T00:00:00.000000Z', '9999-12-31T23:59:59.999999Z', '2024-02-29T12:00:00.000001Z'])
def test_canonical_stamp(stamp):
    assert rs._timestamp(stamp) == stamp

@pytest.mark.parametrize('action', ['remember', 'same', 'add', 'rename', 'delete', 'import'])
@pytest.mark.parametrize('trigger', ['snapshot', 'first_location'])
def test_mutation_cancels_existing_read(tmp_path, monkeypatch, action, trigger):
    state = rs.ReadingState(tmp_path)
    loc = location()
    state.remember(loc)
    state.remember(location(edition='other'))
    b = state.add_bookmark(loc, 'За́мок')
    original = state.path.read_bytes()
    export = json.dumps(dict(kind='carr-reading-export', version=1, workspace='w', positions=[], bookmarks=[]))
    cancelled = False
    decoded = []
    snapshot = state._snapshot
    decode = rs._location
    def read():
        nonlocal cancelled
        result = snapshot()
        if trigger == 'snapshot':
            cancelled = True
        return result
    def load(value):
        nonlocal cancelled
        decoded.append(value)
        if trigger == 'first_location':
            cancelled = True
        return decode(value)
    monkeypatch.setattr(state, '_snapshot', read)
    monkeypatch.setattr(rs, '_location', load)
    guard = lambda: cancelled
    ops = {'remember': lambda: state.remember(replace(loc,index=2),cancelled=guard),
           'same': lambda: state.remember(loc,cancelled=guard),
           'add': lambda: state.add_bookmark(loc,'new',cancelled=guard),
           'rename': lambda: state.rename_bookmark('w','book',b.id,'new',cancelled=guard),
           'delete': lambda: state.delete_bookmark('w','book',b.id,cancelled=guard),
           'import': lambda: state.import_state('w',export,lambda x:None,cancelled=guard)}
    with pytest.raises(InterruptedError):
        ops[action]()
    assert len(decoded) == (0 if trigger == 'snapshot' else 1)
    assert state.path.read_bytes() == original
    assert not list(tmp_path.glob('.reading-state-*.tmp'))

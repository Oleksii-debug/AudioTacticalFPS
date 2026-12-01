"""Cancellation at the serialization boundary must not perform staging I/O."""
from dataclasses import replace
import pytest
from carr_library.reader import reading_state as rs


def location(index=1, edition='book'):
    return rs.ReadingLocation('w', edition, 'r1', 'logical_segment', index, 'a'*64, 'b'*64)


@pytest.mark.parametrize('action', ['remember', 'add', 'rename', 'delete', 'import'])
@pytest.mark.parametrize('stage', ['first_position', 'first_bookmark', 'json'])
def test_cancel_before_staging(tmp_path, monkeypatch, action, stage):
    s = rs.ReadingState(tmp_path)
    loc = location()
    s.remember(loc)
    s.remember(location(edition='other'))
    b = s.add_bookmark(loc, 'За́мок')
    s.add_bookmark(loc, 'New York 42')
    source_dir = tmp_path / 'source'; source_dir.mkdir()
    source = rs.ReadingState(source_dir)
    source.remember(location(edition='third'))
    incoming = source.export_state('w')
    before = s.path.read_bytes()
    cancelled = False
    converted = []
    serialized = []
    staging = []
    real_asdict, real_dumps, real_temp = rs.asdict, rs.json.dumps, rs.NamedTemporaryFile
    def asdict(item):
        nonlocal cancelled
        converted.append(type(item))
        if ((stage == 'first_position' and type(item) is rs.ReadingLocation)
                or (stage == 'first_bookmark' and type(item) is rs.Bookmark)):
            cancelled = True
        return real_asdict(item)
    def dumps(*args, **kwargs):
        nonlocal cancelled
        serialized.append(True)
        result = real_dumps(*args, **kwargs)
        if stage == 'json':
            cancelled = True
        return result
    def temp(*args, **kwargs):
        staging.append(True)
        return real_temp(*args, **kwargs)
    monkeypatch.setattr(rs, 'asdict', asdict)
    monkeypatch.setattr(rs.json, 'dumps', dumps)
    monkeypatch.setattr(rs, 'NamedTemporaryFile', temp)
    guard = lambda: cancelled
    ops = {'remember': lambda: s.remember(replace(loc, index=2), cancelled=guard),
           'add': lambda: s.add_bookmark(loc, 'new', cancelled=guard),
           'rename': lambda: s.rename_bookmark('w','book',b.id,'new',cancelled=guard),
           'delete': lambda: s.delete_bookmark('w','book',b.id,cancelled=guard),
           'import': lambda: s.import_state('w', incoming, lambda _: None, cancelled=guard)}
    with pytest.raises(InterruptedError):
        ops[action]()
    assert cancelled
    assert not staging
    assert len(serialized) == (1 if stage == 'json' else 0)
    if stage == 'first_position':
        assert converted == [rs.ReadingLocation]
    if stage == 'first_bookmark':
        assert converted.count(rs.Bookmark) == 1
    assert s.path.read_bytes() == before
    assert not list(tmp_path.glob('.reading-state-*.tmp'))


def test_unchanged_canonical_encoding(tmp_path):
    s = rs.ReadingState(tmp_path)
    s.remember(location())
    s.add_bookmark(location(), 'Ґанок, Zámok 42')
    raw = s.snapshot_bytes()
    positions, bookmarks, _ = rs._decode_bytes(raw)
    assert rs._encode(positions, bookmarks).encode('utf-8') == raw

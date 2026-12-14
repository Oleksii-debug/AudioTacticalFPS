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


@pytest.mark.parametrize('operation', ['resume', 'bookmarks', 'snapshot', 'rename'])
@pytest.mark.parametrize('failure', ['none', 'read', 'read-close', 'close', 'fdopen', 'fdopen-close'])
def test_reading_state_cleanup_keeps_primary_and_reopens(tmp_path, monkeypatch, operation, failure):
    from hashlib import sha256
    from carr_library.application import LibraryApp
    from carr_library.audio.book_landmarks import available_bookmarks
    from carr_library.reader.reading_desk import ReadingDesk

    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Україна')
    other = app.create_workspace('Інша бібліотека')
    original = tmp_path / 'Джерело čítanie.txt'
    original.write_text('Український транспорт — synthetic text.', encoding='utf-8')
    record = app.import_file(workspace, original, title='Книга', language='uk')
    edition = record['edition']
    page = ReadingDesk(app, workspace, edition).page(1)
    assert page.verified
    foreign = replace(page.location, workspace=other)
    state = rs.ReadingState(root)
    state.remember(page.location)
    item = state.add_bookmark(page.location, 'Моя закладка')
    foreign_item = state.add_bookmark(foreign, 'Окрема закладка')
    before = state.path.read_bytes()
    choices = available_bookmarks(app, workspace, edition)
    assert choices == ({'bookmark': item, 'current_revision': True},)

    def database(instance):
        with instance.read() as db:
            assert tuple(db.execute('PRAGMA integrity_check').fetchone()) == ('ok',)
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            return tuple(db.iterdump())

    def originals():
        files = [original, *(p for p in (root / 'originals').rglob('*') if p.is_file())]
        return {str(p): sha256(p.read_bytes()).hexdigest() for p in files}

    before_database, before_originals = database(app), originals()
    file_info = state.path.stat()
    target = (file_info.st_dev, file_info.st_ino)
    real_fdopen, real_close = rs.os.fdopen, rs.os.close
    primary = (ValueError('injected fdopen failure') if failure.startswith('fdopen')
               else OSError('injected read failure') if failure.startswith('read') else None)
    secondary = OSError('injected cleanup failure')
    closed, opened = [], []

    class Stream:
        def __init__(self, stream, descriptor):
            self.stream, self.descriptor = stream, descriptor

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            if failure.startswith('read'):
                raise primary
            return data

        def close(self):
            closed.append(self.descriptor)
            self.stream.close()
            if failure in ('read-close', 'close'):
                raise secondary

    def fdopen(descriptor, *args, **kwargs):
        info = rs.os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != target or opened:
            return real_fdopen(descriptor, *args, **kwargs)
        opened.append(descriptor)
        if failure.startswith('fdopen'):
            raise primary
        return Stream(real_fdopen(descriptor, *args, **kwargs), descriptor)

    def close(descriptor):
        is_target = failure.startswith('fdopen') and opened == [descriptor] and not closed
        real_close(descriptor)
        if is_target:
            closed.append(descriptor)
            if failure == 'fdopen-close':
                raise secondary

    def run():
        if operation == 'resume':
            return state.resume(workspace, edition)
        if operation == 'bookmarks':
            return available_bookmarks(app, workspace, edition)
        if operation == 'snapshot':
            return state.snapshot_bytes()
        return state.rename_bookmark(workspace, edition, item.id, 'Оновлена закладка')

    with monkeypatch.context() as patch:
        patch.setattr(rs.os, 'fdopen', fdopen)
        patch.setattr(rs.os, 'close', close)
        if failure == 'none':
            result = run()
            if operation == 'resume':
                assert result == page.location
            elif operation == 'bookmarks':
                assert result == choices
            elif operation == 'snapshot':
                assert result == before
            else:
                assert result.label == 'Оновлена закладка' and result.location == page.location
        else:
            expected = primary if primary is not None else secondary
            with pytest.raises(type(expected)) as exc:
                run()
            assert exc.value is expected
            if failure in ('read-close', 'fdopen-close'):
                assert any('cleanup failure: OSError' in note for note in exc.value.__notes__)
        assert len(opened) == 1 and closed == opened
        with pytest.raises(OSError):
            rs.os.fstat(opened[0])

    reopened = LibraryApp(root)
    recovered = rs.ReadingState(root)
    assert recovered.resume(workspace, edition) == page.location
    if operation == 'rename' and failure == 'none':
        assert recovered.bookmarks(workspace, edition) == (result,)
    else:
        assert recovered.snapshot_bytes() == before
        assert available_bookmarks(reopened, workspace, edition) == choices
        assert recovered.bookmarks(workspace, edition) == (item,)
    assert recovered.bookmarks(other, edition) == (foreign_item,)
    assert database(reopened) == before_database
    assert originals() == before_originals
    assert not list(root.glob('.reading-state-*.tmp'))

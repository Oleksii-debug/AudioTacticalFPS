"""Reject damaged evidence before transferring oversized SQLite text to Python."""
from contextlib import contextmanager
from hashlib import sha256
import sqlite3
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.research import saved_evidence as module


@pytest.fixture
def db():
    connection = sqlite3.connect(':memory:')
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executescript("""
        CREATE TABLE research_topic(workspace TEXT,id TEXT);
        CREATE TABLE research_evidence(workspace TEXT,topic TEXT,id TEXT,
            payload TEXT,checksum TEXT,note TEXT);
        INSERT INTO research_topic VALUES('w','t');
        INSERT INTO research_topic VALUES('other','t');
    """)
    connection.execute('BEGIN')
    yield connection
    connection.close()


@pytest.mark.parametrize('payload,checksum,note', [
    ('x' * (module.MAX_PAYLOAD + 1), 'a' * 64, ''),
    ('я' * (module.MAX_PAYLOAD // 2 + 1), 'a' * 64, ''),
    ('valid', 'a' * 64, 'я' * 200001),
    ('valid', 'a' * 64 + '\x00suffix', ''),
    (b'valid', 'a' * 64, ''),
    ('valid', b'a' * 64, ''),
    ('valid', 'a' * 64, b'note'),
], ids=[
    'oversized_ascii_payload', 'oversized_utf8_payload', 'oversized_note',
    'nul_checksum', 'blob_payload', 'blob_checksum', 'blob_note',
])
def test_both_read_paths_reject_invalid_rows_before_restoration(db, monkeypatch, payload, checksum, note):
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('w','t','bad',payload,checksum,note))
    raw = db.execute('SELECT ' + module._READ_COLUMNS + ' FROM research_evidence').fetchone()
    assert raw == (None, None, None)
    restore = Mock(side_effect=AssertionError('invalid row reached source restoration'))
    monkeypatch.setattr(module, 'restore_evidence_snapshot', restore)
    store = module.SavedEvidenceStore(db, 'w', Mock(), Mock())
    with pytest.raises(ValueError, match='invalid evidence snapshot size'):
        store.get_saved('t', 'bad')
    with pytest.raises(ValueError, match='invalid evidence snapshot size'):
        store.list_saved('t')
    restore.assert_not_called()


def test_scoped_valid_projection_and_unknown_record(db, monkeypatch):
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('w','t','good','Українська цитата','a'*64,'Нотатка'))
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('other','t','bad','x'*(module.MAX_PAYLOAD+1),'a'*64,''))
    anchor = object()
    restore = Mock(return_value=((anchor,), ()))
    monkeypatch.setattr(module, 'restore_evidence_snapshot', restore)
    store = module.SavedEvidenceStore(db, 'w', Mock(), Mock())
    row = store.get_saved('t', 'good')
    assert row.anchor is anchor and row.note == 'Нотатка' and row.references == ()
    assert store.list_saved('t') == (row,)
    with pytest.raises(ValueError, match='unknown evidence'):
        store.get_saved('t', 'bad')
    assert restore.call_count == 2


@pytest.mark.parametrize('failure,cleanup_fails', [
    ('none',False), ('none',True), ('stop',False), ('stop',True),
    ('read',False), ('read',True), ('sqlite',False), ('sqlite',True),
    ('late-stop',False), ('explicit-close',False), ('explicit-close',True),
])
def test_saved_cursor_settlement_reopens_exact_library(tmp_path, monkeypatch, failure, cleanup_fails):
    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Україна')
    foreign = app.create_workspace('Інша бібліотека')
    topic = app.create_topic(workspace, 'Транспорт')
    other = app.create_topic(foreign, 'Окремі дані')
    paths = []
    for i, (scope, selected) in enumerate(((workspace, topic), (workspace, topic), (foreign, other))):
        path = tmp_path / f'Джерело {i}.txt'
        path.write_text(f'Український транспорт, synthetic sample {i}.', encoding='utf-8')
        paths.append(path)
        app.import_file(scope, path, title=f'Назва {i}', language='uk')
        hits = app.search(scope, 'транспорт', mode='word', title=f'Назва {i}')
        assert len(hits) == 1 and hits[0].verified
        item = app.save_hit(scope, selected, hits[0].ref, hits[0].revision, note=f'Нотатка {i}')
        app.set_evidence_tags(scope, selected, item, ['Україна', 'transport'])
    expected = app.evidence(workspace, topic)
    assert len(expected) == 2 and {row.note for row in expected} == {'Нотатка 0', 'Нотатка 1'}
    def snapshot(instance):
        with instance.read() as db:
            assert tuple(db.execute('PRAGMA integrity_check').fetchone()) == ('ok',)
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            return tuple(db.iterdump())
    before = snapshot(app)
    def digests():
        return {str(p):sha256(p.read_bytes()).hexdigest()
                for p in paths + [p for p in (root / 'originals').rglob('*') if p.is_file()]}
    original_hashes = digests()
    primary = {'read': RuntimeError('injected observer read failure'),
               'sqlite': sqlite3.OperationalError('injected SQLite read failure')}.get(failure)
    cleanup = OSError('injected cursor close failure')
    faults = []
    class Fault:
        def __init__(self, real):
            self.real = real
            self.reads = self.closes = 0
        def __iter__(self):
            return self
        def __next__(self):
            if primary is not None and self.reads == 1:
                raise primary
            value = next(self.real)
            self.reads += 1
            return value
        def close(self):
            self.closes += 1
            self.real.close()
            if cleanup_fails:
                raise cleanup
    class Proxy:
        def __init__(self, db):
            self.db = db
        def __getattr__(self, name):
            return getattr(self.db, name)
        def execute(self, query, *args):
            result = self.db.execute(query, *args)
            if 'FROM research_evidence WHERE workspace=? AND topic=? ORDER BY id' in query:
                item = Fault(result)
                faults.append(item)
                return item
            return result
    original_read = app.read
    @contextmanager
    def proxy_read(*args, **kwargs):
        with original_read(*args, **kwargs) as db:
            yield Proxy(db)
    def cancelled():
        return bool(faults and ((failure == 'stop' and faults[0].reads)
                               or (failure == 'late-stop' and faults[0].closes)))
    with monkeypatch.context() as mp:
        mp.setattr(app, 'read', proxy_read)
        if failure == 'explicit-close':
            with app.read(workspace) as db:
                load, metadata, _ = app._loaders(db, workspace)
                rows = module.SavedEvidenceStore(db, workspace, load, metadata).iter_saved(topic)
                assert next(rows) == expected[0]
                if cleanup_fails:
                    with pytest.raises(OSError) as exc:
                        rows.close()
                    assert exc.value is cleanup
                else:
                    rows.close()
        elif failure in ('stop', 'late-stop'):
            with pytest.raises(TimeoutError, match='saved evidence loading cancelled') as exc:
                app.evidence(workspace, topic, cancelled=cancelled)
            if cleanup_fails:
                assert 'Additional saved evidence cursor cleanup failure: OSError' in exc.value.__notes__
        elif primary is not None or cleanup_fails:
            error = primary if primary is not None else cleanup
            with pytest.raises(type(error)) as exc:
                app.evidence(workspace, topic, cancelled=cancelled)
            assert exc.value is error
            if primary is not None and cleanup_fails:
                assert 'Additional saved evidence cursor cleanup failure: OSError' in exc.value.__notes__
        else:
            assert app.evidence(workspace, topic, cancelled=cancelled) == expected
        assert len(faults) == 1 and faults[0].closes == 1
    assert snapshot(app) == before
    reopened = LibraryApp(root)
    assert reopened.evidence(workspace, topic) == expected
    assert snapshot(reopened) == before
    assert digests() == original_hashes

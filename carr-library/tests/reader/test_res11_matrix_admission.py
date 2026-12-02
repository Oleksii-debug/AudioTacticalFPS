"""SQLite admission tests; deliberately relaxed schema simulates damaged rows."""
from contextlib import contextmanager
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.research import topic_literature_matrix as matrix


class Connection(sqlite3.Connection):
    in_progress = False

    def set_progress_handler(self, handler, n):
        if handler is None:
            return super().set_progress_handler(None, 0)

        def progress():
            self.in_progress = True
            try:
                return handler()
            finally:
                self.in_progress = False

        return super().set_progress_handler(progress, 1)


@pytest.fixture
def fixture(monkeypatch):
    db = sqlite3.connect(':memory:', factory=Connection)
    db.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE research_topic(workspace,id,parent,name,position,archived);
        CREATE TABLE research_evidence(workspace,topic,id,payload,checksum,note);
        CREATE TABLE research_tag(workspace,id,name);
        CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
        INSERT INTO research_topic VALUES('w','root',NULL,'Огляд',0,0);
        INSERT INTO research_evidence VALUES('w','root','e','payload','hash','note');
        INSERT INTO research_tag VALUES('w','tag','Metóda');
        INSERT INTO research_evidence_tag VALUES('w','root','e','tag');
        BEGIN;
    ''')
    transferred = []

    def row_factory(cursor, row):
        transferred.extend(len(v.encode('utf-8')) for v in row if isinstance(v, str))
        return row

    db.row_factory = row_factory
    anchor = SimpleNamespace(identity=SimpleNamespace(edition_id='edition', revision='rev',
        asset_sha256='a'*64), metadata=SimpleNamespace(title='Study', author='Author',
        edition='First', volume=None), quote='Дослівна цитата')
    saved = SimpleNamespace(evidence_id='e', anchor=anchor, anchors=(anchor,), note='note')

    class Store:
        def __init__(self, *_):
            pass

        def iter_saved(self, topic, *, cancelled):
            if topic == 'root':
                yield saved

    class App:
        @contextmanager
        def read(self, workspace):
            assert workspace == 'w'
            yield db

        def _loaders(self, *_args, **_kwargs):
            return None, None, None

    monkeypatch.setattr(matrix, 'SavedEvidenceStore', Store)
    try:
        yield App(), db, transferred
    finally:
        db.close()


# Keep oversized payloads out of Windows' bounded PYTEST_CURRENT_TEST value.
@pytest.mark.parametrize('column,value', [
    ('name', 'x'*200_000), ('name', 'x\x00y'), ('name', '   '),
    ('name', 9), ('position', -1), ('position', '1'),
    ('position', 2**31),
], ids=[
    'name-oversized', 'name-nul', 'name-whitespace',
    'name-integer', 'position-negative', 'position-text', 'position-overflow',
])
def test_topic_rejected_before_large_transfer(fixture, column, value):
    app, db, transferred = fixture
    db.execute(f'UPDATE research_topic SET {column}=? WHERE workspace=\'w\'', (value,))
    with pytest.raises(ValueError):
        matrix.build_literature_matrix(app, 'w', 'root')
    assert max(transferred, default=0) <= 2048


def test_oversized_visible_child_identity(fixture):
    app, db, transferred = fixture
    db.execute('INSERT INTO research_topic VALUES(?,?,?,?,?,?)', ('w','a'*200_000,'root','Child',1,0))
    with pytest.raises(ValueError):
        matrix.build_literature_matrix(app, 'w', 'root', include_descendants=True)
    assert max(transferred, default=0) <= 2048


@pytest.mark.parametrize('value', ['x'*200_000, 'x\x00y', '   ', 9, b'bytes'],
                         ids=['oversized', 'nul', 'whitespace', 'integer', 'bytes'])
def test_tag_rejected_before_large_transfer(fixture, value):
    app, db, transferred = fixture
    db.execute('UPDATE research_tag SET name=?', (value,))
    with pytest.raises(ValueError):
        matrix.build_literature_matrix(app, 'w', 'root')
    assert max(transferred, default=0) <= 2048


@pytest.mark.parametrize('kind', ['missing-tag', 'missing-evidence', 'duplicate-name', 'large-id'])
def test_invalid_links(fixture, kind):
    app, db, transferred = fixture
    if kind == 'missing-tag':
        db.execute("UPDATE research_evidence_tag SET tag='foreign'")
        db.execute("INSERT INTO research_tag VALUES('other','foreign','Other')")
    elif kind == 'missing-evidence':
        db.execute("UPDATE research_evidence_tag SET evidence='missing'")
    elif kind == 'duplicate-name':
        db.execute("INSERT INTO research_tag VALUES('w','tag2','Metóda')")
        db.execute("INSERT INTO research_evidence_tag VALUES('w','root','e','tag2')")
    else:
        db.execute('UPDATE research_evidence_tag SET tag=?', ('x'*200_000,))
        db.execute('UPDATE research_tag SET id=?', ('x'*200_000,))
    with pytest.raises(ValueError):
        matrix.build_literature_matrix(app, 'w', 'root')
    assert max(transferred, default=0) <= 2048


def test_valid_unicode_and_archive_scope(fixture):
    app, db, transferred = fixture
    name = '🙂'*512
    db.execute("UPDATE research_topic SET name=? WHERE workspace='w'", (name,))
    db.execute("INSERT INTO research_topic VALUES('w','later','root','Neskôr',2,0)")
    db.execute("INSERT INTO research_topic VALUES('w','first','root','Перший',1,0)")
    db.execute("INSERT INTO research_topic VALUES('w','archive','root',?,0,1)", ('x'*200_000,))
    db.execute("INSERT INTO research_topic VALUES('w','hidden','archive',?,0,0)", ('x'*200_000,))
    db.execute("INSERT INTO research_topic VALUES('other','root',NULL,?,0,0)", ('x'*200_000,))
    db.execute("INSERT INTO research_tag VALUES('other','tag','Unrelated')")
    db.execute("INSERT INTO research_evidence_tag VALUES('other','root','e','tag')")
    result = matrix.build_literature_matrix(app, 'w', 'root', include_descendants=True)
    assert result.topic_name == name
    assert [s.topic_id for s in result.sections] == ['root','first','later']
    assert result.themes == ('Metóda',)
    assert result.sources[0].evidence[0].quotes == ('Дослівна цитата',)
    assert max(transferred) == 2048
    assert db.execute("SELECT name FROM research_topic WHERE workspace='w' AND id='root'").fetchone()[0] == name


def test_callback_error_from_sqlite_is_preserved(fixture):
    app, db, _ = fixture
    error = RuntimeError('caller cancellation failure')
    raised = False

    def cancel():
        nonlocal raised
        if db.in_progress and not raised:
            raised = True
            raise error
        return False

    with pytest.raises(RuntimeError) as caught:
        matrix.build_literature_matrix(app, 'w', 'root', cancelled=cancel)
    assert caught.value is error
    assert db.execute('SELECT 1').fetchone() == (1,)


def test_sqlite_stop_latches_and_handler_is_cleared(fixture):
    app, db, _ = fixture
    stopped = False

    def cancel():
        nonlocal stopped
        if db.in_progress and not stopped:
            stopped = True
            return True
        return False

    with pytest.raises(TimeoutError):
        matrix.build_literature_matrix(app, 'w', 'root', cancelled=cancel)
    assert db.execute('SELECT 1').fetchone() == (1,)

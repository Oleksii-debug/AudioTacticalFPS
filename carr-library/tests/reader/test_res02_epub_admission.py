"""EPUB read-boundary regressions over a real synthetic SQLite snapshot.

The retained-file verifier is controlled; these do not test EPUB import or native UI.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import sqlite3

import pytest

from carr_library.ingest.pipeline import canonical
from carr_library.reader import ebook


ASSET = 'a' * 64
RAW = 'Україна, Cafe\u0301, Čas, 😀.\r\nNext paragraph.'


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


class Snapshot:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''
        CREATE TABLE revision(id,workspace,edition,asset,config);
        CREATE TABLE sealed(revision);
        CREATE TABLE catalog_edition(workspace,id,asset);
        CREATE TABLE catalog_asset(digest,mime);
        CREATE TABLE source_metadata(workspace,edition,revision,title);
        CREATE TABLE page(revision,ordinal,raw,digest,physical,printed,verified);
        ''')
        self.db.execute('INSERT INTO catalog_edition VALUES(?,?,?)', ('library','book',ASSET))
        self.db.execute('INSERT INTO catalog_asset VALUES(?,?)', (ASSET,'application/epub+zip'))
        self.statements = []
        self.db.set_trace_callback(self.statements.append)
        self.retained = 0
        self.stop = False
        self.stop_on_retained = False

    @contextmanager
    def read(self, workspace):
        assert workspace == 'library'
        yield self.db

    def _retained_source(self, db, workspace, identity, *, cancelled):
        self.retained += 1
        if self.stop_on_retained:
            self.stop = True

    def add(self, config, *, raw=RAW, verified=0, revision=None):
        if isinstance(config, dict):
            config = json.dumps(config, ensure_ascii=True, sort_keys=True)
        revision = revision or digest(canonical(['library','book',ASSET,config]))
        self.db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (revision,'library','book',ASSET,config))
        self.db.execute('INSERT INTO sealed VALUES(?)', (revision,))
        self.db.execute('INSERT INTO source_metadata VALUES(?,?,?,?)', ('library','book',revision,'Книга'))
        self.db.execute('INSERT INTO page VALUES(?,?,?,?,?,?,?)', (revision,1,raw,digest(raw) if isinstance(raw,str) else 'bad',None,None,verified))
        return revision

    def load(self, revision, **kwargs):
        return ebook.read_ebook_section(self,'library','book',revision,1,**kwargs)


@pytest.fixture
def app():
    fixture = Snapshot()
    yield fixture
    fixture.db.close()


@pytest.fixture
def config():
    return {'adapter':'epub-spine-v1','kind':'logical_segment','provenance':{'asset_sha256':ASSET},
            'chapters':[{'spine_index':1,'linear':True,'href':'OPS/розділ.xhtml','title':'Розділ'}],
            'warnings':['source_warning'], 'alternatives':[[{'kind':'image_alt','image_index':1,'text':'Опис 😀'}]]}


def test_exact_unicode_source_and_historical_revision(app,config):
    base=app.add(config)
    revision=app.add(config,revision='edited-metadata')
    first=app.load(base)
    second=app.load(revision)
    assert first.raw_text == second.raw_text == RAW
    assert second.title == 'Розділ'
    assert second.alternatives == ((1,'Опис 😀'),)
    assert not first.verified and not second.verified
    assert first.identity.revision == base and second.identity.revision == revision
    assert app.retained == 2


@pytest.mark.parametrize('bad',['a\x00b','\x00','a\x00'+'b'*1000])
def test_nul_raw_is_not_admitted_even_with_matching_digest(app,config,bad):
    revision=app.add(config,raw=bad)
    with pytest.raises(ValueError,match='section text'):
        app.load(revision)


def test_oversized_raw_rejected_before_hashing(app,config,monkeypatch):
    monkeypatch.setattr(ebook,'MAX_TEXT',32,raising=False)
    revision=app.add(config,raw='я'*33)
    with pytest.raises(ValueError,match='section text'):
        app.load(revision)


def test_exact_limit_is_inclusive(app,config,monkeypatch):
    monkeypatch.setattr(ebook,'MAX_TEXT',32,raising=False)
    revision=app.add(config,raw='я'*32)
    assert app.load(revision).raw_text == 'я'*32


def test_historical_raw_is_bounded_even_if_current_row_valid(app,config,monkeypatch):
    monkeypatch.setattr(ebook,'MAX_TEXT',32,raising=False)
    base=app.add(config,raw='a'*33)
    current=app.add(config,raw='a'*32,revision='new')
    with pytest.raises(ValueError,match='original extraction'):
        app.load(current)
    # Inspect the actual historical query, not merely the eventual rejection.
    assert any('CASE WHEN typeof(raw)' in q and base in q for q in app.statements)


@pytest.mark.parametrize('bad',[b'{}', None, 12])
def test_nontext_config_has_readable_error(app,bad):
    revision=app.add(bad,revision='bad-config')
    with pytest.raises(ValueError,match='section index'):
        app.load(revision)


@pytest.mark.parametrize('bad',['a\x00b','\ud800','\udfff'])
@pytest.mark.parametrize('field',['href','title','warning','alternative'])
def test_escaped_invalid_metadata_cannot_reach_native_controls(app,config,bad,field):
    if field in ('href','title'):
        config['chapters'][0][field]=bad
    elif field=='warning':
        config['warnings']=[bad]
    else:
        config['alternatives'][0][0]['text']=bad
    revision=app.add(config)
    with pytest.raises(ValueError,match='EPUB'):
        app.load(revision)


def test_cancellation_after_retained_source_prevents_index_read(app,config):
    revision=app.add(config)
    app.stop_on_retained=True
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.load(revision,cancelled=lambda:app.stop)
    assert not any('FROM revision r JOIN sealed' in q and 'config' in q for q in app.statements)


def test_cancellation_after_header_prevents_retained_read(app,config):
    revision=app.add(config)
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.load(revision,cancelled=lambda:any('SELECT r.asset,m.title' in q for q in app.statements))
    assert app.retained==0


def test_cancel_between_image_descriptions_before_page_read(app,config):
    config['alternatives'][0]=[{'kind':'image_alt','image_index':i,'text':'description'} for i in range(1,51)]
    revision=app.add(config)
    calls=0
    def stopped():
        nonlocal calls
        calls+=1
        return calls>=12 or any('FROM page WHERE revision=' in q and 'ordinal=' in q for q in app.statements)
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.load(revision,cancelled=stopped)
    assert not any('FROM page' in q and 'ordinal=' in q for q in app.statements)


def test_cancellation_before_historical_raw_read(app,config):
    base=app.add(config)
    current=app.add(config,revision='new')
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.load(current,cancelled=lambda:any('FROM page' in q and "revision='new'" in q and 'ordinal=' in q for q in app.statements))
    assert not any('FROM page' in q and base in q and 'ordinal=' in q for q in app.statements)


def test_raw_blob_rejected_as_validation_error(app,config):
    revision=app.add(config,raw=b'abc')
    with pytest.raises(ValueError,match='section text'):
        app.load(revision)


def test_empty_section_remains_readable(app,config):
    assert app.load(app.add(config,raw='')).raw_text == ''


def test_oversized_config_never_materializes_in_python(app,config):
    revision=app.add(config)
    app.db.execute('UPDATE revision SET config=? WHERE id=?', ('я'*(2*1024*1024+1),revision))
    seen=[]
    def observe(cursor,row):
        if cursor.description and len(row)==1 and isinstance(row[0],str):
            seen.append(len(row[0].encode('utf-8')))
        return row
    app.db.row_factory=observe
    with pytest.raises(ValueError,match='too large'):
        app.load(revision)
    assert not any(n>4*1024*1024 for n in seen)


def test_real_extraction_ceiling_rejects_large_text(app,config):
    revision=app.add(config,raw='x'*10_000_001)
    with pytest.raises(ValueError,match='section text'):
        app.load(revision)


def test_noninteger_verification_state_is_not_unverified(app,config):
    # The fixture has no type affinity, so a REAL zero stays REAL.
    revision=app.add(config,verified=0.0)
    with pytest.raises(ValueError,match='section text'):
        app.load(revision)


@pytest.mark.parametrize('boundary,message', [
    ('missing_header', 'book is unavailable'),
    ('missing_extraction', 'extraction revision is unavailable'),
    ('different_original', 'differs from its original extraction'),
])
def test_stop_after_negative_epub_query_before_diagnostic(app, config, boundary, message):
    current = 'metadata-revision'
    if boundary != 'missing_header':
        app.add(config, revision=current)
    if boundary == 'different_original':
        base = app.add(config, raw='Different original text')
    else:
        base = digest(canonical(['library', 'book', ASSET,
                                json.dumps(config, ensure_ascii=True, sort_keys=True)]))

    def reached(statement):
        if boundary == 'missing_header':
            return 'SELECT r.asset,m.title' in statement
        if boundary == 'missing_extraction':
            return 'SELECT 1 FROM revision r JOIN sealed' in statement
        return 'FROM page' in statement and base in statement and 'ordinal=' in statement

    before = tuple(app.db.iterdump())
    with pytest.raises(ValueError, match=message):
        app.load(current)
    app.statements.clear()
    with pytest.raises(InterruptedError, match='cancelled'):
        app.load(current, cancelled=lambda: any(reached(q) for q in app.statements))
    assert tuple(app.db.iterdump()) == before
    with pytest.raises(ValueError, match=message):
        app.load(current)

    if boundary == 'missing_header':
        app.add(config, revision=current)
    if boundary == 'different_original':
        app.db.execute('UPDATE page SET raw=?, digest=? WHERE revision=?', (RAW, digest(RAW), base))
    else:
        app.add(config)
    result = app.load(current)
    assert result.raw_text == RAW and result.identity.revision == current
    assert result.alternatives == ((1, 'Опис 😀'),) and not result.verified


def test_stop_after_ebook_list_limit_observation_before_diagnostic(app):
    app.db.executescript('''
        ALTER TABLE source_metadata ADD COLUMN author;
        ALTER TABLE source_metadata ADD COLUMN edition_label;
        CREATE TABLE active(workspace,edition,revision);
    ''')
    for i in range(501):
        edition, revision = f'edition-{i}', f'revision-{i}'
        app.db.execute('INSERT INTO catalog_edition VALUES(?,?,?)', ('library', edition, ASSET))
        app.db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (revision, 'library', edition, ASSET, '{}'))
        app.db.execute('INSERT INTO sealed VALUES(?)', (revision,))
        app.db.execute('INSERT INTO active VALUES(?,?,?)', ('library', edition, revision))
        app.db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?)',
                       ('library', edition, revision, f'Книга {i}', 'Автор', 'Видання'))
    before = tuple(app.db.iterdump())
    with pytest.raises(ValueError, match='at most 500'):
        ebook.list_ebooks(app, 'library')
    app.statements.clear()
    with pytest.raises(InterruptedError, match='cancelled'):
        ebook.list_ebooks(app, 'library', cancelled=lambda: any('LIMIT 501' in q for q in app.statements))
    assert tuple(app.db.iterdump()) == before
    with pytest.raises(ValueError, match='at most 500'):
        ebook.list_ebooks(app, 'library')
    app.db.execute('DELETE FROM active WHERE edition=?', ('edition-500',))
    books = ebook.list_ebooks(app, 'library')
    assert len(books) == 500
    assert {book.edition_id for book in books} == {f'edition-{i}' for i in range(500)}
    assert all(book.workspace == 'library' and book.author == 'Автор' for book in books)

"""Exercise the modern and fallback EPUB reader over controlled SQLite snapshots."""
from contextlib import contextmanager
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.ingest.pipeline import canonical
from carr_library.reader import ebook_contents as contents


ASSET = 'a' * 64
RAW = 'Розділ 😀\nCafe\u0301, Čas, їжак.\r\nNext paragraph.'


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


class Snapshot:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        CREATE TABLE revision(id,workspace,edition,asset,config);
        CREATE TABLE sealed(revision);
        CREATE TABLE catalog_edition(workspace,id,asset);
        CREATE TABLE catalog_asset(digest,mime);
        CREATE TABLE active(workspace,edition,revision);
        CREATE TABLE page(revision,ordinal,raw,digest,physical,printed,verified);
        ''')
        self.db.execute('INSERT INTO catalog_edition VALUES(?,?,?)', ('library','book',ASSET))
        self.db.execute('INSERT INTO catalog_asset VALUES(?,?)', (ASSET,'application/epub+zip'))
        self.statements=[]
        self.db.set_trace_callback(self.statements.append)
        self.stop=False
        self.stop_on_retained=False
        self.retained=0

    @contextmanager
    def read(self,workspace):
        assert workspace=='library'
        yield self.db

    def _retained_source(self,db,workspace,identity,*,cancelled):
        self.retained+=1
        if self.stop_on_retained:
            self.stop=True

    def add(self,config,*,raw=RAW,revision=None):
        config=json.dumps(config,ensure_ascii=True,sort_keys=True)
        revision=revision or digest(canonical(['library','book',ASSET,config]))
        self.db.execute('INSERT INTO revision VALUES(?,?,?,?,?)',(revision,'library','book',ASSET,config))
        self.db.execute('INSERT INTO sealed VALUES(?)',(revision,))
        self.db.execute('INSERT INTO page VALUES(?,?,?,?,?,?,?)',(revision,1,raw,digest(raw),None,None,0))
        self.db.execute('DELETE FROM active')
        self.db.execute('INSERT INTO active VALUES(?,?,?)',('library','book',revision))
        return revision

    def open(self,**kwargs):
        return contents.open_ebook(self,'library','book',**kwargs)

    def chapter(self,revision,**kwargs):
        return contents.read_chapter(self,'library','book',revision,1,**kwargs)


@pytest.fixture
def app(monkeypatch):
    fixture=Snapshot()
    # The catalog policy and retained-file verifier are controlled boundaries;
    # all chapter/metadata SQL and canonical source hashes are real.
    monkeypatch.setattr(contents,'Catalog',lambda db,workspace:(db,workspace))
    monkeypatch.setattr(contents,'get_edition',lambda catalog,edition:SimpleNamespace(
        asset=ASSET,title='Книга',authors=('Автор',)))
    yield fixture
    fixture.db.close()


def config(raw=RAW,*,enhanced=False):
    old={'adapter':'epub-spine-v1','kind':'logical_segment','provenance':{'asset_sha256':ASSET},
         'chapters':[{'spine_index':1,'linear':True,'href':'OPS/розділ.xhtml','title':'Розділ'}],
         'warnings':[], 'alternatives':[[{'kind':'image_alt','image_index':1,'text':'Опис 😀'}]]}
    if enhanced:
        old['ebook']={'version':1,'chapters':[dict(ordinal=1,title='Розділ',member='OPS/розділ.xhtml',
            linear=True,characters=len(raw),text_sha256=digest(raw),
            headings=[dict(title='Розділ',offset=0,level=1)],image_descriptions=['Опис 😀'])],
            'toc':[dict(title='Початок',ordinal=1,offset=0)],'warnings':[]}
    return old


@pytest.mark.parametrize('enhanced',[False,True])
def test_exact_chapter_and_metadata_revision(app,enhanced):
    settings=config(enhanced=enhanced)
    base=app.add(settings)
    first=app.chapter(base)
    new=app.add(settings,revision='new')
    second=app.chapter(new)
    assert first['raw_text']==second['raw_text']==RAW
    assert first['revision']==base and second['revision']==new
    assert first['characters']==second['characters']==len(RAW)
    assert second['image_descriptions']==['Опис 😀'] and second['verified'] is False
    assert app.open()['warnings']==([] if enhanced else ['embedded_contents_unavailable'])


@pytest.mark.parametrize('bad',['a\x00b','\x00','x\x00'+'y'*1024])
def test_open_rejects_embedded_nul_before_raw_transfer(app,bad):
    app.add(config(bad),raw=bad)
    with pytest.raises(ValueError,match='stored chapter identity'):
        app.open()


def test_cancel_after_retained_source_precedes_shape_query(app):
    app.add(config())
    app.stop_on_retained=True
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.open(cancelled=lambda:app.stop)
    assert not any('length(raw)' in q for q in app.statements)


def test_oversized_active_config_not_returned_to_python(app):
    revision=app.add(config())
    app.db.execute('UPDATE revision SET config=? WHERE id=?',('я'*(2*1024*1024+1),revision))
    seen=[]
    def observe(cursor,row):
        if cursor.description and len(row)==4 and isinstance(row[2],str):
            seen.append(len(row[2].encode('utf-8')))
        return sqlite3.Row(cursor,row)
    app.db.row_factory=observe
    with pytest.raises(ValueError,match='settings have changed'):
        app.open()
    assert not any(n>4*1024*1024 for n in seen)


@pytest.mark.parametrize('field,value',[('physical',1),('printed','iv'),('verified',1),('verified',0.0)])
def test_revalidate_page_geometry_after_selection(app,monkeypatch,field,value):
    revision=app.add(config(enhanced=True))
    real=contents._selected
    def selected(*args,**kwargs):
        result=real(*args,**kwargs)
        app.db.execute(f'UPDATE page SET {field}=? WHERE revision=?',(value,revision))
        return result
    monkeypatch.setattr(contents,'_selected',selected)
    with pytest.raises(ValueError,match='chapter text has changed'):
        app.chapter(revision)


def test_revalidate_declared_characters_at_raw_transfer(app,monkeypatch):
    revision=app.add(config(enhanced=True))
    real=contents._selected
    def selected(*args,**kwargs):
        book,base=real(*args,**kwargs)
        book['chapters'][0]['characters']-=1
        return book,base
    monkeypatch.setattr(contents,'_selected',selected)
    with pytest.raises(ValueError,match='chapter text has changed'):
        app.chapter(revision)


def test_historical_read_uses_bounded_select_and_full_geometry(app):
    base=app.add(config())
    new=app.add(config(),revision='new')
    assert app.chapter(new)['raw_text']==RAW
    assert any('CASE WHEN typeof(raw)' in q and base in q for q in app.statements)


def test_cancel_before_historical_raw_read(app):
    base=app.add(config())
    new=app.add(config(),revision='new')
    app.statements.clear()
    with pytest.raises(InterruptedError):
        app.chapter(new,cancelled=lambda:any('FROM page' in q and "revision='new'" in q and 'ordinal=' in q for q in app.statements))
    assert not any('FROM page' in q and base in q and 'ordinal=' in q for q in app.statements)


@pytest.mark.parametrize('bad',['\ud800','\udfff'])
def test_surrogate_navigation_label_rejected(bad):
    with pytest.raises(ValueError,match='contents label'):
        contents._label(bad)


@pytest.mark.parametrize('field',['headings','toc','page_hints'])
def test_navigation_budget_checked_before_iteration(field):
    book=config(enhanced=True)['ebook']
    class ForbiddenList(list):
        def __iter__(self):
            raise AssertionError('oversized navigation must not be iterated')
    target=book['chapters'][0] if field=='headings' else book
    target[field]=ForbiddenList([None]*(contents.MAX_ITEMS+1))
    with pytest.raises(ValueError,match='navigation exceeds its budget'):
        contents._navigation(book)


def test_navigation_honors_cancel_between_headings():
    book=config(enhanced=True)['ebook']
    book['chapters'][0]['headings']=[dict(title='Heading',offset=0,level=1)]*100
    calls=0
    def stop():
        nonlocal calls
        calls+=1
        return calls>=5
    with pytest.raises(InterruptedError):
        contents._navigation(book,cancelled=stop)
    assert calls==5


def test_navigation_exact_budget_is_inclusive(monkeypatch):
    monkeypatch.setattr(contents,'MAX_ITEMS',3)
    book=config(enhanced=True)['ebook']
    book['chapters'][0]['headings']=[dict(title='Heading',offset=0,level=1)]*2
    assert len(contents._navigation(book)['chapters'][0]['headings'])==2


@pytest.mark.parametrize('field',['image_descriptions','chapter_warnings','metadata','global_warnings'])
def test_navigation_stops_between_metadata_labels(monkeypatch,field):
    book=config(enhanced=True)['ebook']
    values=['Початок','Наступний']
    if field=='image_descriptions':
        book['chapters'][0]['image_descriptions']=values
    elif field=='chapter_warnings':
        book['chapters'][0]['warnings']=values
    elif field=='metadata':
        book['metadata_hints']={'titles':values}
    else:
        book['warnings']=values
    original=contents._label
    stopped=False
    seen=[]
    def label(value,**kwargs):
        nonlocal stopped
        result=original(value,**kwargs)
        if value in values:
            seen.append(value)
            stopped=True
        return result
    monkeypatch.setattr(contents,'_label',label)
    with pytest.raises(InterruptedError):
        contents._navigation(book,cancelled=lambda:stopped)
    assert seen==values[:1]
    monkeypatch.setattr(contents,'_label',original)
    result=contents._navigation(book)
    if field=='image_descriptions':
        assert result['chapters'][0]['image_descriptions']==values
    elif field=='chapter_warnings':
        assert result['chapters'][0]['warnings']==values
    elif field=='metadata':
        assert result['metadata_hints']['titles']==values
    else:
        assert result['warnings']==values


@pytest.mark.parametrize('route',['open','chapter'])
@pytest.mark.parametrize('settlement',['stop','failure','normal'])
def test_epub_delivery_waits_for_successful_read_settlement(app,monkeypatch,route,settlement):
    revision=app.add(config(enhanced=True))
    original=app.read
    failure=OSError('controlled read context close failure')
    closes=[]
    mode=settlement
    @contextmanager
    def read(workspace):
        with original(workspace) as db:
            yield db
        closes.append(workspace)
        if mode=='stop':
            app.stop=True
        elif mode=='failure':
            raise failure
    monkeypatch.setattr(app,'read',read)
    def invoke():
        if route=='open':
            return app.open(cancelled=lambda:app.stop)
        return app.chapter(revision,cancelled=lambda:app.stop)
    if settlement=='stop':
        with pytest.raises(InterruptedError):
            invoke()
    elif settlement=='failure':
        with pytest.raises(OSError) as raised:
            invoke()
        assert raised.value is failure
    else:
        assert invoke()['revision']==revision
    assert closes==['library']
    app.stop=False
    mode='normal'
    result=invoke()
    assert result['revision']==revision
    if route=='chapter':
        assert result['raw_text']==RAW
    else:
        assert result['chapters'][0]['image_descriptions']==['Опис 😀']
    assert closes==['library','library']
    assert app.db.execute('SELECT raw FROM page WHERE revision=?',(revision,)).fetchone()[0]==RAW
    assert app.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_historical_read_stop_precedes_geometry_diagnostic(app,monkeypatch):
    baseline=app.add(config(enhanced=True))
    revision=app.add(config(enhanced=True),revision='new')
    original=contents._section_row
    seen=[]
    def row(db,identity,ordinal):
        result=original(db,identity,ordinal)
        if identity==baseline:
            seen.append(identity)
            app.stop=True
            return None
        return result
    monkeypatch.setattr(contents,'_section_row',row)
    with pytest.raises(InterruptedError):
        app.chapter(revision,cancelled=lambda:app.stop)
    assert seen==[baseline]
    app.stop=False
    monkeypatch.setattr(contents,'_section_row',original)
    assert app.chapter(revision)['raw_text']==RAW
    assert app.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_legacy_fallback_stops_between_retained_image_descriptions_and_retries():
    from types import SimpleNamespace

    state = {'armed': True, 'requested': False}
    observed = []

    class StopAfterFirst(str):
        def strip(self):
            observed.append(str(self))
            if state['armed'] and len(observed) == 1:
                state['requested'] = True
            return super().strip()

    entries = tuple((index, StopAfterFirst(f'Alt {index}')) for index in range(1, 10_001))
    chapter = SimpleNamespace(position=1, title='Legacy EPUB',
                              resource='OPS/chapter.xhtml', linear=True)
    shapes = ((1, None, None, 0, 1, 'a' * 64),)

    def read_fallback():
        return contents._fallback((chapter,), (), (entries,), shapes,
                                  cancelled=lambda: state['requested'])

    with pytest.raises(InterruptedError):
        read_fallback()
    assert observed == ['Alt 1']

    # A clean explicit retry retains all old descriptions in their original order.
    state.update(armed=False, requested=False)
    observed.clear()
    result = read_fallback()
    assert result['chapters'][0]['image_descriptions'] == [
        f'Alt {index}' for index in range(1, 10_001)
    ]

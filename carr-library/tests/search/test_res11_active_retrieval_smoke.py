"""Exercise actual SQLite FTS5 and active-page adapter, not production migrations."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest
from carr_library.search.thematic import search_active


GOLD = json.loads((Path(__file__).parent / 'fixtures/retrieval_smoke_uk_en_sk.json').read_text(encoding='utf-8'))
DOCS = {d['id']: d['text'] for d in GOLD['documents']}
SCOPE = {ed: 'work-' + ed.split('-', 1)[1] for ed in DOCS}


def digest(text):
    return sha256(text.encode()).hexdigest()


@pytest.fixture(scope='module')
def active_fixture(tmp_path_factory):
    folder = tmp_path_factory.mktemp('active-retrieval')
    dbfile = folder / 'library.sqlite'
    db = sqlite3.connect(dbfile)
    db.executescript('''CREATE TABLE pages(id INTEGER PRIMARY KEY, workspace TEXT,
        edition TEXT, revision TEXT, asset TEXT, ordinal INTEGER, physical INTEGER,
        printed TEXT, verified INTEGER, raw TEXT, digest TEXT);
    CREATE TABLE active(workspace TEXT, edition TEXT, revision TEXT,
        PRIMARY KEY(workspace,edition));
    CREATE VIEW active_page AS SELECT p.* FROM pages p
        JOIN active a USING(workspace,edition,revision);''')
    originals = {}

    def add(ws, ed, rev, text, physical, printed, verified, *, activate=True):
        file = folder / (ws + '-' + ed + '-' + rev + '.txt')
        file.write_bytes(text.encode())
        asset = sha256(file.read_bytes()).hexdigest()
        cursor = db.execute('INSERT INTO pages(workspace,edition,revision,asset,ordinal,'
                            'physical,printed,verified,raw,digest) VALUES(?,?,?,?,?,?,?,?,?,?)',
                            (ws, ed, rev, asset, 1, physical, printed, verified, text, digest(text)))
        originals[cursor.lastrowid] = (file, asset)
        if activate:
            db.execute('INSERT INTO active VALUES(?,?,?)', (ws, ed, rev))

    for i, (ed, text) in enumerate(DOCS.items()):
        add('selected', ed, 'r2', text, 1 if i % 3 != 1 else None,
            'vii' if i % 3 == 0 else None, int(i % 3 == 0))
    first = next(iter(DOCS))
    add('selected', first, 'r1', 'historical archive marker', 1, 'i', 1, activate=False)
    add('foreign', first, 'r2', 'foreign workspace marker', 1, 'iii', 1)
    add('selected', 'outside-scope', 'r2', 'excluded edition marker', 1, 'ix', 1)
    db.commit()
    db.close()
    before = sha256(dbfile.read_bytes()).hexdigest()
    yield dbfile, originals
    assert sha256(dbfile.read_bytes()).hexdigest() == before
    for file, checksum in originals.values():
        assert sha256(file.read_bytes()).hexdigest() == checksum


@pytest.fixture
def active_db(active_fixture, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Search attempted a Python network connection')
    for name in ('socket.socket.connect', 'socket.socket.connect_ex',
                 'socket.create_connection', 'socket.getaddrinfo'):
        monkeypatch.setattr(name, forbidden)
    dbfile, originals = active_fixture
    db = sqlite3.connect(dbfile.as_uri() + '?mode=ro', uri=True)
    db.execute('BEGIN')
    try:
        yield db, originals
    finally:
        db.close()


def verify(db, hits, originals):
    for h in hits:
        row = db.execute('SELECT workspace,edition,revision,asset,ordinal,physical,printed,'
                         'verified,raw,digest FROM active_page WHERE id=?', (h['page_id'],)).fetchone()
        ws, ed, rev, asset, ordinal, physical, printed, verified, text, checksum = row
        file, original_hash = originals[h['page_id']]
        assert ws == 'selected' and h['workspace_id'] == ws and ed in DOCS and h['edition_id'] == ed
        assert rev == 'r2' and h['revision_id'] == rev and h['asset_sha256'] == asset == original_hash
        assert digest(text) == checksum == h['raw_text_sha256'] == h['page_sha256']
        assert file.read_bytes().decode() == text and sha256(file.read_bytes()).hexdigest() == original_hash
        assert text[h['start']:h['end']] == h['raw_quote']
        assert h['physical_index'] == physical and h['printed_label'] == (printed if verified else None)
        assert h['printed_label_verified'] is bool(verified)
        assert h['locator_kind'] == ('logical_segment' if physical is None else 'physical_page')
        assert h['segment_index'] == (ordinal if physical is None else None)


@pytest.mark.parametrize('edition', DOCS)
def test_active_exact_phrase_source(active_db, edition):
    db, originals = active_db
    phrase = '"' + ' '.join(DOCS[edition].split()[:3]) + '"'
    hits = search_active(db, 'selected', SCOPE, phrase, limit=100)
    assert edition in {h['edition_id'] for h in hits}
    verify(db, hits, originals)


@pytest.mark.parametrize('query', GOLD['queries'], ids=lambda q: q['language'] + ':' + q['text'])
def test_active_gold_sources_not_quality_threshold(active_db, query):
    db, originals = active_db
    hits = search_active(db, 'selected', SCOPE, query['text'], limit=100)
    # Empty hits do not prove source fidelity; exact controls above require hits.
    # Relevance quality is measured separately, not asserted to pass here.
    verify(db, hits, originals)


@pytest.mark.parametrize('query', ['historical archive marker', 'foreign workspace marker',
                                  'excluded edition marker'])
def test_active_excluded_sources(active_db, query):
    db, _ = active_db
    assert search_active(db, 'selected', SCOPE, '"' + query + '"') == []


def test_active_empty_scope(active_db):
    db, _ = active_db
    assert search_active(db, 'selected', {}, 'water') == []


def test_active_cancelled(active_db):
    db, _ = active_db
    with pytest.raises(TimeoutError):
        search_active(db, 'selected', SCOPE, 'water', cancelled=lambda: True)

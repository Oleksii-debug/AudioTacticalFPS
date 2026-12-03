"""Synthetic SQLite active-page scale and isolation; no model or installed app."""
from contextlib import closing
from hashlib import sha256
import sqlite3
from time import perf_counter

import pytest
from carr_library.search.thematic import search_active


LANGUAGES = [
    ('uk', 'залізничний міст', 'залізничний', 'міст', 'орхідея', 'Каталог мінералів.'),
    ('en', 'railway bridge', 'railway', 'bridge', 'orchid', 'Mineral catalogue.'),
    ('sk', 'železničný most', 'železničný', 'most', 'orchidea', 'Katalóg minerálov.'),
]


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


def database():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE active_page(id, workspace, edition, revision, asset, ordinal, physical, printed, verified, raw, digest)')
    return db


def row(i, text, *, workspace='A', edition='e', revision='r', physical=True):
    return (i, workspace, edition, revision, 'a'*64, i, i if physical else None,
            str(i) if physical else None, int(physical), text, digest(text))


@pytest.mark.parametrize('size', [100, 1000, 5000, 20000])
@pytest.mark.parametrize('lang,phrase,first,second,absent,filler', LANGUAGES, ids=['uk','en','sk'])
def test_active_scope_scale(size, lang, phrase, first, second, absent, filler):
    # The corpus is scoped to 50 editions with unique works. The first 12
    # pages are relevant; other pages include separated concepts but never both.
    with closing(database()) as db:
        data = {}
        def rows():
            for i in range(1, size+1):
                text = (f'{filler} {phrase}. {i}' if i <= 12 else
                        f'{filler} {first if i % 2 else second}. {i}')
                edition = f'e{i % 50}'
                r = row(i, text, edition=edition, physical=i % 2 == 0)
                if i <= 12:
                    data[i] = r
                yield r
        db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows())
        scope = {f'e{i}': f'w{i}' for i in range(50)}
        for query in (f'"{phrase}"', f'{first} {second}', absent):
            start = perf_counter()
            hits = search_active(db, 'A', scope, query, limit=20, timeout=60)
            elapsed = perf_counter() - start
            expected = set() if query == absent else set(data)
            assert {h['page_id'] for h in hits} == expected
            for h in hits:
                r = data[h['page_id']]
                assert h['workspace_id'] == 'A' and h['edition_id'] == r[2]
                assert h['revision_id'] == r[3] and h['asset_sha256'] == r[4]
                assert h['raw_quote'] == r[9][h['start']:h['end']]
                assert h['raw_text_sha256'] == r[10]
                assert h['physical_index'] == r[6]
                assert h['segment_index'] == (None if r[6] else r[5])
                assert h['printed_label'] == r[7] and h['printed_label_verified'] == bool(r[8])
            # Unauthorized records may be corrupt and must not affect BM25 or results.
            poison = (size+1, 'B', 'e1', 'r', 'bad', 1, 1, None, 0, phrase*20, 'bad')
            outside = (size+2, 'A', 'outside', 'r', 'bad', 1, 1, None, 0, phrase*20, 'bad')
            db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', [poison, outside])
            assert search_active(db, 'A', scope, query, limit=20, timeout=60) == hits
            db.execute('DELETE FROM active_page WHERE id > ?', (size,))
            print(f'SCALE {lang} {size} {query!r}: {len(hits)} hits; {elapsed:.6f}s')


@pytest.mark.parametrize('size', [20000, 20001])
def test_empty_page_row_budget(size):
    with closing(database()) as db:
        db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (row(i, '') for i in range(1, size+1)))
        if size == 20000:
            assert search_active(db, 'A', {'e': 'w'}, 'needle', timeout=60) == []
        else:
            with pytest.raises(ValueError, match='budget'):
                search_active(db, 'A', {'e': 'w'}, 'needle', timeout=60)


@pytest.mark.parametrize('count', [500, 501])
def test_edition_scope_budget(count):
    with closing(database()) as db:
        db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (row(i+1, 'needle', edition=f'e{i}') for i in range(count)))
        scope = {f'e{i}': f'w{i}' for i in range(count)}
        if count == 500:
            assert len(search_active(db, 'A', scope, 'needle', limit=100, timeout=60)) == 100
        else:
            with pytest.raises(ValueError, match='budget'):
                search_active(db, 'A', scope, 'needle', timeout=60)

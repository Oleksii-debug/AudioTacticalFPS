"""Full-source V5 import scale qualification on synthetic data only."""
import os
import shutil
import sqlite3
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from collections import Counter

import pytest

from carr_library.application import LibraryApp
from tests.e2e.test_epub_import import write_epub

FORMATS = ('txt', 'pdf', 'docx', 'epub')
PER_FORMAT = 8
BOUNDARY_CHILD = """
import os, sys
from carr_library.application import LibraryApp
root, scope, batch, boundary = sys.argv[1:]
app = LibraryApp(root)
real = app.resume_import
def stop(*args, **kwargs):
    if boundary == 'after':
        result = real(*args, **kwargs)
        assert result['state'] == 'complete', result
    os._exit(73)
app.resume_import = stop
app.run_import_batch(scope, batch)
raise AssertionError('Crash hook was not reached')
"""

def write_source(path, fmt, marker, revision):
    text = f'{marker} source revision {revision}. Ґанок, Čerešňa, café.'
    if fmt == 'txt':
        path.write_bytes(text.encode('utf-8-sig' if revision == 1 else 'utf-8'))
    elif fmt == 'docx':
        from docx import Document
        doc = Document()
        doc.add_paragraph(text)
        doc.core_properties.title = marker
        doc.save(path)
    elif fmt == 'pdf':
        from reportlab.pdfgen.canvas import Canvas
        c = Canvas(str(path), invariant=1)
        c.drawString(72, 700, f'{marker} source revision {revision}')
        c.showPage()
        c.save()
    else:
        write_epub(path, first_text=text)

def test_real_v5_scale_two_libraries_four_collections(tmp_path):
    app = LibraryApp(tmp_path / 'Бібліотека')
    all_originals = {}
    shared = {}
    global_editions = set()
    global_requests = set()
    scopes = []
    for si in range(2):
        ws = app.create_workspace(f'Бібліотека {si}')
        scopes.append(ws)
        for ci in range(2):
            col = app.create_collection(ws, f'Колекція {ci}')
            folder = tmp_path / f'Джерела {si} Č' / f'Колекція {ci}'
            folder.mkdir(parents=True)
            valid = {}
            copies = 0
            for fmt in FORMATS:
                for i in range(PER_FORMAT):
                    revision = i % 2 + 1
                    # One identical original per format in each matching collection.
                    scope_key = 'shared' if i == 0 else f'scope{si}'
                    marker = f'resmark{scope_key}col{ci}{fmt}item{i}'
                    path = folder / f'{fmt}-джерело-{i:02d}-версія-{revision}.{fmt}'
                    if i == 0 and si == 1:
                        path.write_bytes(shared[(ci, fmt)])
                    else:
                        write_source(path, fmt, marker, revision)
                        if i == 0:
                            shared[(ci, fmt)] = path.read_bytes()
                    data = path.read_bytes()
                    digest = sha256(data).hexdigest()
                    assert digest not in valid
                    valid[digest] = (fmt, marker, data)
                    all_originals[path] = digest
                    if i == 0:
                        dupe = folder / f'копія-{fmt}.{fmt}'
                        shutil.copyfile(path, dupe)
                        all_originals[dupe] = digest
                        copies += 1
            invalid = folder / 'пошкоджено.txt'
            invalid.write_bytes(b'a\x00b')
            all_originals[invalid] = sha256(invalid.read_bytes()).hexdigest()
            plan = app.plan_import_batch(ws, [folder], collections=(col,))
            n = len(valid)
            assert plan['counts']['queued'] == n
            assert plan['counts']['duplicate'] == copies
            assert plan['counts']['rejected'] == 1
            ids = {r['row_id']: tuple(r[k] for k in ('work_id','edition_id','request_id')) for r in plan['rows']}
            if ci == 0:
                boundary = 'before' if si == 0 else 'after'
                child = subprocess.run([sys.executable, '-c', BOUNDARY_CHILD, str(app.root), ws, plan['batch_id'], boundary],
                                       timeout=180, check=False)
                assert child.returncode == 73
                app = LibraryApp(app.root)
                assert len(app.browse(ws, collection=col, limit=500)) == (0 if boundary=='before' else 1)
            else:
                stopped = False
                def progress(batch):
                    nonlocal stopped
                    if batch['counts']['complete'] >= 3:
                        stopped = True
                partial = app.run_import_batch(ws, plan['batch_id'], cancelled=lambda: stopped, progress=progress)
                assert partial['state']=='paused' and partial['counts']['complete']==3
                app = LibraryApp(app.root)
            final = app.run_import_batch(ws, plan['batch_id'])
            assert final['counts']['complete'] == n, [(r['file'],r['state'],r.get('message')) for r in final['rows'] if r['state'] not in ('complete','duplicate','rejected')]
            assert final['counts']['duplicate'] == copies and final['counts']['rejected'] == 1
            assert {r['row_id']: tuple(r[k] for k in ('work_id','edition_id','request_id')) for r in final['rows']} == ids
            replay = app.run_import_batch(ws, plan['batch_id'])
            assert replay['rows'] == final['rows']
            books = {b.asset:b for b in app.browse(ws, collection=col, limit=500)}
            assert set(books) == set(valid)
            for row in final['rows']:
                if row['state'] != 'complete':
                    continue
                digest = row['manifest']['sha256']
                fmt, marker, original = valid[digest]
                assert row['result']['isolated'] is True
                assert row['edition_id'] == books[digest].edition_id
                assert row['edition_id'] not in global_editions
                assert row['request_id'] not in global_requests
                global_editions.add(row['edition_id'])
                global_requests.add(row['request_id'])
                assert app.assets.resolve(digest).read_bytes() == original
                hit, = app.search(ws, marker, collection=col)
                assert marker in app.preview(ws, hit.ref, hit.revision)
                assert hit.revision == row['result']['id']
                if fmt == 'txt':
                    assert hit.verified and app.copy(ws, hit.ref, hit.revision, 'quote') == marker
                else:
                    assert not hit.verified
                    with pytest.raises(ValueError, match='unverified'):
                        app.copy(ws, hit.ref, hit.revision, 'quote')
                with app.read(ws) as db:
                    pages = db.execute('SELECT raw,digest FROM page WHERE revision=? ORDER BY ordinal', (hit.revision,)).fetchall()
                    assert pages and any(marker in p['raw'] for p in pages)
                    assert all(sha256(p['raw'].encode('utf-8')).hexdigest() == p['digest'] for p in pages)
                if si == 1 and 'scope1' in marker:
                    assert app.search(scopes[0], marker) == ()
            print(f'RES10 SCALE scope={si} collection={ci} published={n} duplicates={copies} rejected=1', flush=True)
        assert len(app.browse(ws, limit=500)) == 2*len(FORMATS)*PER_FORMAT
    assert len(global_editions) == len(global_requests) == 128
    assert len(all_originals) == 148
    assert all(sha256(path.read_bytes()).hexdigest() == digest for path,digest in all_originals.items())
    with app.read(scopes[0]) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 128
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 128
    print('RES10 SCALE final: 128 publications; 148 original hashes; 2 process exits; 2 pause/resume; 4 replayed batches; 128 exact markers; 128 distinct request and edition identities', flush=True)

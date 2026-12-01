"""Synthetic full-source V5 batch recovery across real process exits."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile, ZIP_STORED

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest import worker


def epub_bytes(marker):
    archive = BytesIO()
    with ZipFile(archive, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
        z.writestr('META-INF/container.xml',
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/>'
            '</rootfiles></container>')
        z.writestr('OPS/book.opf',
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Study book</dc:title>'
            '<dc:language>uk</dc:language></metadata><manifest>'
            '<item id="c" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="n" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '</manifest><spine><itemref idref="c"/></spine></package>')
        z.writestr('OPS/chapter.xhtml',
            '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            f'<h1 id="begin">Study</h1><p>{marker} Ґанок ľalia.</p></body></html>')
        z.writestr('OPS/nav.xhtml',
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            '<body><nav epub:type="toc"><ol><li><a href="chapter.xhtml#begin">Study</a></li>'
            '</ol></nav></body></html>')
    return archive.getvalue()


def create_corpus(folder, per_kind):
    from docx import Document
    from reportlab.pdfgen.canvas import Canvas
    folder.mkdir()
    specimens = {}
    for kind in ('txt', 'pdf', 'docx', 'epub'):
        for index in range(per_kind):
            marker = f'sourceid{kind}{index:02d}'
            # The first queued path is TXT, for a verified publication witness.
            prefix = {'txt': '00', 'pdf': '10', 'docx': '20', 'epub': '30'}[kind]
            path = folder / f'{prefix}-{index:02d}-Джерело ľ.{kind}'
            if kind == 'txt':
                path.write_bytes(f'{marker} Ґанок ľalia.\r\nSecond line.'.encode('utf-8'))
            elif kind == 'pdf':
                canvas = Canvas(str(path), invariant=1)
                canvas.drawString(72, 700, marker + ' original PDF text.')
                canvas.save()
            elif kind == 'docx':
                doc = Document()
                doc.add_paragraph(marker + ' Ґанок ľalia.')
                doc.save(path)
            else:
                path.write_bytes(epub_bytes(marker))
            specimens[path.name] = (marker, kind, path.read_bytes())
    for name in ('00-00-Джерело ľ.txt', '30-00-Джерело ľ.epub'):
        shutil.copyfile(folder / name, folder / ('zz-duplicate-' + name))
    (folder / 'zz-bad.pdf').write_bytes(b'not a PDF')
    (folder / 'zz-bad.epub').write_bytes(b'not a ZIP')
    return specimens


# The trusted child runs the real application and exits at a precise durable
# batch boundary. Only the scheduling hook is injected; extraction, retention,
# journal preparation, native worker and catalog publication stay production.
CHILD = """
import json, os, sys
from pathlib import Path
from carr_library.application import LibraryApp
root, workspace, batch, boundary, witness = sys.argv[1:]
app = LibraryApp(root)
resume = app.resume_import
def stop(*args, **kwargs):
    record = {'request': args[1], 'boundary': boundary}
    if boundary == 'after':
        actual = resume(*args, **kwargs)
        assert actual['state'] == 'complete', actual
        record['result'] = actual
    with Path(witness).open('x', encoding='utf-8') as stream:
        json.dump(record, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os._exit(73)
app.resume_import = stop
app.run_import_batch(workspace, batch)
raise AssertionError('The expected boundary was not reached.')
"""


def crash_batch(app, workspace, batch, boundary, witness):
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / 'src'), str(root))))
    process = subprocess.run([sys.executable, '-B', '-c', CHILD,
        str(app.root), workspace, batch, boundary, str(witness)],
        cwd=root, env=env, capture_output=True, timeout=180)
    assert process.returncode == 73, (process.returncode, process.stdout, process.stderr)
    return json.loads(witness.read_text(encoding='utf-8'))


def identities(batch):
    return {row['row_id']: tuple(row[key] for key in ('request_id', 'work_id', 'edition_id'))
            for row in batch['rows']}


@pytest.mark.parametrize('per_kind', [4, 32])
def test_mixed_corpus_v5_real_exit_recovery_and_workspace_isolation(tmp_path, per_kind):
    expected_count = per_kind * 4
    source_a = tmp_path / 'Матеріали А'
    specimens = create_corpus(source_a, per_kind)
    source_b = tmp_path / 'Матеріали Б'
    shutil.copytree(source_a, source_b)
    app = LibraryApp(tmp_path / 'Сховище ґ')
    a = app.create_workspace('Library A')
    b = app.create_workspace('Library B')
    scopes = ((a, source_a, 'before'), (b, source_b, 'after'))
    requests = {}
    original_digests = {name: sha256(value[2]).hexdigest()
                        for name, value in specimens.items()}
    for workspace, folder, boundary in scopes:
        collection = app.create_collection(workspace, 'Selected documents')
        all_before = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
        plan = app.plan_import_batch(workspace, [folder], collections=(collection,))
        assert plan['counts']['queued'] == expected_count, plan['counts']
        assert plan['counts']['duplicate'] == plan['counts']['rejected'] == 2, plan['counts']
        assert app.browse(workspace) == ()
        witness = crash_batch(app, workspace, plan['batch_id'], boundary,
                              tmp_path / (boundary + '.json'))
        requests[workspace] = witness['request']
        app = LibraryApp(app.root)
        staged = json.loads((app.root / 'import-batches' / (plan['batch_id'] + '.json')).read_text(encoding='utf-8'))
        running = [row for row in staged['rows'] if row['state'] == 'running']
        assert len(running) == 1 and running[0]['request_id'] == witness['request']
        assert len(app.browse(workspace)) == (1 if boundary == 'after' else 0)
        moved = None
        if boundary == 'after':
            original = Path(running[0]['source'])
            moved = tmp_path / ('preserved-' + original.name)
            original.rename(moved)
            assert sha256(moved.read_bytes()).hexdigest() == all_before[original.name]
        recovered = app.run_import_batch(workspace, plan['batch_id'])
        assert recovered['counts']['complete'] == expected_count, recovered['counts']
        assert recovered['counts']['duplicate'] == recovered['counts']['rejected'] == 2
        assert identities(recovered) == identities(plan)
        if boundary == 'after':
            row = next(row for row in recovered['rows'] if row['request_id'] == witness['request'])
            assert row['result']['id'] == witness['result']['id']
        again = app.run_import_batch(workspace, plan['batch_id'])
        assert identities(again) == identities(plan)
        assert again['counts'] == recovered['counts']
        books = app.browse(workspace, collection=collection, limit=500)
        assert len(books) == expected_count
        assert {book.asset for book in books} == set(original_digests.values())
        for name, (marker, kind, data) in specimens.items():
            digest = original_digests[name]
            assert app.assets.resolve(digest).read_bytes() == data
            hits = app.search(workspace, marker, collection=collection)
            assert len(hits) == 1, (name, hits)
            hit = hits[0]
            assert hit.verified is (kind == 'txt')
            if kind == 'txt':
                assert app.copy(workspace, hit.ref, hit.revision, 'quote') == marker
            else:
                with pytest.raises(ValueError):
                    app.copy(workspace, hit.ref, hit.revision, 'quote')
        with app.read(workspace) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == 5
            for table in ('revision', 'active', 'catalog_edition', 'catalog_membership'):
                assert db.execute(f'SELECT count(*) FROM {table} WHERE workspace=?',
                                  (workspace,)).fetchone()[0] == expected_count, table
            assert db.execute('SELECT count(*) FROM import_publication p JOIN revision r '
                'ON p.revision=r.id WHERE r.workspace=?', (workspace,)).fetchone()[0] == expected_count
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
        for name, digest in all_before.items():
            path = folder / name
            if not path.exists():
                assert moved is not None and moved.name == 'preserved-' + name
                path = moved
            assert sha256(path.read_bytes()).hexdigest() == digest
        other = b if workspace == a else a
        with pytest.raises(ValueError, match='another library'):
            app.resume_import(other, witness['request'])
    assert len(app.browse(a, limit=500)) == len(app.browse(b, limit=500)) == expected_count
    assert {book.asset for book in app.browse(a, limit=500)} == {book.asset for book in app.browse(b, limit=500)}
    assert requests[a] != requests[b]

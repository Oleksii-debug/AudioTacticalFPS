"""Actual application batch workers, two scopes and retained-source proof."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from time import monotonic

from docx import Document
from pypdf import PdfReader, PdfWriter
import pytest
from reportlab.pdfgen.canvas import Canvas

from carr_library.application import LibraryApp
from tests.e2e.test_epub_import import write_epub


def make_corpus(folder):
    originals = {}
    for i in range(6):
        for kind in ('txt', 'pdf', 'docx', 'epub'):
            path = folder / f'{i:02}-{kind}-Ґанок-ž.{kind}'
            marker = f'res10marker{kind}{i:03}'
            text = f'{marker} Synthetic railway evidence.'
            if kind == 'txt':
                path.write_text(text + ' Ґанок їжак ž', encoding='utf-8')
            elif kind == 'pdf':
                canvas = Canvas(str(path), invariant=1)
                canvas.drawString(40, 700, text)
                canvas.save()
            elif kind == 'docx':
                doc = Document()
                doc.add_paragraph(text + ' Ґанок їжак ž')
                doc.save(path)
            else:
                write_epub(path, first_text=text + ' Ґанок їжак ž')
            originals[path.name] = (marker, kind, sha256(path.read_bytes()).hexdigest())
    assert len({v[2] for v in originals.values()}) == len(originals) == 24
    copyfile(folder / '00-txt-Ґанок-ž.txt', folder / 'zz-duplicate.txt')
    (folder / 'zz-corrupt.docx').write_bytes(b'PK\x03\x04broken')
    with (folder / 'zz-encrypted.pdf').open('wb') as out:
        writer = PdfWriter()
        writer.append_pages_from_reader(PdfReader(folder / '00-pdf-Ґанок-ž.pdf'))
        writer.encrypt('synthetic-password')
        writer.write(out)
    return originals


def ids(batch):
    return [(row['row_id'], row['work_id'], row['edition_id'], row['request_id'])
            for row in batch['rows']]


def test_two_libraries_mixed_batch_pause_resume_and_exact_source(tmp_path):
    started = monotonic()
    folder = tmp_path / 'Матеріали-ž'
    folder.mkdir()
    originals = make_corpus(folder)
    inputs = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    app = LibraryApp(tmp_path / 'Бібліотека')
    scopes = [app.create_workspace('Перша бібліотека'), app.create_workspace('Druhá knižnica')]
    collections = [(app.create_collection(scope, 'Перша'), app.create_collection(scope, 'Druhá'))
                   for scope in scopes]
    n = len(originals)
    for index, (scope, cols) in enumerate(zip(scopes, collections)):
        plan = app.plan_import_batch(scope, [folder], collections=cols)
        assert plan['counts']['duplicate'] == 1
        if index == 0:
            pause = False
            def progress(batch):
                nonlocal pause
                pause = batch['counts']['complete'] >= 6
            partial = app.run_import_batch(scope, plan['batch_id'],
                                           cancelled=lambda: pause, progress=progress)
            assert partial['state'] == 'paused' and partial['counts']['complete'] == 6
            assert app.browse(scopes[1]) == ()
            app = LibraryApp(app.root)
        final = app.run_import_batch(scope, plan['batch_id'])
        assert ids(final) == ids(plan)
        assert final['counts']['complete'] == n
        assert final['counts']['duplicate'] == 1
        assert final['counts']['rejected'] + final['counts']['failed'] == 2
        for row in final['rows']:
            if row['state'] != 'complete':
                continue
            marker, kind, digest = originals[Path(row['source']).name]
            assert row['result']['isolated'] is True
            assert row['result']['verified'] is (kind == 'txt')
            assert sha256(app.assets.resolve(digest).read_bytes()).hexdigest() == digest
            hit, = app.search(scope, marker, collection=cols[0])
            assert hit.verified is (kind == 'txt')
            assert marker in app.preview(scope, hit.ref, hit.revision)
            if kind == 'txt':
                assert app.copy(scope, hit.ref, hit.revision, 'quote') == marker
            else:
                with pytest.raises(ValueError, match='unverified'):
                    app.copy(scope, hit.ref, hit.revision, 'quote')
        assert all(len(app.browse(scope, collection=col)) == n for col in cols)
        replay = app.run_import_batch(scope, plan['batch_id'])
        assert replay['rows'] == final['rows']
        with app.read(scope) as db:
            for table, count in (('catalog_edition', n), ('catalog_work', n),
                                 ('revision', n), ('catalog_membership', 2 * n)):
                assert db.execute('SELECT count(*) FROM ' + table + ' WHERE workspace=?',
                                  (scope,)).fetchone()[0] == count
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()} == inputs
    print(f'Mixed corpus: {n} unique originals, {2*n} worker imports, 4 collections, '
          f'elapsed={monotonic()-started:.3f}s')

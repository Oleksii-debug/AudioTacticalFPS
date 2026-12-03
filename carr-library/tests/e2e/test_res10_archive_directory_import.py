"""Actual current-schema import admission, failure replay and exact source continuity."""
from hashlib import sha256
from pathlib import Path
import struct
from shutil import copyfile

from docx import Document
import pytest

from carr_library.application import LibraryApp
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
from tests.e2e.test_epub_import import write_epub


def corrupt_count(original, damaged):
    data = bytearray(original.read_bytes())
    end = data.rfind(b'PK\x05\x06')
    assert end >= 0
    count, = struct.unpack_from('<H', data, end + 10)
    assert 1 < count < 0xffff
    struct.pack_into('<HH', data, end + 8, count - 1, count - 1)
    damaged.write_bytes(data)


def test_archive_directory_rejection_and_v5_retry(tmp_path):
    folder = tmp_path / 'Матеріали-ž'
    folder.mkdir()
    docx = folder / '01-Ґанок.docx'
    epub = folder / '02-ľščť.epub'
    document = Document()
    document.add_paragraph('Res10docxmarker Ґанок їжак.')
    document.save(docx)
    write_epub(epub, first_text='Res10epubmarker Knižnica ľščť.')
    damaged = [folder / '03-пошкоджено.docx', folder / '04-пошкоджено.epub']
    for original, bad in zip((docx, epub), damaged):
        corrupt_count(original, bad)
    duplicate = folder / '05-дублікат.docx'
    copyfile(docx, duplicate)
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    app = LibraryApp(tmp_path / 'Бібліотеки')
    scopes = [app.create_workspace('Перша'), app.create_workspace('Druhá')]
    collections = [tuple(app.create_collection(scope, name)
                         for name in ('Тема', 'Knižnica')) for scope in scopes]

    def count_publications(scope, expected):
        with app.read(scope) as db:
            assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            assert db.execute('SELECT count(*) FROM revision WHERE workspace=?',
                              (scope,)).fetchone()[0] == expected
            assert db.execute('SELECT count(*) FROM import_publication p '
                              'JOIN revision r ON r.id=p.revision WHERE r.workspace=?',
                              (scope,)).fetchone()[0] == expected

    for scope, cols in zip(scopes, collections):
        for bad in damaged:
            result = app.import_file(scope, bad, collections=cols)
            assert result['state'] == 'failed' and result['isolated'] is True, result
            app = LibraryApp(app.root)
            replay = app.resume_import(scope, result['request_id'])
            assert replay['state'] == 'failed', replay
            assert replay['request_id'] == result['request_id']
            assert app.browse(scope) == ()
            count_publications(scope, 0)
        plan = app.plan_import_batch(scope, [folder], collections=cols)
        assert plan['counts']['rejected'] == 2, plan
        assert plan['counts']['duplicate'] == 1, plan
        stopped = False

        def progress(batch):
            nonlocal stopped
            stopped = batch['counts']['complete'] >= 1

        partial = app.run_import_batch(scope, plan['batch_id'],
                                       cancelled=lambda: stopped, progress=progress)
        assert partial['state'] == 'paused' and partial['counts']['complete'] == 1
        app = LibraryApp(app.root)
        finished = app.run_import_batch(scope, plan['batch_id'])
        assert finished['counts']['complete'] == 2, finished
        assert finished['counts']['rejected'] == 2
        assert finished['counts']['duplicate'] == 1
        assert app.run_import_batch(scope, plan['batch_id'])['rows'] == finished['rows']
        expected = {r['edition_id'] for r in finished['rows'] if r['state'] == 'complete'}
        assert len(expected) == 2
        for collection in cols:
            assert {r.edition_id for r in app.browse(scope, collection=collection)} == expected
        for source, marker in ((docx, 'Res10docxmarker'), (epub, 'Res10epubmarker')):
            hit, = app.search(scope, marker, collection=cols[0])
            assert hit.edition_id in expected and not hit.verified
            assert marker in app.preview(scope, hit.ref, hit.revision)
            with pytest.raises(ValueError, match='unverified'):
                app.copy(scope, hit.ref, hit.revision, 'quote')
            digest = hashes[source.name]
            assert sha256(app.assets.resolve(digest).read_bytes()).hexdigest() == digest
        count_publications(scope, 2)
        print(f'V{CURRENT_SCHEMA_VERSION} archive scope {scope}: two rejected, two published, exact replay')
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()} == hashes

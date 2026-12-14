"""Synthetic historical real Zotero returns, exercised on exact newer first-party wheel.

No new native Zotero/Word invocation. No user data, network, or model calls.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import os
import shutil
from zipfile import ZipFile

import pytest
from carr_library.application import LibraryApp
from carr_library.ui.academic_library_dialog import AcademicController
from carr_library.research.academic_library import AcademicLibrary
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.citations.documents import read_citation_docx

ARCHIVE = Path(os.environ['RES_ZOTERO_ARCHIVE'])
ARCHIVE_SHA = 'f6417b920290f55c0c50ecebe1875983377e0e917912a26685e4d5363392564b'
PREFIXES = ('zotero-references', 'roundtrip/zotero-restored-references',
            'zotero-sources', 'roundtrip/zotero-restored-sources')
FORMATS = {'ris': ('ris', 'export.ris'), 'csl-json': ('csljson', 'export.csl.json')}
TITLE = 'Архів і дослідження — Archive and research'


def digest(data):
    return sha256(data).hexdigest()


def payload(prefix, format):
    key, name = FORMATS[format]
    assert digest(ARCHIVE.read_bytes()) == ARCHIVE_SHA
    with ZipFile(ARCHIVE) as z:
        assert len(z.namelist()) == len(set(z.namelist())) == 105
        assert z.testzip() is None
        proof = json.loads(z.read(prefix + '/proof.json'))
        assert proof['status'] == 'PASS'
        data = z.read(prefix + '/' + name)
        for directory in (prefix, prefix + '/reopened'):
            record = json.loads(z.read(directory + '/exports.json'))[key]
            assert (record['file'], record['bytes'], record['sha256']) == (name, len(data), digest(data))
            assert z.read(directory + '/' + name) == data
        return data


def snapshot_tree(root):
    return {p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()}


def db_state(app):
    with app.read() as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return tuple(db.iterdump())


@pytest.mark.parametrize('prefix', PREFIXES)
@pytest.mark.parametrize('format', tuple(FORMATS))
def test_original_external_return_with_restore_and_isolation(tmp_path, prefix, format):
    data = payload(prefix, format)
    root = tmp_path / 'library'
    app = LibraryApp(root)
    ws = app.create_workspace('Returned references')
    foreign = app.create_workspace('Separate library')
    c = AcademicController(app, ws)
    other = AcademicController(app, foreign)
    before = db_state(app)
    preview = c.preview(data, format)
    assert preview.source_sha256 == digest(data)
    assert len(preview.entries) == 2
    assert db_state(app) == before
    with pytest.raises(ValueError):
        other.import_selected(preview, [0, 1])
    with pytest.raises(ValueError):
        c.import_selected(preview, [0, 0])
    assert db_state(app) == before
    result = c.import_selected(preview, [0, 1])
    assert len(set(result.imported_ids)) == 2
    rows = c.list()
    assert len(rows) == 2 and not other.list()
    assert all(r.title == TITLE and r.edition_id is None for r in rows)
    assert not app.browse(ws) and not app.search(ws, 'Archive')
    if 'references' in prefix:
        assert {r.edition for r in rows} == {'1', '2'}
        assert {r.year for r in rows} == {'2001', '2002'}
        assert all(r.publisher == 'Synthetic Open Research Press' and r.item_type == 'book' for r in rows)
        assert all('Koval' in r.authors[0] and 'Olena' in r.authors[0] for r in rows)
        assert {r.pages for r in rows} == ({'100-125', '200-245'} if format == 'ris' else {''})
        again = c.preview(data, format)
        repeat = c.import_selected(again, [0, 1], skip_duplicates=True)
        assert not repeat.imported_ids and repeat.skipped_indices == (0, 1)
        assert c.list() == rows
    # Exercise exact changed selected-export preflight and preserve order.
    exports = {}
    with app.read(ws) as db:
        svc = AcademicLibrary(db, ws)
        for fmt in ('ris', 'csl-json', 'bibtex'):
            exports[fmt] = svc.export(tuple(reversed(result.imported_ids)), format=fmt)
        with pytest.raises(ValueError):
            svc.export((result.imported_ids[0], '0' * 32), format='ris')
    assert 'Archive' in exports['ris']
    with app.read(foreign) as db:
        with pytest.raises(ValueError):
            AcademicLibrary(db, foreign).export(result.imported_ids, format='ris')
    backup = tmp_path / 'backup'
    receipt = app.backup(backup)
    assert verify_backup(backup, receipt)
    original_backup = snapshot_tree(backup)
    shutil.rmtree(root)
    restored_root = tmp_path / 'restored'
    restore_backup(backup, restored_root, receipt)
    reopened = LibraryApp(restored_root)
    rc = AcademicController(reopened, ws)
    assert rc.list() == rows
    assert not AcademicController(reopened, foreign).list()
    assert not reopened.browse(ws) and not reopened.search(ws, 'Archive')
    with reopened.read(ws) as db:
        svc = AcademicLibrary(db, ws)
        for fmt, expected in exports.items():
            assert svc.export(tuple(reversed(result.imported_ids)), format=fmt) == expected
    assert snapshot_tree(backup) == original_backup
    db_state(reopened)
    assert digest(ARCHIVE.read_bytes()) == ARCHIVE_SHA


@pytest.mark.parametrize('name', ('citation-snapshot.docx', 'edited-citations.docx',
                                 'reopened-citations.docx', 'restored-citations.docx'))
def test_original_word_snapshot_is_inert_and_bad_archive_refused(tmp_path, name):
    with ZipFile(ARCHIVE) as z:
        data = z.read('roundtrip/exports/' + name)
    path = tmp_path / name
    path.write_bytes(data)
    result = read_citation_docx(path)
    assert result['quotation_verified'] is False
    assert result['visible_edits_verified'] is False
    assert len(result['citation_ids']) == len(set(result['citation_ids']))
    assert result['citation_ids']
    assert path.read_bytes() == data
    corrupted = tmp_path / 'bad.docx'
    with ZipFile(BytesIO(data)) as original, ZipFile(corrupted, 'w') as new:
        for info in original.infolist():
            new.writestr(info, original.read(info))
        # Distinct harmless sentinel duplicate entries exercise the archive's
        # ambiguity rejection before the embedded snapshot is admitted.
        new.writestr('duplicate-sentinel.txt', 'one')
        with pytest.warns(UserWarning):
            new.writestr('duplicate-sentinel.txt', 'two')
    with pytest.raises(ValueError, match='ambiguous archive entry'):
        read_citation_docx(corrupted)
    assert read_citation_docx(path) == result
    assert path.read_bytes() == data

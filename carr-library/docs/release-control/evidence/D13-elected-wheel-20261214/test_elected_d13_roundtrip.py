"""Bounded local qualification of exact elected first-party wheel; synthetic only."""
from dataclasses import asdict
from hashlib import sha256
import shutil

import pytest
from carr_library.application import LibraryApp
from carr_library.ui.academic_library_dialog import AcademicController
from carr_library.library_backup import restore_backup, verify_backup, RestoreError

SECRET = 'SYNTHETIC-NOTE-DO-NOT-EXPORT-RES13-20261214'
FORMATS = ('ris', 'csl-json', 'bibtex')

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def inventory(path):
    return {str(p.relative_to(path)): digest(p) for p in path.rglob('*') if p.is_file()}

@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    w = app.create_workspace('Synthetic academic library')
    other = app.create_workspace('Separate library')
    topic = app.create_topic(w, 'Exact synthetic evidence')
    controller = AcademicController(app, w)
    originals = tmp_path / 'originals'
    originals.mkdir()
    records = []
    for number in (1, 2):
        marker = f'ArchiveEvidenceEdition{number}'
        p = originals / f'edition-{number}.txt'
        p.write_text(f'Synthetic edition {number}.\n{marker}: Незмінна цитата.\n', encoding='utf-8')
        asset_hash = digest(p)
        edition_id = sha256(f'res13-elected-edition-{number}'.encode()).hexdigest()[:32]
        got = app.import_file(w, p, title='Архів і дослідження — Archive and research', authors=('Koval, Olena',), edition=str(number), language='uk', edition_id=edition_id)
        assert got['state'] == 'complete' and got['verified'] is True, got
        values = controller.from_book(edition_id)
        values.update(year=str(2000 + number), publisher='Synthetic Research Press', pages='100-125' if number == 1 else '200-245', notes=SECRET)
        row = controller.create(values)
        assert row.edition == str(number)
        hit, = app.search(w, marker, edition_id=edition_id)
        assert hit.verified and hit.quote == marker and hit.edition_id == edition_id
        assert app.copy(w, hit.ref, hit.revision, 'quote') == marker
        saved = app.save_hit(w, topic, hit.ref, hit.revision, note=SECRET)
        records.append((edition_id, got['id'], asset_hash, marker, hit, saved))
    return app, w, other, topic, controller, originals, records

def exports(app, w, topic):
    c = AcademicController(app, w)
    result = {fmt: c.export(format=fmt) for fmt in FORMATS}
    for fmt in ('ris', 'bibtex'):
        val = app.export_topic(w, topic, format=fmt)
        assert SECRET not in val
        assert 'ArchiveEvidenceEdition1' not in val and 'ArchiveEvidenceEdition2' not in val
        result['topic-' + fmt] = val
    assert 'Source locator: Segment 1 (unpaginated)' in result['topic-ris']
    for value in result.values():
        assert SECRET not in value
    return result

def test_two_editions_reopen_and_actual_restore(library, tmp_path):
    app,w,other,topic,c,originals,records = library
    before = [asdict(x) for x in app.evidence(w, topic)]
    payload = exports(app, w, topic)
    assert len(before) == 2
    reopened = LibraryApp(app.root)
    assert exports(reopened,w,topic) == payload
    assert [asdict(x) for x in reopened.evidence(w,topic)] == before
    backup = tmp_path/'backup'
    receipt = reopened.backup(backup)
    manifest = verify_backup(backup, receipt)
    assert len(manifest['assets']) == 2
    inv = inventory(backup)
    shutil.rmtree(app.root)
    shutil.rmtree(originals)
    restored = LibraryApp(restore_backup(backup, tmp_path/'restored', receipt))
    assert exports(restored,w,topic) == payload
    assert [asdict(x) for x in restored.evidence(w,topic)] == before
    for edition,revision,asset,marker,_,_ in records:
        hit, = restored.search(w,marker,edition_id=edition)
        assert hit.verified and hit.revision == revision and hit.quote == marker
        assert restored.copy(w,hit.ref,hit.revision,'quote') == marker
        assert digest(restored.assets.resolve(asset)) == asset
    with restored.read(w) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert inventory(backup) == inv

def test_cross_workspace_and_wrong_revision_rejected(library):
    app,w,other,topic,c,originals,records = library
    _,revision,asset,marker,hit,_ = records[0]
    before = [asdict(x) for x in app.evidence(w,topic)]
    for scope,rev in ((other,revision),(w, 'f'*32)):
        with pytest.raises((ValueError, KeyError, PermissionError, LookupError)):
            app.copy(scope,hit.ref,rev,'quote')
        with pytest.raises((ValueError, KeyError, PermissionError, LookupError)):
            app.save_hit(scope,topic,hit.ref,rev,note='wrong authority')
    assert [asdict(x) for x in app.evidence(w,topic)] == before
    assert app.copy(w,hit.ref,revision,'quote') == marker

@pytest.mark.parametrize("subdir", ["originals", "pending/originals"])
def test_corrupt_backup_rejected_then_clean_retry(library,tmp_path,subdir):
    app,w,other,topic,c,originals,records = library
    before = [asdict(x) for x in app.evidence(w,topic)]
    good = tmp_path/'good'
    receipt = app.backup(good)
    verify_backup(good,receipt)
    inv = inventory(good)
    bad = tmp_path/'corrupt'
    shutil.copytree(good,bad)
    # Alter one retained original by a single byte without changing its size.
    asset_hash = records[0][2]
    candidates = [p for p in (bad/subdir).iterdir() if p.is_file() and digest(p)==asset_hash]
    assert len(candidates)==1
    p=candidates[0]
    value=p.read_bytes(); p.write_bytes(bytes([value[0]^1])+value[1:])
    assert p.stat().st_size==len(value)
    corrupt_before=inventory(bad)
    with pytest.raises((ValueError, RestoreError, OSError)):
        verify_backup(bad,receipt)
    target=tmp_path/'retry'
    with pytest.raises((ValueError, RestoreError, OSError)):
        restore_backup(bad,target,receipt)
    assert not target.exists()
    assert inventory(bad)==corrupt_before
    assert inventory(good)==inv
    shutil.rmtree(app.root)
    shutil.rmtree(originals)
    restored=LibraryApp(restore_backup(good,target,receipt))
    assert [asdict(x) for x in restored.evidence(w,topic)]==before
    for edition,revision,asset,marker,_,_ in records:
        hit,=restored.search(w,marker,edition_id=edition)
        assert hit.verified and hit.revision==revision and restored.copy(w,hit.ref,hit.revision,'quote')==marker
    assert inventory(good)==inv

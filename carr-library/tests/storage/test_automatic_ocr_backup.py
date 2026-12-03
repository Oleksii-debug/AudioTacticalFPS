"""Canonical full/pending recovery of explicit automatic OCR configuration.

Real retained bytes, journals, archives and resumed owners are exercised here.
The review-status fixture below models only an OCR candidate; recognition and
language quality belong to the separate actual engine acceptance suite.
"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.intake import snapshot
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.ingest import batch_scan, pipeline, worker
from carr_library.ingest.pipeline import canonical
from carr_library.library_backup import create_backup, restore_backup, verify_backup

from .test_pending_backup import _snapshot, _restore


helpers = runpy.run_path(str(Path(__file__).parents[1] / 'ingest' /
                             'test_automatic_ocr_persistence.py'))
metadata = helpers['metadata']
native_pdf = helpers['native_pdf']
invalid_configuration = helpers['invalid_configuration']


def tree_bytes(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob('*') if path.is_file()}


def prepared(tmp_path, *, automatic=True):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Passive OCR recovery')
    source = tmp_path / 'original.txt'
    source.write_bytes('Original railway evidence.\r\nУкраїнський рядок.'.encode('utf-8'))
    selected = metadata()
    config = Config(automatic_languages=automatic)
    request = worker.prepare_request(app.root, workspace, source, selected, config,
        expected_manifest=snapshot(source.parent, source.name).manifest())
    return app, workspace, source, selected, config, request


def archive(app, tmp_path, family):
    if family == 'full':
        folder = tmp_path / 'full-backup'
        digest = create_backup(app, folder)
        assert verify_backup(folder, digest)['version'] == 5
        return folder, digest
    return _snapshot(app, tmp_path, name='pending-backup')


def restored_from(folder, receipt, tmp_path, family):
    if family == 'full':
        return LibraryApp(restore_backup(folder, tmp_path / 'restored', receipt))
    result, _ = _restore(folder, receipt, tmp_path)
    return result


@pytest.mark.parametrize('automatic', [False, True], ids=['manual-nine', 'automatic-ten'])
@pytest.mark.parametrize('family', ['full', 'pending'])
def test_actual_backup_rebinds_choice_without_starting_import_and_real_resume_keeps_receipt(
        tmp_path, monkeypatch, automatic, family):
    app, workspace, source, _, config, planned = prepared(tmp_path, automatic=automatic)
    raw = source.read_bytes()
    folder, receipt = archive(app, tmp_path, family)
    before = tree_bytes(folder)
    source.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *a, **k:
                      pytest.fail('Passive restore must not start a native import.'))
        restored = restored_from(folder, receipt, tmp_path, family)
    assert tree_bytes(folder) == before
    rebound = worker.load_request(restored.root, planned['request_id'])
    assert rebound['config'] == planned['config'] == config_dict(config)
    assert rebound['metadata'] == planned['metadata']
    assert rebound['state'] == 'pending' and 'attempt' not in rebound
    retained = Path(rebound['source'])
    assert retained.is_relative_to(restored.root) and retained.read_bytes() == raw
    assert restored.browse(workspace) == ()
    final = restored.resume_import(workspace, planned['request_id'])
    assert final['state'] == 'complete' and final['isolated'] is True, final
    assert final['edition'] == planned['metadata']['edition_id']
    saved = worker.load_request(restored.root, planned['request_id'])
    assert saved['config'] == config_dict(config)
    with restored.read(workspace) as db:
        original_receipt = tuple(db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication').fetchone())
        assert original_receipt[0:2] == (final['id'], planned['request_id'])
    complete_folder = tmp_path / 'completed-backup'
    complete_digest = create_backup(restored, complete_folder)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *a, **k:
                      pytest.fail('Restoring a committed receipt must not relaunch its attempt.'))
        again = LibraryApp(restore_backup(complete_folder, tmp_path / 'again', complete_digest))
    completed = worker.load_request(again.root, planned['request_id'])
    assert completed['config'] == config_dict(config)
    assert 'attempt' not in completed and 'publication_candidate' not in completed
    with again.read(workspace) as db:
        assert tuple(db.execute('SELECT revision,request_id,attempt,sha256 '
                                'FROM import_publication').fetchone()) == original_receipt
    assert again.search(workspace, 'railway')[0].quote == 'railway'
    assert not source.exists() and retained.read_bytes() == raw


@pytest.mark.parametrize('automatic', [False, True], ids=['manual', 'automatic'])
def test_restored_scan_pages_keep_choice_but_cannot_reactivate_external_traversal(
        tmp_path, monkeypatch, automatic):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Historical scan roots')
    selected = tmp_path / 'selected'
    selected.mkdir()
    for index in range(3):
        (selected / (str(index) + '.txt')).write_text(
            'Original saved source ' + str(index), encoding='utf-8')
    config = Config(automatic_languages=automatic)
    first = app.plan_import_batch_page(workspace, [selected], config=config, file_budget=1)
    second = app.continue_import_scan(workspace, first['batch_id'])
    folder = tmp_path / 'backup'
    digest = create_backup(app, folder)
    shutil.rmtree(selected)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *a, **k:
                      pytest.fail('Scan restore must not launch a worker.'))
        restored = LibraryApp(restore_backup(folder, tmp_path / 'restored', digest))
    a = restored.import_batch(workspace, first['batch_id'])
    b = restored.import_batch(workspace, second['batch_id'])
    assert a['config'] == b['config'] == config_dict(config)
    assert not a['scan']['resumable'] and not b['scan']['resumable']
    assert a['scan']['roots'] == first['scan']['roots']
    assert restored.import_requests(workspace) == ()
    monkeypatch.setattr(batch_scan, 'scan_paths_page', lambda *a, **k:
                        pytest.fail('Restored historical roots must stay inactive.'))
    assert restored.continue_import_scan(workspace, a['batch_id'])['batch_id'] == b['batch_id']
    with pytest.raises(ValueError, match='historical only'):
        restored.continue_import_scan(workspace, b['batch_id'])
    for batch in (a, b):
        result = restored.run_import_batch(workspace, batch['batch_id'])
        assert result['counts']['complete'] == 1 and result['counts']['failed'] == 0
        row, = result['rows']
        assert row['result']['isolated'] is True
        request = worker.load_request(restored.root, row['request_id'])
        assert request['config'] == config_dict(config)
        assert Path(request['source']).is_relative_to(restored.root / 'originals')
    assert len(restored.search(workspace, 'saved')) == 2
    assert not selected.exists()


@pytest.mark.parametrize('family', ['full', 'pending'])
def test_restored_opt_in_candidate_still_requires_exact_explicit_review(
        tmp_path, monkeypatch, family):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Review is separate from detection')
    source = native_pdf(tmp_path / 'review-source.pdf')
    raw = source.read_bytes()
    config = Config(automatic_languages=True)
    selected = metadata()
    manifest = snapshot(source.parent, source.name).manifest()
    planned = worker.prepare_request(app.root, workspace, source, selected, config,
                                     expected_manifest=manifest)
    extract = pipeline.extract_page
    def review_candidate(path, physical, chosen):
        # Only candidate classification is modeled. The actual parser supplies
        # the unchanged source text, painted page and provenance identity.
        record = extract(path, physical, chosen)
        assert record['provenance']['method'] == 'native'
        record['status'] = 'review_required'
        record['provenance']['method'] = 'ocr_candidate'
        record['warnings'].append('automatic_language_candidates_require_review')
        return record
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, 'extract_page', review_candidate)
        initial = app._import_file(workspace, source, config=config, **selected,
            _request_id=planned['request_id'], _expected_manifest=manifest)
    assert initial['state'] == 'quarantined' and initial['completed'] == 1
    worker.record_progress(app.root, planned['request_id'], state='quarantined', result=initial)
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        checkpoint = tuple(db.execute('SELECT payload,digest FROM checkpoint '
                                      'WHERE job=?', (initial['id'],)).fetchone())
    record = json.loads(checkpoint[0])
    assert record['provenance']['config'] == config_dict(config)
    assert 'automatic_language_candidates_require_review' in record['warnings']
    folder, receipt = archive(app, tmp_path, family)
    before = tree_bytes(folder)
    source.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *a, **k:
                      pytest.fail('Restoring a candidate is not permission to execute OCR.'))
        restored = restored_from(folder, receipt, tmp_path, family)
    assert tree_bytes(folder) == before and restored.browse(workspace) == ()
    request = worker.load_request(restored.root, planned['request_id'])
    assert request['config'] == config_dict(config) and request['state'] == 'quarantined'
    with restored.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM source_page_review').fetchone()[0] == 0
    review = restored.pending_review(workspace, planned['request_id'])
    assert review['raw_text'] == record['raw_text'] and review['physical'] == 1
    with pytest.raises(ValueError, match='must be confirmed'):
        restored.confirm_import_review(workspace, planned['request_id'], 'Synthetic reviewer',
                                       expected_checksum=review['checksum'])
    assert restored.browse(workspace) == ()
    restored.confirm_import_review(workspace, planned['request_id'], 'Synthetic reviewer',
        confirmed=True, expected_checksum=review['checksum'])
    final = restored.resume_import(workspace, planned['request_id'])
    assert final['state'] == 'complete' and final['isolated'] is True, final
    assert final['id'] == initial['id'] and final['edition'] == initial['edition']
    with closing(sqlite3.connect(restored.root / 'imports.sqlite')) as db:
        assert tuple(db.execute('SELECT payload,digest FROM checkpoint '
                                'WHERE job=?', (final['id'],)).fetchone()) == checkpoint
    hit, = restored.search(workspace, 'railway')
    assert hit.verified and restored.copy(workspace, hit.ref, hit.revision, 'quote') == 'railway'
    assert Path(request['source']).read_bytes() == raw


@pytest.mark.parametrize('change', [
    'false', 'zero', 'one', 'text', 'null', 'legacy-opt-in', 'partial-pack'])
def test_even_rehashed_backup_cannot_admit_noncanonical_automatic_configuration(tmp_path, change):
    app, _, _, _, _, planned = prepared(tmp_path)
    folder = tmp_path / 'backup'
    create_backup(app, folder)
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    name = 'import-requests/' + planned['request_id'] + '.json'
    saved_path = folder / 'pending' / name
    saved = json.loads(saved_path.read_bytes())
    saved['config'] = invalid_configuration(change)
    saved_raw = (canonical(saved) + '\n').encode('utf-8')
    saved_path.write_bytes(saved_raw)
    entry = next(item for item in manifest['pending']['files'] if item['filename'] == name)
    entry.update(size_bytes=len(saved_raw), sha256=sha256(saved_raw).hexdigest())
    raw = (json.dumps(manifest, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    manifest_path.write_bytes(raw)
    supplied_digest = sha256(raw).hexdigest()
    before = tree_bytes(folder)
    with pytest.raises(ValueError, match='configuration'):
        verify_backup(folder, supplied_digest)
    destination = tmp_path / 'must-not-publish'
    with pytest.raises(ValueError, match='configuration'):
        restore_backup(folder, destination, supplied_digest)
    assert not destination.exists()
    assert tree_bytes(folder) == before

"""Real rotated OCR, exact request identity, reviewed publication and passive recovery."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.extract import ocr_languages
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.extract.pinned_tessdata import POLICY
from carr_library.ingest import worker
from carr_library.ingest.publication_identity import request_identity
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from tests.manual_ocr_corpus import SHORT_TEXT, source, evidence, normalized
from .test_pending_backup import app, _snapshot, _restore


def _receipt(app, workspace, request_id):
    with app.read(workspace) as db:
        return tuple(tuple(row) for row in db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication '
            'WHERE request_id=?', (request_id,)))


def assert_retained_checkpoint(app, request, payload, digest, original):
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        assert db.execute('SELECT payload,digest FROM checkpoint WHERE job=?',
                          (request['job'],)).fetchone() == (payload, digest)
    assert Path(request['source']).read_bytes() == original


@pytest.mark.parametrize('family', ['full', 'pending'])
def test_manual_rotation_request_review_and_publication_survive_two_restores(app, tmp_path, monkeypatch, family):
    path = tmp_path / 'sideways-original.pdf'
    original = source(path, kind='ukr', source_clockwise=90)
    workspace = app.create_workspace('Explicit rotation recovery')
    selected = Config(languages='ukr', dpi=150, timeout=120, model_policy=POLICY, rotation_clockwise=270)
    ocr_languages.store_preset(app.root, 'Ручний поворот 270', selected)
    saved_presets = (app.root / ocr_languages.FILENAME).read_bytes()
    assert json.loads(saved_presets)['version'] == 5
    pending = app.import_file(workspace, path, config=selected)
    assert pending['state'] == 'quarantined', pending
    request_id = pending['request_id']
    request = worker.load_request(app.root, request_id)
    assert request['config'] == config_dict(selected)
    identity = request_identity(request)
    without_rotation = {key: value for key, value in request['config'].items() if key != 'rotation_clockwise'}
    assert request_identity(dict(request, config=without_rotation)) != identity
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        payload, digest = db.execute('SELECT payload,digest FROM checkpoint WHERE job=?', (request['job'],)).fetchone()
    assert sha256(payload.encode()).hexdigest() == digest
    checkpoint = json.loads(payload)
    assert checkpoint['provenance']['config'] == config_dict(selected)
    assert checkpoint['provenance']['manual_rotation']['clockwise_degrees'] == 270
    assert checkpoint['provenance']['asset_sha256'] == sha256(original).hexdigest()
    review = app.pending_review(workspace, request_id)
    assert normalized(review['raw_text']) == SHORT_TEXT['ukr']
    assert review['checkpoint_sha256'] == digest
    assert _receipt(app, workspace, request_id) == ()
    app.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
        confirmed=True, expected_checksum=review['checksum'])
    review_path = Path('import-requests') / 'reviews' / (request_id + '.json')
    attestation = (app.root / review_path).read_bytes()
    if family == 'full':
        archive = tmp_path / 'full-backup'
        archive_digest = create_backup(app, archive)
        verify_backup(archive, archive_digest)
    else:
        archive, archive_digest = _snapshot(app, tmp_path)
    path.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
            pytest.fail('Passive restoration must not run OCR or publication.'))
        restored = (LibraryApp(restore_backup(archive, tmp_path / 'restored', archive_digest))
                    if family == 'full' else _restore(archive, archive_digest, tmp_path)[0])
    after = worker.load_request(restored.root, request_id)
    assert after['config'] == config_dict(selected)
    assert_retained_checkpoint(restored, after, payload, digest, original)
    assert (restored.root / review_path).read_bytes() == attestation
    assert restored.pending_review(workspace, request_id)['checksum'] == review['checksum']
    assert _receipt(restored, workspace, request_id) == ()
    retained = Path(after['source'])
    assert retained.is_relative_to(restored.root) and retained.read_bytes() == original
    if family == 'full':
        assert (restored.root / ocr_languages.FILENAME).read_bytes() == saved_presets
    final = restored.resume_import(workspace, request_id)
    assert final['state'] == 'complete' and final['id'] == pending['id'], final
    receipt = _receipt(restored, workspace, request_id)
    assert len(receipt) == 1 and receipt[0][:2] == (final['id'], request_id)
    assert_retained_checkpoint(restored, worker.load_request(restored.root, request_id), payload, digest, original)
    with restored.read(workspace) as db:
        asset, revision_config = db.execute('SELECT asset,config FROM revision WHERE id=?', (final['id'],)).fetchone()
    assert asset == sha256(original).hexdigest()
    assert json.loads(revision_config)['config'] == config_dict(selected)
    hit, = restored.search(workspace, 'Тиха')
    assert hit.verified
    completed = tmp_path / 'completed-backup'
    completed_digest = create_backup(restored, completed)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
            pytest.fail('A completed receipt must replay without executing OCR.'))
        again = LibraryApp(restore_backup(completed, tmp_path / 'again', completed_digest))
        replay = again.resume_import(workspace, request_id)
    assert replay['state'] == 'complete' and replay['id'] == final['id']
    again_request = worker.load_request(again.root, request_id)
    assert again_request['config'] == config_dict(selected)
    assert_retained_checkpoint(again, again_request, payload, digest, original)
    assert _receipt(again, workspace, request_id) == receipt
    assert not path.exists()
    evidence(tmp_path / 'replay-evidence.json', fixture='synthetic reviewed rotated PDF', family=family,
        configuration=config_dict(selected), checkpoint=checkpoint, review=review,
        final_state=final['state'], replay_state=replay['state'], publication_count=len(receipt))

"""Real managed-model batch import, review, durable resume and tamper refusal.

Requires the prepared real OCR runtime and pinned official Fast eng/osd files.
The source and installed Windows acceptance jobs prepare these prerequisites;
missing or different prerequisites fail explicitly instead of skipping evidence.
Only temporary synthetic documents, model copies and private libraries are used.
"""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time

from PIL import Image, ImageDraw, ImageFont
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from carr_library.application import LibraryApp
from carr_library.extract.model_catalog import REVISIONS
from carr_library.extract.ocr_model_store import OcrModelStore
from carr_library.extract.ocr_runtime import discover_ocr_runtime
from carr_library.extract.ocr_process import run_ocr
from carr_library.extract.page_ocr import Config, config_dict
from carr_library.ingest import worker
from carr_library.ingest.worker import load_request
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION


GROUND_TRUTH = 'Managed import evidence'


@pytest.fixture
def managed_import(tmp_path, monkeypatch):
    runtime = discover_ocr_runtime('eng')
    assert runtime is not None, 'Prepare the real OCR engine for managed import acceptance.'
    deadline = time.monotonic() + 15

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise subprocess.TimeoutExpired('tesseract --list-langs', 15)
        return seconds

    listing = run_ocr(runtime, [runtime.executable, '--list-langs'],
                      remaining=remaining).stdout.decode('utf-8')
    match = re.search(r'^List of available languages in "([^"\r\n]+)"', listing, re.MULTILINE)
    assert match is not None, 'The prepared OCR engine must identify its model directory.'
    model_source = runtime.tessdata if runtime.tessdata is not None else Path(match[1])
    runtime.assert_unchanged()

    model_root = tmp_path / 'managed models Україна'
    monkeypatch.setenv('CARR_OCR_MODELS_DIR', str(model_root))
    store = OcrModelStore()
    # The production installer verifies exact upstream blob identities and
    # copies these files. A substituted local model is not test evidence.
    report = store.install('fast', model_source, ('eng', 'osd'))
    assert report.installed == ('eng', 'osd') and report.bytes > 0
    selected = store.select('fast', 'eng')

    source = tmp_path / 'Синтетичний managed scan.pdf'
    scan = Image.new('RGB', (1200, 300), 'white')
    ImageDraw.Draw(scan).text((30, 70), GROUND_TRUTH,
                             font=ImageFont.load_default(size=72), fill='black')
    canvas = Canvas(str(source), pagesize=(612, 792))
    canvas.drawImage(ImageReader(scan), 50, 500, 500, 125)
    canvas.save()
    original = source.read_bytes()
    app = LibraryApp(tmp_path / 'private managed library')
    workspace = app.create_workspace('Managed OCR synthetic acceptance')
    config = Config(languages='eng', model_profile='fast', dpi=200, timeout=60)
    planned = app.plan_import_batch(workspace, [source], config=config)
    assert planned['config'] == config_dict(config)
    return app, workspace, source, original, selected, config, planned


def checkpoint(app, job):
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        return db.execute('SELECT payload,digest FROM checkpoint WHERE job=? ORDER BY ordinal',
                          (job,)).fetchall()


def quarantine(managed_import):
    app, workspace, source, original, selected, config, planned = managed_import
    pending_batch = app.run_import_batch(workspace, planned['batch_id'], timeout=120)
    assert pending_batch['counts']['quarantined'] == 1, pending_batch['rows'][0]['result']
    assert pending_batch['counts']['complete'] == 0
    result = pending_batch['rows'][0]['result']
    assert result['isolated'] is True and not result['verified']
    assert app.browse(workspace) == ()
    request_id = planned['rows'][0]['request_id']
    request = load_request(app.root, request_id)
    assert request['config'] == config_dict(config)
    assert request['state'] == 'quarantined'
    records = checkpoint(app, result['id'])
    assert len(records) == 1
    payload = json.loads(records[0][0])
    assert payload['status'] == 'review_required'
    assert payload['raw_text'].strip() == GROUND_TRUTH, payload['warnings']
    assert payload['provenance']['config']['model_profile'] == 'fast'
    assert payload['provenance']['ocr_runtime']['managed_models'] == selected.fingerprint()
    assert payload['provenance']['ocr_runtime']['managed_models']['profile'] == 'fast'
    assert payload['provenance']['ocr_runtime']['managed_models']['revision'] == REVISIONS['fast']
    assert payload['physical_index'] == 1 and payload['printed_label'] is None
    assert payload['printed_label_verified'] is False
    assert payload['provenance']['asset_sha256'] == sha256(original).hexdigest()
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        settings = json.loads(db.execute('SELECT config FROM job WHERE id=?', (result['id'],)).fetchone()[0])
    assert settings['config'] == config_dict(config)
    assert settings['runtime_identity']['ocr']['managed_models'] == selected.fingerprint()
    assert source.read_bytes() == original
    return request_id, result['id'], records


def test_real_managed_batch_quarantines_reopens_reviews_and_resumes_without_source_changes(managed_import):
    app, workspace, source, original, selected, config, planned = managed_import
    request_id, job, records = quarantine(managed_import)

    reopened = LibraryApp(app.root)
    restored = reopened.import_batch(workspace, planned['batch_id'])
    assert restored['config'] == config_dict(config)
    assert restored['counts']['quarantined'] == 1
    assert restored['rows'][0]['request_id'] == request_id
    # Starting a saved batch is not permission to approve a quarantined page.
    assert reopened.run_import_batch(workspace, planned['batch_id'])['counts']['quarantined'] == 1
    assert reopened.browse(workspace) == ()
    pending = reopened.pending_review(workspace, request_id)
    # This independent expected text was used to create the synthetic scan;
    # model agreement alone does not grant review authority.
    assert pending['raw_text'].strip() == GROUND_TRUTH and pending['physical'] == 1
    with pytest.raises(ValueError, match='must be confirmed'):
        reopened.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
                                       expected_checksum=pending['checksum'])
    reopened.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
        confirmed=True, expected_checksum=pending['checksum'])
    completed = reopened.run_import_batch(workspace, planned['batch_id'], retry_failed=True, timeout=120)
    assert completed['counts']['complete'] == 1, completed['rows'][0]['result']
    assert completed['counts']['quarantined'] == completed['counts']['failed'] == 0
    assert completed['config'] == config_dict(config)
    assert completed['rows'][0]['result']['id'] == job
    assert completed['rows'][0]['result']['isolated'] is True
    for key in ('row_id', 'work_id', 'edition_id', 'request_id'):
        assert completed['rows'][0][key] == planned['rows'][0][key]
    assert reopened.pending_review(workspace, request_id) is None
    hit, = reopened.search(workspace, 'Managed')
    assert hit.verified and reopened.copy(workspace, hit.ref, hit.revision, 'quote') == 'Managed'
    with reopened.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM source_page_review WHERE active=1').fetchone()[0] == 1
        assert [tuple(row) for row in db.execute('SELECT physical,printed,verified FROM page')] == [(1, None, 0)]
    assert checkpoint(reopened, job) == records
    assert source.read_bytes() == original
    assert reopened.assets.resolve(sha256(original).hexdigest()).read_bytes() == original


def test_tampered_managed_model_blocks_reviewed_resume_without_publication(managed_import):
    app, workspace, source, original, selected, config, planned = managed_import
    request_id, job, records = quarantine(managed_import)
    pending = app.pending_review(workspace, request_id)
    assert pending['raw_text'].strip() == GROUND_TRUTH
    app.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
        confirmed=True, expected_checksum=pending['checksum'])

    model = selected.directory / 'eng.traineddata'
    original_size = model.stat().st_size
    with model.open('r+b') as stream:
        stream.seek(-1, os.SEEK_END)
        changed = bytes((stream.read(1)[0] ^ 1,))
        stream.seek(-1, os.SEEK_END)
        stream.write(changed)
    assert model.stat().st_size == original_size

    reopened = LibraryApp(app.root)
    refused = reopened.run_import_batch(workspace, planned['batch_id'], retry_failed=True, timeout=120)
    assert refused['counts']['failed'] == 1, refused['rows'][0]['result']
    assert refused['counts']['complete'] == 0
    assert refused['rows'][0]['result']['isolated'] is True
    assert refused['config'] == config_dict(config)
    assert 'fingerprint' in refused['rows'][0]['message'].lower()
    assert reopened.browse(workspace) == () and reopened.search(workspace, 'Managed') == ()
    with reopened.read(workspace) as db:
        for table in ('revision', 'active', 'page', 'catalog_edition', 'source_page_review'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0
    assert checkpoint(reopened, job) == records
    assert source.read_bytes() == original
    assert reopened.assets.resolve(sha256(original).hexdigest()).read_bytes() == original


def test_real_managed_ocr_survives_v5_backup_review_publication_and_second_restore(
        managed_import, tmp_path, monkeypatch):
    """The actual OCR candidate and its later review survive independent copies.

    The scan is synthetic with known text. Approval below is an explicit test
    reviewer action; OCR confidence does not grant quotation authority.
    """
    app, workspace, source, original, _, config, planned = managed_import
    request_id, job, records = quarantine(managed_import)
    asset = sha256(original).hexdigest()
    backup = tmp_path / 'quarantined backup'
    digest = create_backup(app, backup)
    backup_manifest = verify_backup(backup, digest)
    # Backup format V5 retains pending-import state; its SQLite schema is current.
    assert backup_manifest['version'] == 5
    assert backup_manifest['schema_version'] == CURRENT_SCHEMA_VERSION

    # Neither the external source nor the original library may satisfy reads
    # after recovery. Managed models remain available in their separate store.
    source.unlink()
    shutil.rmtree(app.root)
    with monkeypatch.context() as passive:
        passive.setattr(worker, '_invoke', lambda *a, **k:
                        pytest.fail('Restoration must not execute a pending OCR job.'))
        restored = LibraryApp(restore_backup(backup, tmp_path / 'restored candidate', digest))
        saved = restored.import_batch(workspace, planned['batch_id'])
        assert saved['counts']['quarantined'] == 1
        assert restored.run_import_batch(workspace, planned['batch_id'])['counts']['quarantined'] == 1
    request = load_request(restored.root, request_id)
    assert request['config'] == config_dict(config)
    assert Path(request['source']).parent == restored.assets_dir
    assert Path(request['source']).read_bytes() == original
    assert checkpoint(restored, job) == records
    assert restored.browse(workspace) == () and restored.search(workspace, 'Managed') == ()

    review = restored.pending_review(workspace, request_id)
    assert review['raw_text'].strip() == GROUND_TRUTH
    with pytest.raises(ValueError):
        restored.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
            confirmed=True, expected_checksum='0' * 64)
    assert restored.browse(workspace) == ()
    restored.confirm_import_review(workspace, request_id, 'Synthetic fixture reviewer',
        confirmed=True, expected_checksum=review['checksum'])
    completed = restored.run_import_batch(workspace, planned['batch_id'], retry_failed=True, timeout=120)
    assert completed['counts']['complete'] == 1, completed['rows'][0]['result']
    assert completed['counts']['quarantined'] == completed['counts']['failed'] == 0
    result = completed['rows'][0]['result']
    assert result['id'] == job and result['isolated'] is True
    # The extraction receipt stays an OCR candidate. Citation authority comes
    # from the independent page review, checked through search/copy below.
    assert result['verified'] is False
    for key in ('row_id', 'work_id', 'edition_id', 'request_id'):
        assert completed['rows'][0][key] == planned['rows'][0][key]
    hit, = restored.search(workspace, 'Managed')
    assert hit.verified and restored.copy(workspace, hit.ref, hit.revision, 'quote') == 'Managed'
    with restored.read(workspace) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert db.execute('SELECT count(*) FROM source_page_review WHERE active=1').fetchone()[0] == 1
        receipt, = [tuple(row) for row in db.execute('SELECT * FROM import_publication')]
    assert checkpoint(restored, job) == records
    assert restored.assets.resolve(asset).read_bytes() == original

    published_backup = tmp_path / 'published backup'
    published_digest = create_backup(restored, published_backup)
    published_manifest = verify_backup(published_backup, published_digest)
    assert published_manifest['version'] == 5
    assert published_manifest['schema_version'] == CURRENT_SCHEMA_VERSION
    shutil.rmtree(restored.root)
    with monkeypatch.context() as passive:
        passive.setattr(worker, '_invoke', lambda *a, **k:
                        pytest.fail('A restored committed import must not start another worker.'))
        reopened = LibraryApp(restore_backup(
            published_backup, tmp_path / 'restored published', published_digest))
        assert reopened.resume_import(workspace, request_id) == result
    again, = reopened.search(workspace, 'Managed')
    assert again.verified and again.revision == hit.revision and again.citation == hit.citation
    assert reopened.copy(workspace, again.ref, again.revision, 'quote') == 'Managed'
    assert reopened.assets.resolve(asset).read_bytes() == original
    assert checkpoint(reopened, job) == records
    with reopened.read(workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert [tuple(row) for row in db.execute('SELECT * FROM import_publication')] == [receipt]
        assert db.execute('SELECT count(*) FROM source_page_review WHERE active=1').fetchone()[0] == 1
    assert not source.exists() and not app.root.exists() and not restored.root.exists()


@pytest.mark.parametrize('angle', [0, 90, 180, 270])
def test_real_managed_orientation_is_separate_from_source_evidence(
        managed_import, tmp_path, monkeypatch, angle):
    """Real PDFium -> managed OCR worker -> quarantined orientation evidence.

    Compare the same physical raster with and without OSD in separate libraries.
    Even a high-confidence corrected candidate is not a verified quotation.
    """
    import csv
    from io import StringIO
    from contextlib import closing
    import pypdfium2 as pdfium

    app, _, _, _, _, _, _ = managed_import
    monkeypatch.setenv('OMP_THREAD_LIMIT', '1')
    lines = (
        'The railway crosses the broad river and enters a green valley.',
        'Reading an old document requires patience and careful review.',
        'The library keeps the original edition and the selected citation.',
        'A reader can recover the same source after an interrupted import.',
    )
    upright = Image.new('RGB', (1800, 2200), 'white')
    draw = ImageDraw.Draw(upright)
    font = ImageFont.load_default(size=36)
    for i in range(32):
        draw.text((100, 100 + i * 61), lines[i % len(lines)], font=font, fill='black')
    ground_truth = ' '.join(lines * 8)
    scan = upright.rotate(angle, expand=True, fillcolor='white')
    w, h = scan.size
    source = tmp_path / f'Ґанок orientation {angle}.pdf'
    canvas = Canvas(str(source), pagesize=(w * 72 / 300, h * 72 / 300))
    canvas.drawImage(ImageReader(scan), 0, 0, w * 72 / 300, h * 72 / 300)
    canvas.save()
    original = source.read_bytes()
    asset = sha256(original).hexdigest()
    with closing(pdfium.PdfDocument(source)) as doc, closing(doc[0]) as page:
        with closing(page.render(scale=300 / 72)) as bitmap:
            independent_raster = bitmap.to_pil().convert('RGB')
    baseline_payload = None
    oriented_workspace = None
    oriented_batch = None
    oriented_job = None
    oriented_records = None
    for use_osd in (False, True):
        workspace = app.create_workspace(f'Orientation {angle}, OSD={use_osd}')
        config = Config(languages='eng', model_profile='fast', dpi=300,
                        timeout=90, orientation=use_osd)
        selected = OcrModelStore().select('fast', 'eng', orientation=use_osd)
        batch = app.plan_import_batch(workspace, [source], config=config)
        result = app.run_import_batch(workspace, batch['batch_id'], timeout=150)
        assert result['counts']['quarantined'] == 1, result['rows'][0]['result']
        assert result['counts']['complete'] == 0
        row = result['rows'][0]
        assert row['result']['isolated'] is True and not row['result']['verified']
        job = row['result']['id']
        records = checkpoint(app, job)
        assert len(records) == 1
        payload = json.loads(records[0][0])
        assert payload['status'] == 'review_required'
        assert payload['physical_index'] == 1
        assert payload['printed_label'] is None and not payload['printed_label_verified']
        assert payload['provenance']['asset_sha256'] == asset
        assert payload['provenance']['ocr_runtime']['managed_models'] == selected.fingerprint()
        assert tuple(payload['provenance']['render_size']) == independent_raster.size
        assert payload['provenance']['ocr_coordinate_frame'] == 'source_render_pixels_top_left'
        assert app.browse(workspace) == () and app.search(workspace, 'railway') == ()
        assert source.read_bytes() == original
        if not use_osd:
            assert 'orientation' not in payload['provenance']
            baseline_payload = payload
            continue
        assert baseline_payload is not None
        assert payload['raw_text'] == baseline_payload['raw_text']
        assert payload['blocks'] == baseline_payload['blocks']
        for field in ('ocr_text', 'ocr_tsv', 'render_size'):
            assert payload['provenance'][field] == baseline_payload['provenance'][field]
        observation = payload['provenance']['orientation']
        assert observation['algorithm'] == 'portable-native-osd-v1'
        assert observation['source_rgb_sha256'] == sha256(independent_raster.tobytes()).hexdigest()
        assert tuple(observation['source_size']) == independent_raster.size
        assert observation['coordinate_frame'] == 'orientation_candidate_pixels_top_left'
        if angle == 180 and observation['status'] == 'uncertain':
            # The fixed confidence floor intentionally refuses uncertain OSD.
            assert observation['confidence'] < observation['min_confidence']
            assert 'raw_text' not in observation and 'transformed_rgb_sha256' not in observation
        elif angle == 0:
            assert observation['status'] == 'no_rotation_candidate', observation
            assert observation['clockwise'] == 0 and 'raw_text' not in observation
        else:
            assert observation['status'] == 'ocr_candidate', observation
            assert observation['clockwise'] == angle
            assert observation['confidence'] >= observation['min_confidence']
            expected = independent_raster.rotate(-angle, expand=True)
            assert tuple(observation['transformed_size']) == expected.size
            assert observation['transformed_rgb_sha256'] == sha256(expected.tobytes()).hexdigest()
            assert ' '.join(observation['raw_text'].split()) == ground_truth
            words = [row for row in csv.DictReader(StringIO(observation['raw_tsv']),
                                                    delimiter='\t')
                     if row.get('level') == '5' and row.get('text', '').strip()]
            assert words
            assert ' '.join(row['text'] for row in words) == ground_truth
            for word in words:
                x, y, width, height = (int(word[k]) for k in ('left', 'top', 'width', 'height'))
                assert 0 <= x < x + width <= expected.width
                assert 0 <= y < y + height <= expected.height
        oriented_workspace, oriented_batch = workspace, batch
        oriented_job, oriented_records = job, records

    # Restart is not approval. Retain the candidate and original independently.
    reopened = LibraryApp(app.root)
    saved = reopened.import_batch(oriented_workspace, oriented_batch['batch_id'])
    assert saved['counts']['quarantined'] == 1
    assert reopened.run_import_batch(oriented_workspace, oriented_batch['batch_id'])['counts']['quarantined'] == 1
    assert checkpoint(reopened, oriented_job) == oriented_records
    assert reopened.browse(oriented_workspace) == ()
    assert reopened.search(oriented_workspace, 'railway') == ()
    assert reopened.assets.resolve(asset).read_bytes() == original == source.read_bytes()
    with reopened.read(oriented_workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0

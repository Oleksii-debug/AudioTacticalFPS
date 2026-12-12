"""Real local OCR: review, full/pending recovery, and completed receipt replay."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from .test_pending_backup import app, _snapshot, _restore


def _make_scan(path, language, phrase):
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    executable = shutil.which('tesseract')
    if executable is None:
        pytest.skip('Actual local OCR engine required')
    available = subprocess.run([executable, '--list-langs'], check=True,
                               capture_output=True, text=True, encoding='utf-8')
    if language not in available.stdout.splitlines():
        pytest.skip('Actual local OCR language required: ' + language)
    font_path = (Path(os.environ['WINDIR']) / 'Fonts' / 'arial.ttf'
                 if os.name == 'nt' else
                 Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    if not font_path.is_file():
        pytest.skip('A system font with Latin and Cyrillic glyphs is required')
    image = Image.new('RGB', (1400, 320), 'white')
    ImageDraw.Draw(image).text((40, 80), phrase, font=ImageFont.truetype(str(font_path), 72),
                               fill='black')
    canvas = Canvas(str(path))
    canvas.drawImage(ImageReader(image), 45, 500, 500, 500 * 320 / 1400)
    canvas.save()


def _receipt(app, workspace, request_id):
    with app.read(workspace) as db:
        return tuple(tuple(row) for row in db.execute(
            'SELECT revision,request_id,attempt,sha256 FROM import_publication '
            'WHERE request_id=?', (request_id,)))


@pytest.mark.parametrize('family', ['full', 'pending'])
@pytest.mark.parametrize('language,phrase,token', [
    ('eng', 'Railway backup source', 'Railway'),
    ('ukr', 'Залізниця архів джерело', 'Залізниця'),
], ids=['english', 'ukrainian'])
def test_real_ocr_review_and_completed_replay_survive_two_restores(
        app, tmp_path, monkeypatch, family, language, phrase, token):
    original = tmp_path / 'скан.pdf'
    _make_scan(original, language, phrase)
    original_bytes = original.read_bytes()
    workspace = app.create_workspace('Reviewed local OCR')
    pending = app.import_file(workspace, original, config=Config(languages=language))
    assert pending['state'] == 'quarantined', pending
    request_id = pending['request_id']
    review = app.pending_review(workspace, request_id)
    assert token in review['raw_text']
    app.confirm_import_review(workspace, request_id, 'Synthetic test reviewer',
                              confirmed=True, expected_checksum=review['checksum'])
    review_path = Path('import-requests') / 'reviews' / (request_id + '.json')
    attestation = (app.root / review_path).read_bytes()
    assert _receipt(app, workspace, request_id) == ()
    if family == 'full':
        archive = tmp_path / 'full-backup'
        digest = create_backup(app, archive)
        verify_backup(archive, digest)
    else:
        archive, digest = _snapshot(app, tmp_path)
    original.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
                      pytest.fail('Passive recovery must not launch OCR or import'))
        if family == 'full':
            restored = LibraryApp(restore_backup(archive, tmp_path / 'restored', digest))
        else:
            restored, _ = _restore(archive, digest, tmp_path)
    assert (restored.root / review_path).read_bytes() == attestation
    assert restored.pending_review(workspace, request_id)['checksum'] == review['checksum']
    assert _receipt(restored, workspace, request_id) == ()
    retained = Path(worker.load_request(restored.root, request_id)['source'])
    assert retained.is_relative_to(restored.root) and retained.read_bytes() == original_bytes
    final = restored.resume_import(workspace, request_id)
    assert final['state'] == 'complete' and final['id'] == pending['id'], final
    receipt = _receipt(restored, workspace, request_id)
    assert len(receipt) == 1 and receipt[0][:2] == (final['id'], request_id)
    hit, = restored.search(workspace, token)
    assert hit.verified
    completed_archive = tmp_path / 'completed-backup'
    completed_digest = create_backup(restored, completed_archive)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
                      pytest.fail('Accepted OCR/import receipt must never be relaunched'))
        again = LibraryApp(restore_backup(completed_archive, tmp_path / 'again', completed_digest))
        replay = again.resume_import(workspace, request_id)
    assert replay['state'] == 'complete' and replay['id'] == final['id']
    assert _receipt(again, workspace, request_id) == receipt
    hit_again, = again.search(workspace, token)
    assert hit_again.verified and hit_again.quote == hit.quote
    assert not original.exists()

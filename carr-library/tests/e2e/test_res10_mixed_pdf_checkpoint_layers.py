"""Real native/scanned/mixed page checkpoint isolation; synthetic review only."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest.worker import load_request


def source_pdf(path, edition):
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas
    canvas = Canvas(str(path), pagesize=(612, 792), invariant=1)
    canvas.drawString(72, 700, f'Native archive {edition}')
    canvas.showPage()
    font = ImageFont.truetype('DejaVuSans.ttf', 72)
    for label, mixed in ((f'Railway bridge {edition}', False),
                         (f'Hidden layer {edition}', True)):
        image = Image.new('RGB', (1200, 300), 'white')
        ImageDraw.Draw(image).text((30, 70), label, font=font, fill='black')
        if mixed:
            canvas.drawString(72, 700, f'Native mixed {edition}')
        canvas.drawImage(ImageReader(image), 50, 500, 500, 125)
        canvas.showPage()
    canvas.save()


def checkpoint(app, job, ordinal):
    with sqlite3.connect(app.root / 'imports.sqlite') as db:
        raw, digest = db.execute('SELECT payload,digest FROM checkpoint '
                                 'WHERE job=? AND ordinal=?', (job, ordinal)).fetchone()
    assert sha256(raw.encode('utf-8')).hexdigest() == digest
    return json.loads(raw), digest


def test_native_scan_mixed_review_keeps_layers_and_exact_revision_identity(tmp_path):
    app = LibraryApp(tmp_path / 'Бібліотеки')
    a = app.create_workspace('First library')
    b = app.create_workspace('Second library')
    receipts = []
    for workspace, other, edition in ((a, b, 'one'), (b, a, 'two')):
        collection = app.create_collection(workspace, 'Selected edition')
        source = tmp_path / f'Ревізія-{edition}.pdf'
        source_pdf(source, edition)
        original = source.read_bytes()
        original_digest = sha256(original).hexdigest()
        result = app.import_file(workspace, source, collections=(collection,))
        assert result['state'] == 'quarantined' and result['completed'] == 2, result
        request = result['request_id']
        assert load_request(app.root, request)['asset_sha256'] == original_digest
        native, _ = checkpoint(app, result['id'], 1)
        assert native['provenance']['method'] == 'native'
        assert native['physical_index'] == 1
        assert native['raw_text'].strip() == f'Native archive {edition}'
        first = app.pending_review(workspace, request)
        assert first['physical'] == 2
        assert first['asset_sha256'] == original_digest
        assert first['raw_text'].strip() == f'Railway bridge {edition}'
        scan, scan_digest = checkpoint(app, result['id'], 2)
        assert first['checkpoint_sha256'] == scan_digest
        assert first['raw_sha256'] == sha256(scan['raw_text'].encode('utf-8')).hexdigest()
        assert scan['provenance']['ocr_text'].strip() == f'Railway bridge {edition}'
        assert app.browse(workspace) == () and app.search(workspace, 'Railway') == ()
        with pytest.raises(ValueError, match='another library'):
            app.pending_review(other, request)
        # Exact synthetic fixture text, not a human review of arbitrary documents.
        app.confirm_import_review(workspace, request, 'Synthetic fixture check',
                                  confirmed=True, expected_checksum=first['checksum'])
        moved = tmp_path / f'Збережений-оригінал-{edition}.pdf'
        source.rename(moved)
        app = LibraryApp(app.root)
        resumed = app.resume_import(workspace, request)
        assert resumed['state'] == 'quarantined' and resumed['completed'] == 3, resumed
        assert resumed['id'] == result['id']
        assert checkpoint(app, result['id'], 2) == (scan, scan_digest)
        mixed = app.pending_review(workspace, request)
        record, digest = checkpoint(app, result['id'], 3)
        assert mixed['physical'] == 3 and mixed['asset_sha256'] == original_digest
        assert mixed['checkpoint_sha256'] == digest
        assert record['status'] == 'review_required'
        assert 'mixed_native_and_image' in record['warnings']
        assert record['provenance']['native_text'].strip() == f'Native mixed {edition}'
        assert f'Hidden layer {edition}' in record['provenance']['ocr_text']
        assert record['raw_text'].strip() == f'Native mixed {edition}'
        assert mixed['raw_sha256'] == sha256(record['raw_text'].encode('utf-8')).hexdigest()
        assert mixed['render_sha256'] != first['render_sha256']
        assert mixed['checksum'] != first['checksum']
        with pytest.raises(ValueError, match='displayed review changed'):
            app.confirm_import_review(workspace, request, 'Synthetic fixture check',
                                      confirmed=True, expected_checksum=first['checksum'])
        # No approval of incomplete mixed text: the entire import stays quarantined.
        assert app.pending_review(workspace, request) == mixed
        assert app.browse(workspace) == ()
        assert app.search(workspace, 'Native') == () and app.search(workspace, 'Hidden') == ()
        assert app.assets.resolve(original_digest).read_bytes() == original == moved.read_bytes()
        receipts.append((workspace, request, mixed))
    assert receipts[0][2]['asset_sha256'] != receipts[1][2]['asset_sha256']
    assert receipts[0][2]['render_sha256'] != receipts[1][2]['render_sha256']
    for workspace, request, receipt in receipts:
        assert LibraryApp(app.root).pending_review(workspace, request) == receipt

"""Real native/scanned/mixed PDF qualification; never approve synthetic review as human."""
from hashlib import sha256
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config, extract_page
from scripts.qualification.res10.test_process_death_corpus import publication_ids

FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
CONFIG = Config(languages='ukr+eng', dpi=240)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def raster(lines):
    im = Image.new('RGB', (1500, 250), 'white')
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 60)
    for i, line in enumerate(lines):
        x, y = 35, 25+i*100
        b = d.textbbox((x, y), line, font=f)
        assert 0 <= b[0] < b[2] <= im.width and 0 <= b[1] < b[3] <= im.height
        d.text((x, y), line, font=f, fill='black')
    return ImageReader(im)


def make_pdf(path, mixed_only=False):
    c = Canvas(str(path), pagesize=(612, 792), invariant=1)
    if not mixed_only:
        c.setFont('Helvetica', 18)
        c.drawString(36, 720, 'Native mountain passage')
        c.showPage()
        c.drawImage(raster(('Scanned railway passage', 'Їжак, єдність, українська мова.')), 36, 600, 540, 90)
        c.showPage()
    c.setFont('Helvetica', 18)
    c.drawString(36, 720, 'Native orchard heading')
    c.drawImage(raster(('Mixed harbor passage', 'Їжак, єдність, українська мова.')), 36, 560, 540, 90)
    c.showPage()
    if not mixed_only:
        c.showPage()
    c.save()


@pytest.fixture
def documents(tmp_path):
    assert shutil.which('tesseract'), 'Real OCR executable is required, not skipped.'
    assert Path(FONT).is_file()
    root = tmp_path / 'Українські джерела-ľ'
    root.mkdir()
    path = root / 'змішаний-ї.pdf'
    mixed = root / 'окрема змішана-є.pdf'
    make_pdf(path)
    make_pdf(mixed, mixed_only=True)
    encrypted = root / 'зашифрований.pdf'
    writer = PdfWriter(clone_from=str(path))
    writer.encrypt('synthetic-password')
    with encrypted.open('wb') as stream:
        writer.write(stream)
    corrupt = root / 'пошкоджений.pdf'
    corrupt.write_bytes(b'%PDF-1.7\ntruncated test fixture\n%%EOF\n')
    assert PdfReader(encrypted).is_encrypted
    return path, mixed, encrypted, corrupt


def test_native_scan_mixed_and_blank_keep_separate_authority(documents):
    path, mixed, encrypted, corrupt = documents
    before = {p: digest(p) for p in documents}
    pages = [extract_page(path, i, CONFIG) for i in range(1, 5)]
    native, scanned, composite, blank = pages
    assert [p['physical_index'] for p in pages] == [1, 2, 3, 4]
    assert all(p['provenance']['asset_sha256'] == before[path] for p in pages)
    assert all(p['printed_label'] is None and not p['printed_label_verified'] for p in pages)
    assert native['status'] == 'candidate' and native['provenance']['method'] == 'native'
    assert 'mountain' in native['raw_text']
    assert scanned['status'] == 'review_required'
    assert scanned['provenance']['method'] == 'ocr_candidate'
    assert not scanned['provenance']['native_text'].strip()
    assert scanned['raw_text'] == scanned['provenance']['ocr_text']
    assert 'railway' in scanned['raw_text'].lower()
    assert 'Їжак' in scanned['raw_text'] and 'єдність' in scanned['raw_text']
    assert scanned['blocks'] and scanned['provenance']['ocr_tsv']
    assert composite['status'] == 'review_required'
    assert 'mixed_native_and_image' in composite['warnings']
    assert 'orchard' in composite['raw_text'].lower()
    assert 'harbor' not in composite['raw_text'].lower()
    assert composite['raw_text'] == composite['provenance']['native_text']
    assert 'harbor' in composite['provenance']['ocr_text'].lower()
    assert 'orchard' in composite['provenance']['ocr_text'].lower()
    assert composite['blocks'] and composite['provenance']['ocr_tsv']
    assert blank['status'] == 'blank' and not blank['raw_text'].strip()
    assert blank['provenance']['method'] == 'render_blank'
    with pytest.raises(ValueError, match='encrypted'):
        extract_page(encrypted, 1, CONFIG)
    with pytest.raises((PdfReadError, ValueError)):
        extract_page(corrupt, 1, CONFIG)
    assert {p: digest(p) for p in documents} == before


def test_public_batches_quarantine_without_review_and_keep_independent_originals(tmp_path, documents):
    path, mixed, encrypted, corrupt = documents
    before = {p: digest(p) for p in documents}
    app = LibraryApp(tmp_path / 'Бібліотеки-ľ')
    scopes = [app.create_workspace('Перша'), app.create_workspace('Druhá')]
    cols = [app.create_collection(s, 'Джерела') for s in scopes]
    requests = []
    for i, (scope, collection, source, physical, marker) in enumerate(zip(
            scopes, cols, (path, mixed), (2, 1), ('railway', 'orchard'))):
        plan = app.plan_import_batch(scope, [source], collections=(collection,), config=CONFIG)
        row, = plan['rows']
        assert row['state'] == 'queued'
        batch = plan['batch_id']
        final = app.run_import_batch(scope, batch)
        quarantined, = final['rows']
        assert quarantined['state'] == 'quarantined', quarantined
        assert quarantined['request_id'] == row['request_id']
        assert not publication_ids(app, scope) and not app.browse(scope)
        assert app.assets.resolve(before[source]).read_bytes() == source.read_bytes()
        app = LibraryApp(app.root)
        request_id = row['request_id']
        review = app.pending_review(scope, request_id)
        assert review['physical'] == physical and review['asset_sha256'] == before[source]
        assert review['edition'] == row['edition_id']
        assert review['request_id'] == request_id and review['workspace'] == scope
        assert marker in review['raw_text'].lower()
        assert sha256(review['raw_text'].encode('utf-8')).hexdigest() == review['raw_sha256']
        assert all(len(review[k]) == 64 for k in ('checksum', 'checkpoint_sha256', 'render_sha256'))
        with pytest.raises(ValueError, match='confirmed'):
            app.confirm_import_review(scope, request_id, 'synthetic diagnostic',
                                      confirmed=False, expected_checksum=review['checksum'])
        with pytest.raises(ValueError):
            app.pending_review(scopes[1-i], request_id)
        assert app.run_import_batch(scope, batch)['rows'] == final['rows']
        assert not publication_ids(app, scope)
        requests.append(request_id)
    assert len(set(requests)) == 2
    rejected = app.plan_import_batch(scopes[1], [encrypted, corrupt], config=CONFIG)
    final = app.run_import_batch(scopes[1], rejected['batch_id'])
    assert len(final['rows']) == 2
    assert all(r['state'] in ('rejected', 'failed', 'quarantined') for r in final['rows'])
    for scope in scopes:
        assert not publication_ids(app, scope) and not app.browse(scope)
        with app.read(scope) as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert {p: digest(p) for p in documents} == before

"""Exercise real PDFium review admission, including empty-user-password PDFs."""
from hashlib import sha256
from io import BytesIO

import pytest
from carr_library.citations.anchors import Identity, Locator, digest
from carr_library.citations.pdf_review_attestation import (
    ReviewedPage, pdf_review_attestor, render_document_fingerprint, render_fingerprint,
)

ALGORITHMS = ('RC4-40', 'RC4-128', 'AES-128', 'AES-256-R5', 'AES-256')
PROTECTION = [(None, None)] + [(a, p) for a in ALGORITHMS for p in ('', 'fixture-password')]


def make_plain(kind, rotation):
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader, PdfWriter

    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=(220, 160), invariant=1)
    for ordinal in (1, 2):
        if kind in ('native', 'mixed'):
            pdf.drawString(18, 140, f'Synthetic page {ordinal}')
        if kind in ('scan', 'mixed'):
            image = Image.new('RGB', (160, 80), 'white')
            ImageDraw.Draw(image).text((8, 15), f'Scan {ordinal}', fill='black')
            pdf.drawImage(ImageReader(image), 20, 25, width=160, height=80)
        pdf.showPage()
    pdf.save()
    writer = PdfWriter()
    for page in PdfReader(BytesIO(buf.getvalue())).pages:
        writer.add_page(page.rotate(rotation))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture(scope='module', params=PROTECTION, ids=lambda p: 'plain' if p[0] is None else p[0] + ('-empty' if not p[1] else '-password'))
def protection(request):
    algorithm, password = request.param
    if algorithm and algorithm.startswith('AES'):
        pytest.importorskip('cryptography')
    return algorithm, password


@pytest.fixture(scope='module', params=('native', 'scan', 'mixed', 'blank'))
def kind(request):
    return request.param


@pytest.fixture(scope='module', params=(0, 90, 180, 270))
def rotation(request):
    return request.param


@pytest.fixture(scope='module')
def specimen(tmp_path_factory, protection, kind, rotation):
    from pypdf import PdfReader, PdfWriter
    algorithm, password = protection
    plain = make_plain(kind, rotation)
    data = plain
    if algorithm:
        writer = PdfWriter()
        for page in PdfReader(BytesIO(plain)).pages:
            writer.add_page(page)
        writer.encrypt(password, owner_password='fixture-owner', algorithm=algorithm)
        out = BytesIO()
        writer.write(out)
        data = out.getvalue()
    assert PdfReader(BytesIO(data)).is_encrypted is bool(algorithm)
    workspace = 'Бібліотека-А' if rotation in (0, 180) else 'Knižnica-B'
    folder = tmp_path_factory.mktemp('pdf-review') / workspace
    folder.mkdir()
    path = folder / 'Ревізія-č-ґ.pdf'
    path.write_bytes(data)
    yield plain, data, path, workspace, algorithm, password
    assert path.read_bytes() == data


@pytest.mark.parametrize('physical', (1, 2))
@pytest.mark.parametrize('entry', ('bytes', 'held', 'attestor'))
def test_review_encryption_admission(specimen, physical, entry):
    pdfium = pytest.importorskip('pypdfium2')
    plain, data, path, workspace, algorithm, password = specimen
    expected = render_fingerprint(plain, physical)
    if entry == 'bytes':
        if algorithm:
            with pytest.raises((ValueError, pdfium.PdfiumError)):
                render_fingerprint(data, physical)
        else:
            assert render_fingerprint(data, physical) == expected
    elif entry == 'held':
        # Explicit password admission belongs to the lower-level native parser,
        # not to the existing review renderer. Both empty and nonempty fail.
        with pdfium.PdfDocument(str(path), password=password) as doc:
            if algorithm:
                with pytest.raises(ValueError, match='encrypted PDF'):
                    render_document_fingerprint(doc, physical)
            else:
                assert render_document_fingerprint(doc, physical) == expected
    else:
        identity = Identity(workspace, 'edition', sha256(data).hexdigest(), 'revision')
        locator = Locator('physical_page', physical)
        raw_digest = digest('synthetic independently supplied review text')
        renderer, pixels = expected
        review = ReviewedPage(identity, physical, raw_digest, pixels, renderer, 'fixture-reviewer')
        attest = pdf_review_attestor(workspace, lambda _: path.read_bytes(), lambda *_: review)
        assert attest(identity, locator, raw_digest) is (algorithm is None)

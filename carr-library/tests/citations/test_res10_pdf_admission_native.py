"""Real PDFium rejection of corrupt/password-protected originals at citation boundary."""
from hashlib import sha256
from io import BytesIO
import pytest
from carr_library.citations.anchors import Identity, Locator, digest
from carr_library.citations.pdf_review_attestation import ReviewedPage, pdf_review_attestor, render_fingerprint


def make_pdf(password=None, algorithm=None):
    pypdf=pytest.importorskip('pypdf')
    w=pypdf.PdfWriter()
    w.add_blank_page(150,200)
    if password is not None:
        w.encrypt(password,algorithm=algorithm)
    f=BytesIO();w.write(f);return f.getvalue()


@pytest.mark.parametrize('kind',['plain','encrypted-rc4','encrypted-aes128','encrypted-aes256','junk','empty','truncated-header','truncated-body','bad-object','out-of-range'])
def test_native_review_rejects_unavailable_original(kind):
    pytest.importorskip('pypdfium2')
    valid=make_pdf()
    renderer,pixels=render_fingerprint(valid,1)
    data=valid
    locator=Locator('physical_page',1)
    if kind.startswith('encrypted'):
        if 'aes' in kind:
            pytest.importorskip('cryptography')
        data=make_pdf('synthetic-password',{'encrypted-rc4':'RC4-128','encrypted-aes128':'AES-128','encrypted-aes256':'AES-256'}[kind])
    elif kind=='junk':data=b'this is not a PDF'
    elif kind=='empty':data=b''
    elif kind=='truncated-header':data=valid[:8]
    elif kind=='truncated-body':data=valid[:35]
    elif kind=='bad-object':data=b'%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\n%%EOF'
    elif kind=='out-of-range':locator=Locator('physical_page',2)
    identity=Identity('synthetic','edition',sha256(data).hexdigest(),'revision')
    review=ReviewedPage(identity,locator.index,digest('synthetic'),pixels,renderer,'fixture')
    attest=pdf_review_attestor(identity.workspace,lambda _:data,lambda *_:review)
    assert attest(identity,locator,digest('synthetic')) is (kind=='plain')

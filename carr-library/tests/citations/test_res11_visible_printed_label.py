"""A verified page label needs more than invisible format/combining code points."""
from dataclasses import replace
from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from carr_library.citations.anchors import (
    Identity, Locator, Metadata, format_citation, make_anchor,
    pdf_label_candidates, resolve,
)


@pytest.mark.parametrize('label', [
    '\u200b', '\u2060', '\ufeff', '\u00ad', '\u200c\u200d',
    '\u00a0\u200b ', '\u034f', '\ufe0f', '\u0301\u20dd',
])
def test_format_or_mark_only_label_cannot_be_verified(label):
    candidate = Locator('physical_page', 1, label)
    assert candidate.printed == label
    assert candidate.display() == 'PDF page 1 (printed page unverified)'
    with pytest.raises(ValueError, match='invalid printed label'):
        replace(candidate, verified=True)


@pytest.mark.parametrize('label', [
    'iv', ' 12 ', '١٢', '頁十二', 'י״ב', 'e\u0301', 'A\u200d12', '№ 2',
])
def test_verified_multilingual_label_and_source_stay_exact(label):
    locator = Locator('physical_page', 1, label, True)
    identity = Identity('library', 'edition', 'a' * 64, 'revision')
    raw = 'Ґрунт та citácia 🙂'
    anchor = make_anchor(identity, locator, raw, 0, len(raw),
                         Metadata('Автор', 'Prameň', edition='II'), text_verified=True)
    assert locator.printed == label
    assert format_citation(anchor).endswith(f'p. {label} (PDF page 1)')
    assert resolve(anchor, identity, locator, raw) == anchor.quote == raw


@pytest.mark.parametrize('label', ['\u200b', '\u2060', '\u034f'])
def test_real_pdf_candidate_remains_unverified(label):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.set_page_label(0, 0, prefix=label, style=None)
    stream = BytesIO()
    writer.write(stream)
    candidate, = pdf_label_candidates(PdfReader(BytesIO(stream.getvalue())))
    assert candidate.printed == label and not candidate.verified
    assert 'printed page unverified' in candidate.display()
    with pytest.raises(ValueError, match='invalid printed label'):
        replace(candidate, verified=True)

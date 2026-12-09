"""Blank Unicode placeholders are not independent pagination evidence."""
from dataclasses import asdict, replace
from io import BytesIO
import json

import pytest
from pypdf import PdfReader, PdfWriter

from carr_library.citations.anchors import (
    Identity, Locator, Metadata, digest, format_citation, make_anchor,
    pdf_label_candidates, resolve,
)
from carr_library.research.span_snapshot import restore_span, seal_span


BLANK_LABELS = [
    '\u115f', '\u1160', '\u3164', '\uffa0', '\u2800',
    '\u115f\u1160', '\u2800\u3164', ' \u2800\u200d\u0301 ',
]
RAW = 'Ґрунт та citácia 🙂\nCafe\u0301.'
IDENTITY = Identity('library-A', 'edition-2', 'a' * 64, 'revision-2')
METADATA = Metadata('Автор', 'Prameň', edition=None)


def _encode(item, legacy):
    obj = item if legacy else {'version': 1, 'anchors': [item]}
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


@pytest.mark.parametrize('label', BLANK_LABELS)
def test_blank_label_is_not_verifiable(label):
    candidate = Locator('physical_page', 1, label)
    assert candidate.printed == label
    assert candidate.display() == 'PDF page 1 (printed page unverified)'
    with pytest.raises(ValueError, match='invalid printed label'):
        replace(candidate, verified=True)


@pytest.mark.parametrize('label', ['\u2800⠼⠁', '\u115f\u1161', '12\u3164', '\uffa0iv', '頁\u2800十二', '١٢', 'e\u0301', '1\u200d2'])
def test_visible_content_keeps_exact_unicode_and_offsets(label):
    locator = Locator('physical_page', 1, label, True)
    anchor = make_anchor(IDENTITY, locator, RAW, 0, len(RAW), METADATA, text_verified=True)
    assert locator.printed == label
    assert format_citation(anchor).endswith(f'p. {label} (PDF page 1)')
    assert resolve(anchor, IDENTITY, locator, RAW) == anchor.quote == RAW


@pytest.mark.parametrize('label', BLANK_LABELS)
@pytest.mark.parametrize('legacy', [False, True])
def test_blank_verified_historical_snapshot_rejected_before_authority_callbacks(label, legacy):
    anchor = make_anchor(IDENTITY, Locator('physical_page', 1, '12', True), RAW, 0, len(RAW), METADATA, text_verified=True)
    item = asdict(anchor)
    item['locator']['printed'] = label
    payload = _encode(item, legacy)
    def forbidden(*args):
        pytest.fail('A malformed verified locator must fail before reading or attestation')
    with pytest.raises(ValueError, match='invalid printed label'):
        restore_span(IDENTITY.workspace, payload, digest(payload), forbidden, forbidden)


@pytest.mark.parametrize('label', BLANK_LABELS)
@pytest.mark.parametrize('legacy', [False, True])
def test_pdf_candidate_survives_roundtrip_and_workspace_isolation(label, legacy):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.set_page_label(0, 0, prefix=label, style=None)
    stream = BytesIO()
    writer.write(stream)
    candidate, = pdf_label_candidates(PdfReader(BytesIO(stream.getvalue())))
    assert candidate.printed == label and candidate.verified is False
    anchor = make_anchor(IDENTITY, candidate, RAW, 0, len(RAW), METADATA, text_verified=True)
    def read(identity, locator):
        assert identity == IDENTITY and locator == candidate
        return identity, locator, RAW, True
    def attest(identity, metadata):
        return identity == IDENTITY and metadata == METADATA
    if legacy:
        payload = _encode(asdict(anchor), True)
        checksum = digest(payload)
    else:
        payload, checksum = seal_span(IDENTITY.workspace, [anchor], read, attest)
    context = restore_span(IDENTITY.workspace, payload, checksum, read, attest)
    assert context.page(0).anchor.locator.printed == label
    assert context.clipboard(IDENTITY.workspace, 0, 'quote', read) == RAW
    assert context.clipboard(IDENTITY.workspace, 0, 'citation', read) == (
        'Автор, Prameň, edition unknown, PDF page 1 (printed page unverified)')
    def forbidden(*args):
        pytest.fail('A foreign workspace must not access the source')
    with pytest.raises(ValueError, match='cross-workspace'):
        restore_span('library-B', payload, checksum, forbidden, forbidden)

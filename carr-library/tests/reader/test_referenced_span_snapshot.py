"""Independent reference spans never become one multi-edition quotation."""
from dataclasses import replace
import json

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, digest, make_anchor
from carr_library.research import span_snapshot as codec


@pytest.fixture
def spans():
    first = Identity('workspace', 'first-edition', 'a' * 64, 'first-revision')
    second = Identity('workspace', 'second-edition', 'b' * 64, 'second-revision')
    locations = (Locator('physical_page', 1, 'iv', True), Locator('physical_page', 2))
    raw = {(first, locations[0]): 'Точний перший аркуш.',
           (first, locations[1]): 'Exact second page.',
           (second, locations[0]): 'Independent revised source.'}
    metadata = {first: Metadata('Original author', 'Original title'),
                second: Metadata('Other author', 'Revised title')}
    primary = tuple(make_anchor(first, loc, raw[first, loc], 0, len(raw[first, loc]),
        metadata[first], text_verified=True) for loc in locations)
    anchor = make_anchor(second, locations[0], raw[second, locations[0]], 0,
        len(raw[second, locations[0]]), metadata[second], text_verified=True)
    calls = []
    def load(identity, locator):
        calls.append((identity, locator))
        return identity, locator, raw[identity, locator], True
    attest = lambda identity, value: metadata.get(identity) == value
    _, checksum = codec.seal_span('workspace', (anchor,), load, attest)
    reference = codec.EvidenceReference('topic', 'second-evidence', checksum, (anchor,))
    calls.clear()
    return primary, reference, load, attest, raw, calls


def seal(spans):
    primary, reference, load, attest, *_ = spans
    return codec.seal_referenced_span('workspace', primary, (reference,), load, attest,
                                      lambda ref: ref == reference)


def test_real_multi_page_primary_is_not_joined_with_the_other_edition(spans):
    primary, reference, load, attest, _, calls = spans
    payload, checksum = seal(spans)
    calls.clear()
    context = codec.restore_span('workspace', payload, checksum, load, attest,
                                 attest_reference=lambda ref: ref == reference)
    assert tuple(page.anchor for page in context.pages) == primary
    assert reference.anchors[0].identity in {identity for identity, _ in calls}
    assert len(context.pages) == 2
    assert context.clipboard('workspace', 0, 'quote', load) == primary[0].quote
    assert reference.anchors[0].quote not in context.clipboard('workspace', 0, 'quote', load)


def test_reference_drift_refuses_the_primary_context(spans):
    primary, reference, load, attest, raw, calls = spans
    payload, checksum = seal(spans)
    anchor = reference.anchors[0]
    raw[anchor.identity, anchor.locator] += ' changed'
    with pytest.raises(ValueError):
        codec.restore_span('workspace', payload, checksum, load, attest,
                           attest_reference=lambda ref: ref == reference)


@pytest.mark.parametrize('attestor', [None, lambda ref: False])
def test_missing_or_refused_membership_never_opens_the_primary(spans, attestor):
    _, _, load, attest, _, calls = spans
    payload, checksum = seal(spans)
    calls.clear()
    with pytest.raises(ValueError):
        codec.restore_span('workspace', payload, checksum, load, attest, attest_reference=attestor)
    assert calls == []


@pytest.mark.parametrize('mutate', [
    lambda data: data.update(version=3),
    lambda data: data.update(version=2.0),
    lambda data: data.update(extra='unknown'),
    lambda data: data.update(references=[]),
    lambda data: data['references'][0].update(extra='unknown'),
    lambda data: data['references'][0].update(checksum='not-a-hash'),
    lambda data: data['references'][0]['snapshot'].update(version=2),
])
def test_strict_version_reference_fields_and_canonical_envelope(spans, mutate):
    payload, _ = seal(spans)
    data = json.loads(payload)
    mutate(data)
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    with pytest.raises(ValueError):
        codec.decode_evidence_snapshot(encoded, digest(encoded))


def test_foreign_source_scope_is_rejected_before_historical_reads(spans):
    primary, reference, load, attest, _, calls = spans
    anchor = reference.anchors[0]
    foreign = replace(reference, anchors=(replace(anchor, identity=replace(anchor.identity, workspace='other')),))
    with pytest.raises(ValueError, match='cross-workspace'):
        codec.seal_referenced_span('workspace', primary, (foreign,), load, attest, lambda ref: True)
    assert calls == []


def test_reference_iterator_and_payload_budgets_are_finite(spans, monkeypatch):
    primary, reference, load, attest, _, calls = spans
    read = []
    def infinite():
        while True:
            read.append(1)
            yield replace(reference, evidence='evidence-' + str(len(read)))
    with pytest.raises(ValueError):
        codec.seal_referenced_span('workspace', primary, infinite(), load, attest, lambda ref: True)
    assert len(read) == codec.MAX_REFERENCES + 1 and calls == []
    monkeypatch.setattr(codec, 'MAX_PAYLOAD', 100)
    with pytest.raises(ValueError):
        seal(spans)
    assert calls == []


def test_unreferenced_legacy_span_bytes_are_unchanged(spans):
    primary, _, load, attest, *_ = spans
    assert codec.seal_span('workspace', primary, load, attest) == codec.seal_referenced_span(
        'workspace', primary, (), load, attest, None)

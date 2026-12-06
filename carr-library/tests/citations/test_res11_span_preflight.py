"""Reject malformed citation envelopes before historical metadata or page I/O."""
from dataclasses import asdict, replace
import json

import pytest
from carr_library.citations.anchors import (
    Identity, Locator, Metadata, digest, make_anchor, resolve_span,
)
from carr_library.research.span_snapshot import seal_span, restore_span

I = Identity('library-a', 'edition-1', 'a' * 64, 'revision-1')
M = Metadata('Štefan', 'Історія', edition='II')
RAW = ('Київ cafe\u0301', 'Železnica 🙂')


def anchors():
    return tuple(make_anchor(I, Locator('physical_page', n), raw, 0, len(raw),
                             M, text_verified=True) for n, raw in enumerate(RAW, 1))


def readers(calls):
    def load(identity, locator):
        calls.append(('load', identity, locator))
        return identity, locator, RAW[locator.index - 1], True
    def attest(identity, metadata):
        calls.append(('attest', identity, metadata))
        return True
    return load, attest


@pytest.mark.parametrize('changes', [
    {'raw_sha256': 'not-a-digest'}, {'raw_sha256': None},
    {'quote': 'short'}, {'quote': 17},
    {'metadata': replace(M, author=12)}, {'metadata': None},
    {'locator': None}, {'identity': None},
    {'quote': '\ud800' * len(RAW[1])},
    {'metadata': replace(M, title='bad\ud800')},
])
@pytest.mark.parametrize('operation', ['resolve', 'seal'])
def test_invalid_last_slice_has_no_reader_side_effect(changes, operation):
    first, second = anchors()
    second = replace(second, **changes)
    # Metadata is part of span identity: keep both snapshots equal so the
    # negative test exercises envelope validation, not mixed-metadata rejection.
    if 'metadata' in changes:
        first = replace(first, metadata=changes['metadata'])
    calls = []
    load, attest = readers(calls)
    with pytest.raises(ValueError):
        if operation == 'resolve':
            resolve_span((first, second), load)
        else:
            seal_span(I.workspace, (first, second), load, attest)
    assert calls == []


@pytest.mark.parametrize('legacy', [True, False])
@pytest.mark.parametrize('changes', [
    {'raw_sha256': 'broken'}, {'quote': 'short'}, {'quote': 3},
    {'metadata': replace(M, edition=2026)},
])
def test_checksum_valid_malformed_snapshot_rejected_before_attestation(legacy, changes):
    item = asdict(replace(anchors()[0], **changes))
    payload = json.dumps(item if legacy else {'version': 1, 'anchors': [item]},
                         ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    calls = []
    load, attest = readers(calls)
    with pytest.raises(ValueError):
        restore_span(I.workspace, payload, digest(payload), load, attest)
    assert calls == []


def test_valid_two_page_source_and_unknown_printed_labels_roundtrip():
    original = anchors()
    calls = []
    load, attest = readers(calls)
    payload, checksum = seal_span(I.workspace, original, load, attest)
    result = restore_span(I.workspace, payload, checksum, load, attest)
    assert tuple(p.anchor for p in result.pages) == original
    assert tuple(p.quote for p in result.pages) == RAW
    assert all('printed page unverified' in p.citation for p in result.pages)
    assert all('edition II' in p.citation for p in result.pages)
    assert result.clipboard(I.workspace, 1, 'quote', load) == RAW[1]


def test_well_formed_but_wrong_digest_requires_exact_source_resolution():
    first, second = anchors()
    calls = []
    load, _ = readers(calls)
    with pytest.raises(ValueError, match='source digest or quotation mismatch'):
        resolve_span((first, replace(second, raw_sha256='0' * 64)), load)
    assert [c[0] for c in calls] == ['load', 'load']

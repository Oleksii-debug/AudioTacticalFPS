"""Versioned evidence codec with read-only legacy single-anchor support."""
from dataclasses import asdict, dataclass
from itertools import islice
import json
import re

from ..citations.anchors import Anchor, Identity, Locator, Metadata, digest, validate_span
from ..reader.context import open_context

MAX_PAGES = 64
MAX_PAYLOAD = 2_000_000
MAX_REFERENCES = 32


@dataclass(frozen=True)
class EvidenceReference:
    """One independent saved source span; never part of the primary quotation."""
    topic: str
    evidence: str
    checksum: str
    anchors: tuple[Anchor, ...]

    def __post_init__(self):
        if (any(not isinstance(value, str) or not value.strip() or len(value) > 256
                or '\x00' in value for value in (self.topic, self.evidence))
                or not isinstance(self.checksum, str)
                or re.fullmatch('[0-9a-f]{64}', self.checksum) is None
                or type(self.anchors) is not tuple):
            raise ValueError('invalid independent source reference')
        try:
            self.topic.encode('utf-8', errors='strict')
            self.evidence.encode('utf-8', errors='strict')
        except UnicodeError as exc:
            raise ValueError('invalid independent source reference Unicode') from exc


def _encode(anchors):
    payload = json.dumps({'version': 1, 'anchors': [asdict(a) for a in anchors]},
                         ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    if len(payload.encode('utf-8')) > MAX_PAYLOAD:
        raise ValueError('evidence snapshot too large')
    return payload


def _verify(workspace, anchors, load_page, attest_metadata):
    if not callable(attest_metadata) or not callable(load_page):
        raise ValueError('trusted readers required')
    if not 1 <= len(anchors) <= MAX_PAGES:
        raise ValueError('invalid span size')
    # Reject every malformed envelope before consulting historical metadata or pages.
    validate_span(anchors)
    if any(a.identity.workspace != workspace for a in anchors):
        raise ValueError('cross-workspace or invalid evidence')
    if any(attest_metadata(a.identity, a.metadata) is not True for a in anchors):
        raise ValueError('unattested metadata')
    return open_context(workspace, anchors, load_page)


def seal_span(workspace, anchors, load_page, attest_metadata):
    """Return payload/checksum for caller's authorized topic transaction.

    Notes and topic membership are separate mutable/repository-managed fields.
    The checksum detects accidental corruption, not hostile DB rewriting.
    """
    anchors = tuple(islice(anchors, MAX_PAGES + 1))
    _verify(workspace, anchors, load_page, attest_metadata)
    payload = _encode(anchors)
    return payload, digest(payload)


def _encode_referenced(primary, references):
    if (not 1 <= len(references) <= MAX_REFERENCES
            or any(not isinstance(ref, EvidenceReference) for ref in references)
            or len({(ref.topic, ref.evidence) for ref in references}) != len(references)):
        raise ValueError('invalid source reference count')
    if len(primary) + sum(len(ref.anchors) for ref in references) > MAX_PAGES:
        raise ValueError('referenced evidence exceeds the total source page budget')
    data = dict(version=2, primary=json.loads(_encode(primary)), references=[
        dict(topic=ref.topic, evidence=ref.evidence, checksum=ref.checksum,
             snapshot=json.loads(_encode(ref.anchors))) for ref in references])
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    if len(payload.encode('utf-8')) > MAX_PAYLOAD:
        raise ValueError('evidence snapshot too large')
    return payload


def _verify_referenced(workspace, primary, references, load_page, attest_metadata, attest_reference):
    # Validate all envelopes before any historical page is opened. Every
    # reference has its own contiguous span and independent membership check.
    for anchors in (primary, *(ref.anchors for ref in references)):
        if not 1 <= len(anchors) <= MAX_PAGES:
            raise ValueError('invalid independent source span size')
        validate_span(anchors)
        if any(anchor.identity.workspace != workspace for anchor in anchors):
            raise ValueError('cross-workspace independent source reference')
    if not callable(attest_reference):
        raise ValueError('source reference membership attestor required')
    if any(attest_reference(ref) is not True for ref in references):
        raise ValueError('source reference membership or snapshot changed')
    context = _verify(workspace, primary, load_page, attest_metadata)
    for ref in references:
        _verify(workspace, ref.anchors, load_page, attest_metadata)
    return context


def seal_referenced_span(workspace, primary, references, load_page, attest_metadata,
                         attest_reference):
    """Seal an ordinary primary quote and separate, atomic source bindings."""
    primary = tuple(islice(primary, MAX_PAGES + 1))
    references = tuple(islice(references, MAX_REFERENCES + 1))
    if not references:
        return seal_span(workspace, primary, load_page, attest_metadata)
    payload = _encode_referenced(primary, references)
    _verify_referenced(workspace, primary, references, load_page, attest_metadata, attest_reference)
    return payload, digest(payload)


def _restore_snapshot(workspace, payload, checksum, load_page, attest_metadata, attest_reference):
    anchors, references = decode_evidence_snapshot(payload, checksum)
    if references:
        context = _verify_referenced(workspace, anchors, references, load_page,
                                     attest_metadata, attest_reference)
    else:
        context = _verify(workspace, anchors, load_page, attest_metadata)
    return context, references


def restore_span(workspace, payload, checksum, load_page, attest_metadata, *, attest_reference=None):
    """Return verified Context; no active-revision fallback or joined quote.

    Caller must independently authorize topic and record membership and supply
    historical readers within one consistent read transaction.
    """
    context, _ = _restore_snapshot(workspace, payload, checksum, load_page,
                                   attest_metadata, attest_reference)
    return context


def restore_evidence_snapshot(workspace, payload, checksum, load_page, attest_metadata,
                              *, attest_reference=None):
    """Return verified primary anchors and separate authenticated references.

    Each reference retains its own original topic, evidence, checksum and span.
    Every source and membership is verified before either part is returned.
    Legacy bytes remain unchanged and have no independent references.
    """
    context, references = _restore_snapshot(workspace, payload, checksum, load_page,
                                            attest_metadata, attest_reference)
    return tuple(page.anchor for page in context.pages), references


def restore_anchors(workspace, payload, checksum, load_page, attest_metadata, *, attest_reference=None):
    """Return all verified anchors from either persisted encoding.

    Authenticate the original payload and checksum before decoding. Legacy
    rows are never rewritten or assigned a replacement checksum. The caller
    retains that original checksum when binding a displayed selection to a
    later fresh authorization/copy action.
    """
    context = restore_span(workspace, payload, checksum, load_page, attest_metadata,
                           attest_reference=attest_reference)
    return tuple(page.anchor for page in context.pages)


def decode_evidence_snapshot(payload, checksum):
    """Decode only; returned anchors still need source and membership attestors.

    Version 2 wraps existing version-1 spans without joining their quotations.
    Legacy encodings and their original checksums remain byte-for-byte intact.
    """
    if (not isinstance(payload, str) or len(payload) > MAX_PAYLOAD
            or len(payload.encode('utf-8')) > MAX_PAYLOAD or digest(payload) != checksum):
        raise ValueError('evidence snapshot drift')
    try:
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get('version') != 2:
            return _decode_snapshot(payload, checksum), ()
        if (type(data['version']) is not int or set(data) != {'version', 'primary', 'references'}
                or type(data['references']) is not list
                or not 1 <= len(data['references']) <= MAX_REFERENCES):
            raise ValueError('invalid referenced evidence snapshot')
        def span(value):
            if type(value) is not dict or set(value) != {'version', 'anchors'} or value['version'] != 1:
                raise ValueError('independent source must use the existing span encoding')
            encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            return _decode_snapshot(encoded, digest(encoded))
        primary = span(data['primary'])
        references = []
        for ref in data['references']:
            if type(ref) is not dict or set(ref) != {'topic', 'evidence', 'checksum', 'snapshot'}:
                raise ValueError('invalid source reference snapshot')
            references.append(EvidenceReference(ref['topic'], ref['evidence'], ref['checksum'], span(ref['snapshot'])))
        if _encode_referenced(primary, references) != payload:
            raise ValueError('noncanonical referenced evidence snapshot')
        return primary, tuple(references)
    except (KeyError, TypeError, RecursionError, AttributeError) as exc:
        raise ValueError('invalid referenced evidence snapshot') from exc


def _decode_snapshot(payload, checksum):
    if not isinstance(payload, str) or len(payload) > MAX_PAYLOAD:
        raise ValueError('invalid evidence snapshot size')
    if len(payload.encode('utf-8')) > MAX_PAYLOAD or digest(payload) != checksum:
        raise ValueError('evidence snapshot drift')
    try:
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError('invalid evidence snapshot')
        legacy = 'version' not in data
        if legacy:
            items = [data]
        else:
            if type(data['version']) is not int or data['version'] != 1:
                raise ValueError('unsupported evidence snapshot version')
            if not isinstance(data['anchors'], list) or not 1 <= len(data['anchors']) <= MAX_PAGES:
                raise ValueError('invalid span size')
            items = data['anchors']
        anchors = []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError('invalid anchor snapshot')
            item = dict(item)
            item['identity'] = Identity(**item['identity'])
            item['locator'] = Locator.from_persisted(**item['locator'])
            item['metadata'] = Metadata(**item['metadata'])
            anchors.append(Anchor(**item))
        canonical = (json.dumps(asdict(anchors[0]), ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')) if legacy else _encode(anchors))
        if canonical != payload:
            raise ValueError('noncanonical evidence snapshot')
    except (KeyError, TypeError, RecursionError, AttributeError) as exc:
        raise ValueError('invalid evidence snapshot') from exc
    return tuple(anchors)

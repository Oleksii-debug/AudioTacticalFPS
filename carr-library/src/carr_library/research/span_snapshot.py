"""Versioned evidence codec with read-only legacy single-anchor support."""
from dataclasses import asdict
from itertools import islice
import json

from ..citations.anchors import Anchor, Identity, Locator, Metadata, digest, validate_span
from ..reader.context import open_context

MAX_PAGES = 64
MAX_PAYLOAD = 2_000_000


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
    if any(not isinstance(a, Anchor) or a.identity.workspace != workspace for a in anchors):
        raise ValueError('cross-workspace or invalid evidence')
    # Reject malformed geometry before consulting historical metadata or pages.
    validate_span(anchors)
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


def restore_span(workspace, payload, checksum, load_page, attest_metadata):
    """Return verified Context; no active-revision fallback or joined quote.

    Caller must independently authorize topic and record membership and supply
    historical readers within one consistent read transaction.
    """
    anchors = _decode_snapshot(payload, checksum)
    return _verify(workspace, anchors, load_page, attest_metadata)


def restore_anchors(workspace, payload, checksum, load_page, attest_metadata):
    """Return all verified anchors from either persisted encoding.

    Authenticate the original payload and checksum before decoding. Legacy
    rows are never rewritten or assigned a replacement checksum. The caller
    retains that original checksum when binding a displayed selection to a
    later fresh authorization/copy action.
    """
    context = restore_span(workspace, payload, checksum, load_page, attest_metadata)
    return tuple(page.anchor for page in context.pages)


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
            item['locator'] = Locator(**item['locator'])
            item['metadata'] = Metadata(**item['metadata'])
            anchors.append(Anchor(**item))
        canonical = (json.dumps(asdict(anchors[0]), ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')) if legacy else _encode(anchors))
        if canonical != payload:
            raise ValueError('noncanonical evidence snapshot')
    except (KeyError, TypeError, RecursionError, AttributeError) as exc:
        raise ValueError('invalid evidence snapshot') from exc
    return tuple(anchors)

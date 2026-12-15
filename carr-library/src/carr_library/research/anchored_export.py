"""Bridge authenticated saved anchors to existing export, without cached raw text."""
from dataclasses import dataclass
import re
from ..citations.anchors import Anchor, Identity, Locator, Metadata, resolve_span, validate_span
from .evidence_export import (Evidence, SourceReference, _check_references,
                              _identity, _validate_export_request, export_topic)
from .span_snapshot import EvidenceReference, MAX_PAGES, MAX_REFERENCES


@dataclass(frozen=True)
class SavedEvidence:
    topic_id: str
    evidence_id: str
    anchor: Anchor
    note: str = ''
    span: tuple[Anchor, ...] = ()
    checksum: str = ''
    references: tuple[EvidenceReference, ...] = ()

    @property
    def anchors(self):
        """Ordered source slices; ``anchor`` remains the first-page convenience."""
        return self.span or (self.anchor,)

    @property
    def source_anchors(self):
        """Distinct cited slices for individual search/display, never one span.

        A reference can bind the original record containing the primary quote.
        Keep that membership receipt without displaying or indexing it twice.
        Different editions, revisions and positions remain distinct even when
        their quotation text happens to be identical.
        """
        sources = list(self.anchors)
        for reference in self.references:
            for anchor in reference.anchors:
                if anchor not in sources:
                    sources.append(anchor)
        return tuple(sources)


def _sources(row):
    """Group equal complete spans without discarding any membership receipt."""
    if (type(row.references) is not tuple or len(row.references) > MAX_REFERENCES
            or any(not isinstance(ref, EvidenceReference) or type(ref.anchors) is not tuple
                   for ref in row.references)):
        raise ValueError('invalid saved source references')
    receipts = tuple(SourceReference(ref.topic, ref.evidence, ref.checksum)
                     for ref in row.references)
    _check_references(row.topic_id, row.evidence_id, receipts)
    if row.references and len(row.anchors) + sum(len(ref.anchors) for ref in row.references) > MAX_PAGES:
        raise ValueError('referenced evidence exceeds the total source page budget')
    groups = [(row.anchors, [])]
    for ref, receipt in zip(row.references, receipts):
        for anchors, memberships in groups:
            if anchors == ref.anchors:
                memberships.append(receipt)
                break
        else:
            groups.append((ref.anchors, [receipt]))
    return tuple((anchors, tuple(memberships)) for anchors, memberships in groups)


def _preflight_source(workspace, anchors):
    for anchor in anchors:
        if (not isinstance(anchor, Anchor) or not isinstance(anchor.identity, Identity)
                or not isinstance(anchor.locator, Locator)
                or anchor.identity.workspace != workspace):
            raise ValueError('invalid or cross-scope saved evidence')
        meta = anchor.metadata
        if (not isinstance(meta, Metadata) or not isinstance(meta.title, str)
                or any(value is not None and not isinstance(value, str)
                       for value in (meta.author, meta.edition, meta.volume))):
            raise ValueError('invalid saved evidence metadata')
        for value in (meta.title, meta.author, meta.edition, meta.volume):
            if value is not None:
                try:
                    value.encode('utf-8', errors='strict')
                except UnicodeError as exc:
                    raise ValueError('invalid saved evidence metadata Unicode') from exc
    validate_span(anchors)
    for anchor in anchors:
        if (not isinstance(anchor.raw_sha256, str)
                or re.fullmatch('[0-9a-f]{64}', anchor.raw_sha256) is None
                or not isinstance(anchor.quote, str)
                or len(anchor.quote) != anchor.end - anchor.start):
            raise ValueError('invalid saved source digest or quotation')
        try:
            anchor.quote.encode('utf-8', errors='strict')
        except UnicodeError as exc:
            raise ValueError('invalid saved quotation Unicode') from exc


def export_saved(workspace, topic, rows, load_page, *, format='text', title='Research dossier'):
    """Use repository-authenticated rows and a scoped historical page loader.

    The caller must supply both within one consistent read transaction. A
    saved anchor is trusted only after repository authentication, including
    its metadata snapshot and topic membership. No active-revision fallback.
    """
    _validate_export_request(format, title)
    try:
        _identity(workspace)
        _identity(topic)
    except ValueError as exc:
        raise ValueError('scope required') from exc
    if not callable(load_page):
        raise ValueError('trusted historical page loader required')
    rows = tuple(rows)
    seen, sources = set(), []
    for row in rows:
        if (not isinstance(row, SavedEvidence) or not isinstance(row.anchor, Anchor)
                or row.topic_id != topic or not isinstance(row.note, str)
                or type(row.span) is not tuple or row.anchors[0] != row.anchor):
            raise ValueError('invalid or cross-scope saved evidence')
        _identity(row.evidence_id)
        if row.evidence_id in seen:
            raise ValueError('invalid or cross-scope saved evidence')
        try:
            row.note.encode('utf-8', errors='strict')
        except UnicodeError as exc:
            raise ValueError('invalid saved evidence note Unicode') from exc
        # Preflight the entire batch before resolving any page. A late malformed
        # span must not cause earlier historical sources to be opened first.
        groups = _sources(row)
        for anchors, _ in groups:
            _preflight_source(workspace, anchors)
        sources.append(groups)
        seen.add(row.evidence_id)
    resolved = []
    for row, groups in zip(rows, sources):
        for source_index, (anchors, memberships) in enumerate(groups, 1):
            pairs = resolve_span(anchors, load_page)
            for position, (anchor, raw) in enumerate(pairs, 1):
                i, loc, meta = anchor.identity, anchor.locator, anchor.metadata
                resolved.append(Evidence(
                    workspace_id=workspace, topic_id=topic, evidence_id=row.evidence_id,
                    edition_id=i.edition_id, revision_id=i.revision, asset_sha256=i.asset_sha256,
                    raw_text_sha256=anchor.raw_sha256, kind=loc.kind,
                    physical_index=loc.index if loc.kind == 'physical_page' else None,
                    segment_index=loc.index if loc.kind == 'logical_segment' else None,
                    printed_label=loc.printed, printed_label_verified=loc.has_verified_printed_label,
                    raw_text=raw, start=anchor.start, end=anchor.end, quote=anchor.quote,
                    title=meta.title, author=meta.author or '', edition=meta.edition or '',
                    volume=meta.volume or '', verified=True, note=row.note if source_index == 1 else '',
                    span_index=position, span_count=len(pairs), source_index=source_index,
                    source_count=len(groups), source_references=memberships))
    return export_topic(workspace, topic, resolved, format=format, title=title)

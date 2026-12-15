"""Citation boundary: exact Unicode offsets and immutable metadata snapshots."""
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _is_noncharacter(ch):
    """Unicode permanently reserves these 66 scalar values for internal use."""
    code = ord(ch)
    return 0xFDD0 <= code <= 0xFDEF or (code & 0xFFFF) in (0xFFFE, 0xFFFF)


def _has_label_base(value, *, historical=False):
    """Distinguish a missing display label from a label with a real base.

    Do not normalize or replace stored metadata. A format control, combining
    mark, whitespace, noncharacter or known blank placeholder alone is not an edition.
    The existing printed-page authority check also uses this predicate.
    """
    return isinstance(value, str) and any(
        not ch.isspace() and unicodedata.category(ch) not in ('Cc', 'Cf', 'Cs', 'Mn', 'Me')
        and (historical or not _is_noncharacter(ch))
        and ch not in '\u115f\u1160\u3164\uffa0\u2800' for ch in value)


def has_visible_label_base(value):
    """Whether a label has a visible base under current authority rules."""
    return _has_label_base(value)


@dataclass(frozen=True)
class Locator:
    kind: str
    index: int
    printed: str | None = None
    verified: bool = False

    @classmethod
    def from_persisted(cls, kind, index, printed=None, verified=False):
        """Rehydrate an original flag without granting new label authority."""
        if verified is not True or has_visible_label_base(printed):
            return cls(kind, index, printed, verified)
        # Construct a fresh private value, then validate the exact old flag.
        # The public constructor remains strict and has no bypass parameter.
        result = cls(kind, index, printed, False)
        object.__setattr__(result, 'verified', True)
        result._validate(historical=True)
        return result

    @property
    def has_verified_printed_label(self):
        return self.verified and has_visible_label_base(self.printed)

    def __post_init__(self):
        self._validate(historical=False)

    def _validate(self, *, historical):
        if self.kind not in ('physical_page', 'logical_segment') or type(self.index) is not int or self.index < 1:
            raise ValueError('invalid locator')
        if type(self.verified) is not bool or (self.printed is not None and not isinstance(self.printed, str)):
            raise ValueError('invalid label state')
        if self.printed is not None:
            if '\x00' in self.printed:
                raise ValueError('invalid printed label')
            try:
                self.printed.encode('utf-8', errors='strict')
            except UnicodeError as exc:
                raise ValueError('invalid printed label') from exc
        if self.verified and self.printed is not None and any(
                unicodedata.category(ch) in ('Cc', 'Zl', 'Zp') or
                ch in '\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069'
                for ch in self.printed):
            raise ValueError('invalid printed label')
        if self.kind == 'logical_segment' and (self.printed is not None or self.verified):
            raise ValueError('unpaginated source cannot have printed page')
        if self.verified and not (isinstance(self.printed, str) and self.printed.strip()):
            raise ValueError('verified label required')
        # Whitespace, format controls, nonspacing/enclosing marks and known
        # blank placeholders (Hangul fillers and blank Braille) alone cannot
        # establish a printed page label. Preserve original candidate text and
        # legitimate labels containing these characters alongside a base.
        if self.verified and not has_visible_label_base(self.printed):
            # Old snapshots could carry a reserved-only label with verified=True.
            # Only rehydration may preserve that exact flag and label.
            if not historical or not _has_label_base(self.printed, historical=True):
                raise ValueError('invalid printed label: no base character')

    def display(self):
        if self.kind == 'logical_segment':
            return f'Segment {self.index} (unpaginated)'
        if self.has_verified_printed_label:
            return f'p. {self.printed} (PDF page {self.index})'
        return f'PDF page {self.index} (printed page unverified)'


def pdf_label_candidates(reader):
    """Reuse pypdf's label decoder; metadata is not proof of printed pagination."""
    count = len(reader.pages)
    if '/PageLabels' not in reader.root_object:
        return tuple(Locator('physical_page', i) for i in range(1, count + 1))
    labels = reader.page_labels
    if len(labels) != count:
        raise ValueError('page label count mismatch')
    return tuple(Locator('physical_page', i, label or None) for i, label in enumerate(labels, 1))


@dataclass(frozen=True)
class Identity:
    workspace: str
    edition_id: str
    asset_sha256: str
    revision: str

    def __post_init__(self):
        for value in (self.workspace, self.edition_id, self.revision):
            if not isinstance(value, str) or not value.strip() or '\x00' in value:
                raise ValueError('missing or invalid source identity')
            try:
                value.encode('utf-8', errors='strict')
            except UnicodeError as exc:
                raise ValueError('invalid source identity') from exc
        if not isinstance(self.asset_sha256, str) or not re.fullmatch('[0-9a-f]{64}', self.asset_sha256):
            raise ValueError('invalid asset digest')


@dataclass(frozen=True)
class Metadata:
    author: str | None
    title: str
    volume: str | None = None
    edition: str | None = None


@dataclass(frozen=True)
class Anchor:
    identity: Identity
    locator: Locator
    raw_sha256: str
    raw_length: int
    start: int
    end: int
    quote: str
    metadata: Metadata


def make_anchor(identity, locator, raw, start, end, metadata, *, text_verified):
    if text_verified is not True:
        raise ValueError('unverified extraction')
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw):
        raise ValueError('invalid source offsets')
    return Anchor(identity, locator, digest(raw), len(raw), start, end, raw[start:end], metadata)


def _validate_anchor_offsets(anchor):
    # Python equality treats True and 1, or 1.0 and 1, as identical. A
    # persisted anchor must nevertheless carry exact integer source offsets.
    if (not isinstance(anchor, Anchor)
            or type(anchor.raw_length) is not int
            or type(anchor.start) is not int or type(anchor.end) is not int
            or not 0 <= anchor.start < anchor.end <= anchor.raw_length):
        raise ValueError('invalid source offsets')


def _validate_anchor(anchor):
    """Admit the complete inert envelope before any historical reader is called."""
    _validate_anchor_offsets(anchor)
    if (type(anchor) is not Anchor or type(anchor.identity) is not Identity
            or type(anchor.locator) is not Locator or type(anchor.metadata) is not Metadata
            or type(anchor.raw_sha256) is not str
            or re.fullmatch('[0-9a-f]{64}', anchor.raw_sha256) is None
            or type(anchor.quote) is not str or len(anchor.quote) != anchor.end - anchor.start):
        raise ValueError('invalid source anchor')
    values = (anchor.metadata.author, anchor.metadata.title,
              anchor.metadata.volume, anchor.metadata.edition)
    if any(value is not None and type(value) is not str for value in values):
        raise ValueError('invalid source metadata')
    try:
        anchor.quote.encode('utf-8', errors='strict')
        for value in values:
            if value is not None:
                value.encode('utf-8', errors='strict')
    except UnicodeError as exc:
        raise ValueError('invalid source anchor Unicode') from exc


def resolve(anchor, identity, locator, raw):
    """Caller loads the authorized exact sealed revision, not the current page."""
    _validate_anchor(anchor)
    if anchor.identity != identity or anchor.locator != locator:
        raise ValueError('source identity or locator mismatch')
    rebuilt = make_anchor(identity, locator, raw, anchor.start, anchor.end,
                          anchor.metadata, text_verified=True)
    if rebuilt != anchor:
        raise ValueError('source digest or quotation mismatch')
    return raw


def validate_span(anchors):
    """Cross-page evidence is an ordered tuple of exact slices, never joined as a raw quote."""
    anchors = tuple(anchors)
    if not anchors:
        raise ValueError('empty span')
    for anchor in anchors:
        _validate_anchor(anchor)
    for a, b in zip(anchors, anchors[1:]):
        if (a.identity != b.identity or a.metadata != b.metadata or
                a.locator.kind != b.locator.kind or b.locator.index != a.locator.index + 1 or
                a.end != a.raw_length or b.start != 0):
            raise ValueError('non-contiguous or mixed source span')
    return tuple(anchors)


def format_citation(anchor):
    m = anchor.metadata
    fields = [m.author if has_visible_label_base(m.author) else 'Unknown author',
              m.title if has_visible_label_base(m.title) else 'Unknown title']
    if has_visible_label_base(m.volume):
        fields.append(f'vol. {m.volume}')
    edition = m.edition if has_visible_label_base(m.edition) else 'unknown'
    fields.append(f'edition {edition}')
    return ', '.join([*fields, anchor.locator.display()])


@dataclass(frozen=True)
class LabelCorrection:
    """An explicit proposed map revision; persist append-only in storage, not in place."""
    identity: Identity
    previous: Locator
    replacement: Locator
    reason: str
    reviewer: str
    evidence_sha256: str

    def __post_init__(self):
        if (self.previous.kind != 'physical_page' or self.replacement.kind != 'physical_page'
                or self.previous.index != self.replacement.index):
            raise ValueError('label correction cannot change physical source')
        if self.previous == self.replacement:
            raise ValueError('no label change')
        if not all(isinstance(v, str) and v.strip() for v in (self.reason, self.reviewer)):
            raise ValueError('manual verification requires provenance')
        if not isinstance(self.evidence_sha256, str) or not re.fullmatch('[0-9a-f]{64}', self.evidence_sha256):
            raise ValueError('invalid verification evidence digest')


def resolve_span(anchors, load_page):
    """Resolve every page through caller's authorized historical source reader.

    load_page(identity, locator) -> (identity, locator, raw_text, text_verified).
    Returns separate (anchor, raw context) pairs; no artificial joining of quotations.
    """
    pairs = []
    for a in validate_span(anchors):
        identity, locator, raw, verified = load_page(a.identity, a.locator)
        if verified is not True:
            raise ValueError('unverified extraction')
        pairs.append((a, resolve(a, identity, locator, raw)))
    return tuple(pairs)


def format_span_citation(anchors, load_page):
    """Format only fully resolved pages, enumerating labels rather than inventing ranges."""
    pairs = resolve_span(anchors, load_page)
    first = pairs[0][0]
    if len(pairs) == 1:
        return format_citation(first)
    # Reuse the single-page formatter, retaining its exact metadata prefix.
    prefix = format_citation(first).removesuffix(first.locator.display())
    return prefix + '; '.join(a.locator.display() for a, _ in pairs)

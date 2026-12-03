"""More/clipboard candidate; all source resolution belongs to citations.anchors."""
from dataclasses import dataclass
from itertools import islice
import re

from ..citations.anchors import Anchor, Identity, Locator, Metadata, format_citation, resolve_span


# Match the existing persisted evidence span admission limit (span_snapshot.MAX_PAGES).
MAX_CONTEXT_PAGES = 64


@dataclass(frozen=True)
class ContextPage:
    anchor: Anchor
    raw_text: str
    citation: str

    @property
    def quote(self):
        return self.anchor.quote


@dataclass(frozen=True)
class Context:
    pages: tuple[ContextPage, ...]

    def page(self, position):
        """Zero-based navigation within the verified span; no wraparound."""
        if type(position) is not int or not 0 <= position < len(self.pages):
            raise IndexError('context page outside span')
        return self.pages[position]

    def clipboard(self, workspace, position, mode, load_page):
        """One page per exact quote; never concatenate fragments into a false quote."""
        if type(mode) is not str or mode not in ('quote', 'citation', 'both'):
            raise ValueError('unknown clipboard mode')
        self.page(position)  # Admission only; never use the cached page for copying.
        current = open_context(workspace, (p.anchor for p in self.pages), load_page)
        page = current.page(position)
        if mode == 'quote':
            return page.quote
        if mode == 'citation':
            return page.citation
        return page.quote + '\n\nCitation: ' + page.citation


def open_context(workspace, anchors, load_page):
    """Resolve all slices before returning anything; caller supplies authorized loader.

    No current-revision fallback, source file open, network, or clipboard writes.
    The host must discard the context on workspace switch; copy re-resolves.
    """
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError('workspace required')
    if not callable(load_page):
        raise ValueError('authorized context reader required')
    try:
        anchors = tuple(islice(anchors, MAX_CONTEXT_PAGES + 1))
    except TypeError as exc:
        raise ValueError('invalid context anchors') from exc
    if not 1 <= len(anchors) <= MAX_CONTEXT_PAGES:
        raise ValueError('context must contain one to 64 pages')
    for a in anchors:
        if (type(a) is not Anchor or type(a.identity) is not Identity
                or type(a.locator) is not Locator or type(a.metadata) is not Metadata
                or type(a.raw_length) is not int or type(a.start) is not int
                or type(a.end) is not int or not 0 <= a.start < a.end <= a.raw_length
                or type(a.quote) is not str or len(a.quote) != a.end - a.start
                or type(a.raw_sha256) is not str or not re.fullmatch('[0-9a-f]{64}', a.raw_sha256)):
            raise ValueError('invalid context anchor')
        if any(value is not None and type(value) is not str for value in (
                a.metadata.author, a.metadata.title, a.metadata.volume, a.metadata.edition)):
            raise ValueError('invalid context metadata')
        if a.identity.workspace != workspace:
            raise ValueError('cross-workspace context')
    pairs = resolve_span(anchors, load_page)
    return Context(tuple(ContextPage(a, raw, format_citation(a)) for a, raw in pairs))

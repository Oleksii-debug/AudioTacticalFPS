"""Controlled source adapter using the real immutable citation anchor contract."""
from hashlib import sha256
from types import SimpleNamespace

from carr_library.citations.anchors import Identity, Locator, Metadata, format_citation, make_anchor


def bound_source(workspace, edition, revision, fixture_id, raw, start=0, end=None):
    locator = Locator('logical_segment', 1)
    identity = Identity(workspace, edition, sha256(raw.encode('utf-8')).hexdigest(), revision)
    anchor = make_anchor(identity, locator, raw, start, len(raw) if end is None else end,
                         Metadata(None, fixture_id), text_verified=True)
    citation = format_citation(anchor)
    hit = SimpleNamespace(edition_id=edition, workspace=workspace, verified=True,
                          quote=anchor.quote, ref=edition, revision=revision,
                          title=fixture_id, author='Unknown author', edition='',
                          page=locator.display(), citation=citation)
    page = SimpleNamespace(anchor=anchor, raw_text=raw, citation=citation)
    return hit, page

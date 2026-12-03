"""The evaluator must bind each ranked hit to its independently reopened source."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from carr_library.citations.anchors import Locator, format_citation
from _res11_source_fixture import bound_source

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import verify_hit_sources

RAW = 'quoted first; quoted second'


def control():
    # The second occurrence is deliberately selected. A substring membership
    # check alone cannot prove the identity or offsets of the reopened anchor.
    start = RAW.rindex('quoted')
    return bound_source('workspace', 'edition', 'revision', 'a', RAW, start, start + 6)


def invoke(hit, pages, copied='quoted'):
    app = SimpleNamespace(context=lambda *args: SimpleNamespace(pages=pages),
                          copy=lambda *args: copied)
    return verify_hit_sources(app, 'workspace', {'a': RAW}, {'edition': 'a'}, [hit])


@pytest.mark.parametrize('mutation', [
    'foreign-workspace', 'foreign-edition', 'foreign-revision', 'foreign-asset',
    'wrong-raw-text', 'wrong-raw-hash', 'wrong-raw-length', 'bool-offset',
    'wrong-offset', 'wrong-anchor-quote', 'wrong-title', 'wrong-locator',
    'false-page', 'false-citation', 'wrong-hit-title', 'wrong-context-citation',
    'no-pages', 'two-pages', 'truthy-int-verified', 'truthy-string-verified',
])
def test_source_context_mismatch_is_rejected(mutation):
    hit, page = control()
    anchor = page.anchor
    if mutation.startswith('foreign-'):
        field, value = {
            'foreign-workspace': ('workspace', 'other'),
            'foreign-edition': ('edition_id', 'other'),
            'foreign-revision': ('revision', 'other'),
            'foreign-asset': ('asset_sha256', '0' * 64),
        }[mutation]
        anchor = replace(anchor, identity=replace(anchor.identity, **{field: value}))
    elif mutation == 'wrong-raw-text':
        page.raw_text = 'quoted unrelated source'
    elif mutation == 'wrong-raw-hash':
        anchor = replace(anchor, raw_sha256='0' * 64)
    elif mutation == 'wrong-raw-length':
        anchor = replace(anchor, raw_length=len(RAW) + 1)
    elif mutation == 'bool-offset':
        anchor = replace(anchor, start=True)
    elif mutation == 'wrong-offset':
        anchor = replace(anchor, start=1, end=7)
    elif mutation == 'wrong-anchor-quote':
        anchor = replace(anchor, quote='forged')
    elif mutation == 'wrong-title':
        anchor = replace(anchor, metadata=replace(anchor.metadata, title='foreign'))
        hit.title = 'foreign'
    elif mutation == 'wrong-locator':
        anchor = replace(anchor, locator=Locator('logical_segment', 2))
        hit.page = anchor.locator.display()
    elif mutation == 'false-page':
        hit.page = 'p. 10 (PDF page 10)'
    elif mutation == 'false-citation':
        hit.citation = 'Unrelated title'
    elif mutation == 'wrong-hit-title':
        hit.title = 'Unrelated title'
    elif mutation == 'truthy-int-verified':
        hit.verified = 1
    elif mutation == 'truthy-string-verified':
        hit.verified = 'true'
    page.anchor = anchor
    if mutation in ('wrong-title', 'wrong-locator'):
        page.citation = hit.citation = format_citation(anchor)
    if mutation == 'wrong-context-citation':
        page.citation = 'Unrelated title'
    pages = () if mutation == 'no-pages' else (page, page) if mutation == 'two-pages' else (page,)
    with pytest.raises(RuntimeError, match='original-source verification'):
        invoke(hit, pages)


def test_exact_context_and_copy_are_accepted():
    hit, page = control()
    assert invoke(hit, (page,)) == ['a']
    assert page.anchor.start == RAW.rindex('quoted')


def test_matching_context_does_not_replace_clipboard_verification():
    hit, page = control()
    with pytest.raises(RuntimeError, match='original-source verification'):
        invoke(hit, (page,), copied='different')

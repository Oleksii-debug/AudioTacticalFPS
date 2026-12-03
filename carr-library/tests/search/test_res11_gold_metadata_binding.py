"""Gold citation evidence must bind metadata independently of returned strings."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import verify_hit_sources
from carr_library.citations.anchors import format_citation
from _res11_source_fixture import bound_source


def check(metadata_changes, raw):
    hit, page = bound_source('selected', 'edition-id', 'rev-1', 'gold-id', raw, 1, len(raw) - 1)
    page.anchor = replace(page.anchor, metadata=replace(page.anchor.metadata, **metadata_changes))
    # A consistently wrong citation in both surfaces must not pass the audit.
    page.citation = hit.citation = format_citation(page.anchor)
    app = SimpleNamespace(context=lambda *args: SimpleNamespace(pages=(page,)),
                          copy=lambda *args: hit.quote)
    return verify_hit_sources(app, 'selected', {'gold-id': raw}, {'edition-id': 'gold-id'}, [hit])


@pytest.mark.parametrize('raw', ['Звіт про воду.', 'Správa o vode.'])
@pytest.mark.parametrize('changes', [
    {'author': 'Invented author'}, {'volume': '2'}, {'edition': '2025'},
    {'author': ''}, {'volume': ''}, {'edition': ''},
    {'author': 'A', 'volume': '3', 'edition': 'first'},
    {'title': 'different-gold-id'},
])
def test_unprovided_or_changed_metadata_rejected(changes, raw):
    with pytest.raises(RuntimeError, match='original-source verification'):
        check(changes, raw)


@pytest.mark.parametrize('raw', ['Звіт про воду.', 'Správa o vode.', 'A report on water.'])
def test_exact_imported_metadata_and_unknown_fields_accepted(raw):
    assert check({}, raw) == ['gold-id']

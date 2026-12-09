"""Fallback disclosure is operation-local and does not require any model download."""
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.semantic import OfflineSemanticRanker


class OverBudgetTokenizer:
    """Exercise only the fallback boundary; never impersonate model inference."""
    truncation = padding = None

    def encode(self, text, add_special_tokens=True):
        return SimpleNamespace(ids=list(range(129)), offsets=[(0, 0)] * 129,
                               special_tokens_mask=[1] * 129, overflowing=[])


def test_available_model_budget_fallback_is_reported_without_results(tmp_path):
    ranker = object.__new__(OfflineSemanticRanker)
    ranker.tokenizer = OverBudgetTokenizer()
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    workspace = app.create_workspace('Fallback fixture')
    app.add_text(workspace, 'Document', 'A source about railway history.')
    messages = []
    assert app.search(workspace, 'botanical flowers', mode='semantic', on_status=messages.append) == ()
    assert len(messages) == 1
    assert 'Keyword search used.' in messages[0]
    assert 'Shorten the query' in messages[0]
    # No status is stored on the shared application or leaked to a later query.
    later = []
    assert app.search(workspace, 'railway', on_status=later.append)[0].verified
    assert later == []


@pytest.mark.parametrize('model', ['unavailable', 'capacity'])
@pytest.mark.parametrize('observe_status', [False, True])
def test_paged_fallback_keeps_route_on_exact_result_without_status_observer(tmp_path, model, observe_status):
    ranker = None
    if model == 'capacity':
        # A controlled tokenizer admission failure; this never runs a model.
        ranker = object.__new__(OfflineSemanticRanker)
        ranker.tokenizer = OverBudgetTokenizer()
    app = LibraryApp(tmp_path / 'library', semantic_ranker=ranker)
    workspace = app.create_workspace('Retained fallback route')
    raw = 'A source about railway history.'
    app.add_text(workspace, 'Document', raw)
    messages = []
    page = app.search_page(workspace, 'railway', mode='semantic',
                           on_status=messages.append if observe_status else None)
    hit, = page.results
    prefix = ('Local model unavailable; this page uses keyword ranking.' if model == 'unavailable'
              else 'The local model window budget was reached; this page uses keyword ranking.')
    expected_reason = ('Semantic model unavailable; using lexical thematic search.'
                       if model == 'unavailable' else
                       prefix + ' lexical BM25 with controlled variants; not semantic verification')
    assert hit.reason == expected_reason
    assert messages == ([prefix] if observe_status else [])
    assert hit.verified is True and hit.quote == raw
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == raw
    # Subsequent literal/thematic operations cannot inherit an earlier fallback.
    later = app.search_page(workspace, 'railway', mode='thematic').results[0]
    assert later.reason == 'lexical BM25 with controlled variants; not semantic verification'
    assert later.quote == hit.quote and later.citation == hit.citation

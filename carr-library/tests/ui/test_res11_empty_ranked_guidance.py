"""Recovery guidance for a complete empty ranked-search page."""
from types import SimpleNamespace
import pytest
from carr_library.ui.federated_search import result_summary

GUIDANCE = {
    'en': {'thematic': 'No thematic excerpts matched the search concepts. Try fewer keywords or semantic search; a keyword match does not establish an answer.', 'semantic': 'No semantic excerpts were returned on this search page. This does not prove that the answer is absent. Try another wording or exact keywords.'},
    'uk': {'thematic': 'Не знайдено тематичних уривків за поняттями запиту. Спробуйте менше ключових слів або семантичний пошук; збіг слів не підтверджує відповідь.', 'semantic': 'На цій сторінці пошуку немає семантичних уривків. Це не доводить, що відповіді немає. Спробуйте інше формулювання або точні ключові слова.'},
}

@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['thematic', 'semantic', 'phrase', 'word', 'terms', 'advanced'])
@pytest.mark.parametrize('state', ['unpaged', 'continuation', 'exhausted', 'has_hits'])
def test_empty_ranked_search_guidance(language, mode, state):
    hits = (SimpleNamespace(result=SimpleNamespace(verified=True)),) if state == 'has_hits' else ()
    session = SimpleNamespace(hits=hits, groups=(SimpleNamespace(workspace='a', hits=hits),))
    page = None if state == 'unpaged' else SimpleNamespace(
        next_cursor='next' if state == 'continuation' else None,
        scanned_segments=1, scanned_libraries=1, selected_libraries=1)
    raw = 'Diagnostic {unchanged} & українська'
    text = result_summary(session, {'a': 'Library {unchanged}'}, 10, page,
                          (raw, raw), language, mode=mode)
    for ranked_mode, message in GUIDANCE[language].items():
        assert (message in text) == (mode == ranked_mode and state in ('unpaged', 'exhausted'))
    assert text.endswith('\n' + raw)
    assert text.count(raw) == 1
    assert 'Library {unchanged}' in text
    if state == 'continuation':
        assert ('an empty page is not exhaustion' if language == 'en' else
                'порожня сторінка не означає завершення') in text

def test_legacy_summary_call_without_mode_remains_unchanged():
    session = SimpleNamespace(hits=(), groups=())
    text = result_summary(session, {}, 10, None, ())
    assert all(message not in text for message in GUIDANCE['en'].values())

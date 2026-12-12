"""Local routing and pacing boundaries, without a speech engine or network."""
import pytest

from carr_library.reader import language_routing as routing
from carr_library.reader.pacing import PacedText


@pytest.mark.parametrize('language,margin,locale,routes,expected', [
    ('uk', 15, 'en-US', {'uk': object()}, 'uk'),
    ('en', 15, 'en-US', {'uk': object()}, None),
    ('en', 10, 'EN_us', {'uk': object()}, None),
    ('de', 9, 'en-US', {'uk': object()}, None),
], ids=['assigned', 'default', 'normalized-default', 'ambiguous'])
def test_resolved_language(monkeypatch, language, margin, locale, routes, expected):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: [(language, margin), ('xx', 0)])
    assert routing.resolve_language('A sufficiently long synthetic passage.', locale, routes) == expected


def test_nonfinite_ranking_never_selects_the_default_voice(monkeypatch):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: [('fr', float('nan')), ('xx', 0)])
    with pytest.raises(ValueError, match='invalid ranking.*explicitly selected voice'):
        routing.resolve_language('A sufficiently long synthetic passage.', 'en-US', {'uk': object()})


@pytest.mark.parametrize('language', ['de', 'fr', 'ja', 'uk'])
def test_unassigned_language_stops_before_synthesis(monkeypatch, language):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: [(language, 15), ('xx', 0)])
    with pytest.raises(ValueError, match=f'language {language}'):
        routing.resolve_language('A sufficiently long synthetic passage.', 'en-US', {'sk': object()})


def test_short_sample_does_not_load_classifier(monkeypatch):
    def forbidden():
        pytest.fail('Short text must not load the classifier')
    monkeypatch.setattr(routing, '_ranker', forbidden)
    assert routing.resolve_language('Так.', 'en-US', {'uk': object()}) is None


@pytest.mark.parametrize('now', [10**400, -(10**400), float('inf'), float('nan')],
                         ids=['huge-positive', 'huge-negative', 'infinity', 'nan'])
def test_invalid_clock_preserves_playback_state(now):
    paced = PacedText('one two', 0, 7)
    with pytest.raises(ValueError, match='monotonic'):
        paced.play(now)
    assert paced.current is None and paced.state == 'ready' and paced.deadline is None
    first = paced.play(0)
    deadline = paced.deadline
    with pytest.raises(ValueError, match='monotonic'):
        paced.tick(now)
    assert paced.current == first and paced.state == 'playing' and paced.deadline == deadline
    assert paced.tick(deadline).text == 'two'

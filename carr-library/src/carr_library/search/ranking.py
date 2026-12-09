"""Explicit ordering choices for already-admitted local search results."""

RANKINGS = ('diverse', 'relevance')
RANKED_MODES = ('thematic', 'semantic')


def validate_ranking(ranking, *, mode=None):
    if type(ranking) is not str or ranking not in RANKINGS:
        raise ValueError('Choose work diversity or relevance ranking.')
    if mode is not None and mode not in RANKED_MODES and ranking != 'diverse':
        raise ValueError('Relevance ranking requires thematic or semantic search.')
    return ranking

import itertools
import pytest
from carr_library.search.semantic_numeric import prefer_numeric_evidence


def hit(edition, quote='other', work='w', page=1):
    return dict(edition_id=edition, work_id=work, raw_quote=quote,
                page_id=page, start=0, end=len(quote), reason='hybrid RRF')


@pytest.mark.parametrize('query', ['What happened in 1907?', 'Що сталося 1907 року?', 'Čo sa stalo v roku 1907?'])
@pytest.mark.parametrize('tail', ['a', 'c'])
def test_later_page_of_admitted_edition_vetoes_promotion(query, tail):
    ranks = [hit('a'), hit('b', '1907'), hit('c'), hit(tail, '1907', page=2)]
    assert prefer_numeric_evidence(query, ranks, cutoff=3) is ranks


def test_later_admitted_page_after_outside_edition_vetoes_promotion():
    ranks = [hit('a'), hit('b', '1907'), hit('c'), hit('outside'), hit('a', '1907', page=2)]
    assert prefer_numeric_evidence('1907?', ranks, cutoff=3) is ranks


def test_outside_edition_does_not_veto_promotion():
    ranks = [hit('a'), hit('b', '1907'), hit('c'), hit('outside', '1907')]
    assert prefer_numeric_evidence('1907?', ranks, cutoff=3) == [ranks[1], ranks[0], *ranks[2:]]


def test_late_only_match_cannot_move_first_edition_outside_prefix():
    ranks = [hit('a'), hit('b'), hit('c'), hit('outside'), hit('b', '1907', page=2)]
    assert prefer_numeric_evidence('1907?', ranks, cutoff=3) is ranks


def test_repeated_match_same_edition_remains_unambiguous():
    ranks = [hit('a'), hit('b', '1907'), hit('c'), hit('b', '1907', page=2)]
    assert prefer_numeric_evidence('1907?', ranks, cutoff=3) == [ranks[1], ranks[0], *ranks[2:]]


def test_exhaustive_admitted_prefix_and_ambiguity_invariants():
    records = [hit('a'), hit('a', '1907', page=2), hit('b', '1907'),
               hit('b', page=2), hit('c'), hit('d', '1907', 'foreign')]
    for perm in itertools.permutations(records):
        ranks = list(perm)
        for k in range(1, 5):
            result = prefer_numeric_evidence('1907?', ranks, cutoff=k)
            before = list(dict.fromkeys(h['edition_id'] for h in ranks))[:k]
            after = list(dict.fromkeys(h['edition_id'] for h in result))[:k]
            assert set(before) == set(after)
            assert sorted(map(id, result)) == sorted(map(id, ranks))
            matches = {h['edition_id'] for h in ranks if h['edition_id'] in before and h['raw_quote'] == '1907'}
            if len(matches) != 1:
                assert result is ranks

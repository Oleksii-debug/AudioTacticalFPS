from copy import deepcopy
import pytest
from carr_library.search.semantic_numeric import prefer_numeric_evidence


def hit(edition, quote='other', work='w', page=1):
    return dict(edition_id=edition, work_id=work, raw_quote=quote,
                page_id=page, revision_id='rev-'+edition, start=0, end=len(quote),
                reason='hybrid RRF')


@pytest.mark.parametrize('failure_call', range(1, 12))
def test_cancellation_after_each_numeric_scan_boundary(failure_call):
    ranks = [hit('a'), hit('b', '1907'), hit('c'), *[hit('outside'+str(i), '1907') for i in range(5)], hit('a', page=2)]
    before = deepcopy(ranks)
    calls = 0
    failure = TimeoutError('synthetic numeric scan deadline')
    def check():
        nonlocal calls
        calls += 1
        if calls == failure_call:
            raise failure
    with pytest.raises(TimeoutError) as err:
        prefer_numeric_evidence('1907?', ranks, cutoff=3, check=check)
    assert err.value is failure
    assert ranks == before
    result = prefer_numeric_evidence('1907?', ranks, cutoff=3)
    assert result == [ranks[1], ranks[0], *ranks[2:]]
    assert ranks == before


@pytest.mark.parametrize('suffix', ['1907', 'У 1907 році.', 'V roku 1907.'])
@pytest.mark.parametrize('n', [0, 1, 20, 1000])
def test_late_admitted_window_vetoes_after_foreign_tail(suffix, n):
    ranks = [hit('a'), hit('b', '1907'), hit('c'), *[hit('outside'+str(i), '1907', 'foreign') for i in range(n)], hit('a', suffix, page=2)]
    before = deepcopy(ranks)
    assert prefer_numeric_evidence('1907?', ranks, cutoff=3) is ranks
    assert ranks == before

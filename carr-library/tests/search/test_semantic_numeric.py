import itertools

import pytest
from carr_library.search.semantic_numeric import prefer_numeric_evidence


def hit(edition, text, work='w', page=1):
    return dict(edition_id=edition, work_id=work, raw_quote=text,
                page_id=page, start=0, end=len(text), reason='hybrid RRF')


def prefix(hits, k):
    return list(dict.fromkeys(h['edition_id'] for h in hits))[:k]


@pytest.mark.parametrize('query', ['What happened in 1907?', 'Що сталося 1907 року?', 'Čo sa stalo v roku 1907?'])
def test_promotes_same_work_inside_prefix(query):
    ranks = [hit('a', '1922'), hit('b', 'У 1907 році.'), hit('c', '1929', 'other')]
    result = prefer_numeric_evidence(query, ranks, cutoff=3)
    assert result == [ranks[1], ranks[0], ranks[2]]
    assert result[0] is ranks[1] and ranks[0]['edition_id'] == 'a'


@pytest.mark.parametrize('text', ['11907', '19070', 'x1907', '1907x', '1.1907', '1907.1', '1,1907', '1907,1', '１９０７'])
def test_number_boundaries(text):
    ranks = [hit('a', 'other'), hit('b', text)]
    assert prefer_numeric_evidence('1907?', ranks, cutoff=2) is ranks


@pytest.mark.parametrize('query', ['No number', '1907 or 1922?', 'x1907', '1907.1'])
def test_ambiguous_or_no_number(query):
    ranks = [hit('a', 'other'), hit('b', '1907')]
    assert prefer_numeric_evidence(query, ranks, cutoff=2) is ranks


def test_coincidental_number_in_other_work():
    ranks = [hit('a', '1922'), hit('b', '1907', 'other')]
    assert prefer_numeric_evidence('1907', ranks, cutoff=2) is ranks
    ranks = [hit('a', '1922'), hit('b', '1907'), hit('c', '1907', 'other')]
    assert prefer_numeric_evidence('1907', ranks, cutoff=3) is ranks


def test_first_edition_with_evidence_and_duplicate_pages():
    ranks = [hit('a', 'other'), hit('b', '1907'), hit('a', '1907', page=2), hit('c', 'other')]
    assert prefer_numeric_evidence('1907', ranks, cutoff=3) is ranks


def test_regression_no_new_edition_at_cutoff():
    ranks = [hit(str(i), '1907' if i == 2 else 'other') for i in [10, 1, 5, 12, 11, 2]]
    assert prefer_numeric_evidence('1907', ranks, cutoff=5) is ranks


def test_exhaustive_prefix_membership_and_source_identity():
    records = [hit('a', 'other'), hit('a', '1907', page=2), hit('b', 'other'),
               hit('b', 'other', page=2), hit('c', '1922'), hit('d', 'other', 'foreign')]
    for ranking in itertools.permutations(records):
        for k in range(1, 7):
            result = prefer_numeric_evidence('1907', ranking, cutoff=k)
            assert set(prefix(result, k)) == set(prefix(ranking, k))
            assert sorted(map(id, result)) == sorted(map(id, ranking))
            assert [h['work_id'] for h in result] == [h['work_id'] for h in ranking]


def test_cutoff_validation_and_cancel():
    ranks = [hit('a', 'other'), hit('b', '1907')]
    for value in (0, 21, True, 2.0, None):
        with pytest.raises(ValueError):
            prefer_numeric_evidence('1907', ranks, cutoff=value)
    calls = []
    def stop():
        calls.append(True)
        if len(calls) == 3:
            raise TimeoutError('stop')
    with pytest.raises(TimeoutError):
        prefer_numeric_evidence('1907', ranks, cutoff=2, check=stop)


BAD = ['１.1907', '1907.１', '١,1907', '1907,١', '١٫1907', '1907٫١',
       '１，1907', '1907．１', 'e\u03011907', '1907\u0301', '1907\ufe0f\u20e3']


def hits(text):
    return [dict(edition_id='a', work_id='w', raw_quote='other'),
            dict(edition_id='b', work_id='w', raw_quote=text)]


@pytest.mark.parametrize('text', BAD)
def test_reject_nonstandalone_number_in_source(text):
    ranks = hits(text)
    assert prefer_numeric_evidence('1907?', ranks, cutoff=2) is ranks


@pytest.mark.parametrize('query', BAD)
def test_reject_nonstandalone_number_in_query(query):
    ranks = hits('1907')
    assert prefer_numeric_evidence(query, ranks, cutoff=2) is ranks


@pytest.mark.parametrize('text', ['1907', '(1907)', 'У 1907 році.', 'V roku 1907.', '1907, archive', '1907.'])
def test_preserve_standalone_number(text):
    ranks = hits(text)
    result = prefer_numeric_evidence('1907?', ranks, cutoff=2)
    assert result == [ranks[1], ranks[0]]
    assert result[0] is ranks[1]


@pytest.mark.parametrize('text', ['a\u200d1907', '1907\u200da', 'a\u200c1907', '1907\u200ca', 'a\u20601907', '1907\u2060a'])
@pytest.mark.parametrize('side', ['query', 'source'])
def test_reject_number_attached_by_joiner(text, side):
    ranks = hits(text if side == 'source' else '1907')
    query = text if side == 'query' else '1907?'
    assert prefer_numeric_evidence(query, ranks, cutoff=2) is ranks


@pytest.mark.parametrize('text', ['1907  рік', '1907\u00a0рік', '1907\u202fрік', '1907\nрік'])
def test_preserve_number_with_whitespace(text):
    ranks = hits(text)
    assert prefer_numeric_evidence('1907?', ranks, cutoff=2) == ranks[::-1]

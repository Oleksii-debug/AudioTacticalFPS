import pytest
from carr_library.search.semantic_numeric import prefer_numeric_evidence


@pytest.mark.parametrize('query', ['What happened in 1907?', 'Що сталося 1907 року?', 'Čo sa stalo v roku 1907?'])
def test_exact_number_cross_language(query):
    candidates = [('a', '1922'), ('b', 'У 1907 році.'), ('c', 'V roku 1907.')]
    assert prefer_numeric_evidence(query, ['a', 'c', 'b'], candidates) == ['c', 'b', 'a']


@pytest.mark.parametrize('text', ['11907', '19070', 'x1907', '1907x', '1.1907', '1907.1', '1,1907', '1907,1', '１９０７'])
def test_no_substring_or_decimal_match(text):
    assert prefer_numeric_evidence('1907?', ['a', 'b'], [('a', 'other'), ('b', text)]) == ['a', 'b']


@pytest.mark.parametrize('query', ['No number', '1907 or 1922?', 'x1907', '1907.1'])
def test_ambiguous_or_no_number(query):
    ranks = ['a', 'b']
    assert prefer_numeric_evidence(query, ranks, [('a', 'other'), ('b', '1907')]) == ranks


def test_never_admits_below_threshold_candidate():
    assert prefer_numeric_evidence('1907', ['a'], [('a', 'other'), ('b', '1907')]) == ['a']
    assert prefer_numeric_evidence('1907', [], [('b', '1907')]) == []


def test_repeated_same_number_and_punctuation():
    assert prefer_numeric_evidence('1907, 1907?', ['a', 'b'], [('a', 'other'), ('b', '(1907).')]) == ['b', 'a']


def test_cancelled():
    def stop():
        raise TimeoutError('stop')
    with pytest.raises(TimeoutError):
        prefer_numeric_evidence('1907', ['a'], [('a', '1907')], check=stop)

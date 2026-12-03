"""Diagnostic score admission; controlled cosine scores, not model inference."""
import pytest
from carr_library.search.semantic_prominence import passes_prominence


@pytest.mark.parametrize('bad', [1.01, -1.01, 2, -2, 1e308, -1e308,
                                10**400, -(10**400), float('nan'),
                                float('inf'), float('-inf'), True],
                         ids=['above', 'below', 'two', 'minus-two', 'huge-float',
                              'huge-negative-float', 'huge-int', 'huge-negative-int',
                              'nan', 'inf', 'minus-inf', 'bool'])
@pytest.mark.parametrize('count', [1, 4], ids=['small-scope', 'full-scope'])
def test_invalid_cosine_rejected_before_gate(bad, count):
    with pytest.raises(ValueError, match='Invalid semantic score'):
        passes_prominence([bad] + [0.] * (count - 1), .1)


@pytest.mark.parametrize('scores,minimum,expected', [
    ([1., 0., 0., -1.], 1., True),
    ([-1., -1., -1., -1.], .1, False),
    ([1. + 2e-10, 0., 0., -1. - 2e-10], 1., True),
    ([.8, .7, .7, .6], .15, False),
    ([.8, .2, .1, 0.], .25, True),
    ([.3, .3, .3], .5, True),
    ([], .5, True),
])
def test_valid_cosine_behavior_unchanged(scores, minimum, expected):
    assert passes_prominence(iter(scores), minimum) is expected


@pytest.mark.parametrize('minimum', [None, 0, 0.])
def test_disabled_gate_does_not_consume_scores(minimum):
    def forbidden():
        raise AssertionError('disabled gate consumed scores')
        yield 0.
    assert passes_prominence(forbidden(), minimum) is True

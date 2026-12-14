"""A completed negative geometry decision must not swallow a pending Stop."""
import pytest
from carr_library.extract import ocr_page_coverage as coverage


def words(*boxes):
    return [{'bbox': box} for box in boxes]


BASE = words((10, 10, 20, 10), (40, 10, 20, 10))
FAR = words((100, 100, 20, 10), (140, 100, 20, 10))
INCOMPLETE = 'page_candidate_incomplete_geometry'


@pytest.mark.parametrize('route,baseline,candidate,limit,expected', [
    ('coverage', BASE, FAR, 100, INCOMPLETE),
    ('coverage', BASE[:1] * 2, BASE, 100, INCOMPLETE),
    ('coverage', BASE, BASE, 1, 'page_candidate_geometry_budget'),
    ('replacement', BASE, BASE[:1] * 2, 100, INCOMPLETE),
])
@pytest.mark.parametrize('error', [InterruptedError, TimeoutError])
def test_terminal_negative_decision_checks_budget_and_is_repeatable(monkeypatch, route, baseline, candidate, limit, expected, error):
    monkeypatch.setattr(coverage, 'MAX_COVERAGE_COMPARISONS', limit)
    check = getattr(coverage, 'page_' + route + '_status')
    calls = []
    def budget():
        calls.append(None)
        if len(calls) == 2:
            raise error('stop before negative result')
    with pytest.raises(error, match='stop before negative result'):
        check(baseline, candidate, budget)
    assert check(baseline, candidate, lambda: None) == expected


def test_positive_and_negative_controls_remain_distinct():
    assert coverage.page_replacement_status(BASE, BASE, lambda: None) == 'single_language_page_candidate'
    assert coverage.page_replacement_status(BASE, FAR, lambda: None) == INCOMPLETE

"""Distinct geometric coverage must not be manufactured by duplicate TSV boxes."""
import pytest
from carr_library.extract import ocr_page_coverage as coverage

OK = 'single_language_page_candidate'
INCOMPLETE = 'page_candidate_incomplete_geometry'


def words(*boxes):
    return [{'bbox': box, 'text': f'word{index}'} for index, box in enumerate(boxes)]


@pytest.mark.parametrize('candidate', [
    words((10, 10, 20, 10), (10, 10, 20, 10)),
    words((10, 10, 20, 10), (10, 10, 20, 10), (80, 80, 20, 10)),
    words([10, 10, 20, 10], [10, 10, 20, 10]),
])
def test_duplicate_candidate_coordinates_cannot_cover_distinct_words(candidate):
    baseline = words((10, 10, 20, 10), (20, 10, 20, 10))
    assert coverage.page_coverage_status(baseline, candidate, lambda: None) == INCOMPLETE


def test_distinct_candidate_coordinates_can_cover_overlapping_words():
    baseline = words((10, 10, 20, 10), (20, 10, 20, 10))
    assert coverage.page_coverage_status(baseline, baseline, lambda: None) == OK


def test_duplicate_does_not_hide_an_available_distinct_box():
    baseline = words((10, 10, 20, 10), (20, 10, 20, 10))
    candidate = words((10, 10, 20, 10), (10, 10, 20, 10), (20, 10, 20, 10))
    assert coverage.page_coverage_status(baseline, candidate, lambda: None) == OK


def test_repeated_baseline_geometry_cannot_be_justified_by_duplicate_geometry():
    baseline = words((10, 10, 20, 10), (10, 10, 20, 10))
    assert coverage.page_coverage_status(baseline, baseline, lambda: None) == INCOMPLETE


# A duplicate baseline coordinate cannot be justified even by distinct shifted
# candidate coordinates; this must remain true under all candidate orders.
from itertools import permutations


@pytest.mark.parametrize('candidate', list(permutations([
    (10, 10, 20, 10), (11, 10, 20, 10), (70, 70, 10, 10)])))
@pytest.mark.parametrize('source', [
    [(10, 10, 20, 10), (10, 10, 20, 10), (70, 70, 10, 10)],
    [[10, 10, 20, 10], (70, 70, 10, 10), (10, 10, 20, 10)],
])
def test_ambiguous_baseline_cannot_be_authorized_by_shifted_boxes(candidate, source):
    assert coverage.page_coverage_status(words(*source), words(*candidate), lambda: None) == INCOMPLETE


@pytest.mark.parametrize('candidate', list(permutations([
    (10, 10, 20, 10), (40, 10, 20, 10), (70, 70, 10, 10)])))
def test_distinct_baseline_remains_eligible(candidate):
    baseline = words((10, 10, 20, 10), (40, 10, 20, 10), (70, 70, 10, 10))
    assert coverage.page_coverage_status(baseline, words(*candidate), lambda: None) == OK

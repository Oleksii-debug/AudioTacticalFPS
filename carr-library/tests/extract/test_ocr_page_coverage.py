import pytest
from carr_library.extract import ocr_page_coverage as coverage


def words(*boxes):
    return [{'bbox': box} for box in boxes]


BASE = words((10, 10, 20, 10), (40, 10, 20, 10), (10, 80, 20, 10))
OK = 'single_language_page_candidate'
INCOMPLETE = 'page_candidate_incomplete_geometry'


@pytest.mark.parametrize('candidate,expected', [
    (BASE, OK),
    (list(reversed(BASE)), OK),
    (words((11, 11, 20, 10), (41, 11, 20, 10), (11, 81, 20, 10)), OK),
    (BASE + words((80, 80, 10, 10)), OK),
    ([], INCOMPLETE),
    (BASE[:2], INCOMPLETE),
    (BASE[:2] + words((70, 10, 20, 10)), INCOMPLETE),
    (BASE[:2] + words((10, 90, 20, 10)), INCOMPLETE),
    (BASE[:2] + words((10, 86, 20, 10)), INCOMPLETE),
    (BASE[:2] + words((10, 85, 20, 10)), OK),
    (BASE[:2] + words((0, 0, 100, 100)), INCOMPLETE),
    (BASE[:2] + words((10, 80, 2, 2)), INCOMPLETE),
    (BASE[:2] + words((10, 10, 20, 10)), INCOMPLETE),
])
def test_page_coverage(candidate, expected):
    assert coverage.page_coverage_status(BASE, candidate, lambda: None) == expected


def test_empty_baseline():
    assert coverage.page_coverage_status([], BASE, lambda: None) == INCOMPLETE


def test_candidate_box_not_reused():
    baseline = words((10, 10, 20, 10), (10, 10, 20, 10))
    candidate = words((10, 10, 20, 10), (80, 80, 20, 10))
    assert coverage.page_coverage_status(baseline, candidate, lambda: None) == INCOMPLETE


def test_comparison_limit(monkeypatch):
    monkeypatch.setattr(coverage, 'MAX_COVERAGE_COMPARISONS', 2)
    assert coverage.page_coverage_status(BASE, BASE, lambda: None) == 'page_candidate_geometry_budget'


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError])
def test_budget_propagates_during_comparisons(error):
    calls = []
    def budget():
        calls.append(True)
        if len(calls) == 2:
            raise error('stop')
    candidate = words(*[(1000 + i * 30, 0, 20, 10) for i in range(300)]) + BASE
    with pytest.raises(error, match='stop'):
        coverage.page_coverage_status(BASE, candidate, budget)
    assert len(calls) == 2


# Exercise the real regional controller with deterministic recognition callbacks.
from types import SimpleNamespace
from PIL import Image
from carr_library.extract import ocr_regions as regions

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def wire(entries):
    raw = ' '.join(text for _, text, _ in entries)
    tsv = HEADER + ''.join('\t'.join(map(str, (5, 1, paragraph, 1, 1, i + 1,
                                               *bbox, 95, text))) + '\n'
                           for i, (paragraph, text, bbox) in enumerate(entries))
    return raw, tsv


FIRST = [(1, 'alpha', (10, 10, 20, 10)), (1, 'beta', (40, 10, 20, 10)),
         (2, 'gamma', (10, 80, 20, 10))]
SECOND = [(1, 'Alpha', (11, 11, 20, 10)), (1, 'Beta', (41, 11, 20, 10)),
          (2, 'Gamma', (11, 81, 20, 10))]


@pytest.fixture
def classifier(monkeypatch):
    class Detector:
        def __init__(self, remaining):
            remaining()
        def identify(self, text):
            return {'language': 'en'}
    monkeypatch.setattr(regions, 'Detector', Detector)
    monkeypatch.setattr(regions, 'choose_model', lambda decision, selected: ('eng', 'selected'))


def run_review(entries):
    raw, tsv = wire(FIRST)
    calls = []
    def recognize(image, name, **kwargs):
        calls.append(name)
        kwargs['budget']()
        if name == 'language-page':
            return wire(entries)
        return wire([(1, 'region', (4, 4, 10, 5))])
    config = SimpleNamespace(languages='eng+ukr', max_pixels=20_000_000)
    with Image.new('RGB', (120, 120), 'white') as image:
        original = image.tobytes()
        result, candidate = regions.language_candidates(image, raw, tsv, config, lambda: 60, recognize)
        assert image.tobytes() == original
    assert calls == ['language-region-1', 'language-region-2', 'language-page']
    return result, candidate


@pytest.mark.parametrize('entries', [SECOND[:2], SECOND[1:],
    SECOND[:2] + [(2, 'Gamma', (70, 10, 20, 10))],
    SECOND[:2] + [(2, 'Gamma', (11, 90, 20, 10))],
    SECOND[:2] + [(2, 'Gamma', (0, 0, 110, 110))]])
def test_nonempty_partial_page_retains_baseline_and_evidence(classifier, entries):
    result, candidate = run_review(entries)
    assert candidate is None
    assert result['status'] == INCOMPLETE
    assert (result['first_pass_raw_text'], result['first_pass_raw_tsv']) == wire(FIRST)
    assert (result['candidate_raw_text'], result['candidate_raw_tsv']) == wire(entries)
    assert 'chosen_page_model' not in result
    assert len(result['regions']) == 2


def test_complete_page_can_still_replace_unverified_baseline(classifier):
    result, candidate = run_review(SECOND)
    assert candidate == wire(SECOND)
    assert result['status'] == OK
    assert (result['first_pass_raw_text'], result['first_pass_raw_tsv']) == wire(FIRST)
    assert result['chosen_page_model'] == 'eng'


def test_geometry_budget_retains_both_outputs(classifier, monkeypatch):
    monkeypatch.setattr(coverage, 'MAX_COVERAGE_COMPARISONS', 1)
    result, candidate = run_review(SECOND)
    assert candidate is None
    assert result['status'] == 'page_candidate_geometry_budget'
    assert (result['candidate_raw_text'], result['candidate_raw_tsv']) == wire(SECOND)
    assert (result['first_pass_raw_text'], result['first_pass_raw_tsv']) == wire(FIRST)


@pytest.mark.parametrize('candidate,expected', [
    (BASE + BASE[:1], INCOMPLETE),
    (BASE[:1] + BASE, INCOMPLETE),
    (BASE + words((80, 80, 10, 10), (80, 80, 10, 10)), INCOMPLETE),
    (list(reversed(BASE + BASE[1:2])), INCOMPLETE),
    (BASE + [{'bbox': list(BASE[0]['bbox'])}], INCOMPLETE),
    (BASE, OK),
    (list(reversed(BASE)), OK),
    (BASE + words((80, 80, 10, 10)), OK),
    (BASE[:2], INCOMPLETE),
    (BASE[:2] + words((80, 80, 10, 10)), INCOMPLETE),
])
def test_replacement_integrity(candidate, expected):
    assert coverage.page_replacement_status(BASE, candidate, lambda: None) == expected


def test_coverage_is_not_replacement_authority():
    duplicate = BASE + BASE[:1]
    assert coverage.page_coverage_status(BASE, duplicate, lambda: None) == OK
    assert coverage.page_replacement_status(BASE, duplicate, lambda: None) == INCOMPLETE


def test_replacement_inventory_budget(monkeypatch):
    monkeypatch.setattr(coverage, 'MAX_COVERAGE_COMPARISONS', 3)
    assert coverage.page_replacement_status(BASE, BASE + words((80, 80, 10, 10)), lambda: None) == 'page_candidate_geometry_budget'


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError])
def test_replacement_inventory_cancellation(error):
    calls = []
    def budget():
        calls.append(True)
        if len(calls) == 2:
            raise error('stop')
    extras = words(*[(1000 + i * 30, 0, 20, 10) for i in range(300)])
    with pytest.raises(error, match='stop'):
        coverage.page_replacement_status(BASE, BASE + extras, budget)
    assert len(calls) == 2


@pytest.mark.parametrize('entries', [
    SECOND + [(1, 'Duplicate', SECOND[0][2])],
    SECOND + [(2, 'Extra', (80, 80, 10, 10)), (2, 'Duplicate', (80, 80, 10, 10))],
])
def test_surplus_duplicate_page_retains_both_outputs(classifier, entries):
    result, candidate = run_review(entries)
    assert candidate is None
    assert result['status'] == INCOMPLETE
    assert (result['first_pass_raw_text'], result['first_pass_raw_tsv']) == wire(FIRST)
    assert (result['candidate_raw_text'], result['candidate_raw_tsv']) == wire(entries)
    assert 'chosen_page_model' not in result


def test_distinct_surplus_page_can_still_replace(classifier):
    entries = SECOND + [(2, 'Extra', (80, 80, 10, 10))]
    result, candidate = run_review(entries)
    assert candidate == wire(entries)
    assert result['status'] == OK
    assert result['chosen_page_model'] == 'eng'


@pytest.mark.parametrize('mode', ['page_coverage_status', 'page_replacement_status'])
@pytest.mark.parametrize('reverse_base', [False, True])
@pytest.mark.parametrize('reverse_candidate', [False, True])
def test_order_independent_distinct_matching(mode, reverse_base, reverse_candidate):
    baseline = words((10, 10, 20, 10), (25, 10, 20, 10))
    candidate = words((20, 10, 20, 10), (5, 10, 20, 10))
    if reverse_base:
        baseline.reverse()
    if reverse_candidate:
        candidate.reverse()
    assert getattr(coverage, mode)(baseline, candidate, lambda: None) == OK


@pytest.mark.parametrize('mode', ['page_coverage_status', 'page_replacement_status'])
def test_three_word_reassignment_and_missing_match(mode):
    from itertools import permutations
    baseline = words((10, 10, 20, 10), (25, 10, 20, 10), (40, 10, 20, 10))
    candidate = words((20, 10, 20, 10), (35, 10, 20, 10), (5, 10, 20, 10))
    check = getattr(coverage, mode)
    for permutation in permutations(candidate):
        assert check(baseline, permutation, lambda: None) == OK
    assert check(baseline, candidate[:2] + words((100, 100, 20, 10)),
                 lambda: None) == INCOMPLETE


@pytest.mark.parametrize('mode', ['page_coverage_status', 'page_replacement_status'])
def test_conflicting_order_honors_existing_budget(mode, monkeypatch):
    baseline = words((10, 10, 20, 10), (25, 10, 20, 10))
    candidate = words((20, 10, 20, 10), (5, 10, 20, 10))
    monkeypatch.setattr(coverage, 'MAX_COVERAGE_COMPARISONS', 3)
    assert getattr(coverage, mode)(baseline, candidate, lambda: None) == 'page_candidate_geometry_budget'


def test_distinct_geometry_matches_small_exhaustive_oracle():
    from itertools import permutations
    from random import Random
    random = Random(492257)

    def covers(first, second):
        x, y, w, h = first
        a, b, c, d = second
        overlap = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
        return 2 * overlap >= max(w * h, c * d)

    for _ in range(600):
        baseline = list(dict.fromkeys((random.randrange(0, 40), random.randrange(0, 4), 20, 10)
                                     for _ in range(random.randrange(1, 5))))
        candidate = list(dict.fromkeys((random.randrange(0, 40), random.randrange(0, 4), 20, 10)
                                      for _ in range(random.randrange(1, 6))))
        expected = any(all(covers(first, second) for first, second in zip(baseline, perm))
                       for perm in permutations(candidate, len(baseline)))
        actual = coverage.page_replacement_status(words(*baseline), words(*candidate),
                                                  lambda: None) == OK
        assert actual == expected, (baseline, candidate)


@pytest.mark.parametrize('error', [InterruptedError, TimeoutError])
def test_matching_search_propagates_stop_and_deadline(error):
    # The first word takes the shared box. The next word can only use it;
    # enough irrelevant boxes force a periodic budget callback.
    baseline = words((10, 10, 20, 10), (25, 10, 20, 10))
    candidate = words((20, 10, 20, 10), (5, 10, 20, 10))
    candidate += words(*[(1000 + i * 30, 0, 20, 10) for i in range(300)])
    calls = []
    def budget():
        calls.append(True)
        if len(calls) == 2:
            raise error('stop')
    with pytest.raises(error, match='stop'):
        coverage.page_coverage_status(baseline, candidate, budget)

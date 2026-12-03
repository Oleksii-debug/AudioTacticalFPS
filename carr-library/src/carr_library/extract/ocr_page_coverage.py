"""Conservative geometry gate for optional whole-page OCR replacement."""

MAX_COVERAGE_COMPARISONS = 1_000_000


def page_coverage_status(baseline, candidate, budget):
    """Require a distinct, substantially overlapping box per baseline word.

    This is only a conservative completeness check, not text accuracy. Changed
    segmentation may retain the baseline; the alternative remains reviewable.
    Both inputs must already have passed the matching raw/TSV validation.
    """
    budget()
    if not baseline or len(candidate) < len(baseline):
        return 'page_candidate_incomplete_geometry'
    used = set()
    comparisons = 0
    for word in baseline:
        x, y, w, h = word['bbox']
        for index, alternative in enumerate(candidate):
            comparisons += 1
            if comparisons > MAX_COVERAGE_COMPARISONS:
                return 'page_candidate_geometry_budget'
            if comparisons % 256 == 0:
                budget()
            if index in used:
                continue
            a, b, c, d = alternative['bbox']
            overlap = (max(0, min(x + w, a + c) - max(x, a)) *
                       max(0, min(y + h, b + d) - max(y, b)))
            if 2 * overlap >= max(w * h, c * d):
                used.add(index)
                break
        else:
            return 'page_candidate_incomplete_geometry'
    budget()
    return 'single_language_page_candidate'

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
    # Match distinct coordinate boxes, not TSV row identities. A greedy
    # choice can consume a box that is the only match for a later word.
    # Search for a bounded augmenting path only when no free box is found
    # directly, preserving the same overlap threshold and comparison budget.
    owners, matched = {}, {}
    baseline_boxes = set()
    sources = []
    comparisons = 0
    for word in baseline:
        source_box = tuple(word['bbox'])
        # Distinct candidate boxes cannot prove independent coverage when the
        # baseline itself assigns several words to identical coordinates.
        if source_box in baseline_boxes:
            budget()
            return 'page_candidate_incomplete_geometry'
        baseline_boxes.add(source_box)
        index = len(sources)
        sources.append(source_box)
        pending, seen_sources = [index], {index}
        predecessor = {}
        free = None
        for source in pending:
            x, y, w, h = sources[source]
            for alternative in candidate:
                comparisons += 1
                if comparisons > MAX_COVERAGE_COMPARISONS:
                    budget()
                    return 'page_candidate_geometry_budget'
                if comparisons % 256 == 0:
                    budget()
                box = tuple(alternative['bbox'])
                if box in predecessor:
                    continue
                a, b, c, d = box
                overlap = (max(0, min(x + w, a + c) - max(x, a)) *
                           max(0, min(y + h, b + d) - max(y, b)))
                if 2 * overlap < max(w * h, c * d):
                    continue
                predecessor[box] = source
                owner = owners.get(box)
                if owner is None:
                    free = box
                    break
                if owner not in seen_sources:
                    seen_sources.add(owner)
                    pending.append(owner)
            if free is not None:
                break
        if free is None:
            budget()
            return 'page_candidate_incomplete_geometry'
        # Reassign only along the proven path. The path length is bounded by
        # the comparisons already charged; check Stop during long rewrites.
        steps = 0
        while free is not None:
            source = predecessor[free]
            previous = matched.get(source)
            matched[source] = free
            owners[free] = source
            free = previous
            steps += 1
            if steps % 256 == 0:
                budget()
    budget()
    return 'single_language_page_candidate'


def page_replacement_status(baseline, candidate, budget):
    """Require unambiguous displayed candidate geometry as well as coverage.

    The coverage predicate alone intentionally tolerates surplus duplicate
    coordinates when independent boxes still cover all baseline words.
    Promotion must be stricter: every displayed word needs an unambiguous box.
    """
    budget()
    if not baseline or len(candidate) < len(baseline):
        return 'page_candidate_incomplete_geometry'
    if len(candidate) > MAX_COVERAGE_COMPARISONS:
        return 'page_candidate_geometry_budget'
    boxes = set()
    for index, word in enumerate(candidate, 1):
        if index % 256 == 0:
            budget()
        box = tuple(word['bbox'])
        if box in boxes:
            budget()
            return 'page_candidate_incomplete_geometry'
        boxes.add(box)
    # Release the inventory before the separate, bounded coverage scan.
    del boxes
    return page_coverage_status(baseline, candidate, budget)

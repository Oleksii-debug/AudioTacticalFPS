"""Opt-in numeric diagnostic restricted to the already displayed edition prefix."""
import re

# Reuse the standalone four-digit token contract from diagnostic PR #2938.
_NUMBER = re.compile(r'(?<!\w)(?<![0-9][.,])[0-9]{4}(?!\w|[.,][0-9])')


def prefer_numeric_evidence(query, hits, *, cutoff, check=lambda: None):
    """Promote one unambiguous same-work edition inside the first k editions.

    This is a permutation of returned source hits, not a relevance or citation
    verification. Never change which editions are present in the first k unique
    editions, expand the model-admitted result set, or alter a source record.
    Other cutoffs and rank-sensitive metrics still need independent evaluation.
    """
    if type(cutoff) is not int or not 1 <= cutoff <= 20:
        raise ValueError('Numeric diagnostic cutoff must be an integer from 1 to 20.')
    check()
    numbers = set(_NUMBER.findall(query))
    if len(numbers) != 1 or len(hits) < 2 or cutoff == 1:
        return hits
    number = numbers.pop()
    editions = set()
    matching = {}
    for index, hit in enumerate(hits):
        check()
        edition = hit['edition_id']
        editions.add(edition)
        if number in _NUMBER.findall(hit['raw_quote']):
            matching.setdefault(edition, index)
        if len(editions) == cutoff:
            break
    check()
    if len(matching) != 1:
        return hits
    edition, index = next(iter(matching.items()))
    if edition == hits[0]['edition_id'] or hits[index]['work_id'] != hits[0]['work_id']:
        return hits
    reordered = list(hits)
    reordered[0], reordered[index] = reordered[index], reordered[0]
    check()
    return reordered

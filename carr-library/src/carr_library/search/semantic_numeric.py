"""Opt-in numeric diagnostic restricted to the already displayed edition prefix."""
import re
from unicodedata import category

# Reuse the standalone four-digit token contract from diagnostic PR #2938.
# The year itself stays ASCII; decimal neighbors may be any Unicode Nd.
_NUMBER = re.compile(r'(?<!\w)(?<!\d[.,\u066b\u066c\uff0e\uff0c])[0-9]{4}(?!\w|[.,\u066b\u066c\uff0e\uff0c]\d)')


def _attached(char):
    # Join controls and WORD JOINER can attach an otherwise isolated number
    # to an adjacent token. Do not treat them as standalone evidence.
    return category(char).startswith('M') or char in '\u200c\u200d\u2060'


def _standalone_numbers(text):
    for match in _NUMBER.finditer(text):
        start, end = match.span()
        # Python's \w excludes combining marks, including variation selectors.
        if ((start and _attached(text[start - 1]))
                or (end < len(text) and _attached(text[end]))):
            continue
        yield match.group()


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
    numbers = set(_standalone_numbers(query))
    if len(numbers) != 1 or len(hits) < 2 or cutoff == 1:
        return hits
    number = numbers.pop()
    editions = set()
    matching = {}
    promotion_end = len(hits) - 1
    for index, hit in enumerate(hits):
        check()
        edition = hit['edition_id']
        if edition not in editions:
            if len(editions) == cutoff:
                continue
            editions.add(edition)
            if len(editions) == cutoff:
                promotion_end = index
        # Later windows of an admitted edition can invalidate apparent
        # uniqueness. Never admit a new edition beyond the original prefix.
        if number in _standalone_numbers(hit['raw_quote']):
            matching.setdefault(edition, index)
    check()
    if len(matching) != 1:
        return hits
    edition, index = next(iter(matching.items()))
    # Moving a later window into first place could displace an edition
    # from the original prefix. Only an in-prefix hit may be promoted.
    if (index > promotion_end or edition == hits[0]['edition_id']
            or hits[index]['work_id'] != hits[0]['work_id']):
        return hits
    reordered = list(hits)
    reordered[0], reordered[index] = reordered[index], reordered[0]
    check()
    return reordered

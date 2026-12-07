"""Opt-in diagnostic: literal numeric evidence, never an edition filter."""
import re

# Standalone four-digit ASCII tokens only. A decimal, identifier or longer
# number is not a match. No inference from catalogue labels or translations.
_NUMBER = re.compile(r'(?<!\w)(?<![0-9][.,])[0-9]{4}(?!\w|[.,][0-9])')


def prefer_numeric_evidence(query, ranked, candidates, *, check=lambda: None):
    """Stable partition of already admitted ranks; never add or discard keys.

    This is a diagnostic heuristic, not evidence that a source answers a
    question. Multiple distinct query numbers are deliberately ambiguous.
    """
    numbers = set(_NUMBER.findall(query))
    if len(numbers) != 1:
        return ranked
    number = numbers.pop()
    texts = dict(candidates)
    matched, other = [], []
    for key in ranked:
        check()
        (matched if number in _NUMBER.findall(texts[key]) else other).append(key)
    check()
    return matched + other

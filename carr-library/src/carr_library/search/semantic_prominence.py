"""Optional diagnostic query gate; no production relevance or citation verdict."""
from statistics import median


def validate_prominence(value):
    if value is not None and (type(value) not in (int, float)
                              or not 0 <= value <= 2):
        raise ValueError('Invalid diagnostic prominence threshold.')


def passes_prominence(scores, minimum):
    """Top cosine minus median background; bypass scopes with fewer than four windows.

    This is corpus-dependent and not a calibrated probability. Do not use it as
    a production gate until separately qualified across corpus sizes and languages.
    """
    validate_prominence(minimum)
    if minimum is None or minimum == 0:
        return True
    values = tuple(scores)
    # Cache admission permits a unit-norm tolerance of 1e-10 per vector.
    # Allow their combined dot-product error plus floating-point roundoff.
    # Bounded comparisons also reject NaN, infinity and enormous integers
    # without converting those integers to float.
    bound = 1.0 + 3e-10
    if any(type(s) not in (int, float) or not -bound <= s <= bound for s in values):
        raise ValueError('Invalid semantic score.')
    return len(values) < 4 or max(values) - median(values) >= minimum

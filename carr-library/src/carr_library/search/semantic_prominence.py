"""Optional diagnostic query gate; no production relevance or citation verdict."""
import math
from statistics import median


def validate_prominence(value):
    if value is not None and (type(value) not in (int, float)
                              or not math.isfinite(value) or not 0 <= value <= 2):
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
    if any(type(s) not in (int, float) or not math.isfinite(s) for s in values):
        raise ValueError('Invalid semantic score.')
    return len(values) < 4 or max(values) - median(values) >= minimum

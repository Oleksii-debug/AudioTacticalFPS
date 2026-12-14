"""RES-09 isolated new-job sentence preference; not a checkpoint migration."""
import re

LIMIT = 512
END = re.compile(r'[.!?…][»”’"\')\]]*(?=\s)')
ABBR = re.compile(r'(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|No|vs|etc|e\.g|i\.e|Fig|Eq|Vol|pp|Rev|Inc|Ltd|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|т\.д|т\.п|ім|вул|проф|р|м|рис|табл|ст|напр|див|обл|тис|млн|грн|ред|акад|доц|ін)|\b[^\W\d_])\.$', re.IGNORECASE)
OPENERS = '«“‘"\'(['


def sentence_end(value, start, end):
    sample = value[start:min(len(value), end+1)]
    candidates = []
    for match in END.finditer(sample):
        boundary = start + match.end()
        if boundary > end or boundary < start+(end-start)//2:
            continue
        prefix = sample[:match.end()].rstrip('»”’"\')]')
        if prefix.endswith('.') and ABBR.search(prefix):
            continue
        # A punctuation mark followed by a lowercase reporting clause or
        # a dialogue dash/comma is not positive evidence of a sentence seam.
        # Look past whitespace even when it crosses the 512-byte window.
        # Bound the lookahead; no full-tail slicing or quadratic scans.
        following = value[boundary:boundary+64].lstrip()
        following = following.lstrip(OPENERS).lstrip()
        if not following or not following[0].isupper():
            continue
        candidates.append(boundary)
    return candidates[-1] if candidates else None


def split(value, boundary=sentence_end):
    if not isinstance(value, str) or not value or len(value) > 2_000_000:
        raise ValueError('Choose bounded nonempty translation text.')
    parts, start = [], 0
    while start < len(value):
        end, size = start, 0
        whitespace = value[start].isspace()
        while end < len(value):
            if whitespace and not value[end].isspace():
                break
            width = len(value[end].encode('utf-8'))
            if size + width > LIMIT:
                break
            size += width
            end += 1
        if not whitespace:
            if end < len(value):
                candidate = boundary(value, start, end) if boundary else None
                if candidate is None:
                    candidate = max((index for index in range(start + (end - start) // 2, end)
                                     if value[index].isspace()), default=-1)
                if candidate > start:
                    end = candidate
            while end > start and value[end - 1].isspace():
                end -= 1
        parts.append(value[start:end])
        start = end
    assert ''.join(parts) == value
    assert all(0 < len(p.encode('utf-8')) <= LIMIT for p in parts)
    return tuple(parts)

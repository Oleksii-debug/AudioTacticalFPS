"""Diagnostic-only pre-admission section refinement for a slow CPU model.

Never modify an admitted job or its receipts. The original source, page offsets,
and literal content survive unchanged. The derivative paragraph layout may differ.
"""
from copy import deepcopy
import re

LIMIT = 200
MAX_SECTIONS = 10000


def segments(value, limit=LIMIT):
    if type(limit) is not int or not 1 <= limit <= 4500:
        raise ValueError('invalid diagnostic chunk limit')
    if len(value) <= limit:
        return [(False, value)]
    result = []
    cursor = 0
    while cursor < len(value):
        leading = re.match(r'\s+', value[cursor:])
        if leading:
            gap = leading[0]
            result.append((True, gap))
            cursor += len(gap)
            continue
        remaining = value[cursor:]
        if len(remaining) <= limit:
            body = remaining.rstrip()
            result.append((False, body))
            cursor += len(body)
            continue
        # Include the following character to see a space exactly at the limit.
        choices = list(re.finditer(r'\s+', remaining[:limit + 1]))
        if not choices:
            raise ValueError('diagnostic limit would split an unbroken token')
        preferred = [m for m in choices if m.start() >= limit // 2
                     and remaining[m.start() - 1] in '.!?']
        boundary = (preferred or choices)[-1].start()
        result.append((False, remaining[:boundary]))
        cursor += boundary
    if ''.join(part for _, part in result) != value:
        raise ValueError('diagnostic segmentation lost source text')
    return result


def refine(structure, limit=LIMIT):
    """Return a new structure for a new job, retaining exact page-local origins."""
    if type(limit) is not int or not 1 <= limit <= 4500:
        raise ValueError('invalid diagnostic chunk limit')
    result = deepcopy(structure)
    count = 0
    for document in result['documents']:
        sections = []
        for section in document['sections']:
            value = section['text']
            if section['kind'] == 'literal' or len(value) <= limit:
                sections.append(section)
            else:
                if section['kind'] != 'paragraph':
                    raise ValueError('diagnostic does not split a long heading')
                offset = 0
                for literal, fragment in segments(value, limit):
                    row = deepcopy(section)
                    row['text'] = fragment
                    row['kind'] = 'literal' if literal else 'paragraph'
                    if row['origin'] is not None:
                        row['origin']['start'] += offset
                        row['origin']['end'] = row['origin']['start'] + len(fragment)
                    sections.append(row)
                    offset += len(fragment)
                if offset != len(value):
                    raise ValueError('diagnostic segmentation lost section text')
            if count + len(sections) > MAX_SECTIONS:
                raise ValueError('diagnostic section budget exceeded')
        document['sections'] = sections
        count += len(sections)
    return result

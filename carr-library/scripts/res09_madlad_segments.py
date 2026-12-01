"""Diagnostic-only pre-admission section refinement for a slow CPU model.

Never modify an admitted job or its receipts. The original source, page offsets,
and literal content survive unchanged. The derivative paragraph layout may differ.
"""
from copy import deepcopy
import re

LIMIT = 200
MAX_SECTIONS = 10000
_WHITESPACE = re.compile(r'\s+')


def _check(cancelled):
    if cancelled():
        raise InterruptedError('diagnostic segmentation cancelled')


def segments(value, limit=LIMIT, *, cancelled=lambda: False, max_parts=None):
    if type(limit) is not int or not 1 <= limit <= 4500:
        raise ValueError('invalid diagnostic chunk limit')
    if max_parts is None:
        max_parts = MAX_SECTIONS
    if type(max_parts) is not int or not 1 <= max_parts <= MAX_SECTIONS:
        raise ValueError('diagnostic section budget exceeded')
    _check(cancelled)
    if len(value) <= limit:
        return [(False, value)]
    result = []
    cursor = 0

    def emit(literal, end):
        nonlocal cursor
        if len(result) >= max_parts:
            raise ValueError('diagnostic section budget exceeded')
        result.append((literal, value[cursor:end]))
        cursor = end

    while cursor < len(value):
        _check(cancelled)
        leading = _WHITESPACE.match(value, cursor)
        if leading:
            emit(True, leading.end())
            continue
        if len(value) - cursor <= limit:
            body = value[cursor:].rstrip()
            emit(False, cursor + len(body))
            continue
        # Include the following character to see a space exactly at the limit.
        # Bounded regex window avoids copying the entire unprocessed suffix.
        choices = list(_WHITESPACE.finditer(value, cursor, cursor + limit + 1))
        if not choices:
            raise ValueError('diagnostic limit would split an unbroken token')
        preferred = [m for m in choices if m.start() - cursor >= limit // 2
                     and value[m.start() - 1] in '.!?']
        emit(False, (preferred or choices)[-1].start())
    _check(cancelled)
    if ''.join(part for _, part in result) != value:
        raise ValueError('diagnostic segmentation lost source text')
    return result


def refine(structure, limit=LIMIT, *, cancelled=lambda: False):
    """Return a new structure for a new job, retaining exact page-local origins."""
    if type(limit) is not int or not 1 <= limit <= 4500:
        raise ValueError('invalid diagnostic chunk limit')
    _check(cancelled)
    result = deepcopy(structure)
    count = 0
    for document in result['documents']:
        sections = []
        for section in document['sections']:
            _check(cancelled)
            remaining = MAX_SECTIONS - count - len(sections)
            if remaining <= 0:
                raise ValueError('diagnostic section budget exceeded')
            value = section['text']
            if section['kind'] == 'literal' or len(value) <= limit:
                sections.append(section)
            else:
                if section['kind'] != 'paragraph':
                    raise ValueError('diagnostic does not split a long heading')
                offset = 0
                for literal, fragment in segments(value, limit, cancelled=cancelled, max_parts=remaining):
                    _check(cancelled)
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
        document['sections'] = sections
        count += len(sections)
    _check(cancelled)
    return result

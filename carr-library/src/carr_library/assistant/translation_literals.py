"""Conservative exact literal spans for explicitly marked Markdown paragraphs.

This is not a full Markdown parser. It protects matched equal-length backtick
runs within a captured paragraph, not arbitrary identifiers or terminology.
"""
import re

MAX_BACKTICK_RUNS = 20_000
# Match Python str.splitlines(), including Unicode line and paragraph separators.
LINE_BREAK_CHARACTERS = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"


def backtick_run_links(value, *, check, run_limit, single_line=False):
    """Index the next equal-width run with bounded, cooperative linear scans.

    Matching policy belongs to the caller. Single-line callers reject a
    closing run separated by any splitlines() boundary; paragraph callers retain their policy.
    """
    runs = []
    for match in re.finditer(r'`+', value):
        check()
        if len(runs) >= run_limit:
            raise ValueError('Choose a smaller Markdown paragraph within the inline-code allowance.')
        runs.append((match.start(), match.end()))
    following = [None] * len(runs)
    next_by_width = {}
    next_start = len(value)
    for index in range(len(runs) - 1, -1, -1):
        check()
        start, end = runs[index]
        if single_line:
            between = value[end:next_start]
            if any(character in between for character in LINE_BREAK_CHARACTERS):
                next_by_width.clear()
        width = end - start
        following[index] = next_by_width.get(width)
        next_by_width[width] = index
        next_start = start
    return runs, following

def inline_parts(value, *, cancelled=lambda: False):
    """Return ordered (literal, text) slices, retaining all original characters.

    An odd backslash prefix suppresses an opening run; inside a code span,
    backslashes do not escape the matching closing run. Unmatched runs remain
    ordinary text. No placeholder is transmitted to the translation engine.
    """
    if '`' not in value:
        return ((False, value),)

    def check():
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')

    runs, following = backtick_run_links(
        value, check=check, run_limit=MAX_BACKTICK_RUNS)
    ranges = []
    index = 0
    while index < len(runs):
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')
        start, _ = runs[index]
        prefix = start
        while prefix and value[prefix - 1] == '\\':
            prefix -= 1
        closing = following[index]
        if (start - prefix) % 2 or closing is None:
            index += 1
            continue
        end = runs[closing][1]
        # Protect surrounding spacing from model trimming or insertion.
        while start and value[start - 1].isspace():
            start -= 1
        while end < len(value) and value[end].isspace():
            end += 1
        if ranges and start <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], end)
        else:
            ranges.append((start, end))
        index = closing + 1
    if not ranges:
        return ((False, value),)
    result = []
    cursor = 0
    for start, end in ranges:
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')
        if cursor < start:
            gap = value[cursor:start]
            result.append((not any(char.isalnum() for char in gap), gap))
        result.append((True, value[start:end]))
        cursor = end
    if cursor < len(value):
        gap = value[cursor:]
        result.append((not any(char.isalnum() for char in gap), gap))
    return tuple(result)

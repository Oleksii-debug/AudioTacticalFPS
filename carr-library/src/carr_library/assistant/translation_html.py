"""HTML-only rendering of source-proven, unchanged inline Markdown code.

Never interpret provider output as Markdown or HTML. The persisted structure
has no capture-mode field; require an exact Markdown segmentation replay and
exclude every supported plain-text replay before adding semantic markup.
"""
import html

from .translation_literals import (
    LINE_BREAK_CHARACTERS, MAX_BACKTICK_RUNS, _escape_prefix,
    backtick_run_links, inline_parts,
)


_POLICIES = ((True, True, True, True), (True, True, True, False),
             (True, True, False, False), (True, False, False, False),
             (False, False, False, False))


def inline_code_html(pieces, *, cancelled):
    """Return escaped HTML with proven code spans, or None for legacy rendering."""
    def check():
        if cancelled():
            raise InterruptedError('Translation HTML rendering cancelled.')

    check()
    if not any(row['kind'] == 'literal' and '`' in row['text'] for row in pieces):
        return None
    if any(row['kind'] == 'literal' and row['translated'] != row['text'] for row in pieces):
        return None
    source = ''.join(row['text'] for row in pieces)
    expected = tuple((row['kind'] == 'literal', row['text']) for row in pieces)
    proven = False
    for markdown in (False, True):
        for period, marks, wrapped, suffix in _POLICIES:
            check()
            try:
                actual = inline_parts(source, markdown=markdown, cancelled=cancelled,
                    identifier_sentence_period=period, identifier_sentence_marks=marks,
                    identifier_wrapped_marks=wrapped, identifier_wrapped_suffix=suffix)
            except ValueError:
                continue
            if actual == expected:
                if not markdown:
                    return None
                proven = True
                break
    if not proven:
        return None
    try:
        runs, following = backtick_run_links(source, check=check,
            run_limit=MAX_BACKTICK_RUNS, escaped_openings=True)
    except ValueError:
        return None
    spans = []
    index = 0
    while index < len(runs):
        check()
        closing = following[index]
        if closing is None:
            index += 1
            continue
        start, body_start = runs[index]
        body_end, end = runs[closing]
        # Escaped opening runs and multiline spans remain verbatim. This
        # deliberately avoids introducing new Markdown normalization rules.
        if ((start - _escape_prefix(source, start, check)) % 2 == 0
                and not any(ch in LINE_BREAK_CHARACTERS for ch in source[body_start:body_end])):
            spans.append((start, body_start, body_end, end))
        index = closing + 1
    output, position, span_index, rendered = [], 0, 0, False
    for row in pieces:
        check()
        limit = position + len(row['text'])
        cursor = position
        while span_index < len(spans) and spans[span_index][0] < limit:
            check()
            start, body_start, body_end, end = spans[span_index]
            span_index += 1
            if row['kind'] != 'literal' or start < position or end > limit:
                continue
            output.extend((html.escape(source[cursor:start]), '<code>',
                           html.escape(source[body_start:body_end]), '</code>'))
            cursor = end
            rendered = True
        if row['kind'] == 'literal':
            output.append(html.escape(source[cursor:limit]))
        else:
            output.append(html.escape(row['translated']))
        position = limit
    check()
    return ''.join(output) if rendered else None

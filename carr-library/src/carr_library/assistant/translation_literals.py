"""Conservative exact literal spans for Markdown paragraphs.

This is not a full Markdown parser. It protects matched equal-length backtick
runs, narrow uppercase identifiers, explicit HTTP(S)/mailto URI or email autolinks,
and simple inline link and image destinations, including explicit local paths.
It does not recognize arbitrary identifiers or terminology.
"""
import re

MAX_BACKTICK_RUNS = 20_000
# Match Python str.splitlines(), including Unicode line and paragraph separators.
LINE_BREAK_CHARACTERS = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
MAX_IDENTIFIER_SPANS = 10_000
MAX_AUTOLINK_SPANS = 10_000
MAX_INLINE_LINK_SPANS = 10_000
MAX_INLINE_LINK_PAREN_DEPTH = 32
# Only simple labels and explicit destinations, not a general Markdown parser.
_INLINE_LINK_START = re.compile(
    r"(?<![!\[])(?P<image>!)?\[(?P<label>[^\[\]\\`\r\n\v\f\x1c-\x1e\x85\u2028\u2029]{0,256})\]\((?P<angle><)?(?:(?ai:https?://|mailto:)|(?P<local>[/#]|(?(angle)[\w.%~+-][\w.%~+ -]{0,255}|[\w.%~+-]{1,256})(?:/|\.[A-Za-z][A-Za-z0-9]{0,15}(?=[?#]|>?\)))))"
)
_AUTOLINK_START = re.compile(r"<(?ai:https?://|mailto:)?")
# Conservative ASCII email autolinks: existing backtick precedence is retained.
_EMAIL_AUTOLINK = re.compile(
    r"[a-zA-Z0-9.!#$%&'*+/=?^_{|}~-]+@"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*"
)
# Retain #934's underscore form. The actual MADLAD run 47003707014
# corrupted QX-17; protect short uppercase code/number labels as well.
# Do not capture general hyphenated words, paths or filenames.
_IDENTIFIER = re.compile(
    r"(?<![^\s(\[{\"'«“‘])(?:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+-[0-9]+|[A-Z]{2,6}-[0-9]{2,12})"
    r"(?=$|[\s)\]}\"'»”’!,;?]|[.:](?=$|[\s)\]}\"'»”’]))"
)


def _escape_prefix(value, start, check):
    prefix = start
    while prefix and value[prefix - 1] == '\\':
        prefix -= 1
        if (start - prefix) % 1024 == 0:
            check()
    return prefix


def _expand_whitespace(value, start, end, check):
    left, right = start, end
    while start and value[start - 1].isspace():
        start -= 1
        if (left - start) % 1024 == 0:
            check()
    while end < len(value) and value[end].isspace():
        end += 1
        if (end - right) % 1024 == 0:
            check()
    return start, end


def _contains_line_break(value, start, end, check):
    for offset in range(start, end, 1024):
        if offset != start:
            check()
        chunk = value[offset:min(offset + 1024, end)]
        if any(character in chunk for character in LINE_BREAK_CHARACTERS):
            return True
    return False


def _gap_is_literal(gap, check):
    for offset in range(0, len(gap), 1024):
        if offset:
            check()
        if any(char.isalnum() for char in gap[offset:offset + 1024]):
            return False
    return True


def backtick_run_links(value, *, check, run_limit, single_line=False,
                       escaped_openings=False):
    """Index the next equal-width run with bounded, cooperative linear scans.

    Matching policy belongs to the caller. Single-line callers reject a
    closing run separated by any splitlines() boundary. Opt-in paragraph capture
    subtracts the escaped first tick from an opening run, but indexes closing
    runs by their full raw width. Default callers retain the raw-width policy.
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
            if _contains_line_break(value, end, next_start, check):
                next_by_width.clear()
        width = end - start
        opening_width = width
        if escaped_openings:
            opening_width -= (start - _escape_prefix(value, start, check)) % 2
        if opening_width:
            following[index] = next_by_width.get(opening_width)
        next_by_width[width] = index
        next_start = start
    return runs, following

def _wrapped_terminal_range(value, start, end, check, *, period, marks, suffix):
    """Keep a narrowly balanced identifier and its internal terminal marks."""
    pairs = {'"': '"', "'": "'", '«': '»', '“': '”', '‘': '’',
             '(': ')', '[': ']', '{': '}'}
    if not start or (start > 1 and not value[start - 2].isspace()):
        return start, end
    closer = pairs.get(value[start - 1])
    if closer is None:
        return start, end
    terminal = end
    if period and value[end:end + 1] == '.':
        terminal += 1
    elif marks and value[end:end + 1] in ('!', '?'):
        while terminal < len(value) and value[terminal] in '!?':
            terminal += 1
            if (terminal - end) % 1024 == 0:
                check()
    if terminal > end and value[terminal:terminal + 1] == closer:
        boundary = terminal + 1
        # An exterior punctuation mark can belong to the enclosing sentence.
        # Keep it only at a complete whitespace/end boundary; not in paths,
        # link syntax, or compound tokens. Historical capture opts out.
        if suffix and value[boundary:boundary + 1] in (',', ';', ':', '.', '!', '?'):
            boundary += 1
        if boundary == len(value) or value[boundary].isspace():
            return start - 1, boundary
    return start, end


def inline_parts(value, *, cancelled=lambda: False, markdown=True,
                 identifier_sentence_period=True, identifier_sentence_marks=True,
                 identifier_wrapped_marks=True, identifier_wrapped_suffix=True):
    """Return ordered (literal, text) slices, retaining all original characters.

    Outside a code span an odd backslash prefix escapes only the first tick;
    inside a span closing runs use their raw width. Retain the entire escape
    prefix with a matched span. Unmatched runs remain ordinary text. No
    placeholder is transmitted to the translation engine. With markdown=False
    only the existing narrow identifier grammar is active. The old period
    boundary, period-only, unwrapped and no-suffix policies remain available
    for historical HTML replay.
    """
    def check():
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')

    check()
    if markdown:
        runs, following = backtick_run_links(
            value, check=check, run_limit=MAX_BACKTICK_RUNS, escaped_openings=True)
    else:
        runs, following = [], []
    ranges = []
    index = 0
    while index < len(runs):
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')
        closing = following[index]
        if closing is None:
            index += 1
            continue
        start = _escape_prefix(value, runs[index][0], check)
        end = runs[closing][1]
        # Protect surrounding spacing from model trimming or insertion.
        start, end = _expand_whitespace(value, start, end, check)
        if ranges and start <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], end)
        else:
            ranges.append((start, end))
        index = closing + 1
    # Explicit code spans take precedence. Merge only the new literal ranges,
    # keeping the shared backtick index and its single-line caller contract.
    extra = []
    covered = 0
    for match in _IDENTIFIER.finditer(value):
        check()
        start, end = match.span()
        while covered < len(ranges) and ranges[covered][1] <= start:
            covered += 1
        if covered < len(ranges) and ranges[covered][0] < end:
            continue
        if len(extra) >= MAX_IDENTIFIER_SPANS:
            raise ValueError('Choose a smaller Markdown paragraph within the identifier allowance.')
        # A quote or bracket immediately surrounding an identifier and its
        # terminal punctuation is an exact literal. Keep this narrow rule
        # independent of the historical bare-identifier boundary policies.
        if identifier_wrapped_marks:
            start, end = _wrapped_terminal_range(
                value, start, end, check, period=identifier_sentence_period,
                marks=identifier_sentence_marks, suffix=identifier_wrapped_suffix)
        # A standalone identifier ending a sentence must retain its period
        # and following spacing. Actual EN/UK Hy-MT3 document responses
        # dropped the leading period of the next prose fragment, joining
        # QX-17 directly to the next sentence. Do not extend compound tokens:
        # the narrow identifier grammar has already admitted this boundary.
        if (identifier_sentence_period and value[end:end + 1] == '.'
                and (end + 1 == len(value) or value[end + 1].isspace())):
            end += 1
        # The same seam can expose a question or exclamation mark to the
        # following request. Protect only a complete terminal run followed
        # by whitespace or end of input; do not extend query/path suffixes.
        if identifier_sentence_marks and value[end:end + 1] in ('!', '?'):
            terminal = end
            while terminal < len(value) and value[terminal] in '!?':
                terminal += 1
                if (terminal - end) % 1024 == 0:
                    check()
            if terminal == len(value) or value[terminal].isspace():
                end = terminal
        start, end = _expand_whitespace(value, start, end, check)
        extra.append((start, end))
    # Narrow Markdown autolinks: explicit angle-delimited HTTP(S)/mailto
    # or ASCII email tokens, not bare addresses, HTML or arbitrary link syntax.
    # Existing code spans win; do not spend the URI allowance inside them.
    covered = 0
    autolinks = 0
    for match in (_AUTOLINK_START.finditer(value) if markdown else ()):
        check()
        start = match.start()
        while covered < len(ranges) and ranges[covered][1] <= start:
            covered += 1
        if covered < len(ranges) and ranges[covered][0] <= start:
            continue
        prefix = _escape_prefix(value, start, check)
        if (start - prefix) % 2:
            continue
        end = match.end()
        while end < len(value):
            char = value[end]
            if char in '<>`' or char.isspace() or ord(char) < 32 or ord(char) == 127:
                break
            end += 1
            if (end - match.end()) % 1024 == 0:
                check()
        if end == match.end() or end == len(value) or value[end] != '>':
            continue
        if match.end() == start + 1 and not _EMAIL_AUTOLINK.fullmatch(value, start + 1, end):
            continue
        end += 1
        if covered < len(ranges) and ranges[covered][0] < end:
            continue
        if autolinks >= MAX_AUTOLINK_SPANS:
            raise ValueError('Choose a smaller Markdown paragraph within the autolink allowance.')
        autolinks += 1
        extra.append(_expand_whitespace(value, prefix, end, check))
    # Preserve the brackets and destination of simple explicit Markdown links;
    # only the label or image alt text is translatable. Local destinations use
    # explicit slash-bearing path prefixes, fragment markers or simple filenames
    # with a bounded extension, optionally followed by a query or fragment.
    # Titles, nested labels and escaped delimiters
    # are out of scope. Bare destinations
    # support bounded balanced parentheses; angle-wrapped explicit local paths
    # also allow ASCII spaces (not line breaks or control characters).
    covered = 0
    links = 0
    for match in (_INLINE_LINK_START.finditer(value) if markdown else ()):
        check()
        if not match.group('image') and not match.group('label'):
            continue
        start = match.start()
        prefix = _escape_prefix(value, start, check)
        if (start - prefix) % 2:
            continue
        while covered < len(ranges) and ranges[covered][1] <= start:
            covered += 1
        if covered < len(ranges) and ranges[covered][0] < match.end():
            continue
        end = match.end()
        angle = match.group('angle') is not None
        local_angle = angle and match.group('local') is not None
        forbidden = '<>[]`\\'
        depth = 0
        while end < len(value):
            char = value[end]
            if (char in forbidden or (char.isspace() and not (local_angle and char == ' '))
                    or ord(char) < 32 or ord(char) == 127):
                break
            if not angle:
                if char == '(':
                    depth += 1
                    if depth > MAX_INLINE_LINK_PAREN_DEPTH:
                        break
                elif char == ')':
                    if not depth:
                        break
                    depth -= 1
            end += 1
            if (end - match.end()) % 1024 == 0:
                check()
        closing = '>)' if angle else ')'
        if (depth or (end == match.end() and not match.group('local'))
                or not value.startswith(closing, end)):
            continue
        end += len(closing)
        if covered < len(ranges) and ranges[covered][0] < end:
            continue
        if links >= MAX_INLINE_LINK_SPANS:
            raise ValueError('Choose a smaller Markdown paragraph within the inline link allowance.')
        links += 1
        extra.append(_expand_whitespace(value, prefix, match.start('label'), check))
        extra.append(_expand_whitespace(value, match.end('label'), end, check))
    check()
    if extra:
        merged = []
        for start, end in sorted(ranges + extra):
            check()
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        ranges = merged
    if not ranges:
        return ((False, value),)
    result = []
    cursor = 0
    for start, end in ranges:
        if cancelled():
            raise InterruptedError('Translation literal capture cancelled.')
        if cursor < start:
            gap = value[cursor:start]
            result.append((_gap_is_literal(gap, check), gap))
        result.append((True, value[start:end]))
        cursor = end
    if cursor < len(value):
        gap = value[cursor:]
        result.append((_gap_is_literal(gap, check), gap))
    return tuple(result)

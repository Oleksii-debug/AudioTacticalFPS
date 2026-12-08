"""Conservative HTML presentation of source-proven protected Markdown spans."""
import html
import re
from urllib.parse import urlsplit

from .translation_literals import LINE_BREAK_CHARACTERS, inline_parts


def _code(value, check):
    core = value.strip(' \t')
    width = len(core) - len(core.lstrip('`'))
    closing = len(core) - len(core.rstrip('`'))
    if not width or width != closing or len(core) <= width + closing:
        return None
    body = core[width:len(core) - closing]
    for offset in range(0, len(body), 1024):
        check()
        if any(char in LINE_BREAK_CHARACTERS for char in body[offset:offset + 1024]):
            return None
    for run in re.finditer(r'`+', body):
        check()
        if len(run[0]) == width:
            return None
    left = value[:len(value) - len(value.lstrip(' \t'))]
    right = value[len(value.rstrip(' \t')):]
    return html.escape(left) + '<code>' + html.escape(body) + '</code>' + html.escape(right)


def _link(value, check):
    match = re.fullmatch(r'\]\((https?://[^\s<>"\'`\\]+)\)([ \t]*)', value, re.ASCII | re.IGNORECASE)
    if not match:
        return None
    url, right = match.groups()
    for offset in range(0, len(url), 1024):
        check()
        if any(char.isspace() or ord(char) < 32 or ord(char) == 127
               for char in url[offset:offset + 1024]):
            return None
    try:
        parsed = urlsplit(url)
        if (parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or not re.fullmatch(r'[A-Za-z0-9.-]+', parsed.hostname)):
            return None
        parsed.port  # reject invalid or out-of-range ports
    except ValueError:
        return None
    return url, right


def render_inline(rows, *, cancelled=lambda: False):
    """Return safe HTML or None; never interpret model-generated Markdown/HTML.

    Replay the current source scanner before rendering. Ambiguous plain text,
    historical mismatches, images, relative links and complex spans stay text.
    Only complete, unchanged literal slices may supply markup or destinations.
    """
    def check():
        if cancelled():
            raise InterruptedError('Translation HTML export cancelled.')

    check()
    expected = []
    for row in rows:
        check()
        if row['kind'] not in ('paragraph', 'heading', 'literal'):
            return None
        literal = row['kind'] == 'literal'
        if literal and row['translated'] != row['text']:
            return None
        expected.append((literal, row['text']))
    expected = tuple(expected)
    if not any(literal for literal, _ in expected) or all(literal for literal, _ in expected):
        return None
    source = ''.join(value for _, value in expected)
    try:
        if (inline_parts(source, markdown=True, cancelled=cancelled) != expected
                or inline_parts(source, markdown=False, cancelled=cancelled) == expected):
            return None
    except ValueError:
        return None
    output, changed, index = [], False, 0
    while index < len(rows):
        check()
        row = rows[index]
        if row['kind'] == 'literal':
            code = _code(row['text'], check)
            if code is not None:
                output.append(code)
                changed = True
                index += 1
                continue
            prefix = re.fullmatch(r'([ \t]*)\[', row['text'])
            if prefix and index + 2 < len(rows):
                label, suffix = rows[index + 1:index + 3]
                link = _link(suffix['text'], check) if suffix['kind'] == 'literal' else None
                if label['kind'] != 'literal' and label['translated'].strip() and link:
                    url, right = link
                    output.append(html.escape(prefix[1]) + '<a href="' + html.escape(url, quote=True)
                                  + '" rel="noreferrer noopener">' + html.escape(label['translated'])
                                  + '</a>' + html.escape(right))
                    changed = True
                    index += 3
                    continue
        output.append(html.escape(row['translated']))
        index += 1
    check()
    return ''.join(output) if changed else None

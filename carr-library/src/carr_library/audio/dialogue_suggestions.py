"""Conservative, local dialogue suggestions bound to an immutable text revision.

This is a proposal, not diarization or inferred character identity. Only
explicit speaker labels and paragraph-initial literary dialogue dashes are
recognized. The original source is never edited or executed as a directive.
"""
from dataclasses import dataclass
import re

from ..reader.narration_text import text_digest

MAX_SOURCE = 1024 * 1024
MAX_SUGGESTIONS = 250
REVIEW_REASON = 'Approved local dialogue suggestions'
_DASH = re.compile(r'^([—–])\s+(.+)$')
_NON_SPEAKERS = frozenset(('note', 'notes', 'chapter', 'section', 'title', 'date',
    'time', 'warning', 'http', 'https', 'примітка', 'розділ', 'глава', 'дата',
    'час', 'назва', 'увага'))


@dataclass(frozen=True)
class Turn:
    line: int
    start: int
    end: int
    raw: str
    spoken: str
    suggested_role: str


@dataclass(frozen=True)
class Proposal:
    source_sha256: str
    turns: tuple[Turn, ...]


def _lines(source):
    text_digest(source)
    if len(source.encode('utf-8')) > MAX_SOURCE:
        raise ValueError('Choose a smaller original text for dialogue review.')
    if any(c in source for c in '\x00\v\f\x1c\x1d\x1e\x85\u2028\u2029'):
        raise ValueError('Dialogue review supports ordinary text lines only.')
    return source.splitlines(keepends=True)


def _named(line):
    if ':' not in line:
        return None
    label, spoken = line.split(':', 1)
    words = label.split()
    if (not 1 <= len(words) <= 3 or len(label) > 80
            or label != ' '.join(words) or label.casefold() in _NON_SPEAKERS
            or not spoken.startswith(' ') or not spoken.strip()
            or not all(word[0].isupper() and all(
                char.isalpha() or char in "-’'" for char in word) for word in words)):
        return None
    return label, spoken.strip()


def suggest(source):
    lines = _lines(source)
    named = [_named(raw.strip()) for raw in lines]
    counts = {}
    for value in named:
        if value:
            counts[value[0]] = counts.get(value[0], 0) + 1
    turns, offset = [], 0
    for index, raw in enumerate(lines):
        body = raw.rstrip('\r\n')
        line = body.strip()
        value = named[index]
        dash = _DASH.fullmatch(line)
        if dash:
            value = ('Dialogue', dash.group(2).strip())
        elif value:
            label = value[0]
            neighbors = named[max(0, index - 1):index] + named[index + 1:index + 2]
            if not (label.isupper() or counts[label] > 1 or any(
                    other and other[0] != label for other in neighbors)):
                value = None
        if value:
            turns.append(Turn(index + 1, offset, offset + len(body), body,
                              value[1], value[0]))
            if len(turns) > MAX_SUGGESTIONS:
                raise ValueError('Choose a smaller original text for dialogue review.')
        offset += len(raw)
    return Proposal(text_digest(source), tuple(turns))


def approved_script(source, proposal, roles, *, title='Audio project',
                    voice='sapi5:default', language='en'):
    """Build only from the exact reviewed source; blank roles reject suggestions."""
    from .models import Role, Line
    from .production import parse_script

    if type(proposal) is not Proposal or proposal != suggest(source):
        raise ValueError('The original text or dialogue suggestions changed. Review again.')
    if (type(roles) is not tuple or len(roles) != len(proposal.turns)
            or not proposal.turns or not any(roles)):
        raise ValueError('Choose at least one dialogue suggestion and review every role.')
    selected = {}
    for turn, role in zip(proposal.turns, roles, strict=True):
        if type(role) is not str:
            raise ValueError('Enter one role name per suggestion.')
        if role:
            if (role != role.strip() or any(c in role for c in '/\\')
                    or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in role)):
                raise ValueError('Enter one valid role name per suggestion.')
            Role(role, voice=voice, language=language)
            selected[turn.line] = (role, turn.spoken)

    lines, expected = [], []
    for index, raw in enumerate(_lines(source), 1):
        content = raw.rstrip('\r\n')
        ending = raw[len(content):]
        if not content.strip():
            lines.append(raw)
            continue
        role, spoken = selected.get(index, ('Narrator', content.strip()))
        # Prefix every nonempty row: source brackets, headings, colons, URLs
        # and rejected proposals can never become executable script directives.
        lines.append(role + ': ' + spoken + ending)
        expected.append((role, spoken))
    script = ''.join(lines)
    # A source already in canonical speaker-label syntax still needs a
    # reversible copy edit to bind the approved change of narration mode.
    # An extra empty line has no production event or spoken payload.
    if script == source:
        script += '\n'
    plan = parse_script(script, title=title, voice=voice, language=language)
    actual = [(event.role, event.text) for scene in plan.scenes
              for event in scene.events if isinstance(event, Line)]
    if actual != expected or sum(len(scene.events) for scene in plan.scenes) != len(expected):
        raise ValueError('The reviewed dialogue copy could not preserve every spoken line.')
    return script

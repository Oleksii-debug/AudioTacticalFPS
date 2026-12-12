"""Conservative, local dialogue suggestions bound to an immutable text revision.

This is a proposal, not diarization or inferred character identity. Only
explicit speaker labels (including corroborated period-labelled play blocks),
paragraph-initial literary dialogue dashes, and a single explicitly attributed
quotation per line are recognized. Ambiguous
multi-dash rows remain narration until manually split by the user. The original
source is never edited or executed as a directive.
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
# Suppress distinct neighboring structural fields, not an isolated dramatic
# character named Author, Editor, etc. Sentence-like values stay reviewable.
_DOCUMENT_FIELDS = frozenset(('author', 'publisher', 'edition', 'isbn', 'editor', 'year', 'abstract',
    'introduction', 'methods', 'results', 'conclusion', 'conclusions',
    'contents', 'references', 'bibliography', 'appendix', 'summary',
    'автор', 'видавництво', 'видання', 'редактор', 'рік', 'анотація',
    'вступ', 'методи', 'результати', 'висновок', 'висновки',
    'зміст', 'джерела', 'бібліографія', 'додаток', 'резюме'))
# A contiguous dash run after an explicit list heading is likely a list,
# not a conversation. Do not infer this for speech-introducing colons.
_LIST_WORDS = frozenset(('list', 'checklist', 'items', 'supplies', 'documents',
    'materials', 'ingredients', 'requirements', 'tasks', 'equipment',
    'список', 'перелік', 'документи', 'матеріали', 'інгредієнти',
    'вимоги', 'завдання', 'обладнання'))


def _list_intro(line):
    if not line.endswith(':'):
        return False
    # Match the entire heading's final lexical word, not substrings in prose.
    words = re.findall(r'[^\W\d_]+', line[:-1].casefold())
    return bool(words and len(words) <= 3 and (
        words[-1] in _LIST_WORDS or words[0] in ('list', 'checklist', 'список', 'перелік')))

# One complete quotation with an explicit, immediately neighboring reporting
# clause. Never guess a speaker from a name or assign unmarked quoted titles.
_QUOTE = re.compile(r'“([^“”«»\n]+)”|«([^“”«»\n]+)»|"([^"“”«»\n]+)"')
# Straight single quotes are accepted only as a single explicit quotation.
# Lexical apostrophes inside words do not count as quotation delimiters.
_SINGLE_QUOTE = re.compile(r"(?<!\w)'((?:[^'\r\n]|(?<=\w)'(?=\w))+)'(?!\w)")
_LEXICAL_APOSTROPHE = re.compile(r"(?<=\w)'(?=\w)")
_WORD = r"[^\W\d_]+(?:[-’'][^\W\d_]+)*"
# Multiword reporting subjects must use explicit capitalized EN/UK name tokens.
# Keep single-word reporting subjects and never infer identity from the name.
_NAME_WORD = r"[A-ZА-ЯІЇЄҐ][^\W\d_]*(?:[-’'][^\W\d_]+)*"
_SPEAKER = rf"(?:{_WORD}|(?-i:{_NAME_WORD}(?:\s+{_NAME_WORD}){{1,2}}))"
# Explicit capitalized definite English titles; preserve the bounded donor range.
_REPORT_TITLE = rf"the\s+(?-i:{_NAME_WORD}(?:\s+{_NAME_WORD}){{0,2}})"
_REPORT_EN_SPEAKER = rf"(?:{_SPEAKER}|{_REPORT_TITLE})"
_REPORT_EN = r"(?:said|asked|answered|replied|whispered|shouted|exclaimed|murmured|insisted)"
_REPORT_UK = r"(?:сказав|сказала|запитав|запитала|відповів|відповіла|прошепотів|прошепотіла|вигукнув|вигукнула|мовив|мовила|промовив|промовила)"
_REPORT_BEFORE = re.compile(
    rf"(?:{_REPORT_EN_SPEAKER}\s+{_REPORT_EN}|{_SPEAKER}\s+{_REPORT_UK})\s*[:,]\s*$", re.IGNORECASE)
_REPORT_AFTER = re.compile(
    rf"^\s*(?:,\s*)?(?:[—–-]\s*)?(?:{_REPORT_EN_SPEAKER}\s+{_REPORT_EN}|{_REPORT_EN}\s+{_REPORT_EN_SPEAKER}|"
    rf"{_SPEAKER}\s+{_REPORT_UK}|{_REPORT_UK}\s+{_SPEAKER})\s*[.!?…]\s*$", re.IGNORECASE)
# Extend only explicit reporting subjects in bounded narrative context. A
# capitalized name or a personal pronoun is required; never match a bare
# negation/adverb as the speaker of a reporting clause inside a sentence.
_EXPLICIT_SPEAKER = rf"(?:he|she|they|I|we|you|він|вона|вони|я|ми|ти|ви|(?-i:{_NAME_WORD}(?:\s+{_NAME_WORD}){{0,2}}))"
_REPORT_VERB = rf"(?:{_REPORT_EN}|{_REPORT_UK})"
_REPORT_BEFORE_TAIL = re.compile(
    rf"(?<!\S){_EXPLICIT_SPEAKER}\s+{_REPORT_VERB}\s*[:,]\s*$", re.IGNORECASE)
_TEMPORAL_INTRO = re.compile(
    r"^(?:after|before|then|later|finally|at last|once|після|перед|через|за мить|згодом|потім|нарешті|врешті)\b",
    re.IGNORECASE)
_REPORT_AFTER_CONT = re.compile(
    rf"^\s*(?:,\s*)?(?:[—–-]\s*)?(?:{_EXPLICIT_SPEAKER}\s+{_REPORT_VERB}|"
    rf"{_REPORT_VERB}\s+{_EXPLICIT_SPEAKER})(?:\s*,\s*|\s+)"
    r"(?:and|but|then|і|й|та|а|потім)\s+\S.*[.!?…]\s*$", re.IGNORECASE)


def _report_before(text):
    if _REPORT_BEFORE.fullmatch(text):
        return True
    tail = _REPORT_BEFORE_TAIL.search(text)
    if not tail or not tail.start():
        return False
    intro = text[:tail.start()].rstrip()
    return bool(intro.endswith(',') or _TEMPORAL_INTRO.match(intro))


def _report_after(text):
    return bool(_REPORT_AFTER.fullmatch(text) or _REPORT_AFTER_CONT.fullmatch(text))


def _attributed_quote(line):
    matches = tuple(_QUOTE.finditer(line))
    # A straight double quote is common in plain-text book exports. A mixed,
    # nested, repeated or escaped quotation still requires manual review.
    double_delimiters = sum(line.count(c) for c in '“”«»"')
    if not double_delimiters:
        if ('’' in line or '‘' in line or "\\'" in line
                or _LEXICAL_APOSTROPHE.sub('', line).count("'") != 2):
            return None
        matches = tuple(_SINGLE_QUOTE.finditer(line))
    elif double_delimiters != 2 or '\\"' in line:
        return None
    if len(matches) != 1:
        return None
    match = matches[0]
    before, after = line[:match.start()], line[match.end():]
    spoken = next(group for group in match.groups() if group is not None)
    if not spoken.strip():
        return None
    # A full reporting clause is required on one side. Preserve all remaining
    # prose in its original order, instead of assigning the whole row to a role.
    if not (_report_before(before.strip()) or _report_after(after.strip())):
        return None
    spoken, before, after = spoken.strip(), before.strip(), after.strip()
    # Ukrainian typography commonly puts the terminal period after the closing
    # quote. Keep it with the spoken sentence, not as a punctuation-only event.
    if after and all(char in '.!?…' for char in after):
        spoken += after
        after = ''
    return spoken, before, after


def _dash_attribution(spoken):
    # A single terminal reporting clause is narration, not the actor's line.
    # Preserve the existing generic dialogue proposal for ambiguous dashes.
    separators = tuple(re.finditer(r'\s+[—–]\s+', spoken))
    if len(separators) != 1:
        return spoken, ''
    boundary = separators[0].start()
    if boundary and spoken[boundary - 1] == ',':
        boundary -= 1
    dialogue, report = spoken[:boundary].rstrip(), spoken[boundary:].strip()
    if dialogue and _report_after(report):
        return dialogue, report
    return spoken, ''


def _separated_role(value):
    # Distinct sentence-like speaker labels may contain full names. Do not
    # use a chapter/title/scene heading as separated-name corroboration.
    label, spoken = value
    words = label.casefold().split()
    structural_prefixes = _DOCUMENT_FIELDS | _NON_SPEAKERS | {
        'part', 'act', 'scene', 'частина', 'акт', 'сцена'}
    return (label.casefold() not in _DOCUMENT_FIELDS
            and (len(words) == 1 or words[0] not in structural_prefixes)
            and spoken.endswith(('.', '!', '?', '…')))


def _numeric_document_field(value):
    # Only unambiguous numeric bibliographic values, not dramatic dialogue
    # by a role named Year or ISBN. Keep adjacency available to the existing
    # distinct-field context check before suppressing these rows.
    if not value:
        return False
    label, spoken = value
    label = label.casefold()
    if label in ('year', 'рік'):
        return bool(re.fullmatch(r'[0-9]{4}\.?', spoken))
    if label == 'isbn':
        digits = re.sub(r'[\s-]', '', spoken.rstrip('.'))
        return bool(re.fullmatch(r'(?:[0-9]{13}|[0-9]{9}[0-9Xx])', digits))
    return False


@dataclass(frozen=True)
class Turn:
    line: int
    start: int
    end: int
    raw: str
    spoken: str
    suggested_role: str
    narration_before: str = ''
    narration_after: str = ''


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


# Explicit numbered document divisions are not character names, even when
# adjacent or capitalized. Keep arbitrary multiword role names reviewable.
_NUMBERED_DIVISIONS = frozenset((
    'chapter', 'section', 'part', 'act', 'scene',
    'розділ', 'глава', 'частина', 'акт', 'сцена'))
_DIVISION_NUMBERS = frozenset((
    'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
    'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen',
    'seventeen', 'eighteen', 'nineteen', 'twenty',
    'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh',
    'eighth', 'ninth', 'tenth', 'eleventh', 'twelfth', 'thirteenth',
    'fourteenth', 'fifteenth', 'sixteenth', 'seventeenth', 'eighteenth',
    'nineteenth', 'twentieth',
    'один', 'одна', 'два', 'дві', 'три', 'чотири', 'п’ять', "п'ять",
    'шість', 'сім', 'вісім', 'дев’ять', "дев'ять", 'десять',
    'перший', 'перша', 'другий', 'друга', 'третій', 'третя',
    'четвертий', 'четверта', 'п’ятий', "п'ятий", 'п’ята', "п'ята",
    'шостий', 'шоста', 'сьомий', 'сьома', 'восьмий', 'восьма',
    'дев’ятий', "дев'ятий", 'дев’ята', "дев'ята", 'десятий', 'десята'))
_ROMAN_DIVISION = re.compile(
    r'(?=[IVXLCDM]+$)M{0,4}(?:CM|CD|D?C{0,3})'
    r'(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})')


def _numbered_division(words):
    return (len(words) == 2 and words[0].casefold() in _NUMBERED_DIVISIONS
            and (words[1].casefold() in _DIVISION_NUMBERS
                 or _ROMAN_DIVISION.fullmatch(words[1]) is not None))


def _named(line):
    if ':' not in line:
        return None
    label, spoken = line.split(':', 1)
    words = label.split()
    if (not 1 <= len(words) <= 3 or len(label) > 80
            or label != ' '.join(words) or label.casefold() in _NON_SPEAKERS
            or _numbered_division(words)
            or not spoken.startswith(' ') or not spoken.strip()
            or not all(word[0].isupper() and all(
                char.isalpha() or char in "-’'" for char in word) for word in words)):
        return None
    return label, spoken.strip()


# Older printed plays use a period after the role, including letter-spaced
# typography. Unlike a colon this is also ordinary prose punctuation: require
# a contiguous, corroborated theatrical block before proposing any such row.
_PERIOD_ROLE = re.compile(r'^([A-ZА-ЯІЇЄҐ][^\W\d_]+(?: [a-zа-яіїєґ])?)\.\s+(.+)
    lines = _lines(source)
    named = [_named(raw.strip()) for raw in lines]
    # A sequence of different metadata/heading fields without sentence-final
    # dialogue punctuation is structural context. A single field or repeated
    # dramatic role remains a normal proposal candidate.
    structural = {index for index, value in enumerate(named) if _numeric_document_field(value)}
    for index, (left, right) in enumerate(zip(named, named[1:])):
        if (left and right and left[0].casefold() != right[0].casefold()
                and all(v[0].casefold() in _DOCUMENT_FIELDS
                        and not v[1].endswith(('.', '!', '?', '…')) for v in (left, right))):
            structural.update((index, index + 1))
    named = [None if index in structural else value for index, value in enumerate(named)]
    counts = {}
    for value in named:
        if value:
            counts[value[0]] = counts.get(value[0], 0) + 1
    period_roles = _period_roles(lines, named)
    turns, offset = [], 0
    list_context = False
    list_started = False
    for index, raw in enumerate(lines):
        body = raw.rstrip('\r\n')
        line = body.strip()
        value = named[index]
        dash = _DASH.fullmatch(line)
        before = after = ''
        if dash:
            if list_context:
                value = None
                list_started = True
            else:
                body_spoken = dash.group(2).strip()
                # The one-turn contract cannot represent interleaved speech
                # and narration. Never offer the entire ambiguous row as actor text.
                if len(tuple(re.finditer(r'\s+[—–]\s+', body_spoken))) > 1:
                    value = None
                else:
                    spoken, after = _dash_attribution(body_spoken)
                    value = ('Dialogue', spoken)
        elif line or list_started:
            # Blank lines before the first list item are normal in documents.
            # After an item, a blank line still ends the contiguous dash run.
            list_context = _list_intro(line)
            list_started = False
        if not dash and value:
            label = value[0]
            neighbors = named[max(0, index - 1):index] + named[index + 1:index + 2]
            separated = _separated_role(value) and any(
                other and other[0] != label and _separated_role(other)
                for other in named[max(0, index - 3):index]
                + named[index + 1:index + 4])
            if not (label.isupper() or counts[label] > 1 or separated or any(
                    other and other[0] != label for other in neighbors)):
                value = None
        if not value and not dash and index not in structural and index in period_roles:
            label, spoken, after = period_roles[index]
            value = (label, spoken)
        if not value and not dash and index not in structural and named[index] is None:
            quote = _attributed_quote(line)
            if quote:
                spoken, before, after = quote
                value = ('Dialogue', spoken)
        if value:
            turns.append(Turn(index + 1, offset, offset + len(body), body,
                              value[1], value[0], before, after))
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
            selected[turn.line] = (role, turn)

    lines, expected = [], []
    for index, raw in enumerate(_lines(source), 1):
        content = raw.rstrip('\r\n')
        ending = raw[len(content):]
        if not content.strip():
            lines.append(raw)
            continue
        if index in selected:
            role, turn = selected[index]
            parts = [(r, t) for r, t in (
                ('Narrator', turn.narration_before), (role, turn.spoken),
                ('Narrator', turn.narration_after)) if t]
        else:
            parts = [('Narrator', content.strip())]
        # Prefix every nonempty row: source brackets, headings, colons, URLs
        # and rejected proposals can never become executable script directives.
        # A quotation may split a source row into several events. Use its
        # original newline style, or a single LF between events at EOF.
        lines.append((ending or '\n').join(r + ': ' + t for r, t in parts) + ending)
        expected.extend(parts)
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
)
_PERIOD_STAGE = re.compile(r'^(.+[.!?…])\s+(\([A-ZА-ЯІЇЄҐ][^()\r\n]+\)\.?)
    lines = _lines(source)
    named = [_named(raw.strip()) for raw in lines]
    # A sequence of different metadata/heading fields without sentence-final
    # dialogue punctuation is structural context. A single field or repeated
    # dramatic role remains a normal proposal candidate.
    structural = {index for index, value in enumerate(named) if _numeric_document_field(value)}
    for index, (left, right) in enumerate(zip(named, named[1:])):
        if (left and right and left[0].casefold() != right[0].casefold()
                and all(v[0].casefold() in _DOCUMENT_FIELDS
                        and not v[1].endswith(('.', '!', '?', '…')) for v in (left, right))):
            structural.update((index, index + 1))
    named = [None if index in structural else value for index, value in enumerate(named)]
    counts = {}
    for value in named:
        if value:
            counts[value[0]] = counts.get(value[0], 0) + 1
    turns, offset = [], 0
    list_context = False
    list_started = False
    for index, raw in enumerate(lines):
        body = raw.rstrip('\r\n')
        line = body.strip()
        value = named[index]
        dash = _DASH.fullmatch(line)
        before = after = ''
        if dash:
            if list_context:
                value = None
                list_started = True
            else:
                body_spoken = dash.group(2).strip()
                # The one-turn contract cannot represent interleaved speech
                # and narration. Never offer the entire ambiguous row as actor text.
                if len(tuple(re.finditer(r'\s+[—–]\s+', body_spoken))) > 1:
                    value = None
                else:
                    spoken, after = _dash_attribution(body_spoken)
                    value = ('Dialogue', spoken)
        elif line or list_started:
            # Blank lines before the first list item are normal in documents.
            # After an item, a blank line still ends the contiguous dash run.
            list_context = _list_intro(line)
            list_started = False
        if not dash and value:
            label = value[0]
            neighbors = named[max(0, index - 1):index] + named[index + 1:index + 2]
            separated = _separated_role(value) and any(
                other and other[0] != label and _separated_role(other)
                for other in named[max(0, index - 3):index]
                + named[index + 1:index + 4])
            if not (label.isupper() or counts[label] > 1 or separated or any(
                    other and other[0] != label for other in neighbors)):
                value = None
        if not value and not dash and index not in structural and named[index] is None:
            quote = _attributed_quote(line)
            if quote:
                spoken, before, after = quote
                value = ('Dialogue', spoken)
        if value:
            turns.append(Turn(index + 1, offset, offset + len(body), body,
                              value[1], value[0], before, after))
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
            selected[turn.line] = (role, turn)

    lines, expected = [], []
    for index, raw in enumerate(_lines(source), 1):
        content = raw.rstrip('\r\n')
        ending = raw[len(content):]
        if not content.strip():
            lines.append(raw)
            continue
        if index in selected:
            role, turn = selected[index]
            parts = [(r, t) for r, t in (
                ('Narrator', turn.narration_before), (role, turn.spoken),
                ('Narrator', turn.narration_after)) if t]
        else:
            parts = [('Narrator', content.strip())]
        # Prefix every nonempty row: source brackets, headings, colons, URLs
        # and rejected proposals can never become executable script directives.
        # A quotation may split a source row into several events. Use its
        # original newline style, or a single LF between events at EOF.
        lines.append((ending or '\n').join(r + ': ' + t for r, t in parts) + ending)
        expected.extend(parts)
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
)
_PERIOD_NON_ROLES = _DOCUMENT_FIELDS | _NON_SPEAKERS | {
    'act', 'scene', 'part', 'yes', 'no', 'he', 'she', 'they', 'we', 'you',
    'now', 'then', 'however', 'today', 'tomorrow', 'yesterday', 'mr', 'mrs', 'dr',
    'акт', 'сцена', 'частина', 'так', 'ні', 'він', 'вона', 'вони', 'ми',
    'ви', 'тепер', 'тоді', 'сьогодні', 'завтра', 'вчора', 'проте'}


def _period_candidate(line):
    m = _PERIOD_ROLE.fullmatch(line)
    if not m:
        return None
    label, spoken = m.groups()
    if label.casefold() in _PERIOD_NON_ROLES or not spoken.endswith(('.', '!', '?', '…', ')')):
        return None
    stage = _PERIOD_STAGE.fullmatch(spoken)
    if stage:
        spoken, after = stage.groups()
    else:
        after = ''
    # Do not silently classify an embedded or unmatched parenthetical aside.
    if '(' in spoken or ')' in spoken:
        return None
    return label, spoken, after


def _period_roles(lines, named):
    candidates = [
        _period_candidate(raw.strip()) if named[i] is None else None
        for i, raw in enumerate(lines)]
    result = {}
    i = 0
    while i < len(candidates):
        if candidates[i] is None:
            i += 1
            continue
        j = i + 1
        while j < len(candidates) and candidates[j] is not None:
            j += 1
        block = candidates[i:j]
        labels = {row[0] for row in block}
        # A terminal capitalized stage direction, or repeated visibly split
        # type, is corroboration. Plain isolated period labels stay narration.
        theatrical = any(row[2] for row in block) or (
            len(block) >= 3 and len(labels) < len(block)
            and all(' ' in row[0] for row in block))
        if len(labels) >= 2 and theatrical:
            result.update((i + k, row) for k, row in enumerate(block))
        i = j
    return result


def suggest(source):
    lines = _lines(source)
    named = [_named(raw.strip()) for raw in lines]
    # A sequence of different metadata/heading fields without sentence-final
    # dialogue punctuation is structural context. A single field or repeated
    # dramatic role remains a normal proposal candidate.
    structural = {index for index, value in enumerate(named) if _numeric_document_field(value)}
    for index, (left, right) in enumerate(zip(named, named[1:])):
        if (left and right and left[0].casefold() != right[0].casefold()
                and all(v[0].casefold() in _DOCUMENT_FIELDS
                        and not v[1].endswith(('.', '!', '?', '…')) for v in (left, right))):
            structural.update((index, index + 1))
    named = [None if index in structural else value for index, value in enumerate(named)]
    counts = {}
    for value in named:
        if value:
            counts[value[0]] = counts.get(value[0], 0) + 1
    turns, offset = [], 0
    list_context = False
    list_started = False
    for index, raw in enumerate(lines):
        body = raw.rstrip('\r\n')
        line = body.strip()
        value = named[index]
        dash = _DASH.fullmatch(line)
        before = after = ''
        if dash:
            if list_context:
                value = None
                list_started = True
            else:
                body_spoken = dash.group(2).strip()
                # The one-turn contract cannot represent interleaved speech
                # and narration. Never offer the entire ambiguous row as actor text.
                if len(tuple(re.finditer(r'\s+[—–]\s+', body_spoken))) > 1:
                    value = None
                else:
                    spoken, after = _dash_attribution(body_spoken)
                    value = ('Dialogue', spoken)
        elif line or list_started:
            # Blank lines before the first list item are normal in documents.
            # After an item, a blank line still ends the contiguous dash run.
            list_context = _list_intro(line)
            list_started = False
        if not dash and value:
            label = value[0]
            neighbors = named[max(0, index - 1):index] + named[index + 1:index + 2]
            separated = _separated_role(value) and any(
                other and other[0] != label and _separated_role(other)
                for other in named[max(0, index - 3):index]
                + named[index + 1:index + 4])
            if not (label.isupper() or counts[label] > 1 or separated or any(
                    other and other[0] != label for other in neighbors)):
                value = None
        if not value and not dash and index not in structural and named[index] is None:
            quote = _attributed_quote(line)
            if quote:
                spoken, before, after = quote
                value = ('Dialogue', spoken)
        if value:
            turns.append(Turn(index + 1, offset, offset + len(body), body,
                              value[1], value[0], before, after))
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
            selected[turn.line] = (role, turn)

    lines, expected = [], []
    for index, raw in enumerate(_lines(source), 1):
        content = raw.rstrip('\r\n')
        ending = raw[len(content):]
        if not content.strip():
            lines.append(raw)
            continue
        if index in selected:
            role, turn = selected[index]
            parts = [(r, t) for r, t in (
                ('Narrator', turn.narration_before), (role, turn.spoken),
                ('Narrator', turn.narration_after)) if t]
        else:
            parts = [('Narrator', content.strip())]
        # Prefix every nonempty row: source brackets, headings, colons, URLs
        # and rejected proposals can never become executable script directives.
        # A quotation may split a source row into several events. Use its
        # original newline style, or a single LF between events at EOF.
        lines.append((ending or '\n').join(r + ': ' + t for r, t in parts) + ending)
        expected.extend(parts)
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

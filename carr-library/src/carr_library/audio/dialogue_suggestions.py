"""Conservative, local dialogue suggestions bound to an immutable text revision.

This is a proposal, not diarization or inferred character identity. Only
explicit speaker labels (including corroborated period-labelled play blocks),
paragraph-initial literary dialogue dashes, and a single explicitly attributed
quotation per line are recognized, plus a complete quotation directly bounded
by two explicit reporting clauses with matching quotation typography, including\ncorroborated consecutive quotation paragraphs and explicitly attributed quotations
crossing physical soft line wraps within one paragraph. Multiple turns on one source
line require complete, explicit reporting clauses for every segment. Ambiguous
multi-dash rows remain narration until manually split by the user. The original
source is never edited or executed as a directive.
"""
from bisect import bisect_right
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
_CURLY_SINGLE_QUOTE = re.compile(r"(?<!\w)‘((?:[^‘’\r\n]|(?<=\w)’(?=\w))+)’(?!\w)")
_LEXICAL_APOSTROPHE = re.compile(r"(?<=\w)['’](?=\w)")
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
    # A complete preceding narrative sentence is also a bounded context.
    # The explicit reporting subject/verb and quote punctuation remain required.
    return bool(intro.endswith((',', '.', '!', '?', '…')) or _TEMPORAL_INTRO.match(intro))


def _report_after(text):
    return bool(_REPORT_AFTER.fullmatch(text) or _REPORT_AFTER_CONT.fullmatch(text))


def _quote_match(line):
    matches = tuple(_QUOTE.finditer(line))
    # A straight double quote is common in plain-text book exports. A mixed,
    # nested, repeated or escaped quotation still requires manual review.
    double_delimiters = sum(line.count(c) for c in '“”«»"')
    if not double_delimiters:
        # Count only boundary punctuation, not straight or typographic
        # lexical apostrophes. Require one matched typography; mixed, nested
        # or escaped boundaries still need a manual review.
        if any(escape in line for escape in ("\\'", '\\‘', '\\’')):
            return None
        delimiters = _LEXICAL_APOSTROPHE.sub('', line)
        kinds = (delimiters.count("'"), delimiters.count('‘'), delimiters.count('’'))
        if kinds == (2, 0, 0):
            matches = tuple(_SINGLE_QUOTE.finditer(line))
        elif kinds == (0, 1, 1):
            matches = tuple(_CURLY_SINGLE_QUOTE.finditer(line))
        else:
            return None
    elif double_delimiters != 2 or '\\"' in line:
        return None
    if len(matches) != 1:
        return None
    return matches[0]


def _attributed_quote(line):
    match = _quote_match(line)
    if match is None:
        return None
    before, after = line[:match.start()], line[match.end():]
    spoken = next(group for group in match.groups() if group is not None)
    if not spoken.strip():
        return None
    # A full reporting clause is required on one side. Preserve all remaining
    # prose in its original order, instead of assigning the whole row to a role.
    delivery_report = (spoken.rstrip().endswith((',', '.', '!', '?', '…'))
                       and _QUOTE_REPORT_AFTER_ADVERB.fullmatch(after.strip()))
    if not (_report_before(before.strip()) or _report_after(after.strip())
            or delivery_report):
        return None
    spoken, before, after = spoken.strip(), before.strip(), after.strip()
    # Ukrainian typography commonly puts the terminal period after the closing
    # quote. Keep it with the spoken sentence, not as a punctuation-only event.
    if after and all(char in '.!?…' for char in after):
        spoken += after
        after = ''
    return spoken, before, after



def _standalone_quote(line):
    match = _quote_match(line)
    if match is None or match.start() != 0:
        return None
    tail = line[match.end():]
    if tail and not all(c in '.!?…' for c in tail):
        return None
    spoken = next(group for group in match.groups() if group is not None).strip()
    if not spoken or not (spoken + tail).endswith(('.', '!', '?', '…')):
        return None
    return spoken + tail, (line[match.start()], line[match.end() - 1])


def _anchored_quote_runs(lines):
    # Consecutive standalone quotations can be a conversation. Require both
    # explicit reporting anchors and matching typography throughout the run.
    # For multiple rows, require a question/exclamation as further evidence;
    # all-declarative quoted lists and unanchored runs remain manual review.
    # Scan each run once, never search arbitrarily far through unrelated prose.
    quotes = [_standalone_quote(raw.strip()) for raw in lines]
    result = {}
    i = 0

    def adjacent(index, step):
        neighbor = index + step
        if 0 <= neighbor < len(lines) and not lines[neighbor].strip():
            neighbor += step
        return neighbor

    while i < len(lines):
        if quotes[i] is None:
            i += 1
            continue
        indices = [i]
        j = adjacent(i, 1)
        while j < len(lines) and quotes[j] is not None:
            indices.append(j)
            j = adjacent(j, 1)
        left = adjacent(i, -1)
        i = indices[-1] + 1
        style = quotes[indices[0]][1]
        if any(quotes[k][1] != style for k in indices):
            continue
        if len(indices) > 1 and not any(
                quotes[k][0].endswith(('!', '?')) for k in indices):
            continue
        for anchor in (left, j):
            if not 0 <= anchor < len(lines):
                break
            context = lines[anchor].strip()
            if _attributed_quote(context) is None:
                break
            boundary = _quote_match(context)
            if (context[boundary.start()], context[boundary.end() - 1]) != style:
                break
        else:
            result.update((k, quotes[k][0]) for k in indices)
    return result


# A bounded delivery adverb after an explicit reporting subject/verb is
# still narration. Keep this extension specific to one literary dash turn:
# it does not infer a character or relax adjacent multi-turn admission.
_DASH_REPORT_AFTER_ADVERB = re.compile(
    rf"^\s*(?:,\s*)?[—–]\s*(?:{_EXPLICIT_SPEAKER}\s+{_REPORT_VERB}|"
    rf"{_REPORT_VERB}\s+{_EXPLICIT_SPEAKER})\s+"
    r"(?:softly|quietly|slowly|loudly|firmly|calmly|sadly|тихо|тихенько|повільно|"
    r"голосно|твердо|спокійно|сумно)\s*[.!?…]\s*$", re.IGNORECASE)


# Quoted speech can carry the same explicit terminal delivery clause without
# a literary dash. Require internal speech punctuation at the call site;
# ordinary quoted titles and unclassified narrative tails remain manual.
_QUOTE_REPORT_AFTER_ADVERB = re.compile(
    rf"^\s*(?:,\s*)?(?:[—–-]\s*)?(?:{_EXPLICIT_SPEAKER}\s+{_REPORT_VERB}|"
    rf"{_REPORT_VERB}\s+{_EXPLICIT_SPEAKER})\s+"
    r"(?:softly|quietly|slowly|loudly|firmly|calmly|sadly|тихо|тихенько|повільно|"
    r"голосно|твердо|спокійно|сумно)\s*[.!?…]\s*$", re.IGNORECASE)


def _dash_attribution(spoken):
    # A single terminal reporting clause is narration, not the actor's line.
    # A non-reporting tail after terminal punctuation or a reporting comma
    # may be narrative or another utterance. Keep the whole row manual if
    # the boundary cannot be classified; never feed the tail to the actor.
    separators = tuple(re.finditer(r'\s+[—–]\s+', spoken))
    if len(separators) != 1:
        return spoken, ''
    boundary = separators[0].start()
    comma_boundary = bool(boundary and spoken[boundary - 1] == ',')
    if comma_boundary:
        boundary -= 1
    dialogue, report = spoken[:boundary].rstrip(), spoken[boundary:].strip()
    if dialogue and (_report_after(report) or _DASH_REPORT_AFTER_ADVERB.fullmatch(report)):
        return dialogue, report
    if comma_boundary or dialogue.endswith(('.', '!', '?', '…')):
        return None, ''
    return spoken, ''


def _explicit_paragraph_segments(body, *, dash):
    """Partition only fully attributed adjacent turns; no inferred identities.

    Each returned raw span includes its own delimiters, reporting clause and
    intervening whitespace. Reject the entire candidate if any boundary is
    ambiguous. Ordinary single-turn rows use the existing whole-line path.
    """
    if dash:
        marks = tuple(re.finditer(r'(?<!\S)[—–]\s+', body))
        if (len(marks) < 4 or len(marks) % 2
                or len(marks) > 2 * MAX_SUGGESTIONS
                or body[:marks[0].start()].strip()
                or len({m.group()[0] for m in marks}) != 1):
            return ()
        spans = [(marks[i].start(), marks[i].end(), marks[i+1].start(),
                  marks[i+2].start() if i+2 < len(marks) else len(body))
                 for i in range(0, len(marks), 2)]
    else:
        if any(escape in body for escape in ('\\"', "\\'", '\\‘', '\\’')):
            return ()
        boundaries = _LEXICAL_APOSTROPHE.sub('', body)
        double_count = sum(body.count(c) for c in '“”«»"')
        single_count = sum(boundaries.count(c) for c in "'‘’")
        if double_count:
            if double_count < 4 or single_count:
                return ()
            matches = tuple(_QUOTE.finditer(body))
            count = double_count
        else:
            if single_count < 4:
                return ()
            if boundaries.count("'") == single_count:
                matches = tuple(_SINGLE_QUOTE.finditer(body))
            elif not boundaries.count("'"):
                matches = tuple(_CURLY_SINGLE_QUOTE.finditer(body))
            else:
                return ()
            count = single_count
        if (len(matches) < 2 or len(matches) > MAX_SUGGESTIONS
                or count != 2 * len(matches)
                or len({(body[m.start()], body[m.end()-1]) for m in matches}) != 1):
            return ()
        # A nonempty prefix can instead introduce every quote. Keep this
        # separate from post-attribution: never mix inferred boundaries or
        # accept a partially attributed paragraph.
        if body[:matches[0].start()].strip():
            # Ukrainian and some book exports place the sentence's
            # terminal punctuation immediately outside the closing quote.
            # Bind that punctuation to the preceding speech, not the next
            # reporting clause. Two competing terminal boundaries stay manual.
            endings = []
            for match in matches:
                terminal = re.match(r'[.!?…]+', body[match.end():])
                endings.append(match.end() + (terminal.end() if terminal else 0))
            if body[endings[-1]:].strip():
                return ()
            result = []
            for index, match in enumerate(matches):
                start = endings[index-1] if index else 0
                end = endings[index] if index+1 < len(matches) else len(body)
                prefix = body[start:match.start()]
                spoken = body[match.start()+1:match.end()-1].strip()
                terminal = body[match.end():endings[index]]
                report = prefix.strip()
                if ((index and (not prefix or not prefix[0].isspace()))
                        or _TEMPORAL_INTRO.match(report)
                        or not _REPORT_BEFORE.fullmatch(report)
                        or not spoken
                        or (terminal and spoken.endswith(('.', '!', '?', '…', ',')))
                        or not (spoken + terminal).endswith(('.', '!', '?', '…'))):
                    return ()
                result.append((start, end, spoken + terminal, report, ''))
            return tuple(result)
        spans = [(m.start(), m.start()+1, m.end(),
                  matches[i+1].start() if i+1 < len(matches) else len(body))
                 for i, m in enumerate(matches)]

    result = []
    for index, (start, speech_start, speech_end, end) in enumerate(spans):
        spoken = body[speech_start:speech_end - (0 if dash else 1)].strip()
        report = body[speech_end:end].strip()
        if (not spoken or not spoken.endswith(('.', '!', '?', '…', ','))
                or not _REPORT_AFTER.fullmatch(report)):
            return ()
        result.append((0 if index == 0 else start, end, spoken, '', report))
    return tuple(result)



def _first_report_sentence_end(gap, spoken):
    """Return a proven post-quotation reporting boundary, never a guess."""
    # Only the first sentence can be directly attached to the quote. A later
    # reporting verb in unrelated prose must not retroactively label it.
    terminal = re.search(r'[.!?…](?=\s|$)', gap)
    if terminal is None:
        return None
    clause = gap[:terminal.end()].strip()
    if (_report_after(clause)
            or (spoken.endswith((',', '.', '!', '?', '…'))
                and _QUOTE_REPORT_AFTER_ADVERB.fullmatch(clause))):
        return terminal.end()
    return None


def _segmented_report_before(text):
    """For the fallback, require an exact report or completed prior prose."""
    if _TEMPORAL_INTRO.match(text):
        return False
    if _REPORT_BEFORE.fullmatch(text):
        return True
    tail = _REPORT_BEFORE_TAIL.search(text)
    return bool(tail and text[:tail.start()].rstrip().endswith(('.', '!', '?', '…')))


def _segmented_quote_turns(body):
    """Partition a prose row by quotation tokens, not whole-row report shape.

    Every quotation needs its own adjacent explicit reporting evidence.
    An intervening gap can contain a previous report, ordinary narration
    and a next report. Keep that gap exactly once in the raw partition.
    Do not infer identity or accept a partly evidenced paragraph.
    """
    if any(escape in body for escape in ('\\"', "\\'", '\\‘', '\\’')):
        return ()
    boundaries = _LEXICAL_APOSTROPHE.sub('', body)
    double_count = sum(body.count(c) for c in '“”«»"')
    single_count = sum(boundaries.count(c) for c in "'‘’")
    if double_count:
        if single_count:
            return ()
        matches = tuple(_QUOTE.finditer(body))
        count = double_count
    elif single_count and boundaries.count("'") == single_count:
        matches = tuple(_SINGLE_QUOTE.finditer(body))
        count = single_count
    elif single_count and not boundaries.count("'"):
        matches = tuple(_CURLY_SINGLE_QUOTE.finditer(body))
        count = single_count
    else:
        return ()
    if (not matches or len(matches) > MAX_SUGGESTIONS
            or count != 2 * len(matches)
            or len({(body[m.start()], body[m.end()-1]) for m in matches}) != 1):
        return ()

    speech, quote_ends, needs_post, exterior_commas = [], [], [], []
    for match in matches:
        spoken = body[match.start()+1:match.end()-1].strip()
        outside = re.match(r'[.!?…]+', body[match.end():])
        terminal = outside.group() if outside else ''
        # An exterior comma in Ukrainian typography belongs to narration.
        # Admit a non-terminal utterance only with a proven following report.
        report_comma = not terminal and body[match.end():].startswith(',')
        needs_report = not (spoken + terminal).endswith(('.', '!', '?', '…', ','))
        if (not spoken or (terminal and spoken.endswith(('.', '!', '?', '…', ',')))
                or (needs_report and not report_comma)):
            return ()
        speech.append(spoken + terminal)
        quote_ends.append(match.end() + len(terminal))
        needs_post.append(needs_report or (spoken + terminal).endswith(',') or report_comma)
        exterior_commas.append(report_comma)

    cuts = [0]
    prefix = body[:matches[0].start()].strip()
    anchored = [_segmented_report_before(prefix)]
    if prefix and not anchored[0]:
        return ()
    has_context = bool(prefix and not _REPORT_BEFORE.fullmatch(prefix))
    has_post = False
    anchored.extend(False for _ in matches[1:])
    for index, right in enumerate(matches[1:]):
        start, end = quote_ends[index], right.start()
        gap = body[start:end]
        if not gap or not (gap[0].isspace() or gap.startswith(',')):
            return ()
        report_end = _first_report_sentence_end(gap, speech[index])
        if needs_post[index] and report_end is None:
            return ()
        if report_end is not None:
            anchored[index] = True
            has_post = True
            remainder = gap[report_end:].strip()
            if _segmented_report_before(remainder):
                anchored[index+1] = True
                has_context |= not bool(_REPORT_BEFORE.fullmatch(remainder))
                cuts.append(start + report_end)
            else:
                # A dangling introducer (e.g. "Then") is not a completed
                # narrative boundary and must not migrate to the prior turn.
                if remainder and not remainder.endswith(('.', '!', '?', '…')):
                    return ()
                has_context |= bool(remainder)
                cuts.append(end)
        elif _segmented_report_before(gap.strip()):
            # This gap belongs to the next quotation, not to the previous
            # one. Do not use the same reporting clause to anchor both.
            anchored[index+1] = True
            has_context |= not bool(_REPORT_BEFORE.fullmatch(gap.strip()))
            cuts.append(start)
        else:
            if gap.strip() and not gap.strip().endswith(('.', '!', '?', '…')):
                return ()
            has_context |= bool(gap.strip())
            cuts.append(end)
    tail = body[quote_ends[-1]:]
    final_report = _first_report_sentence_end(tail, speech[-1])
    if needs_post[-1] and final_report is None:
        return ()
    if final_report is not None:
        anchored[-1] = True
        has_post = True
        remainder = tail[final_report:].strip()
        if remainder and not remainder.endswith(('.', '!', '?', '…')):
            return ()
        has_context |= bool(remainder)
    elif tail.strip():
        return ()
    # Do not let the fallback bypass the existing complete pre-attribution
    # grammar or accept bare mixed clauses. Require actual narrative context
    # or the explicit exterior-comma typography this path adds.
    if not all(anchored) or not has_post or not (has_context or any(exterior_commas)):
        return ()
    # The single-quote extension is deliberately bounded to speech with
    # explicit reporting punctuation. A closed declarative period followed
    # by prose is an existing manual-review case, not an inferred utterance.
    if len(matches) == 1 and (prefix or not has_context
            or not (speech[0].endswith((',', '!', '?', '…')) or exterior_commas[0])):
        return ()
    cuts.append(len(body))
    result = []
    for index, match in enumerate(matches):
        start, end = cuts[index:index+2]
        if not (start <= match.start() < quote_ends[index] <= end):
            return ()
        result.append((start, end, speech[index],
                       body[start:match.start()].strip(),
                       body[quote_ends[index]:end].strip()))
    return tuple(result)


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



# A role prefill is a review suggestion, not a resolved character identity.
# Use only the entire adjacent reporting clause, never a name in surrounding
# prose, a pronoun antecedent, or a guessed alternating speaker sequence.
_REVIEW_NAME = rf"{_NAME_WORD}(?:[ \t]+{_NAME_WORD}){{0,2}}"
_REVIEW_BEFORE = re.compile(rf"(?P<name>{_REVIEW_NAME})[ \t]+(?i:{_REPORT_VERB})[ \t]*[:,]")
_REVIEW_AFTER_SUBJECT = re.compile(
    rf"(?:,[ \t]*)?(?:[—–-][ \t]*)?(?P<name>{_REVIEW_NAME})[ \t]+(?i:{_REPORT_VERB})[ \t]*[.!?…]")
_REVIEW_AFTER_INVERTED = re.compile(
    rf"(?:,[ \t]*)?(?:[—–-][ \t]*)?(?i:{_REPORT_VERB})[ \t]+(?P<name>{_REVIEW_NAME})[ \t]*[.!?…]")
_REVIEW_NON_NAMES = frozenset((
    "i",
    "you",
    "we",
    "they",
    "it",
    'i', 'he', 'she', 'it', 'we', 'you', 'they', 'that', 'this', 'these', 'those',
    'so', 'well', 'as', 'thus', 'indeed', 'later', 'earlier', 'recently', 'previously', 'once', 'meanwhile', 'at last', 'finally', 'first', 'today', 'yesterday', 'tomorrow', 'tonight', 'soon', 'afterwards', 'afterward', 'subsequently', 'beforehand', 'eventually', 'shortly', 'someone', 'somebody',
    'long ago', 'long before', 'at dawn', 'at sunrise', 'at sunset', 'at midnight', 'at noon', 'at night', 'last night', 'last evening', 'last week', 'last month', 'next morning', 'next evening', 'on monday', 'on tuesday', 'on wednesday', 'on thursday', 'on friday', 'on saturday', 'on sunday',
    'anyone', 'anybody', 'everyone', 'everybody', 'nobody', 'no', 'one',
    'none', 'nothing', 'something', 'anything', 'everything', 'all', 'both',
    'each', 'either', 'neither', 'some', 'many', 'others', 'not', 'never',
    'then', 'now', 'there', 'here', 'the', 'a', 'an', 'narrator', 'dialogue',
    'я', 'він', 'вона', 'воно', 'ми', 'ти', 'ви', 'вони', 'цей', 'ця', 'це',
    'ці', 'той', 'та', 'те', 'ті', 'хтось', 'ніхто',
    'кожен', 'кожна', 'усі', 'всі', 'обидва', 'обидві', 'не', 'ніколи',
    'потім', 'згодом', 'тоді', 'тепер', 'сьогодні', 'учора', 'вчора', 'завтра', 'позавчора', 'післязавтра', 'нині', 'незабаром', 'невдовзі', 'нещодавно', 'щойно', 'раніше', 'вранці', 'увечері', 'пізніше', 'зараз', 'опівночі', 'вночі', 'торік', 'надвечір', 'тут', 'там', 'щось', 'ніщо',
    'так', 'тож', 'отже', 'однак', 'але', 'як', 'коли', 'нарешті', 'врешті', 'після',
    'оповідач', 'діалог'))

# Articles may occur inside a corroborated proper name (for example, The King).
# Keep rejecting an article when it is the entire candidate label.
_REVIEW_NAME_ARTICLES = frozenset(('a', 'an', 'the'))
_REVIEW_NON_NAME_WORDS = _REVIEW_NON_NAMES - _REVIEW_NAME_ARTICLES

_REVIEW_TEMPORAL_PREFIXES = frozenset((
    'next', 'last', 'previous', 'following', 'coming', 'past', 'upcoming'))
_REVIEW_TEMPORAL_UNITS = frozenset((
    'day', 'week', 'month', 'year', 'morning', 'afternoon', 'evening', 'night', 'weekend',
    'dawn', 'sunrise', 'sunset', 'midnight', 'noon', 'hour', 'minute', 'second',
    'quarter', 'decade', 'century', 'fortnight', 'spring', 'summer', 'autumn', 'fall', 'winter',
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
    'january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
    'september', 'october', 'november', 'december'))

# Temporal openers are not character identities when followed only by a
# bounded date/time phrase. Keep one-word names such as May, Dawn and Spring.
_REVIEW_TEMPORAL_MODIFIERS = frozenset(('in', 'on', 'during', 'early', 'late'))
_REVIEW_TEMPORAL_STARTERS = _REVIEW_TEMPORAL_PREFIXES | _REVIEW_TEMPORAL_MODIFIERS
_REVIEW_TEMPORAL_WORDS = _REVIEW_TEMPORAL_STARTERS | _REVIEW_TEMPORAL_UNITS | _REVIEW_NAME_ARTICLES


def _review_temporal_prefill(words):
    normalized = tuple(word.casefold() for word in words)
    remainder = normalized[1:]
    return (len(normalized) >= 2 and normalized[0] in _REVIEW_TEMPORAL_STARTERS
            and any(word in _REVIEW_TEMPORAL_UNITS for word in remainder)
            and all(word in _REVIEW_TEMPORAL_WORDS for word in remainder))


def _review_name(match):
    if match is None:
        return None
    words = match.group('name').split()
    name = ' '.join(words)
    if (len(name) > 80 or name.casefold() in _REVIEW_NON_NAMES
            or _review_temporal_prefill(words)
            or any(word.casefold() in _REVIEW_NON_NAME_WORDS | _NON_SPEAKERS | _DOCUMENT_FIELDS
            or re.fullmatch(_REPORT_VERB, word, re.IGNORECASE)
            for word in words)):
        return None
    return name


def _review_attribution(before, after):
    # Both nonempty sides must support the same exact label; contextual
    # narration, titles, pronouns and conflicting attributions stay generic.
    candidates = []
    if before:
        candidates.append(_review_name(_REVIEW_BEFORE.fullmatch(before)))
    if after:
        candidates.append(_review_name(_REVIEW_AFTER_SUBJECT.fullmatch(after)
                                      or _REVIEW_AFTER_INVERTED.fullmatch(after)))
    if candidates and candidates[0] and all(name == candidates[0] for name in candidates):
        return candidates[0]
    return None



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

    @property
    def review_role(self):
        """Editable role prefill based on literal attribution, never approval."""
        if self.suggested_role != 'Dialogue':
            return self.suggested_role
        return _review_attribution(self.narration_before, self.narration_after) or self.suggested_role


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
            or label.casefold() in _REVIEW_NON_NAMES
            # In an explicit multiword role, terminal One may be a
            # character identifier (Captain One), not an inferred name.
            or any(word.casefold() in _REVIEW_NON_NAME_WORDS
                   and not (index == len(words) - 1 and index > 0
                            and word.casefold() == 'one'
                            and words[index - 1].casefold() not in _REVIEW_NON_NAMES)
                   for index, word in enumerate(words))
            or _review_temporal_prefill(words)
            # A lowercase final reporting verb is prose ("Lena said:"); title-case
            # surnames ("Edward Said:") and deliberately uppercase role labels
            # ("SAID:") remain valid explicit labels.
            or (words[-1].islower()
                and re.fullmatch(_REPORT_VERB, words[-1], re.IGNORECASE))
            or not spoken.startswith(' ') or not spoken.strip()
            or not all(word[0].isupper() and all(
                char.isalpha() or char in "-’'" for char in word) for word in words)):
        return None
    return label, spoken.strip()


# Older printed plays use a period after the role, including letter-spaced
# typography. Unlike a colon this is also ordinary prose punctuation: require
# a contiguous, corroborated theatrical block before proposing any such row.
_PERIOD_ROLE = re.compile(r'^([A-ZА-ЯІЇЄҐ][^\W\d_]+(?: [a-zа-яіїєґ])?)\.\s+(.+)$')
_PERIOD_STAGE = re.compile(r'^(.+[.!?…])\s+(\([A-ZА-ЯІЇЄҐ][^()\r\n]+\)\.?)$')
# An arbitrary capitalized parenthetical is not theatrical evidence. Accept
# only bounded conventional stage actions; unknown asides stay manual.
_PERIOD_ACTION = re.compile(
    r'\((?:'
    r'(?:Opens|Closes) the (?:door|window|curtain)|'
    r'Enters|Exits|Leaves the room|Sits down|Stands up|Rises|Kneels|'
    r'Laughs|Weeps|Sighs|Shrugs|Bows|'
    r'(?:Відчиняє|Зачиняє) (?:двері|вікно)|'
    r'Входить|Виходить|Сідає|Встає|Підводиться|Стає навколішки|'
    r'Сміється|Плаче|Зітхає|Вклоняється|Роздягається'
    r')\.?\)\.?$')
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
        if not _PERIOD_ACTION.fullmatch(after):
            return None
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
        # An explicit stage action with speech punctuation, or repeated visibly split
        # type, is corroboration. Plain isolated period labels stay narration.
        theatrical = (any(row[2] for row in block)
                      and any(row[1].endswith(('!', '?')) for row in block)) or (
            len(block) >= 3 and len(labels) < len(block)
            and all(' ' in row[0] for row in block))
        if len(labels) >= 2 and theatrical:
            result.update((i + k, row) for k, row in enumerate(block))
        i = j
    return result



def _wrapped_quote_turns(lines, occupied, named, structural):
    """Recognize fully reported quote turns crossing a soft line wrap.

    The raw span is the complete contiguous paragraph, with its original
    physical line endings. Only the approved reading copy joins soft wraps.
    Never cross a blank paragraph boundary, consume an existing suggestion,
    or infer how an end-of-line hyphen should be repaired. Multiple turns
    share the paragraph's first review row, just as same-line segments do;
    their individual raw spans partition the original paragraph exactly.
    """
    start = offset = 0
    while start < len(lines):
        if not lines[start].strip():
            offset += len(lines[start])
            start += 1
            continue
        end = start + 1
        while end < len(lines) and lines[end].strip():
            end += 1
        block = lines[start:end]
        parts = [raw.strip() for raw in block]
        if (len(block) > 1
                and not any(k + 1 in occupied or k in structural
                            or named[k] is not None for k in range(start, end))
                and not any(_DASH.fullmatch(part) or part.startswith('[')
                            for part in parts)
                and not any(part.endswith(('-', '‐', '‑', '\u00ad'))
                            for part in parts[:-1])):
            paragraph = ' '.join(parts)
            boundary = _quote_match(paragraph)
            if boundary is not None:
                # Require a physical line break strictly inside the quote,
                # not merely another narrative line beside an ordinary quote.
                position = 0
                crosses_wrap = False
                for part in parts[:-1]:
                    position += len(part)
                    if boundary.start() < position < boundary.end() - 1:
                        crosses_wrap = True
                        break
                    position += 1
                quote = _attributed_quote(paragraph) if crosses_wrap else None
                if quote is not None and quote[0].endswith(('.', '!', '?', '…', ',')):
                    spoken, before, after = quote
                    raw = ''.join(block).rstrip('\r\n')
                    yield Turn(start + 1, offset, offset + len(raw), raw,
                               spoken, 'Dialogue', before, after)
            else:
                # The single-quote grammar deliberately abstains on multiple
                # delimiters. Reuse the complete multi-turn reporting grammar
                # on a soft-wrapped paragraph rather than treating each
                # physical line as an independent dialogue boundary.
                segments = (_explicit_paragraph_segments(paragraph, dash=False)
                            or _segmented_quote_turns(paragraph))
                if len(segments) > 1:
                    normalized_starts, raw_starts, wraps = [], [], []
                    normalized_pos = raw_pos = 0
                    for physical, part in zip(block, parts, strict=True):
                        normalized_starts.append(normalized_pos)
                        raw_starts.append(raw_pos + len(physical) - len(physical.lstrip()))
                        normalized_pos += len(part)
                        wraps.append(normalized_pos)
                        normalized_pos += 1
                        raw_pos += len(physical)
                    wraps.pop()
                    # Require an actual quote crossing, not merely unrelated
                    # already-complete lines next to one another.
                    crosses = False
                    for a, b, _, _, _ in segments:
                        token = _quote_match(paragraph[a:b])
                        if token is not None:
                            k = bisect_right(wraps, a + token.start())
                            if k < len(wraps) and wraps[k] < a + token.end() - 1:
                                crosses = True
                                break
                    if crosses:
                        raw = ''.join(block).rstrip('\r\n')

                        def raw_boundary(position):
                            if position == 0:
                                return 0
                            if position == len(paragraph):
                                return len(raw)
                            row = bisect_right(normalized_starts, position) - 1
                            return raw_starts[row] + position - normalized_starts[row]

                        for a, b, spoken, before, after in segments:
                            first, last = raw_boundary(a), raw_boundary(b)
                            yield Turn(start + 1, offset + first, offset + last,
                                       raw[first:last], spoken, 'Dialogue', before, after)
        offset += sum(map(len, block))
        start = end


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
    period_roles = _period_roles(lines, named)
    anchored_quotes = _anchored_quote_runs(lines)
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
                    value = ('Dialogue', spoken) if spoken is not None else None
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
            else:
                standalone = anchored_quotes.get(index)
                if standalone is not None:
                    value = ('Dialogue', standalone)
        if value:
            turns.append(Turn(index + 1, offset, offset + len(body), body,
                              value[1], value[0], before, after))
        elif index not in structural and named[index] is None and (not dash or not list_context):
            segments = _explicit_paragraph_segments(body, dash=bool(dash))
            if not segments and not dash and not line.startswith('['):
                segments = _segmented_quote_turns(body)
            for start, end, spoken, prior, following in segments:
                turns.append(Turn(index + 1, offset + start, offset + end,
                                  body[start:end], spoken, 'Dialogue', prior, following))
        if len(turns) > MAX_SUGGESTIONS:
            raise ValueError('Choose a smaller original text for dialogue review.')
        offset += len(raw)
    occupied = {turn.line for turn in turns}
    for turn in _wrapped_quote_turns(lines, occupied, named, structural):
        turns.append(turn)
        if len(turns) > MAX_SUGGESTIONS:
            raise ValueError('Choose a smaller original text for dialogue review.')
    turns.sort(key=lambda turn: turn.start)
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
        selected.setdefault(turn.line, []).append((role, turn))

    lines, expected = [], []
    source_lines = _lines(source)
    consumed_through = 0
    for index, raw in enumerate(source_lines, 1):
        if index <= consumed_through:
            continue
        content = raw.rstrip('\r\n')
        ending = raw[len(content):]
        separator = ending or '\n'
        if not content.strip():
            lines.append(raw)
            continue
        reviewed = selected.get(index, ())
        if any(role for role, _ in reviewed):
            # A wrapped proposal is exclusive over its complete paragraph.
            # When approved, emit the joined reading copy and consume only
            # those exact physical source rows. Rejected wraps fall through
            # to ordinary per-line narration, including their original breaks.
            group_raw = ''.join(turn.raw for _, turn in reviewed)
            if '\r' in group_raw or '\n' in group_raw:
                consumed_through = index + len(group_raw.splitlines()) - 1
                final_raw = source_lines[consumed_through - 1]
                ending = final_raw[len(final_raw.rstrip('\r\n')):]
            parts = []
            for role, turn in reviewed:
                if not role:
                    # In a mixed review a rejected wrapped segment remains
                    # literal narration, never a multiline script directive.
                    parts.extend(('Narrator', row.strip())
                                 for row in turn.raw.splitlines() if row.strip())
                    continue
                parts.extend((r, t) for r, t in (
                    ('Narrator', turn.narration_before), (role, turn.spoken),
                    ('Narrator', turn.narration_after)) if t)
        else:
            parts = [('Narrator', content.strip())]
        # Prefix every nonempty row: source brackets, headings, colons, URLs
        # and rejected proposals can never become executable script directives.
        # A quotation may split a source row into several events. Use its
        # original newline style, or a single LF between events at EOF.
        lines.append(separator.join(r + ': ' + t for r, t in parts) + ending)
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

"""Find differences between intended words and an accepted local transcript."""
from difflib import SequenceMatcher
import re
import unicodedata


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LETTER = re.compile(r"[^\W\d_]")
# These are orthographic variants, not sentence dashes or minus signs.
_WORD_PUNCTUATION = str.maketrans({'’': "'", '‘': "'", 'ʼ': "'", '‐': '-', '‑': '-'})
_UKRAINIAN_STRESS = re.compile(r'(?<=[А-Яа-яІіЇїЄєҐґ])\u0301')
_UNSEGMENTED_SCRIPT = re.compile(
    r'[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff'
    r'\ua9e0-\ua9ff\uaa60-\uaa7f\uf900-\ufaff\uff66-\uff9f'
    r'\U0001aff0-\U0001b16f\U00020000-\U0003347f]')
_SCRIPT_LIMIT = 24_000
_WORD_LIMIT = 2_000
_TOKEN_POLL = 256


def _check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError('Word review cancelled.')


class _CancellableMatcher(SequenceMatcher):
    def __init__(self, reference, transcript, cancelled):
        self._cancelled = cancelled
        super().__init__(None, reference, transcript, autojunk=False)

    def find_longest_match(self, *args, **kwargs):
        _check_cancelled(self._cancelled)
        result = super().find_longest_match(*args, **kwargs)
        _check_cancelled(self._cancelled)
        return result


def _normalized(text):
    if type(text) is not str or len(text) > _SCRIPT_LIMIT:
        raise ValueError('Choose an excerpt of at most 24,000 characters for word review.')
    try:
        text.encode('utf-8')
    except UnicodeError:
        raise ValueError('Word review requires valid Unicode text.') from None
    return _UKRAINIAN_STRESS.sub('', unicodedata.normalize('NFC', text)).translate(_WORD_PUNCTUATION)


def _words(text, *, cancelled=lambda: False):
    normalized = _normalized(text)
    _check_cancelled(cancelled)
    words = []
    pos = next_poll = 0
    while pos < len(normalized):
        if pos >= next_poll:
            _check_cancelled(cancelled)
            next_poll = pos + _TOKEN_POLL
        number = _NUMBER.match(normalized, pos)
        if number:
            words.append(number.group())
            pos = number.end()
        elif _LETTER.match(normalized, pos):
            start = pos
            pos += 1
            while pos < len(normalized):
                if pos >= next_poll:
                    _check_cancelled(cancelled)
                    next_poll = pos + _TOKEN_POLL
                char = normalized[pos]
                if _LETTER.match(normalized, pos) or unicodedata.category(char).startswith('M'):
                    pos += 1
                elif (char in "'-" and pos + 1 < len(normalized)
                      and _LETTER.match(normalized, pos + 1)):
                    pos += 2
                else:
                    break
            words.append(normalized[start:pos])
        else:
            pos += 1
        if len(words) > _WORD_LIMIT:
            _check_cancelled(cancelled)
            raise ValueError('Choose an excerpt of at most 2,000 words for review.')
    _check_cancelled(cancelled)
    return tuple(words)


def _characters(normalized, *, cancelled=lambda: False):
    # Keep letters, numbers and their marks. Spaces and punctuation are
    # editorial in this comparison. Marks alone are not reviewable content.
    units = []
    attached = False
    for index, character in enumerate(normalized):
        if index % _TOKEN_POLL == 0:
            _check_cancelled(cancelled)
        category = unicodedata.category(character)[0]
        if category in 'LN':
            units.append(character)
            attached = True
        elif category == 'M' and attached:
            units[-1] += character
        else:
            attached = False
        if len(units) > _WORD_LIMIT:
            _check_cancelled(cancelled)
            raise ValueError('Choose an excerpt of at most 2,000 characters for this comparison.')
    _check_cancelled(cancelled)
    return tuple(units)


def _word_error_alignment(reference, transcript, *, cancelled=lambda: False):
    """Minimum unit-cost word edits and their trace; diagonal, delete, insert ties.

    Keep two cost rows and one byte per cell for backtracking. The existing
    2,000-word caps bound the trace to at most 4,004,001 bytes.
    """
    _check_cancelled(cancelled)
    width = len(transcript) + 1
    trace = bytearray((len(reference) + 1) * width)
    trace[1:width] = b'\x03' * (width - 1)
    previous = list(range(width))
    for i, expected in enumerate(reference, 1):
        _check_cancelled(cancelled)
        offset = i * width
        trace[offset] = 2
        current = [i]
        for j, recognized in enumerate(transcript, 1):
            if expected == recognized:
                current.append(previous[j - 1])
                continue
            diagonal = previous[j - 1] + 1
            deletion = previous[j] + 1
            insertion = current[j - 1] + 1
            if diagonal <= deletion and diagonal <= insertion:
                cost, action = diagonal, 1
            elif deletion <= insertion:
                cost, action = deletion, 2
            else:
                cost, action = insertion, 3
            current.append(cost)
            trace[offset + j] = action
        previous = current
    distance = previous[-1]
    i, j = len(reference), len(transcript)
    reverse = []
    counts = [0, 0, 0, 0]
    while i or j:
        _check_cancelled(cancelled)
        action = trace[i * width + j]
        a, b = i - (action != 3), j - (action != 2)
        if action:
            counts[action] += 1
            # Coalesce adjacent edits of the same kind while walking backward.
            if reverse and reverse[-1][0] == action and reverse[-1][1:3] == (i, j):
                _, _, _, end_i, end_j = reverse[-1]
                reverse[-1] = (action, a, b, end_i, end_j)
            else:
                reverse.append((action, a, b, i, j))
        i, j = a, b
    _check_cancelled(cancelled)
    return (distance, *counts[1:]), tuple(reversed(reverse))


def review_recognized_words(expected, recognized, *, cancelled=lambda: False,
                            allow_empty_reference=False):
    """Review words; explicit empty reference permits scoring known silence only.

    ``differences`` remains the existing reading-order aid. The separate
    ``minimum_edit_differences`` is the exact trace used for S/D/I and WER.
    Neither report is a timestamp alignment or acoustic-quality certification.
    """
    _check_cancelled(cancelled)
    reference = _words(expected, cancelled=cancelled)
    _check_cancelled(cancelled)
    transcript = _words(recognized, cancelled=cancelled)
    _check_cancelled(cancelled)
    if not reference and not (allow_empty_reference is True and expected == ''):
        raise ValueError('Enter the exact words that should have been spoken.')
    normalized_reference = tuple(word.casefold() for word in reference)
    normalized_transcript = tuple(word.casefold() for word in transcript)
    counts, alignment = _word_error_alignment(
        normalized_reference, normalized_transcript, cancelled=cancelled)
    distance, substitutions, deletions, insertions = counts
    exact_edits = []
    for action, ref_start, text_start, ref_end, text_end in alignment:
        _check_cancelled(cancelled)
        exact_edits.append({'kind': ('replace', 'delete', 'insert')[action - 1],
                            'expected_position': ref_start + 1,
                            'expected': ' '.join(reference[ref_start:ref_end]),
                            'recognized': ' '.join(transcript[text_start:text_end])})
    match = _CancellableMatcher(normalized_reference, normalized_transcript, cancelled)
    _check_cancelled(cancelled)
    edits = []
    for action, ref_start, ref_end, text_start, text_end in match.get_opcodes():
        _check_cancelled(cancelled)
        if action != 'equal':
            edits.append({'kind': action, 'expected_position': ref_start + 1,
                          'expected': ' '.join(reference[ref_start:ref_end]),
                          'recognized': ' '.join(transcript[text_start:text_end])})
    _check_cancelled(cancelled)
    return {'reference_words': len(reference), 'recognized_words': len(transcript),
            'matches': not edits, 'differences': tuple(edits),
            'differences_semantics': 'reading_aid_not_minimum_edit_alignment',
            'minimum_edit_differences': tuple(exact_edits),
            'word_errors': distance, 'substitutions': substitutions,
            'deletions': deletions, 'insertions': insertions,
            'word_error_rate': distance / len(reference) if reference else None}


def review_recognized_text(expected, recognized, *, cancelled=lambda: False):
    """Use character units for scripts where spaces do not reliably mark words."""
    _check_cancelled(cancelled)
    reference_text = _normalized(expected)
    _check_cancelled(cancelled)
    transcript_text = _normalized(recognized)
    _check_cancelled(cancelled)
    if not any(_UNSEGMENTED_SCRIPT.fullmatch(char) and char.isalpha() for char in reference_text):
        return review_recognized_words(expected, recognized, cancelled=cancelled)
    return _review_character_units(reference_text, transcript_text, cancelled=cancelled)


def review_recognized_characters(expected, recognized, *, cancelled=lambda: False,
                                   allow_empty_reference=False):
    """Explicit normalized CER for any script, including Ukrainian and English.

    Use the existing character units (letters/numbers with attached marks),
    NFC, orthographic normalization and case folding; ignore editorial spaces
    and punctuation. This is not a raw Unicode code-point CER. An exact empty
    reference is allowed only for explicitly declared silence; CER is then
    undefined, while inserted character units remain countable.
    """
    _check_cancelled(cancelled)
    reference_text = _normalized(expected)
    _check_cancelled(cancelled)
    transcript_text = _normalized(recognized)
    return _review_character_units(reference_text, transcript_text, cancelled=cancelled,
                                   allow_empty_reference=allow_empty_reference is True and expected == '')


def _review_character_units(reference_text, transcript_text, *, cancelled,
                            allow_empty_reference=False):
    _check_cancelled(cancelled)
    reference = _characters(reference_text, cancelled=cancelled)
    _check_cancelled(cancelled)
    transcript = _characters(transcript_text, cancelled=cancelled)
    _check_cancelled(cancelled)
    if not reference and not allow_empty_reference:
        raise ValueError('Enter the exact characters that should have been spoken.')
    counts, alignment = _word_error_alignment(tuple(unit.casefold() for unit in reference),
        tuple(unit.casefold() for unit in transcript), cancelled=cancelled)
    distance, substitutions, deletions, insertions = counts
    edits = tuple({'kind': ('replace', 'delete', 'insert')[action - 1],
                   'expected_position': ref_start + 1,
                   'expected': ''.join(reference[ref_start:ref_end]),
                   'recognized': ''.join(transcript[text_start:text_end])}
                  for action, ref_start, text_start, ref_end, text_end in alignment)
    _check_cancelled(cancelled)
    return {'reference_characters': len(reference), 'recognized_characters': len(transcript),
            'matches': distance == 0, 'differences': edits,
            'character_errors': distance, 'substitutions': substitutions, 'deletions': deletions,
            'insertions': insertions, 'character_error_rate': distance / len(reference) if reference else None}

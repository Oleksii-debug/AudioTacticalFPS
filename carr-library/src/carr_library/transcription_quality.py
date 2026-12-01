"""Find differences between intended words and an accepted local transcript."""
from difflib import SequenceMatcher
import re
import unicodedata


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LETTER = re.compile(r"[^\W\d_]")
# These are orthographic variants, not sentence dashes or minus signs.
_WORD_PUNCTUATION = str.maketrans({'’': "'", '‘': "'", 'ʼ': "'", '‐': '-', '‑': '-'})
_UKRAINIAN_STRESS = re.compile(r'(?<=[А-Яа-яІіЇїЄєҐґ])\u0301')
_SCRIPT_LIMIT = 24_000
_WORD_LIMIT = 2_000


def _check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError('Word review cancelled.')


class _CancellableMatcher(SequenceMatcher):
    """Keep the existing reading-aid algorithm, checking each matching region."""

    def __init__(self, reference, transcript, cancelled):
        self._cancelled = cancelled
        super().__init__(None, reference, transcript, autojunk=False)

    def find_longest_match(self, *args, **kwargs):
        _check_cancelled(self._cancelled)
        result = super().find_longest_match(*args, **kwargs)
        _check_cancelled(self._cancelled)
        return result


def _words(text):
    if type(text) is not str or len(text) > _SCRIPT_LIMIT:
        raise ValueError('Choose an excerpt of at most 24,000 characters for word review.')
    try:
        text.encode('utf-8')
    except UnicodeError:
        raise ValueError('Word review requires valid Unicode text.') from None
    normalized = _UKRAINIAN_STRESS.sub('', unicodedata.normalize('NFC', text)).translate(_WORD_PUNCTUATION)
    words = []
    pos = 0
    while pos < len(normalized):
        number = _NUMBER.match(normalized, pos)
        if number:
            words.append(number.group())
            pos = number.end()
        elif _LETTER.match(normalized, pos):
            start = pos
            pos += 1
            while pos < len(normalized):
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
            raise ValueError('Choose an excerpt of at most 2,000 words for review.')
    return tuple(words)


def _word_error_counts(reference, transcript, *, cancelled=lambda: False):
    """Minimum unit-cost word edits; ties prefer diagonal, deletion, insertion.

    Only two rows are retained, bounded by the existing word limit.
    """
    _check_cancelled(cancelled)
    previous = [(j, 0, 0, j) for j in range(len(transcript) + 1)]
    for i, expected in enumerate(reference, 1):
        _check_cancelled(cancelled)
        current = [(i, 0, i, 0)]
        for j, recognized in enumerate(transcript, 1):
            cost, substitutions, deletions, insertions = previous[j - 1]
            if expected == recognized:
                current.append(previous[j - 1])
                continue
            diagonal = (cost + 1, substitutions + 1, deletions, insertions)
            cost, substitutions, deletions, insertions = previous[j]
            deletion = (cost + 1, substitutions, deletions + 1, insertions)
            cost, substitutions, deletions, insertions = current[j - 1]
            insertion = (cost + 1, substitutions, deletions, insertions + 1)
            current.append(min((diagonal, deletion, insertion), key=lambda row: row[0]))
        previous = current
    _check_cancelled(cancelled)
    return previous[-1]


def review_recognized_words(expected, recognized, *, cancelled=lambda: False,
                            allow_empty_reference=False):
    """Review words; explicit empty reference permits scoring known silence only."""
    _check_cancelled(cancelled)
    reference = _words(expected)
    _check_cancelled(cancelled)
    transcript = _words(recognized)
    _check_cancelled(cancelled)
    if not reference and not (allow_empty_reference is True and expected == ''):
        raise ValueError('Enter the exact words that should have been spoken.')
    normalized_reference = tuple(word.casefold() for word in reference)
    normalized_transcript = tuple(word.casefold() for word in transcript)
    distance, substitutions, deletions, insertions = _word_error_counts(
        normalized_reference, normalized_transcript, cancelled=cancelled)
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
            'word_errors': distance, 'substitutions': substitutions,
            'deletions': deletions, 'insertions': insertions,
            'word_error_rate': distance / len(reference) if reference else None}

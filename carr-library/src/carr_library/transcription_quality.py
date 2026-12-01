"""Find differences between intended words and an accepted local transcript."""
from difflib import SequenceMatcher
import re
import unicodedata


_WORD = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+(?:['-][^\W\d_]+)*")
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
    normalized = _UKRAINIAN_STRESS.sub('', unicodedata.normalize('NFC', text)).translate(str.maketrans('’ʼ', "''"))
    words = tuple(_WORD.findall(normalized))
    if len(words) > _WORD_LIMIT:
        raise ValueError('Choose an excerpt of at most 2,000 words for review.')
    return words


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
    match = _CancellableMatcher(tuple(word.casefold() for word in reference),
                                tuple(word.casefold() for word in transcript), cancelled)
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
            'matches': not edits, 'differences': tuple(edits)}

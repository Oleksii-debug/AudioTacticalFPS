"""Find differences between intended words and an accepted local transcript."""
from difflib import SequenceMatcher
import re
import unicodedata


_WORD = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+(?:['-][^\W\d_]+)*")
_UKRAINIAN_STRESS = re.compile(r'(?<=[А-Яа-яІіЇїЄєҐґ])\u0301')
_SCRIPT_LIMIT = 24_000
_WORD_LIMIT = 2_000


def _words(text):
    if type(text) is not str or len(text) > _SCRIPT_LIMIT:
        raise ValueError('Choose an excerpt of at most 24,000 characters for word review.')
    normalized = _UKRAINIAN_STRESS.sub('', unicodedata.normalize('NFC', text)).translate(str.maketrans('’ʼ', "''"))
    words = tuple(_WORD.findall(normalized))
    if len(words) > _WORD_LIMIT:
        raise ValueError('Choose an excerpt of at most 2,000 words for review.')
    return words


def review_recognized_words(expected, recognized):
    reference, transcript = _words(expected), _words(recognized)
    if not reference:
        raise ValueError('Enter the exact words that should have been spoken.')
    match = SequenceMatcher(None, tuple(word.casefold() for word in reference),
                            tuple(word.casefold() for word in transcript), autojunk=False)
    edits = []
    for action, ref_start, ref_end, text_start, text_end in match.get_opcodes():
        if action != 'equal':
            edits.append({'kind': action, 'expected_position': ref_start + 1,
                          'expected': ' '.join(reference[ref_start:ref_end]),
                          'recognized': ' '.join(transcript[text_start:text_end])})
    return {'reference_words': len(reference), 'recognized_words': len(transcript),
            'matches': not edits, 'differences': tuple(edits)}

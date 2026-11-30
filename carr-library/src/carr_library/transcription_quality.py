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


def _word_error_counts(reference, transcript):
    """Minimum unit-cost word edits; ties prefer diagonal, deletion, insertion.

    Only two rows are retained, bounded by the existing word limit.
    """
    previous = [(j, 0, 0, j) for j in range(len(transcript) + 1)]
    for i, expected in enumerate(reference, 1):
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
    return previous[-1]


def review_recognized_words(expected, recognized):
    reference, transcript = _words(expected), _words(recognized)
    if not reference:
        raise ValueError('Enter the exact words that should have been spoken.')
    normalized_reference = tuple(word.casefold() for word in reference)
    normalized_transcript = tuple(word.casefold() for word in transcript)
    distance, substitutions, deletions, insertions = _word_error_counts(
        normalized_reference, normalized_transcript)
    match = SequenceMatcher(None, normalized_reference, normalized_transcript, autojunk=False)
    edits = []
    for action, ref_start, ref_end, text_start, text_end in match.get_opcodes():
        if action != 'equal':
            edits.append({'kind': action, 'expected_position': ref_start + 1,
                          'expected': ' '.join(reference[ref_start:ref_end]),
                          'recognized': ' '.join(transcript[text_start:text_end])})
    return {'reference_words': len(reference), 'recognized_words': len(transcript),
            'matches': not edits, 'differences': tuple(edits),
            'word_errors': distance, 'substitutions': substitutions,
            'deletions': deletions, 'insertions': insertions,
            'word_error_rate': distance / len(reference)}

"""Independent diagnostic adapter for wrapped source spans, not product code.

The original literal-substring score is immutable. A future paired diagnostic
may report these normalized offsets separately, using the same LitBank
whitespace/curly-quote normalization and unchanged exact-span gold scorer.
No gold is loaded by this module; no fuzzy matching or punctuation repair.
"""
from bisect import bisect_left
import unittest

_TRANSLATION = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"'})


def norm(text):
    return ''.join(c for c in text.translate(_TRANSLATION) if not c.isspace())


class NormalizedSource:
    def __init__(self, source):
        self.source = source
        self.key = norm(source)
        self.positions = [i for i, c in enumerate(source) if not c.isspace()]
        if len(self.key) != len(self.positions):
            raise ValueError('Normalization is not coordinate preserving.')

    def spoken_span(self, start, end, raw, spoken):
        """Return unique normalized span or None, with exact raw authority."""
        if not (type(start) is int and type(end) is int
                and 0 <= start < end <= len(self.source)
                and self.source[start:end] == raw):
            raise ValueError('Invalid raw source authority.')
        lo = bisect_left(self.positions, start)
        hi = bisect_left(self.positions, end)
        if self.key[lo:hi] != norm(raw):
            raise ValueError('Raw normalized source mismatch.')
        needle = norm(spoken)
        if not needle:
            return None
        at = self.key.find(needle, lo, hi)
        if at < 0 or self.key.find(needle, at + 1, hi) >= 0:
            return None
        stop = at + len(needle)
        first, last = self.positions[at], self.positions[stop - 1] + 1
        if not (start <= first < last <= end
                and norm(self.source[first:last]) == needle):
            raise ValueError('Nonreversible normalized prediction.')
        return at, stop


class TestNormalizedSource(unittest.TestCase):
    def check(self, source, raw, spoken, expected):
        index = NormalizedSource(source)
        start = source.index(raw)
        self.assertEqual(index.spoken_span(start, start + len(raw), raw, spoken), expected)

    def test_literal_unchanged(self):
        self.check('“Go now!” she asked.', '“Go now!” she asked.', 'Go now!', (1, 7))

    def test_lf(self):
        self.check('“Go\nnow!” she asked.', '“Go\nnow!” she asked.', 'Go now!', (1, 7))

    def test_crlf_and_prefix(self):
        self.check('A.\r\n“Go\r\n  now!” she asked.', '“Go\r\n  now!” she asked.', 'Go now!', (3, 9))

    def test_ukrainian_and_lexical_apostrophe(self):
        self.check('«Пам’ятаю\r\nце!» — сказала Оля.', '«Пам’ятаю\r\nце!» — сказала Оля.', "Пам'ятаю це!", (1, 12))

    def test_no_punctuation_repair(self):
        raw = 'Оля сказала: «Так\nі буде».'
        self.check(raw, raw, 'Так і буде.', None)

    def test_repeated_normalized_phrase_abstains(self):
        raw = 'Go now! “Go\nnow!” she said.'
        self.check(raw, raw, 'Go now!', None)

    def test_no_fuzzy_or_case_matching(self):
        raw = '“Go\nnow!” she said.'
        self.check(raw, raw, 'go now!', None)
        self.check(raw, raw, 'Go soon!', None)
        self.check(raw, raw, '  \n ', None)

    def test_no_outside_raw_authority(self):
        source = 'Go now! “Stay.”'
        self.check(source, '“Stay.”', 'Go now!', None)
        idx = NormalizedSource(source)
        with self.assertRaises(ValueError):
            idx.spoken_span(0, 3, 'bad', 'Go')
        with self.assertRaises(ValueError):
            idx.spoken_span(-1, 3, 'bad', 'Go')
        with self.assertRaises(ValueError):
            idx.spoken_span(0, len(source) + 1, source, 'Go')


if __name__ == '__main__':
    unittest.main()

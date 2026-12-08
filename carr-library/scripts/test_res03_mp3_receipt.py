import unittest
from res03_mp3_receipt import require_exact_mp3_geometry


class Mp3ReceiptTests(unittest.TestCase):
    def row(self, stage, **changes):
        value = dict(stage=stage, expected_rate=24000, expected_channels=2,
                     master_frames=144001, decoded_rate=24000, decoded_channels=2,
                     decoded_frames=144001, exact=True)
        value.update(changes)
        return value

    def test_exact(self):
        require_exact_mp3_geometry([self.row('a'), self.row('b')], ['a', 'b'])

    def test_empty(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([], [])

    def test_missing(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([self.row('a')], ['a', 'b'])

    def test_duplicate(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([self.row('a'), self.row('a')], ['a', 'b'])

    def test_reordered(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([self.row('b'), self.row('a')], ['a', 'b'])

    def test_added_or_missing_frames(self):
        for count in (144047, 144000):
            with self.subTest(count=count), self.assertRaisesRegex(AssertionError, 'gapless geometry mismatch'):
                require_exact_mp3_geometry([self.row('a', decoded_frames=count)], ['a'])

    def test_rate_or_channel_mismatch(self):
        for change in (dict(decoded_rate=48000), dict(decoded_channels=1)):
            with self.subTest(change=change), self.assertRaisesRegex(AssertionError, 'gapless geometry mismatch'):
                require_exact_mp3_geometry([self.row('a', **change)], ['a'])


if __name__ == '__main__':
    unittest.main()

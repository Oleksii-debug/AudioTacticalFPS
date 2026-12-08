import unittest
from res03_mp3_receipt import require_exact_mp3_geometry


class Mp3ReceiptTests(unittest.TestCase):
    def row(self, stage, **changes):
        value = dict(stage=stage, expected_rate=24000, expected_channels=2,
                     master_frames=144001, decoded_rate=24000, decoded_channels=2,
                     decoded_frames=144001, frame_delta=0, exact=True, run_key="render-" + stage)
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

    def test_nonpositive_geometry(self):
        for count in (0, -1):
            with self.subTest(count=count), self.assertRaises(AssertionError):
                require_exact_mp3_geometry([self.row('a', master_frames=count, decoded_frames=count)], ['a'])

    def test_noninteger_geometry(self):
        for value in (True, 144001.0, '144001'):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                require_exact_mp3_geometry([self.row('a', master_frames=value, decoded_frames=value)], ['a'])

    def test_nonpositive_rate_or_channels(self):
        for changes in (dict(expected_rate=0, decoded_rate=0),
                        dict(expected_channels=0, decoded_channels=0)):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                require_exact_mp3_geometry([self.row('a', **changes)], ['a'])

    def test_contradictory_receipt(self):
        for changes in (dict(exact=False), dict(exact=1), dict(frame_delta=1),
                        dict(frame_delta=False)):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                require_exact_mp3_geometry([self.row('a', **changes)], ['a'])

    def test_missing_diagnostic_field(self):
        for field in ('exact', 'frame_delta', 'decoded_frames', 'stage'):
            row = self.row('a')
            del row[field]
            with self.subTest(field=field), self.assertRaises(AssertionError):
                require_exact_mp3_geometry([row], ['a'])

    def test_duplicate_expected_stage(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([self.row('a'), self.row('a')], ['a', 'a'])

    def test_receipt_bound_to_run_keys(self):
        require_exact_mp3_geometry([self.row('a'), self.row('b')], ['a', 'b'],
                                   expected_run_keys=['render-a', 'render-b'])

    def test_stale_run_key(self):
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([self.row('a', run_key='old')], ['a'],
                                       expected_run_keys=['render-a'])

    def test_missing_run_key(self):
        row = self.row('a')
        del row['run_key']
        with self.assertRaises(AssertionError):
            require_exact_mp3_geometry([row], ['a'], expected_run_keys=['render-a'])


if __name__ == '__main__':
    unittest.main()

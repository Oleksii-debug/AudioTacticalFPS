import tempfile
import unittest
import wave
from pathlib import Path

from res03_stem_receipt import require_dialogue_pan, require_episode_stems, require_stem_support


class StemReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.timeline = {'lines': [{'role': 'A', 'start_frame': 0, 'end_frame': 4},
                                   {'role': 'B', 'start_frame': 6, 'end_frame': 10},
                                   {'role': 'A', 'start_frame': 12, 'end_frame': 16}],
                         'chapters': [{'start_frame': 0, 'end_frame': 10},
                                      {'start_frame': 10, 'end_frame': 20}],
                         'scenes': [{'clips': [{'track': 'sfx', 'start_frame': 1, 'frames': 2}]},
                                    {'clips': []}]}
        self.labels = {'a.wav': 'A (pre-master)', 'b.wav': 'B (pre-master)',
                       'm.wav': 'Music (dry) (pre-master)', 's.wav': 'Clip track: sfx (pre-master)'}
        self.receipt = {'stem_labels': self.labels, 'stem_names': list(self.labels)}
        for name, points in [('a.wav', [0, 3, 12]), ('b.wav', [7]), ('m.wav', [8]), ('s.wav', [2])]:
            self.write(name, points)

    def write(self, name, points, frames=20, rate=24000):
        data = bytearray(frames * 4)
        for frame in points:
            data[4 * frame:4 * frame + 4] = b'\x01\x00\xff\xff'
        with wave.open(str(self.root / name), 'wb') as audio:
            audio.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
            audio.writeframes(data)

    def verify(self):
        return require_episode_stems(self.root, self.receipt, self.timeline, 24000, 20)

    def test_correct(self):
        self.assertEqual(self.verify(), {'A (pre-master)': 2, 'B (pre-master)': 1,
                                        'Music (dry) (pre-master)': 1, 'Clip track: sfx (pre-master)': 1})

    def test_swapped_labels(self):
        self.labels['a.wav'], self.labels['b.wav'] = self.labels['b.wav'], self.labels['a.wav']
        with self.assertRaises(AssertionError): self.verify()

    def test_missing_dialogue(self):
        self.write('a.wav', [0])
        with self.assertRaisesRegex(AssertionError, 'Silent'): self.verify()

    def test_contamination(self):
        self.write('a.wav', [0, 7, 12])
        with self.assertRaisesRegex(AssertionError, 'outside'): self.verify()

    def test_moved_reaction(self):
        self.write('s.wav', [4])
        with self.assertRaises(AssertionError): self.verify()

    def test_music_tail(self):
        self.write('m.wav', [8, 19])
        with self.assertRaisesRegex(AssertionError, 'outside'): self.verify()

    def test_duplicate_inventory(self):
        self.receipt['stem_names'].append('a.wav')
        with self.assertRaisesRegex(AssertionError, 'inventory'): self.verify()

    def test_wrong_geometry(self):
        self.write('b.wav', [7], rate=22050)
        with self.assertRaisesRegex(AssertionError, 'geometry'): self.verify()

    def test_overlapping_intervals(self):
        with self.assertRaisesRegex(AssertionError, 'overlapping'):
            require_stem_support(self.root / 'a.wav', 24000, 20, [(0, 4), (3, 5)])

    def test_long_interval_chunk_boundary(self):
        self.write('long.wav', [65536], frames=65540)
        self.assertEqual(require_stem_support(self.root / 'long.wav', 24000, 65540, [(0, 65537)]), 1)


    def test_three_dialogue_roles_and_exact_pcm_placement(self):
        self.timeline['lines'].append({'role': 'C', 'start_frame': 17, 'end_frame': 19})
        self.labels['c.wav'] = 'C (pre-master)'
        self.receipt['stem_names'].append('c.wav')
        placements = {'A': 'left', 'B': 'right', 'C': 'center'}

        def write_pan(name, points, pair):
            data = bytearray(20 * 4)
            for frame in points:
                data[frame * 4:frame * 4 + 4] = pair
            with wave.open(str(self.root / name), 'wb') as audio:
                audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
                audio.writeframes(data)

        write_pan('a.wav', [0, 3, 12], b'\x01\x00\x00\x00')
        write_pan('b.wav', [7], b'\x00\x00\xff\xff')
        write_pan('c.wav', [17], b'\xff\xff\xff\xff')
        self.assertEqual(require_episode_stems(self.root, self.receipt, self.timeline,
                                              24000, 20, dialogue_roles=3)['C (pre-master)'], 1)
        self.assertEqual(require_dialogue_pan(self.root, self.receipt, self.timeline, 24000, 20, placements),
                         {'A': {'placement': 'left', 'intervals': 2},
                          'B': {'placement': 'right', 'intervals': 1},
                          'C': {'placement': 'center', 'intervals': 1}})
        for name, points, wrong in [('a.wav', [0, 3, 12], b'\x01\x00\x01\x00'),
                                     ('b.wav', [7], b'\x01\x00\x00\x00'),
                                     ('c.wav', [17], b'\x01\x00\x02\x00')]:
            with self.subTest(name=name):
                original = (self.root / name).read_bytes()
                write_pan(name, points, wrong)
                with self.assertRaisesRegex(AssertionError, 'placement'):
                    require_dialogue_pan(self.root, self.receipt, self.timeline, 24000, 20, placements)
                (self.root / name).write_bytes(original)
        write_pan('c.wav', [], b'\x00\x00\x00\x00')
        with self.assertRaisesRegex(AssertionError, 'Silent'):
            require_dialogue_pan(self.root, self.receipt, self.timeline, 24000, 20, placements)


if __name__ == '__main__':
    unittest.main()

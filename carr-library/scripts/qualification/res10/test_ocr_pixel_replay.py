import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from ocr_pixel_replay import verify_images, replay, sha


class PixelBinding(unittest.TestCase):
    def fixture(self):
        data = {'r/line-images/0-0-0.png': b'clean', 'r/line-images/0-0-1.png': b'blur'}
        rows = [dict(font='F', line=0, degraded=degraded, model=m, expected='Ґ',
                     image_sha256=sha(data[f'r/line-images/0-0-{int(degraded)}.png']), raw='Ґ\n')
                for degraded in (False, True) for m in ('ukr', 'ukr_res10')]
        return data, rows

    def verify(self, data, rows):
        b = io.BytesIO()
        with ZipFile(b, 'w') as z:
            for k, v in data.items(): z.writestr(k, v)
        with ZipFile(b) as z:
            return verify_images(z, 'r', rows, ('F',), (0,), ('ukr', 'ukr_res10'))

    def test_exact_binding(self):
        data, rows = self.fixture()
        self.assertEqual(len(self.verify(data, rows)), 4)

    def test_swapped_pixels_same_multiset(self):
        data, rows = self.fixture()
        a, b = data
        data[a], data[b] = data[b], data[a]
        with self.assertRaisesRegex(ValueError, 'wrong pixel identity'):
            self.verify(data, rows)

    def test_missing_observation(self):
        data, rows = self.fixture()
        with self.assertRaisesRegex(ValueError, 'unpaired'):
            self.verify(data, rows[:-1])

    def test_duplicate_observation(self):
        data, rows = self.fixture()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.verify(data, rows + rows[:1])

    def test_extra_pixels(self):
        data, rows = self.fixture()
        data['r/line-images/extra.png'] = b'other'
        with self.assertRaisesRegex(ValueError, 'extra or missing'):
            self.verify(data, rows)

    def test_reference_swap(self):
        data, rows = self.fixture()
        rows[1]['expected'] = 'Г'
        with self.assertRaisesRegex(ValueError, 'unpaired'):
            self.verify(data, rows)

    def test_wrong_model_rejected_before_native(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'ukr.traineddata'
            p.write_bytes(b'wrong')
            with patch('ocr_pixel_replay.subprocess.check_output', return_value='tesseract 5.3.4\n'), patch('ocr_pixel_replay.run_native') as run:
                with self.assertRaisesRegex(ValueError, 'model SHA mismatch'):
                    replay(None, 'ukr', 'tesseract 5.3.4', [('r', {'baseline': '0'*64}, [])], p)
                run.assert_not_called()

    def test_wrong_engine_rejected_before_native(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'ukr.traineddata'
            p.write_bytes(b'model')
            with patch('ocr_pixel_replay.subprocess.check_output', return_value='tesseract 5.5.0\n'), patch('ocr_pixel_replay.run_native') as run:
                with self.assertRaisesRegex(ValueError, 'engine mismatch'):
                    replay(None, 'ukr', 'tesseract 5.3.4', [], p)
                run.assert_not_called()

    def test_diagnostic_cannot_claim_exact_replay(self):
        data, rows = self.fixture()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'ukr.traineddata'
            p.write_bytes(b'local')
            obs = self.verify(data, rows)
            with patch('ocr_pixel_replay.subprocess.check_output', return_value='tesseract 5.5.0\n'), patch('ocr_pixel_replay.run_native', return_value='Ґ\n') as run:
                r = replay(type('Z', (), {'read': lambda _, n: data[n]})(), 'ukr', 'tesseract 5.3.4', [('r', {'baseline':'0'*64, 'candidate':'1'*64},obs)], p, diagnostic=True)
                self.assertEqual((r['status'], r['native_calls'], r['observations'], r['raw_equal']), ('DIAGNOSTIC_ONLY',2,2,2))
                self.assertEqual(run.call_count, 2)


if __name__ == '__main__':
    unittest.main()

import hashlib
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from ocr_training_admission import admission, guarded_prepare, native_records, require_font_coverage


def u32(n):
    return struct.pack('<I', n)


def field(raw):
    return u32(len(raw)) + raw


def raster(x=1, blank=False):
    im = Image.new('L', (8, 8), 255)
    if not blank:
        im.putpixel((x, 2), 0)
    stream = io.BytesIO()
    im.save(stream, format='PNG')
    return stream.getvalue()


def record(text, png, vertical=0):
    # Native text2image samples carry one TBOX per label; a label may be a
    # multi-code-point grapheme, tested separately in the corpus contract.
    labels = [c.encode('utf-8') for c in text]
    boxes = struct.pack('<hhhh', 0, 0, 8, 8) * len(labels)
    return (b'\x01' + field(b'') + u32(0) + field(png) + field(b'')
            + field(text.encode('utf-8')) + u32(len(labels)) + boxes
            + u32(len(labels)) + b''.join(field(s) for s in labels) + bytes([vertical]))


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def sample(self, name, rows, expected=None):
        p = self.root / (name + '.lstmf')
        p.write_bytes(u32(len(rows)) + b''.join(record(t, png) for t, png in rows))
        p.with_suffix('.txt').write_text('\n'.join(expected if expected is not None else [t for t, _ in rows])+'\n', encoding='utf-8')
        return p

    def test_native_order_is_not_text_order(self):
        p = self.sample('a', [('б', raster(2)), ('а', raster())], ['а', 'б'])
        self.assertEqual(admission([p])['verdict'], 'PASS')

    def test_cross_sample_conflicting_truth(self):
        p = self.sample('a', [('п’ять', raster())])
        q = self.sample('b', [('пʼять', raster())])
        result = admission([p, q])
        self.assertEqual(result['verdict'], 'FAIL')
        self.assertEqual(len(result['conflicting_rasters']), 1)

    def test_same_raster_same_truth_is_not_conflict(self):
        p = self.sample('a', [('а', raster()), ('а', raster())])
        self.assertEqual(admission([p])['unique_rasters'], 1)
        self.assertEqual(admission([p])['verdict'], 'PASS')

    def test_exact_truth_not_substring(self):
        p = self.sample('a', [('п’ять', raster())], ['пʼять'])
        with self.assertRaisesRegex(ValueError, 'ground truth mismatch'):
            admission([p])

    def test_truncation_and_trailing_bytes(self):
        raw = u32(1) + record('a', raster())
        for data in (raw[:-1], raw + b'\0'):
            with self.subTest(data=len(data)), self.assertRaises(ValueError):
                list(native_records(data))

    def test_blank_and_vertical_rejected(self):
        for data in (record('a', raster(blank=True)), record('a', raster(), vertical=1)):
            with self.assertRaises(ValueError):
                list(native_records(u32(1) + data))

    def test_duplicate_and_empty_sample_list(self):
        p = self.sample('a', [('а', raster())])
        for paths in ([], [p, p]):
            with self.assertRaises(ValueError):
                admission(paths)

    def test_pretrainer_guard_preserves_contract(self):
        p = self.sample('a', [('а', raster())])
        donor = (['box'], [p], [{'sample': p.name, 'font': 'Serif', 'size': 10,
                                'lines': 1, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}])
        self.assertEqual(guarded_prepare(lambda *a: donor, 'ukr', ['а'], ['Serif'],
                                        None, None, self.root, font_sizes=(10,)), donor)
        self.assertTrue((self.root/'serialized-admission.json').is_file())

    def test_pretrainer_guard_rejects_conflict_and_keeps_receipt(self):
        p = self.sample('a', [('п’ять', raster()), ('пʼять', raster())])
        with self.assertRaisesRegex(ValueError, 'conflicting exact native'):
            guarded_prepare(lambda *a: ([], [p], []), 'ukr', ['п’ять', 'пʼять'],
                            ['Serif'], None, None, self.root, font_sizes=(10,))
        self.assertIn('FAIL', (self.root/'serialized-admission.json').read_text(encoding='utf-8'))

    def test_pretrainer_guard_rejects_mismatched_receipt(self):
        p = self.sample('a', [('а', raster())])
        with self.assertRaisesRegex(ValueError, 'receipts do not match'):
            guarded_prepare(lambda *a: ([], [p], [{'sample': p.name, 'font': 'Serif',
                                                  'size': 10, 'lines': 1, 'sha256': 'wrong'}]),
                            'ukr', ['а'], ['Serif'], None, None, self.root, font_sizes=(10,))

    @patch('ocr_training_admission.subprocess.check_output', return_value='20-7e 400-45f 490-491 2019')
    def test_font_coverage_exact_missing_modifier_apostrophe(self, run):
        require_font_coverage('test.ttf', ['Ґрунт п’ять'])
        with self.assertRaisesRegex(ValueError, 'U\\+02BC'):
            require_font_coverage('test.ttf', ['пʼять'])
        self.assertEqual(run.call_args.args[0][:5], ['fc-query', '--index', '0', '--format', '%{charset}'])


if __name__ == '__main__':
    unittest.main()

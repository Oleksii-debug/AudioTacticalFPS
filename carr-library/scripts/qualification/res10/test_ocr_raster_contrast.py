import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from ocr_raster_contrast import contrast_receipt, main, raster_identity


class RasterContrastTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a = self.root / 'a.png'
        self.b = self.root / 'b.tif'
        self.c = self.root / 'c.png'
        im = Image.new('L', (8, 8), 255)
        im.putpixel((1, 1), 0)
        im.save(self.a)
        im.convert('1').save(self.b)
        im.putpixel((2, 1), 0)
        im.save(self.c)

    def test_metadata_and_encoding_are_not_raster_differences(self):
        self.assertNotEqual(self.a.read_bytes(), self.b.read_bytes())
        self.assertEqual(raster_identity(self.a), raster_identity(self.b))

    def test_collision_detected_without_normalizing_unicode(self):
        receipt = contrast_receipt({'п’ять': self.a, 'пʼять': self.b, "п'ять": self.c})
        self.assertEqual(receipt['verdict'], 'FAIL')
        self.assertEqual(receipt['unique_rasters'], 2)
        self.assertEqual(receipt['collisions'], [['п’ять', 'пʼять']])

    def test_distinct_rasters_only_pass_necessary_precondition(self):
        receipt = contrast_receipt({'Ґ': self.a, 'Г': self.c})
        self.assertEqual(receipt['verdict'], 'PASS')
        self.assertEqual(receipt['scope'], 'EXACT_RASTER_DISTINCTNESS_ONLY')

    def test_invalid_ground_truth_rejected(self):
        for variants in ({}, {'Ґ': self.a}, {'а': self.a, 'аб': self.b},
                         {'Ґа': self.a, 'Гб': self.b}, {'\n': self.a, ' ': self.b},
                         {'': self.a, ' ': self.b}):
            with self.subTest(variants=variants), self.assertRaises(ValueError):
                contrast_receipt(variants)

    def test_uniform_raster_rejected(self):
        Image.new('L', (8, 8), 255).save(self.a)
        with self.assertRaises(ValueError):
            raster_identity(self.a)

    def test_multiframe_and_color_rejected(self):
        im = Image.new('L', (8, 8), 255)
        im.putpixel((1, 1), 0)
        im.save(self.b, save_all=True, append_images=[im])
        with self.assertRaises(ValueError):
            raster_identity(self.b)
        im.convert('RGB').save(self.a)
        with self.assertRaises(ValueError):
            raster_identity(self.a)

    def cli(self, payload):
        manifest = self.root / 'manifest.json'
        manifest.write_text(payload, encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            status = main([str(manifest)])
        return status, out.getvalue()

    def test_cli_pass_and_fail(self):
        for second, expected in [('c.png', 0), ('b.tif', 1)]:
            status, out = self.cli(json.dumps({'Ґ': 'a.png', 'Г': second}))
            self.assertEqual(status, expected)
            self.assertEqual(json.loads(out)['verdict'], 'FAIL' if expected else 'PASS')

    def test_cli_duplicate_keys_and_invalid_paths(self):
        for payload in ('{"Ґ":"a.png","Ґ":"b.tif","Г":"c.png"}',
                        json.dumps({'Ґ': '../a.png', 'Г': 'c.png'}),
                        json.dumps({'Ґ': str(self.a), 'Г': 'c.png'}),
                        json.dumps({'Ґ': 'missing.png', 'Г': 'c.png'}),
                        '[]'):
            with self.subTest(payload=payload):
                self.assertEqual(self.cli(payload)[0], 2)


if __name__ == '__main__':
    unittest.main()

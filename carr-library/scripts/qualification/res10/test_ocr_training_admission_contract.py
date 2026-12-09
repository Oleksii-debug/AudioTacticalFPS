"""Native corpus authority and wrapper lifecycle regressions."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from ocr_training_admission import guarded_prepare, native_records


def field(raw):
    return struct.pack('<I', len(raw)) + raw


def sample_bytes(text, *, labels=None, boxes=None, pixel=1):
    image = Image.new('L', (16, 8), 255)
    image.putpixel((pixel, 1), 0)
    png = io.BytesIO()
    image.save(png, format='PNG')
    labels = [c.encode('utf-8') for c in text] if labels is None else labels
    count = len(labels) if boxes is None else boxes
    coords = struct.pack('<hhhh', 0, 0, 8, 8) * count
    return (struct.pack('<I', 1) + b'\x01' + field(b'') + struct.pack('<i', 0)
            + field(png.getvalue()) + field(b'ukr') + field(text.encode('utf-8'))
            + struct.pack('<I', count) + coords + struct.pack('<I', len(labels))
            + b''.join(field(label) for label in labels) + b'\x00')


class NativeAuthorityTests(unittest.TestCase):
    def test_exact_unicode_box_text_must_equal_transcription(self):
        raw = sample_bytes('п’ять', labels=[c.encode() for c in 'пʼять'])
        with self.assertRaisesRegex(ValueError, 'box.*text|label'):
            list(native_records(raw))

    def test_box_count_must_equal_text_count(self):
        raw = sample_bytes('Ґа', boxes=1)
        with self.assertRaisesRegex(ValueError, 'box|label'):
            list(native_records(raw))

    def test_box_text_cannot_be_absent_for_boxed_training_corpus(self):
        raw = sample_bytes('Ґа', labels=[])
        with self.assertRaisesRegex(ValueError, 'box|label'):
            list(native_records(raw))

    def test_box_text_requires_utf8(self):
        raw = sample_bytes('Ґ', labels=[b'\xff'])
        with self.assertRaises(ValueError):
            list(native_records(raw))

    def test_grapheme_box_text_may_contain_multiple_code_points(self):
        raw = sample_bytes('ї\u0308ґ', labels=['ї\u0308'.encode(), 'ґ'.encode()])
        records = list(native_records(raw))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0][1], 'ї\u0308ґ')


class CorpusAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def donor(self, rows):
        samples, receipts = [], []
        for i, (text, font, size) in enumerate(rows):
            p = self.root / f'part-{i}.lstmf'
            p.write_bytes(sample_bytes(text, pixel=i + 1))
            p.with_suffix('.txt').write_text(text + '\n', encoding='utf-8')
            samples.append(p)
            receipts.append({'sample': p.name, 'font': font, 'size': size, 'lines': 1,
                             'sha256': hashlib.sha256(p.read_bytes()).hexdigest()})
        return [], samples, receipts

    def prepare(self, donor, *, lines=('Ґ', 'Г'), fonts=('Serif',), sizes=(10,)):
        return guarded_prepare(lambda *a, **k: donor, 'ukr', list(lines), tuple(fonts),
                               self.root / 'base.traineddata', self.root / 'lstm.train',
                               self.root, font_sizes=sizes)

    def test_self_consistent_partial_corpus_is_rejected(self):
        donor = self.donor([('Ґ', 'Serif', 10)])
        with self.assertRaisesRegex(ValueError, 'corpus|coverage'):
            self.prepare(donor)
        receipt = json.loads((self.root / 'serialized-admission.json').read_text())
        self.assertEqual(receipt['verdict'], 'FAIL')

    def test_missing_font_size_group_is_rejected(self):
        donor = self.donor([('Ґ', 'Serif', 10), ('Г', 'Serif', 10)])
        with self.assertRaisesRegex(ValueError, 'corpus|coverage'):
            self.prepare(donor, sizes=(10, 14))

    def test_unexpected_font_is_rejected(self):
        donor = self.donor([('Ґ', 'Substituted', 10), ('Г', 'Substituted', 10)])
        with self.assertRaisesRegex(ValueError, 'corpus|coverage'):
            self.prepare(donor)

    def test_repeated_line_does_not_replace_missing_line(self):
        donor = self.donor([('Ґ', 'Serif', 10), ('Ґ', 'Serif', 10)])
        with self.assertRaisesRegex(ValueError, 'corpus|coverage'):
            self.prepare(donor)

    def test_missing_font_metadata_is_rejected(self):
        donor = self.donor([('Ґ', 'Serif', 10), ('Г', 'Serif', 10)])
        del donor[2][0]['font']
        with self.assertRaisesRegex(ValueError, 'corpus|coverage'):
            self.prepare(donor)

    def test_complete_reordered_corpus_preserves_donor_contract(self):
        donor = self.donor([('Г', 'Serif', 14), ('Ґ', 'Serif', 10),
                            ('Ґ', 'Serif', 14), ('Г', 'Serif', 10)])
        actual = self.prepare(donor, sizes=(10, 14))
        self.assertIs(actual[1], donor[1])
        receipt = json.loads((self.root / 'serialized-admission.json').read_text())
        self.assertEqual(receipt['verdict'], 'PASS')
        self.assertTrue(receipt['corpus_coverage_match'])

    def test_invalid_native_labels_leave_failure_receipt(self):
        donor = self.donor([('Ґ', 'Serif', 10)])
        p = donor[1][0]
        p.write_bytes(sample_bytes('Ґ', labels=['Г'.encode()]))
        with self.assertRaisesRegex(ValueError, 'box text'):
            self.prepare(donor, lines=('Ґ',))
        receipt = json.loads((self.root / 'serialized-admission.json').read_text())
        self.assertEqual(receipt['verdict'], 'FAIL')
        self.assertIn('box text', receipt['reason'])

    def test_receipt_is_not_overwritten_on_repeated_preparation(self):
        donor = self.donor([('Ґ', 'Serif', 10), ('Г', 'Serif', 10)])
        self.prepare(donor)
        path = self.root / 'serialized-admission.json'
        original = path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.prepare(donor)
        self.assertEqual(path.read_bytes(), original)


class WrapperLifecycleTests(unittest.TestCase):
    def wrapper(self, callback):
        prepare = lambda *a, **k: None
        line_main = lambda: None
        configure = lambda lang: None
        context = SimpleNamespace(line=SimpleNamespace(prepare_samples=prepare, main=line_main),
                                  coverage=SimpleNamespace(configure=configure, main=callback))
        corpus = SimpleNamespace(FONT_SIZE=(10, 14))
        path = Path(__file__).with_name('ocr_context_admitted.py')
        with patch.dict(sys.modules, {'ocr_charset_context_probe': context,
                                     'ocr_charset_corpus': corpus}):
            spec = importlib.util.spec_from_file_location('res10_wrapper_under_test', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return module, context, prepare, line_main, configure

    def test_training_failure_restores_entry_points(self):
        def fail():
            raise RuntimeError('synthetic donor failure')
        module, context, prepare, line_main, configure = self.wrapper(fail)
        with patch.object(sys, 'argv', ['probe', 'train']):
            with self.assertRaisesRegex(RuntimeError, 'synthetic donor'):
                module.main()
        self.assertIs(context.line.prepare_samples, prepare)
        self.assertIs(context.line.main, line_main)
        self.assertIs(context.coverage.configure, configure)

    def test_prepare_only_restores_arguments_and_entry_points(self):
        module, context, prepare, line_main, configure = self.wrapper(lambda: context.line.main())
        argv = ['probe', 'prepare-only', '--lang', 'ukr']
        original = list(argv)
        with patch.object(sys, 'argv', argv):
            module.main()
            self.assertEqual(sys.argv, original)
        self.assertEqual(argv, original)
        self.assertIs(context.line.prepare_samples, prepare)
        self.assertIs(context.line.main, line_main)
        self.assertIs(context.coverage.configure, configure)

    def test_wrapper_binds_donor_sizes_before_optimizer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            p = root / 'train.lstmf'
            p.write_bytes(sample_bytes('Ґ'))
            p.with_suffix('.txt').write_text('Ґ\n', encoding='utf-8')
            donor = ([], [p], [{'sample': p.name, 'font': 'Serif', 'size': 10,
                                'lines': 1, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}])
            optimizer = []

            def train():
                context.line.prepare_samples('ukr', ['Ґ'], ['Serif'], None, None, root)
                optimizer.append('optimizer reached')

            module, context, _, _, _ = self.wrapper(train)
            context.line.prepare_samples = lambda *a, **k: donor
            with patch.object(sys, 'argv', ['probe', 'train']):
                with self.assertRaisesRegex(ValueError, 'corpus coverage'):
                    module.main()
            self.assertEqual(optimizer, [])
            receipt = json.loads((root / 'serialized-admission.json').read_text())
            self.assertFalse(receipt['corpus_coverage_match'])
            self.assertEqual(receipt['corpus_coverage']['expected_groups'], 2)


if __name__ == '__main__':
    unittest.main()

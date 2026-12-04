import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch
import audit


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.first = {key: ('a\n\nb', 'x\n\ny') for key in audit.KEYS}
        self.repeat = dict(self.first)

    def test_exact_repeat(self):
        result = audit.compare(self.first, self.repeat)
        self.assertEqual(len(result['same']), 64)
        self.assertEqual(result['changed'], [])

    def test_changed_review_not_inherited(self):
        key = ('en-uk', 'Q004')
        self.repeat[key] = ('a\n\nb', 'new')
        result = audit.compare(self.first, self.repeat)
        self.assertEqual(result['changed'], ['en-uk/Q004'])
        self.assertEqual(result['paragraph_loss'], ['en-uk/Q004'])
        self.assertEqual(next(x for x in result['material'] if x['pair'] == 'en-uk/Q004')['review'], 'REVIEW_REQUIRED')

    def test_missing_pair(self):
        del self.repeat['uk-en', 'Q001']
        with self.assertRaisesRegex(ValueError, 'inventory'):
            audit.compare(self.first, self.repeat)

    def test_source_change(self):
        self.repeat['en-uk', 'Q001'] = ('different', 'x')
        with self.assertRaisesRegex(ValueError, 'source mismatch'):
            audit.compare(self.first, self.repeat)

    def test_paragraphs(self):
        for value, count in [('', 0), ('a\n\nb', 2), ('a\r\n \r\nb', 2), ('a\nb', 1), ('\n\na\n\n', 1), ('a\n\n\nb', 2)]:
            with self.subTest(value=value):
                self.assertEqual(audit.paragraphs(value), count)

    def test_wrong_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.zip'
            path.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'digest'):
                audit.read_archive(path, True)

    def test_wrong_inventory_even_with_matching_digest(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.zip'
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('extra', 'not evidence')
            with patch.object(audit, 'REPEAT', hashlib.sha256(path.read_bytes()).hexdigest()):
                with self.assertRaisesRegex(ValueError, 'inventory'):
                    audit.read_archive(path, True)

    def test_fresh_output_required(self):
        # The CLI must never overwrite an existing report.
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'result.json'
            path.write_text('old')
            with patch.object(audit, 'read_archive', return_value=(self.first, {})), patch('sys.argv', ['audit.py', 'a', 'b', str(path)]):
                with self.assertRaises(FileExistsError):
                    audit.main()
            self.assertEqual(path.read_text(), 'old')


if __name__ == '__main__':
    unittest.main()

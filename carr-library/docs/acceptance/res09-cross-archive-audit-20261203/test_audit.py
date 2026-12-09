import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import audit

ROOT = Path(__file__).resolve().parent.parent
H = ROOT / 'res09-hplt-actual80.zip'
Q = ROOT / 'res09-qwen-actual78.zip'

class ArchiveAuditTests(unittest.TestCase):
    def test_hplt_exports(self):
        r, _ = audit.hplt(H)
        self.assertEqual((r['pairs'], r['exports'], r['chunks'], r['posts']), (80, 18, 420, 88))

    def test_qwen_receipts(self):
        r, _ = audit.qwen(Q)
        self.assertEqual((r['pairs'], r['inventory'], r['calls']), (78, 265, 87))

    def test_cross_model(self):
        r = audit.main(H, Q)
        self.assertEqual(r['cross_engine_source_matches'], 78)
        self.assertEqual(r['quality'], 'NOT_CERTIFIED')

    def test_tampered_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'bad.zip'
            p.write_bytes(H.read_bytes() + b'X')
            with self.assertRaisesRegex(ValueError, 'archive digest'):
                audit.hplt(p)

    def test_wrong_hash_and_length(self):
        with zipfile.ZipFile(H) as z:
            name = 'actual-runtime/original-pairs.log'
            data = z.read(name)
            for receipt in ({'bytes': len(data)-1, 'sha256': audit.sha(data)}, {'bytes': len(data), 'sha256': '0'*64}):
                with self.subTest(receipt=receipt), self.assertRaises(ValueError):
                    audit.verify_entry(z, name, receipt)

    def test_changed_source_or_derivative(self):
        _, pairs = audit.hplt(H)
        for field in ('source', 'derivative'):
            row = dict(pairs['en-uk', 'Q001'])
            row[field] += 'X'
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.verify_pair(row)

    def test_duplicate_archive_member(self):
        import warnings
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'duplicate.zip'
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                with zipfile.ZipFile(p, 'w') as z:
                    z.writestr('x', 'first'); z.writestr('x', 'second')
            with self.assertRaisesRegex(ValueError, 'duplicate member'):
                audit.archive(p, audit.sha(p.read_bytes()))

if __name__ == '__main__':
    unittest.main()

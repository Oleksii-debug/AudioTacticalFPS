from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
import unittest
from zipfile import ZipFile, ZipInfo
from extract_msvc import admit, DLL

DATA = b'synthetic CRT bytes only'

class AdmissionTests(unittest.TestCase):
    def run_case(self, names, *, body=DATA, wheel_hash=None, size=len(DATA), member_hash=sha256(DATA).hexdigest(), mode=None):
        with TemporaryDirectory() as d:
            p = Path(d) / 'fixture.whl'
            with ZipFile(p, 'w') as archive:
                for name in names:
                    entry = ZipInfo(name)
                    if mode is not None:
                        entry.create_system = 3
                        entry.external_attr = mode << 16
                    archive.writestr(entry, body)
            digest = sha256(p.read_bytes()).hexdigest()
            return admit(p, wheel_hash or digest, member_hash, size)

    def test_exact(self):
        self.assertEqual(self.run_case([DLL]), DATA)
    def test_wrong_wheel(self):
        with self.assertRaisesRegex(ValueError, 'wheel identity'):
            self.run_case([DLL], wheel_hash='0'*64)
    def test_missing(self):
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.run_case(['elsewhere.dll'])
    def test_case_alias(self):
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.run_case([DLL, DLL.upper()])
    def test_case_only(self):
        with self.assertRaisesRegex(ValueError, 'invalid CRT'):
            self.run_case([DLL.upper()])
    def test_symlink(self):
        with self.assertRaisesRegex(ValueError, 'invalid CRT'):
            self.run_case([DLL], mode=stat.S_IFLNK | 0o777)
    def test_wrong_size(self):
        with self.assertRaisesRegex(ValueError, 'invalid CRT'):
            self.run_case([DLL], size=len(DATA)+1)
    def test_wrong_member_hash(self):
        with self.assertRaisesRegex(ValueError, 'CRT bytes'):
            self.run_case([DLL], member_hash='0'*64)

if __name__ == '__main__':
    unittest.main()

"""Real bounded archive and PE contracts; never downloads or executes a model."""
import importlib.util
import io
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
import urllib.request
import zipfile

PATH = Path(__file__).with_name('observe_hymt_runtime.py')
spec = importlib.util.spec_from_file_location('fixed_hymt_runtime', PATH)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

def archive(rows):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_DEFLATED) as out:
        for name, content in rows:
            out.writestr(name, content)
    return raw.getvalue()

def pe():
    raw = bytearray(1024)
    raw[:2] = b'MZ'
    struct.pack_into('<I', raw, 0x3c, 0x80)
    raw[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', raw, 0x84, 0x8664, 1, 7, 0, 0, 240, 2)
    struct.pack_into('<H', raw, 0x98, 0x20b)
    struct.pack_into('<Q', raw, 0x98 + 24, 0x140000000)
    struct.pack_into('<I', raw, 0x98 + 108, 16)
    struct.pack_into('<II', raw, 0x98 + 112 + 8, 0x1000, 40)
    raw[0x188:0x190] = b'.rdata\0\0'
    struct.pack_into('<IIII', raw, 0x188 + 8, 0x200, 0x1000, 0x200, 0x200)
    struct.pack_into('<IIIII', raw, 0x200, 0, 0, 0, 0x1050, 0)
    raw[0x250:0x25d] = b'KERNEL32.dll\0'
    return bytes(raw)

class Contracts(unittest.TestCase):
    def test_complete_members_and_exclusive_writes(self):
        raw = archive([('licenses/', b''), ('licenses/LICENSE.txt', b'MIT\n'), ('a.bin', b'\x00\xff')])
        members = helper.archive_members(raw)
        self.assertEqual([(str(p), b) for p, b in members],
            [('licenses', None), ('licenses/LICENSE.txt', b'MIT\n'), ('a.bin', b'\x00\xff')])
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'nested' / 'a.bin'
            helper.write_new(path, b'original')
            with self.assertRaises(FileExistsError):
                helper.write_new(path, b'changed')
            self.assertEqual(path.read_bytes(), b'original')

    def test_unsafe_paths_and_reserved_names(self):
        for name in ('../x', '/x', 'a//b', 'a/./b', 'C:/x', 'a\\b', 'a./x', 'con.txt', 'lpt1/file'):
            # ZipInfo normalizes os.sep on Windows before serialization. Exercise
            # the actual forbidden wire name in both original ZIP headers instead.
            wire_name = name.replace('\\', '/')
            raw = archive([(wire_name, b'x')]).replace(wire_name.encode('ascii'), name.encode('ascii'))
            self.assertIn(name.encode('ascii'), raw)
            with self.subTest(name=name), self.assertRaises(ValueError):
                helper.archive_members(raw)

    def test_raw_nul_name_alias_is_refused_before_read(self):
        raw = archive([('a.txt', b'original')]).replace(b'a.txt', b'a\x00txt')
        with zipfile.ZipFile(io.BytesIO(raw)) as source:
            self.assertNotEqual(source.infolist()[0].orig_filename, source.infolist()[0].filename)
        with self.assertRaises(ValueError):
            helper.archive_members(raw)

    def test_case_alias_is_refused(self):
        with self.assertRaises(ValueError):
            helper.archive_members(archive([('A.dll', b'a'), ('a.DLL', b'b')]))

    def test_symlink_and_encrypted_flags_are_refused(self):
        row = zipfile.ZipInfo('link')
        row.create_system = 3
        row.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ValueError):
            helper.archive_members(archive([(row, b'target')]))
        raw = bytearray(archive([('a.txt', b'a')]))
        central = raw.index(b'PK\x01\x02')
        struct.pack_into('<H', raw, 6, 1)
        struct.pack_into('<H', raw, central + 8, 1)
        with self.assertRaises(ValueError):
            helper.archive_members(bytes(raw))

    def test_expansion_and_count_bounds_precede_extraction(self):
        raw = bytearray(archive([('a.txt', b'a')]))
        central = raw.index(b'PK\x01\x02')
        struct.pack_into('<I', raw, central + 24, helper.MAX_FILE + 1)
        with self.assertRaises(ValueError):
            helper.archive_members(bytes(raw))
        with self.assertRaises(ValueError):
            helper.archive_members(archive([(f'f{i}.txt', b'a') for i in range(helper.MAX_FILES + 1)]))

    def test_nonstandard_compression_is_refused(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_BZIP2) as out:
            out.writestr('a.txt', b'content')
        with self.assertRaises(ValueError):
            helper.archive_members(raw.getvalue())

    def test_original_pe_import_table_is_read_passively(self):
        self.assertEqual(helper.pe_imports(pe()), {'machine': 'AMD64', 'bits': 64,
            'timestamp': 7, 'imports': ['KERNEL32.dll'], 'delay_imports': []})

    def test_pe_truncation_machine_and_directory_bounds(self):
        rows = [b'MZ', pe()[:600]]
        raw = bytearray(pe())
        struct.pack_into('<H', raw, 0x84, 0x14c)
        rows.append(bytes(raw))
        raw = bytearray(pe())
        struct.pack_into('<I', raw, 0x98 + 112 + 8, 0xffffffff)
        rows.append(bytes(raw))
        for raw in rows:
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                helper.pe_imports(raw)

    def test_redirect_host_and_credentials_boundary(self):
        for url in ('http://github.com/a', 'https://github.com.evil.test/a',
                    'https://user:secret@github.com/a', 'https://github.com:444/a',
                    'https://github.com/a#fragment'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                helper.checked_url(url)
        original = urllib.request.Request('https://github.com/a',
            headers={'Authorization': 'Bearer synthetic-test-only'})
        redirected = helper.Redirect().redirect_request(original, None, 302, '',
            {}, 'https://release-assets.githubusercontent.com/a?fixed=1')
        self.assertNotIn('Authorization', redirected.headers)
        self.assertEqual(redirected.full_url, 'https://release-assets.githubusercontent.com/a?fixed=1')
        original._redirect_count = 5
        with self.assertRaises(ValueError):
            helper.Redirect().redirect_request(original, None, 302, '', {}, '/b')

if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
    record = {'status': 'PASS' if result.wasSuccessful() and result.testsRun == 10
        and not result.skipped and not result.expectedFailures else 'FAIL',
        'cases': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'skipped': len(result.skipped), 'expected_failures': len(result.expectedFailures),
        'unexpected_successes': len(result.unexpectedSuccesses), 'model_acquisition': 'NOT_RUN'}
    print(json.dumps(record, sort_keys=True), flush=True)
    raise SystemExit(0 if record['status'] == 'PASS' else 1)

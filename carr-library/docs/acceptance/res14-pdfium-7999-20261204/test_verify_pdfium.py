import gzip
from io import BytesIO
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from verify_pdfium import check_names, compare, digest, one_dll, pinned, tar_read, variants, zip_read, PREFIX

class Verification(unittest.TestCase):
    def test_digest(self):
        self.assertEqual(digest(b'abc'), 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
    def test_pin(self):
        with TemporaryDirectory() as d:
            p = Path(d)/'archive'; p.write_bytes(b'abc')
            self.assertEqual(pinned(p, digest(b'abc')), b'abc')
            with self.assertRaisesRegex(ValueError, 'identity'): pinned(p, '0'*64)
    def test_names(self):
        for names in [['a','A'], ['../x'], ['/x'], ['a\\x'], ['a:stream'], ['a.'], ['a/./b']]:
            with self.subTest(names=names), self.assertRaises(ValueError): check_names(names)
    def test_zip(self):
        b = BytesIO()
        with ZipFile(b, 'w') as z: z.writestr('x', b'a')
        self.assertEqual(zip_read(b.getvalue()), {'x': b'a'})
    def test_zip_alias(self):
        b = BytesIO()
        with ZipFile(b, 'w') as z:
            z.writestr('x', b'a'); z.writestr('X', b'b')
        with self.assertRaisesRegex(ValueError, 'ambiguous'): zip_read(b.getvalue())
    def test_tar(self):
        b = BytesIO()
        with tarfile.open(fileobj=b, mode='w') as t:
            i = tarfile.TarInfo('./x'); i.size = 1; t.addfile(i, BytesIO(b'a'))
        self.assertEqual(tar_read(gzip.compress(b.getvalue())), {'x': b'a'})
    def test_tar_link(self):
        b = BytesIO()
        with tarfile.open(fileobj=b, mode='w') as t:
            i = tarfile.TarInfo('x'); i.type = tarfile.SYMTYPE; i.linkname = 'target'; t.addfile(i)
        with self.assertRaisesRegex(ValueError, 'invalid tar'): tar_read(gzip.compress(b.getvalue()))
    def test_dll_missing_and_alias(self):
        for files in [{}, {'PDFIUM.DLL': b'a'}, {'pdfium.dll':b'a', 'x/pdfium.dll':b'a'}]:
            with self.subTest(files=files), self.assertRaises(ValueError): one_dll(files)
    def test_variants(self):
        v = dict(variants('é\n'.encode()))
        self.assertEqual(v['CRLF'], 'é\r\n'.encode())
        self.assertEqual(v['UTF8-to-Latin1/LF'], b'\xe9\n')
    def test_compare(self):
        with TemporaryDirectory() as d:
            w = {'p/pdfium.dll': b'dll', **{PREFIX+f'LICENSES/{n}.txt': b'x\r\n' for n in range(19)}}
            a = {'bin/pdfium.dll': b'dll', 'licenses/0.txt': b'x\n'}
            result = compare(w, a, Path(d), digest(b'dll'), 3)
            self.assertEqual(result['matched_notices'], 1)
            self.assertEqual(result['redistribution_clearance'], 'NOT_ESTABLISHED')
            a['bin/pdfium.dll'] = b'bad'
            with self.assertRaisesRegex(ValueError,'DLL differs'): compare(w,a,Path(d),digest(b'dll'),3)
            del w[PREFIX+'LICENSES/0.txt']; a['bin/pdfium.dll'] = b'dll'
            with self.assertRaisesRegex(ValueError,'notice inventory'): compare(w,a,Path(d),digest(b'dll'),3)

if __name__ == '__main__': unittest.main()

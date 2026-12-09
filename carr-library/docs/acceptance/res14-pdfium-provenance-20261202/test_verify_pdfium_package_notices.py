import unittest
from unittest.mock import patch

import verify_pdfium_package_notices as p


class PackageProjection(unittest.TestCase):
    def test_exact_crlf_projection(self):
        self.assertEqual(p.reconstruct(b'one\r\ntwo\r\n', False), b'one\ntwo\n')

    def test_exact_builder_suffix(self):
        self.assertEqual(p.reconstruct(b'one\r\n' + p.SUFFIX, True), b'one\n')

    def test_builder_suffix_tamper(self):
        with self.assertRaisesRegex(ValueError, 'suffix'):
            p.reconstruct(b'one\r\n' + p.SUFFIX[:-1], True)

    def test_mixed_or_bare_carriage_return(self):
        for body in (b'a\r\nb\n', b'a\rb\r\n', b'a\n'):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, 'line endings'):
                p.reconstruct(body, False)

    def test_staging_source_identity(self):
        data = b'cat >>"$STAGING/LICENSE" <<END\n' + p.SUFFIX + b'END\n'
        with patch.object(p, 'STAGE_BLOB', p.v.blob(data)):
            p.stage_matches(data)
            with self.assertRaisesRegex(ValueError, 'identity'):
                p.stage_matches(data + b'\n')

    def test_staging_projection_rejects_mismatch_and_duplicate(self):
        data = b'cat >>"$STAGING/LICENSE" <<END\n' + p.SUFFIX + b'END\n'
        for altered in (data.replace(b'third-party', b'third party'), data + data):
            with self.subTest(altered=altered), patch.object(p, 'STAGE_BLOB', p.v.blob(altered)):
                with self.assertRaises(ValueError):
                    p.stage_matches(altered)


if __name__ == '__main__':
    unittest.main()

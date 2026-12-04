import base64
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from unittest.mock import patch

import verify_pdfium_deps_notices as d
import verify_pdfium_source_candidate as v


class DependencyNotices(unittest.TestCase):
    def test_exact_and_newline_conversion(self):
        self.assertEqual(d.match(b'a\n', b'a\n'), 'exact')
        self.assertEqual(d.match(b'a\n', b'a\r\n'), 'LF-to-CRLF')
        self.assertEqual(d.match(b'a\r\n', b'a\n'), 'MISMATCH')
        self.assertEqual(d.match(b'a\n', b'b\r\n'), 'MISMATCH')
        self.assertEqual(d.match(b'a\n', b'a\n '), 'MISMATCH')

    def test_zlib_range(self):
        self.assertEqual(d.project(b'prefix\n/* zlib.h\nlicense\n*/\ncode\n', 'zlib'), b'/* zlib.h\nlicense\n*/\n')
        for raw in (b'no header', b'/* zlib.h\n', b'/* zlib.h\n*/\n/* zlib.h\n*/\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                d.project(raw, 'zlib')
        with self.assertRaises(ValueError):
            d.project(b'x', 'unknown')

    def test_audit_admission(self):
        deps = b'pinned DEPS fixture'
        rows = {'one': ('repo', 'rev', 'LICENSE', 'copy'), 'two': ('repo2', 'rev2', 'LICENSE', 'copy')}
        notice = b'license\r\n'
        raw = json.dumps({'wheel_sha256': v.WHEEL, 'notices': [
            {'path': v.PREFIX + name, 'bytes': len(notice), 'sha256': hashlib.sha256(notice).hexdigest(),
             'base64': base64.b64encode(notice).decode()} for name in rows]}).encode()
        with patch.multiple(d, ROWS=rows, DEPS_BLOB=v.blob(deps)), patch.multiple(v, ROWS={}, RETAINED_SHA256=hashlib.sha256(raw).hexdigest()):
            for name in ('one', 'two'):
                report = d.audit(raw, deps, {name: b'license\n'})
                self.assertEqual(report['notices'][name]['match'], 'LF-to-CRLF')
                self.assertEqual(report['historical_build_source'], 'NOT_ESTABLISHED')
                self.assertEqual(report['redistribution_clearance'], 'NOT_ESTABLISHED')
            self.assertEqual(d.audit(raw, deps, {})['notices']['one']['match'], 'NOT_RUN')
            self.assertEqual(d.audit(raw, deps, {'one': b'changed'})['notices']['one']['match'], 'MISMATCH')
            with patch.object(d, 'SOURCE_BLOBS', {'one': v.blob(b'unrelated')}):
                self.assertEqual(d.audit(raw, deps, {'one': b'license\n'})['notices']['one']['match'], 'MISMATCH')
            for bad_raw, bad_deps, sources in ((raw+b' ', deps, {}), (raw, deps+b' ', {}),
                    (raw, deps, {'unknown': b'x'}), (raw, deps, {'one': b''}),
                    (raw, deps, {'one': b'x'*(d.LIMIT+1)})):
                with self.subTest(sources=list(sources)), self.assertRaises(ValueError):
                    d.audit(bad_raw, bad_deps, sources)


    def test_download_continues_after_independent_failure(self):
        deps = b'DEPS fixture'
        rows = {'one': ('repo.git', 'rev', 'LICENSE', 'copy'), 'two': ('repo2', 'rev2', 'LICENSE', 'copy'),
                'three': ('repo3', 'rev3', 'LICENSE', 'copy')}
        with TemporaryDirectory() as folder, patch.multiple(d, ROWS=rows, DEPS_BLOB=v.blob(deps)):
            with patch.object(d, 'fetch', side_effect=[deps, subprocess.CalledProcessError(22, 'curl'), b'bad!', b'YWJj']) as fetch:
                actual, sources, failures = d.download(Path(folder))
                self.assertEqual(actual, deps)
                self.assertEqual(sources, {'three': b'abc'})
                self.assertEqual(failures, {'one': 'CalledProcessError', 'two': 'Error'})
                self.assertIn('/repo/+/rev/', fetch.call_args_list[1].args[0])


if __name__ == '__main__':
    unittest.main()

"""Exercise the listening-pack publication boundary on the actual filesystem."""
import errno
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock
import zipfile

import res03_make_listening_pack as pack
import test_res03_make_listening_pack as fixture


class NativePublicationTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.ListeningPackTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.identity = self.case.prepare()
        self.root = self.case.root
        self.dst = self.root / 'Глава — chapter.zip'

    def verify_output(self):
        with zipfile.ZipFile(self.dst) as archive:
            self.assertIsNone(archive.testzip())
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['archive_sha256'], self.identity)
            self.assertEqual(set(archive.namelist()), set(manifest['files']) | {'manifest.json'})
            for name, digest in manifest['files'].items():
                self.assertEqual(pack.sha(archive.read(name)), digest)
            return manifest

    def test_real_competing_processes(self):
        script = ('import sys; from res03_make_listening_pack import build; '
                  'sys.stdin.buffer.read(1); build(*sys.argv[1:])')
        for trial in range(4):
            with self.subTest(trial=trial):
                children = []
                try:
                    for _ in range(3):
                        children.append(subprocess.Popen(
                            [sys.executable, '-B', '-c', script, str(self.case.src),
                             str(self.dst), self.identity, 'a'*40],
                            cwd=Path(pack.__file__).resolve().parent,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
                    for child in children:
                        child.stdin.write(b'x')
                        child.stdin.flush()
                    results = []
                    for child in children:
                        _, err = child.communicate(timeout=30)
                        results.append((child.returncode, err))
                    self.assertEqual(sum(code == 0 for code, _ in results), 1, results)
                    self.assertEqual(sum(code != 0 and b'FileExistsError' in err
                                         for code, err in results), 2, results)
                    self.verify_output()
                    self.assertEqual(set(self.root.iterdir()), {self.case.src, self.dst})
                finally:
                    for child in children:
                        if child.poll() is None:
                            child.kill()
                        child.communicate()
                    self.dst.unlink(missing_ok=True)

    def test_unsupported_link_is_fail_closed(self):
        with mock.patch.object(pack.os, 'link', side_effect=OSError(errno.ENOTSUP, 'no hard links')):
            with self.assertRaises(OSError) as caught:
                pack.build(self.case.src, self.dst, self.identity, 'a'*40)
        self.assertEqual(caught.exception.errno, errno.ENOTSUP)
        self.assertEqual(set(self.root.iterdir()), {self.case.src})

    def test_existing_unicode_archive_remains_identical(self):
        pack.build(self.case.src, self.dst, self.identity, 'a'*40)
        self.verify_output()
        original = self.dst.read_bytes()
        with self.assertRaises(FileExistsError):
            pack.build(self.case.src, self.dst, self.identity, 'a'*40)
        self.assertEqual(self.dst.read_bytes(), original)
        self.assertEqual(set(self.root.iterdir()), {self.case.src, self.dst})


if __name__ == '__main__':
    unittest.main()

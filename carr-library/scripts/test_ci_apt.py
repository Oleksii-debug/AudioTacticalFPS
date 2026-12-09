import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('res05_ci_apt.sh')

class AptFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sources = self.root / 'apt'
        self.d = self.sources / 'sources.list.d'
        self.d.mkdir(parents=True)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.log = self.root / 'apt.log'
        for name, body in {'sudo': 'exec "$@"', 'apt-get': 'printf "%s\\n" "$*" >> "$APT_LOG"\nif [[ " $* " == *" update "* ]]; then exit "${FAIL_UPDATE:-0}"; fi\nexit "${FAIL_INSTALL:-0}"'}.items():
            p = self.bin / name
            p.write_text('#!/usr/bin/env bash\nset -eu\n' + body + '\n')
            p.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin)+':'+os.environ['PATH'], APT_LOG=str(self.log))

    def run_script(self, *packages, **env):
        return subprocess.run(['bash', str(SCRIPT), str(self.sources), *packages], env=self.env | env, capture_output=True, text=True)

    def test_deb822_preserves_signature_and_suites(self):
        p = self.d/'ubuntu.sources'
        original = 'Types: deb\nURIs: http://us-east-1.ec2.archive.ubuntu.com/ubuntu\nSuites: noble noble-updates\nComponents: main universe\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n'
        p.write_text(original)
        self.assertEqual(self.run_script('ffmpeg').returncode, 0)
        self.assertEqual(p.read_text(), original.replace('http://us-east-1.ec2.archive.ubuntu.com/ubuntu', 'https://archive.ubuntu.com/ubuntu'))

    def test_legacy_list_and_trailing_slash(self):
        p = self.sources/'sources.list'
        p.write_text('deb http://us-east-1.ec2.archive.ubuntu.com/ubuntu/ noble main\n')
        self.assertEqual(self.run_script('ffmpeg').returncode, 0)
        self.assertEqual(p.read_text(), 'deb https://archive.ubuntu.com/ubuntu/ noble main\n')

    def test_unrelated_sources_and_lookalike_unchanged(self):
        p = self.d/'third-party.list'
        old = 'deb https://security.ubuntu.com/ubuntu noble-security main\ndeb https://us-east-1.ec2.archive.ubuntu.com/ubuntu-mirror noble main\ndeb https://example.org/ubuntu noble main\n'
        p.write_text(old)
        self.assertEqual(self.run_script('ffmpeg').returncode, 0)
        self.assertEqual(p.read_text(), old)

    def test_idempotent(self):
        p = self.d/'ubuntu.sources'
        p.write_text('URIs: https://us-east-1.ec2.archive.ubuntu.com/ubuntu\n')
        self.assertEqual(self.run_script('ffmpeg').returncode, 0)
        first = p.read_bytes()
        self.assertEqual(self.run_script('ffmpeg').returncode, 0)
        self.assertEqual(p.read_bytes(), first)

    def test_source_and_native_packages_and_bounded_options(self):
        for packages in [('ffmpeg',), ('fluidsynth','timgm6mb-soundfont','ffmpeg')]:
            with self.subTest(packages=packages):
                self.assertEqual(self.run_script(*packages).returncode, 0)
                update, install = self.log.read_text().splitlines()[-2:]
                for line in (update, install):
                    for opt in ('Acquire::http::Timeout=12','Acquire::https::Timeout=12','Acquire::Retries=2'):
                        self.assertIn(opt, line)
                    self.assertNotIn('AllowUnauthenticated',line)
                self.assertIn('APT::Update::Error-Mode=any',update)
                self.assertTrue(install.endswith('install -y --no-install-recommends '+' '.join(packages)))

    def test_update_failure_does_not_install(self):
        self.assertEqual(self.run_script('ffmpeg', FAIL_UPDATE='42').returncode, 42)
        self.assertEqual(len(self.log.read_text().splitlines()),1)

    def test_install_failure_propagates(self):
        self.assertEqual(self.run_script('ffmpeg',FAIL_INSTALL='43').returncode,43)

    def test_empty_packages_refused(self):
        self.assertEqual(self.run_script().returncode,2)
        self.assertFalse(self.log.exists())

if __name__ == '__main__':
    unittest.main(verbosity=2)

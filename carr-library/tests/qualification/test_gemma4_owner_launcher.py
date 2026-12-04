"""Direct bundled-interpreter admission and owned Windows PID controls.

These tests reuse the committed real-file owner fixture as a module, so its
35 TestCase methods are not collected here. No model, dependency acquisition,
application install or translation request occurs. The final test requires
Windows and uses the exact stock JobProcess with a fresh no-pip host venv.
That control describes the source-gate host; CORE 3.11.18 still needs native QA.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch
import venv

FIXTURE = Path(__file__).with_name('test_gemma4_owner_setup.py')
SPEC = importlib.util.spec_from_file_location('_gemma4_direct_interpreter_fixture', FIXTURE)
assert SPEC is not None and SPEC.loader is not None
owner_fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(owner_fixture)


class DirectInterpreterContracts(unittest.TestCase):
    def setUp(self):
        self.fixture = owner_fixture.OwnerContracts(methodName='runTest')
        self.addCleanup(lambda: self.assertTrue(self.fixture.doCleanups()))
        self.fixture.setUp()
        self.ns, self.root, self.program = self.fixture.ns, self.fixture.root, self.fixture.installed
        self.prefix = self.program / '.venv'
        self.base = self.program / 'runtime/python.exe'
        self.launcher = self.prefix / 'Scripts/python.exe'
        self.manifest = self.program / 'bundle-manifest.json'
        self.manifest_raw = self.manifest.read_bytes()
        self.manifest_value = json.loads(self.manifest_raw)
        self.base_raw = self.base.read_bytes()

    def write_manifest(self, value):
        self.manifest.write_bytes(json.dumps(value).encode('utf-8'))

    def test_exact_direct_command_and_manifest_binding(self):
        self.assertEqual(self.base, self.ns['_worker_interpreter']())
        self.assertNotEqual(self.base, self.launcher)
        self.assertEqual(
            [str(self.base), '-I', '-S', '-B', str(self.root / 'worker.py'),
             str(self.root), 'd' * 64, str(self.root / 'external.gguf')],
            self.ns['_command'](self.root, 'd' * 64, self.root / 'external.gguf'))
        self.assertEqual(self.base_raw, self.base.read_bytes())
        self.assertEqual(self.manifest_raw, self.manifest.read_bytes())
        self.assertEqual(b'fixture only', self.launcher.read_bytes())

    def test_missing_nonstring_relative_and_parent_paths_refuse(self):
        fake = self.ns['sys']
        for name in ('prefix', 'base_prefix', 'executable', '_base_executable'):
            original = getattr(fake, name)
            with self.subTest(name=name, value='missing'):
                delattr(fake, name)
                try:
                    with self.assertRaises(ValueError):
                        self.ns['_worker_interpreter']()
                finally:
                    setattr(fake, name, original)
            for value in (None, self.root, '', 'runtime/python.exe', str(self.root / '..' / 'foreign')):
                with self.subTest(name=name, value=str(value)), patch.object(fake, name, value):
                    with self.assertRaises(ValueError):
                        self.ns['_worker_interpreter']()

    def test_missing_ordinary_identity_paths_refuse(self):
        for path in (self.prefix, self.program / 'runtime', self.launcher, self.base):
            hidden = path.with_name(path.name + '.hidden')
            with self.subTest(path=str(path)):
                path.rename(hidden)
                try:
                    with self.assertRaises((OSError, ValueError)):
                        self.ns['_worker_interpreter']()
                finally:
                    hidden.rename(path)
        self.assertEqual(self.base_raw, self.base.read_bytes())

    def test_venv_and_foreign_base_aliases_are_not_adopted(self):
        foreign = self.root / 'foreign-runtime'
        foreign.mkdir()
        foreign_python = foreign / 'python.exe'
        foreign_python.write_bytes(self.base_raw)
        cases = (
            {'_base_executable': str(self.launcher)},
            {'base_prefix': str(self.prefix), '_base_executable': str(self.launcher)},
            {'base_prefix': str(foreign), '_base_executable': str(foreign_python)},
            {'executable': str(self.base)},
        )
        for values in cases:
            with self.subTest(values=values), patch.dict(vars(self.ns['sys']), values):
                with self.assertRaises(ValueError):
                    self.ns['_worker_interpreter']()

    def test_existing_wrong_venv_directory_name_refuses(self):
        other = self.program / 'ordinary-environment'
        (other / 'Scripts').mkdir(parents=True)
        (other / 'Scripts/python.exe').write_bytes(b'fixture only')
        with patch.dict(vars(self.ns['sys']), {
                'prefix': str(other), 'executable': str(other / 'Scripts/python.exe')}):
            with self.assertRaises(ValueError):
                self.ns['_worker_interpreter']()

    def test_manifest_schema_target_and_bundled_flag_are_strict(self):
        for key, values in (
                ('schema', (None, True, '1', 2)),
                ('target', (None, 'Linux x64 / CPython 3.11', 'Windows x64 / CPython 3.12')),
                ('bundled_python', (None, False, 1, 'true'))):
            for value in values:
                data = copy.deepcopy(self.manifest_value)
                data[key] = value
                with self.subTest(key=key, value=value):
                    self.write_manifest(data)
                    with self.assertRaises(ValueError):
                        self.ns['_worker_interpreter']()

    def test_inventory_requires_one_exact_selected_interpreter_name(self):
        digest = hashlib.sha256(self.base_raw).hexdigest()
        for files in (
                None, [], {}, {'Runtime/Python.exe': digest},
                {'runtime/python.exe': digest, 'Runtime/Python.exe': digest},
                {'other/python.exe': digest}):
            with self.subTest(files=files):
                data = copy.deepcopy(self.manifest_value)
                data['files'] = files
                self.write_manifest(data)
                with self.assertRaises(ValueError):
                    self.ns['_worker_interpreter']()

    def test_selected_executable_digest_shape_and_value_are_checked(self):
        for value in (None, 1, '', 'a' * 63, 'a' * 65, 'A' * 64, '0' * 64):
            with self.subTest(value=value):
                data = copy.deepcopy(self.manifest_value)
                data['files']['runtime/python.exe'] = value
                self.write_manifest(data)
                with self.assertRaises(ValueError):
                    self.ns['_worker_interpreter']()

    def test_changed_or_empty_executable_is_not_repaired_or_admitted(self):
        for raw in (self.base_raw + b'changed', b''):
            with self.subTest(bytes=len(raw)):
                self.base.write_bytes(raw)
                data = copy.deepcopy(self.manifest_value)
                if not raw:
                    data['files']['runtime/python.exe'] = hashlib.sha256(raw).hexdigest()
                self.write_manifest(data)
                with self.assertRaises(ValueError):
                    self.ns['_worker_interpreter']()
                self.assertEqual(raw, self.base.read_bytes())

    def test_hardlinked_executable_refuses_even_with_matching_hash(self):
        alias = self.root / 'base-alias.exe'
        os.link(self.base, alias)
        try:
            self.assertGreater(self.base.stat().st_nlink, 1)
            with self.assertRaises(ValueError):
                self.ns['_worker_interpreter']()
            self.assertEqual(self.base_raw, self.base.read_bytes())
        finally:
            alias.unlink()

    def test_duplicate_json_manifest_fields_refuse(self):
        raw = self.manifest_raw.decode('utf-8')
        self.manifest.write_text('{"schema":1,' + raw[1:], encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.ns['_worker_interpreter']()

    def test_manifest_change_during_executable_read_refuses(self):
        original_read = self.ns['_read']
        calls = []
        changed = copy.deepcopy(self.manifest_value)
        changed['diagnostic_marker'] = 'changed after initial manifest read'
        def observed_read(path, maximum=16 * 1024**2):
            path = Path(path)
            calls.append(path)
            raw = original_read(path, maximum)
            if path == self.base:
                self.write_manifest(changed)
            return raw
        with patch.dict(self.ns, {'_read': observed_read}):
            with self.assertRaisesRegex(ValueError, 'manifest changed'):
                self.ns['_worker_interpreter']()
        self.assertEqual([self.manifest, self.base, self.manifest], calls)
        self.assertEqual(changed, json.loads(self.manifest.read_bytes()))

    def test_plain_directory_and_file_refusals_propagate(self):
        for helper, target in (
                ('checked_directory', self.prefix),
                ('checked_directory', self.program / 'runtime'),
                ('plain', self.launcher), ('plain', self.base)):
            original = self.ns[helper]
            error = PermissionError('synthetic native identity refusal')
            def refused(path, *args, **kwargs):
                if Path(path) == target:
                    raise error
                return original(path, *args, **kwargs)
            with self.subTest(helper=helper, path=str(target)), patch.dict(self.ns, {helper: refused}):
                with self.assertRaises(PermissionError) as caught:
                    self.ns['_worker_interpreter']()
                self.assertIs(error, caught.exception)

    def test_foreign_pid_readiness_still_refuses_before_health(self):
        events, changes = self.fixture.process_fixture()
        original_start = changes['start_owned_process']
        def different_owned_pid(*args, **kwargs):
            process = original_start(*args, **kwargs)
            process.pid = 54321
            return process
        changes['start_owned_process'] = different_owned_pid
        command = self.ns['_command'](self.root, 'c' * 64, self.root / 'external.gguf')
        with patch.dict(self.ns, changes), self.assertRaisesRegex(RuntimeError, 'readiness identity'):
            self.ns['_own_session'](command, self.root, self.root, 'c' * 64,
                lambda: False, lambda _: self.fail('foreign PID reached client'), None)
        self.assertNotIn('health', events)
        self.assertEqual(events.count('stop'), 1)
        self.assertEqual(events.count('close'), 3)

    def test_matching_pid_retains_exact_health_and_owned_cleanup(self):
        events, changes = self.fixture.process_fixture()
        command = self.ns['_command'](self.root, 'c' * 64, self.root / 'external.gguf')
        def ready(info):
            self.assertEqual(12345, info['pid'])
            self.assertEqual(self.ns['MODEL'], info['model_label'])
            self.assertEqual('a' * 32, info['nonce'])
            events.append('callback')
            raise RuntimeError('synthetic client stopped')
        with patch.dict(self.ns, changes), self.assertRaisesRegex(RuntimeError, 'client stopped'):
            self.ns['_own_session'](command, self.root, self.root, 'c' * 64,
                lambda: False, ready, None)
        self.assertEqual(['start', 'health', 'callback', 'stop'], events[:4])
        self.assertEqual(3, events.count('close'))

    def test_platform_version_and_pointer_width_are_not_relaxed(self):
        for name, value in (('platform', 'linux'), ('version_info', (3, 11, 9))):
            with self.subTest(name=name), patch.object(self.ns['sys'], name, value):
                with self.assertRaises(ValueError):
                    self.ns['_worker_interpreter']()
        with patch.object(self.ns['struct'], 'calcsize', return_value=4):
            with self.assertRaises(ValueError):
                self.ns['_worker_interpreter']()

    def test_real_windows_job_distinguishes_venv_and_direct_pids(self):
        self.assertEqual('win32', sys.platform, 'This separate launcher gate requires Windows.')
        source = Path(__file__).resolve().parents[2] / 'src/carr_library/audio/windows_job.py'
        raw = source.read_bytes()
        self.assertEqual('64953a31f6949c9f85ff5a2c6426f6126715e473',
                         hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest())
        spec = importlib.util.spec_from_file_location('_gemma4_pid_job', source)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        job = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(job)
        environment = self.root / 'real-no-pip-venv'
        venv.EnvBuilder(with_pip=False, symlinks=False).create(environment)
        redirector = (environment / 'Scripts/python.exe').resolve(strict=True)
        direct = Path(sys._base_executable).resolve(strict=True)
        self.assertNotEqual(redirector, direct)
        script = "import os; os.write(1, str(os.getpid()).encode('ascii') + b'\\n')"
        observations = []
        for label, executable in (('venv_redirector', redirector), ('direct_base', direct)):
            output = self.root / (label + '.stdout')
            process = None
            with output.open('w+b') as stream:
                try:
                    process = job.JobProcess(
                        [str(executable), '-I', '-S', '-B', '-c', script],
                        cwd=self.root, stdout=stream, stderr=subprocess.DEVNULL)
                    owned_pid = process.pid
                    self.assertEqual(0, process.wait(timeout=10))
                finally:
                    if process is not None:
                        self.assertTrue(process.close())
                stream.seek(0)
                reported = stream.read(65)
            self.assertLessEqual(len(reported), 64)
            self.assertRegex(reported, rb'[1-9][0-9]*\n\Z')
            worker_pid = int(reported)
            self.assertLessEqual(worker_pid, 0xffffffff)
            observations.append({'mode': label, 'owned_pid': owned_pid, 'worker_pid': worker_pid})
        self.assertNotEqual(observations[0]['owned_pid'], observations[0]['worker_pid'])
        self.assertEqual(observations[1]['owned_pid'], observations[1]['worker_pid'])
        print('HYMT_PID_CONTROL ' + json.dumps({
            'scope': 'SOURCE_GATE_HOST_ONLY_NOT_INSTALLED_CORE',
            'python': list(sys.version_info[:3]), 'observations': observations,
            'model_execution': False}, sort_keys=True))


if __name__ == '__main__':
    unittest.main()

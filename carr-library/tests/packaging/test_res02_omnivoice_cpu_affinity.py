"""Portable fixed-derivative contracts; no native library or model is loaded."""
from __future__ import annotations

import argparse
import ctypes as C
import gc
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import weakref

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import prepare_res02_omnivoice_cpu as producer
import res02_omnivoice_cpu_affinity as affinity
import res02_omnivoice_cpu_abi as abi


class Function:
    def __init__(self, call):
        self.call = call
    def __call__(self, *args):
        return self.call(*args)


class NativeFixture:
    """Real ctypes callback dispatch with inert Python Win32/library boundaries."""
    def __init__(self, *, fixed=True, unexpected_context=False, free_error=None,
                 install_error=None, release_error=None):
        self.mask, self.original_mask, self.set_masks = 15, 15, []
        self.callback, self.callback_released = None, False
        self.install_error, self.release_error = install_error, release_error
        self.install_calls, self.release_calls = 0, 0
        self.fixed, self.unexpected_context, self.free_error = fixed, unexpected_context, free_error
        self.frees, self.model_path = 0, None
        self.GetCurrentProcess = Function(lambda: 1)
        self.GetSystemInfo = Function(self.system_info)
        self.GetProcessAffinityMask = Function(self.get_mask)
        self.SetProcessAffinityMask = Function(self.set_mask)
        self.ov_init_default_params = Function(self.defaults)
        self.ov_log_set = Function(self.log_set)
        self.ov_init = Function(self.initialize)
        self.ov_last_error = Function(lambda: b"ov_init: pipeline_tts_load failed for '" + self.model_path + b"'")
        self.ov_free = Function(self.free)

    def system_info(self, pointer):
        pointer._obj.logical_processors = 8
        pointer._obj.active_mask = 255
    def get_mask(self, process, permitted, system):
        permitted._obj.value, system._obj.value = self.mask, 255
        return 1
    def set_mask(self, process, value):
        self.set_masks.append(value)
        self.mask = value
        return 1
    def defaults(self, pointer):
        pointer._obj.abi_version = 4
    def log_set(self, callback, unused):
        if callback is None:
            self.release_calls += 1
            if self.release_error is not None:
                raise self.release_error
            self.callback_released = True
            self.callback = None
        else:
            kind = C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_void_p)
            self.callback = C.cast(callback, kind)
            self.install_calls += 1
            if self.install_error is not None:
                raise self.install_error
    def initialize(self, pointer):
        params = pointer._obj
        if params.abi_version != 4 or params.device != b'CPU':
            raise AssertionError('The actual caller must use ABI4 CPU initialization.')
        self.model_path = params.model_path
        if os.path.lexists(self.model_path.decode('utf-8')):
            raise AssertionError('The fixture must never receive a real model.')
        count = min(4, self.mask.bit_count()) if self.fixed else 4
        self.callback(1, ('[Load] LM backend: CPU (CPU threads: ' + str(count) + ')').encode(), None)
        self.callback(3, b'[OmniVoice] fixed absent-model refusal', None)
        return 1234 if self.unexpected_context else None
    def free(self, context):
        self.frees += 1
        if self.free_error:
            raise self.free_error


class AffinityContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.number = 0

    @staticmethod
    def git(root, *args):
        env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_TERMINAL_PROMPT='0')
        result = subprocess.run(['git', '--no-replace-objects', '-c', 'core.autocrlf=false',
            '-c', 'core.fsmonitor=false', '-C', str(root), *args],
            env=env, capture_output=True, check=True, timeout=20)
        return result.stdout

    def repository(self):
        self.number += 1
        root = self.root / ('source-' + str(self.number))
        (root / 'src').mkdir(parents=True)
        (root / 'src/backend.h').write_bytes((affinity.DATA / 'backend-original.h').read_bytes())
        (root / 'retained.cpp').write_bytes(b'/* unchanged ordinary fixture */\n')
        (root / '.gitignore').write_text('*.ignored\n', encoding='utf-8')
        self.git(root, 'init', '--quiet')
        self.git(root, 'config', 'user.name', 'Inert source contract')
        self.git(root, 'config', 'user.email', 'fixture@invalid.example')
        self.git(root, 'add', '--', '.')
        self.git(root, 'commit', '--quiet', '-m', 'synthetic source metadata only')
        commit = self.git(root, 'rev-parse', 'HEAD').decode().strip()
        tree = self.git(root, 'rev-parse', 'HEAD^{tree}').decode().strip()
        admitted = producer.verify_repository(root, commit, tree)
        contract = dict(affinity.CONTRACT, upstream_commit=commit, upstream_tree=tree)
        return root, admitted, contract

    def observe(self, fixture, *, expect_affinity):
        dll = self.root / ('inert-' + str(self.number) + '.dll')
        self.number += 1
        dll.write_bytes(b'inert DLL fixture; never loaded')
        flags = {key: getattr(sys.flags, key) for key in dir(sys.flags) if not key.startswith('_')}
        flags.update(isolated=1, utf8_mode=1)
        with mock.patch.object(sys, 'platform', 'win32'), \
                mock.patch.object(sys, 'version_info', (3, 11, 18)), \
                mock.patch.object(sys, 'flags', SimpleNamespace(**flags)), \
                mock.patch.object(sys, 'dont_write_bytecode', True), \
                mock.patch.object(affinity.C, 'WinDLL', return_value=fixture, create=True), \
                mock.patch.object(affinity.C, 'CDLL', return_value=fixture), \
                mock.patch.object(abi, 'native_check', return_value={'identity': 'synthetic ABI boundary'}):
            return affinity.observe_native(dll, {}, expect_affinity=expect_affinity)

    def test_exact_header_definition_and_real_git_patch_agree(self):
        # Exercise the exact shipped -I entry before any native call. Parent
        # sys.path edits cannot supply a sibling to this independent child.
        child = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8',
            str(SCRIPTS / 'res02_omnivoice_cpu_affinity.py'), '--help'],
            cwd=self.root, capture_output=True, text=True, encoding='utf-8',
            errors='strict', timeout=20)
        self.assertEqual(child.returncode, 0, child.stdout + child.stderr)
        self.assertIn('--expect-affinity', child.stdout)
        self.assertNotIn('ModuleNotFoundError', child.stderr)
        definition = affinity.definition()
        self.assertEqual(definition['original_git_blob'], '2b7dcc0148fed4902ae7cd9c30d6d2c96ba4246c')
        self.assertEqual(definition['changed_path'], 'src/backend.h')
        header = (affinity.DATA / 'backend-affinity.h').read_text(encoding='utf-8')
        initialization = header.split('static BackendPair backend_init(', 1)[1]
        admission = initialization.index('const int n_threads = backend_cpu_n_threads();')
        self.assertLess(admission, initialization.index('backend_load();'))
        self.assertLess(admission, initialization.index('ggml_backend_init_by_name('))
        self.assertEqual(initialization.count('backend_cpu_n_threads()'), 1)
        root, original, contract = self.repository()
        self.git(root, 'apply', '--check', str(affinity.DATA / 'backend-affinity.patch'))
        self.git(root, 'apply', str(affinity.DATA / 'backend-affinity.patch'))
        self.assertEqual((root / 'src/backend.h').read_bytes(),
                         (affinity.DATA / 'backend-affinity.h').read_bytes())
        self.git(root, 'reset', '--hard', 'HEAD')
        with mock.patch.object(affinity, 'CONTRACT', contract):
            before = affinity.prepare_source(root, original, git=self.git)
            self.assertEqual(affinity.verify_source(root, original, git=self.git), before)
        self.assertEqual((root / 'retained.cpp').read_bytes(), b'/* unchanged ordinary fixture */\n')
        self.assertEqual((affinity.DATA / 'backend-original.h').read_bytes(),
                         self.git(root, 'show', 'HEAD:src/backend.h'))

    def test_unknown_worktree_index_and_ignored_changes_are_refused(self):
        for mutation in ('other', 'extra', 'ignored', 'index', 'header'):
            with self.subTest(mutation=mutation):
                root, original, contract = self.repository()
                with mock.patch.object(affinity, 'CONTRACT', contract):
                    affinity.prepare_source(root, original, git=self.git)
                    if mutation == 'other':
                        (root / 'retained.cpp').write_bytes(b'changed')
                    elif mutation == 'extra':
                        (root / 'extra.cpp').write_bytes(b'new')
                    elif mutation == 'ignored':
                        (root / 'extra.ignored').write_bytes(b'hidden')
                    elif mutation == 'index':
                        self.git(root, 'add', '--', 'src/backend.h')
                    else:
                        with (root / 'src/backend.h').open('ab') as stream:
                            stream.write(b'// changed derivative\n')
                    with self.assertRaises(ValueError):
                        affinity.verify_source(root, original, git=self.git)

    def test_wrong_original_and_metadata_refuse_before_source_replacement(self):
        for mutation in ('bytes', 'commit', 'tree'):
            with self.subTest(mutation=mutation):
                root, original, contract = self.repository()
                if mutation == 'bytes':
                    (root / 'src/backend.h').write_bytes(b'unknown backend')
                else:
                    original = {**original, mutation: '0' * 40}
                before = (root / 'src/backend.h').read_bytes()
                with mock.patch.object(affinity, 'CONTRACT', contract), self.assertRaises(ValueError):
                    affinity.prepare_source(root, original, git=self.git)
                self.assertEqual((root / 'src/backend.h').read_bytes(), before)
                self.assertFalse((root / 'src/.backend-affinity-new').exists())

    def test_source_definition_and_hardlinks_cannot_be_resealed(self):
        data = self.root / 'definition'
        data.mkdir()
        for item in affinity.DATA.iterdir():
            if item.is_file():
                (data / item.name).write_bytes(item.read_bytes())
        with mock.patch.object(affinity, 'DATA', data):
            affinity.definition()
            changed = data / 'backend-affinity.h'
            changed.write_bytes(changed.read_bytes() + b' ')
            with self.assertRaises(ValueError):
                affinity.definition()
            changed.write_bytes((SCRIPTS.parent / 'packaging/omnivoice-cpu/affinity/backend-affinity.h').read_bytes())
            os.link(changed, self.root / 'alias')
            with self.assertRaisesRegex(ValueError, 'independently owned'):
                affinity.definition()

    def test_source_write_preserves_original_error_and_closes_once(self):
        original = OSError('first source write failure')
        class Fault(io.BytesIO):
            def __init__(self):
                super().__init__()
                self.close_count = 0
            def write(self, value):
                raise original
            def close(self):
                self.close_count += 1
                super().close()
                raise OSError('secondary source close failure')
        stream = Fault()
        with mock.patch.object(Path, 'open', return_value=stream), self.assertRaises(OSError) as caught:
            affinity.write_new(self.root / 'new', b'exact')
        self.assertIs(caught.exception, original)
        self.assertEqual(stream.close_count, 1)
        self.assertTrue(stream.closed)
        self.assertTrue(any('secondary source close failure' in value for value in original.__notes__))

    def test_native_count_parser_refuses_ambiguous_unbounded_or_foreign_messages(self):
        exact = [dict(level=1, text='[Load] LM backend: CPU (CPU threads: 2)'),
                 dict(level=3, text='[OmniVoice] fixed absent-model refusal')]
        self.assertEqual(affinity.configured_count(exact), 2)
        for changed in ([], exact * 2, [dict(level=1, text='CPU threads: 2')],
                        [dict(level=True, text=exact[0]['text'])],
                        [dict(level=1, text='[Load] LM backend: CUDA (CPU threads: 2)')],
                        [dict(level=1, text='x' * 4097)], exact * 33):
            with self.subTest(changed=repr(changed)[:100]), self.assertRaises(ValueError):
                affinity.configured_count(changed)

    def test_count_cap_preserves_heuristic_and_requires_real_integer_mask(self):
        for logical, mask, expected in ((8, 1, 1), (8, 5, 2), (8, 255, 4),
                                        (2, 3, 1), (1, 1, 1), (64, 2**64-1, 32)):
            self.assertEqual(affinity.expected_count(logical, mask), expected)
        for logical, mask in ((True, 1), (8, True), (0, 1), (65, 1), (8, 0), (8, 2**64)):
            with self.subTest(logical=logical, mask=mask), self.assertRaises(ValueError):
                affinity.expected_count(logical, mask)

    def test_actual_callback_path_observes_both_masks_and_restores_ownership(self):
        fixture = NativeFixture()
        result = self.observe(fixture, expect_affinity=True)
        self.assertEqual(result['status'], 'AFFINITY_CONTRACT_PASS')
        self.assertEqual([row['process_mask'] for row in result['observations']], [1, 15])
        self.assertEqual([row['configured_ggml_threads'] for row in result['observations']], [1, 4])
        self.assertEqual(result['model_input'], 'ABSENT')
        self.assertEqual(result['active_worker_thread_count'], 'NOT_OBSERVED')
        self.assertEqual(fixture.mask, fixture.original_mask)
        self.assertTrue(fixture.callback_released)
        self.assertEqual(fixture.frees, 0)  # The actual upstream NULL path owns its partial cleanup.

        # Registration can hand the real ctypes pointer to native code before
        # the Python caller receives an interrupt. Cleanup must still disarm.
        registration = KeyboardInterrupt('registration returned an interrupt')
        interrupted = NativeFixture(install_error=registration)
        with mock.patch.object(affinity, '_RETAINED_LOG_CALLBACKS', []):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.observe(interrupted, expect_affinity=True)
            self.assertIs(caught.exception, registration)
            self.assertEqual((interrupted.install_calls, interrupted.release_calls), (1, 1))
            self.assertTrue(interrupted.callback_released)
            self.assertEqual(interrupted.mask, interrupted.original_mask)
            self.assertEqual(affinity._RETAINED_LOG_CALLBACKS, [])

        for install_error, release_error in (
                (KeyboardInterrupt('first registration interrupt'), OSError('secondary disarm error')),
                (KeyboardInterrupt('first registration interrupt'), KeyboardInterrupt('secondary disarm interrupt')),
                (None, OSError('first disarm error'))):
            with self.subTest(install=type(install_error).__name__, release=type(release_error).__name__):
                native = NativeFixture(install_error=install_error, release_error=release_error)
                retained = []
                with mock.patch.object(affinity, '_RETAINED_LOG_CALLBACKS', retained):
                    try:
                        with self.assertRaises(BaseException) as caught:
                            self.observe(native, expect_affinity=True)
                        self.assertIs(caught.exception, install_error or release_error)
                        self.assertEqual((native.install_calls, native.release_calls), (1, 1))
                        self.assertFalse(native.callback_released)
                        self.assertEqual(native.mask, native.original_mask)
                        self.assertEqual(len(retained), 1)
                        self.assertIs(retained[0][0], native)
                        callback_ref = weakref.ref(retained[0][1])
                        gc.collect()
                        self.assertIsNotNone(callback_ref())
                        self.assertEqual(C.cast(native.callback, C.c_void_p).value,
                                         C.cast(retained[0][1], C.c_void_p).value)
                        # Invoke the retained real callback while its owning
                        # pair is still held; this does not load a native DLL.
                        native.callback(1, b'inert retained callback remains alive', None)
                        if install_error is not None:
                            self.assertTrue(any('ownership retained until process exit' in note
                                                for note in caught.exception.__notes__))
                    finally:
                        # The only native boundary here is an inert fixture.
                        # Disarm it before dropping the test's retained owner.
                        native.release_error = None
                        native.log_set(None, None)
                        retained.clear()

    def test_original_count_is_observation_only_and_cannot_satisfy_derivative(self):
        fixture = NativeFixture(fixed=False)
        observed = self.observe(fixture, expect_affinity=False)
        self.assertEqual(observed['status'], 'ORIGINAL_COUNT_OBSERVED')
        self.assertEqual(observed['observations'][0]['configured_ggml_threads'], 4)
        self.assertEqual(observed['observations'][0]['permitted_cpu_count'], 1)
        fixed_admission = NativeFixture(fixed=False)
        with self.assertRaisesRegex(ValueError, 'threads exceed'):
            self.observe(fixed_admission, expect_affinity=True)
        self.assertEqual(fixed_admission.mask, fixed_admission.original_mask)
        self.assertTrue(fixed_admission.callback_released)

    def test_unexpected_context_cleanup_error_keeps_original_refusal(self):
        fixture = NativeFixture(unexpected_context=True, free_error=OSError('secondary native free'))
        with self.assertRaisesRegex(ValueError, 'must refuse its absent model') as caught:
            self.observe(fixture, expect_affinity=True)
        self.assertEqual(fixture.frees, 1)
        self.assertEqual(fixture.mask, fixture.original_mask)
        self.assertTrue(fixture.callback_released)
        self.assertTrue(any('secondary native free' in value for value in caught.exception.__notes__))


EXPECTED_TESTS = 10


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(AffinityContracts))
    receipt = dict(schema=1, scope='portable exact-source affinity derivative contracts',
        tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped), python=sys.version, native_build='NOT_RUN',
        native_library_load='NOT_RUN', model_inference='NOT_RUN')
    producer.write_json(args.output, receipt)
    if not result.wasSuccessful() or result.skipped or result.testsRun != EXPECTED_TESTS:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

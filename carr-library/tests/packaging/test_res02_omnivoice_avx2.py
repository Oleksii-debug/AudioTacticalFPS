#!/usr/bin/env python3
"""Portable contracts for the separate AVX2/FMA source and pre-load boundary.

Native capability and ABI calls below are explicit inert fixtures. Real files,
Git objects, isolated CLI imports and descriptor lifetime are exercised.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import prepare_res02_omnivoice_cpu as baseline
import prepare_res02_omnivoice_avx2 as producer
import res02_omnivoice_avx2 as avx


def capabilities(mask=3):
    return dict(schema=1, kind='windows-avx2-os-state', pid=71, processor_group=0,
        process_mask=mask, system_mask=15, process_mask_after=mask, system_mask_after=15,
        thread_mask_before=mask, thread_mask_after=mask,
        processors=[dict(bit=bit, maximum_leaf=32,
            leaf1_ecx=0x1c181201, leaf7_ebx=0x20, xgetbv_called=True, xcr0=7)
            for bit in range(64) if mask & (1 << bit)])


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='res02-avx2-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def file(self, name, content=b'inert fixture'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def command_rows(self):
        source, build = self.root / 'source', self.root / 'build'
        source.mkdir(exist_ok=True)
        build.mkdir(exist_ok=True)
        rows = []
        for leaf in ('quants.c', 'repack.cpp'):
            path = source / 'ggml/src/ggml-cpu/arch/x86' / leaf
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('/* inert compiler input */\n', encoding='ascii')
            rows.append(dict(directory=str(build), file=str(path),
                command='"C:/tools with spaces/zig.exe" cc -march=x86_64 -mtune=x86_64 '
                        '-O2 -mfma -mavx -mavx2 -c "' + str(path) + '"'))
        return source, build, rows

    def native_fixture(self, stack, value=None, callback=None, command_error=None):
        guard, dll = self.file('capability.exe'), self.file('candidate.dll')
        layout = self.file('layout.json', b'{"fixture":"layout"}')
        observation = self.file('actual-capabilities.json',
                                json.dumps(value if value is not None else capabilities()).encode('ascii'))
        readers = []
        original_open = avx.open_reader
        def track(path):
            stream = original_open(path)
            readers.append(stream)
            return stream
        def run(label, argv, **kwargs):
            self.assertEqual(argv, [str(guard)])
            self.assertEqual(label, 'actual-capability-abi')
            self.assertEqual(kwargs['timeout'], 15)
            self.assertEqual(len(readers), 3)
            self.assertTrue(all(not stream.closed for stream in readers))
            if command_error is not None:
                raise command_error
            return observation
        commands = mock.Mock()
        commands.run.side_effect = run
        stack.enter_context(mock.patch.object(avx, 'open_reader', side_effect=track))
        stack.enter_context(mock.patch.object(avx, 'process_affinity', return_value=(3, 15)))
        stack.enter_context(mock.patch.object(avx.pe, 'inspect_file', return_value={'dll': False, 'subsystem': 3}))
        stack.enter_context(mock.patch.object(avx.abi, 'verify_layout', return_value={'fixture': 'layout'}))
        def admitted(*args):
            self.assertTrue(all(not stream.closed for stream in readers))
            return callback(*args) if callback else {'result': 'inert ABI fixture'}
        native = stack.enter_context(mock.patch.object(avx.abi, 'native_check', side_effect=admitted))
        count = stack.enter_context(mock.patch.object(avx.affinity, 'observe_native',
                                                    side_effect=AssertionError('unexpected count load')))
        arguments = dict(capability_exe=guard, capability_expected=avx.file_receipt(guard),
                         dll=dll, layout_path=layout, mode='abi', commands=commands, environment={})
        return arguments, native, count, readers

    def test_fixed_derivation_files_and_only_three_options(self):
        definition = avx.definition()
        self.assertEqual(definition['baseline_producer'], '681cb9cbe8cd6f577a69ed70f2888e07efa15835')
        before, after = baseline.cmake_options(), avx.cmake_options()
        changes = [(left, right) for left, right in zip(before, after) if left != right]
        self.assertEqual(changes, [
            ('-DGGML_AVX=OFF', '-DGGML_AVX=ON'),
            ('-DGGML_AVX2=OFF', '-DGGML_AVX2=ON'),
            ('-DGGML_FMA=OFF', '-DGGML_FMA=ON')])
        self.assertEqual(len(before), len(after))
        for name in ('GGML_NATIVE', 'GGML_OPENMP', 'GGML_OPENMP_FETCH', 'GGML_BLAS',
                     'GGML_F16C', 'GGML_BMI2', 'GGML_AVX_VNNI', 'GGML_AVX512',
                     'GGML_CPU_ALL_VARIANTS', 'GGML_BACKEND_DL'):
            self.assertIn('-D' + name + '=OFF', after)

    def test_const_derivative_uses_the_complete_original_source(self):
        original = (avx.DATA / 'repack-original.cpp').read_bytes()
        derived = avx.derive_const(original)
        self.assertEqual(len(original), 665038)
        self.assertEqual(len(derived), 665050)
        self.assertEqual(hashlib.sha256(derived).hexdigest(),
                         '971c5e716189fd945d7a2a74b3a2fa22453461606ecd97801617f633ae5b580b')
        recovered = derived
        for before, after in avx.REPLACEMENTS:
            self.assertEqual(derived.count(after), 1)
            recovered = recovered.replace(after, before)
        self.assertEqual(recovered, original)
        for bad in (original + b'\n', original.replace(b'static', b'STATIC', 1), derived):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                avx.derive_const(bad)

    def test_resealed_variant_or_guard_source_is_not_authority(self):
        directory = self.root / 'variant'
        directory.mkdir()
        for leaf in ('variant.json', 'capability.c', 'ggml-const.patch', 'repack-original.cpp'):
            (directory / leaf).write_bytes((avx.DATA / leaf).read_bytes())
        with mock.patch.object(avx, 'DATA', directory):
            avx.definition()
            with (directory / 'capability.c').open('ab') as stream:
                stream.write(b'\n')
            value = json.loads((directory / 'variant.json').read_text())
            value['capability_source'] = avx.observed_bytes((directory / 'capability.c').read_bytes())
            (directory / 'variant.json').write_text(json.dumps(value), encoding='ascii')
            with self.assertRaises(ValueError):
                avx.definition()

    def test_actual_capabilities_cover_every_permitted_processor(self):
        value = capabilities()
        self.assertIs(avx.validate_capabilities(value, expected_process_mask=3), value)
        self.assertEqual([row['bit'] for row in value['processors']], [0, 1])
        for mask in (1, 2, 5, 8, 15):
            with self.subTest(mask=mask):
                avx.validate_capabilities(capabilities(mask), expected_process_mask=mask)

    def test_every_required_instruction_flag_is_independent(self):
        for bit in (0, 9, 12, 19, 20, 26, 27, 28):
            value = capabilities()
            value['processors'][1]['leaf1_ecx'] &= ~(1 << bit)
            with self.subTest(bit=bit), self.assertRaises(ValueError):
                avx.validate_capabilities(value)
        value = capabilities()
        value['processors'][1]['leaf7_ebx'] = 0
        with self.assertRaises(ValueError):
            avx.validate_capabilities(value)

    def test_hardware_flags_without_usable_os_vector_state_refuse(self):
        for called, xcr0 in ((False, 7), (True, 0), (True, 2), (True, 4), (True, True)):
            value = capabilities()
            value['processors'][0].update(xgetbv_called=called, xcr0=xcr0)
            with self.subTest(called=called, xcr0=xcr0), self.assertRaises(ValueError):
                avx.validate_capabilities(value)
        value = capabilities()
        value['processors'][0]['maximum_leaf'] = 6
        with self.assertRaises(ValueError):
            avx.validate_capabilities(value)

    def test_missing_duplicate_foreign_and_changed_cpu_masks_refuse(self):
        values = []
        missing = capabilities(); missing['processors'].pop(); values.append(missing)
        duplicate = capabilities(); duplicate['processors'][1] = dict(duplicate['processors'][0]); values.append(duplicate)
        foreign = capabilities(); foreign['processors'][1]['bit'] = 2; values.append(foreign)
        extra = capabilities(); extra['processors'].append(dict(extra['processors'][0])); values.append(extra)
        changed = capabilities(); changed['process_mask_after'] = 1; values.append(changed)
        restored = capabilities(); restored['thread_mask_after'] = 1; values.append(restored)
        outside = capabilities(); outside['system_mask'] = 1; values.append(outside)
        for index, value in enumerate(values):
            with self.subTest(index=index), self.assertRaises(ValueError):
                avx.validate_capabilities(value)
        with self.assertRaises(ValueError):
            avx.validate_capabilities(capabilities(), expected_process_mask=1)

    def test_capability_record_types_and_extra_fields_are_strict(self):
        mutations = [('schema', True), ('pid', False), ('processor_group', -1),
                     ('process_mask', 0), ('system_mask', 2**64), ('processors', {}),
                     ('kind', 'caller-declared-avx2'), ('unknown', True)]
        for key, value in mutations:
            bad = capabilities(); bad[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                avx.validate_capabilities(bad)
        for key, value in (('bit', False), ('leaf1_ecx', True), ('leaf7_ebx', -1),
                           ('maximum_leaf', 2**32), ('xcr0', 2**64), ('xgetbv_called', 1)):
            bad = capabilities(); bad['processors'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                avx.validate_capabilities(bad)

    def test_guarded_native_refuses_before_any_dll_or_layout_call(self):
        bad = capabilities(); bad['processors'][1]['xcr0'] = 2
        for changed_loader, value in ((False, bad), (True, capabilities())):
            with self.subTest(changed_loader=changed_loader), ExitStack() as stack:
                arguments, native, count, readers = self.native_fixture(stack, value)
                if changed_loader:
                    # Real worker ordering: initial mask, post-observer mask,
                    # then the final error-path readback. No DLL call is legal.
                    avx.process_affinity.side_effect = [(3, 15), (1, 15), (3, 15)]
                with self.assertRaises(ValueError):
                    avx.guarded_native(**arguments)
                native.assert_not_called()
                count.assert_not_called()
                avx.abi.verify_layout.assert_not_called()
                self.assertTrue(all(reader.closed for reader in readers))

    def test_guarded_native_holds_all_inputs_through_success(self):
        with ExitStack() as stack:
            arguments, native, count, readers = self.native_fixture(stack)
            result = avx.guarded_native(**arguments)
            self.assertEqual(result['status'], 'GUARDED_NATIVE_PASS')
            self.assertEqual(result['runtime'], result['runtime_after'])
            self.assertEqual(result['capability'], capabilities())
            native.assert_called_once()
            count.assert_not_called()
            self.assertTrue(all(reader.closed for reader in readers))

    def test_observer_timeout_stays_primary_and_never_loads(self):
        primary = TimeoutError('inert capability child timeout after settlement')
        with ExitStack() as stack:
            arguments, native, count, readers = self.native_fixture(stack, command_error=primary)
            with self.assertRaises(TimeoutError) as caught:
                avx.guarded_native(**arguments)
            self.assertIs(caught.exception, primary)
            native.assert_not_called()
            count.assert_not_called()
            self.assertTrue(all(reader.closed for reader in readers))
        # Exercise the unchanged real Commands file/child settlement boundary.
        # The fixture replaces only its spawn payload with a harmless child;
        # it neither loads an inert EXE nor claims a native Job qualification.
        children, settled = [], []
        class Pending(Exception):
            pass
        with ExitStack() as stack:
            arguments, native, count, readers = self.native_fixture(stack)
            def start(argv, **kwargs):
                self.assertEqual(argv, [str(arguments['capability_exe'])])
                self.assertTrue(all(not reader.closed for reader in readers))
                kwargs.pop('env', None)
                child = subprocess.Popen([os.path.abspath(sys.executable), '-I', '-B', '-X', 'utf8',
                    '-c', 'import time; time.sleep(30)'], **kwargs)
                children.append(child)
                return child
            def stop(child):
                self.assertTrue(all(not reader.closed for reader in readers))
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=10)
                settled.append(child.pid)
            def emergency():
                for child in children:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=10)
            stack.callback(emergency)
            logs = self.root / 'real-owned-guard-logs'; logs.mkdir()
            commands = baseline.Commands(logs, (start, stop, lambda error: None, Pending),
                                          time.monotonic() + 15, minimum_free=0)
            clock = mock.Mock()
            clock.monotonic.side_effect = lambda: time.monotonic() + (60 if children else 0)
            clock.sleep = time.sleep
            stack.enter_context(mock.patch.object(baseline, 'time', clock))
            arguments['commands'] = commands
            with self.assertRaises(TimeoutError):
                avx.guarded_native(**arguments)
            self.assertEqual(settled, [child.pid for child in children])
            self.assertEqual(len(children), 1)
            self.assertIsNotNone(children[0].poll())
            self.assertTrue(all(reader.closed for reader in readers))
            native.assert_not_called()
            count.assert_not_called()

    def test_native_first_error_survives_later_affinity_refusal(self):
        primary = RuntimeError('inert native failure')
        def failed(*args):
            avx.process_affinity.return_value = (1, 15)
            raise primary
        with ExitStack() as stack:
            arguments, native, count, readers = self.native_fixture(stack, callback=failed)
            with self.assertRaises(RuntimeError) as caught:
                avx.guarded_native(**arguments)
            self.assertIs(caught.exception, primary)
            self.assertTrue(any('affinity' in note for note in caught.exception.__notes__))
            self.assertTrue(all(reader.closed for reader in readers))

    def test_held_native_reader_enforces_actual_file_boundary(self):
        path = self.file('held.bin', b'unchanged admitted bytes')
        expected = avx.file_receipt(path)
        if sys.platform == 'win32':
            with avx.held_input(path, expected):
                with self.assertRaises(OSError):
                    path.write_bytes(b'replacement')
                with self.assertRaises(OSError):
                    path.unlink()
        else:
            with self.assertRaises(ValueError):
                with avx.held_input(path, expected):
                    path.write_bytes(b'replacement')

    def test_reader_close_error_does_not_replace_primary(self):
        path = self.file('reader.bin')
        expected = avx.file_receipt(path)
        primary = RuntimeError('first native refusal')
        real = avx.open_reader
        class CloseFault:
            def __init__(self, stream): self.stream = stream
            def __getattr__(self, name): return getattr(self.stream, name)
            def close(self):
                self.stream.close()
                raise OSError('secondary close')
        with mock.patch.object(avx, 'open_reader', side_effect=lambda item: CloseFault(real(item))):
            with self.assertRaises(RuntimeError) as caught:
                with avx.held_input(path, expected):
                    raise primary
        self.assertIs(caught.exception, primary)
        self.assertTrue(any('secondary close' in note for note in caught.exception.__notes__))

    def test_wrong_held_input_hash_or_hardlink_never_enters(self):
        path = self.file('input.bin')
        expected = avx.file_receipt(path)
        expected['sha256'] = '0' * 64
        entered = False
        with self.assertRaises(ValueError):
            with avx.held_input(path, expected):
                entered = True
        self.assertFalse(entered)
        linked = self.root / 'linked.bin'
        os.link(path, linked)
        with self.assertRaises(ValueError):
            with avx.held_input(path, avx.file_receipt(linked)):
                self.fail('hardlink admitted')

    def test_actual_compiler_commands_require_both_vector_kernels(self):
        source, build, rows = self.command_rows()
        path = self.file('compile_commands.json', json.dumps(rows).encode('utf-8'))
        result = producer.compile_observation(path, source, build)
        self.assertEqual(len(result['selected']), 2)
        self.assertEqual(result['command_count'], 2)
        self.assertEqual(result['commands_sha256'], baseline.digest(path))

    def test_compiler_options_are_not_substituted_for_actual_commands(self):
        source, build, rows = self.command_rows()
        for flag in ('-mavx', '-mavx2', '-mfma'):
            changed = copy.deepcopy(rows)
            changed[0]['command'] = changed[0]['command'].replace(flag + ' ', '', 1)
            path = self.file('compile_commands.json', json.dumps(changed).encode('utf-8'))
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                producer.compile_observation(path, source, build)
        for changed in (rows[:1], rows + [rows[0]]):
            path = self.file('compile_commands.json', json.dumps(changed).encode('utf-8'))
            with self.assertRaises(ValueError):
                producer.compile_observation(path, source, build)

    def test_compiler_rejects_ambient_isa_or_escaped_source(self):
        source, build, rows = self.command_rows()
        for flag in ('-march=native', '-mtune=haswell', '-mf16c', '-mbmi2', '-mavx512f', '-mavxvnni', '-mamx-tile'):
            changed = copy.deepcopy(rows); changed[0]['command'] += ' ' + flag
            path = self.file('compile_commands.json', json.dumps(changed).encode('utf-8'))
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                producer.compile_observation(path, source, build)
        escaped = copy.deepcopy(rows)
        escaped[0]['file'] = str(self.file('outside.cpp'))
        path = self.file('compile_commands.json', json.dumps(escaped).encode('utf-8'))
        with self.assertRaises(ValueError):
            producer.compile_observation(path, source, build)

    def test_capability_compile_vector_is_baseline_and_owned(self):
        directory, package = self.root / 'build-a', self.root / 'package'
        directory.mkdir(); package.mkdir()
        calls = []
        raw = self.file('capabilities.json', json.dumps(capabilities()).encode('ascii'))
        def command(label, argv, **kwargs):
            calls.append((label, argv, kwargs))
            if label.endswith('-compile-capability'):
                actual_source = Path(argv[-3]).read_text(encoding='utf-8')
                expected_guard = (
                    '#ifndef _WIN32_WINNT\n'
                    '#define _WIN32_WINNT 0x0601\n'
                    '#elif _WIN32_WINNT < 0x0601\n'
                    '#error "The capability observer requires Windows 7 or newer API declarations."\n'
                    '#endif\n')
                self.assertIn(expected_guard, actual_source)
                self.assertEqual(actual_source.count('#define _WIN32_WINNT'), 1)
                self.assertLess(actual_source.index(expected_guard), actual_source.index('#include <windows.h>'))
                self.assertFalse(any(value.startswith(('-D_WIN32_WINNT', '-U_WIN32_WINNT')) for value in argv))
                (package / 'capability.exe').write_bytes(b'inert PE fixture')
                return self.file('compile.log', b'')
            return raw
        commands = mock.Mock(); commands.run.side_effect = command
        with mock.patch.object(producer, 'inspect_file', return_value={'dll': False, 'subsystem': 3}):
            receipt = producer.compile_capability('build-a', directory=directory, package=package,
                tools={'zig': self.root / 'zig.exe'}, commands=commands, env={'fixture': 'isolated'})
        argv = calls[0][1]
        for flag in avx.BASELINE_FLAGS:
            self.assertEqual(argv.count(flag), 1)
        self.assertNotIn('-mavx', argv); self.assertNotIn('-mavx2', argv); self.assertNotIn('-mfma', argv)
        self.assertEqual(calls[0][2]['timeout'], 300)
        self.assertEqual(calls[1][2]['timeout'], 15)
        self.assertEqual(receipt['source'], avx.observed_bytes((directory / 'capability.c').read_bytes()))
        self.assertEqual(receipt['observation'], capabilities())

    def test_real_git_derivative_inventory_rejects_unlisted_changes(self):
        repo = self.root / 'repo'
        repo.mkdir()
        def git(*args):
            return subprocess.run(['git', '-C', str(repo), *args], check=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
        git('init', '-q')
        git('config', 'user.name', 'Inert source fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('config', 'core.autocrlf', 'false')
        (repo / 'first.txt').write_bytes(b'original first\n')
        (repo / 'second.txt').write_bytes(b'original second\n')
        git('add', '--', 'first.txt', 'second.txt')
        git('commit', '-q', '-m', 'inert fixture')
        original = baseline.verify_repository(repo, git('rev-parse', 'HEAD').decode().strip())
        (repo / 'first.txt').write_bytes(b'exact derivative\n')
        changes = {'first.txt': avx.affinity.git_blob(b'exact derivative\n')}
        actual = avx.verify_tree(repo, original, changes, git=baseline.git)
        self.assertEqual(actual['files']['first.txt'], changes['first.txt'])
        (repo / 'second.txt').write_bytes(b'unapproved edit\n')
        with self.assertRaises(ValueError):
            avx.verify_tree(repo, original, changes, git=baseline.git)
        (repo / 'second.txt').write_bytes(b'original second\n')
        (repo / 'extra.txt').write_bytes(b'untracked\n')
        with self.assertRaises(ValueError):
            avx.verify_tree(repo, original, changes, git=baseline.git)

    def test_complete_origin_inventory_is_required_not_only_changed_hash(self):
        repo = self.root / 'empty-repo'; repo.mkdir()
        original = {'commit': 'a' * 40, 'tree': 'b' * 40, 'files': {'required.txt': 'c' * 40}}
        def git(root, *args):
            if args == ('rev-parse', 'HEAD'): return b'a' * 40 + b'\n'
            if args == ('rev-parse', 'HEAD^{tree}'): return b'b' * 40 + b'\n'
            if args[0] == 'status': return b''
            if args[0] == 'ls-files': return b''
            raise AssertionError(args)
        with self.assertRaises(ValueError):
            avx.verify_tree(repo, original, {}, git=git)

    def test_native_result_requires_exact_guard_and_runtime_receipts(self):
        package = self.root / 'package'; package.mkdir()
        dll = package / 'libomnivoice.dll'; dll.write_bytes(b'inert DLL')
        cap = {'binary': {'bytes': 12, 'sha256': 'a' * 64}}
        valid = dict(schema=1, kind='omnivoice-avx2-guarded-native-observation',
            variant=avx.CONTRACT['variant'], status='GUARDED_NATIVE_PASS', mode='abi',
            capability_binary=cap['binary'], capability_source=avx.CONTRACT['capability_source'],
            runtime=avx.file_receipt(dll), runtime_after=avx.file_receipt(dll),
            capability=capabilities(), native={'result': 'inert ABI'}, model_inference='NOT_RUN',
            product_profile_admission='NOT_GRANTED')
        output = self.file('native.json', json.dumps(valid).encode('ascii'))
        commands = mock.Mock(); commands.run.return_value = output
        kwargs = dict(target=dll, package=package, capability=cap, layout_path=package / 'layout.json',
                      control_commit='1' * 40, product=self.root / 'product', commands=commands, env={})
        self.assertEqual(producer.native_command('build-a', 'abi', **kwargs), valid['native'])
        (package / 'guarded-abi.json').unlink()
        for key, value in (('variant', 'legacy'), ('capability_binary', {'bytes': 13, 'sha256': 'a' * 64}),
                           ('runtime_after', {'bytes': 0, 'sha256': '0' * 64}),
                           ('capability_source', {}), ('product_profile_admission', 'GRANTED')):
            bad = copy.deepcopy(valid); bad[key] = value
            output.write_text(json.dumps(bad), encoding='ascii')
            with self.subTest(key=key), self.assertRaises(ValueError):
                producer.native_command('build-a', 'abi', **kwargs)

    def test_actual_isolated_cli_imports_from_foreign_working_directory(self):
        for leaf in ('res02_omnivoice_avx2.py', 'prepare_res02_omnivoice_avx2.py'):
            result = subprocess.run([os.path.abspath(sys.executable), '-I', '-B', '-X', 'utf8',
                                     str(SCRIPTS / leaf), '--help'],
                                    cwd=self.root, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
            self.assertIn(b'usage:', result.stdout)

    def test_plan_is_separate_and_cannot_start_build_or_acquisition(self):
        output = io.StringIO()
        with mock.patch.object(producer, 'build', side_effect=AssertionError('native build called')), \
             mock.patch.object(producer, 'download', side_effect=AssertionError('download called')), \
             mock.patch.object(sys, 'stdout', output):
            producer.main(['plan'])
        value = json.loads(output.getvalue())
        self.assertEqual(value['variant']['variant'], 'res02-omnivoice-avx2-fma-affinity-v1')
        self.assertEqual(value['existing_profiles'], 'UNCHANGED')
        self.assertEqual(value['build'], 'NOT_RUN')
        self.assertEqual(value['model_inference'], 'NOT_RUN')


EXPECTED_TESTS = 24


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries))
    receipt = dict(schema=1, scope='portable AVX2 source/pre-load boundaries only',
                   tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                   skipped=len(result.skipped), python=sys.version, executable=sys.executable,
                   isolated=bool(sys.flags.isolated), no_bytecode=bool(sys.dont_write_bytecode),
                   utf8_mode=sys.flags.utf8_mode, native_capability='NOT_RUN',
                   native_build='NOT_RUN', model_inference='NOT_RUN')
    baseline.write_json(args.output, receipt)
    if not result.wasSuccessful() or result.skipped or result.testsRun != EXPECTED_TESTS:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

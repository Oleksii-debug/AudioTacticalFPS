"""Portable producer boundaries; these tests do not build or load a native engine."""
from __future__ import annotations

import argparse
import ast
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import prepare_res02_omnivoice_cpu as producer
import res02_omnivoice_cpu_abi as abi
import res02_omnivoice_cpu_pe as pe


def pe_image():
    raw = bytearray(0x1400)
    raw[:2] = b'MZ'
    struct.pack_into('<I', raw, 0x3c, 0x80)
    raw[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', raw, 0x84, 0x8664, 1, 0, 0, 0, 240, 0x2022)
    struct.pack_into('<H', raw, 0x98, 0x20b)
    struct.pack_into('<I', raw, 0x98 + 60, 0x200)
    struct.pack_into('<HH', raw, 0x98 + 68, 3, 0x160)
    struct.pack_into('<I', raw, 0x98 + 108, 16)
    struct.pack_into('<II', raw, 0x98 + 112, 0x1100, 0x300)
    struct.pack_into('<II', raw, 0x98 + 120, 0x1500, 40)
    raw[0x188:0x190] = b'.text\0\0\0'
    struct.pack_into('<IIII', raw, 0x190, 0x1200, 0x1000, 0x1200, 0x200)
    struct.pack_into('<I', raw, 0x188 + 36, 0x60000020)
    names = sorted(pe.EXPECTED_EXPORTS)
    struct.pack_into('<IIHHIIIIIII', raw, 0x300, 0, 0, 0, 0, 0, 1,
                     len(names), len(names), 0x1140, 0x1180, 0x11c0)
    cursor = 0x1200
    for index, name in enumerate(names):
        struct.pack_into('<I', raw, 0x340 + 4 * index, 0x1800 + index)
        struct.pack_into('<I', raw, 0x380 + 4 * index, cursor)
        struct.pack_into('<H', raw, 0x3c0 + 2 * index, index)
        encoded = name.encode('ascii') + b'\0'
        offset = cursor - 0x1000 + 0x200
        raw[offset:offset + len(encoded)] = encoded
        cursor += len(encoded)
    struct.pack_into('<IIIII', raw, 0x700, 0, 0, 0, 0x1540, 0)
    raw[0x740:0x74d] = b'kernel32.dll\0'
    return raw


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def archive(self, members):
        path = self.root / 'tool.zip'
        with zipfile.ZipFile(path, 'w') as output:
            for name, data in members:
                output.writestr(name, data)
        row = dict(bytes=path.stat().st_size, sha256=producer.digest(path))
        return path, row

    def test_exact_archive_and_all_extracted_bytes_are_checked(self):
        archive, row = self.archive([('tool/bin/compiler.exe', b'compiler'),
                                     ('tool/share/header.h', b'header')])
        destination = self.root / 'expanded'
        inventory = producer.extract_zip(archive, destination, row)
        self.assertEqual(inventory['files']['tool/bin/compiler.exe']['sha256'],
                         hashlib.sha256(b'compiler').hexdigest())
        producer.verify_extracted(destination, inventory)
        (destination / 'tool/share/header.h').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'inventory changed'):
            producer.verify_extracted(destination, inventory)

    def test_wrong_archive_digest_is_rejected_before_extraction(self):
        archive, row = self.archive([('tool.exe', b'compiler')])
        row['sha256'] = '0' * 64
        destination = self.root / 'expanded'
        with self.assertRaisesRegex(ValueError, 'exact verified'):
            producer.extract_zip(archive, destination, row)
        self.assertFalse(destination.exists())

    def test_traversal_ads_reserved_names_and_windows_aliases_are_rejected(self):
        for name in ('../escape', '/absolute', 'folder\\escape', 'file:stream', 'a//b',
                     'CON.txt', 'a/COM1', 'a/trailing.', 'a/trailing ', 'a/./b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                producer.member_name(name)

    def test_linked_zip_member_is_not_extracted(self):
        linked = zipfile.ZipInfo('tool/alias')
        linked.create_system = 3
        linked.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive, row = self.archive([(linked, b'../../outside')])
        with self.assertRaisesRegex(ValueError, 'linked'):
            producer.extract_zip(archive, self.root / 'expanded', row)
        self.assertFalse((self.root / 'outside').exists())

    def test_case_colliding_members_are_refused(self):
        archive, row = self.archive([('TOOL.exe', b'a'), ('tool.exe', b'b')])
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            producer.extract_zip(archive, self.root / 'expanded', row)

    def test_added_empty_directory_invalidates_extracted_inventory(self):
        archive, row = self.archive([('tool.exe', b'compiler')])
        directory = self.root / 'expanded'
        inventory = producer.extract_zip(archive, directory, row)
        (directory / 'unexpected').mkdir()
        with self.assertRaisesRegex(ValueError, 'inventory changed'):
            producer.verify_extracted(directory, inventory)

    def test_download_requires_exact_length_and_hash(self):
        data = b'public synthetic archive'
        row = dict(url='https://github.com/example/archive.zip', bytes=len(data),
                   sha256=hashlib.sha256(data).hexdigest())
        class Response(io.BytesIO):
            status, headers = 200, {}
            def geturl(self):
                return row['url']
        opener = mock.Mock()
        opener.open.return_value = Response(data)
        result = producer.download(row, self.root / 'ok.zip', deadline=time.monotonic() + 60, opener=opener)
        self.assertEqual(result['sha256'], row['sha256'])
        opener.open.return_value = Response(data + b'x')
        with self.assertRaisesRegex(ValueError, 'exact length'):
            producer.download(row, self.root / 'too-large.zip', deadline=time.monotonic() + 60, opener=opener)
        opener.open.return_value = Response(b'X' * len(data))
        with self.assertRaisesRegex(ValueError, 'official digest'):
            producer.download(row, self.root / 'wrong.zip', deadline=time.monotonic() + 60, opener=opener)

    def test_download_does_not_accept_cross_host_redirect(self):
        for url in ('http://ziglang.org/a', 'https://example.invalid/a',
                    'https://user:secret@github.com/a', 'https://github.com:444/a'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                producer.allowed_url(url)

    def test_primary_download_read_error_survives_response_close_error(self):
        primary = OSError('original network read')
        class Response(io.BytesIO):
            status, headers = 200, {}
            def geturl(self):
                return 'https://ziglang.org/archive.zip'
            def read(self, size):
                raise primary
            def close(self):
                already_closed = self.closed
                super().close()
                if not already_closed:
                    raise OSError('secondary close')
        opener = mock.Mock()
        opener.open.return_value = Response(b'')
        with self.assertRaises(OSError) as caught:
            producer.download(dict(url='https://ziglang.org/archive.zip', bytes=1, sha256='0'*64),
                              self.root / 'partial.zip', deadline=time.monotonic() + 60, opener=opener)
        self.assertIs(caught.exception, primary)
        self.assertTrue(any('secondary close' in note for note in primary.__notes__))

    def test_primary_writer_failure_survives_close_failure(self):
        first = OSError('write failed')
        class BadClose:
            def close(self):
                raise OSError('close failed')
        with self.assertRaises(OSError) as caught:
            with producer.closing_primary(BadClose()):
                raise first
        self.assertIs(caught.exception, first)
        self.assertIn('close failed', first.__notes__[0])

    def test_successful_body_does_not_hide_close_failure(self):
        class BadClose:
            def close(self):
                raise OSError('close failed')
        with self.assertRaisesRegex(OSError, 'close failed'):
            with producer.closing_primary(BadClose()):
                pass

    def git_fixture(self):
        root = self.root / 'repo'
        root.mkdir()
        executable = shutil.which('git')
        self.assertIsNotNone(executable, 'The source gate requires real Git.')
        def command(*arguments):
            return subprocess.check_output([executable, '-C', str(root), '-c', 'user.name=Fixture',
                '-c', 'user.email=fixture@example.invalid', '-c', 'core.autocrlf=false', *arguments],
                env=producer.git_environment(), stderr=subprocess.PIPE)
        command('init')
        (root / 'payload.txt').write_bytes(b'original\n')
        (root / '.gitignore').write_bytes(b'*.ignored\n')
        command('add', '.')
        command('commit', '-m', 'bounded fixture')
        return root, command, command('rev-parse', 'HEAD').decode().strip(), command('rev-parse', 'HEAD^{tree}').decode().strip()

    def test_real_git_source_identity_is_admitted(self):
        root, _, commit, tree = self.git_fixture()
        observed = producer.verify_repository(root, commit, tree)
        self.assertEqual(observed['commit'], commit)
        self.assertIn('payload.txt', observed['files'])

    def test_assume_unchanged_does_not_hide_changed_source_bytes(self):
        root, command, commit, tree = self.git_fixture()
        command('update-index', '--assume-unchanged', 'payload.txt')
        (root / 'payload.txt').write_bytes(b'changed!\n')
        self.assertEqual(command('status', '--porcelain=v1'), b'')
        with self.assertRaisesRegex(ValueError, 'Actual source bytes'):
            producer.verify_repository(root, commit, tree)

    def test_ignored_executable_extra_is_rejected(self):
        root, _, commit, tree = self.git_fixture()
        (root / 'extra.ignored').write_bytes(b'not committed')
        with self.assertRaisesRegex(ValueError, 'ignored or untracked'):
            producer.verify_repository(root, commit, tree)

    def test_wrong_source_tree_is_rejected(self):
        root, _, commit, _ = self.git_fixture()
        with self.assertRaisesRegex(ValueError, 'tree mismatch'):
            producer.verify_repository(root, commit, '0' * 40)

    def commands(self, *, code=0, poll_error=None, stop_error=None):
        directory = self.root / 'logs'
        directory.mkdir()
        events, streams = [], []
        class Pending(RuntimeError):
            pass
        class Process:
            pid = 12345
            def poll(self):
                events.append('poll')
                if poll_error is not None:
                    raise poll_error
                return code
        def start(arguments, **kwargs):
            events.append('spawn')
            streams.extend([kwargs['stdout'], kwargs['stderr']])
            kwargs['stdout'].write(b'full original output\n')
            kwargs['stdout'].flush()
            return Process()
        def stop(process):
            self.assertFalse(any(stream.closed for stream in streams))
            events.append('stop')
            if stop_error is not None:
                raise stop_error
        def settle(error):
            self.assertFalse(any(stream.closed for stream in streams))
            events.append('settle')
        command = producer.Commands(directory, (start, stop, settle, Pending),
                                    time.monotonic() + 60, minimum_free=0)
        return command, events, streams, Pending

    def invoke(self, command):
        return command.run('synthetic', [str(Path(sys.executable).resolve())],
                           cwd=self.root, timeout=30)

    def test_success_settles_family_before_log_streams_close(self):
        command, events, streams, _ = self.commands()
        with mock.patch('builtins.print') as emitted:
            path = self.invoke(command)
        emitted.assert_not_called()
        self.assertEqual(events, ['spawn', 'poll', 'stop'])
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(path.read_bytes(), b'full original output\n')
        self.assertEqual(command.rows[0]['status'], 'PASS')

    def test_exception_after_actual_spawn_boundary_still_settles_owner(self):
        first = RuntimeError('post-spawn observation failed')
        command, events, streams, _ = self.commands(poll_error=first)
        with self.assertRaises(RuntimeError) as caught:
            self.invoke(command)
        self.assertIs(caught.exception, first)
        self.assertEqual(events[-1], 'stop')
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(command.rows[0]['status'], 'FAIL')

    def test_clock_exception_after_spawn_is_inside_retaining_finally(self):
        command, events, _, _ = self.commands()
        count = 0
        first = RuntimeError('clock failed after spawn')
        def clock():
            nonlocal count
            count += 1
            if count == 2:
                raise first
            return 1.0
        with mock.patch.object(producer.time, 'monotonic', side_effect=clock):
            with self.assertRaises(RuntimeError) as caught:
                self.invoke(command)
        self.assertIs(caught.exception, first)
        self.assertEqual(events[-1], 'stop')

    def test_secondary_timing_failure_cannot_mask_the_primary_operation_error(self):
        first = ValueError('original operation failure')
        command, events, streams, _ = self.commands(poll_error=first)
        with mock.patch.object(producer.time, 'monotonic',
                               side_effect=[1.0, OSError('timing observation failed')]):
            with self.assertRaises(ValueError) as caught:
                self.invoke(command)
        self.assertIs(caught.exception, first)
        self.assertEqual(events[-1], 'stop')
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(command.rows[0]['status'], 'FAIL')
        self.assertIsNone(command.rows[0]['elapsed_seconds'])
        self.assertTrue(any('timing observation failed' in note for note in first.__notes__))

    def test_primary_failure_survives_cleanup_and_receipt_failures(self):
        first = ValueError('first operation failure')
        command, events, _, _ = self.commands(poll_error=first, stop_error=OSError('stop diagnostic'))
        with mock.patch.object(producer, 'write_json', side_effect=OSError('receipt failed')), \
                mock.patch('builtins.print', side_effect=OSError('primary log failed')):
            with self.assertRaises(ValueError) as caught:
                self.invoke(command)
        self.assertIs(caught.exception, first)
        self.assertIn('stop', events)
        self.assertTrue(any('stop diagnostic' in note for note in first.__notes__))
        self.assertTrue(any('receipt failed' in note for note in first.__notes__))
        self.assertTrue(any('primary log failed' in note for note in first.__notes__))

    def test_pending_cleanup_is_settled_before_stream_release_and_still_fails(self):
        command, events, streams, Pending = self.commands()
        pending = Pending('owned cleanup pending')
        start, _, settle, kind = command.helpers
        def stop(process):
            events.append('stop')
            raise pending
        command.helpers = start, stop, settle, kind
        with self.assertRaises(Pending) as caught:
            self.invoke(command)
        self.assertIs(caught.exception, pending)
        self.assertEqual(events[-2:], ['stop', 'settle'])
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(command.rows[0]['status'], 'FAIL')

    def test_nonzero_exit_retains_original_full_log_and_cannot_pass(self):
        command, events, streams, _ = self.commands(code=7)
        start, stop, settle, pending = command.helpers
        stderr = b'\xff\xfe original non-UTF8 compiler output\r\n'
        def with_stderr(*args, **kwargs):
            child = start(*args, **kwargs)
            kwargs['stderr'].write(stderr)
            return child
        command.helpers = with_stderr, stop, settle, pending
        output = io.StringIO()
        with mock.patch('sys.stdout', output):
            with self.assertRaisesRegex(RuntimeError, 'status 7'):
                self.invoke(command)
        self.assertEqual(command.rows[0]['exit_code'], 7)
        self.assertIn('stop', events)
        self.assertTrue(all(stream.closed for stream in streams))
        out_path = self.root / 'logs/00-synthetic.stdout.log'
        err_path = self.root / 'logs/00-synthetic.stderr.log'
        self.assertEqual(out_path.read_bytes(), b'full original output\n')
        self.assertEqual(err_path.read_bytes(), stderr)
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        prefix = 'OMNIVOICE_FAILED_COMMAND_DIAGNOSTIC '
        self.assertTrue(lines[0].startswith(prefix))
        observed = json.loads(lines[0][len(prefix):])
        self.assertEqual(observed['command']['status'], 'FAIL')
        self.assertEqual(observed['command']['exit_code'], 7)
        stdout = observed['streams']['stdout']
        self.assertEqual(stdout, dict(path=out_path.name, bytes=21,
            sha256=hashlib.sha256(b'full original output\n').hexdigest(),
            content_status='FULL_UTF8', text='full original output\n'))
        error = observed['streams']['stderr']
        self.assertEqual(error['content_status'], 'FULL_BASE64')
        self.assertEqual(base64.b64decode(error['base64'], validate=True), stderr)
        self.assertEqual(error['bytes'], len(stderr))
        self.assertEqual(error['sha256'], hashlib.sha256(stderr).hexdigest())
        # A larger original remains untouched and fully hashed, but its body
        # is not copied into an unbounded primary log.
        with mock.patch.object(producer, 'MAX_PRIMARY_DIAGNOSTIC', 4):
            bounded = producer.command_log_observation(out_path)
        self.assertEqual(bounded, dict(path=out_path.name, bytes=21,
            sha256=stdout['sha256'], content_status='NOT_EMITTED_SIZE_BOUND'))
        self.assertEqual(out_path.read_bytes(), b'full original output\n')
        # One unavailable observation must not hide the other original stream.
        with mock.patch('sys.stdout', io.StringIO()) as destination:
            producer.emit_failed_command_diagnostic(command.rows[0], self.root / 'absent.log', err_path)
        partial = json.loads(destination.getvalue()[len(prefix):])
        self.assertEqual(partial['streams']['stdout']['content_status'], 'OBSERVATION_FAILED')
        self.assertEqual(partial['streams']['stderr']['sha256'], error['sha256'])

    def test_log_bound_failure_still_settles_process(self):
        command, events, _, _ = self.commands()
        with mock.patch.object(producer, 'MAX_LOG', 4), self.assertRaisesRegex(RuntimeError, 'log byte bound'):
            self.invoke(command)
        self.assertIn('stop', events)

    def test_expired_deadline_cannot_spawn(self):
        command, events, _, _ = self.commands()
        command.deadline = 0
        with self.assertRaises(TimeoutError):
            self.invoke(command)
        self.assertEqual(events, [])

    def test_runtime_pe_imports_and_all_exports_are_observed(self):
        image = pe.require_runtime(pe.inspect_bytes(bytes(pe_image()), exports=True))
        self.assertEqual(image['imports'], ['kernel32.dll'])
        self.assertEqual(set(image['exports']), pe.EXPECTED_EXPORTS)
        self.assertEqual(image['machine'], 'x86_64')
        with mock.patch.object(producer, 'command_log_observation') as observation:
            self.assertIs(producer.require_observed_runtime(image, self.root / 'not-created.json'), image)
        observation.assert_not_called()
        original = json.loads((SCRIPTS.parent / 'docs/evidence/res02-omnivoice-cpu-source-20261203/'
            'fourth-pe-refusal/pe-observation.json').read_bytes())
        self.assertEqual(original['subsystem'], 2)
        self.assertTrue(original['dll'])
        self.assertEqual(original['dll_characteristics'], 0x160)
        self.assertEqual(set(original['exports']), pe.EXPECTED_EXPORTS)
        self.assertEqual(original['ordinal_only_exports'], 0)
        self.assertEqual(original['delayed_imports'], [])
        with self.assertRaisesRegex(ValueError, 'ABI export contract'):
            pe.require_runtime(original)

    def test_truncated_wrong_arch_and_overlapping_pe_sections_are_rejected(self):
        cases = [bytes(pe_image())[:64]]
        wrong = pe_image()
        struct.pack_into('<H', wrong, 0x84, 0x14c)
        cases.append(bytes(wrong))
        overlap = pe_image()
        struct.pack_into('<H', overlap, 0x86, 2)
        overlap[0x1b0:0x1d8] = overlap[0x188:0x1b0]
        cases.append(bytes(overlap))
        for value in cases:
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                pe.inspect_bytes(value, exports=True)

    def test_forwarded_runtime_export_is_rejected(self):
        value = pe_image()
        struct.pack_into('<I', value, 0x340, 0x1200)
        with self.assertRaisesRegex(ValueError, 'Forwarded'):
            pe.inspect_bytes(bytes(value), exports=True)

    def test_import_path_instead_of_basename_is_rejected(self):
        value = pe_image()
        value[0x740:0x74d] = b'../evil.dll\0\0'
        with self.assertRaisesRegex(ValueError, 'basename'):
            pe.inspect_bytes(bytes(value), exports=True)

    def test_missing_import_terminator_is_rejected(self):
        value = pe_image()
        struct.pack_into('<I', value, 0x98 + 124, 20)
        with self.assertRaisesRegex(ValueError, 'terminator'):
            pe.inspect_bytes(bytes(value), exports=True)

    def test_missing_required_export_cannot_admit_runtime(self):
        image = pe.inspect_bytes(bytes(pe_image()), exports=True)
        image['exports'].pop('ov_version')
        with self.assertRaisesRegex(ValueError, 'ABI export contract'):
            pe.require_runtime(image)
        path = self.root / 'pe-observation.json'
        producer.write_json(path, image)
        original = path.read_bytes()
        output = io.StringIO()
        with mock.patch('sys.stdout', output):
            with self.assertRaisesRegex(ValueError, 'ABI export contract'):
                producer.require_observed_runtime(image, path)
        prefix = 'OMNIVOICE_REJECTED_PE_DIAGNOSTIC '
        line = output.getvalue()
        self.assertTrue(line.startswith(prefix))
        recorded = json.loads(line[len(prefix):])
        observed = recorded['observation']
        self.assertEqual(observed['bytes'], len(original))
        self.assertEqual(observed['sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual(observed['text'].encode('utf-8'), original)
        self.assertEqual(observed['content_status'], 'FULL_UTF8')
        self.assertEqual(json.loads(observed['text']), image)
        self.assertEqual(recorded['error_type'], 'ValueError')
        self.assertEqual(path.read_bytes(), original)
        for boundary in ('observe', 'print'):
            with self.subTest(boundary=boundary):
                first = ValueError('original exact PE refusal')
                target = (mock.patch.object(producer, 'command_log_observation',
                                             side_effect=OSError('observer fault'))
                          if boundary == 'observe'
                          else mock.patch('builtins.print', side_effect=OSError('print fault')))
                with mock.patch.object(producer, 'require_runtime', side_effect=first), target:
                    with self.assertRaises(ValueError) as raised:
                        producer.require_observed_runtime(image, path)
                self.assertIs(raised.exception, first)
                self.assertTrue(any('diagnostic failure' in note for note in first.__notes__))
        with mock.patch.object(producer, 'MAX_PRIMARY_DIAGNOSTIC', 1), mock.patch('sys.stdout', io.StringIO()) as output:
            with self.assertRaisesRegex(ValueError, 'ABI export contract'):
                producer.require_observed_runtime(image, path)
            bounded = json.loads(output.getvalue()[len(prefix):])['observation']
        self.assertEqual(bounded['content_status'], 'NOT_EMITTED_SIZE_BOUND')
        self.assertEqual(bounded['sha256'], hashlib.sha256(original).hexdigest())
        self.assertNotIn('text', bounded)

    def test_dependency_graph_visits_transitive_system_edges_and_cycles(self):
        paths = {name: self.root / name for name in ('libomnivoice.dll', 'kernel32.dll', 'ntdll.dll')}
        for path in paths.values():
            path.write_bytes(b'synthetic structure')
        edges = {'libomnivoice.dll': ['kernel32.dll'], 'kernel32.dll': ['ntdll.dll'],
                 'ntdll.dll': ['kernel32.dll']}
        def inspect(path):
            return dict(name=path.name, imports=edges[path.name],
                delayed_imports=['optional-os.dll'] if path.name == 'kernel32.dll' else [],
                bytes=path.stat().st_size, sha256=producer.digest(path))
        resolve = mock.Mock(side_effect=lambda name: paths[name])
        result = abi.dependency_closure(paths['libomnivoice.dll'],
                resolve_system=resolve, inspector=inspect)
        self.assertEqual({Path(row['path']).name for row in result['files']}, set(paths))
        self.assertEqual(len(result['edges']), 3)
        self.assertEqual(result['system_delay_declarations'], [{
            'source': str(paths['kernel32.dll']), 'name': 'optional-os.dll',
            'parent_bytes': paths['kernel32.dll'].stat().st_size,
            'parent_sha256': producer.digest(paths['kernel32.dll']), 'kind': 'delay',
            'status': 'SYSTEM32_DELAY_DECLARED_NOT_EXPLICITLY_LOADED'}])
        self.assertNotIn('optional-os.dll', [call.args[0] for call in resolve.call_args_list])
        self.assertEqual(result['native_loader_transitive_attempts'], 'NOT_OBSERVED')
        self.assertEqual({Path(row['path']).name: row['source_kind'] for row in result['files']},
            {'libomnivoice.dll': 'package', 'kernel32.dll': 'system32', 'ntdll.dll': 'system32'})

    def test_unresolved_system_dependency_is_not_reclassified_as_complete(self):
        root, system = self.root / 'libomnivoice.dll', self.root / 'kernel32.dll'
        root.write_bytes(b'synthetic runtime')
        system.write_bytes(b'synthetic system')
        for source_kind, kind in (('package', 'eager'), ('package', 'delay'), ('system32', 'eager')):
            parent = root if source_kind == 'package' else system
            first = ValueError('outside System32')
            def inspect(path):
                direct = ['kernel32.dll'] if path == root and source_kind == 'system32' else []
                delayed = []
                if path == parent:
                    (direct if kind == 'eager' else delayed).append('unexpected.dll')
                return dict(imports=direct, delayed_imports=delayed,
                    bytes=path.stat().st_size, sha256=producer.digest(path))
            def resolve(name):
                if name == 'kernel32.dll':
                    return system
                raise first
            with self.subTest(source_kind=source_kind, kind=kind):
                with mock.patch('sys.stdout', io.StringIO()) as output:
                    with self.assertRaisesRegex(ValueError, 'outside') as caught:
                        abi.dependency_closure(root, inspector=inspect, resolve_system=resolve)
                self.assertIs(caught.exception, first)
                prefix = 'OMNIVOICE_DEPENDENCY_EDGE_FAILURE '
                frame = json.loads(output.getvalue()[len(prefix):])
                self.assertEqual(frame['source'], str(parent))
                self.assertEqual(frame['source_kind'], source_kind)
                self.assertEqual(frame['import_kind'], kind)
                self.assertEqual(frame['imported'], 'unexpected.dll')
                self.assertEqual(frame['parent_sha256'], producer.digest(parent))
                self.assertEqual(frame['parent_bytes'], parent.stat().st_size)
                with mock.patch('builtins.print', side_effect=OSError('observer output failed')):
                    with self.assertRaises(ValueError) as retained:
                        abi.dependency_closure(root, inspector=inspect, resolve_system=resolve)
                self.assertIs(retained.exception, first)
                self.assertIn('observer output failed', '\n'.join(first.__notes__))
        def oversized(path):
            return dict(imports=['kernel32.dll'] if path == root else [],
                delayed_imports=[] if path == root else ['optional-os.dll'] * 4096,
                bytes=path.stat().st_size, sha256=producer.digest(path))
        with self.assertRaisesRegex(ValueError, 'edge bound'):
            abi.dependency_closure(root, inspector=oversized,
                                   resolve_system=lambda name: system)

    def test_independent_x64_layout_oracle_covers_tail_and_callbacks(self):
        value = abi.expected_layout()
        self.assertEqual(value['pointer_bytes'], 8)
        self.assertEqual({name: row['size'] for name, row in value['structures'].items()},
                         {'ov_init_params': 40, 'ov_audio': 24, 'ov_voice_ref': 16, 'ov_tts_params': 168})
        request = value['structures']['ov_tts_params']['offsets']
        self.assertEqual({key: request[key] for key in ('mg_seed', 'cancel', 'on_chunk', 'postproc')},
                         {'mg_seed': 72, 'cancel': 128, 'on_chunk': 144, 'postproc': 160})
        generated = abi.layout_source()
        self.assertIn('OV_ABI_VERSION', generated)
        self.assertIn('offsetof(struct ov_tts_params, postproc)', generated)
        self.assertIn('_Alignof(struct ov_voice_ref)', generated)

    def test_voice_reference_uses_the_exact_public_header_member_names(self):
        # a5bd24f6/src/omnivoice.h, Git blob d0170eb91bca6d69d39b9d4b86996564fad71615.
        # The C compiler checks these names against that independently acquired header.
        self.assertEqual(abi.expected_layout()['structures']['ov_voice_ref']['offsets'],
                         {'ref_codes': 0, 'ref_T': 8, 'num_codebooks': 12})
        generated = abi.layout_source()
        for field in ('ref_codes', 'ref_T', 'num_codebooks'):
            self.assertIn('offsetof(struct ov_voice_ref, ' + field + ')', generated)
        self.assertNotIn('offsetof(struct ov_voice_ref, codes)', generated)

    def test_one_compiled_offset_mismatch_is_rejected(self):
        value = copy.deepcopy(abi.expected_layout())
        value['structures']['ov_tts_params']['offsets']['cancel'] += 8
        with self.assertRaisesRegex(ValueError, 'Compiled C ABI layout'):
            abi.verify_layout(value)

    def test_cpu_configuration_disables_discovery_downloads_and_host_isa(self):
        options = set(producer.cmake_options())
        for value in ('-DOMNIVOICE_SHARED=ON', '-DBUILD_SHARED_LIBS=OFF',
                      '-DGGML_NATIVE=OFF', '-DGGML_AVX2=OFF', '-DGGML_VULKAN=OFF',
                      '-DGGML_OPENMP=OFF', '-DGGML_OPENMP_FETCH=OFF', '-DGGML_CPU_KLEIDIAI=OFF',
                      '-DGGML_ACCELERATE=OFF', '-DGGML_CPU_HBM=OFF', '-DGGML_CANN=OFF', '-DGGML_WEBGPU=OFF',
                      '-DGGML_OPENVINO=OFF', '-DGGML_ET=OFF', '-DGGML_ET_SYSEMU=OFF',
                      '-DGGML_OPENCL=OFF', '-DGGML_HEXAGON=OFF', '-DGGML_ZENDNN=OFF',
                      '-DGGML_ZDNN=OFF', '-DGGML_VIRTGPU=OFF', '-DGGML_VIRTGPU_BACKEND=OFF',
                      '-DFETCHCONTENT_FULLY_DISCONNECTED=ON', '-DCMAKE_DISABLE_FIND_PACKAGE_CUDAToolkit=ON'):
            self.assertIn(value, options)
        toolchain = producer.toolchain_text(self.root / 'zig.exe', self.root / 'source')
        self.assertIn('CMAKE_CXX_COMPILER_ARG1 c++', toolchain)
        self.assertIn('<CMAKE_AR> ar qc', producer.platform_rules_text())
        # Zig's CPU/feature parser splits at '-' before LLVM receives a model.
        # Its exact x86_64 model maps to LLVM's x86-64; pass Zig's spelling
        # for both selectors instead of the already-observed rejected aliases.
        self.assertEqual(toolchain.count('-march=x86_64 -mtune=x86_64'), 2)
        for language in ('C', 'CXX'):
            flags = next(line for line in toolchain.splitlines()
                         if line.startswith('set(CMAKE_' + language + '_FLAGS_INIT '))
            self.assertIn('-march=x86_64 -mtune=x86_64', flags)
        self.assertNotIn('-march=x86-64', toolchain)
        self.assertNotIn('-mtune=x86-64', toolchain)
        self.assertNotIn('-mtune=generic', toolchain)
        self.assertNotIn('-march=native', toolchain)
        self.assertNotIn('-mtune=native', toolchain)
        # Zig's actual COFF parser accepts -Brepro, not GNU timestamp switches.
        # Preserve the same deterministic-link and PE protection request for
        # both the shared runtime and CMake's executable/compiler checks.
        # The actual first DLL used subsystem2. Explicit console selection
        # satisfies the unchanged strict subsystem3 runtime/layout contract.
        linker_flags = '-Wl,-Brepro,--dynamicbase,--high-entropy-va,--nxcompat,--subsystem,console,--strip-debug'
        self.assertEqual(toolchain.count(linker_flags), 2)
        for kind in ('SHARED', 'EXE'):
            self.assertIn('set(CMAKE_' + kind + '_LINKER_FLAGS_INIT "'
                          + linker_flags + '")', toolchain)
        self.assertNotIn('--no-insert-timestamp', toolchain)
        # The original DLLs differed only in PDB-derived GUID/timestamp
        # metadata. Omit debug generation while linking each release output;
        # never patch or normalize the produced DLL bytes to pass equality.
        self.assertEqual(toolchain.count('--strip-debug'), 2)
        module = ast.parse(Path(producer.__file__).read_text(encoding='utf-8'))
        build_one = next(node for node in module.body
                         if isinstance(node, ast.FunctionDef) and node.name == 'build_one')
        linker_literals = [node.value for node in ast.walk(build_one)
                           if isinstance(node, ast.Constant) and isinstance(node.value, str)
                           and node.value.startswith('-Wl,')]
        self.assertEqual(linker_literals, [linker_flags])

    def test_pinned_rc_and_archive_rules_are_bound_after_platform_initialization(self):
        zig, source = self.root / 'tool with spaces/zig.exe', self.root / 'build-a/source'
        toolchain = producer.toolchain_text(zig, source)
        self.assertIn('set(CMAKE_RC_COMPILER ' + producer.cmake_literal(zig) + ')', toolchain)
        self.assertIn('set(CMAKE_USER_MAKE_RULES_OVERRIDE '
                      + producer.cmake_literal(self.root / 'build-a/zig-rules.cmake') + ')', toolchain)
        self.assertNotIn('ARCHIVE_CREATE', toolchain)
        rules = producer.platform_rules_text()
        for language in ('C', 'CXX'):
            self.assertIn('set(CMAKE_' + language + '_ARCHIVE_CREATE "<CMAKE_AR> ar qc ', rules)
            self.assertIn('set(CMAKE_' + language + '_ARCHIVE_FINISH "<CMAKE_AR> ar s ', rules)
            self.assertIn('set(CMAKE_' + language + '_FLAGS_RELEASE_INIT "-O2 -DNDEBUG")', rules)
        self.assertIn('"<CMAKE_RC_COMPILER> rc /x /c 65001 ', rules)
        self.assertNotIn('windres', toolchain + rules)

    def test_new_output_cannot_overlap_or_mutate_source_tree(self):
        source = self.root / 'source'
        source.mkdir()
        (source / '.git').mkdir()
        with self.assertRaises(ValueError):
            producer.new_directory(source / 'build', (source,))
        self.assertFalse((source / 'build').exists())

    def test_plan_cannot_download_or_build(self):
        output = io.StringIO()
        with mock.patch.object(producer, 'download', side_effect=AssertionError('download called')):
            with mock.patch.object(producer, 'build', side_effect=AssertionError('build called')):
                with mock.patch.object(sys, 'stdout', output):
                    producer.main(['plan'])
        value = json.loads(output.getvalue())
        self.assertEqual(value['application_build_install'], 'NOT_RUN')
        self.assertEqual(value['build'], 'NOT_RUN')


EXPECTED_TESTS = 39


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    receipt = dict(schema=1, scope='portable producer boundaries only', tests=result.testsRun,
                   python=sys.version, executable=sys.executable, isolated=bool(sys.flags.isolated),
                   no_bytecode=bool(sys.dont_write_bytecode), utf8_mode=sys.flags.utf8_mode,
                   failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped),
                   native_build='NOT_RUN', model_inference='NOT_RUN')
    producer.write_json(args.output, receipt)
    if not result.wasSuccessful() or result.skipped or result.testsRun != EXPECTED_TESTS:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

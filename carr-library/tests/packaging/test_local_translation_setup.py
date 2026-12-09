"""Real filesystem/loopback contracts for installed local translator setup.

Tiny archive/model fixtures never execute native code. Model-language quality is
not inferred from these tests. Application imports must use the current source or
the actual installed package selected by ci_check.
"""
from contextlib import ExitStack
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import stat
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'resonance_local_translator_contracts', ROOT / 'packaging/setup_local_translation.py')
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
SUPPORT = ROOT / 'packaging/hymt3-setup'
PROTOCOL_RAW = (SUPPORT / 'resonance_hymt3_protocol.py').read_bytes()
BRIDGE_RAW = (SUPPORT / 'resonance_hymt3_bridge.py').read_bytes()
protocol = subject._module('resonance_hymt3_protocol', PROTOCOL_RAW)
bridge = subject._module('resonance_hymt3_bridge', BRIDGE_RAW)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def archive(files):
    value = io.BytesIO()
    with zipfile.ZipFile(value, 'w', compression=zipfile.ZIP_DEFLATED) as target:
        for name, raw in files:
            target.writestr(name, raw)
    return value.getvalue()


def tcp_pair():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        client = socket.create_connection(listener.getsockname(), timeout=2)
        accepted, _ = listener.accept()
        return client, accepted


class DownloadDeadlineContracts(unittest.TestCase):
    def download(self, *, delay=1801, exact=True, expected=None, rate=1,
                 cancel_after_read=False, eof_delay=0):
        import hashlib
        payload = b'x' * 2000
        now = [0]
        chunks = iter((payload, b''))
        def read(size):
            block = next(chunks)
            self.assertLessEqual(len(block), size)
            now[0] += delay if block else eof_delay
            return block
        response = Mock(status=200)
        response.geturl.return_value = 'https://huggingface.co/synthetic'
        response.read1.side_effect = read
        context = Mock()
        context.__enter__ = Mock(return_value=response)
        context.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = context
        row = {'url': 'https://huggingface.co/synthetic',
               'bytes' if exact else 'max_bytes': len(payload),
               'sha256': expected or hashlib.sha256(payload).hexdigest()}
        with TemporaryDirectory() as directory:
            target = Path(directory) / 'asset'
            with patch.object(subject.urllib.request, 'build_opener', return_value=opener), \
                    patch.object(subject.time, 'monotonic', side_effect=lambda: now[0]), \
                    patch.object(subject, 'DOWNLOAD_RATE', rate), \
                    patch.object(subject.shutil, 'disk_usage', return_value=SimpleNamespace(free=subject.RESERVE + 1)):
                result = subject._download(row, target,
                    lambda: cancel_after_read and now[0] > 0)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(opener.open.call_args.kwargs['timeout'], 15)
            return result

    def test_exact_large_asset_can_outlast_small_asset_budget(self):
        self.assertEqual(self.download()['bytes'], 2000)

    def test_small_pinned_asset_keeps_original_deadline(self):
        with self.assertRaises(TimeoutError):
            self.download(rate=1024**2)

    def test_unpinned_size_bound_does_not_extend_deadline(self):
        with self.assertRaises(TimeoutError):
            self.download(exact=False)

    def test_extended_deadline_is_still_absolute(self):
        with self.assertRaises(TimeoutError):
            self.download(delay=2300)

    def test_late_eof_cannot_publish(self):
        with self.assertRaises(TimeoutError):
            self.download(delay=1000, eof_delay=1300)

    def test_cancellation_after_read_prevents_success(self):
        with self.assertRaises(InterruptedError):
            self.download(cancel_after_read=True)

    def test_extended_transfer_still_requires_exact_sha256(self):
        with self.assertRaisesRegex(ValueError, 'exact original identity'):
            self.download(expected='0' * 64)


class PreparedFixture(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.support = self.root / 'support'
        self.support.mkdir()
        self.output = self.root / 'prepared translator'
        self.calls, self.payloads = [], {}
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.support_bytes = {
            'resonance_hymt3_protocol.py': PROTOCOL_RAW,
            'resonance_hymt3_bridge.py': BRIDGE_RAW,
            'NOTICES.txt': b'Fixture notices; no model-language qualification.\n'}
        self.native_bytes = archive([
            ('cpu/llama-server.exe', b'fixture nonexecutable bytes'),
            ('cpu/ggml.dll', b'fixture nonexecutable library'),
            ('LICENSE', b'fixture original native notice')])
        runtime = self.asset('native.zip', 'downloads/native.zip', self.native_bytes)
        assets = {
            'model': self.asset('model.gguf', 'models/model.gguf', b'fixture model, never executed'),
            'model_card': self.asset('README.md', 'notices/model/README.md', b'fixture card'),
            'model_license': self.asset('LICENSE.txt', 'notices/model/LICENSE.txt', b'fixture model notice'),
            'runtime_license': self.asset('LICENSE', 'notices/llama/LICENSE', b'fixture native notice')}
        self.lock = {'schema': 'resonance.hymt3-setup-lock/1', 'family': subject.FAMILY,
            'platform': 'win_amd64', 'python': '3.11.18', 'runtime': runtime,
            'assets': assets, 'support': {name: subject._row(raw) for name, raw in self.support_bytes.items()},
            'qualification': {'status': 'ACCEPTED_FOR_EN_UK_PROFILE', 'cases': 96,
                'corpus_sha256': protocol.CORPUS_SHA256,
                'runtime_receipt_sha256': 'e' * 64, 'quality_receipt_sha256': 'f' * 64,
                'machine_translation': True, 'review_required': True,
                'known_errors': ['en-uk/Q004', 'en-uk/Q028', 'uk-en/H005']}}
        for name, raw in self.support_bytes.items():
            (self.support / name).write_bytes(raw)
        self.stack.enter_context(patch.object(subject, 'SUPPORT', self.support))
        self.reseal_support()
        self.context_target = self.add_context_support()

    def asset(self, name, destination, raw):
        url = 'https://huggingface.co/fixture/resolve/immutable/' + name
        self.payloads[url] = raw
        return {'filename': name, 'destination': destination, 'url': url, **subject._row(raw)}

    def reseal_support(self):
        raw = encoded(self.lock)
        (self.support / 'source-lock.json').write_bytes(raw)
        self.stack.enter_context(patch.object(subject, 'LOCK_SHA256', subject._row(raw)['sha256']))

    def download(self, row, destination, cancelled):
        subject._cancel(cancelled)
        self.calls.append((row['url'], Path(destination)))
        raw = self.payloads[row['url']]
        with Path(destination).open('xb') as stream:
            stream.write(raw)
        self.assertEqual(subject._row(raw), {key: row[key] for key in subject.COLUMNS})
        return subject._row(raw)

    def prepare(self, **options):
        with patch.object(subject, '_windows'), \
                patch.object(subject, '_download', side_effect=self.download), \
                patch.object(subject.shutil, 'disk_usage', return_value=SimpleNamespace(free=32 * 1024**3)):
            return subject.prepare(self.output, **options)

    def manifest(self):
        return self.output / subject.MANIFEST

    def edit_manifest_row(self, name):
        value = subject._decode(self.manifest().read_bytes())
        value['files'][name] = subject._row((self.output / name).read_bytes())
        self.manifest().write_bytes(encoded(value))

    def test_complete_prepare_derives_and_holds_original_archive_inventory(self):
        result = self.prepare(port=18127)
        self.assertEqual(result['status'], 'PREPARED')
        self.assertEqual(result['endpoint'], 'http://127.0.0.1:18127')
        self.assertIs(result['registered'], False)
        self.assertEqual(len(self.calls), 5)
        with subject.verified_runtime(self.manifest()) as (root, value, identity):
            self.assertEqual(root, self.output)
            self.assertEqual(value['port'], 18127)
            self.assertEqual(identity['manifest_sha256'], subject._row(self.manifest().read_bytes())['sha256'])
            self.assertEqual((root / 'native/cpu/ggml.dll').read_bytes(), b'fixture nonexecutable library')
            self.assertEqual(set(value['files']), subject._complete_inventory(
                root, root / subject.MANIFEST, cancelled=lambda: False))

    def test_offline_original_assets_perform_no_network_acquisition(self):
        assets = self.root / 'originals'
        assets.mkdir()
        for row in [self.lock['runtime'], *self.lock['assets'].values()]:
            (assets / row['filename']).write_bytes(self.payloads[row['url']])
        with patch.object(subject, '_windows'), \
                patch.object(subject, '_download', side_effect=AssertionError('Network is forbidden')), \
                patch.object(subject.shutil, 'disk_usage', return_value=SimpleNamespace(free=32 * 1024**3)):
            subject.prepare(self.output, assets=assets)
        with subject.verified_runtime(self.manifest()):
            pass

    def test_pending_quality_refuses_before_output_or_download(self):
        accepted = subject._decode(encoded(self.lock['qualification']))
        self.lock['qualification']['status'] = 'PENDING'
        self.lock['qualification']['quality_receipt_sha256'] = None
        self.reseal_support()
        with self.assertRaisesRegex(ValueError, 'awaiting actual'):
            self.prepare()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.calls, [])
        for key, bad in [('machine_translation', False), ('review_required', False),
                         ('known_errors', [])]:
            with self.subTest(changed_scope=key):
                self.lock['qualification'] = dict(accepted)
                self.lock['qualification'][key] = bad
                self.reseal_support()
                with self.assertRaisesRegex(ValueError, 'awaiting actual'):
                    self.prepare()
                self.assertFalse(self.output.exists())
                self.assertEqual(self.calls, [])

    def test_an_existing_output_is_never_replaced(self):
        self.output.mkdir()
        (self.output / 'keep.txt').write_bytes(b'owned existing content')
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual((self.output / 'keep.txt').read_bytes(), b'owned existing content')
        self.assertEqual(self.calls, [])

    def test_changed_model_cannot_be_authorized_by_editing_manifest(self):
        self.prepare()
        name = 'models/model.gguf'
        (self.output / name).write_bytes(b'changed model')
        self.edit_manifest_row(name)
        with self.assertRaises(ValueError):
            with subject.verified_runtime(self.manifest()):
                self.fail('Changed original model admitted.')

    def test_changed_native_library_cannot_be_authorized_by_manifest(self):
        self.prepare()
        name = 'native/cpu/ggml.dll'
        (self.output / name).write_bytes(b'changed native code')
        self.edit_manifest_row(name)
        with self.assertRaises(ValueError):
            with subject.verified_runtime(self.manifest()):
                self.fail('Changed native code admitted.')

    def test_changed_original_zip_is_not_a_new_execution_authority(self):
        self.prepare()
        name = self.lock['runtime']['destination']
        (self.output / name).write_bytes(archive([('llama-server.exe', b'changed code')]))
        self.edit_manifest_row(name)
        with self.assertRaises(ValueError):
            with subject.verified_runtime(self.manifest()):
                self.fail('Changed original ZIP admitted.')

    def test_missing_and_unlisted_native_files_are_refused(self):
        self.prepare()
        extra = self.output / 'native/extra.dll'
        extra.write_bytes(b'unlisted')
        with self.assertRaises(ValueError):
            with subject.verified_runtime(self.manifest()):
                self.fail('Unlisted native file admitted.')
        extra.unlink()
        (self.output / 'native/cpu/ggml.dll').unlink()
        with self.assertRaises((ValueError, OSError)):
            with subject.verified_runtime(self.manifest()):
                self.fail('Missing native file admitted.')

    def test_prepared_manifest_and_native_failures_precede_model_hash(self):
        self.prepare()
        manifest = self.manifest()
        original = manifest.read_bytes()
        model = self.output / self.lock['assets']['model']['destination']
        native = self.output / 'native/cpu/ggml.dll'
        native_raw = native.read_bytes()
        extra = self.output / 'native/extra.dll'

        def refused_before_model():
            with patch.object(subject, '_hold', wraps=subject._hold) as hold:
                with self.assertRaises((ValueError, OSError)):
                    with subject.verified_runtime(manifest):
                        self.fail('Invalid prepared inventory admitted.')
                self.assertNotIn(model, [call.args[1] for call in hold.call_args_list])

        with self.subTest(case='fixed manifest row changed'):
            value = subject._decode(original)
            value['files'][self.lock['assets']['model']['destination']]['sha256'] = '0' * 64
            manifest.write_bytes(encoded(value))
            refused_before_model()
            manifest.write_bytes(original)
        with self.subTest(case='unlisted actual file'):
            extra.write_bytes(b'unlisted')
            refused_before_model()
            extra.unlink()
        with self.subTest(case='missing native'):
            native.unlink()
            refused_before_model()
            native.write_bytes(native_raw)
        with self.subTest(case='same-size native mutation'):
            native.write_bytes(bytes([native_raw[0] ^ 1]) + native_raw[1:])
            refused_before_model()
            native.write_bytes(native_raw)
        with self.subTest(case='native manifest row changed'):
            value = subject._decode(original)
            value['files']['native/cpu/ggml.dll']['sha256'] = '0' * 64
            manifest.write_bytes(encoded(value))
            refused_before_model()
            manifest.write_bytes(original)

    def test_valid_prepared_model_still_held_once_and_rehashed(self):
        self.prepare()
        model = self.output / self.lock['assets']['model']['destination']
        original = model.read_bytes()
        with patch.object(subject, '_hold', wraps=subject._hold) as hold:
            with subject.verified_runtime(self.manifest()):
                paths = [call.args[1] for call in hold.call_args_list]
                self.assertEqual(paths.count(model), 1)
                self.assertEqual(paths[-1], model)
        model.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        with self.assertRaisesRegex(ValueError, 'changed bytes'):
            with subject.verified_runtime(self.manifest()):
                self.fail('Changed model bytes admitted.')

    def test_actual_hardlinked_asset_is_refused(self):
        self.prepare()
        model = self.output / 'models/model.gguf'
        os.link(model, self.root / 'second-model-name.gguf')
        self.assertEqual(model.lstat().st_nlink, 2)
        with self.assertRaises((ValueError, OSError)):
            with subject.verified_runtime(self.manifest()):
                self.fail('Hardlinked model admitted.')

    def test_support_mutation_is_refused_before_acquisition(self):
        (self.support / 'resonance_hymt3_bridge.py').write_bytes(b'# changed helper\n')
        with self.assertRaisesRegex(ValueError, 'helper or notice'):
            self.prepare()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.calls, [])

    def test_context_setup_preflight_refuses_missing_or_changed_before_acquisition(self):
        for name in subject.CODE:
            path = self.context_target / name
            raw = path.read_bytes()
            for mode in ('missing', 'changed'):
                with self.subTest(name=name, mode=mode):
                    try:
                        if mode == 'missing':
                            path.unlink()
                        else:
                            path.write_bytes(b'changed context helper')
                        with self.assertRaises((ValueError, OSError)):
                            self.prepare()
                        self.assertFalse(self.output.exists())
                        self.assertEqual(self.calls, [])
                    finally:
                        path.write_bytes(raw)

    def test_context_change_during_acquisition_prevents_publication(self):
        original = self.download
        def mutate(row, destination, cancelled):
            result = original(row, destination, cancelled)
            if len(self.calls) == 1:
                (self.context_target / 'resonance_hymt3_bridge.py').write_bytes(b'changed during acquisition')
            return result
        with patch.object(self, 'download', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'context helper changed'):
                self.prepare()
        self.assertEqual(len(self.calls), 5)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob('.translator-prepare-*')))

    def test_context_start_preflight_refuses_before_runtime_scan(self):
        self.prepare()
        for name in subject.CODE:
            path = self.context_target / name
            raw = path.read_bytes()
            for mode in ('missing', 'changed'):
                with self.subTest(name=name, mode=mode):
                    try:
                        if mode == 'missing':
                            path.unlink()
                        else:
                            path.write_bytes(b'changed context helper')
                        with patch.object(subject, '_windows'), patch.object(
                                subject, 'verified_runtime',
                                side_effect=AssertionError('Runtime scan must not start')) as runtime:
                            with self.assertRaises((ValueError, OSError)):
                                subject.run(self.manifest())
                            runtime.assert_not_called()
                    finally:
                        path.write_bytes(raw)

    def test_archive_traversal_case_alias_and_file_parent_are_refused(self):
        for rows in (
            [('llama-server.exe', b'x'), ('../outside', b'x')],
            [('llama-server.exe', b'x'), ('A.dll', b'x'), ('a.dll', b'x')],
            [('llama-server.exe', b'x'), ('data', b'x'), ('data/child', b'x')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                subject._layout(io.BytesIO(archive(rows)), protocol)
        self.assertFalse((self.root / 'outside').exists())

    def test_actual_zip_link_member_is_refused(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w') as selected:
            info = zipfile.ZipInfo('llama-server.exe')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            selected.writestr(info, b'other.exe')
        raw.seek(0)
        with self.assertRaises(ValueError):
            subject._layout(raw, protocol)

    def test_changed_extracted_code_is_refused_before_publication(self):
        original = subject._layout
        def mutate(archive_file, selected_protocol, **options):
            rows = original(archive_file, selected_protocol, **options)
            stage = options.get('destination')
            if stage is not None:
                (stage / 'native/cpu/ggml.dll').write_bytes(b'changed before retained readback')
            return rows
        with patch.object(subject, '_layout', side_effect=mutate):
            with self.assertRaises(ValueError):
                self.prepare()
        self.assertFalse(self.output.exists())
        self.assertFalse(any(p.name.startswith('.translator-prepare-') for p in self.root.iterdir()))

    def test_cancellation_removes_only_owned_private_preparation(self):
        def cancel_download(row, target, cancelled):
            target.write_bytes(b'partial')
            raise InterruptedError('explicit fixture cancellation')
        with patch.object(subject, '_windows'), \
                patch.object(subject, '_download', side_effect=cancel_download), \
                patch.object(subject.shutil, 'disk_usage', return_value=SimpleNamespace(free=32 * 1024**3)):
            with self.assertRaises(InterruptedError):
                subject.prepare(self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(any(p.name.startswith('.translator-prepare-') for p in self.root.iterdir()))

    def test_offline_missing_asset_never_falls_back_to_network(self):
        assets = self.root / 'empty originals'
        assets.mkdir()
        with patch.object(subject, '_windows'), \
                patch.object(subject, '_download', side_effect=AssertionError('No fallback')), \
                patch.object(subject.shutil, 'disk_usage', return_value=SimpleNamespace(free=32 * 1024**3)):
            with self.assertRaises((OSError, ValueError)):
                subject.prepare(self.output, assets=assets)
        self.assertFalse(self.output.exists())

    def test_offline_preflight_rejects_all_missing_or_wrong_size_assets_before_copy(self):
        assets = self.root / 'preflight originals'
        assets.mkdir()
        rows = [self.lock['runtime'], *self.lock['assets'].values()]
        for row in rows:
            (assets / row['filename']).write_bytes(self.payloads[row['url']])
        for row in rows:
            path = assets / row['filename']
            original = path.read_bytes()
            for mode in ('missing', 'wrong-size', 'directory'):
                with self.subTest(asset=row['filename'], mode=mode):
                    try:
                        path.unlink()
                        if mode == 'wrong-size':
                            path.write_bytes(b'')
                        elif mode == 'directory':
                            path.mkdir()
                        with patch.object(subject, '_asset', wraps=subject._asset) as acquire:
                            with self.assertRaises((ValueError, OSError)):
                                self.prepare(assets=assets)
                            acquire.assert_not_called()
                        self.assertFalse(self.output.exists())
                        self.assertFalse(list(self.root.glob('.translator-prepare-*')))
                        self.assertEqual(self.calls, [])
                    finally:
                        if path.is_dir():
                            path.rmdir()
                        path.write_bytes(original)

    def test_bad_same_size_offline_notice_refused_before_runtime_or_model(self):
        assets = self.root / 'notice originals'
        assets.mkdir()
        for row in [self.lock['runtime'], *self.lock['assets'].values()]:
            (assets / row['filename']).write_bytes(self.payloads[row['url']])
        for key in ('model_card', 'model_license', 'runtime_license'):
            row = self.lock['assets'][key]
            path = assets / row['filename']
            original = path.read_bytes()
            try:
                path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                with patch.object(subject, '_asset', wraps=subject._asset) as acquire:
                    with self.assertRaises(ValueError):
                        self.prepare(assets=assets)
                    acquired = [call.args[0]['filename'] for call in acquire.call_args_list]
                self.assertIn(row['filename'], acquired)
                self.assertNotIn(self.lock['runtime']['filename'], acquired)
                self.assertNotIn(self.lock['assets']['model']['filename'], acquired)
                self.assertFalse(self.output.exists())
                self.assertFalse(list(self.root.glob('.translator-prepare-*')))
                self.assertEqual(self.calls, [])
            finally:
                path.write_bytes(original)

    def test_download_validates_notices_before_runtime_and_model(self):
        self.prepare()
        expected = [self.lock['assets'][key]['url']
                    for key in ('model_card', 'model_license', 'runtime_license')]
        expected += [self.lock['runtime']['url'], self.lock['assets']['model']['url']]
        self.assertEqual([url for url, _ in self.calls], expected)

    def test_cancel_during_offline_preflight_starts_no_acquisition(self):
        assets = self.root / 'cancel originals'
        assets.mkdir()
        for row in [self.lock['runtime'], *self.lock['assets'].values()]:
            (assets / row['filename']).write_bytes(self.payloads[row['url']])
        original = subject.plain
        probes = []
        def observe(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if Path(path).parent == assets:
                probes.append(path)
            return result
        with patch.object(subject, 'plain', side_effect=observe), \
                patch.object(subject, '_asset', wraps=subject._asset) as acquire:
            with self.assertRaises(InterruptedError):
                self.prepare(assets=assets, cancelled=lambda: len(probes) >= 2)
            acquire.assert_not_called()
        self.assertEqual(len(probes), 2)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob('.translator-prepare-*')))

    def test_decline_and_eof_never_prepare(self):
        for answer in ('NO', EOFError()):
            with self.subTest(answer=type(answer).__name__), \
                    patch('builtins.input', side_effect=['', '', '', answer]), \
                    patch.object(subject, '_default_root', return_value=self.output), \
                    patch.object(subject, 'prepare', side_effect=AssertionError('No consent')):
                self.assertEqual(subject.main(['--interactive']), 0)
        self.assertFalse(self.output.exists())

    def test_explicit_consent_passes_selected_path_port_and_asset_mode(self):
        assets = self.root / 'originals'
        with patch('builtins.input', side_effect=['18129', str(assets), 'YES']), \
                patch.object(subject, 'prepare', return_value={'status': 'FIXTURE_ONLY'}) as prepare:
            self.assertEqual(subject.main(['--interactive', '--output', str(self.output)]), 0)
        prepare.assert_called_once_with(self.output, port=18129, assets=assets)
        self.assertFalse(self.output.exists())

    def test_noninteractive_acquisition_requires_license_argument(self):
        with patch.object(subject, 'prepare', side_effect=AssertionError('No consent')):
            with self.assertRaises(SystemExit) as raised:
                subject.main(['--download', '--output', str(self.output)])
        self.assertEqual(raised.exception.code, 2)

    def add_context_support(self):
        target = self.support / 'context-v1'
        target.mkdir()
        for name in subject.CODE:
            (target / name).write_bytes((SUPPORT / 'context-v1' / name).read_bytes())
        return target

    def test_existing_prepared_manifest_starts_exact_context_wire(self):
        self.prepare()
        manifest = self.manifest().read_bytes()
        files = {path.relative_to(self.output): path.read_bytes()
                 for path in self.output.rglob('*') if path.is_file()}
        calls = []
        original = subject._module
        def serve(protocol, executable, model, temp, **kwargs):
            self.assertEqual(protocol.CONTEXT_ROUTE, '/translate-context')
            self.assertEqual(executable, self.output / 'native/cpu/llama-server.exe')
            self.assertEqual(model, self.output / 'models/model.gguf')
            self.assertEqual(kwargs['identity']['wire_revision'], 'explicit-context/1+terminology/1')
            self.assertEqual(protocol.TERMINOLOGY_ROUTE, '/translate-terminology-v1')
            self.assertEqual(kwargs['identity']['context_bridge_sha256'],
                             subject.CONTEXT_SUPPORT['resonance_hymt3_bridge.py']['sha256'])
            self.assertEqual(kwargs['identity']['context_protocol_sha256'],
                             subject.CONTEXT_SUPPORT['resonance_hymt3_protocol.py']['sha256'])
            calls.append('serve')
            return {'status': 'CONTROLLED_PEER_ONLY'}
        def module(name, raw):
            result = original(name, raw)
            if name == 'resonance_hymt3_bridge':
                self.assertEqual(subject._row(raw), subject.CONTEXT_SUPPORT[name + '.py'])
                result.serve = serve
            return result
        with patch.object(subject, '_windows'), patch.object(subject, '_module', side_effect=module), \
                patch.object(subject, '_download', side_effect=AssertionError('Start must never download')):
            self.assertEqual(subject.run(self.manifest(), approved_manifest_sha256=subject._row(manifest)['sha256']),
                             {'status': 'CONTROLLED_PEER_ONLY'})
        self.assertEqual(calls, ['serve'])
        self.assertEqual(self.manifest().read_bytes(), manifest)
        self.assertEqual({path.relative_to(self.output): path.read_bytes()
                          for path in self.output.rglob('*') if path.is_file()}, files)

    def test_interactive_start_binds_exact_confirmed_manifest_bytes(self):
        self.prepare(port=18127)
        raw = self.manifest().read_bytes()
        with (patch('builtins.input', return_value='YES'),
              patch.object(subject, 'run') as run):
            self.assertEqual(subject.main(['--start-interactive', '--manifest', str(self.manifest())]), 0)
        run.assert_called_once_with(self.manifest(), on_ready=subject._announce,
                                    approved_manifest_sha256=subject._row(raw)['sha256'])
        self.assertEqual(self.manifest().read_bytes(), raw)

    def test_interactive_start_decline_does_not_run(self):
        self.prepare()
        for answer in ('NO', EOFError()):
            with (self.subTest(answer=type(answer).__name__),
                  patch('builtins.input', side_effect=[answer]),
                  patch.object(subject, 'run') as run):
                self.assertEqual(subject.main(['--start-interactive', '--manifest', str(self.manifest())]), 0)
                run.assert_not_called()

    def test_interactive_start_refuses_valid_port_change_during_confirmation(self):
        self.prepare(port=18127)
        manifest = self.manifest()
        def change_before_yes(prompt):
            value = subject._decode(manifest.read_bytes())
            value['port'] = 18128
            value['endpoint'] = subject._endpoint(18128)
            manifest.write_bytes(encoded(value))
            return 'YES'
        with (patch('builtins.input', side_effect=change_before_yes),
              patch.object(subject, '_windows'),
              patch.object(subject, '_hold') as hold,
              patch.object(subject, '_module') as module,
              patch('sys.stderr', new_callable=io.StringIO) as stderr):
            self.assertEqual(subject.main(['--start-interactive', '--manifest', str(manifest)]), 1)
        self.assertIn('manifest changed after confirmation', stderr.getvalue())
        hold.assert_not_called()
        module.assert_not_called()

    def test_start_rejects_even_semantically_equivalent_manifest_byte_change(self):
        self.prepare()
        raw = self.manifest().read_bytes()
        changed = raw + b'\n'
        self.assertEqual(subject._decode(raw), subject._decode(changed))
        self.manifest().write_bytes(changed)
        with (patch.object(subject, '_windows'),
              patch.object(subject, '_hold') as hold,
              patch.object(subject, '_module') as module):
            with self.assertRaisesRegex(ValueError, 'manifest changed after confirmation'):
                subject.run(self.manifest(), approved_manifest_sha256=subject._row(raw)['sha256'])
        hold.assert_not_called()
        module.assert_not_called()

    def test_changed_context_support_refused_before_bridge_execution(self):
        self.prepare()
        target = self.context_target
        (target / 'resonance_hymt3_bridge.py').write_bytes(b'raise AssertionError("unapproved code")')
        original = subject._module
        calls = []
        def module(name, raw):
            calls.append(name)
            return original(name, raw)
        with patch.object(subject, '_windows'), patch.object(subject, '_module', side_effect=module):
            with self.assertRaisesRegex(ValueError, 'context helper changed'):
                subject.run(self.manifest())
        self.assertNotIn('resonance_hymt3_bridge', calls)

    def test_changed_runtime_refused_before_bridge_module_execution(self):
        self.prepare()
        (self.output / 'native/cpu/ggml.dll').write_bytes(b'changed code')
        original = subject._module
        calls = []
        def module(name, raw):
            calls.append(name)
            return original(name, raw)
        with patch.object(subject, '_windows'), patch.object(subject, '_module', side_effect=module):
            with self.assertRaises(ValueError):
                subject.run(self.manifest())
        self.assertNotIn('resonance_hymt3_bridge', calls)


class BridgeContracts(unittest.TestCase):
    def session(self):
        session = object.__new__(bridge.NativeSession)
        session.protocol, session.port = protocol, 18091
        session.cancelled = lambda: False
        session.state_lock, session.cleanup_lock = threading.Lock(), threading.Lock()
        session.failure, session.closed = None, False
        session.process = SimpleNamespace(pid=217, poll=lambda: None)
        session.stopped = threading.Event()
        session.settle = Mock(side_effect=session.stopped.set)
        return session

    def test_actual_numeric_loopback_collision_never_starts_or_adopts_a_child(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            with patch.object(bridge, 'NativeSession') as native:
                with self.assertRaises(OSError):
                    bridge.serve(protocol, Path('unused.exe'), Path('unused.gguf'), Path('.'),
                        port=listener.getsockname()[1], cancelled=lambda: False,
                        on_ready=lambda info: None, identity={})
            native.assert_not_called()
            self.assertGreater(listener.fileno(), -1)

    def test_native_listener_must_belong_to_exact_physical_child(self):
        session = self.session()
        with patch.object(bridge, 'listener_pids', return_value={999}):
            with self.assertRaisesRegex(ValueError, 'exact child'):
                session.own_listener()

    def test_failed_initial_readiness_still_closes_the_exact_child(self):
        selected = Mock()
        selected.ready.side_effect = RuntimeError('native initialization failed')
        with patch.object(bridge, 'NativeSession', return_value=selected):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as marker:
                marker.bind(('127.0.0.1', 0))
                port = marker.getsockname()[1]
            with self.assertRaisesRegex(RuntimeError, 'initialization failed'):
                bridge.serve(protocol, Path('unused.exe'), Path('unused.gguf'), Path('.'),
                    port=port, cancelled=lambda: False, on_ready=lambda info: None, identity={})
        selected.close.assert_called_once_with()

    def test_request_disconnect_stops_only_current_owned_session(self):
        session = self.session()
        client, accepted = tcp_pair()
        with client, accepted:
            with self.assertRaises(InterruptedError):
                with session.operation(3, accepted):
                    client.close()
                    self.assertTrue(session.stopped.wait(2))
        session.settle.assert_called_once_with()

    def test_completed_request_monitor_cannot_cancel_a_later_request(self):
        session = self.session()
        old_client, old_server = tcp_pair()
        next_client, next_server = tcp_pair()
        with old_client, old_server, next_client, next_server:
            with session.operation(3, old_server):
                pass
            old_client.close()
            with session.operation(3, next_server):
                self.assertFalse(session.stopped.wait(.2))
        session.settle.assert_not_called()


    def test_observer_abort_during_context_exit_is_not_reported_as_success(self):
        session = self.session()
        entered, release = threading.Event(), threading.Event()
        original_join = threading.Thread.join

        def blocked_disconnect(client):
            entered.set()
            if not release.wait(2):
                raise TimeoutError('Fixture observer was not released.')
            return True

        def join(thread, *args, **kwargs):
            if thread.name == 'local-translation-request':
                release.set()
            return original_join(thread, *args, **kwargs)

        with patch.object(bridge, 'client_disconnected', side_effect=blocked_disconnect), \
                patch.object(threading.Thread, 'join', new=join):
            with self.assertRaisesRegex(InterruptedError, 'client disconnected'):
                with session.operation(3, object()):
                    self.assertTrue(entered.wait(2))
        self.assertTrue(session.stopped.is_set())
        session.settle.assert_called_once_with()

    def test_request_deadline_settles_the_same_owned_session(self):
        session = self.session()
        with self.assertRaises(TimeoutError):
            with session.operation(.05):
                self.assertTrue(session.stopped.wait(2))
        session.settle.assert_called_once_with()

    def test_child_environment_excludes_foreign_python_proxy_and_native_arguments(self):
        with patch.dict(os.environ, {'PYTHONPATH': 'foreign', 'PYTHONHOME': 'foreign',
                'HTTP_PROXY': 'http://foreign.invalid', 'PATH': 'foreign',
                'LLAMA_ARG_MODEL_URL': 'https://foreign.invalid', 'HF_TOKEN': 'private'}):
            actual = bridge.child_environment(Path('native'), Path('temporary'))
        for key in ('PYTHONPATH', 'PYTHONHOME', 'HTTP_PROXY', 'LLAMA_ARG_MODEL_URL', 'HF_TOKEN'):
            self.assertNotIn(key, actual)
        self.assertEqual(actual['HF_HUB_OFFLINE'], '1')
        self.assertTrue(actual['PATH'].startswith('native' + os.pathsep))


    def test_actual_capacity_function_refuses_short_ram_before_native_spawn(self):
        class Query:
            def __init__(self, available):
                self.available = available
            def __call__(self, pointer):
                pointer._obj.available_physical = self.available
                return 1
        for available, accepted in ((10 * bridge.GIB, True), (10 * bridge.GIB - 1, False)):
            with self.subTest(available=available):
                kernel = SimpleNamespace(GlobalMemoryStatusEx=Query(available))
                with patch.object(bridge.ctypes, 'WinDLL', return_value=kernel, create=True):
                    if accepted:
                        self.assertEqual(bridge.memory_capacity()['available_memory_bytes'], available)
                    else:
                        with self.assertRaisesRegex(ValueError, '10 GiB'):
                            bridge.memory_capacity()
        with TemporaryDirectory() as directory:
            model = Path(directory) / 'model.gguf'
            model.write_bytes(b'no native inference')
            with patch.object(bridge, 'memory_capacity', side_effect=ValueError('insufficient RAM')), \
                    patch.object(bridge, 'start_owned_process') as spawn:
                with self.assertRaisesRegex(ValueError, 'insufficient RAM'):
                    bridge.NativeSession(protocol, Path('unused.exe'), model, Path(directory), 18091,
                                         lambda: False)
                spawn.assert_not_called()

    def test_fixed_native_command_retains_qualified_prompt_context_and_cpu_settings(self):
        argv = bridge.server_command(protocol, Path('native/llama-server.exe'), Path('model.gguf'), 18138)
        for flag, expected in (('--host', '127.0.0.1'), ('--port', '18138'),
                ('--alias', protocol.ALIAS), ('--ctx-size', '8192'), ('--predict', '4096'),
                ('--threads', '2'), ('--parallel', '1'), ('--load-mode', 'mmap')):
            self.assertEqual(argv[argv.index(flag) + 1], expected)
        for flag in ('--no-repack', '--no-context-shift', '--no-ui', '--jinja'):
            self.assertIn(flag, argv)
        self.assertNotIn('--model-url', argv)

    def exchange(self, *, body, origin=None):
        native = SimpleNamespace(own_listener=Mock(), translate=Mock(return_value='  Незмінений результат.\n'))
        with bridge.LocalServer(('127.0.0.1', 0), bridge.handler(protocol)) as server:
            server.native, server.failure = native, None
            server.timeout = 2
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            try:
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=2)
                headers = {'Content-Type': 'application/json', 'Connection': 'close'}
                if origin is not None:
                    headers['Origin'] = origin
                connection.request('POST', '/translate', body=body, headers=headers)
                response = connection.getresponse()
                result = response.status, protocol.strict_json(response.read())
                connection.close()
            finally:
                thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
        return result, native

    def test_real_http_bridge_retains_raw_complete_translation_and_source(self):
        source = 'First line.\n\nSecond line.'
        (status, result), native = self.exchange(body=encoded(
            {'q': source, 'source': 'en', 'target': 'uk', 'format': 'text'}))
        self.assertEqual((status, result), (200, {'translatedText': '  Незмінений результат.\n'}))
        self.assertEqual(native.translate.call_args.args[:2], (source, 'en-uk'))

    def test_real_http_invalid_request_never_starts_inference(self):
        (status, result), native = self.exchange(body=encoded(
            {'q': 'unchanged source', 'source': 'auto', 'target': 'uk', 'format': 'text'}))
        self.assertEqual(status, 400)
        native.translate.assert_not_called()

    def test_real_http_browser_origin_is_refused_before_inference(self):
        (status, result), native = self.exchange(body=encoded(
            {'q': 'unchanged source', 'source': 'en', 'target': 'uk', 'format': 'text'}),
            origin='https://foreign.invalid')
        self.assertEqual(status, 400)
        native.translate.assert_not_called()


if __name__ == '__main__':
    unittest.main()

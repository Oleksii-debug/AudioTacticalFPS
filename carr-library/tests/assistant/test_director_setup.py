"""Local director setup contracts with tiny authored assets; no model execution."""
from contextlib import ExitStack
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from carr_library.assistant import director_assets as assets
from carr_library.assistant import director_setup as setup
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def archive_bytes(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw, mode in entries:
            info = zipfile.ZipInfo(name)
            # Keep the authored raw name; ZipInfo otherwise normalizes Windows separators.
            info.filename = name
            info.create_system = 3
            info.external_attr = mode << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, raw)
    return output.getvalue()


class FixedInputs(unittest.TestCase):
    def test_public_runtime_and_both_model_shards_remain_exactly_pinned(self):
        self.assertEqual(assets.RUNTIME['sha256'],
            'b32ae2698268562f951c983cac8333607b9d5b546de17fd800a02fbc58b06b6d')
        self.assertEqual(assets.RUNTIME['bytes'], 14374025)
        self.assertEqual(assets.RUNTIME_REVISION, '4762ad7316dcdec20016ab5985fb46a27902204d')
        self.assertEqual(assets.MODEL_REVISION, '293ca9a10157b0e5fc5cb32af8b636a88bede891')
        self.assertEqual(tuple((size, checksum) for _, size, checksum in assets.MODEL_FILES), (
            (3993201344, 'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db'),
            (689872288, '539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a')))
        self.assertIn('Apache-2.0', assets.NOTICE)
        self.assertIn('MIT', assets.NOTICE)

    def test_only_reviewed_https_hosts_are_admitted(self):
        self.assertEqual(setup._url(assets.RUNTIME['url']), assets.RUNTIME['url'])
        for url in ('http://github.com/file', 'https://github.com.evil.invalid/file',
                    'https://user@github.com/file', 'https://github.com:444/file',
                    'https://127.0.0.1/file', 'https://github.com/file#fragment',
                    'file:///model.gguf', 'https://unreviewed.example/model'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                setup._url(url)


class SetupContracts(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).absolute()
        self.library = self.root / 'library'
        self.library.mkdir()
        self.destination = self.root / 'installed-model'
        self.stack.enter_context(patch.object(setup, 'sys', SimpleNamespace(platform='win32')))
        self.stack.enter_context(patch.object(setup, 'platform', SimpleNamespace(machine=lambda: 'AMD64')))
        self.entries = [('llama-server.exe', b'authored native fixture, never executed', stat.S_IFREG | 0o644),
                        ('ggml-base.dll', b'authored dependency fixture', stat.S_IFREG | 0o644),
                        ('LICENSE', b'authored notice fixture', stat.S_IFREG | 0o644)]
        self.runtime = dict(assets.RUNTIME)
        self.runtime_patch = self.stack.enter_context(patch.object(setup, 'RUNTIME', self.runtime))
        self.model_files = (
            ('fixture-00001-of-00002.gguf', 7, digest(b'partone')),
            ('fixture-00002-of-00002.gguf', 7, digest(b'parttwo')),
        )
        self.stack.enter_context(patch.object(setup, 'MODEL_FILES', self.model_files))
        self.original_download = setup._download
        self.stack.enter_context(patch.object(setup, '_download', side_effect=self.download))
        self.set_archive(self.entries)

    def set_archive(self, entries):
        self.archive = archive_bytes(entries)
        self.runtime.update(bytes=len(self.archive), sha256=digest(self.archive))
        self.payloads = {self.runtime['path']: self.archive,
                         'models/fixture-00001-of-00002.gguf': b'partone',
                         'models/fixture-00002-of-00002.gguf': b'parttwo'}
        self.archive_path = self.root / 'upstream.zip'
        self.archive_path.write_bytes(self.archive)

    def download(self, record, destination, *, cancelled, progress):
        if cancelled():
            raise InterruptedError('Authored setup cancellation.')
        raw = self.payloads[record['path']]
        self.assertEqual((len(raw), digest(raw)), (record['bytes'], record['sha256']))
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as stream:
            stream.write(raw)
        progress(record['path'], len(raw), len(raw))

    def install(self, **kwargs):
        return setup.install(self.library, self.destination, setup.plan(),
                             approved=True, **kwargs)

    def load(self):
        return LocalModelManifest.load(self.install(), engine=setup.ENGINE)

    def test_plan_has_complete_download_and_separate_resource_allowances(self):
        plan = setup.plan()
        self.assertEqual(plan['port'], 18089)
        self.assertEqual(len(plan['files']), 3)
        self.assertEqual(plan['download_bytes'], len(self.archive) + 14)
        self.assertGreater(plan['disk_allowance_bytes'], plan['download_bytes'])
        self.assertEqual(plan['memory_allowance_bytes'], 8 * 1024**3)

    def test_wrong_host_and_non_integer_ports_are_refused(self):
        with patch.object(setup.sys, 'platform', 'linux'), self.assertRaises(ValueError):
            setup.plan()
        with patch.object(setup.platform, 'machine', return_value='ARM64'), self.assertRaises(ValueError):
            setup.plan()
        for value in (True, '18089', 1023, 65536, None):
            with self.subTest(port=value), self.assertRaises(ValueError):
                setup.plan(value)

    def test_consent_is_required_before_any_files_are_created(self):
        for approved in (False, None, 1, 'yes'):
            with self.subTest(approved=approved), self.assertRaises(PermissionError):
                setup.install(self.library, self.destination, setup.plan(), approved=approved)
        self.assertFalse(self.destination.exists())
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ['library', 'upstream.zip'])

    def test_changed_approved_plan_is_refused_before_download(self):
        plan = setup.plan()
        plan['files'][0]['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            setup.install(self.library, self.destination, plan, approved=True)
        self.assertFalse(self.destination.exists())

    def test_existing_destination_is_retained(self):
        self.destination.mkdir()
        sentinel = self.destination / 'retained.txt'
        sentinel.write_bytes(b'owner data')
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertEqual(sentinel.read_bytes(), b'owner data')

    def test_library_and_application_locations_are_not_model_destinations(self):
        for destination in (self.library / 'model', self.library, self.root,
                            Path(setup.__file__).absolute().parent / 'new-model'):
            with self.subTest(path=destination), self.assertRaises(ValueError):
                setup.install(self.library, destination, setup.plan(), approved=True)
        self.assertFalse((self.library / 'model').exists())

    def test_complete_inventory_retains_archive_runtime_notices_and_both_shards(self):
        manifest = self.load()
        manifest.verify(require_complete=True, require_unlinked=True)
        self.assertEqual(set(dict(manifest.files)), {
            'downloads/llama-runtime.zip', 'runtime/llama-server.exe',
            'runtime/ggml-base.dll', 'runtime/LICENSE', 'NOTICE.txt',
            'models/fixture-00001-of-00002.gguf', 'models/fixture-00002-of-00002.gguf'})
        settings = setup.review_parameters(manifest)
        self.assertEqual(Path(settings['server']), (self.destination / 'runtime/llama-server.exe').resolve(strict=True))
        self.assertEqual(Path(settings['model']), (self.destination / 'models/fixture-00001-of-00002.gguf').resolve(strict=True))
        self.assertEqual((self.destination / 'downloads/llama-runtime.zip').read_bytes(), self.archive)
        self.assertFalse(list(self.root.glob('.director-*')))

    def test_cancelled_setup_never_publishes_partial_destination(self):
        with self.assertRaises(InterruptedError):
            self.install(cancelled=lambda: True)
        self.assertFalse(self.destination.exists())

    def test_failed_second_download_cleans_only_owned_staging(self):
        retained = self.root / 'unrelated.txt'
        retained.write_bytes(b'owner data')
        calls = []
        def fail(record, destination, **options):
            calls.append(record['path'])
            if len(calls) == 2:
                raise OSError('Authored interrupted transfer.')
            return self.download(record, destination, **options)
        with patch.object(setup, '_download', side_effect=fail), self.assertRaises(OSError):
            self.install()
        self.assertEqual(len(calls), 2)
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob('.director-*')))
        self.assertEqual(retained.read_bytes(), b'owner data')

    def test_wrong_pinned_archive_size_or_hash_is_refused(self):
        for change in ({'bytes': len(self.archive) + 1}, {'sha256': '0' * 64}):
            with self.subTest(change=change), patch.dict(self.runtime, change), self.assertRaises(ValueError):
                setup.archive_inventory(self.archive_path)

    def test_archive_traversal_aliases_devices_and_duplicate_windows_names_are_refused(self):
        unsafe = ('../outside', '/absolute', 'a/../outside', 'a//b', 'a\\b',
                  'CON.txt', 'NUL', 'file:stream', 'trailing.', 'trailing ', 'nul\x00tail')
        for name in unsafe:
            with self.subTest(name=name):
                self.set_archive(self.entries + [(name, b'bad', stat.S_IFREG | 0o644)])
                with zipfile.ZipFile(io.BytesIO(self.archive)) as bundle:
                    self.assertEqual(bundle.infolist()[-1].orig_filename, name)
                with self.assertRaises(ValueError):
                    setup.archive_inventory(self.archive_path)
        self.set_archive(self.entries + [('LLAMA-SERVER.EXE', b'duplicate', stat.S_IFREG | 0o644)])
        with self.assertRaises(ValueError):
            setup.archive_inventory(self.archive_path)

    def test_symlink_and_file_directory_prefix_are_refused(self):
        for extra in ([('redirect', b'outside', stat.S_IFLNK | 0o777)],
                      [('ggml-base.dll/child', b'child', stat.S_IFREG | 0o644)]):
            with self.subTest(extra=extra):
                self.set_archive(self.entries + extra)
                with self.assertRaises(ValueError):
                    setup.archive_inventory(self.archive_path)

    def test_archive_limits_and_missing_or_ambiguous_server_are_refused(self):
        with patch.object(setup, 'MAX_ARCHIVE_ENTRIES', 2), self.assertRaises(ValueError):
            setup.archive_inventory(self.archive_path)
        with patch.object(setup, 'MAX_UNPACKED', 8), self.assertRaises(ValueError):
            setup.archive_inventory(self.archive_path)
        for entries in (self.entries[1:], self.entries + [
                ('second/llama-server.exe', b'other', stat.S_IFREG | 0o644)]):
            with self.subTest(entries=entries):
                self.set_archive(entries)
                with self.assertRaises(ValueError):
                    setup.archive_inventory(self.archive_path)

    def test_cancellation_interrupts_archive_before_publication(self):
        with self.assertRaises(InterruptedError):
            setup.archive_inventory(self.archive_path, cancelled=lambda: True)
        self.assertFalse(self.destination.exists())

    def test_registration_rejects_extra_settings_and_changed_inventory(self):
        path = self.install()
        original = json.loads(path.read_text(encoding='utf-8'))
        changes = (
            lambda doc: doc['settings'].update(remote_host='example.invalid'),
            lambda doc: doc['settings'].update(server='runtime/ggml-base.dll'),
            lambda doc: doc.update(revision='0' * 40),
            lambda doc: doc.update(trusted_weights=False),
            lambda doc: doc['files'].update({'runtime/extra.dll': '0' * 64}),
        )
        for change in changes:
            with self.subTest(change=change):
                value = json.loads(json.dumps(original))
                change(value)
                path.write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaises((ModelManifestError, ValueError)):
                    manifest = LocalModelManifest.load(path, engine=setup.ENGINE)
                    setup.review_parameters(manifest)
        path.write_text(json.dumps(original), encoding='utf-8')

    def test_complete_inventory_detects_runtime_tampering_and_unlisted_files(self):
        manifest = self.load()
        target = self.destination / 'runtime/ggml-base.dll'
        original = target.read_bytes()
        target.write_bytes(b'changed')
        with self.assertRaises(ModelManifestError):
            manifest.verify(require_complete=True, require_unlinked=True)
        target.write_bytes(original)
        (self.destination / 'runtime/unlisted.dll').write_bytes(b'unreviewed')
        with self.assertRaises(ModelManifestError):
            manifest.verify(require_complete=True, require_unlinked=True)


class DownloadContracts(unittest.TestCase):
    def test_real_download_enforces_exact_status_encoding_size_and_digest(self):
        raw = b'authored bounded download'
        record = {'url': 'https://github.com/owner/release/file', 'path': 'file',
                  'bytes': len(raw), 'sha256': digest(raw)}
        class Response:
            status, headers = 200, {}
            def __init__(self, body):
                self.stream = io.BytesIO(body)
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def geturl(self): return record['url']
            def read1(self, amount): return self.stream.read(amount)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = [('ok', raw, {}, None), ('too-long', raw + b'!', {}, ValueError),
                     ('short', raw[:-1], {}, ValueError),
                     ('wrong-digest', b'x' * len(raw), {}, ValueError),
                     ('encoded', raw, {'headers': {'Content-Encoding': 'gzip'}}, ValueError),
                     ('partial', raw, {'status': 206}, ValueError)]
            for name, body, attributes, error in cases:
                with self.subTest(name=name):
                    response = Response(body)
                    for key, value in attributes.items():
                        setattr(response, key, value)
                    with patch.object(setup, '_opener') as opener:
                        opener.return_value.open.return_value = response
                        run = lambda: setup._download(record, root / name,
                            cancelled=lambda: False, progress=lambda *_: None)
                        if error is None:
                            run()
                            self.assertEqual((root / name).read_bytes(), raw)
                        else:
                            with self.assertRaises(error):
                                run()


if __name__ == '__main__':
    unittest.main()

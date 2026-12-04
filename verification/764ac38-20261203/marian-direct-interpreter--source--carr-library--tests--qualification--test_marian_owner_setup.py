"""Real-file contracts for the generated, separately owned Marian installer.

No payload import, model download, network access, native model execution or
installed-application dependency is needed. The executable helper functions
are selected from the committed template; test doubles replace only native
file leases, application publication and process ownership.
"""
from __future__ import annotations
import ast
from contextlib import contextmanager
import copy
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

TEMPLATE = Path(__file__).resolve().parents[2] / 'packaging/marian-pair-setup/setup_marian_translation.py.in'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def plain(path):
    path = Path(path)
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('linked fixture path')
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('nonordinary fixture file')
    return info


def directory(path, create=False):
    path = Path(path)
    if create:
        path.mkdir(parents=True, exist_ok=True)
    for part in (path, *path.parents):
        info = part.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('nonordinary fixture directory')
    return path


@contextmanager
def reader(path):
    before = plain(path)
    with Path(path).open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino, before.st_size) != (
                opened.st_dev, opened.st_ino, opened.st_size):
            raise ValueError('opened fixture changed')
        yield stream
        after = plain(path)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError('held fixture changed')


def load():
    source = TEMPLATE.read_text(encoding='utf-8')
    if source.count('__MARIAN_SOURCE_LOCK_SHA256__') != 1:
        raise AssertionError('one measured source-lock slot is required')
    parsed = ast.parse(source, filename=str(TEMPLATE))
    selected = []
    for node in parsed.body:
        if isinstance(node, ast.ImportFrom) and (node.module or '').startswith('carr_library'):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.ClassDef)):
            selected.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name != 'main':
            selected.append(node)
    module = ast.Module(body=selected, type_ignores=[])
    values = {'__file__': str(TEMPLATE), '__name__': 'marian_owner_contract'}
    exec(compile(module, str(TEMPLATE), 'exec'), values)
    values.update(plain=plain, verified_reader=reader, checked_directory=directory,
                  LOCAL_TRANSLATION_PROVIDER='libretranslate-local')
    return values, source


class OwnerContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='marian-owner-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.ns, self.source = load()
        self.support = self.root / 'kit/tools/marian-pair-setup'
        self.support.mkdir(parents=True)
        self.installed = self.root / 'installed/app'
        (self.installed / '.venv/Scripts').mkdir(parents=True)
        (self.installed / '.venv/Scripts/python.exe').write_bytes(b'fixture only')
        (self.installed / 'runtime').mkdir()
        base_bytes = b'direct bundled CPython fixture; never executed'
        (self.installed / 'runtime/python.exe').write_bytes(base_bytes)
        (self.installed / 'bundle-manifest.json').write_bytes(json.dumps({
            'schema': 1, 'target': 'Windows x64 / CPython 3.11', 'bundled_python': True,
            'files': {'runtime/python.exe': sha(base_bytes)},
        }).encode('utf-8'))
        self.ns.update(
            SUPPORT=self.support, KIT_ROOT=self.root / 'kit',
            sys=SimpleNamespace(prefix=str(self.installed / '.venv'),
                executable=str(self.installed / '.venv/Scripts/python.exe'),
                base_prefix=str(self.installed / 'runtime'),
                _base_executable=str(self.installed / 'runtime/python.exe'),
                platform='win32', version_info=(3, 11, 18)),
            local_path=lambda value, must_exist=True: Path(value).resolve(strict=must_exist),
        )
        def publish(source, destination):
            if os.path.lexists(destination):
                raise FileExistsError('owned destination exists')
            os.rename(source, destination)
        self.ns['publish_directory_no_replace'] = publish
        names = ['worker.py', 'marian_pair_core.py', 'native_runtime.py', 'native_file_metadata.py']
        names += ['models/' + direction + '/ct2/' + name
                  for direction in self.ns['MODEL_PAIR'] for name in ('model.bin', 'config.json')]
        names += ['models/' + direction + '/tokenizer/' + name
                  for direction in self.ns['MODEL_PAIR']
                  for name in ('README.md', 'config.json', 'generation_config.json', 'source.spm',
                               'target.spm', 'vocab.json', 'tokenizer_config.json')]
        self.members = {name: ('synthetic bytes: ' + name).encode() for name in names}
        self.members['site/empty_package/__init__.py'] = b''
        self.notice = b'Synthetic contract license; no real model payload.\n'
        (self.support / 'APACHE-2.0.txt').write_bytes(self.notice)
        archive = self.zip_bytes(self.members)
        (self.support / self.ns['ARCHIVE']).write_bytes(archive)
        self.lock = {
            'schema': 'resonance-marian-pair-owner-source/1',
            'engine': self.ns['ENGINE'], 'protocol': self.ns['PROTOCOL'],
            'revision': self.ns['MODEL'], 'model_pair': self.ns['MODEL_PAIR'],
            'runtime': {'archive': self.row(archive),
                'files': {name: self.row(raw) for name, raw in self.members.items()},
                'python': '3.11.18',
                'versions': {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3',
                    'transformers': '4.57.6', 'sacremoses': '0.1.1', 'numpy': '1.26.4'}},
            'notices': {'APACHE-2.0.txt': self.row(self.notice)},
            'provenance': {'scope': 'synthetic real-file source contracts only'},
        }
        self.write_lock()

    @staticmethod
    def row(raw):
        return {'bytes': len(raw), 'sha256': sha(raw)}

    @staticmethod
    def zip_bytes(members, *, mode=stat.S_IFREG | 0o600):
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            for name, raw in members.items():
                item = zipfile.ZipInfo(name)
                item.create_system = 3
                item.external_attr = mode << 16
                archive.writestr(item, raw)
        return output.getvalue()

    def write_lock(self):
        raw = self.ns['_encoded'](self.lock)
        (self.support / 'source-lock.json').write_bytes(raw)
        self.ns['LOCK_SHA256'] = sha(raw)
        return raw

    def prepare(self, name='prepared'):
        destination = self.root / name
        result = self.ns['prepare'](destination)
        self.assertEqual(result['status'], 'PREPARED')
        self.assertFalse(result['registered'])
        return destination, result

    def test_complete_pair_and_zero_byte_runtime_member_are_preserved(self):
        lock, raw = self.ns['inputs']()
        self.assertEqual(lock, self.lock)
        plan = self.ns['plan']()
        self.assertEqual(plan['cpu_threads'], 2)
        self.assertEqual(plan['endpoint'], 'http://127.0.0.1:18091')
        self.assertEqual(plan['import_bytes'], sum(
            row['bytes'] for row in self.ns['_files'](lock, raw).values()))
        self.assertEqual(lock['runtime']['files']['site/empty_package/__init__.py']['bytes'], 0)

    def test_changed_compiled_lock_refuses_before_archive_access(self):
        (self.support / 'source-lock.json').write_bytes(b'{}\n')
        with patch.dict(self.ns, {'_hold': lambda *_: self.fail('asset accessed')}):
            with self.assertRaisesRegex(ValueError, 'source lock'):
                self.ns['inputs']()

    def test_missing_second_direction_refuses(self):
        self.lock['runtime']['files'].pop('models/uk-en/ct2/model.bin')
        self.write_lock()
        with self.assertRaisesRegex(ValueError, 'Both complete'):
            self.ns['inputs']()

    def test_original_training_weights_refuse(self):
        self.lock['runtime']['files']['models/en-uk/pytorch_model.bin'] = self.row(b'x')
        self.write_lock()
        with self.assertRaisesRegex(ValueError, 'Original training'):
            self.ns['inputs']()

    def test_case_collision_and_foreign_runtime_root_refuse(self):
        for name in ('WORKER.PY', 'foreign/module.py'):
            with self.subTest(name=name):
                self.lock['runtime']['files'][name] = self.row(b'x')
                self.write_lock()
                with self.assertRaises(ValueError):
                    self.ns['inputs']()
                del self.lock['runtime']['files'][name]

    def test_path_and_file_identity_controls(self):
        for name in ('../a', '/a', 'a\\b', 'a/../b', 'a//b', 'CON.txt', 'x/LPT1', 'a:stream', 'a.'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ns['_relative'](name)
        for row in ({'bytes': True, 'sha256': '0' * 64},
                    {'bytes': -1, 'sha256': '0' * 64},
                    {'bytes': 1, 'sha256': 'A' * 64},
                    {'bytes': 0, 'sha256': '0' * 64, 'extra': True}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.ns['_row'](row)
        self.assertEqual(self.ns['_row'](self.row(b'')), self.row(b''))

    def test_wrong_python_torch_and_recipe_refuse(self):
        for mutate in (
                lambda value: value['runtime'].__setitem__('python', '3.12.0'),
                lambda value: value['runtime']['versions'].__setitem__('torch', '2.9.1'),
                lambda value: value.__setitem__('protocol', 'other/1')):
            original = copy.deepcopy(self.lock)
            mutate(self.lock)
            self.write_lock()
            with self.assertRaises(ValueError):
                self.ns['inputs']()
            self.lock = original

    def test_notice_bytes_are_checked_without_archive_execution(self):
        (self.support / 'APACHE-2.0.txt').write_bytes(self.notice.replace(b'Synthetic', b'Changed!!'))
        with self.assertRaisesRegex(ValueError, 'source notice'):
            self.ns['inputs']()

    def test_setup_publishes_new_complete_folder_and_relocation_is_valid(self):
        destination, result = self.prepare()
        self.assertEqual(result['manifest'], str(destination / self.ns['MANIFEST']))
        relocated = self.root / 'moved'
        destination.rename(relocated)
        with self.ns['verified_runtime'](relocated / self.ns['MANIFEST']) as (lock, streams):
            self.assertEqual(lock, self.lock)
            self.assertEqual(set(streams), set(self.ns['_files'](lock, self.write_lock())))
        self.assertFalse(destination.exists())
        self.assertFalse(any(p.name.startswith('.marian-prepare-') for p in self.root.iterdir()))

    def test_setup_refuses_existing_output_and_retains_its_bytes(self):
        destination = self.root / 'existing'
        destination.mkdir()
        sentinel = destination / 'mine'
        sentinel.write_bytes(b'unchanged')
        with self.assertRaises(FileExistsError):
            self.ns['prepare'](destination)
        self.assertEqual(sentinel.read_bytes(), b'unchanged')

    def test_changed_manifest_recipe_refuses_before_holding_payload(self):
        destination, _ = self.prepare()
        path = destination / self.ns['MANIFEST']
        value = json.loads(path.read_bytes())
        value['protocol'] = 'foreign/1'
        raw = self.ns['_encoded'](value)
        path.write_bytes(raw)
        with patch.dict(self.ns, {'_hold': lambda *_: self.fail('payload admitted')}):
            with self.assertRaisesRegex(ValueError, 'exact pair'):
                with self.ns['verified_runtime'](path):
                    self.fail('invalid runtime admitted')
        self.assertEqual(path.read_bytes(), raw)

    def test_archive_missing_extra_and_changed_members_refuse(self):
        variants = []
        missing = dict(self.members)
        missing.pop('worker.py')
        variants.append(missing)
        variants.append(dict(self.members, extra=b'not admitted'))
        changed = dict(self.members)
        changed['worker.py'] = b'x' * len(changed['worker.py'])
        variants.append(changed)
        for number, members in enumerate(variants):
            destination = self.root / ('unpack-' + str(number))
            destination.mkdir()
            with self.subTest(number=number), self.assertRaises(ValueError):
                self.ns['_unpack'](io.BytesIO(self.zip_bytes(members)), destination, self.lock, lambda: False)

    def test_symlink_zip_member_refuses_before_any_member_write(self):
        destination = self.root / 'unsafe'
        destination.mkdir()
        archive = self.zip_bytes(self.members, mode=stat.S_IFLNK | 0o777)
        with self.assertRaisesRegex(ValueError, 'unsafe member'):
            self.ns['_unpack'](io.BytesIO(archive), destination, self.lock, lambda: False)
        self.assertEqual(list(destination.iterdir()), [])

    def test_empty_package_initializer_is_extracted_and_rechecked(self):
        destination = self.root / 'native'
        destination.mkdir()
        digest = self.ns['_unpack'](io.BytesIO(self.zip_bytes(self.members)),
                                   destination, self.lock, lambda: False)
        self.assertEqual((destination / 'site/empty_package/__init__.py').read_bytes(), b'')
        self.assertEqual(digest, sha((destination / 'manifest.json').read_bytes()))
        self.assertEqual(self.ns['_verify_extracted'](destination, self.lock, lambda: False), digest)

    def test_extracted_mutation_and_unlisted_file_refuse(self):
        destination = self.root / 'native'
        destination.mkdir()
        self.ns['_unpack'](io.BytesIO(self.zip_bytes(self.members)), destination, self.lock, lambda: False)
        target = destination / 'worker.py'
        target.write_bytes(b'x' * len(self.members['worker.py']))
        with self.assertRaises(ValueError):
            self.ns['_verify_extracted'](destination, self.lock, lambda: False)
        target.write_bytes(self.members['worker.py'])
        (destination / 'not-listed').write_bytes(b'x')
        with self.assertRaises(ValueError):
            self.ns['_verify_extracted'](destination, self.lock, lambda: False)

    def test_cancel_does_not_publish_partially_prepared_output(self):
        destination = self.root / 'cancelled'
        with self.assertRaises(InterruptedError):
            self.ns['prepare'](destination, cancelled=lambda: True)
        self.assertFalse(destination.exists())
        self.assertFalse(any(p.name.startswith('.marian-prepare-') for p in self.root.iterdir()))

    def test_setup_refuses_app_and_kit_overlap(self):
        for value in (self.installed / 'translator', self.root / 'kit/translator', self.root):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ns['_external'](value, new=True)

    def process_fixture(self, *, wrong_nonce=False):
        events, nonce = [], 'a' * 32
        identity = dict(schema='resonance-opus-marian-owner/1', nonce='b' * 32 if wrong_nonce else nonce,
            manifest_sha256='c' * 64, revision=self.ns['MODEL'], model_pair=self.ns['MODEL_PAIR'],
            protocol=self.ns['PROTOCOL'], port=18091, pid=12345)
        class Stream(io.BytesIO):
            def close(self):
                if 'stop' not in events:
                    raise AssertionError('stream closed before owned stop')
                events.append('close')
                super().close()
        process = SimpleNamespace(pid=12345, poll=lambda: None, stdin=Stream(),
            stdout=Stream(json.dumps(identity).encode() + b'\n'), stderr=Stream(b'fixture diagnostics'))
        def start(*args, **kwargs):
            events.append('start')
            self.assertTrue(kwargs['stdin_pipe'])
            return process
        def stop(value):
            self.assertIs(value, process)
            events.append('stop')
        def health(value):
            events.append('health')
            self.assertEqual(value, identity)
        changes = dict(start_owned_process=start, stop_owned_process=stop, _health=health,
                       uuid4=lambda: SimpleNamespace(hex=nonce))
        return events, changes

    def test_ready_callback_failure_stops_family_then_closes_streams(self):
        events, changes = self.process_fixture()
        def ready(_):
            events.append('callback')
            raise RuntimeError('synthetic matrix failure')
        with patch.dict(self.ns, changes), self.assertRaisesRegex(RuntimeError, 'matrix failure'):
            self.ns['_own_session'](['absolute-fixture'], self.root, self.root, 'c' * 64,
                lambda: False, ready, lambda raw: events.append('diagnostics'))
        self.assertEqual(events[:4], ['start', 'health', 'callback', 'stop'])
        self.assertEqual(events.count('close'), 3)
        self.assertEqual(events[-1], 'diagnostics')

    def test_wrong_owned_readiness_never_calls_client(self):
        events, changes = self.process_fixture(wrong_nonce=True)
        with patch.dict(self.ns, changes), self.assertRaisesRegex(RuntimeError, 'readiness identity'):
            self.ns['_own_session'](['absolute-fixture'], self.root, self.root, 'c' * 64,
                lambda: False, lambda _: self.fail('client called'), None)
        self.assertNotIn('health', events)
        self.assertEqual(events.count('stop'), 1)
        self.assertEqual(events.count('close'), 3)

    def test_pre_ready_cancellation_still_closes_owned_family(self):
        events, changes = self.process_fixture()
        with patch.dict(self.ns, changes):
            self.ns['_own_session'](['absolute-fixture'], self.root, self.root, 'c' * 64,
                lambda: True, lambda _: self.fail('client called'), None)
        self.assertEqual(events[0:2], ['start', 'stop'])
        self.assertEqual(events.count('close'), 3)

    def test_output_readiness_limit_is_fatal_and_readers_settle(self):
        value = self.ns['_Output']()
        value.start(io.BytesIO(b'x' * (self.ns['READY_BYTES'] + 1)), readiness=True)
        for thread in value.threads:
            thread.join(timeout=2)
        self.assertTrue(all(not thread.is_alive() for thread in value.threads))
        self.assertIsInstance(value.error, ValueError)
        self.assertLessEqual(len(value.snapshot()), 256 * 1024)

    def test_runtime_after_audit_runs_after_owner_failure_before_temporary_delete(self):
        destination, _ = self.prepare()
        events, owned_root = [], []
        @contextmanager
        def reserve():
            events.append('reserve')
            yield SimpleNamespace(close=lambda: events.append('release-port'))
        original = self.ns['_verify_extracted']
        def audit(root, lock, cancelled):
            events.append('audit')
            self.assertFalse(cancelled())
            return original(root, lock, cancelled)
        def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
            events.append('owner-stopped')
            owned_root.append(native)
            self.assertEqual(command[1:4], ['-I', '-S', '-B'])
            self.assertEqual(digest, sha((native / 'manifest.json').read_bytes()))
            raise RuntimeError('synthetic owned failure')
        with patch.dict(self.ns, {'_reserve_endpoint': reserve, '_own_session': owner,
                                 '_verify_extracted': audit}):
            with self.assertRaisesRegex(RuntimeError, 'owned failure'):
                self.ns['run'](destination / self.ns['MANIFEST'])
        self.assertEqual(events, ['reserve', 'audit', 'release-port', 'owner-stopped', 'audit'])
        self.assertFalse(owned_root[0].exists())

    def test_unknown_live_endpoint_refuses_before_runtime_hashing(self):
        destination, _ = self.prepare()
        @contextmanager
        def occupied():
            raise RuntimeError('occupied; no adoption')
            yield
        with patch.dict(self.ns, {'_reserve_endpoint': occupied,
                                 'verified_runtime': lambda *_a, **_k: self.fail('hashed before port refusal')}):
            with self.assertRaisesRegex(RuntimeError, 'no adoption'):
                self.ns['run'](destination / self.ns['MANIFEST'])


if __name__ == '__main__':
    unittest.main()

"""Real-file contracts for the generated, separately owned TranslateGemma 12B installer.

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

TEMPLATE = Path(__file__).resolve().parents[2] / 'packaging/translategemma12-setup/setup_translategemma_translation.py.in'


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
    if source.count('__TRANSLATEGEMMA12_SOURCE_LOCK_SHA256__') != 1:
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
    values = {'__file__': str(TEMPLATE), '__name__': 'translategemma12_owner_contract'}
    exec(compile(module, str(TEMPLATE), 'exec'), values)
    values.update(plain=plain, verified_reader=reader, checked_directory=directory,
                  LOCAL_TRANSLATION_PROVIDER='libretranslate-local')
    splitter = lambda value: (value,)
    values['_translation_state'] = SimpleNamespace(
        TRANSLATEGEMMA12_TRANSLATION_MODEL=values['MODEL'], _GEMMA4_SOURCE_LIMIT=1000,
        split_gemma4_v1_text=splitter,
        profile_splitter=lambda provider, model: splitter
            if provider == 'libretranslate-local' and model == values['MODEL'] else None)
    return values, source


class OwnerContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='translategemma12-owner-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.ns, self.source = load()
        self.support = self.root / 'kit/tools/translategemma12-setup'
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
        self.model_bytes = b'Synthetic held GGUF fixture; never executed.'
        self.ns['MODEL_INPUT'] = dict(self.ns['MODEL_INPUT'],
            bytes=len(self.model_bytes), sha256=sha(self.model_bytes))
        names = ['worker.py', 'translategemma_core.py', 'native/llama-server.exe', 'native/ggml.dll']
        self.members = {name: ('synthetic bytes: ' + name).encode() for name in names}
        self.members['notices/empty.txt'] = b''
        self.notice = b'Synthetic contract license; no real model payload.\n'
        for name in ('MODEL-LICENSE.html', 'RUNTIME-LICENSE.txt'):
            (self.support / name).write_bytes(self.notice)
        archive = self.zip_bytes(self.members)
        (self.support / self.ns['ARCHIVE']).write_bytes(archive)
        self.header = dict(schema='resonance-translategemma-gguf-observation/1', status='PASS_METADATA_STRUCTURE_ONLY',
                           full_tensor_payload_verified=False, fixture=True)
        helper = (
            'from pathlib import Path\n'
            'MODEL = ' + repr(self.ns['MODEL_INPUT']) + '\n'
            'NATIVE = ' + repr(self.ns['NATIVE_INPUT']) + '\n'
            'ENGINE = ' + repr(self.ns['ENGINE']) + '\n'
            'PROTOCOL = ' + repr(self.ns['PROTOCOL']) + '\n'
            'REVISION = ' + repr(self.ns['MODEL']) + '\n'
            'MODEL_ROW = dict(MODEL)\n'
            'def capacity(*args, **kwargs):\n'
            '    return dict(status="PASS", **kwargs)\n'
            'def transfer(row, path, cancelled=lambda:False):\n'
            '    if cancelled(): raise InterruptedError("fixture cancelled")\n'
            '    with Path(path).open("xb") as output: output.write(' + repr(self.model_bytes) + ')\n'
            '    return dict(scope="complete_pinned_asset", complete_model_verified=True)\n'
            'def inspect_gguf(stream):\n'
            '    stream.seek(0)\n'
            '    if stream.read() != ' + repr(self.model_bytes) + ': raise ValueError("fixture header")\n'
            '    return ' + repr(self.header) + '\n'
        ).encode('utf-8')
        (self.support / 'translategemma_inputs.py').write_bytes(helper)
        self.lock = {
            'schema': 'resonance-translategemma12-owner-source/1',
            'engine': self.ns['ENGINE'], 'protocol': self.ns['PROTOCOL'],
            'revision': self.ns['MODEL'], 'model': self.ns['MODEL_INPUT'],
            'native': self.ns['NATIVE_INPUT'], 'recipe': self.ns['RECIPE'],
            'input_helper': self.row(helper), 'gguf_header': self.header,
            'runtime': {'archive': self.row(archive),
                'files': {name: self.row(raw) for name, raw in self.members.items()},
                'python': '3.11.18'},
            'notices': {name: self.row(self.notice)
                        for name in ('MODEL-LICENSE.html', 'RUNTIME-LICENSE.txt')},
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

    def test_complete_profile_and_zero_byte_runtime_member_are_preserved(self):
        lock, raw = self.ns['inputs']()
        self.assertEqual(lock, self.lock)
        plan = self.ns['plan']()
        self.assertEqual(plan['cpu_threads'], 2)
        self.assertEqual(plan['endpoint'], 'http://127.0.0.1:18091')
        self.assertEqual(plan['download_bytes'], len(self.model_bytes))
        self.assertEqual(plan['local_copy_bytes'] + plan['download_bytes'], sum(
            row['bytes'] for row in self.ns['_files'](lock, raw).values()))
        self.assertEqual(lock['runtime']['files']['notices/empty.txt']['bytes'], 0)

    def test_changed_compiled_lock_refuses_before_archive_access(self):
        (self.support / 'source-lock.json').write_bytes(b'{}\n')
        with patch.dict(self.ns, {'_hold': lambda *_: self.fail('asset accessed')}):
            with self.assertRaisesRegex(ValueError, 'source lock'):
                self.ns['inputs']()

    def test_missing_native_server_refuses(self):
        self.lock['runtime']['files'].pop('native/llama-server.exe')
        self.write_lock()
        with self.assertRaisesRegex(ValueError, 'complete runtime'):
            self.ns['inputs']()

    def test_model_weights_inside_small_runtime_refuse(self):
        self.lock['runtime']['files']['native/unreviewed.gguf'] = self.row(b'x')
        self.write_lock()
        with self.assertRaisesRegex(ValueError, 'Model weights'):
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
                lambda value: value['runtime'].__setitem__('versions', {'torch': '2.9.1'}),
                lambda value: value.__setitem__('protocol', 'other/1')):
            original = copy.deepcopy(self.lock)
            mutate(self.lock)
            self.write_lock()
            with self.assertRaises(ValueError):
                self.ns['inputs']()
            self.lock = original

    def test_notice_bytes_are_checked_without_archive_execution(self):
        (self.support / 'MODEL-LICENSE.html').write_bytes(self.notice.replace(b'Synthetic', b'Changed!!'))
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
        self.assertFalse(any(p.name.startswith('.translategemma12-prepare-') for p in self.root.iterdir()))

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
            with self.assertRaisesRegex(ValueError, 'exact TranslateGemma 12B profile'):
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

    def test_empty_notice_is_extracted_and_rechecked(self):
        destination = self.root / 'native'
        destination.mkdir()
        digest = self.ns['_unpack'](io.BytesIO(self.zip_bytes(self.members)),
                                   destination, self.lock, lambda: False)
        self.assertEqual((destination / 'notices/empty.txt').read_bytes(), b'')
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
        self.assertFalse(any(p.name.startswith('.translategemma12-prepare-') for p in self.root.iterdir()))

    def test_setup_refuses_app_and_kit_overlap(self):
        for value in (self.installed / 'translator', self.root / 'kit/translator', self.root):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ns['_external'](value, new=True)

    def process_fixture(self, *, wrong_nonce=False):
        events, nonce = [], 'a' * 32
        identity = dict(schema='resonance-translategemma12-owner/1', nonce='b' * 32 if wrong_nonce else nonce,
            manifest_sha256='c' * 64, revision=self.ns['MODEL'],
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


    def test_changed_input_helper_is_refused_before_execution(self):
        path = self.support / 'translategemma_inputs.py'
        sentinel = self.root / 'executed'
        path.write_text('from pathlib import Path\nPath(' + repr(str(sentinel)) + ').write_text("bad")\n',
                        encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'admission source'):
            self.ns['_input_helper'](self.lock)
        self.assertFalse(sentinel.exists())

    def test_fixed_model_native_and_recipe_are_not_interchangeable(self):
        for field, key, value in (
            ('model', 'revision', '0' * 40), ('native', 'commit', '0' * 40),
            ('recipe', 'temperature', 0.7), ('recipe', 'seed', 43)):
            original = copy.deepcopy(self.lock)
            self.lock[field] = dict(self.lock[field], **{key: value})
            self.write_lock()
            with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                self.ns['inputs']()
            self.lock = original
            self.write_lock()

    def test_capacity_refusal_precedes_transfer_and_any_output(self):
        helper = self.ns['_input_helper'](self.lock)
        helper.capacity = lambda *_a, **_k: (_ for _ in ()).throw(ValueError('capacity refusal'))
        helper.transfer = lambda *_a, **_k: self.fail('download before capacity admission')
        destination = self.root / 'no-memory'
        with patch.dict(self.ns, {'_input_helper': lambda _: helper}):
            with self.assertRaisesRegex(ValueError, 'capacity refusal'):
                self.ns['prepare'](destination)
        self.assertFalse(destination.exists())

    def test_small_runtime_refusal_precedes_large_transfer(self):
        changed = dict(self.members)
        changed['worker.py'] = b'not the reviewed worker'
        archive = self.zip_bytes(changed)
        (self.support / self.ns['ARCHIVE']).write_bytes(archive)
        self.lock['runtime']['archive'] = self.row(archive)
        self.write_lock()
        helper = self.ns['_input_helper'](self.lock)
        helper.transfer = lambda *_a, **_k: self.fail('model downloaded before runtime verification')
        with patch.dict(self.ns, {'_input_helper': lambda _: helper}), self.assertRaises(ValueError):
            self.ns['prepare'](self.root / 'bad-runtime')
        self.assertFalse((self.root / 'bad-runtime').exists())

    def test_partial_download_failure_never_publishes_or_leaves_stage(self):
        helper = self.ns['_input_helper'](self.lock)
        def partial(_row, path, cancelled):
            Path(path).write_bytes(self.model_bytes[:5])
            raise RuntimeError('synthetic transfer failure')
        helper.transfer = partial
        with patch.dict(self.ns, {'_input_helper': lambda _: helper}):
            with self.assertRaisesRegex(RuntimeError, 'transfer failure'):
                self.ns['prepare'](self.root / 'partial')
        self.assertFalse((self.root / 'partial').exists())
        self.assertFalse(any(p.name.startswith('.translategemma12-prepare-') for p in self.root.iterdir()))

    def test_complete_hash_does_not_replace_exact_header_admission(self):
        helper = self.ns['_input_helper'](self.lock)
        helper.inspect_gguf = lambda _: dict(self.header, fixture='different')
        with patch.dict(self.ns, {'_input_helper': lambda _: helper}):
            with self.assertRaisesRegex(ValueError, 'model header'):
                self.ns['prepare'](self.root / 'wrong-header')
        self.assertFalse((self.root / 'wrong-header').exists())

    def test_changed_external_model_refuses_before_owned_process(self):
        destination, _ = self.prepare()
        model = destination / 'models' / self.ns['MODEL_INPUT']['file']
        model.write_bytes(b'x' * len(self.model_bytes))
        @contextmanager
        def reservation():
            yield SimpleNamespace(close=lambda: None)
        with patch.dict(self.ns, {'_reserve_endpoint': reservation,
                                 '_own_session': lambda *_a, **_k: self.fail('owned model admitted')}):
            with self.assertRaisesRegex(ValueError, 'pinned upstream bytes'):
                self.ns['run'](destination / self.ns['MANIFEST'])

    def test_external_model_is_not_copied_into_temporary_runtime(self):
        destination, _ = self.prepare()
        model = destination / 'models' / self.ns['MODEL_INPUT']['file']
        seen = []
        @contextmanager
        def reservation():
            yield SimpleNamespace(close=lambda: None)
        def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
            self.assertEqual(Path(command[-1]), model)
            self.assertEqual(command[0], str(self.installed / 'runtime/python.exe'))
            self.assertFalse(model.is_relative_to(temporary))
            self.assertFalse(any(path.suffix == '.gguf' for path in temporary.rglob('*')))
            self.assertEqual((native / 'manifest.json').read_bytes(),
                             self.ns['_encoded'](self.ns['_worker_manifest'](self.lock)))
            seen.append(native)
        with patch.dict(self.ns, {'_reserve_endpoint': reservation, '_own_session': owner}):
            result = self.ns['run'](destination / self.ns['MANIFEST'])
        self.assertTrue(result['complete_model_after_audit'])
        self.assertEqual(model.read_bytes(), self.model_bytes)
        self.assertFalse(seen[0].exists())

    def test_failure_diagnostics_are_read_after_owner_stops_before_temp_cleanup(self):
        destination, _ = self.prepare()
        events, parents, records = [], [], []
        @contextmanager
        def reservation():
            yield SimpleNamespace(close=lambda: None)
        def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
            parents.append(temporary)
            (temporary / 'translategemma12-native-diagnostics.json').write_bytes(
                b'{"status":"STARTUP_FAILURE","records":[]}\n')
            events.append('family-stopped')
            raise RuntimeError('owned failure')
        def observed(value):
            self.assertTrue(parents[0].exists())
            events.append('diagnostics')
            records.append(value)
        with patch.dict(self.ns, {'_reserve_endpoint': reservation, '_own_session': owner}):
            with self.assertRaisesRegex(RuntimeError, 'owned failure'):
                self.ns['run'](destination / self.ns['MANIFEST'], native_diagnostics=observed)
        self.assertEqual(events, ['family-stopped', 'diagnostics'])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['status'], 'COMPLETE_JSON')
        self.assertIs(records[0]['complete'], True)
        self.assertEqual(records[0]['report'], {'status': 'STARTUP_FAILURE', 'records': []})
        self.assertEqual(records[0]['sha256'], sha(records[0]['raw_utf8'].encode('utf-8')))
        self.assertFalse(parents[0].exists())

    def test_complete_worker_manifest_contains_only_the_frozen_public_contract(self):
        manifest = self.ns['_worker_manifest'](self.lock)
        self.assertEqual(set(manifest), {'schema', 'engine', 'revision', 'protocol',
            'model', 'native', 'license_accepted', 'trusted_weights', 'files'})
        self.assertEqual(manifest['schema'], 1)
        self.assertEqual(manifest['model'], self.ns['MODEL_INPUT'])
        self.assertEqual(manifest['native'], self.ns['NATIVE_INPUT'])
        self.assertEqual(set(manifest['files']), set(self.members))
        self.assertNotIn('manifest.json', manifest['files'])


    def test_optional_forced_stop_sink_preserves_absence_empty_partial_and_invalid_utf8(self):
        folder = self.root / 'optional-sink'
        folder.mkdir()
        observe = self.ns['_optional_failure_diagnostics']
        self.assertEqual(observe(folder), {
            'schema': 'resonance-translategemma12-optional-diagnostics/1',
            'status': 'NOT_AVAILABLE', 'complete': False})
        path = folder / 'translategemma12-native-diagnostics.json'
        for raw, status in ((b'', 'NOT_COMPLETED'), (b'{"incomplete":', 'PARTIAL'),
                            (b'{"utf8":"\xf0', 'PARTIAL')):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                value = observe(folder)
                self.assertEqual(value['status'], status)
                self.assertIs(value['complete'], False)
                self.assertEqual((value['bytes'], value['sha256']), (len(raw), sha(raw)))
                if 'raw_utf8' in value:
                    self.assertEqual(value['raw_utf8'].encode('utf-8'), raw)
                if 'raw_base64' in value:
                    self.assertEqual(self.ns['base64'].b64decode(value['raw_base64']), raw)
                self.assertEqual(path.read_bytes(), raw)


    def test_installed_recipe_capability_is_required_before_support_or_model_access(self):
        self.assertIsNone(self.ns['_application_profile']())
        original = self.ns['_translation_state']
        variants = [SimpleNamespace()]
        for field in vars(original):
            changed = dict(vars(original))
            del changed[field]
            variants.append(SimpleNamespace(**changed))
        for field, value in (
                ('TRANSLATEGEMMA12_TRANSLATION_MODEL', 'old-model'),
                ('_GEMMA4_SOURCE_LIMIT', 4500), ('_GEMMA4_SOURCE_LIMIT', True),
                ('split_gemma4_v1_text', None), ('profile_splitter', None),
                ('profile_splitter', lambda provider, model: lambda source: (source,))):
            changed = dict(vars(original), **{field: value})
            variants.append(SimpleNamespace(**changed))
        for index, module in enumerate(variants):
            with self.subTest(index=index), patch.dict(self.ns, {
                    '_translation_state': module,
                    '_read': lambda *_a, **_k: self.fail('support read before application admission')}):
                with self.assertRaisesRegex(ValueError, '1000-character source profile'):
                    self.ns['inputs']()
        self.assertIs(self.ns['_translation_state'], original)
        self.assertIsNone(self.ns['_application_profile']())


if __name__ == '__main__':
    unittest.main()

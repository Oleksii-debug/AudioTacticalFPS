"""Real-file contracts for the persistent MADLAD7 v2 owner template.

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

TEMPLATE = Path(__file__).resolve().parents[2] / 'packaging/madlad7-v2-setup/setup_madlad7_translation.py.in'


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
    if source.count('__MADLAD7_V2_SOURCE_LOCK_SHA256__') != 1:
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
    values = {'__file__': str(TEMPLATE), '__name__': 'madlad7_v2_owner_setup_contract'}
    exec(compile(module, str(TEMPLATE), 'exec'), values)
    values.update(plain=plain, verified_reader=reader, checked_directory=directory,
                  LOCAL_TRANSLATION_PROVIDER='libretranslate-local')
    splitter = lambda value: (value,)
    values['_translation_state'] = SimpleNamespace(
        MADLAD7_TRANSLATION_MODEL=values['MODEL'], _GEMMA4_SOURCE_LIMIT=1000,
        split_gemma4_v1_text=splitter,
        profile_splitter=lambda provider, model: splitter
            if provider == 'libretranslate-local' and model == values['MODEL'] else None)
    return values, source


class OwnerSetupContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='madlad7-v2-owner-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.ns, self.source = load()
        self.fixed = {key: copy.deepcopy(self.ns[key]) for key in (
            'APPLICATION', 'CORE_SHA256', 'RECIPE_SHA256', 'MODEL_INPUT', 'METADATA', 'WHEELS')}
        self.support = self.root / 'kit/tools/madlad7-v2-setup'
        (self.support / 'runtime').mkdir(parents=True)
        (self.support / 'wheels').mkdir()
        self.installed = self.root / 'installed/app'
        (self.installed / '.venv/Scripts').mkdir(parents=True)
        (self.installed / '.venv/Scripts/python.exe').write_bytes(b'finite venv redirector; never executed')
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
        self.published = []
        def publish(source, destination):
            if os.path.lexists(destination):
                raise FileExistsError('owned destination exists')
            self.published.append((Path(source), Path(destination)))
            os.rename(source, destination)
        self.ns['publish_directory_no_replace'] = publish
        self.model_content = {name: ('finite immutable input: ' + name + '\n').encode('utf-8')
                              for name in self.ns['MODEL_FILES']}
        self.model_content['model.bin'] = b'finite model bytes, never executed\n' * 128
        self.ns['MODEL_FILES'] = {name: self.row(raw) for name, raw in self.model_content.items()}
        self.ns['MODEL_INPUT'] = {'repository': self.ns['REPOSITORY'],
                                 'revision': self.ns['REVISION'], 'files': self.ns['MODEL_FILES']}
        self.wheel_content = {row['filename']: ('original finite kit wheel ' + row['filename']).encode()
                              for row in self.ns['WHEELS']}
        self.ns['WHEELS'] = [{**row, **self.row(self.wheel_content[row['filename']])}
                             for row in self.ns['WHEELS']]
        for name, raw in self.wheel_content.items():
            (self.support / 'wheels' / name).write_bytes(raw)
        metadata = b'{"fixture":"finite original model metadata, no network"}\n'
        self.ns['METADATA'] = self.row(metadata)
        (self.support / 'runtime-inputs.json').write_bytes(metadata)
        self.members = {name: ('# finite source bytes: ' + name + '\n').encode()
                        for name in self.ns['RUNTIME_FILES']}
        self.ns['CORE_SHA256'] = sha(self.members['madlad7_v2_core.py'])
        self.notice = b'Original finite license notice; no model execution.\n'
        for name in ('MODEL-LICENSE.txt', 'RUNTIME-LICENSE.txt'):
            (self.support / name).write_bytes(self.notice)
        self.members['madlad7_owner_runtime.py'] = self.helper_source()
        for name, raw in self.members.items():
            (self.support / 'runtime' / name).write_bytes(raw)
        self.lock = {
            'schema': 'resonance-madlad7-v2-owner-source/2',
            'engine': self.ns['ENGINE'], 'protocol': self.ns['PROTOCOL'],
            'revision': self.ns['MODEL'], 'model': self.ns['MODEL_INPUT'],
            'profile_id': self.ns['PROFILE_ID'], 'profile_name': self.ns['PROFILE_NAME'],
            'port': self.ns['PORT'], 'recipe': copy.deepcopy(self.ns['RECIPE']),
            'recipe_sha256': self.ns['RECIPE_SHA256'], 'core_sha256': self.ns['CORE_SHA256'],
            'runtime': {'files': {name: self.row(raw) for name, raw in self.members.items()},
                        'python': '3.11.18'},
            'wheels': self.ns['WHEELS'], 'metadata': self.ns['METADATA'],
            'notices': {name: self.row(self.notice)
                        for name in ('MODEL-LICENSE.txt', 'RUNTIME-LICENSE.txt')},
            'application': self.ns['APPLICATION'],
            'provenance': {'scope': 'finite real-file Setup boundary fixture only'},
        }
        self.lock = copy.deepcopy(self.lock)
        self.write_lock()

    @staticmethod
    def row(raw):
        return {'bytes': len(raw), 'sha256': sha(raw)}

    def helper_source(self):
        constants = {key: self.ns[key] for key in (
            'MODEL_FILES', 'WHEELS', 'RUNTIME', 'REPOSITORY', 'REVISION', 'ENGINE',
            'PROTOCOL', 'PROFILE_ID', 'PROFILE_NAME', 'PORT', 'CORE_SHA256', 'RECIPE_SHA256')}
        constants.update(
            MODEL_ALIAS=self.ns['MODEL'], METADATA_BYTES=self.ns['METADATA']['bytes'],
            METADATA_SHA256=self.ns['METADATA']['sha256'],
            APPLICATION_COMMIT=self.ns['APPLICATION']['commit'],
            APPLICATION_TREE=self.ns['APPLICATION']['tree'],
            APPLICATION_WHEEL_BYTES=self.ns['APPLICATION']['wheel_bytes'],
            APPLICATION_WHEEL_SHA256=self.ns['APPLICATION']['wheel_sha256'],
            MODEL_CONTENT=self.model_content, WHEEL_CONTENT=self.wheel_content)
        header = 'from pathlib import Path\nimport hashlib,json\n'
        header += ''.join(key + ' = ' + repr(value) + '\n' for key, value in constants.items())
        body = """
def pin(raw):
    return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def owner_identity():
    return {'engine':ENGINE,'protocol':PROTOCOL,'profile_id':PROFILE_ID,
        'profile_name':PROFILE_NAME,'model_alias':MODEL_ALIAS,'port':PORT,
        'core_sha256':CORE_SHA256,'recipe_sha256':RECIPE_SHA256}
def write(path,value):
    raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\\n').encode('utf-8')
    with Path(path).open('xb') as stream:
        stream.write(raw)
    return pin(raw)
def prepare(root,metadata,evidence,*,wheel_sources,cancelled):
    root,evidence,wheel_sources=map(Path,(root,evidence,wheel_sources))
    if cancelled():
        raise InterruptedError('finite preparation cancelled')
    if pin(Path(metadata).read_bytes()) != {'bytes':METADATA_BYTES,'sha256':METADATA_SHA256}:
        raise ValueError('finite original metadata changed')
    if {path.name for path in wheel_sources.iterdir()} != set(WHEEL_CONTENT):
        raise ValueError('finite four-wheel interface changed')
    root.mkdir()
    for name in ('model','wheels','site'):
        (root/name).mkdir()
    files={}
    for name,raw in MODEL_CONTENT.items():
        (root/'model'/name).write_bytes(raw)
        files['model/'+name]=pin(raw)
    for name,raw in WHEEL_CONTENT.items():
        if (wheel_sources/name).read_bytes() != raw:
            raise ValueError('finite original wheel changed')
        (root/'wheels'/name).write_bytes(raw)
        files['wheels/'+name]=pin(raw)
    for name,raw in {'ctranslate2/__init__.py':b'# finite site\\n',
                     'empty-data.txt':b''}.items():
        path=root/'site'/name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
        files['site/'+name]=pin(raw)
    value={'schema':'resonance-madlad7-owner-runtime/2','status':'PREPARED',
        'repository':REPOSITORY,'revision':REVISION,'files':files,'model':MODEL_FILES,
        'wheels':WHEELS,'runtime':RUNTIME,'python':{'fixture':'separate helper22 owns CORE admission'},
        'metadata_sha256':METADATA_SHA256,'dependency_closure':{'fixture':True},
        'owner':owner_identity()}
    manifest=write(root/'manifest.json',value)
    capacity={'status':'PASS','scope':'finite helper interface, not measured hardware'}
    write(evidence/'capacity-before.json',capacity)
    write(evidence/'wheel-audit.json',{'status':'PASS','scope':'finite helper interface'})
    write(evidence/'capacity-before-model.json',capacity)
    result={'schema':'resonance-madlad7-owner-runtime-preparation/2','status':'PASS',
        'manifest':manifest,'files':files,'owner':owner_identity(),
        'acquired':{name:{'status':'PASS'} for name in files if not name.startswith('site/')},
        'capacity_before':capacity,'capacity_before_model':capacity,
        'model_import':'NOT_RUN','inference':'NOT_RUN',
        'actual_preparation_process':{'mode':'FINITE_HELPER_INTERFACE'}}
    write(evidence/'preparation.json',result)
    return manifest
"""
        return (header + body).encode('utf-8')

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
        self.assertEqual(result['startup_model_copy_bytes'], 0)
        return destination, result

    def manifest_value(self, destination):
        path = destination / self.ns['MANIFEST']
        return path, json.loads(path.read_bytes())

    def reserve(self, events=None):
        @contextmanager
        def reservation():
            if events is not None:
                events.append('reserve')
            def close():
                if events is not None:
                    events.append('release-port')
            yield SimpleNamespace(close=close)
        return reservation

    def write_completion(self, temporary, destination, checksum, *, changed=None):
        health = self.health('a' * 32, checksum)
        payload = json.loads((destination / 'payload/manifest.json').read_bytes())
        input_files = {**payload['files'],
                       'manifest.json': self.row((destination / 'payload/manifest.json').read_bytes())}
        admitted = {'schema': 'resonance-madlad7-owner-admitted-runtime/2', 'admission': 'PASS',
                    'manifest_sha256': checksum, 'input_files': input_files}
        after = {'schema': 'resonance-madlad7-owner-runtime-after/2',
            'status': 'PASS_INPUTS_AND_NATIVE_IDLE', 'manifest_sha256': checksum,
            'session_returned': True, 'session_error_type': None,
            'held_input_after_audit': True, 'model_unloaded': True,
            'native_pending_before_unload': {'queued': 0, 'active': 0}, 'files': copy.deepcopy(input_files)}
        report = {'schema': 'resonance-madlad7-native-diagnostics/2', 'health': health,
            'startup_admission': 'PASS', 'forced_process_exit': False, 'terminal_error_type': None,
            'normal_runtime_after_audit': True, 'normal_source_after_audit': True,
            'runtime_admission': copy.deepcopy(admitted)}
        settlement = {'stdin_lease_closed': True, 'idle_wait_limit_seconds': 300,
            'idle_wait_seconds': 0.1, 'graceful_child_exit': True,
            'exit_code_before_family_stop': 0, 'forced_family_stop_required': False,
            'owned_family_stopped': True, 'output_readers_settled': True, 'health': copy.deepcopy(health)}
        documents = {'capacity-before.json': {'status': 'PASS', 'scope': 'finite fixture'},
                     'runtime-admission.json': admitted, 'runtime-after.json': after}
        if changed is not None:
            changed(settlement, report, documents)
        folder = temporary / 'runtime-context'
        folder.mkdir()
        for name, value in documents.items():
            (folder / name).write_bytes(self.ns['_encoded'](value))
        (temporary / 'madlad7-v2-native-diagnostics.json').write_bytes(self.ns['_encoded'](report))
        return settlement

    def health(self, nonce, manifest_sha256):
        return dict(schema='resonance-madlad7-owner/2', nonce=nonce,
            manifest_sha256=manifest_sha256, revision=self.ns['MODEL'], engine=self.ns['ENGINE'],
            protocol=self.ns['PROTOCOL'], profile_id=self.ns['PROFILE_ID'],
            core_sha256=self.ns['CORE_SHA256'], recipe_sha256=self.ns['RECIPE_SHA256'],
            port=18093, pid=12345)

    def test_fixed_v2_profile_plan_and_persistent_source_inventory(self):
        self.assertEqual(self.fixed['APPLICATION']['commit'], '016373a0dbb7270d5f2da8ba45112a91b4d784fa')
        self.assertEqual(self.fixed['APPLICATION']['wheel_sha256'],
                         '24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46')
        self.assertEqual(self.fixed['MODEL_INPUT']['files']['model.bin']['bytes'], 8312279065)
        self.assertEqual(self.fixed['CORE_SHA256'],
                         'ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508')
        canonical = json.dumps(self.ns['RECIPE'], ensure_ascii=True, sort_keys=True,
                               separators=(',', ':'), allow_nan=False).encode('ascii')
        self.assertEqual(sha(canonical), self.fixed['RECIPE_SHA256'])
        lock, raw = self.ns['inputs']()
        self.assertEqual(lock, self.lock)
        plan = self.ns['plan']()
        self.assertEqual(plan['endpoint'], 'http://127.0.0.1:18093')
        self.assertEqual(plan['profile_id'], 'madlad7-local-v2')
        self.assertEqual(plan['profile_name'], 'Local MADLAD7 translation v2')
        self.assertEqual(plan['cpu_threads'], 2)
        self.assertEqual(plan['startup_model_copy_bytes'], 0)
        self.assertEqual(plan['download_bytes'], sum(len(raw) for raw in self.model_content.values()))
        self.assertEqual(plan['local_copy_bytes'], sum(
            row['bytes'] for row in self.ns['_files'](lock, raw).values())
            + sum(len(value) for value in self.wheel_content.values()))
        self.assertEqual(plan['required_available_commit_bytes'], 28 * 1024**3)
        self.assertEqual(plan['required_free_memory_bytes'], len(self.model_content['model.bin']) + 3 * 1024**3)
        self.assertEqual(self.ns['START_SECONDS'], 300)
        self.assertEqual(self.ns['IDLE_CLOSE_SECONDS'], 300)
        self.assertEqual(self.ns['PRE_READY_CLOSE_SECONDS'], 30)
        self.assertEqual(self.ns['PREPARATION_FILES'], {
            'capacity-before.json', 'wheel-audit.json', 'capacity-before-model.json', 'preparation.json'})

    def test_installed_recipe_capability_precedes_every_support_or_model_access(self):
        self.assertIsNone(self.ns['_application_profile']())
        original = self.ns['_translation_state']
        variants = [SimpleNamespace()]
        for field in vars(original):
            changed = dict(vars(original))
            del changed[field]
            variants.append(SimpleNamespace(**changed))
        for field, value in (
                ('MADLAD7_TRANSLATION_MODEL', 'old-model'),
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

    def test_changed_compiled_lock_refuses_before_payload_access(self):
        (self.support / 'source-lock.json').write_bytes(b'{}\n')
        with patch.dict(self.ns, {'_hold': lambda *_: self.fail('payload accessed')}):
            with self.assertRaisesRegex(ValueError, 'source lock'):
                self.ns['inputs']()

    def test_runtime_sources_require_the_complete_five_nonempty_flat_files(self):
        original = copy.deepcopy(self.lock)
        variants = [
            lambda value: value['runtime']['files'].pop('worker.py'),
            lambda value: value['runtime']['files'].__setitem__('WORKER.PY', self.row(b'x')),
            lambda value: value['runtime']['files'].__setitem__('foreign/module.py', self.row(b'x')),
            lambda value: value['runtime']['files'].__setitem__('model.bin', self.row(b'x')),
            lambda value: value['runtime']['files'].__setitem__('worker.py', self.row(b'')),
            lambda value: value['runtime'].__setitem__('python', '3.12.0'),
            lambda value: value['runtime'].__setitem__('archive', self.row(b'old ZIP')),
        ]
        for index, mutate in enumerate(variants):
            self.lock = copy.deepcopy(original)
            mutate(self.lock)
            self.write_lock()
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.ns['inputs']()
        self.lock = original
        self.write_lock()
        extra = self.support / 'runtime/unlisted.py'
        extra.write_bytes(b'# not admitted\n')
        with self.assertRaisesRegex(ValueError, 'unlisted or missing'):
            self.ns['inputs']()
        extra.unlink()
        changed = self.support / 'runtime/worker.py'
        changed.write_bytes(b'x' * len(self.members['worker.py']))
        with self.assertRaisesRegex(ValueError, 'owner source changed'):
            self.ns['inputs']()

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

    def test_weight_recipe_application_and_profile_authorities_are_not_interchangeable(self):
        original = copy.deepcopy(self.lock)
        changes = [
            lambda value: value.__setitem__('protocol', 'madlad7b-ct2-translation/1'),
            lambda value: value.__setitem__('profile_id', 'madlad7-local-v1'),
            lambda value: value.__setitem__('profile_name', 'Old profile'),
            lambda value: value.__setitem__('port', 18091),
            lambda value: value.__setitem__('port', True),
            lambda value: value.__setitem__('core_sha256', '0' * 64),
            lambda value: value.__setitem__('recipe_sha256', '0' * 64),
            lambda value: value['recipe'].__setitem__('beam_size', 2),
            lambda value: value['recipe'].__setitem__('forward_weight', 0.75),
            lambda value: value['model'].__setitem__('revision', '0' * 40),
            lambda value: value['application'].__setitem__('commit', '48f08eea2b57d42e83d45493fda24c9df9db3898'),
            lambda value: value['application'].__setitem__('wheel_sha256', '0' * 64),
            lambda value: value['wheels'][0].__setitem__('sha256', '0' * 64),
            lambda value: value.__setitem__('provenance', {}),
        ]
        for index, mutate in enumerate(changes):
            self.lock = copy.deepcopy(original)
            mutate(self.lock)
            self.write_lock()
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.ns['inputs']()
        self.lock = original
        self.write_lock()
        self.assertEqual(self.ns['inputs']()[0], self.lock)

    def test_original_notices_and_metadata_are_checked_without_execution(self):
        for name in ('MODEL-LICENSE.txt', 'runtime-inputs.json'):
            path = self.support / name
            raw = path.read_bytes()
            path.write_bytes(b'x' * len(raw))
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ns['inputs']()
            path.write_bytes(raw)
        for name in ('nested/license.txt', 'model-license.TXT'):
            original = copy.deepcopy(self.lock)
            self.lock['notices'][name] = self.row(self.notice)
            self.write_lock()
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.ns['inputs']()
            self.lock = original
        self.write_lock()

    def test_changed_runtime_helper_is_refused_before_execution(self):
        path = self.support / 'runtime/madlad7_owner_runtime.py'
        sentinel = self.root / 'executed'
        path.write_text('from pathlib import Path\nPath(' + repr(str(sentinel)) + ').write_text("bad")\n',
                        encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'admission source'):
            self.ns['_input_helper'](self.lock)
        self.assertFalse(sentinel.exists())

    def test_resealed_helper_with_old_application_or_recipe_still_refuses(self):
        original = self.members['madlad7_owner_runtime.py']
        values = [
            ('APPLICATION_COMMIT', self.ns['APPLICATION']['commit'], '0' * 40),
            ('APPLICATION_WHEEL_SHA256', self.ns['APPLICATION']['wheel_sha256'], '0' * 64),
            ('RECIPE_SHA256', self.ns['RECIPE_SHA256'], '0' * 64),
            ('PORT', 18093, 18091),
        ]
        path = self.support / 'runtime/madlad7_owner_runtime.py'
        for field, before, after in values:
            source = original.decode('utf-8')
            before_line = field + ' = ' + repr(before) + '\n'
            self.assertEqual(source.count(before_line), 1)
            changed = source.replace(before_line, field + ' = ' + repr(after) + '\n').encode()
            path.write_bytes(changed)
            self.lock['runtime']['files']['madlad7_owner_runtime.py'] = self.row(changed)
            self.write_lock()
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'different fixed profile'):
                self.ns['_input_helper'](self.lock)
        path.write_bytes(original)

    def test_setup_publishes_one_persistent_payload_and_relocation_is_valid(self):
        destination, result = self.prepare()
        self.assertEqual(result['manifest'], str(destination / self.ns['MANIFEST']))
        self.assertEqual(len(self.published), 1)
        self.assertEqual(result['payload_manifest'], self.row((destination / 'payload/manifest.json').read_bytes()))
        self.assertEqual(set((destination / 'preparation').iterdir()),
                         {destination / 'preparation' / name for name in self.ns['PREPARATION_FILES']})
        self.assertEqual(len(result['preparation']['acquired']), 9)
        for name, raw in self.model_content.items():
            self.assertEqual((destination / 'payload/model' / name).read_bytes(), raw)
        for name, raw in self.wheel_content.items():
            self.assertEqual((destination / 'payload/wheels' / name).read_bytes(), raw)
            self.assertEqual((self.support / 'wheels' / name).read_bytes(), raw)
        self.assertEqual((destination / 'payload/site/empty-data.txt').read_bytes(), b'')
        relocated = self.root / 'moved'
        destination.rename(relocated)
        _, outer = self.manifest_value(relocated)
        with self.ns['verified_runtime'](relocated / self.ns['MANIFEST']) as (lock, streams):
            self.assertEqual(lock, self.lock)
            self.assertEqual(set(streams), set(outer['files']))
            self.assertTrue(all(not stream.closed for stream in streams.values()))
        self.assertTrue(all(stream.closed for stream in streams.values()))
        self.assertFalse(destination.exists())
        self.assertFalse(any(p.name.startswith('.madlad7-v2-prepare-') for p in self.root.iterdir()))

    def test_setup_refuses_existing_output_and_retains_its_bytes(self):
        destination = self.root / 'existing'
        destination.mkdir()
        sentinel = destination / 'mine'
        sentinel.write_bytes(b'unchanged')
        with self.assertRaises(FileExistsError):
            self.ns['prepare'](destination)
        self.assertEqual(sentinel.read_bytes(), b'unchanged')
        self.assertEqual(self.published, [])

    def test_cancel_or_partial_preparation_never_publishes_or_leaves_stage(self):
        destination = self.root / 'cancelled'
        with self.assertRaises(InterruptedError):
            self.ns['prepare'](destination, cancelled=lambda: True)
        self.assertFalse(destination.exists())
        helper = self.ns['_input_helper'](self.lock)
        error = RuntimeError('finite partial helper failure')
        def fail(root, metadata, evidence, *, wheel_sources, cancelled):
            root.mkdir()
            (root / 'partial-input').write_bytes(b'partial')
            raise error
        helper.prepare = fail
        destination = self.root / 'partial'
        with patch.dict(self.ns, {'_input_helper': lambda _: helper}), self.assertRaises(RuntimeError) as caught:
            self.ns['prepare'](destination)
        self.assertIs(caught.exception, error)
        self.assertFalse(destination.exists())
        self.assertEqual(self.published, [])
        self.assertFalse(any(p.name.startswith('.madlad7-v2-prepare-') for p in self.root.iterdir()))

    def test_original_four_preparation_receipts_and_manifest_agreement_are_required(self):
        for index, kind in enumerate(('missing', 'extra', 'schema', 'manifest', 'owner', 'import', 'inference')):
            helper = self.ns['_input_helper'](self.lock)
            original = helper.prepare
            def altered(root, metadata, evidence, *, wheel_sources, cancelled, kind=kind):
                result = original(root, metadata, evidence, wheel_sources=wheel_sources, cancelled=cancelled)
                if kind == 'missing':
                    (evidence / 'wheel-audit.json').unlink()
                elif kind == 'extra':
                    (evidence / 'unexpected.json').write_bytes(b'{}\n')
                else:
                    path = evidence / 'preparation.json'
                    value = json.loads(path.read_bytes())
                    field, bad = {
                        'schema': ('schema', 'old/1'),
                        'manifest': ('manifest', {'bytes': 1, 'sha256': '0' * 64}),
                        'owner': ('owner', {}),
                        'import': ('model_import', 'RUN'),
                        'inference': ('inference', 'RUN'),
                    }[kind]
                    value[field] = bad
                    path.write_bytes(self.ns['_encoded'](value))
                return result
            helper.prepare = altered
            destination = self.root / ('bad-receipt-' + str(index))
            with self.subTest(kind=kind), patch.dict(self.ns, {'_input_helper': lambda _: helper}), \
                    self.assertRaises(ValueError):
                self.ns['prepare'](destination)
            self.assertFalse(destination.exists())
        self.assertEqual(self.published, [])
        self.assertFalse(any(p.name.startswith('.madlad7-v2-prepare-') for p in self.root.iterdir()))

    def test_changed_outer_manifest_refuses_before_holding_payload(self):
        destination, _ = self.prepare()
        path, value = self.manifest_value(destination)
        value['protocol'] = 'foreign/1'
        raw = self.ns['_encoded'](value)
        path.write_bytes(raw)
        with patch.dict(self.ns, {'_hold': lambda *_: self.fail('payload admitted')}):
            with self.assertRaisesRegex(ValueError, 'exact MADLAD7 v2 profile'):
                with self.ns['verified_runtime'](path):
                    self.fail('invalid runtime admitted')
        self.assertEqual(path.read_bytes(), raw)

    def test_payload_manifest_paths_and_owner_identity_refuse_unsafe_variants(self):
        destination, _ = self.prepare()
        raw = (destination / 'payload/manifest.json').read_bytes()
        original = json.loads(raw)
        helper = self.ns['_input_helper'](self.lock)
        changes = [
            lambda value: value.__setitem__('schema', 'resonance-madlad7-runtime/1'),
            lambda value: value['owner'].__setitem__('port', 18091),
            lambda value: value['files'].__setitem__('../foreign', self.row(b'x')),
            lambda value: value['files'].__setitem__('site/a\\b', self.row(b'x')),
            lambda value: value['files'].__setitem__('foreign/a', self.row(b'x')),
            lambda value: value['files'].__setitem__('MODEL/model.bin', self.row(b'x')),
            lambda value: value['files'].__setitem__('site/extra', {'bytes': True, 'sha256': '0' * 64}),
            lambda value: value['files'].__setitem__('site/extra', {
                'bytes': len(self.model_content['model.bin']) + 1, 'sha256': '0' * 64}),
        ]
        for index, mutate in enumerate(changes):
            value = copy.deepcopy(original)
            mutate(value)
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.ns['_payload_files'](self.ns['_encoded'](value), helper)
        self.assertEqual(self.ns['_payload_files'](raw, helper), original['files'])

    def test_missing_changed_or_unlisted_persistent_members_refuse(self):
        destination, _ = self.prepare()
        source = destination / 'runtime/worker.py'
        raw = source.read_bytes()
        source.write_bytes(b'x' * len(raw))
        with self.assertRaises(ValueError):
            with self.ns['verified_runtime'](destination / self.ns['MANIFEST']):
                self.fail('changed source admitted')
        source.write_bytes(raw)
        model = destination / 'payload/model/config.json'
        original = model.read_bytes()
        model.unlink()
        with self.assertRaisesRegex(ValueError, 'missing or unlisted'):
            with self.ns['verified_runtime'](destination / self.ns['MANIFEST']):
                self.fail('missing model member admitted')
        model.write_bytes(original)
        extra = destination / 'unlisted'
        extra.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'missing or unlisted'):
            with self.ns['verified_runtime'](destination / self.ns['MANIFEST']):
                self.fail('extra member admitted')

    def test_held_static_after_audit_runs_and_preserves_original_session_failure(self):
        destination, _ = self.prepare()
        path = destination / 'runtime/worker.py'
        raw = path.read_bytes()
        held = None
        with self.assertRaisesRegex(ValueError, 'held owner source changed'):
            with self.ns['verified_runtime'](destination / self.ns['MANIFEST']) as (_, held):
                path.write_bytes(b'x' * len(raw))
        self.assertTrue(all(stream.closed for stream in held.values()))
        path.write_bytes(raw)
        error = RuntimeError('finite original serving failure')
        with self.assertRaises(RuntimeError) as caught:
            with self.ns['verified_runtime'](destination / self.ns['MANIFEST']) as (_, held):
                (destination / 'extra-after-failure').write_bytes(b'foreign')
                raise error
        self.assertIs(caught.exception, error)
        self.assertTrue(any('after-audit also failed' in note for note in error.__notes__))
        self.assertTrue(all(stream.closed for stream in held.values()))

    def test_setup_refuses_app_and_kit_overlap(self):
        for value in (self.installed / 'translator', self.root / 'kit/translator', self.root):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.ns['_external'](value, new=True)

    def test_start_holds_persistent_sources_and_never_copies_or_reads_model_in_parent(self):
        destination, _ = self.prepare()
        before = {path.relative_to(destination).as_posix(): path.read_bytes()
                  for path in destination.rglob('*') if path.is_file()}
        active, observed, temporaries = set(), [], []
        @contextmanager
        def tracking_reader(path):
            path = Path(path)
            if path.is_relative_to(destination / 'payload/model'):
                self.fail('parent read the model instead of the admitted worker')
            with reader(path) as stream:
                active.add(path)
                try:
                    yield stream
                finally:
                    active.remove(path)
        def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
            temporaries.append(temporary)
            self.assertEqual(command, [str(self.installed / 'runtime/python.exe'), '-I', '-S', '-B',
                str(destination / 'runtime/worker.py'), str(destination / 'payload'), digest])
            self.assertEqual(native, destination / 'runtime')
            self.assertEqual(digest, sha((destination / 'payload/manifest.json').read_bytes()))
            _, value = self.manifest_value(destination)
            self.assertTrue({destination / name for name in value['files']} <= active)
            self.assertIn(destination / self.ns['MANIFEST'], active)
            self.assertFalse(any(path.name == 'model.bin' for path in temporary.rglob('*')))
            self.assertTrue((destination / 'payload/model/model.bin').is_file())
            observed.append(True)
            return self.write_completion(temporary, destination, digest)
        with patch.dict(self.ns, {
                '_reserve_endpoint': self.reserve(), '_own_session': owner,
                'verified_reader': tracking_reader,
                '_copy_asset': lambda *_a, **_k: self.fail('Start copied a Setup asset')}):
            result = self.ns['run'](destination / self.ns['MANIFEST'])
        self.assertEqual(observed, [True])
        self.assertEqual(result['status'], 'STOPPED')
        self.assertTrue(result['complete_runtime_after_audit'])
        self.assertTrue(result['complete_model_after_audit'])
        self.assertTrue(result['complete_source_after_audit'])
        self.assertEqual(result['startup_model_copy_bytes'], 0)
        self.assertEqual(active, set())
        self.assertTrue(all(not folder.exists() for folder in temporaries))
        after = {path.relative_to(destination).as_posix(): path.read_bytes()
                 for path in destination.rglob('*') if path.is_file()}
        self.assertEqual(after, before)

    def test_normal_stop_requires_complete_original_after_audit_and_exact_settlement(self):
        destination, _ = self.prepare()
        changes = [
            ('lease', lambda s, r, d: s.__setitem__('stdin_lease_closed', False)),
            ('no_exit', lambda s, r, d: s.__setitem__('graceful_child_exit', False)),
            ('exit_code', lambda s, r, d: s.__setitem__('exit_code_before_family_stop', 73)),
            ('forced', lambda s, r, d: s.__setitem__('forced_family_stop_required', True)),
            ('job', lambda s, r, d: s.__setitem__('owned_family_stopped', False)),
            ('readers', lambda s, r, d: s.__setitem__('output_readers_settled', False)),
            ('health', lambda s, r, d: r['health'].__setitem__('nonce', 'b' * 32)),
            ('forced_report', lambda s, r, d: r.__setitem__('forced_process_exit', True)),
            ('terminal', lambda s, r, d: r.__setitem__('terminal_error_type', 'RuntimeError')),
            ('runtime_flag', lambda s, r, d: r.__setitem__('normal_runtime_after_audit', False)),
            ('source_flag', lambda s, r, d: r.__setitem__('normal_source_after_audit', False)),
            ('admission_missing', lambda s, r, d: d.pop('runtime-admission.json')),
            ('admission_sha', lambda s, r, d: d['runtime-admission.json'].__setitem__('manifest_sha256', '0' * 64)),
            ('after_missing', lambda s, r, d: d.pop('runtime-after.json')),
            ('after_schema', lambda s, r, d: d['runtime-after.json'].__setitem__('schema', 'old/1')),
            ('after_status', lambda s, r, d: d['runtime-after.json'].__setitem__('status', 'FAIL')),
            ('after_sha', lambda s, r, d: d['runtime-after.json'].__setitem__('manifest_sha256', '0' * 64)),
            ('returned', lambda s, r, d: d['runtime-after.json'].__setitem__('session_returned', False)),
            ('error', lambda s, r, d: d['runtime-after.json'].__setitem__('session_error_type', 'RuntimeError')),
            ('held', lambda s, r, d: d['runtime-after.json'].__setitem__('held_input_after_audit', False)),
            ('unloaded', lambda s, r, d: d['runtime-after.json'].__setitem__('model_unloaded', False)),
            ('busy', lambda s, r, d: d['runtime-after.json'].__setitem__(
                'native_pending_before_unload', {'queued': 0, 'active': 1})),
            ('files', lambda s, r, d: d['runtime-after.json']['files'].pop('model/config.json')),
            ('after_failure', lambda s, r, d: d.__setitem__('runtime-after-failure.json', {'status': 'FAIL'})),
        ]
        for label, change in changes:
            seen, folders = [], []
            def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
                folders.append(temporary)
                return self.write_completion(temporary, destination, digest, changed=change)
            with self.subTest(label=label), patch.dict(self.ns, {
                    '_reserve_endpoint': self.reserve(), '_own_session': owner}), \
                    self.assertRaisesRegex(RuntimeError, 'complete normal unload'):
                self.ns['run'](destination / self.ns['MANIFEST'], native_diagnostics=seen.append)
            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0]['status'], 'COMPLETE_JSON')
            self.assertTrue(all(not path.exists() for path in folders))
        self.assertTrue((destination / 'payload/model/model.bin').exists())

    def test_original_owner_error_and_partial_sink_are_retained_before_temp_cleanup(self):
        destination, _ = self.prepare()
        events, folders, records = [], [], []
        error = RuntimeError('finite owned failure')
        original = b'{"incomplete":"raw retained source'
        def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
            folders.append(temporary)
            (temporary / 'madlad7-v2-native-diagnostics.json').write_bytes(original)
            events.append('family-stopped')
            raise error
        def observed(value):
            self.assertTrue(folders[0].exists())
            events.append('diagnostics')
            records.append(value)
        with patch.dict(self.ns, {'_reserve_endpoint': self.reserve(), '_own_session': owner}), \
                self.assertRaises(RuntimeError) as caught:
            self.ns['run'](destination / self.ns['MANIFEST'], native_diagnostics=observed)
        self.assertIs(caught.exception, error)
        self.assertEqual(events, ['family-stopped', 'diagnostics'])
        self.assertEqual(records[0]['status'], 'PARTIAL')
        self.assertEqual(records[0]['raw_utf8'].encode('utf-8'), original)
        self.assertEqual(records[0]['sha256'], sha(original))
        self.assertFalse(folders[0].exists())
        for primary_present in (True, False):
            for kind in ('partial-context', 'callback'):
                folders, captures = [], []
                primary = RuntimeError('finite original owned session failure')
                secondary = LookupError('finite optional diagnostics callback failure')
                def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
                    folders.append(temporary)
                    settlement = self.write_completion(temporary, destination, digest)
                    if kind == 'partial-context':
                        (temporary / 'runtime-context/runtime-after.json').write_bytes(b'{"partial":')
                    if primary_present:
                        raise primary
                    return settlement
                def capture(value):
                    captures.append(value)
                    if kind == 'callback':
                        raise secondary
                expected_type = RuntimeError if primary_present else (
                    ValueError if kind == 'partial-context' else LookupError)
                with self.subTest(primary_present=primary_present, kind=kind), patch.dict(self.ns, {
                        '_reserve_endpoint': self.reserve(), '_own_session': owner}), \
                        self.assertRaises(expected_type) as caught:
                    self.ns['run'](destination / self.ns['MANIFEST'], native_diagnostics=capture)
                if primary_present:
                    self.assertIs(caught.exception, primary)
                    diagnostic_type = 'JSONDecodeError' if kind == 'partial-context' else 'LookupError'
                    self.assertTrue(any(diagnostic_type in note for note in primary.__notes__))
                elif kind == 'callback':
                    self.assertIs(caught.exception, secondary)
                self.assertEqual(len(captures), 0 if kind == 'partial-context' else 1)
                self.assertTrue(all(not folder.exists() for folder in folders))
        self.assertTrue((destination / 'payload/model/model.bin').exists())

    def test_context_and_optional_sink_keep_exact_bytes_and_refuse_unlisted_or_partial_context(self):
        folder = self.root / 'original-diagnostics'
        folder.mkdir()
        observe = self.ns['_optional_failure_diagnostics']
        value = observe(folder)
        self.assertFalse(value['complete'])
        self.assertEqual(value['status'], 'NOT_AVAILABLE')
        self.assertEqual(value['runtime_context']['status'], 'NOT_AVAILABLE')
        path = folder / 'madlad7-v2-native-diagnostics.json'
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
        context = folder / 'runtime-context'
        context.mkdir()
        original = b'{\r\n  "status": "FAIL", "text": "\\u0410"\r\n}\r\n'
        after = context / 'runtime-after-failure.json'
        after.write_bytes(original)
        value = observe(folder)['runtime_context']
        self.assertEqual(value['files'][after.name]['raw_utf8'].encode('utf-8'), original)
        self.assertEqual(value['files'][after.name]['sha256'], sha(original))
        self.assertEqual(value['parsed'][after.name], json.loads(original))
        extra = context / 'unreviewed.json'
        extra.write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError, 'unlisted evidence'):
            observe(folder)
        extra.unlink()
        for raw in (b'', b'{"partial":'):
            after.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                observe(folder)
            self.assertEqual(after.read_bytes(), raw)

    def test_actual_exclusive_endpoint_refuses_unknown_server_before_runtime_hashing(self):
        destination, _ = self.prepare()
        self.assertEqual((self.ns['HOST'], self.ns['PORT']), ('127.0.0.1', 18093))
        with self.ns['_reserve_endpoint']():
            with patch.dict(self.ns, {
                    'verified_runtime': lambda *_a, **_k: self.fail('hashed before exclusive-port refusal')}):
                with self.assertRaisesRegex(RuntimeError, 'already in use'):
                    self.ns['run'](destination / self.ns['MANIFEST'])
        with self.ns['_reserve_endpoint']() as reservation:
            self.assertEqual(reservation.getsockname(), ('127.0.0.1', 18093))

    def process_fixture(self, *, wrong_nonce=False, exit_code=0, close_error=False, stop_error=None,
                        exit_after=0.0, health_error=None, output_start_error=None):
        events, nonce = [], 'a' * 32
        identity = self.health('b' * 32 if wrong_nonce else nonce, 'c' * 64)
        state = SimpleNamespace(lease_closed=False, lease=None, now=0.0, lease_closed_at=None)
        class Stream(io.BytesIO):
            def __init__(stream, label, raw=b''):
                super().__init__(raw)
                stream.label = label
            def close(stream):
                if stream.closed:
                    return
                if stream.label == 'stdin':
                    state.lease = stream.getvalue()
                    state.lease_closed = True
                    state.lease_closed_at = state.now
                    events.append('lease-close')
                    if close_error:
                        super().close()
                        raise BrokenPipeError('finite lease close refusal')
                else:
                    if 'stop' not in events:
                        raise AssertionError('output stream closed before stock family stop')
                    events.append('close-' + stream.label)
                super().close()
        process = SimpleNamespace(
            pid=12345, stdin=Stream('stdin'), stdout=Stream('stdout', json.dumps(identity).encode() + b'\n'),
            stderr=Stream('stderr', b'finite complete diagnostics'),
            poll=lambda: exit_code if state.lease_closed
                and state.now - state.lease_closed_at >= exit_after else None)
        self.addCleanup(lambda: [stream.close() for stream in
                                (process.stdin, process.stdout, process.stderr)
                                if not stream.closed and ('stop' in events or stream is process.stdin)])
        class Output:
            def __init__(value):
                value.error = None
                value.ready = self.ns['queue'].Queue(maxsize=1)
                value.blocks = []
            def start(value, stream, readiness=False):
                if output_start_error is not None:
                    raise output_start_error
                raw = stream.read()
                value.blocks.append(raw)
                if readiness:
                    value.ready.put(raw.split(b'\n', 1)[0] + b'\n')
            def finish(value, actual):
                if actual is not process:
                    raise AssertionError('foreign process output close')
                events.append('output-finish')
                for stream in (actual.stdin, actual.stdout, actual.stderr):
                    stream.close()
            def snapshot(value):
                return b''.join(value.blocks)
        def start(command, **kwargs):
            events.append('start')
            self.assertTrue(kwargs['stdin_pipe'])
            self.assertEqual(kwargs['cwd'], self.root)
            state.start = (command, kwargs)
            return process
        def stop(actual):
            self.assertIs(actual, process)
            events.append('stop')
            if stop_error is not None:
                raise stop_error
        def health(value):
            events.append('health')
            self.assertEqual(value, identity)
            if health_error is not None:
                raise health_error
        def sleep(seconds):
            state.now += seconds
        changes = dict(start_owned_process=start, stop_owned_process=stop, _health=health,
            _Output=Output, uuid4=lambda: SimpleNamespace(hex=nonce),
            time=SimpleNamespace(monotonic=lambda: state.now, sleep=sleep))
        return events, changes, state, process

    def test_idle_lease_close_precedes_normal_exit_then_stock_job_and_output_settlement(self):
        for delay in (0.0, 31.0, 299.0):
            with self.subTest(exit_after=delay):
                events, changes, state, process = self.process_fixture(exit_after=delay)
                done = []
                def ready(info):
                    events.append('callback')
                    self.assertEqual(info['endpoint'], 'http://127.0.0.1:18093')
                    self.assertEqual(info['profile_id'], 'madlad7-local-v2')
                    self.assertEqual(info['profile_name'], 'Local MADLAD7 translation v2')
                    self.assertEqual(info['pid'], process.pid)
                    self.assertEqual(info['recipe_sha256'], self.ns['RECIPE_SHA256'])
                    done.append(True)
                with patch.dict(self.ns, changes):
                    value = self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                        lambda: bool(done), ready, lambda raw: events.append('diagnostics'))
                self.assertEqual(json.loads(state.lease), {'nonce': 'a' * 32, 'threads': 2})
                self.assertEqual(events, ['start', 'health', 'callback', 'lease-close', 'stop',
                                         'output-finish', 'close-stdout', 'close-stderr', 'diagnostics'])
                self.assertEqual(value['idle_wait_limit_seconds'], 300)
                if delay == 0.0:
                    self.assertEqual(value['idle_wait_seconds'], 0.0)
                self.assertGreaterEqual(value['idle_wait_seconds'], delay)
                self.assertLess(value['idle_wait_seconds'], delay + .1001)
                self.assertTrue(value['graceful_child_exit'])
                self.assertEqual(value['exit_code_before_family_stop'], 0)
                self.assertFalse(value['forced_family_stop_required'])
                self.assertTrue(value['stdin_lease_closed'])
                self.assertTrue(value['owned_family_stopped'])
                self.assertTrue(value['output_readers_settled'])
                self.assertEqual(value['health'], self.health('a' * 32, 'c' * 64))

    def test_callback_failure_still_grants_idle_unload_and_preserves_original_error(self):
        events, changes, state, _ = self.process_fixture()
        error = RuntimeError('finite original matrix failure')
        def ready(_):
            events.append('callback')
            raise error
        with patch.dict(self.ns, changes), self.assertRaises(RuntimeError) as caught:
            self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                lambda: False, ready, lambda raw: events.append('diagnostics'))
        self.assertIs(caught.exception, error)
        self.assertEqual(events[:4], ['start', 'health', 'callback', 'lease-close'])
        self.assertEqual(events[-4:], ['output-finish', 'close-stdout', 'close-stderr', 'diagnostics'])
        self.assertEqual(events.count('stop'), 1)

    def test_wrong_owned_readiness_and_pre_ready_cancel_never_call_client(self):
        events, changes, state, _ = self.process_fixture(wrong_nonce=True)
        with patch.dict(self.ns, changes), self.assertRaisesRegex(RuntimeError, 'readiness identity'):
            self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                lambda: False, lambda _: self.fail('client called'), None)
        self.assertNotIn('health', events)
        self.assertEqual(events.count('stop'), 1)
        self.assertIn('lease-close', events)
        events, changes, state, _ = self.process_fixture()
        with patch.dict(self.ns, changes):
            value = self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                lambda: True, lambda _: self.fail('client called'), None)
        self.assertNotIn('health', events)
        self.assertEqual(events.count('stop'), 1)
        self.assertTrue(value['output_readers_settled'])
        self.assertEqual(value['idle_wait_limit_seconds'], 30)
        for boundary in ('health_error', 'output_start_error'):
            error = RuntimeError('finite pre-ready ' + boundary)
            events, changes, state, _ = self.process_fixture(exit_code=None, **{boundary: error})
            with self.subTest(boundary=boundary), patch.dict(self.ns, changes), \
                    self.assertRaises(RuntimeError) as caught:
                self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                    lambda: False, lambda _: self.fail('client called'), None)
            self.assertIs(caught.exception, error)
            self.assertEqual(state.now - state.lease_closed_at, 30.0)
            self.assertLess(events.index('lease-close'), events.index('stop'))
            self.assertEqual(events.count('stop'), 1)
            self.assertIn('output-finish', events)

    def test_grace_limit_forces_only_after_thirty_seconds_and_never_claims_normal_exit(self):
        destination, _ = self.prepare()
        for accepted, limit in ((False, 30), (True, 300)):
            events, changes, state, _ = self.process_fixture(exit_code=None)
            done = []
            def ready(_):
                self.assertTrue(accepted)
                done.append(True)
            with self.subTest(accepted_ready=accepted), patch.dict(self.ns, changes):
                value = self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                    lambda: bool(done) if accepted else True, ready, None)
            self.assertEqual(value['idle_wait_limit_seconds'], limit)
            self.assertGreaterEqual(value['idle_wait_seconds'], float(limit))
            self.assertLess(value['idle_wait_seconds'], limit + .0001)
            self.assertTrue(value['forced_family_stop_required'])
            self.assertFalse(value['graceful_child_exit'])
            self.assertIsNone(value['exit_code_before_family_stop'])
            self.assertLess(events.index('lease-close'), events.index('stop'))
            self.assertTrue(value['owned_family_stopped'])
            self.assertTrue(value['output_readers_settled'])
            def owner(command, native, temporary, digest, cancelled, ready, diagnostics):
                complete = self.write_completion(temporary, destination, digest)
                return {**value, 'health': complete['health']}
            with patch.dict(self.ns, {'_reserve_endpoint': self.reserve(), '_own_session': owner}), \
                    self.assertRaisesRegex(RuntimeError, 'complete normal unload'):
                self.ns['run'](destination / self.ns['MANIFEST'])
        for code, close_error in ((73, False), (0, True)):
            events, changes, state, _ = self.process_fixture(exit_code=code, close_error=close_error)
            with patch.dict(self.ns, changes):
                value = self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                    lambda: True, lambda _: self.fail('client called'), None)
            self.assertEqual(value['exit_code_before_family_stop'], code)
            self.assertEqual(value['stdin_lease_closed'], not close_error)
            self.assertTrue(value['owned_family_stopped'])

    def test_stock_stop_failure_still_settles_output_readers_without_publishing_success(self):
        error = RuntimeError('finite stock family-stop refusal')
        events, changes, state, process = self.process_fixture(stop_error=error)
        with patch.dict(self.ns, changes), self.assertRaises(RuntimeError) as caught:
            self.ns['_own_session'](['finite-direct-base'], self.root, self.root, 'c' * 64,
                lambda: True, lambda _: self.fail('client called'), None)
        self.assertIs(caught.exception, error)
        self.assertEqual(events[-4:], ['stop', 'output-finish', 'close-stdout', 'close-stderr'])
        self.assertTrue(process.stdin.closed and process.stdout.closed and process.stderr.closed)

    def test_real_output_readiness_bound_and_reader_settlement(self):
        value = self.ns['_Output']()
        value.start(io.BytesIO(b'x' * (self.ns['READY_BYTES'] + 1)), readiness=True)
        for thread in value.threads:
            thread.join(timeout=2)
        self.assertTrue(all(not thread.is_alive() for thread in value.threads))
        self.assertIsInstance(value.error, ValueError)
        self.assertLessEqual(len(value.snapshot()), 256 * 1024)
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        value.finish(process)
        self.assertTrue(all(stream.closed for stream in (process.stdin, process.stdout, process.stderr)))

    def test_exact_nonce_health_closes_connection_for_success_and_every_refusal(self):
        expected = self.health('a' * 32, 'c' * 64)
        good = self.ns['_encoded'](expected)
        for label, status, raw in (
                ('good', 200, good), ('status', 503, good),
                ('identity', 200, self.ns['_encoded']({**expected, 'pid': 54321})),
                ('large', 200, b'x' * (self.ns['READY_BYTES'] + 1))):
            closed, calls = [], []
            response = SimpleNamespace(status=status, read=lambda maximum: raw)
            connection = SimpleNamespace(
                request=lambda method, route: calls.append((method, route)),
                getresponse=lambda: response, close=lambda: closed.append(True))
            fake_http = SimpleNamespace(client=SimpleNamespace(
                HTTPConnection=lambda host, port, timeout: connection))
            with self.subTest(label=label), patch.dict(self.ns, {'http': fake_http}):
                if label == 'good':
                    self.ns['_health'](expected)
                else:
                    with self.assertRaises(RuntimeError):
                        self.ns['_health'](expected)
            self.assertEqual(calls, [('GET', '/health/' + 'a' * 32)])
            self.assertEqual(closed, [True])

    def test_direct_base_command_and_minimal_offline_environment_keep_model_out_of_temp(self):
        payload = self.root / 'persistent/payload'
        runtime = self.root / 'persistent/runtime'
        temporary = self.root / 'temporary'
        checksum = 'c' * 64
        command = self.ns['_command'](runtime, checksum, payload)
        self.assertEqual(command, [str(self.installed / 'runtime/python.exe'), '-I', '-S', '-B',
                                  str(runtime / 'worker.py'), str(payload), checksum])
        env = {'SystemRoot': r'C:\Windows', 'PATH': 'untrusted', 'HIP_PATH': 'untrusted',
               'HF_TOKEN': 'must not enter child', 'PYTHONPATH': 'untrusted',
               'NUMBER_OF_PROCESSORS': '2'}
        with patch.dict(os.environ, env, clear=True):
            child = self.ns['_environment'](runtime, temporary)
        self.assertEqual(child['PATH'], str(Path(r'C:\Windows') / 'System32'))
        self.assertEqual(child['TEMP'], str(temporary))
        self.assertEqual(child['TMP'], str(temporary))
        self.assertTrue(all(child[name] == '2' for name in
                            ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS')))
        self.assertTrue(all(child[name] == '1' for name in
                            ('HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'HF_HUB_DISABLE_TELEMETRY')))
        self.assertTrue({'HIP_PATH', 'HF_TOKEN', 'PYTHONPATH'}.isdisjoint(child))


if __name__ == '__main__':
    unittest.main()

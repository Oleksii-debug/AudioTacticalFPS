"""Finite real-file, ZIP, transfer and owned-reader contracts; no model execution."""
from contextlib import contextmanager
import copy
from email.message import Message
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[3]


def loaded(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


q = loaded('_tg_runtime_contracts',
    'carr-library/scripts/qualification/translategemma12/translategemma_runtime.py')
worker = loaded('_tg_runtime_original_worker_contracts',
    'carr-library/scripts/qualification/translategemma12/native_worker.py')
reader = loaded('_tg_runtime_original_reader_contracts', 'carr-library/scripts/read_setup_asset_bytes.py')
stock = loaded('_tg_runtime_original_publisher_contracts', 'carr-library/scripts/publish_owner_draft.py')


def row(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def make_zip(files, *, symlink=None):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w', compression=zipfile.ZIP_STORED) as archive:
        for name, raw in files:
            item = zipfile.ZipInfo(name)
            # Preserve the hostile bytes instead of platform constructor normalization.
            item.filename = name
            item.create_system = 3
            item.external_attr = (stat.S_IFLNK | 0o777 if name == symlink
                                  else stat.S_IFREG | 0o600) << 16
            archive.writestr(item, raw)
    return result.getvalue()


class PublicResponse:
    def __init__(self, payload, *, status=200, headers=None, url='https://huggingface.co/fixed'):
        self.payload, self.status, self.url = io.BytesIO(payload), status, url
        self.headers = Message()
        for key, value in (headers or [('Content-Length', str(len(payload)))]):
            self.headers[key] = value
        self.closed = False
    def geturl(self):
        return self.url
    def read(self, amount):
        return self.payload.read(amount)
    read1 = read
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.closed = True


class RuntimeContracts(unittest.TestCase):
    def root(self):
        value = tempfile.TemporaryDirectory()
        self.addCleanup(value.cleanup)
        return Path(value.name).resolve()

    def public(self, root, response, *, payload=b'exact public Q6 bytes', cancel=lambda: False):
        model = dict(q.MODEL, bytes=len(payload), sha256=row(payload)['sha256'], file='tiny.gguf')
        selected = dict(file='tiny.gguf', **row(payload), url='https://huggingface.co/fixed')
        calls = []
        def opening(request, timeout):
            calls.append((request.full_url, request.get_method(), dict(request.header_items()), timeout))
            return response
        with patch.object(q, 'MODEL', model), patch.object(q, 'MODEL_ROW', selected):
            result = q.transfer(selected, root / 'tiny.gguf', cancelled=cancel, seconds=10,
                                transport=SimpleNamespace(open=opening))
        return result, calls

    def test_fixed_inventory_is_complete_and_source_mutation_is_refused(self):
        admitted = q.inventory(ROOT)
        self.assertEqual(len(admitted['outer_files']), 13)
        self.assertEqual(len(admitted['runtime_files']), 82)
        self.assertEqual(sum(item['bytes'] for item in admitted['runtime_files'].values()), 71707657)
        self.assertEqual(admitted['native']['commit'], '171527522610996f5f0acf12334e185156ca8f44')
        self.assertIn('native/msvcp140.dll', admitted['runtime_files'])
        root = self.root()
        target = root / q.INVENTORY
        target.parent.mkdir(parents=True)
        raw = (ROOT / q.INVENTORY).read_bytes()
        target.write_bytes(raw + b' ')
        with self.assertRaisesRegex(ValueError, 'Pinned diagnostic source changed'):
            q.inventory(root)
        target.write_bytes(raw)
        self.assertEqual(q.inventory(root), admitted)

    def test_complete_public_transfer_preserves_exact_bytes_and_new_path(self):
        root = self.root()
        payload = b'exact public Q6 bytes'
        response = PublicResponse(payload)
        result, calls = self.public(root, response)
        self.assertEqual((root / 'tiny.gguf').read_bytes(), payload)
        self.assertEqual({key: result[key] for key in ('bytes', 'sha256')}, row(payload))
        self.assertTrue(result['complete_model_verified'])
        self.assertTrue(response.closed)
        self.assertEqual(calls[0][1], 'GET')
        self.assertNotIn('Authorization', calls[0][2])
        self.assertNotIn('Range', calls[0][2])
        with self.assertRaises(ValueError):
            self.public(root, PublicResponse(payload))
        self.assertEqual((root / 'tiny.gguf').read_bytes(), payload)

    def test_public_transfer_refuses_wrong_hash_framing_redirect_and_cancellation(self):
        payload = b'exact public Q6 bytes'
        variants = [
            PublicResponse(b'X' + payload[1:]),
            PublicResponse(payload[:-1]),
            PublicResponse(payload + b'x'),
            PublicResponse(payload, status=206),
            PublicResponse(payload, headers=[('Content-Length', str(len(payload))),
                                            ('Content-Length', str(len(payload)))]),
            PublicResponse(payload, headers=[('Content-Encoding', 'gzip')]),
            PublicResponse(payload, url='http://huggingface.co/fixed'),
            PublicResponse(payload, url='https://foreign.invalid/signed?SECRET=never_print'),
        ]
        for response in variants:
            with self.subTest(status=response.status, url=response.url.split('?')[0]):
                root = self.root()
                with self.assertRaises((ValueError, RuntimeError)) as error:
                    self.public(root, response)
                self.assertNotIn('SECRET', str(error.exception))
                self.assertFalse((root / 'tiny.gguf').exists())
        root = self.root()
        with self.assertRaises(InterruptedError):
            self.public(root, PublicResponse(payload), cancel=lambda: True)
        self.assertFalse((root / 'tiny.gguf').exists())

    def test_model_admission_binds_full_bytes_and_exact_metadata_separately(self):
        root = self.root()
        header = b'GGUF\x03\0\0\0' + b'exact metadata'
        payload = header + b'tensor data'
        target = root / 'tiny.gguf'
        target.write_bytes(payload)
        model = dict(q.MODEL, **row(payload))
        with patch.object(q, 'MODEL', model), patch.object(q, 'METADATA_BYTES', len(header)), \
                patch.object(q, 'METADATA_SHA256', row(header)['sha256']):
            observed = q.exact_model(target)
            self.assertTrue(observed['complete_file_verified'])
            target.write_bytes(payload[:-1] + b'X')
            with self.assertRaisesRegex(ValueError, 'Complete fixed Q6'):
                q.exact_model(target)
            target.write_bytes(b'X' + payload[1:])
            with self.assertRaisesRegex(ValueError, 'metadata changed'):
                q.exact_model(target, full=False)
            target.write_bytes(payload + b'X')
            with self.assertRaisesRegex(ValueError, 'size changed'):
                q.exact_model(target, full=False)

    def test_real_zip_roundtrip_includes_empty_binary_and_complete_inventory(self):
        files = [('native/server.exe', b'MZ\0\xffpayload-z'), ('notices/empty.txt', b'')]
        raw = make_zip(files)
        expected = {name: row(payload) for name, payload in files}
        values, observed = q.audit_archive(io.BytesIO(raw), expected)
        self.assertEqual(values, dict(files))
        self.assertEqual(observed, expected)
        broken = bytearray(raw)
        offset = raw.index(b'payload-z')
        broken[offset] ^= 1
        with self.assertRaises(zipfile.BadZipFile):
            q.audit_archive(io.BytesIO(broken), expected)

    def test_real_zip_alias_link_missing_extra_and_hash_refusals(self):
        for name in ('../escape', '/absolute', 'a\\b', 'a\0b', 'C:drive', 'nul.txt', 'a/../b', 'a.'):
            with self.subTest(name=repr(name)):
                raw = make_zip([(name, b'data')])
                with self.assertRaises(ValueError):
                    q.audit_archive(io.BytesIO(raw), {name: row(b'data')})
        duplicate = [('native/A.dll', b'A'), ('native/a.dll', b'a')]
        with self.assertRaises(ValueError):
            q.audit_archive(io.BytesIO(make_zip(duplicate)),
                            {name: row(raw) for name, raw in duplicate})
        with self.assertRaises(ValueError):
            q.audit_archive(io.BytesIO(make_zip([('link', b'data')], symlink='link')),
                            {'link': row(b'data')})
        files = [('native/server.exe', b'MZdata'), ('notices/license.txt', b'terms')]
        expected = {name: row(payload) for name, payload in files}
        for actual, wanted in ((files[:1], expected),
                               (files + [('extra', b'new')], expected),
                               (files, dict(expected, **{'native/server.exe': row(b'wrong!')}))):
            with self.assertRaises(ValueError):
                q.audit_archive(io.BytesIO(make_zip(actual)), wanted)

    def kit(self, root):
        files = {'native/llama-server.exe': b'MZfake native bytes',
                 'notices/RUNTIME-LICENSE.txt': b'exact runtime license',
                 'gemma4_core.py': b'raise AssertionError("inert historical source")\n'}
        nested = make_zip(list(files.items()))
        archive = dict(path=q.RUNTIME_ARCHIVE['path'], **row(nested))
        outer = {archive['path']: nested, 'outer-notice.txt': b'exact old kit notice'}
        kit_bytes = make_zip(list(outer.items()))
        kit = root / 'kit.zip'
        kit.write_bytes(kit_bytes)
        donor = dict(q.DONOR_ASSET, **row(kit_bytes))
        admitted = {'outer_files': {name: row(raw) for name, raw in outer.items()},
                    'runtime_files': {name: row(raw) for name, raw in files.items()}}
        return kit, donor, archive, admitted, files

    def test_full_donor_zip_extracts_only_after_every_member_is_verified(self):
        root = self.root()
        kit, donor, archive, admitted, files = self.kit(root)
        with patch.object(q, 'DONOR_ASSET', donor), patch.object(q, 'RUNTIME_ARCHIVE', archive):
            result = q.extract_runtime(kit, root / 'runtime', admitted)
        self.assertEqual(result['native_execution'], 'NOT_RUN')
        self.assertEqual(result['runtime_files'], admitted['runtime_files'])
        for name, raw in files.items():
            self.assertEqual((root / 'runtime' / name).read_bytes(), raw)
        self.assertEqual(q.tree_rows(root / 'runtime'), admitted['runtime_files'])

    def test_donor_tamper_and_existing_destination_never_overwrite(self):
        root = self.root()
        kit, donor, archive, admitted, files = self.kit(root)
        target = root / 'runtime'
        target.mkdir()
        (target / 'foreign').write_bytes(b'foreign untouched')
        with patch.object(q, 'DONOR_ASSET', donor), patch.object(q, 'RUNTIME_ARCHIVE', archive):
            with self.assertRaises(ValueError):
                q.extract_runtime(kit, target, admitted)
            self.assertEqual((target / 'foreign').read_bytes(), b'foreign untouched')
            kit.write_bytes(kit.read_bytes()[:-1] + b'X')
            with self.assertRaises(ValueError):
                q.extract_runtime(kit, root / 'new-runtime', admitted)
            self.assertFalse((root / 'new-runtime').exists())

    def fixture_manifest(self, files, model):
        admitted = {'runtime_files': {name: row(raw) for name, raw in files.items()},
                    'producer': {'commit': 'a' * 40, 'scope': 'synthetic binary source only'}}
        manifest = {
            'schema': 'resonance-translategemma-runtime-manifest/1',
            'application_commit': q.APPLICATION, 'application_tree': q.APPLICATION_TREE,
            'engine': q.ENGINE, 'protocol': q.PROTOCOL, 'revision': q.REVISION,
            'model': model, 'native': q.NATIVE, 'model_relative_path': model['file'],
            'runtime_relative_path': 'runtime', 'metadata_bytes': q.METADATA_BYTES,
            'metadata_sha256': q.METADATA_SHA256, 'template_sha256': q.TEMPLATE_SHA256,
            'runtime_files': admitted['runtime_files'],
            'binary_donor': {'release': q.DONOR_RELEASE, 'asset': q.DONOR_ASSET,
                'inventory_git_blob': q.INVENTORY_BLOB, 'runtime_archive': q.RUNTIME_ARCHIVE,
                'producer': admitted['producer']}}
        return admitted, manifest

    def test_manifest_current_model_runtime_and_original_donor_cannot_be_relabelled(self):
        admitted, manifest = self.fixture_manifest({'native/a.dll': b'x'}, q.MODEL)
        self.assertIs(q.validate_manifest(manifest, admitted), manifest)
        for field, value in (('application_commit', '0' * 40), ('model_relative_path', '../other'),
                             ('runtime_relative_path', 'other'), ('protocol', 'old-protocol'),
                             ('metadata_sha256', '0' * 64), ('runtime_files', {})):
            changed = copy.deepcopy(manifest)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                q.validate_manifest(changed, admitted)
        for key in ('asset', 'release', 'producer', 'runtime_archive'):
            changed = copy.deepcopy(manifest)
            changed['binary_donor'][key] = {}
            with self.subTest(donor=key), self.assertRaises(ValueError):
                q.validate_manifest(changed, admitted)

    def test_capacity_uses_actual_free_memory_and_complete_fixed_disk_allowance(self):
        root = self.root()
        need_memory = q.MODEL['bytes'] + 48 * 8 * 256 * 4096 * 2 * 2 + 2 * 1024**3
        need_disk = q.MODEL['bytes'] + 2 * 71707657 + q.DONOR_ASSET['bytes'] + 2 * 1024**3
        observed = {'total_memory_bytes': need_memory + 100, 'free_memory_bytes': need_memory}
        with patch.object(q, 'memory', side_effect=lambda: dict(observed)), \
                patch.object(q, 'shutil', SimpleNamespace(disk_usage=lambda path: SimpleNamespace(free=need_disk))):
            result = q.capacity(root, model_missing=True)
            self.assertEqual(result['required_free_memory_bytes'], need_memory)
            self.assertEqual(result['required_free_disk_bytes'], need_disk)
            self.assertEqual(result['peak_memory'], 'NOT_MEASURED')
            self.assertEqual(q.capacity(root, model_missing=False)['required_free_disk_bytes'],
                             need_disk - q.MODEL['bytes'])
            observed['free_memory_bytes'] -= 1
            with self.assertRaises(ValueError):
                q.capacity(root, model_missing=True)
        with patch.object(q, 'memory', return_value={'free_memory_bytes': need_memory}), \
                patch.object(q, 'shutil', SimpleNamespace(disk_usage=lambda path: SimpleNamespace(free=need_disk - 1))):
            with self.assertRaises(ValueError):
                q.capacity(root, model_missing=True)
        with self.assertRaises(ValueError):
            q.capacity(root, model_missing=1)

    def test_shared_deadline_credits_only_completed_wait_after_its_creation(self):
        report = {'cumulative_wait_seconds': 102}
        deadline = q.ServerWaitDeadline(1000, report)
        self.assertEqual(deadline - 100, 900)
        report['cumulative_wait_seconds'] = 153
        self.assertEqual(deadline - 151, 900)
        self.assertFalse(1051 < deadline)
        report['planned_wait_seconds'] = 500
        self.assertEqual(deadline - 151, 900)
        report['cumulative_wait_seconds'] = 152
        with self.assertRaises(ValueError):
            _ = deadline - 151
        for value in (-1, True, float('nan'), float('inf'), 3606):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                q.ServerWaitDeadline(1000, {'cumulative_wait_seconds': value})

    def private(self, root, *, tamper=False, wrong_release=False):
        payload = b'complete tiny private binary donor'
        donor = dict(q.DONOR_ASSET, bytes=len(payload), sha256=row(payload)['sha256'])
        selected = dict(id=donor['id'], name=donor['name'], size=donor['bytes'],
                        state='uploaded', digest='sha256:' + donor['sha256'])
        release = dict(id=q.DONOR_RELEASE['id'], draft=not wrong_release, published_at=None,
                       tag_name=q.DONOR_RELEASE['tag'],
                       target_commitish=q.DONOR_RELEASE['container_commit'],
                       assets=[selected, dict(selected, id=71), dict(selected, id=72)])
        state = SimpleNamespace(clock=100.0, connections=[], gets=[], hidden=[], report=None)
        self.private_state = state
        tester = self
        class Api:
            base = '/repos/' + q.REPOSITORY
            token = 'FIXTURE_TOKEN_NEVER_IN_EVIDENCE'
            def __init__(self, repository, token):
                tester.assertEqual(repository, q.REPOSITORY)
                tester.assertEqual(token, self.token)
            def get(self, path):
                state.gets.append(path)
                return copy.deepcopy(release if path == '/releases/' + str(release['id']) else selected)
            def hidden(self, path, binary=False):
                state.hidden.append((path, binary))
                if len(state.hidden) == 1:
                    state.clock += 102
                    state.report['cumulative_wait_seconds'] += 102
                elif '/assets/' in path and not binary:
                    state.clock += 51
                    state.report['cumulative_wait_seconds'] += 51
        class Connection:
            def __init__(self, host, timeout, context):
                tester.assertEqual(host, 'api.github.com')
                tester.assertGreater(timeout, 0)
                tester.assertLessEqual(timeout, 45)
                self.sent, self.closed = False, False
                state.connections.append(self)
            def request(self, method, path, headers):
                tester.assertEqual(method, 'GET')
                tester.assertEqual(path, Api.base + '/releases/assets/' + str(donor['id']))
                tester.assertEqual(headers['Authorization'], 'Bearer ' + Api.token)
            def getresponse(self):
                return self
            status = 200
            def getheader(self, name):
                return str(len(payload)) if name == 'Content-Length' else None
            def read(self, amount):
                if self.sent:
                    return b''
                self.sent = True
                state.clock += 100
                return (b'X' + payload[1:]) if tamper else payload
            def close(self):
                self.closed = True
        @contextmanager
        def waiting(publisher, observer, report, changed):
            state.report = report
            report['cumulative_wait_seconds'] = 0
            yield
        publisher = SimpleNamespace(GitHub=Api, draft_identity=stock.draft_identity,
            verify_asset=stock.verify_asset, DeliveryError=stock.DeliveryError)
        modules = {'reader': reader, 'publisher': publisher, 'observer': object(),
                   'waiting': SimpleNamespace(rate_waiting_publisher=waiting,
                                              MAX_CUMULATIVE_WAIT_SECONDS=3605)}
        def module(root, relative, expected, name):
            return modules[name.removeprefix('_tg_private_')]
        clock = SimpleNamespace(monotonic=lambda: state.clock)
        destination = root / 'inputs'
        destination.mkdir()
        observation = root / 'private-observation.json'
        with patch.object(q, 'DONOR_ASSET', donor), patch.object(q, 'loaded', side_effect=module), \
                patch.object(q, 'time', clock), patch.object(reader, 'time', clock), \
                patch.object(reader, 'http', SimpleNamespace(client=SimpleNamespace(HTTPSConnection=Connection))), \
                patch.dict(os.environ, {'GH_TOKEN': Api.token}, clear=False):
            try:
                result = q.private_donor(ROOT, destination, observation)
            finally:
                self.assertNotIn('GH_TOKEN', os.environ)
        return result, payload, observation, state

    def test_real_private_guard_download_closes_connections_and_preserves_authority(self):
        root = self.root()
        result, payload, observation, state = self.private(root)
        self.assertEqual(result.read_bytes(), payload)
        report = json.loads(observation.read_text('ascii'))
        self.assertEqual(report['status'], 'PASS_EXACT_BINARY_DONOR')
        self.assertTrue(report['publisher_class_restored'])
        self.assertEqual(report['source_before'], report['source_after'])
        self.assertEqual(report['cumulative_wait_seconds'], 153)
        self.assertTrue(all(connection.closed for connection in state.connections))
        self.assertEqual(len(state.connections), 1)
        self.assertIn(('/releases/assets/' + str(q.DONOR_ASSET['id']), True), state.hidden)
        self.assertNotIn('FIXTURE_TOKEN', observation.read_text('ascii'))
        self.assertEqual(report['release']['asset_count'], 3)

    def test_private_wrong_draft_or_hash_refuses_and_preserves_complete_failure(self):
        for options in ({'wrong_release': True}, {'tamper': True}):
            with self.subTest(options=options):
                root = self.root()
                with self.assertRaises((ValueError, stock.DeliveryError)):
                    self.private(root, **options)
                report = json.loads((root / 'private-observation.json').read_text('ascii'))
                self.assertEqual(report['status'], 'FAIL')
                self.assertTrue(report['publisher_class_restored'])
                self.assertEqual(report['source_before'], report['source_after'])
                self.assertFalse((root / 'inputs' / q.DONOR_ASSET['name']).exists())
                self.assertFalse(any(path.suffix == '.partial' for path in (root / 'inputs').iterdir()))
                self.assertTrue(all(connection.closed for connection in self.private_state.connections))
                if options.get('wrong_release'):
                    self.assertEqual(self.private_state.connections, [])

    @contextmanager
    def held_fixture(self, root, *, unlocked=False):
        inputs, evidence = root / 'inputs', root / 'evidence'
        inputs.mkdir()
        evidence.mkdir()
        runtime = inputs / 'runtime'
        runtime.mkdir()
        files = {'native/llama-server.exe': b'MZexact held fake file',
                 'notices/license.txt': b'notice'}
        for name, raw in files.items():
            path = runtime / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        header = b'GGUF\x03\0\0\0' + b'fixed metadata'
        payload = header + b'tiny tensor bytes'
        model = dict(q.MODEL, file='tiny.gguf', **row(payload))
        (inputs / model['file']).write_bytes(payload)
        with patch.object(q, 'MODEL', model), patch.object(q, 'METADATA_BYTES', len(header)), \
                patch.object(q, 'METADATA_SHA256', row(header)['sha256']):
            admitted, manifest = self.fixture_manifest(files, model)
            q.save_new(inputs / 'runtime-manifest.json', manifest)
            with patch.object(q, 'inventory', return_value=admitted), \
                    patch.object(q, 'capacity', return_value={'status': 'PASS', 'scope': 'synthetic capacity'}):
                if unlocked:
                    with patch.object(worker, 'held_reader', side_effect=lambda path: Path(path).open('rb')):
                        yield inputs, evidence, model
                else:
                    yield inputs, evidence, model

    def test_original_held_readers_cover_full_lifetime_then_close_with_exact_after_hashes(self):
        root = self.root()
        with self.held_fixture(root) as (inputs, evidence, model):
            with q.held_runtime(ROOT, inputs, worker, evidence) as admission:
                self.assertEqual(admission['model'], model)
                self.assertEqual(admission['admitted_file_count'], 4)
                self.assertEqual(admission['runtime']['context_tokens'], 4096)
                self.assertEqual(admission['metadata']['metadata_sha256'], q.METADATA_SHA256)
                if os.name == 'nt':
                    with self.assertRaises(OSError):
                        (inputs / model['file']).open('wb')
                self.assertFalse((evidence / 'held-inputs.json').exists())
            report = json.loads((evidence / 'held-inputs.json').read_text('utf-8'))
            self.assertEqual(report['status'], 'PASS')
            self.assertEqual(report['before'], report['after'])
            self.assertEqual(report['post_native_hashing'], 'PASS')
            self.assertTrue(report['all_input_read_handles_closed'])
            with (inputs / model['file']).open('ab') as stream:
                stream.write(b'after closed')

    def test_after_native_mutation_and_original_exception_are_not_masked(self):
        root = self.root()
        with self.held_fixture(root, unlocked=True) as (inputs, evidence, model):
            with self.assertRaisesRegex(RuntimeError, 'original failure'):
                with q.held_runtime(ROOT, inputs, worker, evidence):
                    target = inputs / 'runtime/notices/license.txt'
                    target.write_bytes(b'changed notice')
                    raise RuntimeError('original failure')
            report = json.loads((evidence / 'held-inputs.json').read_text('utf-8'))
            self.assertEqual(report['status'], 'FAIL')
            self.assertEqual(report['error_type'], 'RuntimeError')
            self.assertEqual(report['post_native_error_type'], 'ValueError')
            self.assertTrue(report['all_input_read_handles_closed'])

    def test_changed_manifest_or_extra_runtime_file_prevents_body_entry(self):
        for mode in ('manifest', 'extra'):
            with self.subTest(mode=mode):
                root = self.root()
                with self.held_fixture(root) as (inputs, evidence, model):
                    if mode == 'manifest':
                        path = inputs / 'runtime-manifest.json'
                        value = json.loads(path.read_text('utf-8'))
                        value['model']['sha256'] = '0' * 64
                        path.write_bytes(q.encoded(value))
                    else:
                        (inputs / 'runtime/foreign').write_bytes(b'not admitted')
                    entered = False
                    with self.assertRaises(ValueError):
                        with q.held_runtime(ROOT, inputs, worker, evidence):
                            entered = True
                    self.assertFalse(entered)


if __name__ == '__main__':
    unittest.main(verbosity=2)

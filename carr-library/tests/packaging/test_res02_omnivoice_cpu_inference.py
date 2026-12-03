"""Portable authenticated-artifact and held-family contracts.

All API responses, PE bytes and native calls in this module are explicit
synthetic fixtures. Real ZIP, CRC/hash, receipt, file-owner and command-evidence
code runs unchanged; these cases never qualify a real DLL/model or network.
"""
from __future__ import annotations
from contextlib import ExitStack
import copy
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import qualify_res02_omnivoice_cpu_inference as probe
from res02_omnivoice_cpu_abi import expected_layout


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


producer_tests = load('_res02_actual_producer_fixture',
                      ROOT / 'tests/packaging/test_res02_omnivoice_cpu_producer.py')
setup = load('_res02_actual_model_file_helpers', ROOT / 'packaging/setup_local_model.py')


def original_run():
    return dict(id=47179611532, run_attempt=1,
                head_sha='681cb9cbe8cd6f577a69ed70f2888e07efa15835',
                head_branch='verification/res02-omnivoice-cpu-affinity-20261203',
                event='push', path='.github/workflows/res02-omnivoice-cpu-source.yml',
                status='completed', conclusion='success',
                repository={'full_name': 'Oleksii-debug/AudioTacticalFPS'},
                head_repository={'full_name': 'Oleksii-debug/AudioTacticalFPS'})


def original_artifact(raw=None):
    # Literal observed API identity; only transfer-unit cases substitute inert bytes.
    size, digest = (4097064, '63af43977b59b9ba9fec1d96975a1902739359fe38700073b599f0d169907001')
    if raw is not None:
        size, digest = len(raw), sha256(raw).hexdigest()
    return dict(id=15762049416, name='res02-omnivoice-cpu-observations-'
                '681cb9cbe8cd6f577a69ed70f2888e07efa15835',
                expired=False, size_in_bytes=size, digest='sha256:' + digest,
                workflow_run={key: original_run()[key] for key in ('id', 'head_sha', 'head_branch')})


class Reply(io.BytesIO):
    status = 200
    def __init__(self, raw, url):
        super().__init__(raw)
        self.headers, self.url = {}, url
    def geturl(self):
        return self.url


class TempCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)


class SourceAndSelectionTests(TempCase):
    def test_qualified_producer_default_and_consumer_tuple_are_strict(self):
        self.assertEqual(probe.producer.product_binding(), (
            '4fb660975d74a13e4d20b484bfb60d2715fb83b4',
            'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c',
            'c0bbd74f553e238af8c39d2030144f75dd8e7620'))
        self.assertEqual(probe.producer.product_binding(probe.CONSUMER), probe.CONSUMER)
        for value in (list(probe.CONSUMER), (), probe.CONSUMER[:2],
                      (*probe.CONSUMER, 'a' * 40), (1, 'a' * 40, 'b' * 40),
                      ('A' * 40, 'a' * 40, 'b' * 40), ('a' * 39, 'b' * 40, 'c' * 40)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                probe.producer.product_binding(value)

    def test_plan_is_inert_and_does_not_select_an_executable_from_a_receipt(self):
        with patch.object(probe, 'binding', side_effect=AssertionError('source admission')):
            with patch.object(probe, 'ArtifactClient', side_effect=AssertionError('API access')):
                with patch.object(sys, 'stdout', io.StringIO()) as output:
                    self.assertEqual(probe.main(['plan']), 0)
        value = json.loads(output.getvalue())
        self.assertEqual(value['status'], 'PLAN_ONLY')
        self.assertEqual(value['producer_attempt'], 1)
        self.assertEqual(value['native_inference'], 'NOT_RUN')
        self.assertEqual(value['product_runtime_admission'], 'NOT_GRANTED')

    def test_missing_explicit_selection_refuses_before_source_or_filesystem(self):
        for selected in (False, None, 1, 'yes'):
            with self.subTest(selected=selected):
                with patch.object(probe, 'binding') as admitted:
                    with self.assertRaisesRegex(ValueError, 'Explicit personal'):
                        probe.qualify(SimpleNamespace(accept_personal_noncommercial_public=selected))
                admitted.assert_not_called()

        # Reach the real model budget before the first filesystem side effect.
        # The original 5400-second caller failed here against its fixed 3600 cap.
        class FirstDirectory(RuntimeError):
            pass
        boundary = FirstDirectory('Reached first directory after actual budget admission.')
        source = SimpleNamespace(product=self.root / 'product', control=self.root / 'control')
        args = SimpleNamespace(accept_personal_noncommercial_public=True,
            product=source.product, control_commit='a' * 40,
            work=self.root / 'work', output=self.root / 'output')
        with patch.object(probe.sys, 'platform', 'win32'), patch.object(
                probe.sys, 'version_info', (3, 11, 18)), patch.object(
                probe.sys, 'maxsize', 2**63 - 1), patch.object(
                probe, 'binding', return_value=source), patch.object(
                probe.models, '_budget', wraps=probe.models._budget) as budget, patch.object(
                probe.producer, 'new_directory', side_effect=boundary) as directory:
            with self.assertRaises(FirstDirectory) as caught:
                probe.qualify(args)
        self.assertIs(caught.exception, boundary)
        self.assertEqual(budget.call_count, 1)
        self.assertEqual(budget.call_args.args[0], 3600)
        directory.assert_called_once_with(args.work, (source.product, source.control))
        self.assertFalse(args.work.exists() or args.output.exists())

    def test_run_must_be_the_literal_successful_original_attempt(self):
        self.assertEqual(probe.validate_run(original_run())['status'], 'completed')
        for key, value in (('head_sha', '0' * 40), ('run_attempt', 2),
                           ('status', 'in_progress'), ('conclusion', 'failure'),
                           ('event', 'pull_request'), ('path', 'other.yml'),
                           ('head_branch', 'other'), ('id', 718),
                           ('repository', {'full_name': 'unrelated/repo'}),
                           ('head_repository', {'full_name': 'fork/repo'})):
            changed = original_run()
            changed[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_run(changed)

    def test_artifact_must_have_authenticated_finite_digest_and_origin(self):
        self.assertEqual(probe.validate_artifact(original_artifact())['id'], 15762049416)
        for key, value in (('id', True), ('id', 718), ('expired', True), ('size_in_bytes', 0),
                           ('size_in_bytes', 4097065), ('digest', 'sha256:' + '0' * 64),
                           ('size_in_bytes', probe.MAX_ZIP + 1),
                           ('digest', 'sha256:' + 'A' * 64), ('digest', None),
                           ('name', 'arbitrary local receipt'),
                           ('workflow_run', dict(id=999, head_sha=probe.PRODUCER_HEAD,
                                                 head_branch=probe.PRODUCER_BRANCH))):
            changed = original_artifact()
            changed[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                probe.validate_artifact(changed)


class ApiTests(TempCase):
    def test_token_goes_only_to_github_and_is_not_forwarded_to_blob(self):
        signed = 'https://owned.blob.core.windows.net/artifacts/original.zip?sig=synthetic'
        calls = []
        def open_response(request, timeout):
            calls.append(request)
            if len(calls) == 1:
                raise urllib.error.HTTPError(request.full_url, 302, 'Found',
                                             {'Location': signed}, io.BytesIO())
            return Reply(b'zip', signed)
        client = probe.ArtifactClient('explicit-synthetic-token', float('inf'),
                                      SimpleNamespace(open=open_response))
        with client.response('/actions/artifacts/718/zip', archive=True) as reply:
            self.assertEqual(reply.read(), b'zip')
        self.assertEqual(calls[0].get_header('Authorization'), 'Bearer explicit-synthetic-token')
        self.assertTrue(calls[0].full_url.startswith('https://api.github.com/repos/'
                                                   'Oleksii-debug/AudioTacticalFPS/'))
        self.assertIsNone(calls[1].get_header('Authorization'))
        self.assertEqual(calls[1].full_url, signed)

    def test_hostile_or_authenticated_nonarchive_redirect_never_receives_token(self):
        for archive, target in ((True, 'https://attacker.invalid/a'),
                                (True, 'https://evil.blob.core.windows.net.attacker.invalid/a'),
                                (True, 'http://x.blob.core.windows.net/a'),
                                (True, 'https://user@x.blob.core.windows.net/a'),
                                (False, 'https://x.blob.core.windows.net/a')):
            calls = []
            def opening(request, timeout):
                calls.append(request)
                raise urllib.error.HTTPError(request.full_url, 302, 'Found',
                                             {'Location': target}, io.BytesIO())
            client = probe.ArtifactClient('synthetic', float('inf'), SimpleNamespace(open=opening))
            with self.subTest(target=target, archive=archive):
                with self.assertRaises((ValueError, RuntimeError)):
                    client.response('/actions/artifacts/718/zip', archive=archive)
            self.assertEqual(len(calls), 1)

    def test_actual_zip_transfer_checks_complete_hash_and_exact_length(self):
        raw = b'actual bounded synthetic transfer'
        row = original_artifact(raw)
        for index, changed in enumerate((None, 'digest', 'short', 'long')):
            received = raw[:-1] if changed == 'short' else raw + b'x' if changed == 'long' else raw
            selected = dict(row)
            if changed == 'digest':
                selected['digest'] = 'sha256:' + '0' * 64
            client = probe.ArtifactClient('synthetic', float('inf'))
            with patch.object(client, 'response', return_value=Reply(received, 'unused')):
                if changed is None:
                    value = client.download(selected, self.root / str(index))
                    self.assertEqual(value['sha256'], sha256(raw).hexdigest())
                else:
                    with self.assertRaises(ValueError):
                        client.download(selected, self.root / str(index))

    def test_duplicate_missing_or_incomplete_artifact_list_refuses_before_download(self):
        for index, (rows, total) in enumerate((([], 0), ([original_artifact(), original_artifact()], 2),
                                              ([original_artifact()], 101))):
            destination = self.root / str(index)
            destination.mkdir()
            class Client:
                def json(self, path):
                    if '/artifacts?' in path:
                        return dict(artifacts=rows, total_count=total)
                    return original_run()
                download = Mock(side_effect=AssertionError('must not download'))
            with self.subTest(total=total):
                with self.assertRaises(ValueError):
                    probe.acquire_artifact(Client(), destination)
            Client.download.assert_not_called()

    def test_changed_metadata_or_rerun_refuses_original_receipt(self):
        for change in ('metadata', 'rerun'):
            directory = self.root / change
            directory.mkdir()
            state = {'runs': 0}
            class Client:
                def json(self, path):
                    if '/artifacts?' in path:
                        return dict(artifacts=[original_artifact()], total_count=1)
                    if path == '/actions/artifacts/15762049416':
                        row = original_artifact()
                        if change == 'metadata':
                            row['digest'] = 'sha256:' + '0' * 64
                        return row
                    row = original_run()
                    if path == '/actions/runs/47179611532':
                        state['runs'] += 1
                        if change == 'rerun' and state['runs'] == 2:
                            row['run_attempt'] = 2
                    return row
                def download(self, artifact, path):
                    path.write_bytes(b'synthetic archive')
                    return dict(bytes=17, sha256='a' * 64)
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe.acquire_artifact(Client(), directory)


class ZipTests(TempCase):
    def setUp(self):
        super().setUp()
        self.admitted = SimpleNamespace(setup=setup)

    def archive(self, entries):
        path = self.root / ('archive-' + str(len(list(self.root.iterdir()))) + '.zip')
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as output:
            for name, data in entries:
                if isinstance(name, str):
                    # Bypass ZipInfo's host separator/NUL normalization in
                    # this deliberately hostile fixture. The actual writer
                    # emits this raw spelling in both ZIP name records.
                    member = zipfile.ZipInfo('raw-fixture-entry')
                    member.filename = member.orig_filename = name
                else:
                    member = name
                output.writestr(member, data)
        return path, probe.file_row(path, probe.MAX_ZIP)

    def expected(self):
        return [(probe.PREFIX + name, ('synthetic ' + name).encode('ascii'))
                for name in probe.SELECTED]

    def test_fixed_members_are_extracted_and_every_crc_is_read_without_archived_exe(self):
        path, row = self.archive(self.expected() + [
            (probe.PREFIX + 'build-a/abi-layout.exe', b'never execute this archived fixture'),
            ('omnivoice-cpu-controller-evidence/controller.json', b'{"fixture":true}')])
        destination = self.root / 'selected'
        receipt = probe.extract_artifact(path, destination, row, admitted=self.admitted)
        self.assertEqual(set(receipt['selected']), set(probe.SELECTED))
        self.assertEqual(len(receipt['members']), len(probe.SELECTED) + 2)
        self.assertTrue(all(x['crc_verified'] for x in receipt['members'].values()))
        self.assertFalse((destination / 'build-a/abi-layout.exe').exists())
        self.assertFalse(receipt['extracted_layout_executable'])
        self.assertEqual(receipt['archive_use'], dict(status='VERIFIED',
            before={'original-zip': row}, after={'original-zip': row}))

    def test_flat_or_missing_member_layout_is_not_guessed(self):
        for index, entries in enumerate((
                [(name, b'synthetic') for name in probe.SELECTED],
                self.expected()[:-1])):
            path, row = self.archive(entries)
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'inventory is missing'):
                probe.extract_artifact(path, self.root / ('selected-' + str(index)), row, admitted=self.admitted)

    def test_unsafe_names_links_and_case_collisions_fail_closed(self):
        linked = zipfile.ZipInfo('link')
        linked.create_system = 3
        linked.external_attr = (stat.S_IFLNK | 0o777) << 16
        variants = [
            [('../escape', b'bad')], [('/absolute', b'bad')], [('a\\b', b'bad')],
            [('CON.txt', b'bad')], [('bad\0name', b'bad')], [(linked, b'../outside')],
            [(probe.PREFIX + 'QUALIFICATION.JSON', b'case collision')]]
        for index, extra in enumerate(variants):
            path, row = self.archive(self.expected() + extra)
            if isinstance(extra[0][0], str):
                with zipfile.ZipFile(path) as original:
                    self.assertIn(extra[0][0], [item.orig_filename for item in original.infolist()])
                self.assertEqual(path.read_bytes().count(extra[0][0].encode('utf-8')), 2)
            with self.subTest(index=index), self.assertRaises(ValueError):
                probe.extract_artifact(path, self.root / ('selected-' + str(index)), row, admitted=self.admitted)
        self.assertFalse((self.root / 'escape').exists())

    def test_authenticated_archive_hash_and_original_crc_are_both_mandatory(self):
        path, row = self.archive(self.expected())
        wrong = dict(row, sha256='0' * 64)
        with self.assertRaisesRegex(ValueError, 'pinned upstream bytes'):
            probe.extract_artifact(path, self.root / 'wrong-digest', wrong, admitted=self.admitted)
        raw = path.read_bytes()
        payload = b'synthetic qualification.json'
        self.assertIn(payload, raw)
        changed = raw.replace(payload, b'Synthetic qualification.json', 1)
        path.write_bytes(changed)
        with self.assertRaises(zipfile.BadZipFile):
            probe.extract_artifact(path, self.root / 'wrong-crc', probe.file_row(path, probe.MAX_ZIP),
                                   admitted=self.admitted)


    def test_original_snapshot_survives_the_hash_to_zip_open_boundary(self):
        # This is an actual same-length replacement/overwrite attempt at the
        # former reopen gap. Windows refuses the writer while POSIX may admit
        # it; neither route may return authenticated extraction evidence.
        for index, mode in enumerate(('replace', 'overwrite')):
            path, row = self.archive(self.expected())
            replacement, replacement_row = self.archive([
                (name, data.replace(b'synthetic', b'Synthetic', 1))
                for name, data in self.expected()])
            self.assertEqual(row['bytes'], replacement_row['bytes'])
            self.assertNotEqual(row['sha256'], replacement_row['sha256'])
            actual_zip = zipfile.ZipFile
            observed = []
            def at_zip_open(stream):
                self.assertTrue(hasattr(stream, 'fileno'))
                self.assertFalse(stream.closed)
                self.assertEqual(stream.tell(), 0)
                observed.append(stream)
                if mode == 'replace':
                    os.replace(replacement, path)
                else:
                    path.write_bytes(replacement.read_bytes())
                return actual_zip(stream)
            downstream = Mock(side_effect=AssertionError('must not admit changed archive'))
            with self.subTest(mode=mode), patch.object(probe.zipfile, 'ZipFile', side_effect=at_zip_open):
                with self.assertRaises((OSError, ValueError, RuntimeError)):
                    probe.extract_artifact(path, self.root / ('changed-' + str(index)), row,
                                           admitted=self.admitted)
                    downstream()
            downstream.assert_not_called()
            self.assertEqual(len(observed), 1)
            self.assertTrue(observed[0].closed)

    def test_archive_error_stays_primary_when_post_authentication_also_fails(self):
        path, row = self.archive(self.expected())
        failure = zipfile.BadZipFile('original archive parse failure')
        calls, streams = [], []
        actual_hold = setup._hold
        def hold(held, selected, expected, check):
            calls.append(selected)
            if len(calls) == 2:
                raise OSError('post-authentication failure')
            stream = actual_hold(held, selected, expected, check)
            streams.append(stream)
            return stream
        admitted = SimpleNamespace(setup=SimpleNamespace(_hold=hold))
        with patch.object(probe.zipfile, 'ZipFile', side_effect=failure):
            with self.assertRaises(zipfile.BadZipFile) as caught:
                probe.extract_artifact(path, self.root / 'invalid', row, admitted=admitted)
        self.assertIs(caught.exception, failure)
        self.assertIn('post-authentication failure', '\n'.join(failure.__notes__))
        self.assertEqual(calls, [path, path])
        self.assertTrue(streams and all(stream.closed for stream in streams))


class ProducerReceiptTests(TempCase):
    def fixture(self):
        directory = self.root / 'producer'
        directory.mkdir()
        lock = probe.producer.read_json(probe.producer.LOCK_PATH)
        def source(commit, tree):
            return dict(commit=commit, tree=tree, files={'synthetic': 'a' * 40}, bytes=1)
        qualification = dict(schema=1, kind='res02-omnivoice-third-party-cpu-producer',
            status='THIRD_PARTY_BUILD_AND_NATIVE_ABI_PASS', binary_reproducibility='MATCH',
            application_build_install='NOT_RUN', model_inference='NOT_RUN',
            product_profile_admission='NOT_RUN', listening='NOT_RUN',
            source=dict(control=source(probe.PRODUCER_HEAD, probe.PRODUCER_TREE),
                        product=source(*probe.PRODUCER_PRODUCT[:2])),
            source_lock=lock, source_lock_sha256=probe.producer.digest(probe.producer.LOCK_PATH),
            upstream=source(lock['upstream']['commit'], lock['upstream']['tree']),
            ggml=source(lock['ggml']['commit'], lock['ggml']['tree']), builds=[])
        definition = probe.affinity.definition()
        qualification['derivative'] = definition
        original = qualification['upstream']
        original['files'][definition['changed_path']] = definition['original_git_blob']
        original['bytes'] += definition['original']['bytes']
        for name in ('build-a', 'build-b'):
            package = directory / name
            package.mkdir()
            (package / 'libomnivoice.dll').write_bytes(producer_tests.pe_image())
            image = probe.inspect_file(package / 'libomnivoice.dll', exports=True)
            layout = expected_layout()
            native = dict(pid=123, result='NATIVE_ABI_PASS', runtime=image, layout=layout,
                          version=lock['upstream']['version'], model_inference='NOT_RUN')
            row = dict(name=name, source=qualification['upstream'], ggml=qualification['ggml'],
                       artifact=probe.file_row(package / 'libomnivoice.dll', probe.MAX_DLL),
                       image=image, native=native)
            files = dict(original['files'])
            files[definition['changed_path']] = definition['derived_git_blob']
            derivative = dict(kind=definition['kind'], variant=definition['variant'],
                upstream_commit=definition['upstream_commit'], upstream_tree=definition['upstream_tree'],
                definition=definition, files=files,
                bytes=original['bytes'] + definition['derived']['bytes'] - definition['original']['bytes'])
            count = dict(schema=1, kind='omnivoice-native-configured-cpu-count',
                status='AFFINITY_CONTRACT_PASS', runtime=row['artifact'], runtime_after=row['artifact'],
                native_abi=dict(native, pid=456), original_process_mask=3, restored_process_mask=3,
                observations=[dict(process_mask=mask, permitted_cpu_count=mask.bit_count(),
                    logical_processors=8, configured_ggml_threads=threads,
                    expected_affinity_threads=threads, initialization_return='NULL',
                    expected_missing_model_error='pipeline_tts_load failed: absent-affinity-observer-model.gguf',
                    messages=[dict(level=0, text=f'[Load] LM backend: CPU (CPU threads: {threads})')])
                    for mask, threads in ((1, 1), (3, 2))],
                model_input='ABSENT', model_inference='NOT_RUN', active_worker_thread_count='NOT_OBSERVED',
                application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED')
            row.update(derivative=derivative, native_affinity=count)
            for filename in ('backend-original.h', 'backend-affinity.h', 'backend-affinity.patch'):
                (package / filename).write_bytes((probe.affinity.DATA / filename).read_bytes())
            probe.producer.write_json(package / 'source-derivative.json', derivative)
            probe.producer.write_json(package / 'native-affinity.json', count)
            qualification['builds'].append(row)
            for file, value in (('pe-observation.json', image), ('abi-layout.json', layout),
                                ('native-abi.json', native)):
                probe.producer.write_json(package / file, value)
            probe.producer.write_json(directory / (name + '-receipt.json'), row)
        probe.producer.write_json(directory / 'qualification.json', qualification)
        # These PE bytes are inert fixtures, never a claimed publisher artifact.
        row = qualification['builds'][0]['artifact']
        self.enterContext(patch.object(probe, 'OBSERVED_DLL', (row['bytes'], row['sha256'])))
        return directory, qualification

    def test_original_two_builds_are_bound_to_actual_pe_bytes(self):
        directory, _ = self.fixture()
        value = probe.validate_producer(directory)
        self.assertEqual(value['selected_build'], 'build-a')
        self.assertEqual(value['builds']['build-a']['artifact'], value['builds']['build-b']['artifact'])
        self.assertTrue(value['qualification_only'])
        self.assertFalse(value['product_runtime_admission'])
        for row in value['builds'].values():
            counts = row['native_affinity']['observations']
            self.assertEqual([(item['process_mask'], item['configured_ggml_threads'])
                              for item in counts], [(1, 1), (3, 2)])
            self.assertEqual(row['derivative']['definition'], probe.affinity.definition())
        identity = probe.OBSERVED_DLL
        for changed in ((identity[0] + 1, identity[1]), (identity[0], '0' * 64)):
            with self.subTest(identity=changed), patch.object(probe, 'OBSERVED_DLL', changed):
                with self.assertRaisesRegex(ValueError, 'observed qualified runtime identity'):
                    probe.validate_producer(directory)

    def test_changed_second_dll_cannot_reuse_first_build_observation(self):
        directory, _ = self.fixture()
        path = directory / 'build-b/libomnivoice.dll'
        path.write_bytes(path.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'original DLL bytes'):
            probe.validate_producer(directory)

    def test_wrong_original_source_or_native_layout_cannot_be_relabelled(self):
        directory, value = self.fixture()
        path = directory / 'qualification.json'
        original = path.read_bytes()
        value['source']['product']['commit'] = '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1'
        path.write_text(json.dumps(value), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'source identity'):
            probe.validate_producer(directory)
        path.write_bytes(original)
        layout = directory / 'build-a/abi-layout.json'
        old_layout = layout.read_bytes()
        layout.write_text('{"synthetic":"wrong layout"}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Compiled C ABI layout'):
            probe.validate_producer(directory)
        layout.write_bytes(old_layout)
        files = ('qualification.json', 'build-a-receipt.json',
                 'build-a/source-derivative.json', 'build-a/native-affinity.json')
        originals = {name: (directory / name).read_bytes() for name in files}
        pristine = json.loads(original)
        mutations = (
            lambda q, row, count: q['derivative'].update(variant='unqualified-derivative'),
            lambda q, row, count: row['source']['files'].update({'src/backend.h': '0' * 40}),
            lambda q, row, count: row['derivative']['files'].update(synthetic='0' * 40),
            lambda q, row, count: count.update(status='ORIGINAL_COUNT_OBSERVED'),
            lambda q, row, count: count.update(restored_process_mask=1),
            lambda q, row, count: count['observations'].pop(),
            lambda q, row, count: count['observations'][0].update(process_mask=2),
            lambda q, row, count: count['observations'][0].update(logical_processors=0),
            lambda q, row, count: count['observations'][0].update(configured_ggml_threads=2),
            lambda q, row, count: count['observations'][0].update(expected_affinity_threads=True),
            lambda q, row, count: count['observations'][0]['messages'][0].update(
                text='[Load] LM backend: CPU (CPU threads: 2)'),
            lambda q, row, count: count['native_abi'].update(version='unqualified native ABI'),
            lambda q, row, count: count.update(model_inference='PASS'),
            lambda q, row, count: count.update(runtime={'bytes': 1, 'sha256': '0' * 64}),
        )
        for index, change in enumerate(mutations):
            with self.subTest(derivative_or_count=index):
                changed = copy.deepcopy(pristine)
                row = changed['builds'][0]
                count = row['native_affinity']
                change(changed, row, count)
                payloads = (changed, row, row['derivative'], count)
                try:
                    for name, payload in zip(files, payloads):
                        (directory / name).write_text(json.dumps(payload), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        probe.validate_producer(directory)
                finally:
                    for name, payload in originals.items():
                        (directory / name).write_bytes(payload)
        count_path = directory / 'build-a/native-affinity.json'
        count_path.unlink()
        with self.assertRaises(FileNotFoundError):
            probe.validate_producer(directory)
        count_path.write_bytes(originals['build-a/native-affinity.json'])
        patch_path = directory / 'build-b/backend-affinity.patch'
        patch_path.write_bytes(patch_path.read_bytes() + b'not the qualified patch')
        with self.assertRaisesRegex(ValueError, 'patch bytes changed'):
            probe.validate_producer(directory)

    def test_duplicate_receipt_keys_are_not_silently_overwritten(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            probe.checked_json(b'{"status":"FAIL","status":"PASS"}')


class OwnedFamilyTests(TempCase):
    class Pending(RuntimeError):
        def __init__(self, owner):
            super().__init__('synthetic retained native family')
            self.cleanup_owner = owner

    def helpers(self, run, settle=lambda error: None):
        return run, settle, SimpleNamespace, self.Pending

    def test_actual_returned_failure_streams_are_retained_before_error_is_raised(self):
        run = Mock(return_value=SimpleNamespace(stdout=b'original stdout', stderr=b'original stderr',
                                                elapsed=1.5, returncode=7))
        with patch.dict(os.environ, {'GH_READ_TOKEN': 'must-not-reach-worker'}):
            with self.assertRaisesRegex(RuntimeError, 'status 7'):
                probe.owned_command([sys.executable, 'synthetic'], output=self.root, label='failure',
                    watch=(), seconds=600, check=lambda: False, helpers=self.helpers(run))
        self.assertTrue(run.call_args.kwargs['owned_tree'])
        self.assertTrue(run.call_args.kwargs['allow_failure'])
        self.assertNotIn('GH_READ_TOKEN', run.call_args.kwargs['env'])
        self.assertEqual((self.root / 'failure.stdout.log').read_bytes(), b'original stdout')
        self.assertEqual((self.root / 'failure.stderr.log').read_bytes(), b'original stderr')
        row = probe.producer.read_json(self.root / 'failure-command.json')
        self.assertEqual((row['status'], row['owned_family_cleanup']), ('FAIL', 'SETTLED'))
        self.assertEqual(row['exit_code'], 7)

    def test_native_exit_remains_primary_when_a_diagnostic_file_cannot_be_written(self):
        (self.root / 'failure.stdout.log').write_bytes(b'another owner')
        run = Mock(return_value=SimpleNamespace(stdout=b'original stdout', stderr=b'original stderr',
                                                elapsed=1.5, returncode=7))
        with self.assertRaisesRegex(RuntimeError, 'status 7') as caught:
            probe.owned_command([sys.executable, 'synthetic'], output=self.root, label='failure',
                watch=(), seconds=600, check=lambda: False, helpers=self.helpers(run))
        self.assertEqual((self.root / 'failure.stdout.log').read_bytes(), b'another owner')
        self.assertEqual((self.root / 'failure.stderr.log').read_bytes(), b'original stderr')
        self.assertIn('stdout evidence', '\n'.join(caught.exception.__notes__))

    def test_pending_deadline_keeps_all_real_input_readers_until_positive_settlement(self):
        path = self.root / 'held.bin'
        path.write_bytes(b'original owned input')
        expected = probe.file_row(path, 1024)
        streams, order, owner = [], [], SimpleNamespace(quiescent_event=Event())
        original_hold = setup._hold
        def hold(stack, selected, row, check):
            stream = original_hold(stack, selected, row, check)
            streams.append(stream)
            return stream
        admitted = SimpleNamespace(setup=SimpleNamespace(_hold=hold))
        failure = TimeoutError('original command deadline')
        pending = self.Pending(owner)
        pending.__cause__ = failure
        def settle(error):
            self.assertIs(error, pending)
            self.assertTrue(streams and all(not item.closed for item in streams))
            order.append('wait')
            if len(order) == 1:
                raise OSError('transient settlement observation')
            owner.quiescent_event.set()
        with self.assertRaises(TimeoutError) as caught:
            with probe.held_files(admitted, {'native': (path, expected)}, lambda: False) as record:
                probe.owned_command([sys.executable, 'synthetic'], output=self.root, label='pending',
                    watch=(), seconds=600, check=lambda: False,
                    helpers=self.helpers(Mock(side_effect=pending), settle))
        self.assertIs(caught.exception, failure)
        self.assertEqual(order, ['wait', 'wait'])
        self.assertTrue(all(item.closed for item in streams))
        self.assertEqual(record['status'], 'FAIL')
        row = probe.producer.read_json(self.root / 'pending-command.json')
        self.assertEqual(row['owned_family_cleanup'], 'SETTLED_AFTER_PENDING')
        self.assertEqual(row['status'], 'FAIL')
        self.assertIn('transient settlement', '\n'.join(failure.__notes__))

    def test_second_interrupt_during_event_probe_and_wait_cannot_release_readers(self):
        path = self.root / 'held.bin'
        path.write_bytes(b'original owned input')
        streams, state = [], dict(probes=0, waits=0, settles=0, done=False)
        original_hold = setup._hold
        def hold(stack, selected, row, check):
            stream = original_hold(stack, selected, row, check)
            streams.append(stream)
            return stream
        def require_held():
            self.assertTrue(streams and all(not item.closed for item in streams))
        class InterruptedEvent:
            def is_set(event):
                require_held()
                state['probes'] += 1
                if state['probes'] == 2:
                    raise KeyboardInterrupt('second interrupt during owner probe')
                return state['done']
            def wait(event, timeout):
                require_held()
                state['waits'] += 1
                raise SystemExit('second interrupt during fallback wait')
        owner = SimpleNamespace(quiescent_event=InterruptedEvent())
        failure = TimeoutError('first native deadline')
        pending = self.Pending(owner)
        pending.__cause__ = failure
        def settle(error):
            require_held()
            state['settles'] += 1
            if state['settles'] == 3:
                state['done'] = True
        with self.assertRaises(TimeoutError) as caught:
            with probe.held_files(SimpleNamespace(setup=SimpleNamespace(_hold=hold)),
                    {'native': (path, probe.file_row(path, 1024))}, lambda: False):
                probe.owned_command([sys.executable, 'synthetic'], output=self.root, label='interrupts',
                    watch=(), seconds=600, check=lambda: False,
                    helpers=self.helpers(Mock(side_effect=pending), settle))
        self.assertIs(caught.exception, failure)
        self.assertEqual((state['settles'], state['waits'], state['done']), (3, 1, True))
        self.assertTrue(all(item.closed for item in streams))
        notes = '\n'.join(failure.__notes__)
        self.assertIn('owner probe', notes)
        self.assertIn('fallback wait', notes)
        row = probe.producer.read_json(self.root / 'interrupts-command.json')
        self.assertEqual((row['status'], row['owned_family_cleanup']), ('FAIL', 'SETTLED_AFTER_PENDING'))

    def test_original_failure_survives_post_hash_and_close_failures(self):
        path = self.root / 'held.bin'
        path.write_bytes(b'original')
        row = probe.file_row(path, 1024)
        original = RuntimeError('original native failure')
        class Owner:
            def __enter__(self):
                return self
            def __exit__(self, *arguments):
                raise OSError('secondary close')
        calls = []
        def hold(stack, *arguments):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('secondary post-hash')
            return stack.enter_context(Owner())
        with self.assertRaises(RuntimeError) as caught:
            with probe.held_files(SimpleNamespace(setup=SimpleNamespace(_hold=hold)),
                    {'input': (path, row)}, lambda: False):
                raise original
        self.assertIs(caught.exception, original)
        self.assertIn('secondary post-hash', '\n'.join(original.__notes__))
        self.assertIn('secondary close', '\n'.join(original.__notes__))

    def test_generic_runner_error_cannot_be_reported_as_settled_or_pass(self):
        original = RuntimeError('source runner refused before result')
        with self.assertRaises(RuntimeError) as caught:
            probe.owned_command([sys.executable, 'synthetic'], output=self.root, label='refused',
                watch=(), seconds=600, check=lambda: False,
                helpers=self.helpers(Mock(side_effect=original)))
        self.assertIs(caught.exception, original)
        row = probe.producer.read_json(self.root / 'refused-command.json')
        self.assertEqual(row['status'], 'FAIL')
        self.assertEqual(row['owned_family_cleanup'], 'NOT_CONFIRMED')
        self.assertEqual(row['diagnostics'], 'NOT_RETURNED')


    def test_durable_phase_observation_follows_settlement_and_preserves_original_timeout(self):
        for mode in ('observed', 'reader-failed', 'record-exists'):
            with self.subTest(mode=mode):
                output = self.root / mode
                output.mkdir()
                original = TimeoutError('original unchanged600 second deadline')
                state, observed = dict(settled=False), {}
                phase_path = output / 'omnivoice-phase.log'
                def command(arguments, **kwargs):
                    self.assertEqual(kwargs['seconds'], 600)
                    self.assertEqual(kwargs['watch'], (output / 'unused.wav', phase_path))
                    with probe.phases.PhaseJournal(phase_path, clock=lambda: 1) as journal:
                        journal.record('worker', 'ENTER')
                        journal.record('model-initialization', 'ENTER')
                    state['settled'] = True
                    raise original
                real_observer = probe.phases.observe
                def observe(path):
                    self.assertTrue(state['settled'])
                    if mode == 'reader-failed':
                        raise OSError('secondary retained phase read failed')
                    return real_observer(path)
                if mode == 'record-exists':
                    (output / 'omnivoice-phase-observation.json').write_bytes(b'another owner')
                with patch.object(probe, 'file_owned_command', side_effect=command):
                    with patch.object(probe.phases, 'observe', side_effect=observe):
                        with self.assertRaises(TimeoutError) as caught:
                            probe.observed_inference([sys.executable, 'synthetic'],
                                output=output, target=output / 'unused.wav',
                                check=lambda: False, observation=observed)
                self.assertIs(caught.exception, original)
                if mode == 'observed':
                    self.assertEqual(observed['status'], 'INCOMPLETE')
                    self.assertFalse(observed['completed'])
                    self.assertIn('model-initialization', observed['entered_without_return'])
                    self.assertEqual(probe.producer.read_json(
                        output / 'omnivoice-phase-observation.json'), observed)
                else:
                    self.assertTrue(any('phase observation' in note for note in original.__notes__))
                if mode == 'record-exists':
                    self.assertEqual((output / 'omnivoice-phase-observation.json').read_bytes(),
                                     b'another owner')



class FileOwnedCommandTests(TempCase):
    """Actual child streams plus explicit fault boundaries; no engine or model."""
    def real_helpers(self, started=None, stopped=None):
        from carr_library.audio import capture_process
        from carr_library.audio.capture_types import AudioCleanupPending
        def start(arguments, **kwargs):
            process = capture_process.start_owned_process(arguments, **kwargs)
            # Register independent emergency cleanup before any test callback.
            # The shipped command must itself settle the actual family first.
            self.addCleanup(capture_process.stop_owned_process, process)
            if started is not None:
                started(process, kwargs)
            return process
        def stop(process):
            if stopped is not None:
                stopped(process)
            return capture_process.stop_owned_process(process)
        return start, stop, capture_process.wait_for_cleanup, AudioCleanupPending

    def test_real_timeout_retains_native_bytes_after_family_settlement(self):
        from carr_library.audio.capture_types import AudioError
        source = self.root / 'retained-model-fixture.bin'
        source.write_bytes(b'inert retained input')
        original_out = b'actual fixture stdout\n'
        original_err = b'[MaskGIT] Start: T=12 K=8 S=21\n[MaskGIT-Step] 1/8\n'
        handles, events = [], []
        def started(process, kwargs):
            handles.extend((kwargs['stdout'], kwargs['stderr']))
            self.assertNotIn('GH_READ_TOKEN', kwargs['env'])
            self.assertEqual(kwargs['env']['OMP_NUM_THREADS'], '1')
            events.append('acquired')
        with source.open('rb') as held:
            def stopped(process):
                self.assertFalse(held.closed)
                self.assertTrue(all(not stream.closed for stream in handles))
                events.append('settling')
            helpers = self.real_helpers(started, stopped)
            code = ("import os,time;os.write(1," + repr(original_out) +
                    ");os.write(2," + repr(original_err) + ");time.sleep(60)")
            with patch.dict(os.environ, {'GH_READ_TOKEN': 'must-not-reach-child'}):
                with patch.object(sys, 'stdout', io.StringIO()) as printed:
                    with self.assertRaisesRegex(AudioError, 'exceeded its time allowance'):
                        probe.file_owned_command([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code],
                            output=self.root, label='actual-timeout', watch=(),
                            seconds=2, check=lambda: False, helpers=helpers)
            self.assertFalse(held.closed)
        self.assertEqual(events, ['acquired', 'settling'])
        self.assertTrue(all(stream.closed for stream in handles))
        self.assertEqual((self.root / 'actual-timeout.stdout.log').read_bytes(), original_out)
        self.assertEqual((self.root / 'actual-timeout.stderr.log').read_bytes(), original_err)
        row = probe.producer.read_json(self.root / 'actual-timeout-command.json')
        self.assertEqual((row['status'], row['owned_family_cleanup']), ('FAIL', 'SETTLED'))
        self.assertEqual(row['timeout_seconds'], 2)
        self.assertEqual(row['error']['type'], 'AudioError')
        self.assertEqual(row['streams']['stderr']['text'], original_err.decode())
        frame = json.loads(printed.getvalue().split('OMNI_NATIVE_COMMAND_DIAGNOSTIC ', 1)[1])
        self.assertEqual(frame, row)
        self.assertEqual(frame['stdout']['sha256'], sha256(original_out).hexdigest())
        self.assertEqual(frame['stderr']['sha256'], sha256(original_err).hexdigest())

    def test_real_exit_preserves_exact_utf8_and_non_utf8_streams(self):
        import base64
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code):
                output = self.root / str(exit_code)
                output.mkdir()
                out, err = b'\xff\x00actual native bytes', 'Точний stderr\n'.encode('utf-8')
                code = ("import os;os.write(1," + repr(out) + ");os.write(2," +
                        repr(err) + ");raise SystemExit(" + str(exit_code) + ")")
                with patch.object(sys, 'stdout', io.StringIO()):
                    if exit_code:
                        with self.assertRaisesRegex(RuntimeError, 'status 7'):
                            probe.file_owned_command([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code],
                                output=output, label='actual-exit', watch=(), seconds=10,
                                check=lambda: False, helpers=self.real_helpers())
                    else:
                        result, _ = probe.file_owned_command(
                            [sys.executable, '-I', '-B', '-X', 'utf8', '-c', code],
                            output=output, label='actual-exit', watch=(), seconds=10,
                            check=lambda: False, helpers=self.real_helpers())
                        self.assertEqual((result.stdout, result.stderr, result.returncode), (out, err, 0))
                row = probe.producer.read_json(output / 'actual-exit-command.json')
                self.assertEqual(row['exit_code'], exit_code)
                self.assertEqual(row['owned_family_cleanup'], 'SETTLED')
                self.assertEqual(row['streams']['stdout']['content_status'], 'FULL_BASE64')
                self.assertEqual(base64.b64decode(row['streams']['stdout']['base64']), out)
                self.assertEqual(row['streams']['stderr']['text'].encode('utf-8'), err)

    def test_pending_acquisition_and_stop_keep_input_and_log_readers_owned(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        for boundary in ('acquisition', 'stop'):
            with self.subTest(boundary=boundary):
                output = self.root / boundary
                output.mkdir()
                source = output / 'input.bin'
                source.write_bytes(b'inert model')
                failure = TimeoutError('first native deadline remains primary')
                owner = SimpleNamespace(quiescent_event=Event())
                pending = AudioCleanupPending('explicit fixture retained family', cleanup_owner=owner)
                pending.__cause__ = failure
                handles, waits = [], []
                process = SimpleNamespace(pid=71, poll=lambda: None)
                def start(arguments, **kwargs):
                    handles.extend((kwargs['stdout'], kwargs['stderr']))
                    handles[1].write(b'original pending stderr')
                    handles[1].flush()
                    if boundary == 'acquisition':
                        raise pending
                    return process
                def check():
                    if handles:
                        raise failure
                    return False
                def stop(child):
                    self.assertIs(child, process)
                    raise pending
                with source.open('rb') as held:
                    def settle(error):
                        self.assertIs(error, pending)
                        self.assertFalse(held.closed)
                        self.assertTrue(all(not stream.closed for stream in handles))
                        waits.append('wait')
                        if len(waits) == 1:
                            raise KeyboardInterrupt('secondary wait interruption')
                        owner.quiescent_event.set()
                    with patch.object(sys, 'stdout', io.StringIO()):
                        with self.assertRaises(TimeoutError) as caught:
                            probe.file_owned_command([sys.executable, 'inert'],
                                output=output, label='pending-files', watch=(), seconds=600,
                                check=check, helpers=(start, stop, settle, AudioCleanupPending))
                    self.assertIs(caught.exception, failure)
                    self.assertFalse(held.closed)
                self.assertEqual(waits, ['wait', 'wait'])
                self.assertTrue(all(stream.closed for stream in handles))
                row = probe.producer.read_json(output / 'pending-files-command.json')
                self.assertEqual(row['owned_family_cleanup'], 'SETTLED_AFTER_PENDING')
                self.assertEqual(row['streams']['stderr']['text'], 'original pending stderr')
                self.assertIn('secondary wait interruption', '\n'.join(failure.__notes__))

    def test_first_failure_survives_independent_diagnostic_and_receipt_errors(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        for mode in ('stdout-read', 'receipt', 'receipt-success', 'print', 'close'):
            with self.subTest(mode=mode):
                output = self.root / mode
                output.mkdir()
                failure = TimeoutError('unchanged native timeout')
                receipt_error = OSError('secondary receipt write')
                state = dict(acquired=False, settled=False)
                handles = []
                process = SimpleNamespace(pid=73, poll=lambda: 0 if mode == 'receipt-success' else None)
                def start(arguments, **kwargs):
                    state['acquired'] = True
                    handles.extend((kwargs['stdout'], kwargs['stderr']))
                    for stream, raw in zip(handles, (b'original stdout', b'original stderr')):
                        stream.write(raw)
                        stream.flush()
                    return process
                def check():
                    if state['acquired'] and mode != 'receipt-success':
                        raise failure
                    return False
                def stop(child):
                    self.assertTrue(all(not stream.closed for stream in handles))
                    state['settled'] = True
                    return True
                real_observer = probe.producer.command_log_observation
                observed = []
                def observe(path):
                    self.assertTrue(state['settled'])
                    self.assertTrue(all(stream.closed for stream in handles))
                    observed.append(path.name)
                    if mode == 'stdout-read' and path.name.endswith('.stdout.log'):
                        raise OSError('secondary stdout read')
                    return real_observer(path)
                real_open = Path.open
                class CloseFault:
                    def __init__(self, stream):
                        self.stream = stream
                    def __getattr__(self, name):
                        return getattr(self.stream, name)
                    def close(self):
                        self.stream.close()
                        raise OSError('secondary original log close')
                def opened(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    if mode == 'close' and args and args[0] == 'xb' and path.name.endswith('.stdout.log'):
                        return CloseFault(stream)
                    return stream
                with ExitStack() as stack:
                    stack.enter_context(patch.object(Path, 'open', opened))
                    stack.enter_context(patch.object(probe.producer, 'command_log_observation', side_effect=observe))
                    printed = stack.enter_context(patch.object(sys, 'stdout', io.StringIO()))
                    if mode in ('receipt', 'receipt-success'):
                        stack.enter_context(patch.object(probe.producer, 'write_json',
                                                        side_effect=receipt_error))
                    if mode == 'print':
                        stack.enter_context(patch.object(probe, 'print',
                            side_effect=OSError('secondary primary print'), create=True))
                    with self.assertRaises(OSError if mode == 'receipt-success' else TimeoutError) as caught:
                        probe.file_owned_command([sys.executable, 'inert'],
                            output=output, label='first-error', watch=(), seconds=600,
                            check=check, helpers=(start, stop, lambda error: None, AudioCleanupPending))
                self.assertIs(caught.exception, receipt_error if mode == 'receipt-success' else failure)
                self.assertTrue(state['settled'])
                self.assertEqual(observed, ['first-error.stdout.log', 'first-error.stderr.log'])
                self.assertTrue(all(stream.closed for stream in handles))
                self.assertEqual((output / 'first-error.stderr.log').read_bytes(), b'original stderr')
                if mode == 'receipt-success':
                    frame = json.loads(printed.getvalue().split('OMNI_NATIVE_COMMAND_DIAGNOSTIC ', 1)[1])
                    self.assertEqual(frame['status'], 'FAIL')
                    self.assertEqual(frame['error']['type'], 'OSError')
                    self.assertEqual(frame['error']['message'], str(receipt_error))
                    self.assertEqual(frame['exit_code'], 0)
                else:
                    self.assertIn('secondary', '\n'.join(failure.__notes__))

    def test_pre_spawn_refusals_never_reuse_or_read_another_owners_log(self):
        from carr_library.audio.capture_types import AudioCleanupPending, AudioCancelled
        for mode in ('zero', 'over', 'bool', 'label', 'arguments', 'cancelled', 'occupied'):
            with self.subTest(mode=mode):
                output = self.root / mode
                output.mkdir()
                options = dict(output=output, label='pre-spawn', watch=(), seconds=600, check=lambda: False)
                argv = [sys.executable, 'inert']
                if mode in ('zero', 'over', 'bool'):
                    options['seconds'] = {'zero': 0, 'over': 601, 'bool': True}[mode]
                elif mode == 'label':
                    options['label'] = '../foreign'
                elif mode == 'arguments':
                    argv = ['relative-python', 'inert']
                elif mode == 'cancelled':
                    options['check'] = lambda: True
                elif mode == 'occupied':
                    (output / 'pre-spawn.stdout.log').write_bytes(b'another owner')
                start, stop, observe = Mock(), Mock(), Mock()
                with patch.object(probe.producer, 'command_log_observation', observe):
                    with patch.object(sys, 'stdout', io.StringIO()):
                        with self.assertRaises((ValueError, AudioCancelled, FileExistsError)):
                            probe.file_owned_command(argv, **options,
                                helpers=(start, stop, lambda error: None, AudioCleanupPending))
                start.assert_not_called()
                stop.assert_not_called()
                observe.assert_not_called()
                if mode == 'occupied':
                    self.assertEqual((output / 'pre-spawn.stdout.log').read_bytes(), b'another owner')

    def test_fast_exit_still_checks_log_output_disk_and_cancellation_bounds(self):
        from carr_library.audio.capture_types import AudioCleanupPending, AudioError
        for mode in ('log', 'output', 'disk', 'cancel'):
            with self.subTest(mode=mode):
                output = self.root / mode
                output.mkdir()
                watched = output / 'actual-output.bin'
                state = dict(acquired=False, settled=False)
                handles = []
                process = SimpleNamespace(pid=75, poll=lambda: 0)
                def start(arguments, **kwargs):
                    state['acquired'] = True
                    handles.extend((kwargs['stdout'], kwargs['stderr']))
                    if mode == 'log':
                        handles[1].truncate(probe.MAX_LOG + 1)
                    if mode == 'output':
                        with watched.open('xb') as stream:
                            stream.truncate(16 * 1024**2 + 1)
                    return process
                def check():
                    return mode == 'cancel' and state['acquired']
                def stop(child):
                    self.assertTrue(all(not stream.closed for stream in handles))
                    state['settled'] = True
                    return True
                def disk(path):
                    return SimpleNamespace(free=0 if mode == 'disk' and state['acquired'] else 4 * 1024**3)
                with patch.object(probe.shutil, 'disk_usage', side_effect=disk):
                    with patch.object(sys, 'stdout', io.StringIO()):
                        with self.assertRaises(AudioError):
                            probe.file_owned_command([sys.executable, 'inert'],
                                output=output, label='fast-exit', watch=(watched,), seconds=600,
                                check=check, helpers=(start, stop, lambda error: None, AudioCleanupPending))
                self.assertTrue(state['settled'])
                row = probe.producer.read_json(output / 'fast-exit-command.json')
                self.assertEqual((row['status'], row['exit_code']), ('FAIL', 0))
                self.assertEqual(row['owned_family_cleanup'], 'SETTLED')

    def test_replaced_log_path_cannot_be_admitted_as_the_acquired_stream(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        for boundary in ('close', 'observer'):
            with self.subTest(boundary=boundary):
                output = self.root / boundary
                output.mkdir()
                replacement = output / 'different-file'
                replacement.write_bytes(b'new identity')
                real_open = Path.open
                real_observer = probe.producer.command_log_observation
                failure = TimeoutError('original timeout before diagnostic substitution')
                state = dict(acquired=False)
                class ReplacedOnClose:
                    def __init__(self, stream, path):
                        self.stream, self.path = stream, path
                    def __getattr__(self, name):
                        return getattr(self.stream, name)
                    def close(self):
                        self.stream.close()
                        os.replace(replacement, self.path)
                def opened(path, *args, **kwargs):
                    stream = real_open(path, *args, **kwargs)
                    if (boundary == 'close' and args and args[0] == 'xb'
                            and path.name == 'replaced.stdout.log'):
                        return ReplacedOnClose(stream, path)
                    return stream
                def observe(path):
                    row = real_observer(path)
                    if boundary == 'observer' and path.name == 'replaced.stdout.log':
                        os.replace(replacement, path)
                    return row
                def check():
                    if boundary == 'observer' and state['acquired']:
                        raise failure
                    return False
                def start(arguments, **kwargs):
                    state['acquired'] = True
                    kwargs['stdout'].write(b'old identity')
                    kwargs['stdout'].flush()
                    kwargs['stderr'].write(b'unchanged original stderr')
                    kwargs['stderr'].flush()
                    return SimpleNamespace(pid=77, poll=lambda: 0)
                with patch.object(Path, 'open', opened):
                    with patch.object(probe.producer, 'command_log_observation', side_effect=observe):
                        with patch.object(sys, 'stdout', io.StringIO()):
                            with self.assertRaises(TimeoutError if boundary == 'observer' else ValueError) as caught:
                                probe.file_owned_command([sys.executable, 'inert'],
                                    output=output, label='replaced', watch=(), seconds=600,
                                    check=check, helpers=(start, lambda process: True,
                                                        lambda error: None, AudioCleanupPending))
                if boundary == 'observer':
                    self.assertIs(caught.exception, failure)
                    self.assertIn('changed during observation', '\n'.join(failure.__notes__))
                else:
                    self.assertIn('no longer identifies', str(caught.exception))
                row = probe.producer.read_json(output / 'replaced-command.json')
                self.assertEqual(row['status'], 'FAIL')
                self.assertEqual(row['streams']['stdout']['content_status'], 'OBSERVATION_FAILED')
                self.assertEqual(row['streams']['stderr']['text'], 'unchanged original stderr')


class ChildEvidenceTests(unittest.TestCase):
    def fixture(self):
        runtime, reference, request = (dict(bytes=20, sha256='a' * 64),
                                       dict(bytes=30, sha256='b' * 64),
                                       dict(bytes=40, sha256='c' * 64))
        inputs = dict(runtime=runtime, reference=reference, request=request,
            models={role: {key: row[key] for key in ('bytes', 'sha256')}
                    for role, row in probe.models.model_rows().items()})
        artifacts = dict(builds={'build-a': dict(artifact=runtime, image={'fixture': 'PE'},
                                               layout={'fixture': 'ABI'})})
        pcm = dict(bytes=44, sha256='d' * 64)
        receipt = dict(status='NATIVE_CPU_INFERENCE_PASS',
            runtime_admission='NOT_GRANTED_BY_THIS_OBSERVATION', application_build_install='NOT_RUN',
            registered_product_adapter='NOT_RUN', reader='NOT_RUN', listening='NOT_RUN',
            inputs=inputs, inputs_after=copy.deepcopy(inputs), output=dict(pcm),
            language='uk', native_declared_language_count=646, cpu_budget={'slots': 1}, seconds=2.0,
            native_abi=dict(result='NATIVE_ABI_PASS', runtime={'fixture': 'PE'}, layout={'fixture': 'ABI'}))
        return receipt, artifacts, reference, request, pcm

    def test_child_receipt_is_bound_to_parent_inputs_actual_pcm_and_repeated_abi(self):
        values = self.fixture()
        self.assertIs(probe.verify_child(*values), values[0])

    def test_partial_changed_or_product_admission_claim_cannot_pass(self):
        for key, value in (('status', 'PARTIAL'), ('runtime_admission', 'GRANTED'),
                           ('registered_product_adapter', 'PASS'), ('seconds', float('nan')),
                           ('seconds', 601), ('cpu_budget', {'slots': 8}),
                           ('native_declared_language_count', 256), ('language', 'other'),
                           ('inputs_after', {}), ('output', {'bytes': 44, 'sha256': '0' * 64}),
                           ('native_abi', {'result': 'NOT_RUN'})):
            values = self.fixture()
            values[0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.verify_child(*values)


if __name__ == '__main__':
    unittest.main()

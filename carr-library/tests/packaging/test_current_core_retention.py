"""Portable retention contracts with actual local files and inert ZIP fixtures.

No supplied installer, model, native binary, or artifact payload executes here.
Exact product and receiver roots are provided by RETENTION_PRODUCT_ROOT and
RETENTION_RECEIVER_ROOT; runtime release admission does not read these variables.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[3]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def raw(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def row(value):
    return {"bytes": len(value), "sha256": sha(value)}


def candidate(tmp_path, receiver, publisher):
    source = tmp_path / 'fixture bundle'
    source.mkdir()
    fake_wheel = b'Synthetic non-executable wheel fixture only.\n'
    proof = {'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
             'wheel_sha256': sha(fake_wheel), 'project_name': 'universal-research-library',
             'project_version': '0.2.0.dev3', 'payload_files': 561, 'required_runtime_files': 489}
    files = {
        'wheelhouse/' + receiver.WHEEL: fake_wheel,
        'application-source.json': raw(proof),
        'install_windows.py': b"raise AssertionError('SUPPLIED INSTALLER MUST NEVER EXECUTE')\n",
        'runtime/python.exe': b'Non-executable interpreter fixture',
        'ResearchLibrary.exe': b'Non-executable launcher fixture',
        'ocr-corresponding-source.tar': b'Non-executable source fixture',
    }
    for name, body in files.items():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    manifest = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                'target': 'Windows x64 / CPython 3.11',
                'bundled_python': True, 'bundled_launcher': True, 'bundled_model': True,
                'bundled_ocr': True, 'bundled_audio_runtime': False, 'bundled_native_runtime': False,
                'files': {name: sha(body) for name, body in files.items()}}
    manifest_raw = raw(manifest)
    (source / 'bundle-manifest.json').write_bytes(manifest_raw)
    core = sha(manifest_raw)
    containers = tmp_path / 'producer ZIPs'
    containers.mkdir()
    publisher._write_archive(containers / receiver.APP, source,
        (set(files) - {publisher.SOURCES}) | {publisher.MANIFEST}, manifest['files'], manifest_raw, lambda: False)
    publisher._write_archive(containers / receiver.SOURCES, source,
        {publisher.SOURCES}, manifest['files'], manifest_raw, lambda: False)
    archives = publisher.verify_archives(containers / receiver.APP, containers / receiver.SOURCES,
                                         manifest_raw, receiver.SOURCE)
    for name, filename in (('application', receiver.APP), ('sources', receiver.SOURCES)):
        archives[name].pop('_verified_stamp')
        archives[name].update(path=filename, reused=False)
    exe = b'MZ non-executable fixture for byte identity only\n'
    native = {'schema': 1, 'status': 'PASS', 'source_commit': receiver.SOURCE,
              'setup_sha256': sha(exe), 'bundle_manifest_sha256': core,
              **{name: True for name in receiver.LIFECYCLE},
              'authenticode_verified': False, 'nvda_verified': False,
              'unprivileged_account_qualification': 'NOT_RUN', 'native_network_trace': 'NOT_RUN'}
    toolchain = {'schema': 1, 'fixture': 'not an actual native build'}
    build = {'schema': 1, 'status': 'BUILT_NOT_INSTALLED', 'source_commit': receiver.SOURCE,
             'setup_sha256': sha(exe), 'setup_bytes': len(exe), 'bundle_manifest_sha256': core,
             'toolchain': toolchain}
    owner = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
             'status': 'PASS', 'installation': 'PASS', 'audio': 'PASS', 'process_cleanup': 'CONFIRMED',
             'source_manifest_sha256': core, 'installed_manifest_sha256': 'a' * 64,
             'wheel_sha256': sha(fake_wheel),
             'steps': [{'name': name, 'status': 'PASS', 'exit_code': 0} for name in receiver.OWNER_PHASES]}
    checks = {'schema': 'resonance.canonical-owner-local-native/1', 'status': 'PASS',
              'supplemental_payload_transfer': False, 'native_gui': 'NOT_RUN', 'audio_generation': 'NOT_RUN',
              'native_checks': {'status': 'PASS', 'windows_execution': 'PASS'}}
    qualified = {'schema': 'resonance.canonical-owner-local-qualification/1', 'status': 'PASS',
                 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE, 'source_manifest_sha256': core,
                 'local_manifest_sha256': 'a' * 64, 'receipt_sha256': sha(raw(owner)),
                 'native_checks_sha256': sha(raw(checks)), 'transferred_files_unchanged': True,
                 'process_cleanup': 'CONFIRMED', 'native_extension_checks': 'PASS', 'local_audio_inventory': 'PASS',
                 'local_only_native_file_count': 2, 'interactive_consent_UI': 'NOT_RUN',
                 'native_gui': 'NOT_RUN', 'audio_generation': 'NOT_RUN',
                 'actual_phases': {name: {'bytes': 1, 'sha256': 'b' * 64} for name in receiver.OWNER_PHASES}}
    relationship = {'schema': 'resonance.canonical-core-relationship/1', 'status': 'PASS',
                    'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                    'actual_full_manifest_sha256': 'c' * 64, 'transferable_manifest_sha256': core,
                    'transferred_file_count': len(files), 'all_transferred_files_identical_to_tested_full_bundle': True,
                    'standard_lifecycle_sha256': sha(raw(native)), 'supplemental_native_transfer': False,
                    'ffmpeg_transfer': False, 'excluded_local_only_files': {'native-runtime/msvcp140.dll': 'd' * 64},
                    'owner_local_setup': qualified, 'application_wheel': proof}
    delivery = {'schema': 1, 'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
                'manifest_sha256': core, 'manifest_bytes': len(manifest_raw), 'manifest_payload_files': len(files),
                'archives': archives}
    bodies = {'ResonanceSetup.exe': exe, receiver.APP: (containers / receiver.APP).read_bytes(),
              receiver.SOURCES: (containers / receiver.SOURCES).read_bytes(),
              'bundle-manifest.json': manifest_raw, 'START_HERE_UK.txt': b'Fixture instructions only\n',
              'INSTALLER_SCOPE.txt': b'No real Windows execution in this test\n',
              'setup-build.json': raw(build), 'standard-installer-qualification.json': raw(native),
              'toolchain-receipt.json': raw(toolchain), 'core-relationship.json': raw(relationship),
              'owner-local-install-receipt.json': raw(owner), 'owner-local-native-checks.json': raw(checks),
              'owner-local-qualification.json': raw(qualified), 'delivery-verification.json': raw(delivery)}
    retained = {'schema': 'resonance.canonical-transferable-candidate/1', 'status': 'PASS_RETAINED_CANDIDATE',
                'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE, 'bundle_manifest_sha256': core,
                'files': {name: row(body) for name, body in bodies.items()},
                'actual_standard_install_repair_uninstall': 'PASS', 'same_source_full_bundle_checks': 'PASS',
                'complete_archive_inverse': 'PASS', 'ordinary_setup_on_this_pc_with_audio': 'PASS',
                'owner_local_native_checks': 'PASS', 'owner_local_process_cleanup': 'CONFIRMED',
                'authenticode_verified': False, 'installed_nvda': 'NOT_RUN',
                'native_prerequisite_bootstrap_in_installer': 'NOT_RUN', 'supplemental_native_payload': 'NOT_INCLUDED',
                'ffmpeg_payload': 'NOT_INCLUDED',
                'whole_product_qualification': 'PENDING_OTHER_CANONICAL_WORKFLOWS_AND_FINAL_RECEIVER',
                'separate_voice_translation_music_components': 'NOT_QUALIFIED_BY_THIS_LIFECYCLE',
                'setup_sha256': sha(exe), 'setup_bytes': len(exe)}
    bodies['canonical-delivery.json'] = raw(retained)
    selected = receiver.profile(require_artifact=False)
    selected['core_manifest_sha256'] = core
    return {'bodies': bodies, 'selected': selected, 'containers': containers, 'manifest': manifest,
            'proof': proof, 'source': source, 'observed': {name: row(body) for name, body in bodies.items()}}



def seal_fixture(path, bodies, *, entries=None):
    rows = list(bodies.items()) if entries is None else entries
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in rows:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, body)
    return row(path.read_bytes())


class HTTPResponseFixture:
    def __init__(self, status=201, body=None, headers=None):
        self.status = status
        self._body = io.BytesIO(raw({'id': 7001}) if body is None else body)
        self._headers = {} if headers is None else headers

    def read(self, size=-1):
        return self._body.read(size)

    def getheader(self, name):
        return self._headers.get(name)


class HTTPUploadFixture:
    """In-memory HTTP boundary; file reads and descriptor ownership remain real."""

    def __init__(self, on_headers=None, response=None):
        self.on_headers = on_headers
        self.response = HTTPResponseFixture() if response is None else response
        self.requests = []
        self.headers = []
        self.body = bytearray()
        self.closed = False

    def putrequest(self, method, target, **kwargs):
        self.requests.append((method, target, kwargs))

    def putheader(self, name, value):
        self.headers.append((name, value))

    def endheaders(self):
        if self.on_headers is not None:
            self.on_headers()

    def send(self, chunk):
        self.body.extend(chunk)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class CurrentCoreRetentionContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.product_root = Path(os.environ['RETENTION_PRODUCT_ROOT'])
        cls.receiver_root = Path(os.environ['RETENTION_RECEIVER_ROOT'])
        cls.retention = load('current_core_retention_contracts',
                             ROOT / '.github/scripts/retain_current_core_release.py')
        (cls.legacy, cls.receiver, cls.transport, cls.offline, cls.base,
         cls.publisher, cls.wheel_source) = cls.retention.load_dependencies(
            cls.product_root, cls.receiver_root)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='core-retention-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)
        barrier = mock.patch('socket.create_connection',
                             side_effect=AssertionError('Tests cannot use external HTTP'))
        barrier.start()
        self.addCleanup(barrier.stop)

    def artifact_metadata(self, name=None, payload=b'fixture archive'):
        return {
            'id': 401, 'name': name or self.retention.CORE_ARTIFACT,
            'size_in_bytes': len(payload), 'digest': 'sha256:' + sha(payload), 'expired': False,
            'workflow_run': {
                'id': self.retention.PRODUCER['run'], 'head_sha': self.retention.SOURCE,
                'head_branch': self.retention.PRODUCER['branch'],
                'repository_id': self.retention.REPOSITORY_ID,
                'head_repository_id': self.retention.REPOSITORY_ID,
            },
        }

    def bundle(self):
        value = candidate(self.path, self.receiver, self.publisher)
        path = self.path / 'core-original.zip'
        artifact = {'id': 401, 'name': self.retention.CORE_ARTIFACT,
                    **seal_fixture(path, value['bodies'])}
        selected = self.retention.bind_profile(
            self.base, artifact, value['bodies']['canonical-delivery.json'], self.receiver)
        return value, path, artifact, selected

    def upload_fixture(self, *, body=b'original retained fixture', on_headers=None, response=None):
        directory = self.path / 'upload-originals'
        directory.mkdir(mode=0o700)
        name = 'ResonanceSetup.exe'
        (directory / name).write_bytes(body)
        item = {'name': name, **row(body), 'content_type': 'application/octet-stream'}
        report = {}
        client = self.legacy.Client('fixture-token-not-a-credential', 'publish', report)
        client.mutations_admitted = True
        connection = HTTPUploadFixture(on_headers, response)
        client.connect = mock.Mock(return_value=(
            connection, '/repos/Oleksii-debug/AudioTacticalFPS/releases/71/assets',
            {'Authorization': 'Bearer fixture-token-not-a-credential'}))
        return directory, item, client, connection, report

    def test_exact_dependencies_keep_runtime_artifact_and_m_unbound(self):
        self.assertEqual(self.receiver.SOURCE, self.retention.SOURCE)
        self.assertEqual(self.receiver.TREE, self.retention.TREE)
        self.assertIsNone(self.base['artifact'])
        self.assertIsNone(self.base['core_manifest_sha256'])
        self.assertEqual(self.legacy.WORKFLOW_PATH, self.retention.WORKFLOW_PATH)
        self.assertEqual(self.legacy.PREFLIGHT_BRANCH, self.retention.PREFLIGHT_BRANCH)

    def test_all_five_helper_pins_are_checked_before_import(self):
        # Git metadata is a local fixture; actual byte reads stay real and every
        # executable helper must match the accepted blob before load_module runs.
        expected = dict(self.retention.RECEIVER_PINS)
        for changed in [*expected, self.retention.LEGACY_PATH]:
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as td:
                product, receiver = Path(td) / 'product', Path(td) / 'receiver'
                for relative in expected:
                    target = receiver / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((self.receiver_root / relative).read_bytes())
                legacy = product / self.retention.LEGACY_PATH
                legacy.parent.mkdir(parents=True)
                legacy.write_bytes((self.product_root / self.retention.LEGACY_PATH).read_bytes())
                target = legacy if changed == self.retention.LEGACY_PATH else receiver / changed
                target.write_bytes(b"raise AssertionError('Changed helper must never import')\n")

                def git_fixture(root, *args):
                    if args == ('rev-parse', 'HEAD'):
                        return self.retention.SOURCE if root == product else self.retention.RECEIVER_COMMIT
                    if args == ('rev-parse', 'HEAD^{tree}'):
                        return self.retention.TREE if root == product else self.retention.RECEIVER_TREE
                    if args[0] == 'status':
                        return ''
                    if args[0] == 'rev-parse' and args[1].startswith('HEAD:'):
                        relative = args[1].removeprefix('HEAD:')
                        return self.retention.LEGACY_BLOB if root == product else expected[relative]
                    self.fail('Unexpected Git query: ' + repr(args))

                with mock.patch.object(self.retention, 'git', side_effect=git_fixture), \
                     mock.patch.object(self.retention, 'load_module') as imported:
                    with self.assertRaisesRegex(ValueError, 'source bytes changed|implementation changed'):
                        self.retention.load_dependencies(product, receiver)
                    imported.assert_not_called()

    def test_source_reader_rejects_symlink_and_hardlink(self):
        ordinary = self.path / 'ordinary'
        ordinary.write_bytes(b'owned source')
        link = self.path / 'symbolic'
        link.symlink_to(ordinary)
        with self.assertRaisesRegex(ValueError, 'ordinary single-link'):
            self.retention.regular_bytes(link, 100)
        alias = self.path / 'hardlink'
        os.link(ordinary, alias)
        with self.assertRaisesRegex(ValueError, 'ordinary single-link'):
            self.retention.regular_bytes(ordinary, 100)

    def test_artifact_metadata_requires_exact_current_source(self):
        value = self.artifact_metadata()
        self.assertEqual(self.retention.validate_artifact(
            value, self.retention.CORE_ARTIFACT, 1000),
            {'id': 401, 'name': self.retention.CORE_ARTIFACT,
             'bytes': value['size_in_bytes'], 'sha256': value['digest'][7:]})

    def test_artifact_metadata_refuses_wrong_identity_and_unbounded_sizes(self):
        changes = [
            ('id', True), ('id', 0), ('name', 'other-product'), ('expired', True),
            ('size_in_bytes', True), ('size_in_bytes', 0), ('size_in_bytes', 1001),
            ('digest', 'sha256:' + 'z' * 64), ('digest', 'md5:' + 'a' * 64),
            ('workflow_run.id', self.retention.PRODUCER['run'] + 1),
            ('workflow_run.head_sha', 'a' * 40), ('workflow_run.head_branch', 'another-branch'),
            ('workflow_run.repository_id', 1), ('workflow_run.head_repository_id', 1),
        ]
        for key, replacement in changes:
            with self.subTest(field=key, replacement=replacement):
                value = self.artifact_metadata()
                if '.' in key:
                    parent, child = key.split('.')
                    value[parent][child] = replacement
                else:
                    value[key] = replacement
                with self.assertRaisesRegex(ValueError, 'Artifact metadata'):
                    self.retention.validate_artifact(value, self.retention.CORE_ARTIFACT, 1000)

    def test_discovery_rejects_duplicates_partial_pages_and_shared_artifact_id(self):
        core = self.artifact_metadata()
        evidence = self.artifact_metadata(self.retention.EVIDENCE_ARTIFACT)
        evidence['id'] = 402
        for fault in ('duplicate', 'missing', 'partial', 'same_id'):
            with self.subTest(fault=fault):
                rows = [copy.deepcopy(core), copy.deepcopy(evidence)]
                if fault == 'duplicate':
                    rows.append(copy.deepcopy(core))
                elif fault == 'missing':
                    rows.pop()
                elif fault == 'same_id':
                    rows[1]['id'] = rows[0]['id']
                data = {'total_count': len(rows) + (fault == 'partial'), 'artifacts': rows}
                api = mock.Mock()
                api.get.return_value = data
                with self.assertRaises(ValueError):
                    self.retention.discover_artifacts(api, self.receiver)
                self.assertEqual(api.get.call_count, 1)

    def test_bind_profile_changes_only_actual_artifact_and_m(self):
        value, _path, artifact, selected = self.bundle()
        expected = copy.deepcopy(self.base)
        expected['artifact'] = {key: artifact[key] for key in ('id', 'bytes', 'sha256')}
        expected['core_manifest_sha256'] = sha(value['bodies']['bundle-manifest.json'])
        self.assertEqual(selected, expected)
        self.assertIsNone(self.base['artifact'])
        self.assertIsNone(self.base['core_manifest_sha256'])

    def test_binding_rejects_wrong_source_m_and_member_inventory(self):
        value, _path, artifact, _selected = self.bundle()
        receipt = json.loads(value['bodies']['canonical-delivery.json'])
        faults = ('source', 'tree', 'status', 'm', 'missing_member', 'extra_member',
                  'empty_size', 'nonhex_member', 'extra_member_field')
        for fault in faults:
            with self.subTest(fault=fault):
                changed = copy.deepcopy(receipt)
                if fault == 'source':
                    changed['source_commit'] = 'a' * 40
                elif fault == 'tree':
                    changed['source_tree'] = 'b' * 40
                elif fault == 'status':
                    changed['status'] = 'PENDING'
                elif fault == 'm':
                    changed['bundle_manifest_sha256'] = 'e' * 64
                elif fault == 'missing_member':
                    del changed['files']['START_HERE_UK.txt']
                elif fault == 'extra_member':
                    changed['files']['foreign.txt'] = row(b'foreign')
                elif fault == 'empty_size':
                    changed['files']['START_HERE_UK.txt']['bytes'] = 0
                elif fault == 'nonhex_member':
                    changed['files']['START_HERE_UK.txt']['sha256'] = 'z' * 64
                else:
                    changed['files']['START_HERE_UK.txt']['trusted'] = True
                with self.assertRaises(ValueError):
                    self.retention.bind_profile(self.base, artifact, raw(changed), self.receiver)

    def test_binding_refuses_already_bound_profile(self):
        value, _path, artifact, _selected = self.bundle()
        for field, binding in [('artifact', artifact), ('core_manifest_sha256', 'a' * 64)]:
            with self.subTest(field=field):
                base = copy.deepcopy(self.base)
                base[field] = binding
                with self.assertRaisesRegex(ValueError, 'unbound profile'):
                    self.retention.bind_profile(
                        base, artifact, value['bodies']['canonical-delivery.json'], self.receiver)

    def test_small_evidence_returns_exact_original_receipt_bytes(self):
        receipt = b'{ "fixture": "original spacing retained" }\n'
        path = self.path / 'evidence.zip'
        item = seal_fixture(path, {'canonical-delivery.json': receipt, 'another.log': b'original log'})
        self.assertEqual(self.retention.read_small_receipt(
            path, item, self.receiver, self.offline), receipt)

    def test_small_evidence_refuses_transport_digest_or_size_mismatch(self):
        path = self.path / 'evidence.zip'
        original = seal_fixture(path, {'canonical-delivery.json': raw({'fixture': True})})
        for changed in [dict(original, sha256='a' * 64),
                        dict(original, bytes=original['bytes'] + 1)]:
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ValueError, 'size or SHA256'):
                    self.retention.read_small_receipt(path, changed, self.receiver, self.offline)

    def test_small_evidence_refuses_ambiguous_missing_and_link_receipt(self):
        receipt = raw({'fixture': 'inert'})
        cases = [
            [('canonical-delivery.json', receipt), ('CANONICAL-DELIVERY.JSON', receipt)],
            [('nested/canonical-delivery.json', receipt)],
            [('canonical-delivery.json', b'x' * (self.retention.CHUNK + 1))],
        ]
        for index, entries in enumerate(cases):
            with self.subTest(index=index):
                path = self.path / f'evidence-{index}.zip'
                item = seal_fixture(path, {}, entries=entries)
                with self.assertRaises(ValueError):
                    self.retention.read_small_receipt(path, item, self.receiver, self.offline)
        path = self.path / 'linked-receipt.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            info = zipfile.ZipInfo('canonical-delivery.json')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, receipt)
        with self.assertRaisesRegex(ValueError, 'ordinary ZIP member'):
            self.retention.read_small_receipt(path, row(path.read_bytes()), self.receiver, self.offline)

    def test_copy_retains_all_fifteen_originals_without_repacking(self):
        value, path, _artifact, selected = self.bundle()
        destination = self.path / 'retained'
        result = self.retention.copy_originals(
            path, destination, selected, value['observed'], self.receiver, self.offline)
        self.assertEqual(result, value['observed'])
        self.assertEqual({p.name for p in destination.iterdir()}, set(value['bodies']))
        for name, body in value['bodies'].items():
            self.assertEqual((destination / name).read_bytes(), body)
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o700)

    def test_copy_refuses_existing_foreign_output_without_overwrite(self):
        value, path, _artifact, selected = self.bundle()
        destination = self.path / 'retained'
        destination.mkdir(mode=0o700)
        foreign = destination / 'ResonanceSetup.exe'
        foreign.write_bytes(b'foreign bytes must remain')
        with self.assertRaisesRegex(ValueError, 'must be new'):
            self.retention.copy_originals(
                path, destination, selected, value['observed'], self.receiver, self.offline)
        self.assertEqual(foreign.read_bytes(), b'foreign bytes must remain')
        self.assertEqual(list(destination.iterdir()), [foreign])

    def test_copy_refuses_changed_outer_before_creating_directory(self):
        value, path, _artifact, selected = self.bundle()
        path.write_bytes(path.read_bytes() + b'late outer change')
        destination = self.path / 'retained'
        with self.assertRaisesRegex(ValueError, 'archive changed'):
            self.retention.copy_originals(
                path, destination, selected, value['observed'], self.receiver, self.offline)
        self.assertFalse(destination.exists())

    def test_copy_refuses_duplicate_or_alias_member_inventory(self):
        value, path, _artifact, selected = self.bundle()
        for fault in ('duplicate', 'alias'):
            with self.subTest(fault=fault):
                rows = list(value['bodies'].items())
                rows[-1] = (rows[0][0], rows[-1][1]) if fault == 'duplicate' else ('../foreign.txt', rows[-1][1])
                # Duplicate names are intentional adversarial bytes, not an extraction operation.
                with mock.patch('warnings.warn'):
                    item = seal_fixture(path, {}, entries=rows)
                selected['artifact'].update(item)
                destination = self.path / f'retained-{fault}'
                with self.assertRaisesRegex(ValueError, 'member names changed'):
                    self.retention.copy_originals(
                        path, destination, selected, value['observed'], self.receiver, self.offline)
                self.assertFalse(destination.exists())
                self.assertFalse((self.path / 'foreign.txt').exists())

    def test_copy_directory_replacement_cannot_redirect_original_writes(self):
        value, path, _artifact, selected = self.bundle()
        for replacement in ('directory', 'symlink'):
            with self.subTest(replacement=replacement):
                destination = self.path / ('retained-' + replacement)
                parked = self.path / ('parked-' + replacement)
                foreign = self.path / ('foreign-' + replacement)
                foreign.mkdir(mode=0o700)
                marker = foreign / 'foreign-marker'
                marker.write_bytes(b'foreign preserved')
                real_open = os.open
                injected = []

                def opening(name, flags, *args, **kwargs):
                    fd = real_open(name, flags, *args, **kwargs)
                    if Path(name) == destination and flags & os.O_DIRECTORY:
                        destination.rename(parked)
                        if replacement == 'symlink':
                            destination.symlink_to(foreign, target_is_directory=True)
                        else:
                            foreign.rename(destination)
                        injected.append(True)
                    return fd

                with mock.patch.object(self.retention.os, 'open', side_effect=opening):
                    with self.assertRaises(ValueError):
                        self.retention.copy_originals(
                            path, destination, selected, value['observed'],
                            self.receiver, self.offline)
                self.assertEqual(injected, [True])
                active_foreign = foreign if replacement == 'symlink' else destination
                self.assertEqual((active_foreign / 'foreign-marker').read_bytes(), b'foreign preserved')
                self.assertEqual({p.name for p in active_foreign.iterdir()}, {'foreign-marker'})
                self.assertEqual(list(parked.iterdir()), [])

    def test_copy_rejects_member_digest_disagreement(self):
        value, path, _artifact, selected = self.bundle()
        changed = copy.deepcopy(value['observed'])
        changed['ResonanceSetup.exe']['sha256'] = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'admitted all-fifteen inventory'):
            self.retention.copy_originals(
                path, self.path / 'retained', selected, changed, self.receiver, self.offline)
        self.assertEqual(row(path.read_bytes()), {key: selected['artifact'][key] for key in ('bytes', 'sha256')})

    def test_verification_rejects_extra_member_and_hardlink_alias(self):
        directory = self.path / 'originals'
        directory.mkdir(mode=0o700)
        original = directory / 'original.txt'
        original.write_bytes(b'original bytes')
        observed = {'original.txt': row(original.read_bytes())}
        extra = directory / 'extra'
        extra.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'inventory changed'):
            self.retention.verify_originals(directory, observed, self.offline)
        extra.unlink()
        alias = self.path / 'outside-alias'
        os.link(original, alias)
        with self.assertRaisesRegex(ValueError, 'hard-link aliases'):
            self.retention.verify_originals(directory, observed, self.offline)
        self.assertEqual(alias.read_bytes(), b'original bytes')

    def test_held_upload_sends_exact_held_original_bytes(self):
        directory, item, client, connection, report = self.upload_fixture()
        self.assertEqual(self.retention.held_upload(
            client, 71, item, directory, self.offline), 7001)
        self.assertEqual(bytes(connection.body), (directory / item['name']).read_bytes())
        self.assertEqual(dict(connection.headers)['Content-Length'], str(item['bytes']))
        self.assertTrue(connection.closed)
        self.assertEqual([m['operation'] for m in report['mutation_attempts']], ['upload_asset'])

    def test_held_upload_refuses_corruption_before_http(self):
        directory, item, client, connection, _report = self.upload_fixture()
        for payload in (b'x' * (item['bytes'] - 1), b'x' * item['bytes']):
            with self.subTest(bytes=len(payload)):
                (directory / item['name']).write_bytes(payload)
                with self.assertRaises(ValueError):
                    self.retention.held_upload(client, 71, item, directory, self.offline)
                client.connect.assert_not_called()
                self.assertEqual(connection.requests, [])
                self.assertEqual(bytes(connection.body), b'')

    def test_held_upload_does_not_reopen_a_replaced_path(self):
        directory, item, client, connection, _report = self.upload_fixture()
        original = directory / item['name']
        expected = original.read_bytes()
        parked = directory / 'parked-owned-original'

        def replace_path():
            original.rename(parked)
            original.write_bytes(b'foreign replacement must never be uploaded')

        connection.on_headers = replace_path
        with self.assertRaisesRegex(ValueError, 'changed during verification'):
            self.retention.held_upload(client, 71, item, directory, self.offline)
        self.assertEqual(bytes(connection.body), expected)
        self.assertEqual(original.read_bytes(), b'foreign replacement must never be uploaded')
        self.assertEqual(parked.read_bytes(), expected)
        self.assertTrue(connection.closed)

    def test_http_failure_preserves_local_original_and_reports_partial_draft(self):
        response = HTTPResponseFixture(status=503, body=raw({'message': 'temporarily unavailable'}))
        directory, item, client, connection, report = self.upload_fixture(response=response)
        expected = (directory / item['name']).read_bytes()
        with self.assertRaisesRegex(self.legacy.Failure, 'partial draft retained'):
            self.retention.held_upload(client, 71, item, directory, self.offline)
        self.assertEqual((directory / item['name']).read_bytes(), expected)
        self.assertEqual(report['api_errors'][0]['status'], 503)
        self.assertEqual([r[0] for r in connection.requests], ['POST'])
        self.assertTrue(connection.closed)

    def test_publish_refuses_tampered_originals_before_any_api_mutation(self):
        value, path, _artifact, selected = self.bundle()
        destination = self.path / 'retained'
        self.retention.copy_originals(
            path, destination, selected, value['observed'], self.receiver, self.offline)
        (destination / 'START_HERE_UK.txt').write_bytes(b'tampered')
        client = self.legacy.Client('fixture-token-not-a-credential', 'publish', {})
        client.api = mock.Mock(side_effect=AssertionError('No API call before local admission'))
        with self.assertRaises(ValueError):
            self.retention.publish_originals(
                client, self.legacy, destination, selected, value['observed'],
                self.receiver, self.offline, {})
        self.assertFalse(client.mutations_admitted)
        client.api.assert_not_called()

    def test_preflight_must_be_actual_same_control_commit_and_successful_jobs(self):
        current = {'id': 900, 'head_sha': 'a' * 40, 'workflow_id': 321}
        previous = {
            'id': 899, 'head_sha': current['head_sha'], 'workflow_id': current['workflow_id'],
            'head_branch': self.retention.PREFLIGHT_BRANCH, 'event': 'push', 'run_attempt': 1,
            'path': self.retention.WORKFLOW_PATH, 'status': 'completed', 'conclusion': 'success',
            'head_repository': {'id': self.retention.REPOSITORY_ID},
        }
        jobs = {'total_count': 2, 'jobs': [
            {'name': 'Preflight original owner files', 'status': 'completed', 'conclusion': 'success'},
            {'name': 'Create draft with original owner files', 'status': 'completed', 'conclusion': 'skipped'},
        ]}
        for fault in ('none', 'other_commit', 'other_attempt', 'running', 'failed_job'):
            with self.subTest(fault=fault):
                earlier, result = copy.deepcopy(previous), copy.deepcopy(jobs)
                if fault == 'other_commit':
                    earlier['head_sha'] = 'b' * 40
                elif fault == 'other_attempt':
                    earlier['run_attempt'] = 2
                elif fault == 'running':
                    earlier['status'] = 'in_progress'
                elif fault == 'failed_job':
                    result['jobs'][0]['conclusion'] = 'failure'
                client = mock.Mock()
                client.api.side_effect = [{'total_count': 1, 'workflow_runs': [earlier]}, result]
                if fault == 'none':
                    receipt = self.legacy.verify_prior_preflight(client, current)
                    self.assertEqual(receipt['run_id'], previous['id'])
                    self.assertEqual(receipt['commit'], current['head_sha'])
                else:
                    with self.assertRaises(self.legacy.Failure):
                        self.legacy.verify_prior_preflight(client, current)

    def test_returned_draft_urls_keep_actual_route_and_refuse_foreign_paths(self):
        original = ('https://github.com/Oleksii-debug/AudioTacticalFPS/releases/'
                    'download/untagged-fixture/ResonanceSetup.exe')
        self.assertEqual(self.retention.repository_url(original, 'asset', 'ResonanceSetup.exe'), original)
        for changed in [
            original.replace('github.com', 'foreign.invalid'),
            original.replace('Oleksii-debug/AudioTacticalFPS', 'foreign/repository'),
            original.replace('ResonanceSetup.exe', 'another.exe'),
            original.replace('/untagged-fixture/', '/%2e%2e/'),
            original + '?token=fixture', original + '#fragment',
        ]:
            with self.subTest(url=changed):
                with self.assertRaises(ValueError):
                    self.retention.repository_url(changed, 'asset', 'ResonanceSetup.exe')


if __name__ == '__main__':
    unittest.main()

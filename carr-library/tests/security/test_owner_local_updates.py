"""Owner-local update transactions with synthetic TUF keys and native bytes.

The real admission, preparation, sealed inventories, backup and recovery paths
run here. Generated PE headers are never loaded; Windows process execution is
an explicit test double. These keys do not represent a production publisher.
"""
from hashlib import sha256
from dataclasses import replace
import io
import importlib.util
import json
import os
from pathlib import Path
import queue
import shutil
import struct
import subprocess
import sys
import threading
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from carr_library import native_runtime as native
from carr_library.audio import runtime as audio_runtime
from carr_library import installation_lease as leases
from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup
from carr_library.security import installation
from carr_library.security import owner_local_updates as owner_updates
from carr_library.security._files import TrustError, file_info, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.installation import UpdateTransaction
from carr_library.security.owner_local_updates import OwnerLocalWindowsBundleAdapter
from carr_library.security.updates import LocalRepositoryClient, UpdateCancelled

from .conftest import idle, installer_verify
from .test_installation import assert_preserved, setup_update


ROOT = Path(__file__).resolve().parents[2]


def digest(raw):
    return sha256(raw).hexdigest()


def inventory(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def manifest(root):
    return json.loads((root / 'bundle-manifest.json').read_bytes())


def write_manifest(root, value):
    raw = json_bytes(value)
    (root / 'bundle-manifest.json').write_bytes(raw)
    return raw


def reseal_file(root, name, raw):
    (root / name).write_bytes(raw)
    value = manifest(root)
    value['files'][name] = digest(raw)
    return write_manifest(root, value)


def archive(root):
    stream = io.BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as package:
        for name, raw in sorted(inventory(root).items()):
            package.writestr(name, raw)
    return stream.getvalue()


def native_fixture(monkeypatch):
    binary = bytearray(134)
    binary[:2] = b'MZ'
    struct.pack_into('<I', binary, 60, 128)
    binary[128:] = b'PE\x00\x00\x64\x86'
    binary = bytes(binary)
    payloads = {name: (binary if name.startswith('bin/') else
                      ('Public synthetic native fixture: ' + name + '\n').encode())
                for name in native.FILES}
    pins = {name: (len(binary), digest(binary)) for name in native.DLLS}
    originals = {'Library/bin/' + name: 'bin/' + name for name in pins}
    originals.update({'info/' + name: name for name in native.FILES if name.startswith('licenses/')})
    source = {'schema': 1, 'use_scope': 'private-local-installation',
              'selected_original_files': {
                  name: {'destination': path, 'size': len(payloads[path]),
                         'sha256': digest(payloads[path])} for name, path in originals.items()}}
    source_raw = json_bytes(source)
    payloads['provenance/source-lock.json'] = source_raw
    monkeypatch.setattr(native, 'DLLS', pins)
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', digest(source_raw))
    host = {name: ('Public synthetic bundled host: ' + name).encode() for name in native.HOST_DLLS}
    monkeypatch.setattr(native, 'HOST_DLLS', {name: digest(raw) for name, raw in host.items()})
    inner = {'schema': 1, 'target': 'Windows x64', 'use_scope': 'private-local-installation',
             'source_lock_sha256': native.SOURCE_LOCK_SHA256,
             'files': {name: digest(raw) for name, raw in payloads.items()}}
    payloads[native.MANIFEST] = json_bytes(inner)
    assert len(payloads) == 9
    return SimpleNamespace(payloads=payloads, host=host)


def core_fixture(root, version, commit, catalog, *, proposed=False):
    root.mkdir()
    wheel_name = 'universal_research_library-' + version + '-py3-none-any.whl'
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as wheel:
        wheel.writestr('universal_research_library-' + version + '.dist-info/METADATA',
                      'Metadata-Version: 2.3\nName: universal-research-library\nVersion: ' + version + '\n')
        wheel.writestr('carr_library/__init__.py', '# Public synthetic wheel; no native execution.\n')
        wheel.writestr('carr_library/native_runtime.py', '# Synthetic wheel inventory marker only.\n')
        wheel.writestr('carr_library/native_checks.py', '# Synthetic wheel inventory marker only.\n')
    wheel_bytes = stream.getvalue()
    proof = {'source_commit': commit, 'source_tree': commit,
             'project_name': 'universal-research-library', 'project_version': version,
             'wheel_sha256': digest(wheel_bytes)}
    files = {
        'install.lock': b'# Public synthetic fixture, not executed by pip.\n',
        'install_windows.py': (ROOT / 'packaging/install_windows.py').read_bytes(),
        'Install.cmd': b'@exit /b 0\n', 'ResearchLibrary.cmd': b'@exit /b 0\n',
        'CheckInstallation.cmd': b'@exit /b 0\n', 'README.txt': b'Public owner update fixture.\n',
        'version.txt': version.encode(), 'runtime/python.exe': b'NONEXECUTABLE PYTHON SENTINEL',
        'wheelhouse/' + wheel_name: wheel_bytes, 'application-source.json': json_bytes(proof),
    }
    files.update({'runtime/' + name: raw for name, raw in catalog.host.items()})
    for name in ('setup_local_native.py', 'prepare_native_runtime.py', 'add_native_runtime.py', 'install_windows.py'):
        files['tools/native-setup/' + name] = (
            b"raise AssertionError('The proposed candidate helper must not execute during preparation.')\n"
            if proposed else (ROOT / 'packaging' / name).read_bytes())
    for name in ('source-lock.json', 'pe-compatibility.json', 'README.txt'):
        native_name = 'README.txt' if name == 'README.txt' else 'provenance/' + name
        files['tools/native-setup/native-runtime/' + name] = catalog.payloads[native_name]
    for name, raw in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return write_manifest(root, {'schema': 1, 'target': 'Windows x64 / CPython 3.11',
        'source_commit': commit, 'source_tree': commit, 'bundled_python': True,
        'bundled_native_runtime': False, 'bundled_launcher': False,
        'bundled_model': False, 'bundled_audio_runtime': False, 'bundled_ocr': False,
        'files': {name: digest(raw) for name, raw in files.items()}})


def add_initial_native(root, catalog):
    value = manifest(root)
    value['bundled_native_runtime'] = True
    for name, raw in catalog.payloads.items():
        relative = 'native-runtime/' + name
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        value['files'][relative] = digest(raw)
    write_manifest(root, value)
    native.verify_native_runtime(root / 'native-runtime')


class FixtureOwnerAdapter(OwnerLocalWindowsBundleAdapter):
    """Use production preparation and activation; double native process execution."""
    def __init__(self, verifier, *, host_bundle, **kwargs):
        super().__init__(verifier, host_bundle=host_bundle, **kwargs)
        self.fail_health = False
        self.activations = 0
        self.processes = []

    def prepare(self, root, release):
        # Source-only replacement of the Windows platform admission. Keep the
        # actual release/inventory checks and the fresh-environment requirement.
        self._require_portable(root)
        self._verify_release(root, release)
        file_info(root / 'runtime/python.exe')
        if os.path.lexists(root / '.venv'):
            raise TrustError('A staged update cannot contain an existing virtual environment.')

    def _run_owned(self, command, *, root, timeout):
        self.processes.append(tuple(map(str, command)))
        if str(command[-1]) == str(root / 'install_windows.py'):
            self.activations += 1
            environment = root / '.venv'
            (environment / 'Scripts').mkdir(parents=True)
            (environment / 'Scripts/python.exe').write_bytes(b'NONEXECUTABLE INSTALLED SENTINEL')
            (environment / '.installation-complete').touch()
            return 0
        if str(command[-1]) == '--self-test':
            return 1 if self.fail_health else 0
        assert "version('universal-research-library')" in str(command[-2])
        return 0


@pytest.fixture
def owner_case(setup_update, repository, tmp_path, monkeypatch):
    data = setup_update
    *_, old_package, previous_tx, anchor, _ = data
    catalog = native_fixture(monkeypatch)
    installed = previous_tx.installed
    shutil.rmtree(installed)  # Only the generated synthetic A program fixture.
    core_fixture(installed, '0.1.0', '1' * 40, catalog)
    add_initial_native(installed, catalog)
    (installed / '.venv/Scripts').mkdir(parents=True)
    (installed / '.venv/Scripts/python.exe').write_bytes(b'NONEXECUTABLE INSTALLED A SENTINEL')
    (installed / '.venv/.installation-complete').touch()
    anchor.value = Anchor(1, digest(archive(installed)), previous_tx.clock.now)
    core = tmp_path / 'proposed-core'
    core_raw = core_fixture(core, '0.2.0', '2' * 40, catalog, proposed=True)
    adapter = FixtureOwnerAdapter(installer_verify(), host_bundle=installed)
    tx = UpdateTransaction(data[0], installed, previous_tx.work, previous_tx.policy,
                           anchor, adapter, idle_lease=idle, clock=previous_tx.clock)
    case = SimpleNamespace(data=data, catalog=catalog, core=core, core_raw=core_raw,
                           adapter=adapter, tx=tx, anchor=anchor,
                           initial_anchor=anchor.load(), previous=inventory(installed))

    def publish(raw=None):
        repository.advance()
        raw = archive(core) if raw is None else raw
        repository.publish(raw)
        cache = tmp_path / ('owner-cache-' + str(repository.md['targets'].signed.version))
        client = LocalRepositoryClient(cache, repository.policy())
        review = client.check(repository.root, repository.target_path)
        package = client.download(repository.root, repository.target_path,
                                  reviewed_sha256=review.sha256, reviewed_release=review)
        case.core_raw = (core / 'bundle-manifest.json').read_bytes()
        case.package = package
        case.archive_raw = raw
        return package

    case.publish = publish
    publish()
    return case


def assert_original(case):
    assert case.anchor.load() == case.initial_anchor
    assert inventory(case.tx.installed) == case.previous
    assert_preserved(case.data)


def assert_backup_preserved(case, record):
    restored_root = restore_backup(case.tx.work / record['backup'],
                                   case.tx.work / 'checked-restore', record['backup_sha256'])
    restored = LibraryApp(restored_root)
    # The existing library backup restores research/reader state. The pending,
    # runtime and entitlement sentinels are retained in place, and the original
    # assert_preserved call separately checks every one of those exact bytes.
    assert_preserved((restored, *case.data[1:5], {}, *case.data[6:]))


def test_authenticated_core_derives_exact_native_identity_and_keeps_original_anchor(owner_case):
    case = owner_case
    result = case.tx.apply(case.package)
    record = json.loads(case.tx.journal.read_bytes())
    assert result['status'] == 'complete' and record['version'] == 3
    assert record['previous_manifest_sha256'] == digest(case.previous['bundle-manifest.json'])
    assert record['candidate_manifest_sha256'] == digest((case.tx.installed / 'bundle-manifest.json').read_bytes())
    assert record['core_manifest_sha256'] == digest(case.core_raw)
    assert record['candidate_manifest_sha256'] != record['core_manifest_sha256']
    core_proof = case.tx.work / ('core-manifest-' + record['transaction'] + '.json')
    binding_proof = case.tx.work / ('native-binding-' + record['transaction'] + '.json')
    assert core_proof.read_bytes() == case.core_raw
    assert digest(binding_proof.read_bytes()) == record['native_binding_sha256']
    binding = json.loads(binding_proof.read_bytes())
    assert binding['native_additions'] == 9
    assert binding['derived_manifest_sha256'] == record['candidate_manifest_sha256']
    assert binding['core_manifest_sha256'] == record['core_manifest_sha256']
    assert inventory(case.tx.installed / 'native-runtime') == case.catalog.payloads
    assert inventory(Path(result['previous'])) == case.previous
    assert case.anchor.load().digest == case.package.release.sha256 == digest(case.archive_raw)
    assert case.package.path.read_bytes() == case.archive_raw
    assert case.adapter.activations == 1
    assert case.tx.recover() == 'complete' and case.adapter.activations == 1
    assert_preserved(case.data)
    assert_backup_preserved(case, record)


@pytest.mark.parametrize('fault', ['source-commit', 'proof-version', 'proof-wheel', 'wheel-bytes'])
def test_signed_inconsistent_core_or_wheel_cannot_gain_local_authority(owner_case, fault):
    case = owner_case
    if fault == 'source-commit':
        value = manifest(case.core)
        value['source_commit'] = 'f' * 40
        write_manifest(case.core, value)
    elif fault == 'wheel-bytes':
        name, = (name for name in manifest(case.core)['files'] if name.startswith('wheelhouse/'))
        reseal_file(case.core, name, b'Changed wheel after the retained source receipt.')
    else:
        proof = json.loads((case.core / 'application-source.json').read_bytes())
        proof['project_version' if fault == 'proof-version' else 'wheel_sha256'] = (
            '99.0.0' if fault == 'proof-version' else 'f' * 64)
        reseal_file(case.core, 'application-source.json', json_bytes(proof))
    case.publish()
    with pytest.raises((TrustError, ValueError)):
        case.tx.apply(case.package)
    assert case.adapter.activations == 0
    assert_original(case)


def test_unverified_package_cannot_invoke_local_preparation(owner_case, monkeypatch):
    case = owner_case
    monkeypatch.setattr(case.adapter, 'prepare_candidate',
                        lambda *args, **kwargs: pytest.fail('A pathname is not authenticated update authority.'))
    forged = SimpleNamespace(release=case.package.release, path=case.package.path)
    with pytest.raises(TrustError, match='TUF'):
        case.tx.apply(forged)
    assert_original(case)


def test_resealed_host_helper_cannot_execute_after_initial_manifest_capture(owner_case, monkeypatch):
    case = owner_case
    original = case.adapter.prepare
    executed = case.core.parent / 'untrusted-helper-executed'

    def changed(root, release):
        original(root, release)
        code = ('from pathlib import Path\nPath(' + repr(str(executed))
                + ").write_bytes(b'changed helper ran')\n"
                + "raise AssertionError('Changed helper must never execute.')\n")
        reseal_file(case.tx.installed, 'tools/native-setup/add_native_runtime.py', code.encode())
        case.previous = inventory(case.tx.installed)

    monkeypatch.setattr(case.adapter, 'prepare', changed)
    with pytest.raises(TrustError, match='changed|captured|previous'):
        case.tx.apply(case.package)
    assert not executed.exists()
    assert case.adapter.activations == 0
    assert_original(case)


@pytest.mark.parametrize('name', ['bin/msvcp140.dll', 'licenses/LICENSE.TXT', 'provenance/source-lock.json'])
def test_resealed_unreviewed_native_bytes_are_not_carried(owner_case, name):
    case = owner_case
    root = case.tx.installed
    relative = 'native-runtime/' + name
    (root / relative).write_bytes((root / relative).read_bytes() + b'changed')
    inner_path = root / 'native-runtime' / native.MANIFEST
    inner = json.loads(inner_path.read_bytes())
    inner['files'][name] = digest((root / relative).read_bytes())
    inner_path.write_bytes(json_bytes(inner))
    outer = manifest(root)
    outer['files'][relative] = inner['files'][name]
    outer['files']['native-runtime/' + native.MANIFEST] = digest(inner_path.read_bytes())
    write_manifest(root, outer)
    case.previous = inventory(root)
    with pytest.raises((TrustError, ValueError)):
        case.tx.apply(case.package)
    assert case.adapter.activations == 0
    assert_original(case)


@pytest.mark.parametrize('name', ['source-lock.json', 'pe-compatibility.json', 'README.txt'])
def test_signed_core_must_admit_the_exact_carried_native_provenance(owner_case, name):
    case = owner_case
    path = 'tools/native-setup/native-runtime/' + name
    reseal_file(case.core, path, (case.core / path).read_bytes() + b'Changed signed requirement.')
    case.publish()
    with pytest.raises(TrustError, match='native|provenance'):
        case.tx.apply(case.package)
    assert case.adapter.activations == 0
    assert_original(case)


@pytest.mark.parametrize('fault', ['core-payload', 'native-extra', 'capability'])
def test_preparation_cannot_reseal_changes_outside_the_exact_native_extension(owner_case, monkeypatch, fault):
    case = owner_case
    prepare = case.adapter.prepare_candidate

    def altered(root, release, **kwargs):
        proof = prepare(root, release, **kwargs)
        if fault == 'core-payload':
            reseal_file(root, 'version.txt', b'Changed authenticated application payload.')
        elif fault == 'native-extra':
            (root / 'native-runtime/extra.dll').write_bytes(b'Unadmitted native file.')
            reseal_file(root, 'native-runtime/extra.dll', b'Unadmitted native file.')
        else:
            value = manifest(root)
            value['bundled_launcher'] = True
            write_manifest(root, value)
        # A self-consistent derived SHA is insufficient authority to alter B.
        binding = json.loads(proof.binding)
        binding['derived_manifest_sha256'] = digest((root / 'bundle-manifest.json').read_bytes())
        return replace(proof, binding=json_bytes(binding))

    monkeypatch.setattr(case.adapter, 'prepare_candidate', altered)
    with pytest.raises((TrustError, ValueError)):
        case.tx.apply(case.package)
    assert case.adapter.activations == 0
    assert not case.tx.journal.exists()
    assert_original(case)


@pytest.mark.parametrize('point', ['backup', 'activation', 'health'])
def test_v3_captured_derived_manifest_is_rechecked_before_and_after_activation(owner_case, monkeypatch, point):
    case = owner_case
    if point == 'backup':
        from carr_library import library_backup
        original = library_backup.create_backup

        def altered(*args, **kwargs):
            result = original(*args, **kwargs)
            root, = case.tx.work.glob('stage-*')
            reseal_file(root, 'version.txt', b'Resealed after the actual backup.')
            return result

        monkeypatch.setattr(library_backup, 'create_backup', altered)
    else:
        name = 'activate' if point == 'activation' else 'health'
        original = getattr(case.adapter, name)

        def altered(root, release):
            result = original(root, release)
            reseal_file(root, 'version.txt', b'Resealed after activation or health.')
            return result

        monkeypatch.setattr(case.adapter, name, altered)
    with pytest.raises(TrustError, match='manifest changed'):
        case.tx.apply(case.package)
    assert case.adapter.activations == (0 if point == 'backup' else 1)
    assert_original(case)


@pytest.mark.parametrize('point', ['native-copy', 'prepared'])
def test_cancelled_local_preparation_never_moves_the_installed_program(owner_case, monkeypatch, point):
    case = owner_case
    stopped = False
    copied = []
    if point == 'native-copy':
        original = shutil.copy2

        def interrupted(source, target, *args, **kwargs):
            nonlocal stopped
            result = original(source, target, *args, **kwargs)
            if Path(source).is_relative_to(case.tx.installed / 'native-runtime'):
                copied.append(Path(source).name)
                stopped = True
            return result

        monkeypatch.setattr(shutil, 'copy2', interrupted)
    else:
        original = case.adapter.prepare_candidate

        def interrupted(*args, **kwargs):
            nonlocal stopped
            result = original(*args, **kwargs)
            stopped = True
            return result

        monkeypatch.setattr(case.adapter, 'prepare_candidate', interrupted)
    with pytest.raises(UpdateCancelled):
        case.tx.apply(case.package, cancelled=lambda: stopped)
    if point == 'native-copy':
        assert len(copied) == 1
    assert not case.tx.journal.exists()
    assert not list(case.tx.work.glob('backup-*'))
    assert not list(case.tx.work.glob('.owner-local-update-*'))
    assert case.adapter.activations == 0
    assert_original(case)


class PowerLoss(BaseException):
    """Bypass ordinary exception rollback to exercise real restart recovery."""


def crash_between_moves(case, monkeypatch, after):
    original = installation.os.rename

    def interrupted(source, destination):
        result = original(source, destination)
        if ((after == 'old-moved' and Path(source) == case.tx.installed)
                or (after == 'new-active' and Path(destination) == case.tx.installed)):
            raise PowerLoss()
        return result

    # Keep the fixture's synthetic native catalog installed during recovery.
    with monkeypatch.context() as crash:
        crash.setattr(installation.os, 'rename', interrupted)
        with pytest.raises(PowerLoss):
            case.tx.apply(case.package)


def restarted(case):
    return UpdateTransaction(case.tx.app, case.tx.installed, case.tx.work,
        case.tx.policy, case.anchor, case.adapter, idle_lease=idle, clock=case.tx.clock)


@pytest.mark.parametrize('after', ['old-moved', 'new-active'])
def test_v3_restart_restores_exact_native_a_and_populated_library(owner_case, monkeypatch, after):
    case = owner_case
    crash_between_moves(case, monkeypatch, after)
    record = json.loads(case.tx.journal.read_bytes())
    assert record['version'] == 3
    assert restarted(case).recover() == 'rolled-back'
    assert case.adapter.activations == 0
    assert_original(case)
    assert_backup_preserved(case, record)


def test_v3_recovery_refuses_a_resealed_previous_installation(owner_case, monkeypatch):
    case = owner_case
    crash_between_moves(case, monkeypatch, 'new-active')
    record = json.loads(case.tx.journal.read_bytes())
    previous = case.tx.installed.parent / record['previous']
    reseal_file(previous, 'version.txt', b'A changed after the captured checkpoint.')
    before_attempt = inventory(case.tx.installed)
    with pytest.raises(TrustError, match='previous bundle manifest changed'):
        restarted(case).recover()
    assert inventory(case.tx.installed) == before_attempt
    assert case.anchor.load() == case.initial_anchor
    assert_preserved(case.data)


@pytest.mark.parametrize('fault', ['health', 'anchor-store'])
def test_v3_failed_commit_restores_a_and_a_checked_data_backup(owner_case, fault):
    case = owner_case
    if fault == 'health':
        case.adapter.fail_health = True
    else:
        case.anchor.fail = True
    with pytest.raises(TrustError, match='health|protected-store'):
        case.tx.apply(case.package)
    record = json.loads(case.tx.journal.read_bytes())
    assert record['version'] == 3 and record['phase'] == 'rolled-back'
    assert case.adapter.activations == 1
    assert_original(case)
    assert_backup_preserved(case, record)


def test_v3_restart_after_anchor_commit_finishes_b_without_a_second_install(owner_case, monkeypatch):
    case = owner_case
    original = case.tx._write

    def interrupted(record, phase):
        if phase == 'complete':
            raise OSError('Synthetic crash after the protected commit.')
        return original(record, phase)

    with monkeypatch.context() as crash:
        crash.setattr(case.tx, '_write', interrupted)
        with pytest.raises(OSError, match='protected commit'):
            case.tx.apply(case.package)
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert restarted(case).recover() == 'complete'
    assert case.adapter.activations == 1
    assert inventory(case.tx.installed / 'native-runtime') == case.catalog.payloads
    assert_preserved(case.data)


def test_committed_recovery_rechecks_the_derived_manifest_after_its_health_process(owner_case, monkeypatch):
    case = owner_case
    original_write = case.tx._write

    def interrupted(record, phase):
        if phase == 'complete':
            raise OSError('Synthetic crash after the protected commit.')
        return original_write(record, phase)

    with monkeypatch.context() as crash:
        crash.setattr(case.tx, '_write', interrupted)
        with pytest.raises(OSError, match='protected commit'):
            case.tx.apply(case.package)
    original_health = case.adapter.health

    def changed(root, release):
        result = original_health(root, release)
        reseal_file(root, 'version.txt', b'Changed by the recovery health process.')
        return result

    monkeypatch.setattr(case.adapter, 'health', changed)
    with pytest.raises(TrustError, match='manifest changed'):
        restarted(case).recover()
    # The protected commit is irreversible: retain B and the pending recovery
    # evidence, without relabelling changed code as ready or restoring A.
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert json.loads(case.tx.journal.read_bytes())['phase'] == 'health-checked'
    assert leases.owner_local_state(case.tx.installed)['state'] == 'pending'
    assert case.adapter.activations == 1
    assert_preserved(case.data)


@pytest.mark.parametrize('proof', ['core-manifest', 'native-binding'])
def test_v3_terminal_receipt_refuses_changed_local_proof_without_execution(owner_case, proof):
    case = owner_case
    case.tx.apply(case.package)
    record = json.loads(case.tx.journal.read_bytes())
    path = case.tx.work / (proof + '-' + record['transaction'] + '.json')
    path.write_bytes(path.read_bytes() + b' ')
    process_count = len(case.adapter.processes)
    with pytest.raises(TrustError, match='local update proof changed'):
        restarted(case).recover()
    assert len(case.adapter.processes) == process_count
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert_preserved(case.data)


@pytest.mark.parametrize('field,value', [
    ('core_manifest_sha256', True), ('native_binding_sha256', 'f' * 63),
])
def test_v3_recovery_requires_typed_complete_local_proof_digests(owner_case, field, value):
    case = owner_case
    case.tx.apply(case.package)
    record = json.loads(case.tx.journal.read_bytes())
    record[field] = value
    case.tx.journal.write_bytes(json_bytes(record))
    with pytest.raises(TrustError, match='captured bundle manifest digest'):
        restarted(case).recover()
    assert case.adapter.activations == 1
    assert_preserved(case.data)


@pytest.mark.parametrize('version', [1, 2])
def test_ordinary_authenticated_updates_keep_existing_journal_versions(setup_update, monkeypatch, version):
    *_, package, transaction, anchor, adapter = setup_update
    if version == 2:
        original = adapter.verify

        def verified(root):
            original(root)
            return digest((root / 'bundle-manifest.json').read_bytes())

        monkeypatch.setattr(adapter, 'verify', verified)
    result = transaction.apply(package)
    record = json.loads(transaction.journal.read_bytes())
    assert result['status'] == 'complete' and record['version'] == version
    assert 'core_manifest_sha256' not in record and 'native_binding_sha256' not in record
    assert transaction.recover() == 'complete'
    assert anchor.load().digest == package.release.sha256
    assert_preserved(setup_update)


@pytest.fixture
def target_producer():
    path = ROOT / 'packaging/windows_installer/create_update_target.py'
    spec = importlib.util.spec_from_file_location('owner_local_target_fixture', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_free_target_producer_to_authenticated_transaction_roundtrip(owner_case, target_producer):
    case = owner_case
    output = case.core.parent / 'produced-target'
    report = target_producer.create_update_target(case.core, '2' * 40, output, portable=True)
    target = output / report['target']
    raw = target.read_bytes()
    assert report['publisher_authority'] == 'NOT_PROVISIONED'
    assert report['native_update'] == 'NOT_RUN'
    assert report['transferred_native_runtime'] is False
    assert report['sha256'] == digest(raw) and report['bytes'] == len(raw)
    assert_original(case)
    with ZipFile(io.BytesIO(raw)) as zipped:
        assert set(zipped.namelist()) == set(manifest(case.core)['files']) | {'bundle-manifest.json'}
        assert {name: zipped.read(name) for name in zipped.namelist()} == inventory(case.core)
        assert not any(name.startswith('native-runtime/') for name in zipped.namelist())
    # Only the existing real TUF client gives this unsigned producer result
    # update authority. Ephemeral fixture keys are never a production release.
    case.publish(raw)
    result = case.tx.apply(case.package)
    assert result['status'] == 'complete'
    assert case.anchor.load().digest == digest(raw)
    assert inventory(case.tx.installed / 'native-runtime') == case.catalog.payloads
    assert target.read_bytes() == raw
    assert_preserved(case.data)


def test_native_containing_local_installation_cannot_be_exported_as_an_update(owner_case, target_producer):
    case = owner_case
    output = case.core.parent / 'refused-target'
    with pytest.raises(ValueError, match='native|runtime|transfer'):
        target_producer.create_update_target(case.tx.installed, '1' * 40, output, portable=True)
    assert not output.exists()
    assert_original(case)


def test_live_application_child_excludes_update_until_its_real_lease_is_released(owner_case, source_child_env):
    case = owner_case
    code = (
        'import json, os, sys\nfrom pathlib import Path\n'
        'from carr_library import installation_lease as leases\n'
        'with leases.application_lease([], prefix=Path(sys.argv[1])):\n'
        ' print(json.dumps({"pid":os.getpid(),"origin":str(Path(leases.__file__).resolve())}),flush=True)\n'
        ' sys.stdin.read(1)\n'
    )
    child = subprocess.Popen([sys.executable, '-B', '-u', '-c', code,
                              str(case.tx.installed / '.venv')],
        env=source_child_env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, cwd=case.core.parent)
    ready = queue.Queue()
    threading.Thread(target=lambda: ready.put(child.stdout.readline()), daemon=True).start()
    try:
        # A bounded handshake proves the other process acquired its real OS
        # lease before the update is attempted; no arbitrary sleep orders it.
        line = ready.get(timeout=10)
        assert line, 'The fixture child exited before acquiring its application lease.'
        message = json.loads(line)
        assert message['pid'] == child.pid != os.getpid()
        assert message['origin'] == str(Path(leases.__file__).resolve())
        with pytest.raises((TrustError, RuntimeError), match='Close Resonance|running|busy|lease'):
            case.tx.apply(case.package)
        assert not list(case.tx.work.glob('stage-*'))
        assert case.adapter.activations == 0
        assert_original(case)
    finally:
        try:
            _, stderr = child.communicate(input='\n', timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate(timeout=10)
            pytest.fail('The owned application fixture did not release its lease and exit.')
        assert child.returncode == 0, stderr
    assert case.tx.apply(case.package)['status'] == 'complete'
    assert case.adapter.activations == 1
    assert_preserved(case.data)


def crash_after_activation(case, monkeypatch):
    original = case.adapter.activate

    def interrupted(root, release):
        original(root, release)
        raise PowerLoss()

    with monkeypatch.context() as crash:
        crash.setattr(case.adapter, 'activate', interrupted)
        with pytest.raises(PowerLoss):
            case.tx.apply(case.package)
    assert (case.tx.installed / '.venv/.installation-complete').is_file()
    assert case.anchor.load() == case.initial_anchor


def test_ready_b_cannot_launch_after_updater_death_until_checked_recovery(owner_case, monkeypatch):
    case = owner_case
    crash_after_activation(case, monkeypatch)
    with pytest.raises(RuntimeError, match='pending|maintenance|recovery'):
        with leases.application_lease([], prefix=case.tx.installed / '.venv'):
            pytest.fail('A ready environment is not a committed update.')
    assert restarted(case).recover() == 'rolled-back'
    with leases.application_lease([], prefix=case.tx.installed / '.venv'):
        assert_original(case)


def test_pending_owner_update_with_missing_journal_requires_recovery_evidence(owner_case, monkeypatch):
    case = owner_case
    crash_after_activation(case, monkeypatch)
    retained = case.tx.journal.with_name('retained-activation.json')
    case.tx.journal.rename(retained)
    try:
        with pytest.raises(RuntimeError, match='pending|maintenance|recovery'):
            with leases.application_lease([], prefix=case.tx.installed / '.venv'):
                pytest.fail('Losing the recovery journal cannot admit ordinary launch.')
        with pytest.raises((TrustError, RuntimeError, ValueError), match='journal|recovery'):
            restarted(case).recover()
        assert case.anchor.load() == case.initial_anchor
        assert_preserved(case.data)
    finally:
        retained.rename(case.tx.journal)
    assert restarted(case).recover() == 'rolled-back'
    assert_original(case)


def test_owner_update_cannot_rebind_recovery_to_an_unrelated_workspace(owner_case):
    case = owner_case
    case.tx.apply(case.package)
    other = UpdateTransaction(case.tx.app, case.tx.installed, case.tx.work.parent / 'other-updates',
        case.tx.policy, case.anchor, case.adapter, idle_lease=idle, clock=case.tx.clock)
    before_attempt = inventory(case.tx.installed)
    with pytest.raises((TrustError, RuntimeError, ValueError), match='journal|workspace'):
        other.recover()
    assert inventory(case.tx.installed) == before_attempt
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert_preserved(case.data)


def test_existing_three_argument_host_helper_uses_only_the_trusted_snapshot(owner_case):
    case = owner_case
    name = 'tools/native-setup/add_native_runtime.py'
    raw = (case.tx.installed / name).read_bytes()
    assert raw.count(b'def attach_runtime(') == 1
    # Exercise the shipped three-argument interface and its relative installer
    # lookup. The native attach implementation remains the actual trusted code;
    # the proposed B helper still raises immediately if anything executes it.
    legacy = raw.replace(b'def attach_runtime(', b'def _attach_runtime(', 1)
    legacy += (b'\ndef attach_runtime(bundle, runtime, output):\n'
               b'    return _attach_runtime(bundle, runtime, output)\n')
    reseal_file(case.tx.installed, name, legacy)
    case.previous = inventory(case.tx.installed)
    case.anchor.value = Anchor(1, digest(archive(case.tx.installed)), case.initial_anchor.max_utc)
    case.initial_anchor = case.anchor.load()
    path_before = list(sys.path)
    assert case.tx.apply(case.package)['status'] == 'complete'
    assert sys.path == path_before
    assert inventory(case.tx.installed / 'native-runtime') == case.catalog.payloads
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert_preserved(case.data)


@pytest.mark.parametrize('arguments,opt_in,allowed', [
    (['--self-test'], True, True), ([], True, False),
    (['--self-test', '--desktop'], True, False), (['--self-test'], False, False),
], ids=['exact-primary-self-test', 'ordinary-launch', 'extra-option', 'secondary-entrypoint'])
def test_owner_exclusive_lease_has_only_the_exact_bootstrap_exception(owner_case, monkeypatch,
                                                                      arguments, opt_in, allowed):
    case = owner_case
    crash_after_activation(case, monkeypatch)
    with leases.owner_local_lease(case.tx.installed, exclusive=True):
        context = leases.application_lease(arguments, prefix=case.tx.installed / '.venv',
                                           allow_bootstrap_self_test=opt_in)
        if allowed:
            with context:
                assert (case.tx.installed / '.venv/.installation-complete').is_file()
        else:
            with pytest.raises(RuntimeError, match='Close Resonance|pending|maintenance'):
                with context:
                    pytest.fail('A maintenance lease admitted an ordinary application.')
        # Entering the exact bootstrap exception never releases the owner lock.
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with leases.owner_local_lease(case.tx.installed):
                pytest.fail('The exclusive native lease was lost.')
    assert restarted(case).recover() == 'rolled-back'
    assert_original(case)


def native_factory_boundary(monkeypatch, *, platform='nt'):
    # Replace only this module's OS selector. Changing global os.name on POSIX
    # would also change pathlib's class selection and would not model Windows.
    monkeypatch.setattr(owner_updates, 'os', SimpleNamespace(**(vars(os) | {'name': platform})))


def test_external_factory_requires_native_windows_before_protected_or_program_changes(owner_case, monkeypatch):
    case = owner_case
    native_factory_boundary(monkeypatch, platform='posix')
    with pytest.raises(TrustError, match='native Windows'):
        owner_updates.owner_local_transaction(case.tx.app, case.tx.installed, case.tx.work,
            case.tx.policy, case.anchor, installer_verify())
    assert_original(case)


@pytest.mark.parametrize('location', ['executable', 'prefix', 'module'])
def test_external_factory_cannot_run_from_the_program_it_would_replace(owner_case, monkeypatch, location):
    case = owner_case
    native_factory_boundary(monkeypatch)
    if location == 'module':
        monkeypatch.setattr(owner_updates, '__file__', str(case.tx.installed / 'module.py'))
    else:
        values = vars(sys) | {location: str(case.tx.installed / ('.venv/python.exe' if location == 'executable' else '.venv'))}
        monkeypatch.setattr(owner_updates, 'sys', SimpleNamespace(**values))
    with pytest.raises(TrustError, match='external host'):
        owner_updates.owner_local_transaction(case.tx.app, case.tx.installed, case.tx.work,
            case.tx.policy, case.anchor, installer_verify())
    assert_original(case)


def test_host_verifier_checks_reviewed_bytes_before_import(owner_case):
    case = owner_case
    path = case.core.parent / 'host-verifier.py'
    executed = case.core.parent / 'unreviewed-host-executed'
    raw = (ROOT / 'packaging/install_windows.py').read_bytes()
    path.write_bytes(raw)
    verifier = owner_updates.trusted_installer_verifier(path, digest(raw))
    verifier(case.tx.installed)
    path.write_text('from pathlib import Path\nPath(' + repr(str(executed)) + ').touch()\n', encoding='utf-8')
    with pytest.raises(TrustError, match='changed after review'):
        owner_updates.trusted_installer_verifier(path, digest(raw))
    assert not executed.exists()
    assert_original(case)


@pytest.fixture
def owner_cli(owner_case, repository, monkeypatch):
    from carr_library.security import anchors, __main__ as cli
    case = owner_case
    created = []

    class ProcessBoundary(FixtureOwnerAdapter):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    def protected(reference, binding, *, product, profile_id):
        assert (reference, binding, product, profile_id) == (
            'carr/provider/synthetic-owner/anchor', 'a' * 64, case.tx.policy.product, 'synthetic-owner')
        return case.anchor

    native_factory_boundary(monkeypatch)
    monkeypatch.setattr(owner_updates, 'OwnerLocalWindowsBundleAdapter', ProcessBoundary)
    monkeypatch.setattr(anchors, 'WindowsVaultAnchor', protected)
    bootstrap = case.core.parent / 'reviewed-bootstrap.json'
    bootstrap.write_bytes(case.tx.policy.bootstrap)
    verifier = ROOT / 'packaging/install_windows.py'
    common = ['--bootstrap', str(bootstrap), '--bootstrap-sha256', digest(bootstrap.read_bytes()),
        '--product', case.tx.policy.product, '--channel', case.tx.policy.channel,
        '--current-build', '1', '--cache', str(case.core.parent / 'cli-cache'),
        '--program', str(case.tx.installed), '--data-dir', str(case.tx.app.root),
        '--work', str(case.tx.work), '--profile-id', 'synthetic-owner',
        '--anchor-reference', 'carr/provider/synthetic-owner/anchor', '--anchor-binding', 'a' * 64,
        '--trusted-installer', str(verifier), '--trusted-installer-sha256', digest(verifier.read_bytes())]
    apply = ['apply-update', *common, '--repository', str(repository.root), '--target', repository.target_path,
             '--reviewed-sha256', case.package.release.sha256]
    return SimpleNamespace(main=cli.main, apply=apply, recover=['recover-update', *common], created=created)


def test_existing_cli_dispatches_actual_tuf_admission_and_owner_recovery(owner_case, owner_cli, capsys):
    case = owner_case
    assert owner_cli.main(owner_cli.apply) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'complete' and result['source_commit'] == '2' * 40
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert sum(adapter.activations for adapter in owner_cli.created) == 1
    assert owner_cli.main(owner_cli.recover) == 0
    assert json.loads(capsys.readouterr().out) == {'status': 'complete'}
    assert sum(adapter.activations for adapter in owner_cli.created) == 1
    assert inventory(case.tx.installed / 'native-runtime') == case.catalog.payloads
    assert_preserved(case.data)


def test_cli_cannot_substitute_an_unreviewed_target_digest(owner_case, owner_cli, capsys):
    case = owner_case
    args = list(owner_cli.apply)
    args[args.index('--reviewed-sha256') + 1] = 'f' * 64
    assert owner_cli.main(args) == 2
    assert 'failed' in capsys.readouterr().err
    assert not case.tx.journal.exists()
    assert all(adapter.activations == 0 for adapter in owner_cli.created)
    assert_original(case)


def test_cli_does_not_provision_or_reset_a_missing_protected_anchor(owner_case, owner_cli, monkeypatch, capsys):
    case = owner_case
    initial = case.anchor.load()

    def unavailable():
        raise TrustError('Synthetic missing protected anchor; no provisioning fallback.')

    with monkeypatch.context() as missing:
        missing.setattr(case.anchor, 'load', unavailable)
        assert owner_cli.main(owner_cli.apply) == 2
    assert 'failed' in capsys.readouterr().err
    assert owner_cli.created == []
    assert case.anchor.load() == initial
    assert not case.tx.journal.exists()
    assert_original(case)


@pytest.fixture
def audio_owner_case(owner_case, monkeypatch):
    """Keep real TUF and update transactions; only native executables are inert."""
    case = owner_case
    lock = 'tools/audio-setup/audio-runtime/source-lock.json'
    lock_raw = (ROOT / 'packaging/audio-runtime/source-lock.json').read_bytes()
    for root in (case.tx.installed, case.core):
        (root / lock).parent.mkdir(parents=True)
        reseal_file(root, lock, lock_raw)
    # This B becomes the trusted host for a second update. Existing fixture
    # tests still poison proposed helpers to prove they are never run early.
    for name in ('install_windows', 'add_native_runtime'):
        reseal_file(case.core, 'tools/native-setup/' + name + '.py',
                    (ROOT / 'packaging' / (name + '.py')).read_bytes())
    case.previous = inventory(case.tx.installed)
    case.anchor.value = Anchor(1, digest(archive(case.tx.installed)), case.initial_anchor.max_utc)
    case.initial_anchor = case.anchor.load()
    root = case.tx.installed.parent
    target = root / 'audio/runtime'
    target.mkdir(parents=True)
    members = {}
    for name in ('ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe', 'FFmpeg-LICENSE.txt'):
        raw = ('Inert audio update fixture: ' + name).encode()
        (target / name).write_bytes(raw)
        members[name] = ('synthetic/' + name, len(raw), digest(raw))
    monkeypatch.setattr(audio_runtime, 'ARCHIVE_MEMBERS', members)
    (target / 'ffmpeg-runtime.json').write_bytes(json_bytes(dict(schema=1,
        archive_sha256=audio_runtime.FFMPEG_ARCHIVE_SHA256,
        source_commit=audio_runtime.FFMPEG_SOURCE_COMMIT,
        files={name: {'bytes': row[1], 'sha256': row[2]} for name, row in members.items()})))
    receipt = root / 'local-install-receipt.json'
    receipt.write_bytes(json_bytes(dict(schema=1, status='PASS', installation='PASS', audio='PASS',
        bundle=str(case.tx.installed), source_commit='1' * 40,
        installed_manifest_sha256=digest(case.previous['bundle-manifest.json']),
        installed_python=str(case.tx.installed / '.venv/Scripts/python.exe'),
        audio_runtime=str(target), ffmpeg=str(target / 'ffmpeg.exe'),
        audio_archive_sha256=audio_runtime.FFMPEG_ARCHIVE_SHA256,
        audio_source_commit=audio_runtime.FFMPEG_SOURCE_COMMIT)))
    case.audio_receipt, case.audio_target = receipt, target
    case.audio_original = receipt.read_bytes()
    case.audio_inventory = inventory(target)
    monkeypatch.setattr(audio_runtime, 'sys',
                        SimpleNamespace(platform='win32', prefix=str(case.tx.installed / '.venv')))
    monkeypatch.delenv('CARR_FFMPEG', raising=False)
    assert audio_runtime.local_setup_ffmpeg() == target / 'ffmpeg.exe'
    case.publish()
    return case


def assert_audio_unchanged(case):
    assert case.audio_receipt.read_bytes() == case.audio_original
    assert inventory(case.audio_target) == case.audio_inventory
    assert audio_runtime.local_setup_ffmpeg() == case.audio_target / 'ffmpeg.exe'
    assert_preserved(case.data)


def audio_proof(case):
    state = leases.owner_local_state(case.tx.installed)
    assert state['schema'] == 2 and state['state'] == 'ready'
    path = leases.owner_local_audio_path(case.tx.installed, state['transaction'])
    raw = path.read_bytes()
    assert digest(raw) == state['audio_successor_sha256']
    return path, raw, json.loads(raw)


def test_audio_receipt_survives_real_authenticated_owner_update_and_terminal_retry(audio_owner_case):
    case = audio_owner_case
    assert case.tx.apply(case.package)['status'] == 'complete'
    path, raw, proof = audio_proof(case)
    record = json.loads(case.tx.journal.read_bytes())
    native_proof = case.tx.work / ('native-binding-' + record['transaction'] + '.json')
    assert proof['preparation'] == json.loads(native_proof.read_bytes())
    assert proof['native_binding_sha256'] == record['native_binding_sha256']
    assert proof['source_commit'] == '2' * 40
    assert proof['manifest_sha256'] == digest((case.tx.installed / 'bundle-manifest.json').read_bytes())
    assert proof['receipt_source_commit'] == '1' * 40 and proof['phase'] == 'complete'
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert_audio_unchanged(case)
    processes = list(case.adapter.processes)
    assert restarted(case).recover() == 'complete'
    assert path.read_bytes() == raw and case.adapter.processes == processes
    assert_audio_unchanged(case)


@pytest.mark.parametrize('fault', ['health', 'anchor-store', 'old-moved', 'new-active'])
def test_audio_first_rollback_restores_legacy_a_without_schema_upgrade(audio_owner_case, monkeypatch, fault):
    case = audio_owner_case
    if fault in ('old-moved', 'new-active'):
        crash_between_moves(case, monkeypatch, fault)
        assert restarted(case).recover() == 'rolled-back'
    else:
        if fault == 'health':
            case.adapter.fail_health = True
        else:
            case.anchor.fail = True
        with pytest.raises(TrustError, match='health|protected-store'):
            case.tx.apply(case.package)
    assert_original(case)
    assert_audio_unchanged(case)
    state = leases.owner_local_state(case.tx.installed)
    assert state['schema'] == 1 and state['state'] == 'ready'
    assert not list(leases.owner_local_control(case.tx.installed).glob('audio-successor-*.json'))
    assert restarted(case).recover() == 'rolled-back'
    with leases.application_lease([], prefix=case.tx.installed / '.venv'):
        assert_audio_unchanged(case)


@pytest.mark.parametrize('point', ['before-ready', 'after-ready'])
def test_audio_publication_interruption_recovers_idempotently_after_protected_commit(
        audio_owner_case, monkeypatch, point):
    case = audio_owner_case
    publish = owner_updates.owner_local_phase

    def interrupted(*args, **kwargs):
        if args[2]['phase'] == 'complete':
            if point == 'after-ready':
                publish(*args, **kwargs)
            raise PowerLoss()
        return publish(*args, **kwargs)

    with monkeypatch.context() as crash:
        crash.setattr(owner_updates, 'owner_local_phase', interrupted)
        with pytest.raises(PowerLoss):
            case.tx.apply(case.package)
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert case.adapter.activations == 1
    proof, = leases.owner_local_control(case.tx.installed).glob('audio-successor-*.json')
    raw = proof.read_bytes()
    if point == 'before-ready':
        assert leases.owner_local_state(case.tx.installed)['state'] == 'pending'
        with pytest.raises(ValueError, match='pending'):
            audio_runtime.local_setup_ffmpeg()
        with pytest.raises(RuntimeError, match='pending'):
            with leases.application_lease([], prefix=case.tx.installed / '.venv'):
                pytest.fail('Unpublished readiness must not admit an ordinary launch.')
    else:
        assert_audio_unchanged(case)
    processes = list(case.adapter.processes)
    assert restarted(case).recover() == 'complete'
    assert case.adapter.activations == 1 and case.adapter.processes == processes
    assert proof.read_bytes() == raw
    assert_audio_unchanged(case)


def test_audio_health_keeps_exact_bootstrap_exception_and_blocks_ordinary_launch(audio_owner_case, monkeypatch):
    case = audio_owner_case
    health = case.adapter.health
    observed = []

    def checked(root, release):
        assert leases.owner_local_state(root)['state'] == 'pending'
        with leases.application_lease(['--self-test'], prefix=root / '.venv',
                                      allow_bootstrap_self_test=True):
            assert health(root, release)
        with pytest.raises((RuntimeError, ValueError), match='Close Resonance|pending|maintenance'):
            with leases.application_lease([], prefix=root / '.venv'):
                pytest.fail('The precommit health process admitted an ordinary launch.')
        with pytest.raises(ValueError, match='pending'):
            audio_runtime.local_setup_ffmpeg()
        observed.append(True)
        return True

    monkeypatch.setattr(case.adapter, 'health', checked)
    assert case.tx.apply(case.package)['status'] == 'complete'
    assert observed == [True]
    with leases.application_lease([], prefix=case.tx.installed / '.venv'):
        assert_audio_unchanged(case)


@pytest.mark.parametrize('rollback', [False, True], ids=['complete-C', 'rollback-to-B'])
def test_audio_second_update_retains_original_a_receipt_and_current_successor(
        audio_owner_case, repository, tmp_path, rollback):
    case = audio_owner_case
    assert case.tx.apply(case.package)['status'] == 'complete'
    first_path, first_raw, first_proof = audio_proof(case)
    b_inventory, b_anchor = inventory(case.tx.installed), case.anchor.load()
    core_c = tmp_path / 'proposed-core-C'
    core_fixture(core_c, '0.3.0', '3' * 40, case.catalog, proposed=True)
    lock = 'tools/audio-setup/audio-runtime/source-lock.json'
    (core_c / lock).parent.mkdir(parents=True)
    reseal_file(core_c, lock, (ROOT / 'packaging/audio-runtime/source-lock.json').read_bytes())
    repository.advance()
    candidate_raw = archive(core_c)
    repository.publish(candidate_raw, build=3)
    policy = repository.policy(current_build=2)
    client = LocalRepositoryClient(tmp_path / 'second-audio-update-cache', policy)
    review = client.check(repository.root, repository.target_path)
    package = client.download(repository.root, repository.target_path,
        reviewed_sha256=review.sha256, reviewed_release=review)
    tx = UpdateTransaction(case.tx.app, case.tx.installed, case.tx.work, policy,
        case.anchor, case.adapter, idle_lease=idle, clock=case.tx.clock)
    case.adapter.fail_health = rollback
    if rollback:
        with pytest.raises(TrustError, match='health'):
            tx.apply(package)
        assert inventory(case.tx.installed) == b_inventory and case.anchor.load() == b_anchor
    else:
        assert tx.apply(package)['status'] == 'complete'
        assert case.anchor.load().sequence == 3 and case.anchor.load().digest == digest(candidate_raw)
    second_path, second_raw, second_proof = audio_proof(case)
    assert first_path != second_path and first_path.read_bytes() == first_raw
    assert second_proof['source_commit'] == ('2' if rollback else '3') * 40
    assert second_proof['phase'] == ('rolled-back' if rollback else 'complete')
    assert second_proof['preparation']['local_audio']['snapshot']['previous_successor'] == {
        'transaction': first_proof['transaction'], 'sha256': digest(first_raw)}
    assert second_proof['receipt_source_commit'] == '1' * 40
    assert tx.recover() == ('rolled-back' if rollback else 'complete')
    assert second_path.read_bytes() == second_raw
    assert_audio_unchanged(case)


def test_changed_audio_requirement_refuses_before_moving_installed_program(audio_owner_case):
    case = audio_owner_case
    lock = 'tools/audio-setup/audio-runtime/source-lock.json'
    value = json.loads((case.core / lock).read_bytes())
    value['archive']['sha256'] = '0' * 64
    reseal_file(case.core, lock, json_bytes(value))
    case.publish()
    with pytest.raises(TrustError, match='audio source lock|audio pins'):
        case.tx.apply(case.package)
    assert not case.tx.journal.exists() and case.adapter.activations == 0
    assert_original(case)
    assert_audio_unchanged(case)


@pytest.mark.parametrize('target', ['receipt', 'runtime'])
def test_changed_retained_audio_after_preparation_never_gains_ready_admission(
        audio_owner_case, monkeypatch, target):
    case = audio_owner_case
    health = case.adapter.health

    def changed(root, release):
        result = health(root, release)
        path = case.audio_receipt if target == 'receipt' else case.audio_target / 'ffmpeg.exe'
        path.write_bytes(path.read_bytes() + b'changed after captured admission')
        return result

    monkeypatch.setattr(case.adapter, 'health', changed)
    with pytest.raises((TrustError, ValueError)):
        case.tx.apply(case.package)
    assert case.anchor.load() == case.initial_anchor
    assert inventory(case.tx.installed) == case.previous
    assert leases.owner_local_state(case.tx.installed)['state'] == 'pending'
    with pytest.raises((TrustError, ValueError)):
        restarted(case).recover()
    assert_preserved(case.data)


def test_existing_different_audio_successor_is_never_overwritten(audio_owner_case, monkeypatch):
    case = audio_owner_case
    publish = case.adapter._terminal_audio_successor
    planted = {}

    def occupied(installed, journal, record):
        if record['phase'] == 'complete':
            path = leases.owner_local_audio_path(installed, record['transaction'])
            planted['path'] = path
            path.write_bytes(b'Occupied by a different proof; must remain unchanged.')
        return publish(installed, journal, record)

    with monkeypatch.context() as collision:
        collision.setattr(case.adapter, '_terminal_audio_successor', occupied)
        with pytest.raises(TrustError, match='different audio successor'):
            case.tx.apply(case.package)
    assert planted['path'].read_bytes() == b'Occupied by a different proof; must remain unchanged.'
    assert case.anchor.load().digest == digest(case.archive_raw)
    assert leases.owner_local_state(case.tx.installed)['state'] == 'pending'
    with pytest.raises(TrustError, match='different audio successor'):
        restarted(case).recover()
    assert case.adapter.activations == 1
    assert_preserved(case.data)


def test_changed_published_audio_proof_blocks_launch_and_recovery(audio_owner_case):
    case = audio_owner_case
    assert case.tx.apply(case.package)['status'] == 'complete'
    path, raw, _ = audio_proof(case)
    path.write_bytes(raw + b' ')
    before, processes = inventory(case.tx.installed), list(case.adapter.processes)
    with pytest.raises(ValueError, match='successor changed'):
        with leases.application_lease([], prefix=case.tx.installed / '.venv'):
            pytest.fail('A changed terminal proof admitted an ordinary application.')
    with pytest.raises(ValueError, match='successor changed'):
        restarted(case).recover()
    assert inventory(case.tx.installed) == before and case.adapter.processes == processes
    assert case.audio_receipt.read_bytes() == case.audio_original
    assert_preserved(case.data)



def test_native_probe_signs_distinct_b_and_c_with_one_ephemeral_root(owner_case, tmp_path):
    case = owner_case
    path = ROOT / 'scripts/windows_managed_update_smoke.py'
    spec = importlib.util.spec_from_file_location('owner_audio_two_target_fixture', path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    core_c = tmp_path / 'native-probe-core-C'
    core_fixture(core_c, '0.3.0', '3' * 40, case.catalog, proposed=True)
    archive_c = tmp_path / 'native-probe-C.zip'
    archive_c.write_bytes(archive(core_c))
    repository_root = tmp_path / 'native-probe-two-targets'
    policy = helper._repository(repository_root, case.package.path,
        dict(application_version='0.2.0', source_commit='2' * 40),
        target_name='B.zip', successor=(archive_c,
            dict(application_version='0.3.0', source_commit='3' * 40), 'C.zip'))
    client = LocalRepositoryClient(tmp_path / 'native-probe-B-cache', policy)
    reviewed_b = client.check(repository_root, 'B.zip')
    downloaded_b = client.download(repository_root, 'B.zip',
        reviewed_sha256=reviewed_b.sha256, reviewed_release=reviewed_b)
    assert downloaded_b.path.read_bytes() == case.archive_raw
    assert reviewed_b.build == 2 and reviewed_b.source_commit == '2' * 40
    current_policy = replace(policy, current_build=2)
    successor_client = LocalRepositoryClient(tmp_path / 'native-probe-C-cache', current_policy)
    reviewed_c = successor_client.check(repository_root, 'C.zip')
    downloaded_c = successor_client.download(repository_root, 'C.zip',
        reviewed_sha256=reviewed_c.sha256, reviewed_release=reviewed_c)
    assert downloaded_c.path.read_bytes() == archive_c.read_bytes()
    assert reviewed_c.build == 3 and reviewed_c.source_commit == '3' * 40
    assert current_policy.bootstrap == policy.bootstrap
    assert current_policy.bootstrap_sha256 == policy.bootstrap_sha256
    with pytest.raises(TrustError, match='rollback|newer|build|version'):
        successor_client.check(repository_root, 'B.zip')

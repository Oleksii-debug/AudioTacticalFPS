"""Synthetic signed targets and real managed filesystem/lease recovery.

The setup executable, registry and bootstrap are explicit public fixtures.
These tests do not claim native Inno execution, signing authority or NVDA.
"""
import base64
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.installation_lease import application_lease, installation_lease
from carr_library.library_backup import restore_backup
from carr_library.managed_installation import decode_proof, encode_proof, PROOF_FILE, PROOF_SCHEMA
from carr_library.security._files import TrustError, atomic_write, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.managed_installation import (
    ManagedUpdateTransaction, WindowsManagedSetupAdapter, setup_receipt, UNINSTALL_FILES)
from carr_library.security.updates import LocalRepositoryClient
from carr_library.security.windows_registration import LINKS, validate_snapshot

from .conftest import MemoryAnchor, idle


ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = _load('managed_upgrade_test_builder', ROOT / 'packaging/windows_installer/build_setup.py')
maintenance = builder.maintenance
target_builder = _load('managed_upgrade_target_builder', ROOT / 'packaging/windows_installer/create_update_target.py')


def _payload(root, version, commit):
    root.mkdir()
    for name in ('install.lock', 'Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd',
                 'README.txt', 'runtime/python.exe', 'runtime/Lib/os.py',
                 'ResearchLibrary.exe', 'native-launcher-build.json'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('SYNTHETIC NONEXECUTABLE ' + version + ': ' + name).encode())
    (root / 'version.txt').write_text(version)
    (root / 'install_windows.py').write_bytes((ROOT / 'packaging/install_windows.py').read_bytes())
    wheels = root / 'wheelhouse'
    wheels.mkdir()
    with ZipFile(wheels / ('universal_research_library-' + version + '-py3-none-any.whl'), 'w') as archive:
        archive.writestr('universal_research_library-' + version + '.dist-info/METADATA',
            'Metadata-Version: 2.3\nName: universal-research-library\nVersion: ' + version + '\n')
        for name in ('installation_lease.py', '__main__.py'):
            archive.writestr('carr_library/' + name, (ROOT / 'src/carr_library' / name).read_bytes())
    files = {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
             for path in root.rglob('*') if path.is_file()}
    raw = json_bytes(dict(schema=1, target='win_amd64', bundled_python=True,
                         bundled_launcher=True, source_commit=commit, files=files))
    (root / 'bundle-manifest.json').write_bytes(raw)
    return sha256(raw).hexdigest()


def _bootstrap(program):
    scripts = program / '.venv/Scripts'
    scripts.mkdir(parents=True)
    (scripts / 'python.exe').write_bytes(b'SYNTHETIC interpreter; never executed')
    (program / '.venv/pyvenv.cfg').write_bytes(b'SYNTHETIC environment')
    (program / '.venv/.installation-complete').write_bytes(b'')


class FixtureRegistration:
    """Actual bounded files stand in for registry/shortcuts, not a production fallback."""
    def __init__(self, root, directory):
        self.root, self.directory = root, directory
        directory.mkdir()
        self.path = directory / 'registration.json'
        self.menu_root = directory / 'menu'
        self.menu_root.mkdir()
        self.write('3.1.0')

    def write(self, version):
        values = {
            'InstallLocation': {'type': 1, 'value': str(self.root)},
            'DisplayName': {'type': 1, 'value': 'Resonance'},
            'DisplayVersion': {'type': 1, 'value': version},
            'ModifyPath': {'type': 1, 'value': '"' + str(self.root / 'maintenance/ResonanceSetup.exe') + '"'},
            'UninstallString': {'type': 1, 'value': '"' + str(self.root / 'unins000.exe') + '"'},
            'UnrelatedUserNote': {'type': 1, 'value': 'Retain this exact metadata'},
        }
        atomic_write(self.path, json_bytes(values))
        for name in LINKS:
            atomic_write(self.menu_root / name, ('Synthetic shortcut ' + version + ': ' + name).encode())

    def snapshot(self, root, *, allow_partial=False):
        assert root == self.root
        if not allow_partial:
            assert self.path.is_file() and self.menu_root.is_dir()
        value = dict(schema=1, root=str(root), menu_root=str(self.menu_root),
            registry_present=self.path.is_file(),
            values=json.loads(self.path.read_bytes()) if self.path.is_file() else {},
            shortcuts={name: (base64.b64encode((self.menu_root / name).read_bytes()).decode('ascii')
                             if (self.menu_root / name).is_file() else None) for name in LINKS})
        return validate_snapshot(value, root)

    def health(self, root, release):
        value = self.snapshot(root)
        return value['values']['DisplayVersion']['value'] == release.version

    def restore(self, root, value):
        validate_snapshot(value, root)
        assert value['menu_root'] == str(self.menu_root)
        atomic_write(self.path, json_bytes(value['values']))
        self.menu_root.mkdir(exist_ok=True)
        for name, content in value['shortcuts'].items():
            atomic_write(self.menu_root / name, base64.b64decode(content, validate=True))


class FixtureSetupAdapter(WindowsManagedSetupAdapter):
    def __init__(self, root, registration, payload):
        super().__init__(maintenance, registration=registration)
        self.root, self.payload = root, payload
        self.failure = None
        self.started = 0
        self.bundle.health = self._fixture_health

    def _fixture_health(self, program, release):
        maintenance.verifier.verify(program)
        assert json.loads((program / 'bundle-manifest.json').read_bytes())['source_commit'] == release.source_commit
        assert (program / 'version.txt').read_text() == release.version
        return self.failure != 'health'

    def activate(self, root, stage, release, proof_file, proof_sha256, owner, cancelled):
        receipt = setup_receipt(stage, release)
        owner.check(root, True)
        assert not cancelled()
        self.started += 1
        # A separately opened app lease cannot start during the entire setup.
        with pytest.raises(RuntimeError):
            with installation_lease(root):
                pytest.fail('A running application entered an exclusive update.')

        def runner(program):
            if self.failure == 'bootstrap':
                (program / 'retained-incomplete.txt').write_text('Retain failed B bytes')
                raise RuntimeError('synthetic bootstrap failure')
            _bootstrap(program)

        if self.failure == 'after-old-move':
            proof = decode_proof(Path(proof_file).read_bytes(), proof_sha256)
            previous = Path(proof_file).parent
            maintenance.set_marker(root, 'updating', receipt['bundle_manifest_sha256'], receipt['setup_sha256'])
            (root / 'app').rename(previous / 'app')
            raise RuntimeError('synthetic loss immediately after retaining old app')

        maintenance.upgrade(self.payload, root, receipt['bundle_manifest_sha256'], receipt['setup_sha256'],
            proof_file=proof_file, proof_sha256=proof_sha256, owner=owner,
            setup_source=stage / 'ResonanceSetup.exe', runner=runner)
        for name in UNINSTALL_FILES:
            (root / name).write_bytes(('B wrapper is deliberately longer than the A bytes: ' + name).encode())
        self.registration.write(release.version)
        if self.failure == 'missing-wrapper':
            self.registration.path.unlink()
            for path in self.registration.menu_root.iterdir():
                path.unlink()
            self.registration.menu_root.rmdir()
            raise RuntimeError('synthetic interruption while the Inno wrapper is absent')
        if self.failure == 'wrapper':
            raise RuntimeError('synthetic interruption after wrapper changes')


@pytest.fixture
def managed(tmp_path, repository, clock):
    payload_a, payload_b = tmp_path / 'payload-A', tmp_path / 'payload-B'
    hash_a = _payload(payload_a, '3.1.0', '1' * 40)
    hash_b = _payload(payload_b, '3.2.0', '2' * 40)
    setup_a = tmp_path / 'setup-A.exe'
    setup_a.write_bytes(b'SYNTHETIC setup A; never execute')
    root = tmp_path / 'Installed Resonance Ω'
    maintenance.install(payload_a, root, hash_a, maintenance.sha(setup_a),
                        runner=_bootstrap, setup_source=setup_a)
    for name in UNINSTALL_FILES:
        (root / name).write_bytes(('A:' + name).encode())
    registration = FixtureRegistration(root, tmp_path / 'synthetic-registration')
    before_wrapper = registration.snapshot(root)
    before_uninstall = {name: (root / name).read_bytes() for name in UNINSTALL_FILES}
    old_owner, old_marker = (root / maintenance.OWNER).read_bytes(), (root / maintenance.MARKER).read_bytes()
    old_files = maintenance.inventory(root / 'app')
    prepared = tmp_path / 'prepared-B'
    receipt = builder.prepare(payload_b, prepared, manifest_sha256=hash_b)
    setup_b = b'SYNTHETIC setup B; selected through actual TUF, never executed'
    receipt.update(status='BUILT_NOT_INSTALLED', setup_sha256=sha256(setup_b).hexdigest(),
                   setup_bytes=len(setup_b), toolchain={'synthetic_fixture': True})
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('ResonanceSetup.exe', setup_b)
        archive.writestr('setup-build.json', json_bytes(receipt))
    repository.publish(buffer.getvalue(), custom={'version': '3.2.0'})
    policy = repository.policy()
    client = LocalRepositoryClient(tmp_path / 'update-cache', policy)
    review = client.check(repository.root, repository.target_path)
    package = client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    app = LibraryApp(tmp_path / 'research')
    workspace = app.create_workspace('Preserve original research')
    book = app.add_text(workspace, 'Original source', 'Exact Ukrainian text. Незмінне джерело.')
    anchor = MemoryAnchor(Anchor(1, 'a' * 64, clock.now))
    pending_anchor = MemoryAnchor()
    adapter = FixtureSetupAdapter(root, registration, prepared / 'payload')
    tx = ManagedUpdateTransaction(app, root, tmp_path / 'update-work', policy,
                                  anchor, adapter, pending_anchor=pending_anchor, idle_lease=idle, clock=clock)
    return SimpleNamespace(root=root, app=app, workspace=workspace, book=book, tx=tx, adapter=adapter,
        package=package, anchor=anchor, pending_anchor=pending_anchor, registration=registration,
        hash_a=hash_a, hash_b=hash_b,
        before_wrapper=before_wrapper, before_uninstall=before_uninstall, old_owner=old_owner,
        old_marker=old_marker, old_files=old_files, prepared=prepared, receipt=receipt)


def _assert_original(data):
    assert maintenance.inventory(data.root / 'app') == data.old_files
    assert (data.root / maintenance.OWNER).read_bytes() == data.old_owner
    assert (data.root / maintenance.MARKER).read_bytes() == data.old_marker
    assert data.registration.snapshot(data.root) == data.before_wrapper
    assert {name: (data.root / name).read_bytes() for name in UNINSTALL_FILES} == data.before_uninstall
    assert data.anchor.load().sequence == 1
    assert data.app.search(data.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def test_signed_managed_a_to_b_preserves_full_wrapper_and_usable_repair_uninstall(managed, tmp_path):
    d = managed
    result = d.tx.apply(d.package)
    assert result['status'] == 'complete' and result['layout'] == 'standard-setup'
    assert d.anchor.load().sequence == 2 and maintenance.marker(d.root)['state'] == 'complete'
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    previous = Path(result['previous'])
    assert maintenance.inventory(previous / 'app') == d.old_files
    assert (previous / maintenance.OWNER).read_bytes() == d.old_owner
    assert (previous / maintenance.MARKER).read_bytes() == d.old_marker
    assert {name: (previous / 'wrapper' / name).read_bytes() for name in UNINSTALL_FILES} == d.before_uninstall
    restored = LibraryApp(restore_backup(Path(result['backup']), tmp_path / 'restored', result['backup_sha256']))
    assert restored.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    marker = maintenance.marker(d.root)
    maintenance.check(d.root, marker['bundle_sha256'], marker['setup_sha256'])
    repaired = maintenance.install(d.prepared / 'payload', d.root, marker['bundle_sha256'],
                                   marker['setup_sha256'], runner=_bootstrap)
    assert repaired['operation'] == 'repair'
    maintenance.uninstall(d.root, marker['bundle_sha256'], marker['setup_sha256'])
    assert not (d.root / 'app').exists()
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


@pytest.mark.parametrize('failure', ['bootstrap', 'wrapper', 'missing-wrapper', 'health', 'anchor'])
def test_failed_managed_activation_restores_all_of_a_without_retargeting_data(managed, failure):
    d = managed
    if failure == 'anchor':
        d.anchor.fail = True
    else:
        d.adapter.failure = failure
    with pytest.raises((TrustError, RuntimeError)):
        d.tx.apply(d.package)
    _assert_original(d)
    record = json.loads(d.tx.journal.read_bytes())
    assert record['phase'] == 'rolled-back'
    _, previous, failed = d.tx._paths(record)
    assert (previous / PROOF_FILE).is_file()
    assert (failed / 'app').is_dir()
    assert (failed / 'maintenance/ResonanceSetup.exe').is_file()
    assert d.tx.recover() == 'rolled-back'


def test_running_application_prevents_managed_update_before_any_app_changes(managed):
    d = managed
    with installation_lease(d.root):
        with pytest.raises(RuntimeError, match='Close Resonance'):
            d.tx.apply(d.package)
    _assert_original(d)
    assert d.adapter.started == 0 and not d.tx.journal.exists()


def test_changed_program_or_uninstall_snapshot_is_not_silently_overwritten(managed):
    d = managed
    foreign = d.root / 'app/retained-notes.txt'
    foreign.write_bytes(b'Unowned user note')
    with pytest.raises(TrustError, match='Repair'):
        d.tx.apply(d.package)
    assert foreign.read_bytes() == b'Unowned user note'
    assert d.adapter.started == 0 and d.anchor.load().sequence == 1


def test_recovery_reopens_missing_app_gap_and_restores_original_wrapper(managed, monkeypatch):
    d = managed
    d.adapter.failure = 'after-old-move'
    rollback = d.tx._rollback
    monkeypatch.setattr(d.tx, '_rollback', lambda *args: (_ for _ in ()).throw(RuntimeError('synthetic stopped recovery')))
    with pytest.raises(RuntimeError, match='stopped recovery'):
        d.tx.apply(d.package)
    assert not (d.root / 'app').exists()
    assert maintenance.marker(d.root)['state'] == 'updating'
    monkeypatch.setattr(d.tx, '_rollback', rollback)
    reopened = ManagedUpdateTransaction(d.app, d.root, d.tx.work, d.tx.policy, d.anchor, d.adapter,
                                        pending_anchor=d.pending_anchor, idle_lease=idle, clock=d.tx.clock)
    assert reopened.recover() == 'rolled-back'
    _assert_original(d)


@pytest.mark.parametrize('boundary', ['finish-marker', 'final-journal'])
def test_committed_anchor_never_rolls_back_after_final_marker_or_journal_failure(managed, monkeypatch, boundary):
    d = managed
    if boundary == 'finish-marker':
        original = maintenance.finish_upgrade
        def failed(*args, **kwargs):
            raise OSError('synthetic final marker failure')
        monkeypatch.setattr(maintenance, 'finish_upgrade', failed)
    else:
        original = d.tx._write
        def failed(record, phase):
            if phase == 'complete':
                raise OSError('synthetic final journal failure')
            return original(record, phase)
        monkeypatch.setattr(d.tx, '_write', failed)
    with pytest.raises(OSError, match='synthetic final'):
        d.tx.apply(d.package)
    assert d.anchor.load().sequence == 2 and (d.root / 'app/version.txt').read_text() == '3.2.0'
    if boundary == 'finish-marker':
        assert maintenance.marker(d.root)['state'] == 'updating'
        with pytest.raises(RuntimeError, match='pending maintenance'):
            with application_lease([], prefix=d.root / 'app/.venv'):
                pytest.fail('Pending B must not become an ordinary application launch.')
        monkeypatch.setattr(maintenance, 'finish_upgrade', original)
    else:
        monkeypatch.setattr(d.tx, '_write', original)
    assert d.tx.recover() == 'complete'
    assert maintenance.marker(d.root)['state'] == 'complete'
    assert d.anchor.load().sequence == 2


def test_same_process_lease_borrow_requires_live_pid_thread_root_and_exclusivity(managed, monkeypatch):
    d = managed
    service = maintenance.lease_module
    invented = service._HeldLease(d.root, True)
    invented.active = True
    with pytest.raises(ValueError, match='no longer held'):
        with service.installation_lease(d.root, exclusive=True, owner=invented):
            pytest.fail('A constructed token is not an actually held native lease.')
    with service.installation_lease(d.root, exclusive=True) as held:
        with service.installation_lease(d.root, exclusive=True, owner=held):
            pass
        with monkeypatch.context() as patch:
            original_pid = os.getpid()
            patch.setattr(service.os, 'getpid', lambda: original_pid + 1)
            with pytest.raises(ValueError, match='no longer held'):
                with service.installation_lease(d.root, exclusive=True, owner=held):
                    pass
    with pytest.raises(ValueError, match='no longer held'):
        with service.installation_lease(d.root, exclusive=True, owner=held):
            pass
    with service.installation_lease(d.root) as shared:
        with pytest.raises(ValueError, match='no longer held'):
            with service.installation_lease(d.root, exclusive=True, owner=shared):
                pass


def test_modified_authenticated_setup_is_refused_before_standard_installer(managed):
    d = managed
    d.package.path.write_bytes(b'A pathname is not TUF verification')
    with pytest.raises(TrustError, match='length changed'):
        d.tx.apply(d.package)
    _assert_original(d)
    assert d.adapter.started == 0


def test_shared_application_handle_cannot_be_relabelled_as_exclusive_maintenance(managed):
    service = maintenance.lease_module
    with service.installation_lease(managed.root) as shared:
        handle = shared.native_handle if os.name == 'nt' else 1
        with pytest.raises(ValueError, match='not exclusive|only valid on Windows'):
            with service.installation_lease(managed.root, exclusive=True,
                                           owner=(os.getpid(), handle)):
                pytest.fail('A shared app handle authorized a native setup mutation.')


def test_standard_update_accepts_exact_legacy_seven_helper_inventory(managed):
    d = managed
    path = d.root / 'maintenance/managed_installation.py'
    path.unlink()
    record = json.loads((d.root / maintenance.OWNER).read_bytes())
    del record['maintenance']['managed_installation.py']
    raw = json_bytes(record)
    (d.root / maintenance.OWNER).write_bytes(raw)
    old = maintenance.marker(d.root)
    maintenance.set_marker(d.root, 'complete', old['bundle_sha256'], old['setup_sha256'], sha256(raw).hexdigest())
    assert set(maintenance.owned(d.root, old['bundle_sha256'], old['setup_sha256'])['maintenance']) == set(maintenance.LEGACY_MAINTENANCE)
    result = d.tx.apply(d.package)
    assert result['status'] == 'complete'
    assert (Path(result['previous']) / 'maintenance/managed_installation.py').exists() is False
    assert (d.root / 'maintenance/managed_installation.py').is_file()


@pytest.mark.parametrize('change', [
    lambda p: p.update(root='relative/path'),
    lambda p: p.update(transaction='0' * 31),
    lambda p: p['new'].update(version='not an installer version'),
    lambda p: p['new'].update(source_commit='g' * 40),
    lambda p: p['old'].update(owner_sha256='A' * 64),
    lambda p: p.update(extra=True),
])
def test_upgrade_proof_rejects_retargeted_or_ambiguous_fields(managed, change):
    d = managed
    proof = dict(schema=PROOF_SCHEMA, transaction='0' * 32, root=str(d.root),
        old=dict(bundle_sha256=d.hash_a, setup_sha256='a' * 64, owner_sha256='b' * 64),
        new=dict(bundle_sha256=d.hash_b, setup_sha256='c' * 64, source_commit='2' * 40, version='3.2.0'))
    change(proof)
    with pytest.raises(ValueError):
        encode_proof(proof)


def _compiled_fixture(data):
    compiled = data.prepared / 'compiled'
    compiled.mkdir()
    with ZipFile(data.package.path) as archive:
        (compiled / 'ResonanceSetup.exe').write_bytes(archive.read('ResonanceSetup.exe'))
        (data.prepared / 'setup-build.json').write_bytes(archive.read('setup-build.json'))
    return data.prepared


def test_core_update_target_contains_exact_compiled_bytes_without_publisher_claim(managed, tmp_path, repository):
    prepared = _compiled_fixture(managed)
    output = tmp_path / 'unsigned target'
    report = target_builder.create_update_target(prepared, '2' * 40, output)
    raw = (output / report['target']).read_bytes()
    assert (len(raw), sha256(raw).hexdigest()) == (report['bytes'], report['sha256'])
    assert report['publisher_authority'] == 'NOT_PROVISIONED'
    assert report['native_update'] == 'NOT_RUN' and report['audio_transfer_payload'] is False
    with ZipFile(output / report['target']) as archive:
        assert set(archive.namelist()) == {'ResonanceSetup.exe', 'setup-build.json'}
        assert archive.read('ResonanceSetup.exe') == (prepared / 'compiled/ResonanceSetup.exe').read_bytes()
        assert archive.read('setup-build.json') == (prepared / 'setup-build.json').read_bytes()
    repository.advance()
    repository.publish(raw, custom={'version': '3.2.0'})
    client = LocalRepositoryClient(tmp_path / 'produced-target-client', repository.policy())
    selected = client.check(repository.root, repository.target_path)
    authenticated = client.download(repository.root, repository.target_path, reviewed_sha256=selected.sha256)
    assert managed.tx.apply(authenticated)['status'] == 'complete'


@pytest.mark.parametrize('mode', ['flag', 'audio', 'audio-runtime', 'uppercase-namespace'])
def test_update_target_reuses_audio_transfer_refusal_even_for_opaque_setup(managed, tmp_path, mode):
    prepared = _compiled_fixture(managed)
    manifest = json.loads((prepared / 'payload/bundle-manifest.json').read_bytes())
    if mode == 'flag':
        manifest['bundled_audio'] = True
    else:
        manifest['bundled_audio'] = False
        folder = 'Audio-Runtime' if mode == 'uppercase-namespace' else mode
        path = folder + '/synthetic-runtime.exe'
        (prepared / 'payload' / folder).mkdir()
        (prepared / 'payload' / path).write_bytes(b'SYNTHETIC unexecuted forbidden namespace')
        manifest['files'][path] = sha256((prepared / 'payload' / path).read_bytes()).hexdigest()
    raw = json_bytes(manifest)
    (prepared / 'payload/bundle-manifest.json').write_bytes(raw)
    receipt = json.loads((prepared / 'setup-build.json').read_bytes())
    receipt['bundle_manifest_sha256'] = sha256(raw).hexdigest()
    (prepared / 'setup-build.json').write_bytes(json_bytes(receipt))
    output = tmp_path / 'must not publish'
    with pytest.raises(ValueError, match='distribution clearance'):
        target_builder.create_update_target(prepared, '2' * 40, output)
    assert not output.exists()


@pytest.mark.parametrize('path', ['compiled/ResonanceSetup.exe', 'ResonanceSetup.iss',
                                  'helpers/maintenance.py', 'payload/README.txt'])
def test_update_target_refuses_changed_compiler_inputs_or_result(managed, tmp_path, path):
    prepared = _compiled_fixture(managed)
    with (prepared / path).open('ab') as stream:
        stream.write(b'changed after capture')
    output = tmp_path / 'must not publish'
    with pytest.raises(ValueError):
        target_builder.create_update_target(prepared, '2' * 40, output)
    assert not output.exists()


@pytest.mark.parametrize('boundary', ['cancel', 'mutate-target', 'destination-race'])
def test_update_target_last_publication_boundary_preserves_other_bytes(managed, tmp_path, monkeypatch, boundary):
    prepared = _compiled_fixture(managed)
    output = tmp_path / 'unsigned target'
    stopped = False
    checked = target_builder._checked_source
    count = 0

    def after_check(*args):
        nonlocal count, stopped
        result = checked(*args)
        count += 1
        if count == 2:
            if boundary == 'cancel':
                stopped = True
            elif boundary == 'mutate-target':
                stage, = tmp_path.glob('.carr-managed-target-*')
                (stage / target_builder.TARGET).write_bytes(b'changed target staging')
            else:
                output.mkdir()
                (output / 'preserve.txt').write_bytes(b'concurrent destination owner')
        return result

    monkeypatch.setattr(target_builder, '_checked_source', after_check)
    with pytest.raises((InterruptedError, ValueError, FileExistsError)):
        target_builder.create_update_target(prepared, '2' * 40, output, cancelled=lambda: stopped)
    if boundary == 'destination-race':
        assert (output / 'preserve.txt').read_bytes() == b'concurrent destination owner'
        assert {p.name for p in output.iterdir()} == {'preserve.txt'}
    else:
        assert not output.exists()
    assert not list(tmp_path.glob('.carr-managed-target-*'))


@pytest.mark.parametrize('rewrite_journal', [False, True], ids=['wrapper-only', 'coherent-journal-and-wrapper'])
def test_fresh_recovery_refuses_replaced_retained_uninstaller(managed, monkeypatch, rewrite_journal):
    """Writable recovery hashes must not authorize different original program bytes."""
    d = managed
    before_anchor = d.anchor.load()
    d.adapter.failure = 'health'
    rollback = d.tx._rollback

    def interrupted_rollback(*args):
        raise RuntimeError('synthetic stopped recovery before restoration')

    monkeypatch.setattr(d.tx, '_rollback', interrupted_rollback)
    with pytest.raises(RuntimeError, match='stopped recovery before restoration'):
        d.tx.apply(d.package)
    monkeypatch.setattr(d.tx, '_rollback', rollback)

    record = json.loads(d.tx.journal.read_bytes())
    assert record['phase'] == 'activating'
    assert d.anchor.load() == before_anchor
    assert maintenance.marker(d.root)['state'] == 'updating'
    assert (d.root / 'app/version.txt').read_text() == '3.2.0'
    _, previous, _ = d.tx._paths(record)
    original_proof = (previous / PROOF_FILE).read_bytes()
    assert maintenance.inventory(previous / 'app') == d.old_files
    assert (previous / maintenance.OWNER).read_bytes() == d.old_owner
    assert (previous / maintenance.MARKER).read_bytes() == d.old_marker

    live_files = maintenance.inventory(d.root / 'app')
    live_owner = (d.root / maintenance.OWNER).read_bytes()
    live_marker = (d.root / maintenance.MARKER).read_bytes()
    live_wrapper = d.registration.snapshot(d.root)
    live_uninstall = {name: (d.root / name).read_bytes() for name in UNINSTALL_FILES}
    wrapper_file = previous / 'wrapper/wrapper.json'
    wrapper = json.loads(wrapper_file.read_bytes())
    foreign = b'Untrusted local recovery replacement; this fixture is not executable.'
    retained = previous / 'wrapper/unins000.exe'
    retained.write_bytes(foreign)
    wrapper['files']['unins000.exe'] = {'bytes': len(foreign), 'sha256': sha256(foreign).hexdigest()}
    replacement_wrapper = json_bytes(wrapper)
    atomic_write(wrapper_file, replacement_wrapper)
    if rewrite_journal:
        record['wrapper_sha256'] = sha256(replacement_wrapper).hexdigest()
        atomic_write(d.tx.journal, json_bytes(record))

    assert (previous / PROOF_FILE).read_bytes() == original_proof
    assert d.anchor.load() == before_anchor
    fresh_adapter = FixtureSetupAdapter(d.root, d.registration, d.prepared / 'payload')
    fresh = ManagedUpdateTransaction(d.app, d.root, d.tx.work, d.tx.policy, d.anchor, fresh_adapter,
                                    pending_anchor=d.pending_anchor, idle_lease=idle, clock=d.tx.clock)
    refusal = None
    outcome = None
    try:
        outcome = fresh.recover()
    except TrustError as error:
        refusal = str(error)
    observed = {name: (d.root / name).read_bytes() for name in UNINSTALL_FILES}
    print(json.dumps({
        'coherent_local_replacement': rewrite_journal,
        'outcome': outcome,
        'refusal': refusal,
        'protected_anchor_unchanged': d.anchor.load() == before_anchor,
        'foreign_uninstaller_published': observed['unins000.exe'] == foreign,
        'live_uninstaller_sha256': sha256(observed['unins000.exe']).hexdigest(),
        'expected_live_uninstaller_sha256': sha256(live_uninstall['unins000.exe']).hexdigest(),
    }, sort_keys=True))
    assert observed == live_uninstall, 'Recovery wrote untrusted retained wrapper bytes before refusing them.'
    assert refusal is not None, 'A fresh recovery accepted coherently replaced local authority records.'
    assert maintenance.inventory(d.root / 'app') == live_files
    assert (d.root / maintenance.OWNER).read_bytes() == live_owner
    assert (d.root / maintenance.MARKER).read_bytes() == live_marker
    assert d.registration.snapshot(d.root) == live_wrapper
    assert d.anchor.load() == before_anchor
    assert (previous / PROOF_FILE).read_bytes() == original_proof
    assert retained.read_bytes() == foreign
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def _interrupt_managed_recovery(data, monkeypatch):
    """Retain a genuine completed B payload after its existing health refusal."""
    data.adapter.failure = 'health'
    with monkeypatch.context() as patch:
        def stopped(*args):
            raise RuntimeError('synthetic interruption before managed recovery')
        patch.setattr(data.tx, '_rollback', stopped)
        with pytest.raises(RuntimeError, match='interruption before managed recovery'):
            data.tx.apply(data.package)
    data.adapter.failure = None
    assert maintenance.marker(data.root)['state'] == 'updating'
    assert (data.root / 'app/version.txt').read_text() == '3.2.0'
    assert data.anchor.load().sequence == 1
    return json.loads(data.tx.journal.read_bytes())


def _managed_live_state(data):
    return (
        maintenance.inventory(data.root / 'app'),
        (data.root / maintenance.OWNER).read_bytes(),
        (data.root / maintenance.MARKER).read_bytes(),
        {name: (data.root / name).read_bytes() for name in UNINSTALL_FILES},
        data.registration.snapshot(data.root),
    )


def _fresh_managed_recovery(data, *, pending_anchor=None):
    return ManagedUpdateTransaction(
        data.app, data.root, data.tx.work, data.tx.policy, data.anchor,
        FixtureSetupAdapter(data.root, data.registration, data.prepared / 'payload'),
        pending_anchor=data.pending_anchor if pending_anchor is None else pending_anchor,
        idle_lease=idle, clock=data.tx.clock)


def test_managed_update_requires_explicit_pending_owner(managed):
    d = managed
    with pytest.raises(TypeError, match='pending_anchor'):
        ManagedUpdateTransaction(d.app, d.root, d.tx.work, d.tx.policy, d.anchor,
                                 d.adapter, idle_lease=idle, clock=d.tx.clock)
    _assert_original(d)
    assert d.pending_anchor.load() == Anchor()
    assert not d.tx.journal.exists()


@pytest.mark.parametrize('boundary', ['same-object', 'same-native-reference'])
def test_managed_update_refuses_aliased_pending_owner(managed, boundary):
    d = managed
    active = d.anchor
    pending = active
    if boundary == 'same-native-reference':
        from carr_library.security.anchors import WindowsVaultAnchor

        class ExplicitFixtureVault:
            def __init__(self):
                self.values = {}
            def get(self, reference, binding):
                return self.values[reference, binding]
            def put(self, reference, binding, value):
                self.values[reference, binding] = value

        vault = ExplicitFixtureVault()
        options = dict(reference='carr/provider/managed-test/' + '1' * 32,
                       binding='2' * 64, product='managed-test',
                       profile_id='managed-test', vault=vault)
        active, pending = WindowsVaultAnchor(**options), WindowsVaultAnchor(**options)
        assert active is not pending
        assert (active.vault_reference, active.vault_binding) == (
            pending.vault_reference, pending.vault_binding)
        vault.put(active.vault_reference, active.vault_binding, active.encode(d.anchor.load()))
    with pytest.raises(TrustError):
        ManagedUpdateTransaction(d.app, d.root, d.tx.work, d.tx.policy, active,
                                 d.adapter, pending_anchor=pending, idle_lease=idle, clock=d.tx.clock)
    _assert_original(d)
    assert d.adapter.started == 0 and not d.tx.journal.exists()


@pytest.mark.parametrize('boundary', ['load', 'compare-and-set'])
def test_pending_anchor_refusal_never_starts_setup(managed, boundary):
    d = managed

    class UnavailablePending(MemoryAnchor):
        def load(self):
            if boundary == 'load':
                raise TrustError('Synthetic unavailable pending owner')
            return super().load()

    pending = UnavailablePending()
    pending.fail = boundary == 'compare-and-set'
    with pytest.raises(TrustError):
        transaction = ManagedUpdateTransaction(
            d.app, d.root, d.tx.work, d.tx.policy, d.anchor, d.adapter,
            pending_anchor=pending, idle_lease=idle, clock=d.tx.clock)
        transaction.apply(d.package)
    _assert_original(d)
    assert d.adapter.started == 0
    assert pending.value == Anchor()


@pytest.mark.parametrize('change', ['changed', 'missing'])
def test_protected_recovery_record_bytes_are_required_before_any_restore(managed, monkeypatch, change):
    d = managed
    _interrupt_managed_recovery(d, monkeypatch)
    active, pending = d.anchor.load(), d.pending_anchor.load()
    before = _managed_live_state(d)
    path = d.tx._pending_record_path(pending)
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == pending.digest
    if change == 'changed':
        path.write_bytes(raw + b' ')
    else:
        path.unlink()
    with pytest.raises((TrustError, FileNotFoundError)):
        _fresh_managed_recovery(d).recover()
    assert _managed_live_state(d) == before
    assert d.anchor.load() == active and d.pending_anchor.load() == pending
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def test_legacy_pending_hint_cannot_provision_new_recovery_authority(managed, monkeypatch):
    d = managed
    _interrupt_managed_recovery(d, monkeypatch)
    before = _managed_live_state(d)
    active = d.anchor.load()
    original_pending = d.pending_anchor.load()
    unprovisioned = MemoryAnchor()
    with pytest.raises(TrustError):
        _fresh_managed_recovery(d, pending_anchor=unprovisioned).recover()
    assert _managed_live_state(d) == before
    assert d.anchor.load() == active and d.pending_anchor.load() == original_pending
    assert unprovisioned.load() == Anchor()


@pytest.mark.parametrize('hint_change', ['deleted', 'forged-complete'])
def test_authenticated_pending_recovery_does_not_take_phase_from_local_hint(managed, monkeypatch, hint_change):
    d = managed
    record = _interrupt_managed_recovery(d, monkeypatch)
    before_pending = d.pending_anchor.load()
    if hint_change == 'deleted':
        d.tx.journal.unlink()
    else:
        record['phase'] = 'complete'
        atomic_write(d.tx.journal, json_bytes(record))
    assert _fresh_managed_recovery(d).recover() == 'rolled-back'
    _assert_original(d)
    after_pending = d.pending_anchor.load()
    assert after_pending.sequence > before_pending.sequence
    assert after_pending.digest != before_pending.digest


def test_pending_commit_survives_legacy_hint_publication_failure(managed, monkeypatch):
    from carr_library.security import managed_installation as module
    d = managed
    original = module.atomic_write
    observed = []

    def fail_only_hint(path, raw):
        if Path(path) == d.tx.journal:
            anchor = d.pending_anchor.load()
            protected = d.tx._pending_record_path(anchor).read_bytes()
            assert anchor.sequence > 0 and sha256(protected).hexdigest() == anchor.digest
            observed.append(anchor)
            raise OSError('Synthetic legacy hint publication failure')
        return original(path, raw)

    with monkeypatch.context() as patch:
        patch.setattr(module, 'atomic_write', fail_only_hint)
        with pytest.raises(OSError, match='legacy hint publication'):
            d.tx.apply(d.package)
    assert len(observed) == 1
    assert d.adapter.started == 0
    assert not d.tx.journal.exists()
    assert d.pending_anchor.load() == observed[0]
    _assert_original(d)
    assert _fresh_managed_recovery(d).recover() == 'rolled-back'
    _assert_original(d)
    assert d.pending_anchor.load().sequence > observed[0].sequence


def test_same_authenticated_b_retry_uses_a_new_pending_generation(managed):
    d = managed
    d.adapter.failure = 'health'
    with pytest.raises(TrustError, match='health'):
        d.tx.apply(d.package)
    _assert_original(d)
    first, _, _ = d.tx._record()
    first_pending = d.pending_anchor.load()
    assert first['phase'] == 'rolled-back'
    d.adapter.failure = None
    assert d.tx.apply(d.package)['status'] == 'complete'
    second, _, _ = d.tx._record()
    assert second['phase'] == 'complete'
    assert second['transaction'] != first['transaction']
    assert d.pending_anchor.load().sequence > first_pending.sequence
    assert d.pending_anchor.load().digest != first_pending.digest
    assert d.anchor.load().sequence == d.package.release.build
    assert _fresh_managed_recovery(d).recover() == 'complete'


def test_terminal_hint_replay_cannot_reopen_or_downgrade_committed_b(managed, monkeypatch):
    d = managed
    _interrupt_managed_recovery(d, monkeypatch)
    stale_hint = d.tx.journal.read_bytes()
    assert _fresh_managed_recovery(d).recover() == 'rolled-back'
    _assert_original(d)
    assert d.tx.apply(d.package)['status'] == 'complete'
    before = _managed_live_state(d)
    active, pending = d.anchor.load(), d.pending_anchor.load()
    atomic_write(d.tx.journal, stale_hint)
    assert _fresh_managed_recovery(d).recover() == 'complete'
    assert _managed_live_state(d) == before
    assert d.anchor.load() == active
    assert d.pending_anchor.load() == pending
    with pytest.raises(TrustError, match='rollback|replay'):
        d.tx.apply(d.package)
    assert _managed_live_state(d) == before
    assert d.anchor.load() == active and d.pending_anchor.load() == pending


def test_pending_final_guard_rechecks_actual_published_record_before_anchor_advance(managed, monkeypatch):
    d = managed
    original = d.pending_anchor.compare_and_set
    changed = []

    def corrupt_before_final_guard(expected, replacement, *, guard=lambda: None):
        target = d.tx._pending_record_path(replacement)
        raw = target.read_bytes()
        assert sha256(raw).hexdigest() == replacement.digest
        target.write_bytes(raw + b' ')
        changed.append(target)
        return original(expected, replacement, guard=guard)

    monkeypatch.setattr(d.pending_anchor, 'compare_and_set', corrupt_before_final_guard)
    with pytest.raises(TrustError, match='checkpoint changed'):
        d.tx.apply(d.package)
    assert len(changed) == 1
    assert d.pending_anchor.load() == Anchor()
    assert d.adapter.started == 0
    assert not d.tx.journal.exists()
    _assert_original(d)


def test_pending_provider_does_not_require_reentrant_load_inside_its_cas_guard(managed):
    d = managed

    class SerializedPending(MemoryAnchor):
        """A protected provider may hold its own non-reentrant lock during guard()."""
        def __init__(self):
            super().__init__()
            self.in_compare = False
            self.commits = 0

        def load(self):
            assert not self.in_compare, 'The transaction recursively loaded a locked pending provider.'
            return super().load()

        def compare_and_set(self, expected, replacement, *, guard=lambda: None):
            assert not self.in_compare
            self.in_compare = True
            try:
                super().compare_and_set(expected, replacement, guard=guard)
                self.commits += 1
            finally:
                self.in_compare = False

    pending = SerializedPending()
    transaction = _fresh_managed_recovery(d, pending_anchor=pending)
    assert transaction.apply(d.package)['status'] == 'complete'
    assert transaction.adapter.started == 1
    assert pending.commits == pending.load().sequence and pending.commits >= 4
    assert d.anchor.load().sequence == d.package.release.build
    before = _managed_live_state(d)
    assert _fresh_managed_recovery(d, pending_anchor=pending).recover() == 'complete'
    assert _managed_live_state(d) == before
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def _managed_command_arguments(data, repository, tmp_path, command):
    bootstrap = tmp_path / 'independent-command-root.json'
    bootstrap.write_bytes(data.tx.policy.bootstrap)
    arguments = [command, '--bootstrap', str(bootstrap),
        '--bootstrap-sha256', data.tx.policy.bootstrap_sha256,
        '--product', data.tx.policy.product, '--channel', data.tx.policy.channel,
        '--current-build', str(data.tx.policy.current_build),
        '--program-root', str(data.root), '--data-root', str(data.app.root),
        '--work', str(data.tx.work),
        '--active-reference', 'carr/provider/command-fixture/' + '1' * 32,
        '--active-binding', '1' * 64, '--active-profile', 'command-fixture',
        '--pending-reference', 'carr/provider/command-pending/' + '2' * 32,
        '--pending-binding', '2' * 64, '--pending-profile', 'command-pending']
    if command == 'apply-managed-update':
        arguments += ['--repository', str(repository.root), '--target', repository.target_path,
                      '--cache', str(data.package.path.parent.parent),
                      '--reviewed-sha256', data.package.release.sha256]
    return arguments


def _command_fixture_host(monkeypatch, data, transaction=None):
    from carr_library.security import __main__ as command
    selected = transaction or data.tx
    observed = []
    def existing_fixture(args, policy):
        assert Path(args.program_root) == data.root
        assert Path(args.data_root) == data.app.root
        assert Path(args.work) == data.tx.work
        assert (policy.product, policy.channel, policy.bootstrap_sha256, policy.current_build) == (
            data.tx.policy.product, data.tx.policy.channel,
            data.tx.policy.bootstrap_sha256, data.tx.policy.current_build)
        observed.append(args.command)
        # Only the native host-construction boundary is a fixture here. TUF,
        # parser, transaction, files, protected state and backups remain actual.
        return selected, {'schema': 'carr-installed-maintenance-host/1',
                          'fixture': 'Explicit synthetic setup and protected store; no native host qualification.'}
    monkeypatch.setattr(command, '_managed_host', existing_fixture)
    return command, observed


def test_managed_apply_command_uses_fresh_tuf_and_emits_exact_unicode_paths_through_cp1252(
        managed, repository, tmp_path, monkeypatch):
    d = managed
    command, observed = _command_fixture_host(monkeypatch, d)
    arguments = _managed_command_arguments(d, repository, tmp_path, 'apply-managed-update')
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding='cp1252', errors='strict')
    with monkeypatch.context() as capture:
        capture.setattr(command.sys, 'stdout', stream)
        assert command.main(arguments) == 0
        stream.flush()
    raw = buffer.getvalue()
    assert raw.decode('ascii')
    result = json.loads(raw)
    assert observed == ['apply-managed-update']
    assert result['status'] == 'complete' and result['layout'] == 'standard-setup'
    assert result['source_commit'] == d.package.release.source_commit
    assert d.anchor.load().sequence == d.package.release.build
    assert Path(result['previous']).is_dir()
    restored = LibraryApp(restore_backup(Path(result['backup']), tmp_path / 'command-restored',
                                         result['backup_sha256']))
    assert restored.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def test_managed_recover_command_uses_protected_state_without_repository_access(
        managed, repository, tmp_path, monkeypatch, capsys):
    d = managed
    _interrupt_managed_recovery(d, monkeypatch)
    fresh = _fresh_managed_recovery(d)
    command, observed = _command_fixture_host(monkeypatch, d, fresh)
    contacted = []
    def unavailable_repository(*args, **kwargs):
        contacted.append(True)
        raise RuntimeError('Recovery must not require the target repository.')
    monkeypatch.setattr(command, 'LocalRepositoryClient', unavailable_repository)
    arguments = _managed_command_arguments(d, repository, tmp_path, 'recover-managed-update')
    assert '--repository' not in arguments and '--target' not in arguments
    assert command.main(arguments) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'rolled-back' and result['data_retargeted'] is False
    assert not contacted and observed == ['recover-managed-update']
    _assert_original(d)


def test_managed_apply_command_refuses_changed_review_before_constructing_a_host(
        managed, repository, tmp_path, monkeypatch):
    d = managed
    command, observed = _command_fixture_host(monkeypatch, d)
    arguments = _managed_command_arguments(d, repository, tmp_path, 'apply-managed-update')
    arguments[-1] = '0' * 64
    assert command.main(arguments) == 2
    assert not observed
    assert d.pending_anchor.load() == Anchor()
    _assert_original(d)


def test_managed_apply_command_cannot_override_a_live_application_lease(
        managed, repository, tmp_path, monkeypatch):
    d = managed
    command, observed = _command_fixture_host(monkeypatch, d)
    arguments = _managed_command_arguments(d, repository, tmp_path, 'apply-managed-update')
    with installation_lease(d.root):
        assert command.main(arguments) == 2
        _assert_original(d)
        assert d.pending_anchor.load() == Anchor()
    assert observed == ['apply-managed-update']


def test_managed_command_real_idle_guard_refuses_live_work_then_permits_the_same_reviewed_apply(
        managed, repository, tmp_path, monkeypatch):
    from carr_library.operations import ResourceBroker, ResourceRequest
    d = managed
    broker = ResourceBroker.for_app(d.app.root)
    transaction = ManagedUpdateTransaction(d.app, d.root, d.tx.work, d.tx.policy, d.anchor,
        d.adapter, pending_anchor=d.pending_anchor, idle_lease=broker.idle, clock=d.tx.clock)
    command, observed = _command_fixture_host(monkeypatch, d, transaction)
    arguments = _managed_command_arguments(d, repository, tmp_path, 'apply-managed-update')
    with broker.reserve(ResourceRequest(), operation_id='actual-command-work', timeout=0) as lease:
        assert command.main(arguments) == 2
        lease.checkpoint()
        assert [row['id'] for row in broker.snapshot()['leases']] == [lease.id]
        assert d.pending_anchor.load() == Anchor()
        _assert_original(d)
    assert command.main(arguments) == 0
    assert observed == ['apply-managed-update', 'apply-managed-update']
    assert d.anchor.load().sequence == d.package.release.build
    assert transaction.recover() == 'complete'
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def test_managed_command_interrupt_after_fixture_activation_finishes_existing_rollback(
        managed, repository, tmp_path, monkeypatch):
    d = managed
    original = d.adapter.activate
    reached = []
    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        assert (d.root / 'app/version.txt').read_text() == '3.2.0'
        reached.append(True)
        raise KeyboardInterrupt()
    monkeypatch.setattr(d.adapter, 'activate', interrupted)
    command, observed = _command_fixture_host(monkeypatch, d)
    assert command.main(_managed_command_arguments(d, repository, tmp_path,
                                                   'apply-managed-update')) == 130
    assert reached == [True] and observed == ['apply-managed-update']
    _assert_original(d)
    assert _fresh_managed_recovery(d).recover() == 'rolled-back'

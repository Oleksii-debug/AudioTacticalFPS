"""Core-only managed update contracts with explicit inert setup/runtime fixtures.

Real builders, complete inventories, TUF verification, exclusive leases, backup,
maintenance activation and rollback are exercised. Only Inno/CPython bootstrap
execution and the native preparation child are explicit synthetic seams.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import Anchor
from carr_library.security.managed_installation import (
    ManagedUpdateTransaction, WindowsManagedSetupAdapter, validate_setup_receipt, UNINSTALL_FILES)
from carr_library.security.updates import LocalRepositoryClient

from .conftest import MemoryAnchor, idle
from . import test_managed_installation as original


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


contract = load('managed_local_native_contract', ROOT / 'tests/packaging/test_local_native_installer.py')
payload = contract.payload
native_plan = contract.native_plan
bridge = contract.bridge
builder = contract.build
service = bridge.maintenance
target = original.target_builder
probe = load('managed_local_native_probe_contract', ROOT / 'scripts/windows_managed_update_smoke.py')
SETUP = b'SYNTHETIC setup B, never executable: local-native managed transaction.\n'


def fixture_bridge(monkeypatch):
    real_load = target.builder.load
    # The existing tiny fixture substitutes only its explicit native source-lock
    # authority. Use the real relationship validator with that same fixture.
    monkeypatch.setattr(target.builder, 'load', lambda name, path:
        bridge if name == 'resonance_managed_local_native_plan' else real_load(name, path))


def compiled(value, output):
    record = builder.prepare(value['core'], output, manifest_sha256=value['core_sha256'],
        local_native_bundle=value['target'], local_native_manifest_sha256=value['target_sha256'])
    (output / 'compiled').mkdir()
    (output / 'compiled/ResonanceSetup.exe').write_bytes(SETUP)
    record.update(status='BUILT_NOT_INSTALLED', setup_sha256=sha256(SETUP).hexdigest(),
                  setup_bytes=len(SETUP), toolchain={'synthetic_fixture': True})
    (output / 'setup-build.json').write_bytes(json_bytes(record))
    return record


@pytest.fixture
def prepared(native_plan, tmp_path, monkeypatch):
    fixture_bridge(monkeypatch)
    output = tmp_path / 'compiled core only Ω'
    receipt = compiled(native_plan, output)
    return SimpleNamespace(value=native_plan, path=output, receipt=receipt)


def rewrite_receipt(data, receipt):
    (data.path / 'setup-build.json').write_bytes(json_bytes(receipt))


def test_actual_core_target_relationship_publishes_only_the_setup_and_exact_receipt(prepared, tmp_path):
    d = prepared
    before_core = service.inventory(d.value['core'])
    before_target = service.inventory(d.value['target'])
    destination = tmp_path / 'unsigned update'
    report = target.create_update_target(d.path, 'a' * 40, destination)
    with ZipFile(destination / report['target']) as archive:
        assert set(archive.namelist()) == {'ResonanceSetup.exe', 'setup-build.json'}
        assert archive.read('ResonanceSetup.exe') == SETUP
        assert archive.read('setup-build.json') == (d.path / 'setup-build.json').read_bytes()
    assert report['local_native_preparation'] == d.receipt['local_native_preparation']
    assert report['bundle_manifest_sha256'] == d.value['target_sha256']
    assert report['local_native_preparation']['core_manifest_sha256'] == d.value['core_sha256']
    assert report['native_supplement_transfer_payload'] is False
    assert report['publisher_authority'] == 'NOT_PROVISIONED' and report['native_update'] == 'NOT_RUN'
    assert not (d.path / 'payload/native-runtime').exists()
    assert service.inventory(d.value['core']) == before_core
    assert service.inventory(d.value['target']) == before_target


@pytest.mark.parametrize('field,value', [
    ('schema', True),
    ('core_manifest_sha256', 'same-target'),
    ('target_manifest_sha256', '0' * 64),
    ('native_manifest_sha256', 'invalid'),
    ('bootstrap_sha256', 'invalid'),
    ('embedded_native_binaries', True),
    ('explicit_download_consent_required', False),
    ('repair_reuses_exact_owned_runtime', False),
    ('native_preparation_verified', True),
    ('unexpected_download_approval', True),
])
def test_rehashed_receipt_cannot_broaden_the_local_native_contract(prepared, field, value):
    receipt = json.loads(json_bytes(prepared.receipt))
    if value == 'same-target':
        value = receipt['bundle_manifest_sha256']
    receipt['local_native_preparation'][field] = value
    with pytest.raises((TrustError, ValueError)):
        validate_setup_receipt(prepared.path / 'compiled/ResonanceSetup.exe', json_bytes(receipt),
            source_commit='a' * 40, version=receipt['application_version'])
    assert (prepared.path / 'compiled/ResonanceSetup.exe').read_bytes() == SETUP


@pytest.mark.parametrize('change', ['target-source', 'target-core-file', 'native-extra', 'bootstrap-resealed'])
def test_resealed_local_helper_metadata_cannot_replace_the_existing_source_plan(prepared, tmp_path, change):
    d = prepared
    receipt = json.loads(json_bytes(d.receipt))
    plan = receipt['local_native_preparation']
    target_path = d.path / 'helpers/local-native-target.json'
    native_path = d.path / 'helpers/local-native-runtime.json'
    document = json.loads(target_path.read_bytes())
    if change == 'target-source':
        document['source_commit'] = 'b' * 40
    elif change == 'target-core-file':
        document['files']['README.txt'] = '0' * 64
    elif change == 'native-extra':
        native = json.loads(native_path.read_bytes())
        native['files']['bin/unrelated.dll'] = '0' * 64
        raw = json_bytes(native)
        native_path.write_bytes(raw)
        plan['native_manifest_sha256'] = sha256(raw).hexdigest()
        document['files']['native-runtime/native-manifest.json'] = plan['native_manifest_sha256']
        document['files']['native-runtime/bin/unrelated.dll'] = '0' * 64
    else:
        copied = d.path / 'helpers/local_native_bootstrap.py'
        copied.write_bytes(copied.read_bytes() + b'\n# changed after compilation\n')
        plan['bootstrap_sha256'] = sha256(copied.read_bytes()).hexdigest()
    raw = json_bytes(document)
    target_path.write_bytes(raw)
    receipt['bundle_manifest_sha256'] = plan['target_manifest_sha256'] = sha256(raw).hexdigest()
    rewrite_receipt(d, receipt)
    destination = tmp_path / 'refused source'
    with pytest.raises(ValueError):
        target.create_update_target(d.path, 'a' * 40, destination)
    assert not destination.exists()


@pytest.mark.parametrize('change', ['missing', 'extra', 'duplicate', 'native-dll', 'wildcard', 'preprocessor',
                                  'duplicate-lower-section', 'duplicate-upper-section', 'noncanonical-only'])
def test_rehashed_compiler_script_cannot_hide_additional_transfer_inputs(prepared, tmp_path, change):
    d = prepared
    path = d.path / 'ResonanceSetup.iss'
    script = path.read_text(encoding='utf-8-sig')
    row = next(line for line in script.splitlines() if line.startswith('Source: ') and 'README.txt' in line)
    if change == 'missing':
        script = script.replace(row + '\n', '', 1)
    elif change == 'extra':
        script = script.replace('[Files]\n', '[Files]\nSource: "unrelated.bin"; DestDir: "{tmp}"; Flags: dontcopy\n', 1)
    elif change == 'duplicate':
        script = script.replace(row, row + '\n' + row, 1)
    elif change == 'native-dll':
        script = script.replace('[Files]\n', '[Files]\nSource: "native-runtime\\bin\\msvcp140.dll"; DestDir: "{tmp}"; Flags: dontcopy\n', 1)
    elif change == 'wildcard':
        script = script.replace(row, 'Source: "payload\\*"; DestDir: "{tmp}\\payload"; Flags: dontcopy recursesubdirs', 1)
    elif change == 'preprocessor':
        script = '#include "unreviewed-compiler-input.iss"\n' + script
    elif change == 'noncanonical-only':
        script = script.replace('[Files]\n', '[files]\n', 1)
    else:
        section = '[files]' if change == 'duplicate-lower-section' else '[FILES]'
        script += '\n' + section + '\nSource: "native-runtime\\bin\\unreviewed.dll"; DestDir: "{tmp}"; Flags: dontcopy\n'
    path.write_bytes(script.encode('utf-8-sig'))
    receipt = json.loads(json_bytes(d.receipt))
    receipt['template_sha256'] = sha256(path.read_bytes()).hexdigest()
    rewrite_receipt(d, receipt)
    destination = tmp_path / 'refused compiler inputs'
    with pytest.raises(ValueError, match='embed only|preprocessor|Files section'):
        target.create_update_target(d.path, 'a' * 40, destination)
    assert not destination.exists()


@pytest.mark.parametrize('name', ['local_native_bootstrap.py', 'local-native-target.json', 'local-native-runtime.json'])
def test_missing_exact_temporary_helper_cannot_be_published(prepared, tmp_path, name):
    (prepared.path / 'helpers' / name).unlink()
    destination = tmp_path / 'refused missing helper'
    with pytest.raises(ValueError, match='helper inventory'):
        target.create_update_target(prepared.path, 'a' * 40, destination)
    assert not destination.exists()


def test_private_native_namespace_still_refused_inside_the_transferred_core(prepared, tmp_path):
    d = prepared
    payload_root = d.path / 'payload'
    forbidden = payload_root / 'Native-Runtime'
    forbidden.mkdir()
    (forbidden / 'hidden.dll').write_bytes(b'Explicit synthetic forbidden native bytes')
    manifest = json.loads((payload_root / 'bundle-manifest.json').read_bytes())
    manifest['files']['Native-Runtime/hidden.dll'] = sha256((forbidden / 'hidden.dll').read_bytes()).hexdigest()
    raw = json_bytes(manifest)
    (payload_root / 'bundle-manifest.json').write_bytes(raw)
    receipt = json.loads(json_bytes(d.receipt))
    receipt['local_native_preparation']['core_manifest_sha256'] = sha256(raw).hexdigest()
    rewrite_receipt(d, receipt)
    destination = tmp_path / 'refused native transfer'
    with pytest.raises(ValueError, match='distribution clearance'):
        target.create_update_target(d.path, 'a' * 40, destination)
    assert not destination.exists()


def test_reformatted_target_authority_cannot_disagree_with_captured_compiler_constants(prepared, tmp_path):
    receipt = json.loads(json_bytes(prepared.receipt))
    path = prepared.path / 'helpers/local-native-target.json'
    document = json.loads(path.read_bytes())
    raw = json_bytes(document)
    assert raw != path.read_bytes()  # The existing fixture used indented JSON.
    path.write_bytes(raw)
    checksum = sha256(raw).hexdigest()
    receipt['bundle_manifest_sha256'] = checksum
    receipt['local_native_preparation']['target_manifest_sha256'] = checksum
    rewrite_receipt(prepared, receipt)
    destination = tmp_path / 'refused mismatched compiler constants'
    with pytest.raises(ValueError, match='compiler input does not bind'):
        target.create_update_target(prepared.path, 'a' * 40, destination)
    assert not destination.exists()


def next_plan(value, tmp_path):
    """Create distinct tiny A/B cores while retaining the exact same native files."""
    core = tmp_path / 'distinct source B core'
    shutil.copytree(value['core'], core)
    (core / 'README.txt').write_bytes(b'Explicit distinct source B fixture; no executable content.')
    document = json.loads((core / 'bundle-manifest.json').read_bytes())
    document['source_commit'] = '2' * 40
    document['files']['README.txt'] = service.sha(core / 'README.txt')
    core_raw = json_bytes(document)
    (core / 'bundle-manifest.json').write_bytes(core_raw)
    augmented = tmp_path / 'distinct source B target'
    shutil.copytree(core, augmented)
    shutil.copytree(value['target'] / 'native-runtime', augmented / 'native-runtime')
    target_document = dict(document, files=dict(document['files']),
                           bundled_native_runtime=True, bundled_ocr=False)
    target_document['files'].update({'native-runtime/' + name: digest
                                    for name, digest in value['native_files'].items()})
    target_raw = json_bytes(target_document)
    (augmented / 'bundle-manifest.json').write_bytes(target_raw)
    result = dict(value, core=core, core_sha256=sha256(core_raw).hexdigest(), target=augmented,
                  target_raw=target_raw, target_sha256=sha256(target_raw).hexdigest())
    bridge.validate_plan(core, result['core_sha256'], target_raw, result['target_sha256'],
                         result['native_raw'], result['native_sha256'])
    return result


class NativeFixtureSetupAdapter(WindowsManagedSetupAdapter):
    """Only actual Inno/CPython execution is synthetic; transaction and lease stay real."""
    def __init__(self, registration, value, work):
        super().__init__(service, registration=registration)
        self.value, self.work = value, work
        self.preparations, self.fail_health = [], False
        self.bundle.health = self.fixture_health

    def fixture_health(self, program, release):
        service.verifier.verify(program)
        assert json.loads((program / 'bundle-manifest.json').read_bytes())['source_commit'] == release.source_commit
        assert (program / '.venv/.installation-complete').is_file()
        return not self.fail_health

    def activate(self, root, stage, release, proof_file, proof_sha256, owner, cancelled):
        receipt = original.setup_receipt(stage, release)
        owner.check(root, True)
        with pytest.raises(RuntimeError):
            with service.installation_lease(root):
                pytest.fail('Another application entered while the actual update lease was held.')
        prepared = self.work / ('reuse-' + str(len(self.preparations)))
        # No approval is provided here, exactly as in the original native adapter.
        result = bridge.prepare(*contract.prepare_args(self.value, root, receipt['setup_sha256'], prepared),
                                owner=owner, cancelled=cancelled)
        self.preparations.append(result)
        assert result['reused_installed_runtime'] is True
        assert result['owned_cleanup'] == 'PASS'
        service.upgrade(prepared, root, receipt['bundle_manifest_sha256'], receipt['setup_sha256'],
            proof_file=proof_file, proof_sha256=proof_sha256, owner=owner,
            setup_source=stage / 'ResonanceSetup.exe', runner=contract.base.synthetic_bootstrap)
        for name in UNINSTALL_FILES:
            (root / name).write_bytes(('Synthetic B wrapper: ' + name).encode())
        self.registration.write(release.version)


@pytest.fixture
def local_update(native_plan, tmp_path, monkeypatch, repository, clock):
    fixture_bridge(monkeypatch)
    value_b = next_plan(native_plan, tmp_path)
    prepared_b = tmp_path / 'compiled B'
    receipt_b = compiled(value_b, prepared_b)
    setup_a = tmp_path / 'setup A fixture.exe'
    setup_a.write_bytes(b'SYNTHETIC setup A, never executable')
    root = tmp_path / 'Installed local-native A Ω'
    service.install(native_plan['target'], root, native_plan['target_sha256'], service.sha(setup_a),
                    runner=contract.base.synthetic_bootstrap, setup_source=setup_a)
    for name in UNINSTALL_FILES:
        (root / name).write_bytes(('Original A wrapper: ' + name).encode())
    registration = original.FixtureRegistration(root, tmp_path / 'synthetic registration')
    registration.write('3.0.0')
    before_wrapper = registration.snapshot(root)
    before_uninstall = {name: (root / name).read_bytes() for name in UNINSTALL_FILES}
    old_owner = (root / service.OWNER).read_bytes()
    old_marker = (root / service.MARKER).read_bytes()
    old_files = service.inventory(root / 'app')
    artifact = tmp_path / 'actual unsigned target'
    report = target.create_update_target(prepared_b, '2' * 40, artifact)
    repository.publish((artifact / report['target']).read_bytes(),
                       custom={'version': receipt_b['application_version']})
    policy = repository.policy()
    client = LocalRepositoryClient(tmp_path / 'TUF verified cache', policy)
    reviewed = client.check(repository.root, repository.target_path)
    package = client.download(repository.root, repository.target_path, reviewed_sha256=reviewed.sha256)
    app = LibraryApp(tmp_path / 'original research')
    workspace = app.create_workspace('Keep original research')
    app.add_text(workspace, 'Original source', 'Exact Ukrainian source. Незмінне джерело.')
    anchor = MemoryAnchor(Anchor(1, 'a' * 64, clock.now))
    adapter = NativeFixtureSetupAdapter(registration, value_b, tmp_path)
    # The existing fixtures have no native Python/PE. Keep original relationship,
    # owned-files, held lease and output verification, replacing only this child.
    contract.allow_current_test_host(monkeypatch)
    requests = []
    def prepare_child(command, work, cancelled, **options):
        assert not cancelled() and '--download' not in command and 'reuse' in command
        request = json.loads((work / 'reuse.json').read_bytes())
        assert Path(request['source']) == (root / 'app/native-runtime').resolve(strict=True)
        assert Path(request['core']) == value_b['core'].resolve(strict=True)
        assert service.inventory(Path(request['source']))[0] == native_plan['native_files']
        with pytest.raises(RuntimeError):
            with service.installation_lease(root):
                pytest.fail('Preparation released the actual exclusive update lease.')
        output = Path(request['output'])
        shutil.copytree(Path(request['core']), output)
        shutil.copytree(Path(request['source']), output / 'native-runtime')
        (output / 'bundle-manifest.json').write_bytes(Path(request['target_manifest']).read_bytes())
        requests.append(request)
        return 123  # Explicit inert process seam, never a native PID claim.
    monkeypatch.setattr(bridge, '_run_owned', prepare_child)
    tx = ManagedUpdateTransaction(app, root, tmp_path / 'managed recovery',
        policy, anchor, adapter, idle_lease=idle, clock=clock)
    return SimpleNamespace(root=root, app=app, workspace=workspace, tx=tx, package=package,
        anchor=anchor, adapter=adapter, registration=registration, requests=requests,
        before_wrapper=before_wrapper, before_uninstall=before_uninstall,
        old_owner=old_owner, old_marker=old_marker, old_files=old_files,
        value_a=native_plan, value_b=value_b, receipt_b=receipt_b)


def test_signed_distinct_core_update_reuses_a_and_keeps_repair_uninstall_backup(local_update, tmp_path):
    d = local_update
    assert d.value_a['core_sha256'] != d.value_b['core_sha256']
    assert d.value_a['target_sha256'] != d.value_b['target_sha256']
    assert d.value_a['native_sha256'] == d.value_b['native_sha256']
    result = d.tx.apply(d.package)
    assert result['status'] == 'complete' and d.anchor.load().sequence == 2
    assert len(d.requests) == len(d.adapter.preparations) == 1
    assert d.adapter.preparations[0]['reused_installed_runtime'] is True
    assert service.inventory(d.root / 'app/native-runtime')[0] == d.value_a['native_files']
    previous = Path(result['previous'])
    assert service.inventory(previous / 'app') == d.old_files
    assert (previous / service.OWNER).read_bytes() == d.old_owner
    assert (previous / service.MARKER).read_bytes() == d.old_marker
    assert {name: (previous / 'wrapper' / name).read_bytes() for name in UNINSTALL_FILES} == d.before_uninstall
    restored = LibraryApp(restore_backup(Path(result['backup']), tmp_path / 'restored library',
                                        result['backup_sha256']))
    assert restored.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'
    current = service.marker(d.root)
    repaired = tmp_path / 'exact offline B repair'
    prepared = bridge.prepare(*contract.prepare_args(d.value_b, d.root, current['setup_sha256'], repaired))
    assert prepared['reused_installed_runtime'] is True and len(d.requests) == 2
    assert service.install(repaired, d.root, current['bundle_sha256'], current['setup_sha256'],
                           runner=contract.base.synthetic_bootstrap)['operation'] == 'repair'
    service.uninstall(d.root, current['bundle_sha256'], current['setup_sha256'])
    assert not (d.root / 'app').exists() and previous.is_dir()
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


@pytest.mark.parametrize('failure', ['health', 'anchor'])
def test_failed_native_reuse_update_restores_complete_original_a(local_update, failure):
    d = local_update
    if failure == 'health':
        d.adapter.fail_health = True
    else:
        d.anchor.fail = True
    with pytest.raises(TrustError):
        d.tx.apply(d.package)
    original._assert_original(d)
    assert len(d.requests) == len(d.adapter.preparations) == 1
    assert service.inventory(d.root / 'app/native-runtime')[0] == d.value_a['native_files']
    assert json.loads(d.tx.journal.read_bytes())['phase'] == 'rolled-back'
    assert d.tx.recover() == 'rolled-back'


@pytest.mark.parametrize('change', ['damaged', 'missing'])
def test_managed_update_never_grants_replacement_download_approval(local_update, change):
    d = local_update
    native = d.root / 'app/native-runtime/bin/msvcp140.dll'
    if change == 'missing':
        native.unlink()
    else:
        native.write_bytes(b'Actual retained synthetic corruption')
    changed = service.inventory(d.root / 'app')
    with pytest.raises(TrustError, match='Repair'):
        d.tx.apply(d.package)
    assert d.requests == [] and d.adapter.preparations == []
    assert d.anchor.load().sequence == 1 and not d.tx.journal.exists()
    assert service.inventory(d.root / 'app') == changed
    assert (d.root / service.OWNER).read_bytes() == d.old_owner
    assert (d.root / service.MARKER).read_bytes() == d.old_marker
    assert d.registration.snapshot(d.root) == d.before_wrapper
    assert d.app.search(d.workspace, 'Ukrainian')[0].quote == 'Ukrainian'


def preparation_record(receipt, *, reused=True):
    plan = receipt['local_native_preparation']
    return dict(schema=1, status='PREPARED_NOT_INSTALLED', output='synthetic observed output',
        core_manifest_sha256=plan['core_manifest_sha256'],
        bundle_manifest_sha256=plan['target_manifest_sha256'],
        native_manifest_sha256=plan['native_manifest_sha256'],
        reused_installed_runtime=reused, owned_pid=123, owned_cleanup='PASS',
        original_core_unchanged=True, installed_application_modified=False)


@pytest.mark.parametrize('encoding', ['utf-8-sig', 'utf-16'])
def test_native_probe_reads_actual_inno_log_format_without_confusing_other_json(prepared, tmp_path, encoding):
    record = preparation_record(prepared.receipt)
    log = tmp_path / 'real tiny Inno-format log'
    log.write_bytes(('timestamp unrelated\n{"unrelated":true}\ntimestamp ' +
                     json.dumps(record, ensure_ascii=True) + '\n').encode(encoding))
    assert probe.local_native_result(log, prepared.receipt, reused=True) == record


@pytest.mark.parametrize('change', ['two-outcomes', 'wrong-native', 'downloaded'])
def test_native_probe_refuses_ambiguous_or_unapproved_reuse_evidence(prepared, tmp_path, change):
    record = preparation_record(prepared.receipt)
    if change == 'wrong-native':
        record['native_manifest_sha256'] = '0' * 64
    elif change == 'downloaded':
        record['reused_installed_runtime'] = False
    raw = (json.dumps(record) + '\n').encode()
    log = tmp_path / 'refused tiny log'
    log.write_bytes(raw + (raw if change == 'two-outcomes' else b''))
    with pytest.raises(RuntimeError):
        probe.local_native_result(log, prepared.receipt, reused=True)


@pytest.mark.parametrize('outcome', ['success', 'error', 'changed-native'])
def test_native_setup_observer_delegates_exact_arguments_and_preserves_primary(prepared, tmp_path, outcome):
    root = tmp_path / 'observed installed root'
    root.mkdir()
    shutil.copytree(prepared.value['target'], root / 'app')
    calls, rows = [], []
    primary = RuntimeError('Original setup invocation failed')
    def original_call(command, **options):
        calls.append((command, options))
        if outcome == 'error':
            raise primary
        if outcome == 'changed-native':
            (root / 'app/native-runtime/bin/msvcp140.dll').write_bytes(b'Changed synthetic DLL')
        return 0
    native = SimpleNamespace(maintenance=service, bundle=SimpleNamespace(_run_owned=original_call))
    restore = probe.observe_setup_reuse(native, root, prepared.receipt,
        prepared.value['native_files'], rows)
    command = [prepared.path / 'compiled/ResonanceSetup.exe', '/CARRUPGRADE=synthetic-proof',
               '/CARRUPGRADESHA=' + 'a' * 64]
    options = dict(root=prepared.path, timeout=17)
    try:
        if outcome == 'success':
            assert native.bundle._run_owned(command, **options) == 0
            assert len(rows) == 1 and rows[0]['no_download_approval'] is True
        elif outcome == 'error':
            with pytest.raises(RuntimeError) as caught:
                native.bundle._run_owned(command, **options)
            assert caught.value is primary and rows == []
        else:
            with pytest.raises(RuntimeError, match='supplement changed'):
                native.bundle._run_owned(command, **options)
            assert rows == []
        assert len(calls) == 1 and calls[0][0] is command and calls[0][1] == options
    finally:
        restore()
    assert native.bundle._run_owned is original_call


@pytest.mark.parametrize('argument', ['/CARRLOCALNATIVE=YES', '/carrlocalnative=yes'])
def test_native_setup_observer_never_adds_or_accepts_download_approval(prepared, tmp_path, argument):
    root = tmp_path / 'observed no approval'
    root.mkdir()
    shutil.copytree(prepared.value['target'], root / 'app')
    calls, rows = [], []
    def original_call(*args, **options):
        calls.append((args, options))
        return 0
    native = SimpleNamespace(maintenance=service, bundle=SimpleNamespace(_run_owned=original_call))
    restore = probe.observe_setup_reuse(native, root, prepared.receipt,
        prepared.value['native_files'], rows)
    try:
        with pytest.raises(RuntimeError, match='without fresh download approval'):
            native.bundle._run_owned([prepared.path / 'compiled/ResonanceSetup.exe',
                                     '/CARRUPGRADE=synthetic-proof', argument])
        assert calls == rows == []
    finally:
        restore()

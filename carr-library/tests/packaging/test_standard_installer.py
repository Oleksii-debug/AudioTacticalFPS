"""Real filesystem/lease guards; bootstrap and PE bytes are explicit fixtures.

No test here claims native Inno execution. The separate Windows acceptance
script compiles and installs the existing actual verified offline bundle.
"""
import errno
import hashlib
import importlib
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
import py_compile
from pathlib import Path
import stat
import subprocess
import sys
import threading
from types import FunctionType, SimpleNamespace
from zipfile import ZipFile

import pytest

from carr_library.installation_lease import application_lease, installation_lease, plain


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load('standard_installer_builder_test', ROOT / 'packaging/windows_installer/build_setup.py')
service = build.maintenance


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def reseal(root):
    files = {p.relative_to(root).as_posix(): checksum(p.read_bytes())
             for p in root.rglob('*') if p.is_file() and p.name != 'bundle-manifest.json'}
    raw = (json.dumps(dict(schema=1, target='Windows x64 / CPython 3.11', bundled_python=True,
        bundled_launcher=True, source_commit='a' * 40, files=files), sort_keys=True) + '\n').encode()
    (root / 'bundle-manifest.json').write_bytes(raw)
    return checksum(raw)


@pytest.fixture
def payload(tmp_path):
    root = tmp_path / 'synthetic sealed bundle Ω'
    root.mkdir()
    for name in ('install.lock', 'Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd',
                 'README.txt', 'runtime/python.exe', 'runtime/Lib/os.py',
                 'ResearchLibrary.exe', 'native-launcher-build.json'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('SYNTHETIC, NOT EXECUTABLE: ' + name).encode())
    (root / 'install_windows.py').write_bytes((ROOT / 'packaging/install_windows.py').read_bytes())
    wheels = root / 'wheelhouse'
    wheels.mkdir()
    with ZipFile(wheels / 'universal_research_library-3.0.0-py3-none-any.whl', 'w') as archive:
        archive.writestr('universal_research_library-3.0.0.dist-info/METADATA',
                         'Metadata-Version: 2.3\nName: universal-research-library\nVersion: 3.0.0\n')
        for name in ('installation_lease.py', '__main__.py'):
            archive.writestr('carr_library/' + name, (ROOT / 'src/carr_library' / name).read_bytes())
    return root, reseal(root)


def synthetic_bootstrap(program):
    scripts = program / '.venv/Scripts'
    scripts.mkdir(parents=True)
    (scripts / 'python.exe').write_bytes(b'SYNTHETIC installed interpreter; never executed')
    (program / '.venv/pyvenv.cfg').write_text('home = synthetic fixture\n')
    (program / '.venv/.installation-complete').write_bytes(b'')


@pytest.fixture
def installed(tmp_path, payload):
    bundle, bundle_hash = payload
    root = tmp_path / 'Installed Resonance Ω'
    setup = b'explicit synthetic Inno setup placeholder, not executable'
    setup_hash = checksum(setup)
    service.preflight(root, bundle_hash, setup_hash)
    tools = root / 'maintenance'
    tools.mkdir()
    (tools / 'ResonanceSetup.exe').write_bytes(setup)
    for name, source in service.HELPERS.items():
        (tools / name).write_bytes(source.read_bytes())
    result = service.install(bundle, root, bundle_hash, setup_hash, runner=synthetic_bootstrap)
    assert result['operation'] == 'install'
    return root, bundle, bundle_hash, setup_hash


def test_install_records_exact_runtime_files_and_independent_receipt(installed):
    root, bundle, expected, setup = installed
    record = service.owned(root, expected, setup)
    assert record['files'] == service.inventory(root / 'app')[0]
    assert '.venv/Scripts/python.exe' in record['files']
    assert record['maintenance']['ResonanceSetup.exe'] == setup
    receipt = service.marker(root)
    assert receipt['owner_sha256'] == checksum((root / service.OWNER).read_bytes())
    assert receipt['state'] == 'complete'
    service.verifier.verify(root / 'app')


def test_repair_retains_changed_and_foreign_files_then_rebuilds(installed, tmp_path):
    root, payload, expected, setup = installed
    original = root / 'app/README.txt'
    original.write_bytes(b'changed by the user or damaged; retain these exact bytes')
    (root / 'app/foreign notes.txt').write_text('user notes Ω')
    external = tmp_path / 'outside-user-library'
    external.mkdir()
    (external / 'content.db').write_bytes(b'private-data sentinel')
    outside_hash = service.sha(external / 'content.db')
    result = service.install(payload, root, expected, setup, runner=synthetic_bootstrap)
    recovery = root.parent / result['retained_previous']
    assert result['operation'] == 'repair'
    assert (recovery / 'app/README.txt').read_bytes().startswith(b'changed by the user')
    assert (recovery / 'app/foreign notes.txt').read_text() == 'user notes Ω'
    assert (root / 'app/README.txt').read_bytes() == (payload / 'README.txt').read_bytes()
    assert not (root / 'app/foreign notes.txt').exists()
    assert service.sha(external / 'content.db') == outside_hash
    assert service.owned(root, expected, setup)['files'] == service.inventory(root / 'app')[0]


def test_failed_repair_restores_previous_complete_application_and_receipts(installed):
    root, payload, expected, setup = installed
    before = service.inventory(root / 'app')
    receipt = (root / service.MARKER).read_bytes()
    owned = (root / service.OWNER).read_bytes()

    def fail_after_partial_write(program):
        (program / 'partial-private-fixture.txt').write_bytes(b'partial bootstrap output')
        raise RuntimeError('synthetic interrupted offline installation')

    with pytest.raises(RuntimeError, match='interrupted'):
        service.install(payload, root, expected, setup, runner=fail_after_partial_write)
    assert service.inventory(root / 'app') == before
    assert (root / service.MARKER).read_bytes() == receipt
    assert (root / service.OWNER).read_bytes() == owned
    retained = list(root.parent.glob(root.name + '-incomplete-*'))
    assert len(retained) == 1
    assert (retained[0] / 'partial-private-fixture.txt').read_bytes() == b'partial bootstrap output'


@pytest.mark.parametrize('phase', ['move-previous', 'copy-owner', 'copy-marker', 'publish-stage'])
def test_prebootstrap_repair_failure_restores_previous_without_allocating_receipts(installed, monkeypatch, phase):
    root, payload, expected, setup = installed
    before = service.inventory(root / 'app')
    receipts = {name: (root / name).read_bytes() for name in (service.OWNER, service.MARKER)}
    original_rename, original_copy = Path.rename, service.shutil.copyfile

    def rename(source, destination):
        if ((phase == 'move-previous' and source == root / 'app') or
                (phase == 'publish-stage' and source.name.startswith('staging-'))):
            raise OSError('synthetic pre-bootstrap filesystem failure')
        return original_rename(source, destination)

    def copy(source, destination, *args, **kwargs):
        selected = service.OWNER if phase == 'copy-owner' else service.MARKER
        if phase.startswith('copy-') and Path(source) == root / selected:
            raise OSError('synthetic pre-bootstrap filesystem failure')
        return original_copy(source, destination, *args, **kwargs)

    monkeypatch.setattr(Path, 'rename', rename)
    monkeypatch.setattr(service.shutil, 'copyfile', copy)
    monkeypatch.setattr(service, 'write', lambda *args: pytest.fail('Unchanged receipts need no allocation during rollback.'))
    with pytest.raises(OSError, match='pre-bootstrap filesystem failure'):
        service.install(payload, root, expected, setup,
                        runner=lambda *_: pytest.fail('Failed preparation must not reach bootstrap.'))
    assert service.inventory(root / 'app') == before
    assert {name: (root / name).read_bytes() for name in receipts} == receipts
    assert service.owned(root, expected, setup)['files'] == before[0]


@pytest.mark.parametrize('failed_receipt', [service.OWNER, service.MARKER])
def test_receipt_copy_failure_keeps_original_app_at_its_path(installed, monkeypatch, failed_receipt):
    root, payload, expected, setup = installed
    program = root / 'app'
    before = service.inventory(program)
    receipts = {name: (root / name).read_bytes() for name in (service.OWNER, service.MARKER)}
    original_copy, original_rename = service.shutil.copyfile, Path.rename
    attempted_moves, partial_receipts = [], []

    def copy(source, destination, *args, **kwargs):
        if Path(source) == root / failed_receipt:
            # A real destination receives partial bytes before the simulated
            # disk-full error. The old app must still be usable at this point;
            # recovering it afterward is a weaker guarantee during an outage.
            assert program.is_dir(), 'Repair moved the app before retaining its recovery receipts.'
            assert service.inventory(program) == before
            Path(destination).write_bytes(receipts[failed_receipt][:11])
            partial_receipts.append(Path(destination))
            raise OSError(errno.ENOSPC, 'synthetic receipt allocation failure')
        return original_copy(source, destination, *args, **kwargs)

    def rename(source, destination):
        if source == program:
            attempted_moves.append(Path(destination))
        return original_rename(source, destination)

    monkeypatch.setattr(service.shutil, 'copyfile', copy)
    monkeypatch.setattr(Path, 'rename', rename)
    monkeypatch.setattr(service, 'write', lambda *_: pytest.fail('Unchanged receipts require no replacement allocation.'))
    with pytest.raises(OSError, match='receipt allocation failure'):
        service.install(payload, root, expected, setup,
                        runner=lambda *_: pytest.fail('Unprepared recovery must not reach bootstrap.'))
    assert not attempted_moves
    assert len(partial_receipts) == 1
    assert partial_receipts[0].read_bytes() == receipts[failed_receipt][:11]
    assert service.inventory(program) == before
    assert {name: (root / name).read_bytes() for name in receipts} == receipts
    assert service.owned(root, expected, setup)['files'] == before[0]
    with installation_lease(root):
        pass


@pytest.mark.parametrize('change', ['modified', 'added', 'missing'])
def test_uninstall_refuses_changed_or_foreign_inventory_before_deleting_anything(installed, change):
    root, _, expected, setup = installed
    if change == 'modified':
        (root / 'app/README.txt').write_bytes(b'preserve my changed data')
    elif change == 'added':
        (root / 'app/user-document.txt').write_bytes(b'preserve my document')
    else:
        (root / 'app/README.txt').unlink()
    before = service.inventory(root / 'app')
    with pytest.raises(ValueError, match='changed|unowned'):
        service.uninstall(root, expected, setup)
    assert service.inventory(root / 'app') == before
    assert service.marker(root)['state'] == 'complete'


def test_uninstall_removes_only_owned_program_and_leaves_external_data(installed, tmp_path):
    root, _, expected, setup = installed
    external = tmp_path / 'userdata'
    external.mkdir()
    (external / 'book.txt').write_text('original Unicode prose Ω\f[pause 2]\r\n')
    before = (external / 'book.txt').read_bytes()
    # An unrelated root-level file is never in the app-owned deletion list.
    (root / 'keep-me.txt').write_bytes(b'not part of the installer')
    result = service.uninstall(root, expected, setup)
    assert result['operation'] == 'uninstall'
    assert not (root / 'app').exists()
    assert (external / 'book.txt').read_bytes() == before
    assert (root / 'keep-me.txt').read_bytes() == b'not part of the installer'
    assert service.marker(root)['state'] == 'uninstalled'
    assert (root / 'installation.lease').is_file()


def test_unknown_install_folder_is_not_claimed_or_changed(tmp_path, payload):
    root = tmp_path / 'already in use'
    root.mkdir()
    (root / 'my source.docx').write_bytes(b'unowned')
    with pytest.raises(ValueError, match='unowned'):
        service.preflight(root, payload[1], 'a' * 64)
    assert sorted(p.name for p in root.iterdir()) == ['my source.docx']


def test_data_directory_cannot_be_selected_as_install_target(tmp_path, payload, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    data = tmp_path / 'Universal Research Library'
    data.mkdir()
    with pytest.raises(ValueError, match='separate'):
        service.preflight(data, payload[1], 'a' * 64)
    with pytest.raises(ValueError, match='separate'):
        service.preflight(data / 'nested-app', payload[1], 'a' * 64)


@pytest.mark.parametrize('name', ['../escape', '/absolute', r'a\b', 'a//b', './a',
                                  'C:drive', 'a\x00b', 'NUL.txt', 'COM9.log',
                                  'a/../b', 'name.', 'name ', 'a?b', 'a"b'])
def test_owned_paths_reject_cross_platform_aliases(name):
    with pytest.raises(ValueError):
        service.relative(name)


def test_owned_manifest_tampering_fails_before_uninstall(installed):
    root, _, expected, setup = installed
    (root / service.OWNER).write_bytes(b'{"files":{"../private.txt":"' + b'a' * 64 + b'"}}')
    with pytest.raises(ValueError, match='manifest changed'):
        service.uninstall(root, expected, setup)
    assert (root / 'app/ResearchLibrary.exe').exists()


def test_cached_setup_tampering_is_not_overwritten_by_repair(installed):
    root, payload, expected, setup = installed
    cached = root / 'maintenance/ResonanceSetup.exe'
    cached.write_bytes(b'foreign bytes at a formerly owned path')
    with pytest.raises(ValueError, match='maintenance tools changed'):
        service.check(root, expected, setup)
    with pytest.raises(ValueError, match='maintenance tools changed'):
        service.install(payload, root, expected, setup, runner=synthetic_bootstrap)
    assert cached.read_bytes() == b'foreign bytes at a formerly owned path'


def test_shared_app_leases_exclude_maintenance_and_release_after_exception(installed):
    root, _, _, _ = installed
    with installation_lease(root), installation_lease(root):
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(root, exclusive=True):
                pytest.fail('exclusive lease was incorrectly admitted')
    with pytest.raises(RuntimeError, match='fixture error'):
        with installation_lease(root, exclusive=True):
            with pytest.raises(RuntimeError, match='Close Resonance'):
                with installation_lease(root):
                    pytest.fail('a new app was incorrectly admitted during maintenance')
            raise RuntimeError('fixture error')
    with installation_lease(root):
        pass


def test_actual_application_entry_holds_shared_lease_for_the_whole_operation(installed, monkeypatch):
    from carr_library import __main__
    from carr_library import native_runtime
    root, _, _, _ = installed
    monkeypatch.setattr(sys, 'prefix', str(root / 'app/.venv'))
    # This suite's PE/interpreter files are explicit inert fixtures. Exercise
    # the real CLI/lease lifetime without claiming a native runtime load.
    monkeypatch.setattr(native_runtime, 'activate_bundled_runtime', lambda: None)

    reached = []

    def run():
        reached.append('self-test')
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(root, exclusive=True):
                pytest.fail('entrypoint did not retain the shared lease')
        return {'status': 'PASS'}

    monkeypatch.setattr(__main__, 'self_test', run)
    assert __main__.main(['--self-test']) == 0
    assert reached == ['self-test']
    with installation_lease(root, exclusive=True):
        assert __main__.main(['--self-test']) == 1
    assert reached == ['self-test']


def test_incomplete_bootstrap_allows_only_existing_isolated_self_test(installed):
    root, _, _, _ = installed
    (root / 'app/.venv/.installation-complete').unlink()
    with installation_lease(root, exclusive=True):
        with application_lease(['--self-test'], prefix=root / 'app/.venv', allow_bootstrap_self_test=True):
            pass
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with application_lease(['--self-test'], prefix=root / 'app/.venv'):
                pytest.fail('A secondary entrypoint bypassed the incomplete installation.')
        for arguments in ([], ['--data-dir', 'foreign'], ['--self-test', '--data-dir', 'foreign']):
            with pytest.raises(RuntimeError, match='Close Resonance'):
                with application_lease(arguments, prefix=root / 'app/.venv'):
                    pytest.fail('unready installed entrypoint admitted user-data access')
    for arguments in ([], ['--self-test'], ['--data-dir', 'foreign']):
        with pytest.raises(RuntimeError, match='incomplete'):
            with application_lease(arguments, prefix=root / 'app/.venv'):
                pytest.fail('Releasing maintenance did not make an incomplete environment ready.')


def test_portable_prefix_does_not_create_installation_metadata(tmp_path):
    prefix = tmp_path / 'portable/.venv'
    with application_lease([], prefix=prefix):
        pass
    assert list(tmp_path.iterdir()) == []


def test_reparse_parent_refused_even_when_not_a_python_symlink(tmp_path, monkeypatch):
    parent = tmp_path / 'junction'
    parent.mkdir()
    child = parent / 'file'
    child.write_bytes(b'x')
    original = Path.lstat

    def redirected(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if path == parent:
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_file_attributes=0x400, st_nlink=1)
        return info

    monkeypatch.setattr(Path, 'lstat', redirected)
    with pytest.raises(ValueError, match='unlinked'):
        plain(child)


def test_existing_hardlinked_lease_is_rejected_without_changing_target(installed, tmp_path):
    root, _, _, _ = installed
    target = tmp_path / 'foreign lock data'
    target.write_bytes(b'keep this exact content')
    (root / 'installation.lease').unlink()
    os.link(target, root / 'installation.lease')
    with pytest.raises(ValueError, match='unlinked'):
        with installation_lease(root, exclusive=True):
            pytest.fail('hardlinked lock admitted')
    assert target.read_bytes() == b'keep this exact content'


def test_template_uses_exact_manifest_no_recursive_uninstall_and_standard_per_user_entries(tmp_path, payload):
    root, expected = payload
    result = build.prepare(root, tmp_path / 'compiled source', manifest_sha256=expected)
    script = (tmp_path / 'compiled source/ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    assert result['status'] == 'SOURCE_PREPARED'
    assert result['windows_installation_verified'] is False
    assert result['authenticode_verified'] is False
    assert 'PrivilegesRequired=lowest' in script
    assert 'CloseApplications=no' in script
    assert 'Repair Resonance' in script and 'ModifyPath' in script
    assert '[UninstallDelete]' not in script and 'filesandordirs' not in script
    directory_section = script.split('[Dirs]\n', 1)[1].split('\n[', 1)[0]
    entries = [line.strip() for line in directory_section.splitlines()
               if line.strip() and not line.lstrip().startswith(';')]
    assert entries == ['Name: "{app}\\maintenance"; Flags: uninsalwaysuninstall']
    assert ' --lease-owner ' in script
    assert script.count('Flags: dontcopy') == len(json.loads((root / 'bundle-manifest.json').read_bytes())['files']) + 1 + len(service.HELPERS)
    assert 'runtime\\python.exe' in script and 'CopyVerified' in script
    assert '@@' not in script



def cache_runtime_supplement(bundle, tmp_path, monkeypatch):
    """Use the real native verifier with explicit synthetic PE/file pins."""
    from carr_library import native_runtime as native

    runtime = tmp_path / 'synthetic native cache supplement'
    binary = bytearray(134)
    binary[:2] = b'MZ'
    binary[60:64] = (128).to_bytes(4, 'little')
    binary[128:] = b'PE\0\0\x64\x86'
    pins = {name: (len(binary), checksum(binary)) for name in native.DLLS}
    monkeypatch.setattr(native, 'DLLS', pins)
    for name in native.FILES:
        path = runtime / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(binary if name.startswith('bin/') else b'Synthetic cache-copy fixture\n')
    source = {'selected_original_files': {
        'Library/bin/' + name: {'destination': 'bin/' + name, 'size': size, 'sha256': sha}
        for name, (size, sha) in pins.items()}}
    for name in native.FILES:
        if name.startswith('licenses/'):
            raw = (runtime / name).read_bytes()
            source['selected_original_files']['info/' + name] = {
                'destination': name, 'size': len(raw), 'sha256': checksum(raw)}
    lock = runtime / 'provenance/source-lock.json'
    lock.write_text(json.dumps(source), encoding='utf-8')
    monkeypatch.setattr(native, 'SOURCE_LOCK_SHA256', checksum(lock.read_bytes()))
    (runtime / native.MANIFEST).write_text(json.dumps({
        'schema': 1, 'target': 'Windows x64', 'use_scope': 'private-local-installation',
        'source_lock_sha256': native.SOURCE_LOCK_SHA256,
        'files': {name: checksum((runtime / name).read_bytes()) for name in native.FILES},
    }), encoding='utf-8')
    host_pins = {}
    for name in native.HOST_DLLS:
        path = bundle / 'runtime' / name
        path.write_bytes(('Synthetic host cache-copy fixture ' + name).encode('ascii'))
        host_pins[name] = checksum(path.read_bytes())
    monkeypatch.setattr(native, 'HOST_DLLS', host_pins)
    wheel, = (bundle / 'wheelhouse').glob('universal_research_library-*.whl')
    with ZipFile(wheel, 'a') as archive:
        for name in ('native_runtime.py', 'native_checks.py'):
            archive.writestr('carr_library/' + name, (ROOT / 'src/carr_library' / name).read_bytes())
    native.verify_native_runtime(runtime)
    return runtime


def import_real_timestamp_cache(root):
    # Protect the executing test host's stdlib. Enable writes only while the
    # independent child imports the no-import fixture module in the copied Lib.
    code = """
import importlib, json, pathlib, sys
library = pathlib.Path(sys.argv[1]) / 'runtime' / 'Lib'
sys.path.insert(0, str(library))
sys.dont_write_bytecode = False
try:
    module = importlib.import_module('carr_payload_cache_probe')
    assert module.VALUE == 'sealed cache'
    assert pathlib.Path(module.__file__).parent == library
    enabled = not sys.dont_write_bytecode
finally:
    sys.dont_write_bytecode = True
print(json.dumps({'value': module.VALUE, 'bytecode_enabled_for_fixture': enabled}))
"""
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(root)],
                            check=True, capture_output=True, text=True, timeout=20)
    assert json.loads(result.stdout) == {
        'value': 'sealed cache', 'bytecode_enabled_for_fixture': True}


@pytest.mark.parametrize('copy_stage', ['native-supplement', 'standard-payload'])
def test_payload_copy_preserves_real_timestamp_pyc_and_still_rejects_rewrite(
        tmp_path, payload, monkeypatch, copy_stage):
    root, _ = payload
    source = root / 'runtime/Lib/carr_payload_cache_probe.py'
    source.write_bytes(b"VALUE = 'sealed cache'\n")
    # The fixed old time makes copyfile's metadata loss observable even when
    # compilation, staging and import all happen in the same wall-clock second.
    os.utime(source, (946684800, 946684800))
    cache = Path(py_compile.compile(str(source), doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
    original_cache = cache.read_bytes()
    assert int.from_bytes(original_cache[4:8], 'little') == 0
    assert int.from_bytes(original_cache[8:12], 'little') == 946684800
    original_source_time = source.stat().st_mtime_ns
    if copy_stage == 'native-supplement':
        runtime = cache_runtime_supplement(root, tmp_path, monkeypatch)
    expected = reseal(root)
    original_manifest = (root / 'bundle-manifest.json').read_bytes()
    if copy_stage == 'native-supplement':
        monkeypatch.setattr(sys, 'path', list(sys.path))
        supplement = load('runtime_cache_supplement_test', ROOT / 'packaging/add_native_runtime.py')
        copied = tmp_path / 'complete cache bundle'
        supplement.attach_runtime(root, runtime, copied)
    else:
        prepared = tmp_path / 'prepared cache setup'
        build.prepare(root, prepared, manifest_sha256=expected)
        copied = prepared / 'payload'
    copied_source = copied / source.relative_to(root)
    copied_cache = copied / cache.relative_to(root)
    assert copied_cache.read_bytes() == original_cache
    service.verifier.verify(copied)
    import_real_timestamp_cache(copied)
    assert copied_cache.read_bytes() == original_cache
    assert copied_source.stat().st_mtime_ns == original_source_time
    service.verifier.verify(copied)
    assert cache.read_bytes() == original_cache
    assert source.stat().st_mtime_ns == original_source_time
    assert (root / 'bundle-manifest.json').read_bytes() == original_manifest
    service.verifier.verify(root)

    # A real stale cache is still rewritten by Python and rejected by the same
    # unchanged sealed-file verifier; cache files were not ignored or resealed.
    os.utime(copied_source, (946684860, 946684860))
    import_real_timestamp_cache(copied)
    assert copied_cache.read_bytes() != original_cache
    with pytest.raises(ValueError, match='bundle checksum failed: runtime/Lib/__pycache__/'):
        service.verifier.verify(copied)

def test_bundle_extra_file_not_packaged(tmp_path, payload):
    root, expected = payload
    (root / 'private-user-document.txt').write_bytes(b'must not be packaged')
    with pytest.raises(ValueError, match='undeclared'):
        build.prepare(root, tmp_path / 'setup', manifest_sha256=expected)
    assert not (tmp_path / 'setup').exists()


def test_wrong_selected_bundle_identity_fails_before_output(tmp_path, payload):
    with pytest.raises(ValueError, match='installer identity'):
        build.prepare(payload[0], tmp_path / 'setup', manifest_sha256='a' * 64)
    assert not (tmp_path / 'setup').exists()


def test_binary_output_inside_git_is_refused(tmp_path):
    repository = tmp_path / 'repo'
    repository.mkdir()
    (repository / '.git').write_text('gitdir: shared-git')
    with pytest.raises(ValueError, match='outside Git'):
        build.outside_repository(repository / 'private-build')


def test_wrong_compiler_receipt_cannot_execute_any_program(tmp_path, monkeypatch):
    compiler = tmp_path / 'ISCC.exe'
    compiler.write_bytes(b'synthetic compiler')
    receipt = tmp_path / 'receipt.json'
    receipt.write_text(json.dumps({'schema': 1, 'version': '6.7.4', 'archive_sha256': '0' * 64, 'iscc_sha256': checksum(compiler.read_bytes())}))
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: pytest.fail('unverified compiler executed'))
    with pytest.raises(ValueError, match='pinned installation receipt'):
        build.compile_setup(tmp_path, iscc=compiler, toolchain_receipt=receipt)


def test_fresh_install_caches_exact_original_setup_and_reviewed_helpers(tmp_path, payload):
    setup = tmp_path / 'synthetic original setup.exe'
    setup.write_bytes(b'non-executable setup fixture')
    expected_setup = checksum(setup.read_bytes())
    root = tmp_path / 'new per-user Programs' / 'Resonance'
    result = service.install(payload[0], root, payload[1], expected_setup,
                             setup_source=setup, runner=synthetic_bootstrap)
    assert result['operation'] == 'install'
    recorded = service.owned(root, payload[1], expected_setup)
    assert (root / 'maintenance/ResonanceSetup.exe').read_bytes() == setup.read_bytes()
    for name, source in service.HELPERS.items():
        assert (root / 'maintenance' / name).read_bytes() == source.read_bytes()
        assert recorded['maintenance'][name] == checksum(source.read_bytes())
    for name in ('windows_job.py', 'cleanup.py', 'capture_types.py'):
        assert service.HELPERS[name] == ROOT / 'src/carr_library/audio' / name


def test_wrong_setup_source_is_rejected_before_any_cache_or_app_copy(tmp_path, payload):
    setup = tmp_path / 'wrong-setup.exe'
    setup.write_bytes(b'not the independently selected setup')
    root = tmp_path / 'new installation'
    with pytest.raises(ValueError, match='setup source changed'):
        service.install(payload[0], root, payload[1], 'a' * 64, setup_source=setup,
                        runner=lambda *_: pytest.fail('unverified setup reached bootstrap'))
    assert not (root / 'app').exists()
    assert not (root / 'maintenance').exists()
    assert not list(root.glob('staging-*'))


def test_source_cache_never_overwrites_retained_foreign_helper(tmp_path, payload):
    setup = tmp_path / 'setup.exe'
    setup.write_bytes(b'synthetic setup')
    setup_hash = checksum(setup.read_bytes())
    root = tmp_path / 'retained installation'
    service.preflight(root, payload[1], setup_hash)
    tools = root / 'maintenance'
    tools.mkdir()
    foreign = tools / 'maintenance.py'
    foreign.write_bytes(b'foreign content must remain')
    with pytest.raises(ValueError, match='will not be overwritten'):
        service.install(payload[0], root, payload[1], setup_hash, setup_source=setup,
                        runner=lambda *_: pytest.fail('changed helper reached bootstrap'))
    assert foreign.read_bytes() == b'foreign content must remain'
    assert not (root / 'app').exists()


def test_existing_venv_is_excluded_only_by_explicit_installed_bundle_capture(tmp_path, payload):
    root, expected = payload
    synthetic_bootstrap(root)
    private = root / '.venv/explicitly-unpackaged.txt'
    private.write_bytes(b'existing environment is never setup payload')
    with pytest.raises(ValueError, match='undeclared'):
        build.prepare(root, tmp_path / 'pristine-mode', manifest_sha256=expected)
    captured = tmp_path / 'sealed-only'
    result = build.prepare(root, captured, manifest_sha256=expected, installed_bundle=True)
    assert result['bundle_manifest_sha256'] == expected
    assert not (captured / 'payload/.venv').exists()
    assert (captured / 'payload/bundle-manifest.json').read_bytes() == (root / 'bundle-manifest.json').read_bytes()
    for name in service.HELPERS:
        assert (captured / 'helpers' / name).read_bytes() == service.HELPERS[name].read_bytes()


def test_installed_bundle_capture_still_refuses_private_files_outside_venv(tmp_path, payload):
    root, expected = payload
    synthetic_bootstrap(root)
    (root / 'research.txt').write_bytes(b'never package private extra files')
    with pytest.raises(ValueError, match='undeclared'):
        build.prepare(root, tmp_path / 'rejected', manifest_sha256=expected, installed_bundle=True)
    assert not (tmp_path / 'rejected').exists()


def test_native_install_success_is_gated_before_inno_registration(tmp_path, payload):
    build.prepare(payload[0], tmp_path / 'setup-source', manifest_sha256=payload[1])
    source = (tmp_path / 'setup-source/ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    prepare = source.split('function PrepareToInstall', 1)[1].split('procedure CurStepChanged', 1)[0]
    assert "if not RunHelper('install', True) then begin" in prepare
    upgrade, ordinary = prepare.split("if not RunHelper('preflight', False) then begin", 1)
    assert upgrade.index("RunHelper('upgrade-check', True)") < upgrade.index("RunHelper('upgrade', True)")
    assert upgrade.index("RunHelper('upgrade', True)") < upgrade.index('Prepared := True;')
    assert ordinary.index("RunHelper('install', True)") < ordinary.index('Prepared := True;')
    assert upgrade.count('Prepared := True;') == ordinary.count('Prepared := True;') == 1
    assert "Result := 'Offline installation did not complete." in prepare
    assert 'ssPostInstall' not in source
    assert 'ExecAndLogOutput' in source
    assert 'CopyFile(Source, Destination, True)' in source
    assert 'SuppressibleMsgBox' in source
    assert prepare.index('Result := CheckUserWrapperTargets;') < prepare.index("RunHelper('preflight', False)")
    assert "RegQueryStringValue(HKCU" in source


@pytest.mark.parametrize('outcome', ['success', 'nonzero', 'timeout'])
def test_bootstrap_uses_captured_owned_process_and_closes_it_on_all_exits(tmp_path, monkeypatch, outcome):
    events = []
    command_seen = {}

    class Child:
        def wait(self, *, timeout):
            events.append(('wait', timeout))
            if outcome == 'timeout':
                raise subprocess.TimeoutExpired('synthetic bootstrap', timeout)
            return 9 if outcome == 'nonzero' else 0

        def close(self):
            events.append('confirm whole owned job')
            return True

    def start(command, **kwargs):
        command_seen.update(command=command, **kwargs)
        assert kwargs['stdout'] is kwargs['stderr']
        assert kwargs['stdout'].writable() and kwargs['stdout'].readable()
        assert stat.S_ISREG(os.fstat(kwargs['stdout'].fileno()).st_mode)
        return Child()

    environment = {'PYTHONPATH': 'untrusted', 'PIP_INDEX_URL': 'https://invalid.test',
                   'SystemRoot': 'fixed platform directory'}
    from carr_library.audio.capture_types import AudioCleanupPending
    api = SimpleNamespace(JobProcess=start, AudioCleanupPending=AudioCleanupPending)
    monkeypatch.setattr(service, 'os', SimpleNamespace(name='nt', environ=environment))
    monkeypatch.setattr(service, '_process_api', lambda: api)
    program = tmp_path / 'program'
    if outcome == 'success':
        service._bootstrap(program)
    else:
        expected_error = subprocess.TimeoutExpired if outcome == 'timeout' else subprocess.CalledProcessError
        with pytest.raises(expected_error):
            service._bootstrap(program)
    assert events == [('wait', 1800), 'confirm whole owned job']
    assert command_seen['command'] == [str(program / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
                                      str(program / 'install_windows.py')]
    assert command_seen['cwd'] == program
    assert command_seen['stdin_pipe'] is False
    assert command_seen['stdout'].closed
    assert command_seen['env']['PIP_NO_INDEX'] == '1'
    assert 'PYTHONPATH' not in command_seen['env'] and 'PIP_INDEX_URL' not in command_seen['env']


def test_captured_native_helpers_load_as_one_private_package_without_installed_app(tmp_path, monkeypatch):
    helpers = tmp_path / 'standalone helpers'
    helpers.mkdir()
    for name in service.PROCESS_HELPERS:
        (helpers / name).write_bytes(service.HELPERS[name].read_bytes())
    monkeypatch.setattr(service, 'process_source', helpers / 'windows_job.py')
    api = service._process_api()
    prefix = api.JobProcess.__module__.rsplit('.', 1)[0]
    assert prefix.startswith('_resonance_installer_process_')
    assert api.AudioCleanupPending.__module__ == prefix + '.capture_types'
    assert api.pending_cleanup.__module__ == prefix + '.cleanup'
    assert service._process_api().JobProcess is api.JobProcess
    assert Path(sys.modules[prefix + '.windows_job'].__file__) == helpers / 'windows_job.py'
    assert Path(sys.modules[prefix + '.cleanup'].__file__) == helpers / 'cleanup.py'
    assert Path(sys.modules[prefix + '.capture_types'].__file__) == helpers / 'capture_types.py'


@pytest.mark.parametrize('phase', ['constructor', 'wait'])
def test_native_cleanup_keeps_repair_tree_and_exclusive_lease_until_confirmed(installed, monkeypatch, phase):
    from carr_library.audio.cleanup import CleanupOwner
    from carr_library.audio.capture_types import AudioCleanupPending
    root, payload, expected, setup = installed
    original = service.inventory(root / 'app')
    blocked, release = threading.Event(), threading.Event()
    calls, streams = [], []

    def native_close():
        calls.append('cleanup')
        blocked.set()
        return release.is_set()

    owner = CleanupOwner(native_close)

    def pending(attempt, *, message):
        return AudioCleanupPending(message, cleanup_owner=owner)

    class Child:
        def wait(self, *, timeout):
            raise subprocess.TimeoutExpired('synthetic bootstrap', timeout)

        def close(self):
            if not native_close():
                raise OSError('Synthetic native process is not yet quiescent.')
            return True

    def start(command, **kwargs):
        streams.append(kwargs['stdout'])
        assert kwargs['stdout'] is kwargs['stderr']
        if phase == 'constructor':
            blocked.set()
            raise AudioCleanupPending('Synthetic startup cleanup pending.', cleanup_owner=owner)
        return Child()

    api = SimpleNamespace(JobProcess=start, pending_cleanup=pending,
                          AudioCleanupPending=AudioCleanupPending)
    monkeypatch.setattr(service, '_process_api', lambda: api)
    # Override only this function's platform view, preserving the real
    # filesystem/lease module for the concurrent ownership assertions.
    runner = FunctionType(service._bootstrap.__code__,
        dict(service._bootstrap.__globals__,
             os=SimpleNamespace(name='nt', environ=os.environ)),
        service._bootstrap.__name__)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.install, payload, root, expected, setup, runner=runner)
        try:
            assert blocked.wait(5), 'The synthetic native child must reach pending cleanup.'
            assert not future.done()
            assert all(not stream.closed for stream in streams)
            # The newly published program must remain at its exact path while
            # the native bootstrap owns it; no incomplete/rollback rename yet.
            assert (root / 'app/runtime/python.exe').exists()
            assert not list(root.parent.glob(root.name + '-incomplete-*'))
            recovery = list(root.parent.glob(root.name + '-recovery-*'))
            assert len(recovery) == 1
            assert service.inventory(recovery[0] / 'app') == original
            with pytest.raises(RuntimeError, match='Close Resonance'):
                with installation_lease(root, exclusive=True):
                    pytest.fail('Maintenance ownership was released before native shutdown.')
        finally:
            release.set()
        error = AudioCleanupPending if phase == 'constructor' else subprocess.TimeoutExpired
        with pytest.raises(error):
            future.result(5)
    assert owner.quiescent_event.is_set()
    assert streams and all(stream.closed for stream in streams)
    assert service.inventory(root / 'app') == original
    with installation_lease(root, exclusive=True):
        pass


def test_interrupt_during_native_cleanup_is_delivered_only_after_quiescence(monkeypatch):
    class Event:
        ready = False
        def is_set(self):
            return self.ready
        def wait(self, seconds):
            pass

    class Owner:
        def __init__(self):
            self.quiescent_event = Event()
            self.attempts = 0
        def close(self):
            self.attempts += 1
            if self.attempts == 1:
                raise KeyboardInterrupt()
            self.quiescent_event.ready = True

    owner = Owner()
    with pytest.raises(KeyboardInterrupt):
        service._wait_for_cleanup(owner)
    assert owner.quiescent_event.is_set()
    assert owner.attempts == 2


probe = load('standard_installer_native_probe_test', ROOT / 'scripts/windows_standard_installer_smoke.py')


@pytest.fixture
def shortcut_targets(tmp_path):
    root = tmp_path / 'Managed Resonance Україна Ω'
    values = {}
    for name, relative in {'Resonance': 'app/ResearchLibrary.exe',
                           'Repair Resonance': 'maintenance/ResonanceSetup.exe',
                           'Uninstall Resonance': 'unins000.exe'}.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'Synthetic target identity, never executed')
        values[name] = str(path)
    return root, values


def test_shortcut_inspection_retains_exact_unicode_and_real_target_identity(shortcut_targets):
    root, values = shortcut_targets
    probe.validate_shortcut_targets(root, values)
    assert 'Україна Ω' in values['Resonance']


@pytest.mark.parametrize('name', ['Resonance', 'Repair Resonance', 'Uninstall Resonance'],
                         ids=['application', 'repair', 'uninstall'])
def test_shortcut_inspection_refuses_an_existing_foreign_target(shortcut_targets, tmp_path, name):
    root, values = shortcut_targets
    other = tmp_path / 'Another installation' / Path(values[name]).name
    other.parent.mkdir()
    other.write_bytes(Path(values[name]).read_bytes())
    values[name] = str(other)
    with pytest.raises(RuntimeError, match='targets another installation'):
        probe.validate_shortcut_targets(root, values)


@pytest.mark.parametrize('kind', ['lossy-ansi', 'missing', 'directory', 'relative'])
def test_shortcut_inspection_does_not_repair_or_guess_a_target(shortcut_targets, kind):
    root, values = shortcut_targets
    if kind == 'lossy-ansi':
        values['Resonance'] = values['Resonance'].replace('Україна Ω', '??????? O')
    elif kind == 'missing':
        Path(values['Resonance']).unlink()
    elif kind == 'directory':
        values['Resonance'] = str(root / 'app')
    else:
        values['Resonance'] = 'app/ResearchLibrary.exe'
    with pytest.raises(RuntimeError, match='targets another installation'):
        probe.validate_shortcut_targets(root, values)


@pytest.mark.parametrize('kind', ['list', 'missing-key', 'extra-key', 'empty', 'null', 'nul', 'long'])
def test_shortcut_inspection_requires_the_complete_typed_inventory(shortcut_targets, kind):
    root, values = shortcut_targets
    if kind == 'list':
        values = list(values.values())
    elif kind == 'missing-key':
        del values['Repair Resonance']
    elif kind == 'extra-key':
        values['Other program'] = values['Resonance']
    else:
        values['Resonance'] = {'empty': '', 'null': None, 'nul': '\x00', 'long': 'x' * 32768}[kind]
    with pytest.raises(RuntimeError, match='inventory|invalid target'):
        probe.validate_shortcut_targets(root, values)


def test_native_shortcut_probe_keeps_unicode_report_from_owned_inspection(
        shortcut_targets, tmp_path, monkeypatch):
    root, values = shortcut_targets
    appdata = tmp_path / 'Roaming Україна Ω'
    folder = appdata / 'Microsoft/Windows/Start Menu/Programs/Resonance'
    folder.mkdir(parents=True)
    for name in values:
        (folder / (name + '.lnk')).write_bytes(b'Synthetic link placeholder; COM is not run here')
    monkeypatch.setenv('APPDATA', str(appdata))
    monkeypatch.setenv('SystemRoot', str(tmp_path / 'Windows'))
    report = tmp_path / 'report'
    report.mkdir()
    invocations = []

    def inspected(command, *, cwd, log, timeout):
        invocations.append(command)
        assert cwd == report and timeout == 30
        assert Path(command[command.index('-Folder') + 1]) == folder
        output = Path(command[command.index('-Output') + 1])
        output.write_text(json.dumps(values, ensure_ascii=False), encoding='utf-8-sig')
        log.write_text('Synthetic process boundary, no native acceptance claim')

    monkeypatch.setattr(probe, 'owned_process', inspected)
    assert probe.inspect_shortcuts(root, report) == folder
    assert len(invocations) == 1
    assert json.loads((report / 'shortcuts.json').read_text(encoding='utf-8-sig')) == values
    assert Path(values['Resonance']).read_bytes() == b'Synthetic target identity, never executed'


def test_native_probe_fixture_populates_a_real_library(tmp_path, monkeypatch):
    root = tmp_path / 'retained real SQLite library'
    monkeypatch.setattr(sys, 'argv', ['native-fixture', str(root)])
    exec(compile(probe.CREATE_LIBRARY, '<native-install-library-fixture>', 'exec'), {})
    assert list(root.glob('*.sqlite'))
    assert any(path.is_file() and 'Україна'.encode() in path.read_bytes()
               for path in root.rglob('*') if path.is_file() and path.suffix == '.txt')
    compile(probe.HOLD_APPLICATION, '<native-install-live-app-fixture>', 'exec')


def test_native_probe_waits_for_second_phase_before_closing_owned_job(tmp_path, monkeypatch):
    events, launches = [], []
    inherited = {'PSModulePath': 'pwsh modules', 'psmodulepath': 'another casing',
                 'PYTHONPATH': 'ambient Python', 'PIP_INDEX_URL': 'ambient index',
                 'SystemRoot': 'kept Windows'}
    before = dict(inherited)
    monkeypatch.setattr(probe, 'os', SimpleNamespace(environ=inherited))
    counts = iter([1, 1, 0])
    child = SimpleNamespace(wait=lambda **_: events.append('parent exited') or 0)
    monkeypatch.setattr(probe, 'JobProcess',
                        lambda *a, **k: launches.append((a, k)) or child)
    monkeypatch.setattr(probe, 'stop_owned_process', lambda value: events.append('close whole owned job'))
    monkeypatch.setattr(probe, 'active_job_processes', lambda value: next(counts))
    monkeypatch.setattr(probe.time, 'sleep', lambda seconds: events.append('allow second-phase cleanup'))
    probe.owned_process(['synthetic-not-executed.exe'], cwd=tmp_path,
                        log=tmp_path / 'process.log', timeout=5)
    assert events == ['parent exited', 'allow second-phase cleanup', 'allow second-phase cleanup',
                      'close whole owned job']
    assert len(launches) == 1
    arguments, options = launches[0]
    assert arguments[0] == ['synthetic-not-executed.exe']
    assert not any(key.upper() == 'PSMODULEPATH' for key in options['env'])
    assert not {'PYTHONPATH', 'PIP_INDEX_URL'} & set(options['env'])
    assert options['env']['SystemRoot'] == 'kept Windows'
    assert options['env']['PIP_NO_INDEX'] == '1'
    assert inherited == before


def test_native_probe_stops_owned_tree_after_descendant_timeout(tmp_path, monkeypatch):
    events = []
    clock = iter([10, 15])
    child = SimpleNamespace(wait=lambda **_: 0)
    monkeypatch.setattr(probe, 'JobProcess', lambda *a, **k: child)
    monkeypatch.setattr(probe, 'stop_owned_process', lambda value: events.append('close whole owned job'))
    monkeypatch.setattr(probe, 'active_job_processes', lambda value: 1)
    monkeypatch.setattr(probe.time, 'monotonic', lambda: next(clock))
    with pytest.raises(TimeoutError, match='owned native installation tree'):
        probe.owned_process(['synthetic-not-executed.exe'], cwd=tmp_path,
                            log=tmp_path / 'process.log', timeout=2)
    assert events == ['close whole owned job']


def test_native_probe_never_queries_an_ambient_or_missing_job():
    with pytest.raises(RuntimeError, match='no live owned job'):
        probe.active_job_processes(SimpleNamespace(_job=None))


@pytest.mark.parametrize('root_reparse', [False, True], ids=['ordinary-root', 'reparse-root'])
def test_uninstall_failure_diagnostics_are_bounded_metadata_only(tmp_path, monkeypatch, capsys, root_reparse):
    root = tmp_path / 'Residual installation Ω'
    root.mkdir()
    (root / 'maintenance').mkdir()
    sentinel = root / 'user-note.txt'
    sentinel.write_bytes(b'Never read or change diagnostic fixture contents.')
    for index in range(40):
        (root / ('residual-' + str(index))).write_bytes(b'untouched')
    before = {path.name for path in root.iterdir()}
    report = tmp_path / 'diagnostic report'
    report.mkdir()
    original_lstat = Path.lstat
    original_scandir = os.scandir
    seen = []

    def metadata(path, *args, **kwargs):
        info = original_lstat(path, *args, **kwargs)
        if root_reparse and path == root:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    def inventory(path):
        assert not root_reparse, 'A reparse root must not be traversed.'
        seen.append(Path(path))
        return original_scandir(path)

    def forbidden_read(*args, **kwargs):
        raise AssertionError('Failure diagnostics must not read file contents.')

    with monkeypatch.context() as patch:
        patch.setattr(probe, 'registry', lambda: None)
        patch.setattr(Path, 'lstat', metadata)
        patch.setattr(Path, 'read_bytes', forbidden_read)
        patch.setattr(Path, 'read_text', forbidden_read)
        patch.setattr(probe.os, 'scandir', inventory)
        result = probe.uninstall_residual_diagnostics(root, report)

    raw = (report / 'uninstall-residual.json').read_bytes()
    assert len(raw) <= 32 * 1024
    assert json.loads(raw) == result
    assert result['diagnostic_only'] is True and result['registry_present'] is False
    if root_reparse:
        assert result['root'] == 'link-or-reparse'
        assert result['app'] == result['maintenance'] == 'not-inspected'
        assert result['top_level_names'] == [] and seen == []
    else:
        assert result['root'] == result['maintenance'] == 'directory'
        assert result['app'] == 'absent'
        assert len(result['top_level_names']) == 32 and result['names_truncated'] is True
        assert set(result['top_level_names']) <= before and seen == [root]
    assert {path.name for path in root.iterdir()} == before
    assert sentinel.read_bytes() == b'Never read or change diagnostic fixture contents.'
    assert json.loads(capsys.readouterr().out) == result


def test_nested_application_commands_share_one_actual_lease(installed, monkeypatch):
    from carr_library import installation_lease as leases
    root, _, _, _ = installed
    original, events = leases.installation_lease, []

    @contextmanager
    def observed(*args, **kwargs):
        events.append('enter')
        with original(*args, **kwargs):
            yield
        events.append('leave')

    monkeypatch.setattr(leases, 'installation_lease', observed)
    with leases.application_lease(prefix=root / 'app/.venv'):
        with leases.application_lease(prefix=root / 'app/.venv'):
            assert events == ['enter']
        assert events == ['enter']
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with original(root, exclusive=True):
                pytest.fail('The outer operation lost its installation lease.')
    assert events == ['enter', 'leave']
    with original(root, exclusive=True):
        pass


def test_concurrent_application_jobs_keep_lease_until_the_last_finishes(installed):
    root, _, _, _ = installed
    ready = [threading.Event(), threading.Event()]
    release = [threading.Event(), threading.Event()]

    def job(index):
        with application_lease(prefix=root / 'app/.venv'):
            ready[index].set()
            assert release[index].wait(5), 'The test must release every actual worker.'

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(job, i) for i in range(2)]
        try:
            assert all(event.wait(2) for event in ready)
            release[0].set()
            futures[0].result(2)
            with pytest.raises(RuntimeError, match='Close Resonance'):
                with installation_lease(root, exclusive=True):
                    pytest.fail('Maintenance was admitted while the second job was active.')
        finally:
            for event in release:
                event.set()
            for future in futures:
                future.result(3)
    with installation_lease(root, exclusive=True):
        pass


@pytest.mark.parametrize('module,entry', [
    ('carr_library.__main__', 'main'),
    ('carr_library.extract.ocr_model_catalog', 'main'),
    ('carr_library.security.__main__', 'main'),
    ('carr_library.bibliography_cli', 'main'),
    ('carr_library.assistant.cli', 'main'),
    ('carr_library.operations_cli', 'main'),
    ('carr_library.sync.cli', 'main'),
], ids=['desktop-main', 'ocr-models', 'trust', 'bibliography', 'assistant', 'operations', 'sync'])
def test_every_supported_cli_refuses_work_during_maintenance(installed, monkeypatch, capsys, module, entry):
    root, _, _, _ = installed
    command = getattr(importlib.import_module(module), entry)
    monkeypatch.setattr(sys, 'prefix', str(root / 'app/.venv'))
    with installation_lease(root, exclusive=True):
        # Even argparse's successful --help exit must not run before this guard.
        assert command(['--help']) == 1
    assert 'Close Resonance' in capsys.readouterr().err


def test_shared_entrypoint_preserves_generator_arguments_and_operation_errors(installed, monkeypatch):
    from carr_library.installation_lease import installed_entrypoint
    root, _, _, _ = installed
    monkeypatch.setattr(sys, 'prefix', str(root / 'app/.venv'))

    @installed_entrypoint
    def command(arguments):
        assert arguments == ['literal', 'Україна']
        raise ValueError('Existing CLI error semantics are preserved.')

    with pytest.raises(ValueError, match='Existing CLI error'):
        command(value for value in ['literal', 'Україна'])
    with installation_lease(root, exclusive=True):
        pass


@pytest.mark.parametrize('state', ['absent-key', 'incomplete-key', 'complete-key'])
def test_native_probe_does_not_treat_incomplete_registry_as_an_empty_account(monkeypatch, state):
    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def open_key(root, name, reserved, flags):
        assert name == probe.REGISTRY
        if state == 'absent-key':
            raise FileNotFoundError('No product registration')
        return Key()

    def query(key, name):
        if state == 'incomplete-key':
            raise FileNotFoundError('An existing registration has no required value')
        return 'synthetic ' + name, 1

    module = SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=2, KEY_WOW64_64KEY=4,
                             OpenKey=open_key, QueryValueEx=query)
    monkeypatch.setitem(sys.modules, 'winreg', module)
    if state == 'incomplete-key':
        with pytest.raises(FileNotFoundError, match='existing registration'):
            probe.registry()
    elif state == 'absent-key':
        assert probe.registry() is None
    else:
        assert set(probe.registry()) == {'InstallLocation', 'UninstallString', 'ModifyPath', 'NoModify'}


@pytest.mark.parametrize('changed', [None, 'displayname', 'displayversion',
    'modifypath', 'uninstallstring', 'shortcuts'],
    ids=['generated-contract', 'implicit-versioned-name', 'wrong-version',
         'foreign-repair-path', 'uninstall-extra-argument', 'missing-shortcut'])
def test_generated_standard_setup_registration_matches_strict_update_health(tmp_path, payload, changed):
    """Exercise the actual generated producer name, not a canned desired value.

    Inno defaults UninstallDisplayName to AppVerName (which includes version).
    The fixed name is therefore explicit; version remains independently bound.
    Native registry/Inno acceptance still belongs to the two-setup Windows gate.
    """
    from carr_library.security.windows_registration import WindowsRegistration, LINKS
    bundle, expected = payload
    output = tmp_path / 'generated-health-contract'
    prepared = build.prepare(bundle, output, manifest_sha256=expected)
    generated = (output / 'ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    section = generated.split('[Setup]\n', 1)[1].split('\n[Files]', 1)[0]
    directives = dict(line.split('=', 1) for line in section.splitlines()
                      if line and not line.startswith(';') and '=' in line)
    assert directives['AppVersion'] == prepared['application_version']
    assert directives['UninstallDisplayName'] == directives['AppName']
    root = tmp_path / 'Real synthetic root Україна Ω'
    root.mkdir()
    values = {
        'InstallLocation': {'type': 1, 'value': str(root)},
        'DisplayName': {'type': 1, 'value': directives['UninstallDisplayName']},
        'DisplayVersion': {'type': 1, 'value': directives['AppVersion']},
        'ModifyPath': {'type': 1, 'value': '"' + str(root / 'maintenance/ResonanceSetup.exe') + '"'},
        'UninstallString': {'type': 1, 'value': '"' + str(root / 'unins000.exe') + '"'},
    }
    shortcuts = dict.fromkeys(LINKS, 'synthetic-present-bytes')
    if changed == 'displayname':
        values['DisplayName']['value'] = directives['AppName'] + ' ' + directives['AppVersion']
    elif changed == 'displayversion':
        values['DisplayVersion']['value'] = '99.0.0'
    elif changed == 'modifypath':
        values['ModifyPath']['value'] = '"' + str(tmp_path / 'foreign/ResonanceSetup.exe') + '"'
    elif changed == 'uninstallstring':
        values['UninstallString']['value'] += ' /UNREVIEWED'
    elif changed == 'shortcuts':
        shortcuts[LINKS[0]] = None
    native = WindowsRegistration.__new__(WindowsRegistration)
    native.snapshot = lambda selected: dict(values=values, shortcuts=shortcuts)
    assert native.health(root, SimpleNamespace(version=prepared['application_version'])) is (changed is None)
    assert native.health_failure == (None if changed is None else 'registration-' + changed)



@pytest.mark.parametrize('outcome', ['nonzero', 'timeout', 'success'])
def test_bootstrap_diagnostic_reaches_error_output_only_after_job_cleanup(
        tmp_path, monkeypatch, capsys, outcome):
    events, streams = [], []
    url = 'https://aka.ms/vc14/vc_redist.x64.exe'
    message = 'Потрібен Microsoft Visual C++ (x64).\n' + url + '\nInstall or repair, then retry.'
    timeout_error = subprocess.TimeoutExpired(['original bootstrap command'], 1800)
    original_tail = service._bootstrap_error_tail

    class Child:
        def wait(self, *, timeout):
            events.append('wait')
            if outcome == 'timeout':
                raise timeout_error
            return 9 if outcome == 'nonzero' else 0

        def close(self):
            events.append('quiescent')
            return True

    def start(command, **kwargs):
        output = kwargs['stdout']
        streams.append(output)
        assert output is kwargs['stderr']
        output.write(b'EARLY INSTALLER OUTPUT MUST STAY PRIVATE\n'
                     + b'x' * (2 * service.BOOTSTRAP_ERROR_BYTES)
                     + b'\n\xff' + message.encode('utf-8') + b'\x00\x1b')
        output.flush()
        return Child()

    def tail(output):
        assert events[-1] == 'quiescent'
        events.append('diagnostic')
        return original_tail(output)

    from carr_library.audio.capture_types import AudioCleanupPending
    monkeypatch.setattr(service, 'os', SimpleNamespace(name='nt', environ={}))
    monkeypatch.setattr(service, '_process_api',
                        lambda: SimpleNamespace(JobProcess=start, AudioCleanupPending=AudioCleanupPending))
    monkeypatch.setattr(service, '_bootstrap_error_tail', tail)
    if outcome == 'success':
        service._bootstrap(tmp_path / 'program')
        assert events == ['wait', 'quiescent']
        assert capsys.readouterr().err == ''
    else:
        expected = subprocess.TimeoutExpired if outcome == 'timeout' else subprocess.CalledProcessError
        with pytest.raises(expected) as caught:
            service._bootstrap(tmp_path / 'program')
        error = caught.value
        if outcome == 'timeout':
            assert error is timeout_error
            assert error.cmd == ['original bootstrap command'] and error.timeout == 1800
        else:
            assert error.returncode == 9
            assert error.cmd[-1] == str(tmp_path / 'program/install_windows.py')
        assert events == ['wait', 'quiescent', 'diagnostic']
        assert message in error.stderr and '\ufffd' in error.stderr
        assert '\x00' not in error.stderr and '\x1b' not in error.stderr
        assert len(error.stderr) <= service.BOOTSTRAP_ERROR_BYTES
        service._report_failure(error)
        visible = capsys.readouterr().err
        assert visible.startswith('Resonance setup: ')
        assert message in visible
        assert visible.index(url) > visible.index('Offline installer details:')
        assert 'EARLY INSTALLER OUTPUT MUST STAY PRIVATE' not in visible
        assert len(visible) <= service.BOOTSTRAP_ERROR_BYTES + 2200
    assert streams and all(stream.closed for stream in streams)


@pytest.mark.parametrize('failure', ['read', 'print'])
def test_diagnostic_failure_keeps_original_bootstrap_failure(
        tmp_path, monkeypatch, capsys, failure):
    events = []
    actual = service.tempfile.TemporaryFile(mode='w+b')

    class Capture:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            actual.close()

        def __getattr__(self, name):
            return getattr(actual, name)

        def read(self, size):
            assert events == ['quiescent']
            assert size == service.BOOTSTRAP_ERROR_BYTES
            if failure == 'read':
                raise OSError('synthetic diagnostic read failure')
            return actual.read(size)

    class Child:
        def wait(self, *, timeout):
            return 23

        def close(self):
            events.append('quiescent')
            return True

    def start(command, **kwargs):
        kwargs['stdout'].write('Установіть Microsoft Visual C++.\n'.encode('utf-8'))
        kwargs['stdout'].flush()
        return Child()

    from carr_library.audio.capture_types import AudioCleanupPending
    monkeypatch.setattr(service, 'os', SimpleNamespace(name='nt', environ={}))
    monkeypatch.setattr(service, 'tempfile', SimpleNamespace(TemporaryFile=lambda **kwargs: Capture()))
    monkeypatch.setattr(service, '_process_api',
                        lambda: SimpleNamespace(JobProcess=start, AudioCleanupPending=AudioCleanupPending))
    with pytest.raises(subprocess.CalledProcessError) as caught:
        service._bootstrap(tmp_path / 'program')
    error = caught.value
    assert error.returncode == 23 and error.cmd[-1].endswith('install_windows.py')
    assert events == ['quiescent'] and actual.closed
    if failure == 'read':
        assert error.stderr is None
        service._report_failure(error)
        visible = capsys.readouterr().err
        assert 'exit status 23' in visible
        assert 'synthetic diagnostic read failure' not in visible
        assert 'Offline installer details:' not in visible
    else:
        assert 'Microsoft Visual C++' in error.stderr

        class BrokenStderr:
            def write(self, text):
                raise OSError('synthetic diagnostic print failure')

        monkeypatch.setattr(service, 'sys', SimpleNamespace(stderr=BrokenStderr()))
        service._report_failure(error)
        assert error.returncode == 23
        assert capsys.readouterr().err == ''


def test_generated_setup_passes_bounded_diagnostics_to_visible_failure_paths(tmp_path, payload):
    build.prepare(payload[0], tmp_path / 'diagnostic-setup', manifest_sha256=payload[1])
    source = (tmp_path / 'diagnostic-setup/ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    helper = source.split('function RunHelper(', 1)[1].split('function CacheNeeded', 1)[0]
    assert helper.index("HelperOutput := '';") < helper.index('ExecAndLogOutput')
    assert helper.index('HelperOutputTruncated := False;') < helper.index('ExecAndLogOutput')
    assert 'ExitCode, @CaptureHelperOutput) and (ExitCode = 0)' in helper
    assert "if HelperOutput <> '' then Log(HelperOutput);" in helper
    callback = source.split('procedure CaptureHelperOutput(', 1)[1].split('function WithHelperDetails', 1)[0]
    assert 'MaxHelperOutput = 8192;' in source
    assert 'Copy(Tail, Length(Tail) - MaxHelperOutput + 1, MaxHelperOutput)' in callback
    assert 'Copy(HelperOutput, Length(HelperOutput) - MaxHelperOutput + 1, MaxHelperOutput)' in callback
    prepare = source.split('function PrepareToInstall', 1)[1].split('procedure CurStepChanged', 1)[0]
    for operation in ('prerequisites', 'preflight', 'check', 'install', 'upgrade-check', 'upgrade'):
        start = "if not RunHelper('" + operation + "', "
        failure = prepare.split(start, 1)[1].split('end;', 1)[0]
        assert 'Result := WithHelperDetails(Result);' in failure
        assert failure.index('WithHelperDetails') < failure.index('Exit;')
    uninstall = source.split('function InitializeUninstall', 1)[1]
    assert "RaiseException(WithHelperDetails('The owned-file manifest" in uninstall
    assert "RaiseException(WithHelperDetails('Program files changed" in uninstall
    assert 'SuppressibleMsgBox(GetExceptionMessage, mbError, MB_OK, IDOK)' in uninstall
    entrypoint = (ROOT / 'packaging/windows_installer/maintenance.py').read_text(encoding='utf-8')
    final = entrypoint.split("if __name__ == '__main__':", 1)[1]
    assert '_report_failure(error)' in final and 'raise SystemExit(1)' in final


def prerequisite_payload(payload, packages=('wxpython', 'onnxruntime')):
    """Use actual sealed files and pin admission; no fixture executable runs."""
    root, _ = payload
    rows = [('universal-research-library', '3.0.0',
             root / 'wheelhouse/universal_research_library-3.0.0-py3-none-any.whl')]
    for name in packages:
        wheel = root / 'wheelhouse' / (name.replace('-', '_') + '-1.0-py3-none-any.whl')
        with ZipFile(wheel, 'w') as archive:
            archive.writestr(name.replace('-', '_') + '-1.0.dist-info/METADATA',
                             'Metadata-Version: 2.3\nName: ' + name + '\nVersion: 1.0\n')
        rows.append((name, '1.0', wheel))
    (root / 'install.lock').write_bytes(('\n'.join(
        name + '==' + version + ' --hash=sha256:' + checksum(wheel.read_bytes())
        for name, version, wheel in rows) + '\n').encode('ascii'))
    return root, reseal(root)


def test_standard_prerequisite_failure_is_read_only_and_same_setup_can_retry(
        tmp_path, payload, monkeypatch, capsys):
    bundle, expected = prerequisite_payload(payload)
    root = tmp_path / 'Installed Resonance Ω'
    setup = tmp_path / 'ResonanceSetup.exe'
    setup.write_bytes(b'SYNTHETIC setup fixture, never executed')
    setup_hash = checksum(setup.read_bytes())
    research = tmp_path / 'existing research.sqlite'
    research.write_bytes(b'private research remains unchanged')
    before = service.inventory(tmp_path)
    available, probes = False, []

    def system_runtime(names):
        assert not root.exists()
        probes.append(tuple(names))
        return [] if available else [name + ' (Windows error 126)' for name in names]

    monkeypatch.setattr(service.verifier, '_system_runtime_errors', system_runtime)
    command = ['prerequisites', '--root', str(root), '--bundle-sha256', expected,
               '--setup-sha256', setup_hash, '--payload', str(bundle)]
    with monkeypatch.context() as guards:
        guards.setattr(service, 'preflight', lambda *args: pytest.fail('Prerequisites created a managed root.'))
        guards.setattr(service.shutil, 'copytree', lambda *args, **kwargs: pytest.fail('Prerequisites copied payload.'))
        guards.setattr(service, '_bootstrap', lambda *args: pytest.fail('Prerequisites launched installation.'))
        with pytest.raises(RuntimeError, match='Visual C\\+\\+') as failure:
            service.main(command)
        service._report_failure(failure.value)
        visible = capsys.readouterr().err
        assert 'https://aka.ms/vc14/vc_redist.x64.exe' in visible
        assert 'MSVCP140.dll' in visible and 'MSVCP140_1.dll' in visible
        assert 'знову запустіть ResonanceSetup.exe' in visible
        assert 'run ResonanceSetup.exe again' in visible and 'Install.cmd' not in visible
        assert service.inventory(tmp_path) == before
        assert not root.exists() and not list(tmp_path.glob(root.name + '-incomplete-*'))

        available = True
        assert service.main(command) == 0
        result = json.loads(capsys.readouterr().out)
        assert result == {'status': 'PASS', 'operation': 'prerequisites', 'bundle_sha256': expected}
        assert service.inventory(tmp_path) == before
        assert probes == [('MSVCP140.dll', 'MSVCP140_1.dll')] * 2

    result = service.install(bundle, root, expected, setup_hash,
                             runner=synthetic_bootstrap, setup_source=setup)
    assert result['operation'] == 'install'
    assert service.marker(root)['state'] == 'complete'
    assert (root / 'app/.venv/.installation-complete').is_file()
    assert research.read_bytes() == b'private research remains unchanged'


@pytest.mark.parametrize('damage', ['manifest-identity', 'wheel-bytes', 'lock-option', 'lock-wheel-mismatch'])
def test_standard_prerequisites_verify_payload_and_plan_before_system_loading(
        payload, monkeypatch, damage):
    root, expected = prerequisite_payload(payload)
    if damage == 'manifest-identity':
        expected = '0' * 64
    elif damage == 'wheel-bytes':
        (root / 'wheelhouse/wxpython-1.0-py3-none-any.whl').write_bytes(b'changed sealed wheel')
    else:
        if damage == 'lock-option':
            with (root / 'install.lock').open('ab') as stream:
                stream.write(b'--index-url https://invalid.example/\n')
        else:
            raw = (root / 'install.lock').read_bytes()
            (root / 'install.lock').write_bytes(raw.replace(
                checksum((root / 'wheelhouse/wxpython-1.0-py3-none-any.whl').read_bytes()).encode(), b'0' * 64))
        expected = reseal(root)
    before = service.inventory(root)
    monkeypatch.setattr(service.verifier, '_system_runtime_errors',
                        lambda *args: pytest.fail('Unverified payload reached Windows DLL loading.'))
    with pytest.raises(ValueError):
        service.prerequisites(root, expected)
    assert service.inventory(root) == before


@pytest.mark.parametrize('packages, expected_dlls', [
    ((), ()), (('wxpython-extra', 'onnxruntime-helper'), ()),
    (('wxpython',), ('MSVCP140.dll',)),
    (('onnxruntime',), ('MSVCP140.dll', 'MSVCP140_1.dll')),
])
def test_standard_prerequisites_use_only_exact_payload_dependencies(payload, monkeypatch, packages, expected_dlls):
    root, expected = prerequisite_payload(payload, packages)
    probes = []

    def system_runtime(names):
        probes.append(tuple(names))
        return []

    monkeypatch.setattr(service.verifier, '_system_runtime_errors', system_runtime)
    before = service.inventory(root)
    assert service.prerequisites(root, expected)['status'] == 'PASS'
    assert probes == ([expected_dlls] if expected_dlls else [])
    assert service.inventory(root) == before


def test_standard_prerequisites_preserve_verified_private_native_route(payload, monkeypatch):
    root, _ = prerequisite_payload(payload)
    for name in ('native-runtime/native-manifest.json', 'native-runtime/bin/msvcp140.dll',
                 'native-runtime/bin/msvcp140_1.dll'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('SYNTHETIC sealed input, never executed: ' + name).encode())
    reseal(root)
    manifest = json.loads((root / 'bundle-manifest.json').read_bytes())
    manifest['bundled_native_runtime'] = True
    raw = (json.dumps(manifest, sort_keys=True) + '\n').encode()
    (root / 'bundle-manifest.json').write_bytes(raw)
    monkeypatch.setattr(service.verifier, '_system_runtime_errors',
                        lambda *args: pytest.fail('A verified private supplement must keep its native checks.'))
    assert service.prerequisites(root, checksum(raw))['status'] == 'PASS'
    (root / 'native-runtime/bin/msvcp140.dll').write_bytes(b'damaged')
    with pytest.raises(ValueError):
        service.prerequisites(root, checksum(raw))


def test_standard_prerequisite_refusal_leaves_existing_installation_unchanged(installed, monkeypatch):
    root, payload, previous, setup = installed
    source, expected = prerequisite_payload((payload, previous))
    before = service.inventory(root)
    monkeypatch.setattr(service.verifier, '_system_runtime_errors',
                        lambda names: ['MSVCP140_1.dll (Windows error 126)'])
    with pytest.raises(RuntimeError, match='ResonanceSetup.exe'):
        service.main(['prerequisites', '--root', str(root), '--bundle-sha256', expected,
                      '--setup-sha256', setup, '--payload', str(source)])
    assert service.inventory(root) == before
    assert service.owned(root, previous, setup)['bundle_sha256'] == previous
    assert not list(root.parent.glob(root.name + '-recovery-*'))


def test_standard_prerequisite_cli_requires_captured_payload(tmp_path, monkeypatch):
    root = tmp_path / 'untouched root'
    monkeypatch.setattr(service, 'preflight', lambda *args: pytest.fail('Missing payload created a root.'))
    with pytest.raises(SystemExit) as failure:
        service.main(['prerequisites', '--root', str(root), '--bundle-sha256', 'a' * 64,
                      '--setup-sha256', 'b' * 64])
    assert failure.value.code == 2 and not root.exists()


def test_generated_setup_checks_prerequisites_before_program_mutation(tmp_path, payload):
    build.prepare(payload[0], tmp_path / 'prerequisite-setup', manifest_sha256=payload[1])
    source = (tmp_path / 'prerequisite-setup/ResonanceSetup.iss').read_text(encoding='utf-8-sig')
    helper = source.split('function RunHelper(', 1)[1].split('function CacheNeeded', 1)[0]
    admission = helper.split("if (Operation = 'prerequisites')", 1)[1].split('if UpgradeProof', 1)[0]
    assert "' --payload ' + Quote(Bootstrap + '\\payload')" in admission
    prepare = source.split('function PrepareToInstall', 1)[1].split('procedure CurStepChanged', 1)[0]
    gate = prepare.index("RunHelper('prerequisites', False)")
    assert prepare.index("ExtractTemporaryFiles('{tmp}\\helpers\\*')") < gate
    for operation in ('preflight', 'check', 'install', 'upgrade-check', 'upgrade'):
        assert gate < prepare.index("RunHelper('" + operation + "'")
    assert gate < prepare.index('AcquireLease')
    failure = prepare[gate:].split('end;', 1)[0]
    assert 'ResonanceSetup.exe again' in failure and 'WithHelperDetails' in failure
    assert failure.index('WithHelperDetails') < failure.index('Exit;')
    assert 'Prepared := True' not in failure

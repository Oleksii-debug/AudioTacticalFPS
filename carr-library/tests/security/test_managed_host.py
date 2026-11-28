"""Portable admission controls for the fixed installed maintenance host.

The temporary prefix and real Distribution/RECORD are explicit filesystem
fixtures. Runtime-location flags are boundary doubles; the seven helper files
and their successful module imports are the unchanged committed sources. No
Windows setup, vault operation or native child is executed by this suite.
"""
import base64
import csv
from hashlib import sha256
import importlib.metadata
import importlib.util
import io
import os
from pathlib import Path
import py_compile
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from carr_library.security import __main__ as command
from carr_library.security._files import TrustError


ROOT = Path(__file__).resolve().parents[2]
HELPERS = {
    'maintenance.py': 'packaging/windows_installer/maintenance.py',
    'bundle_verifier.py': 'packaging/install_windows.py',
    'installation_lease.py': 'src/carr_library/installation_lease.py',
    'managed_installation.py': 'src/carr_library/managed_installation.py',
    'windows_job.py': 'src/carr_library/audio/windows_job.py',
    'cleanup.py': 'src/carr_library/audio/cleanup.py',
    'capture_types.py': 'src/carr_library/audio/capture_types.py',
}


def _record_hash(value):
    return 'sha256=' + base64.urlsafe_b64encode(sha256(value).digest()).rstrip(b'=').decode('ascii')


def _write_record(host):
    output = io.StringIO(newline='')
    csv.writer(output, lineterminator='\n').writerows(host.rows)
    host.record.write_text(output.getvalue(), encoding='utf-8')


def _record_path(path, site):
    return Path(os.path.relpath(path, site)).as_posix()


@pytest.fixture
def host(tmp_path, monkeypatch):
    prefix = tmp_path / 'trusted-host'
    site = prefix / 'Lib/site-packages'
    source = site / 'carr_library/security/__main__.py'
    source.parent.mkdir(parents=True)
    source.write_bytes((ROOT / 'src/carr_library/security/__main__.py').read_bytes())
    executable = prefix / 'Scripts/python.exe'
    executable.parent.mkdir()
    executable.write_bytes(b'Explicit runtime-path fixture; never executed.\n')
    root = prefix / 'share/resonance-maintenance'
    for relative in HELPERS.values():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / relative).read_bytes())
    metadata = site / 'universal_research_library-0.2.0.dev3.dist-info'
    metadata.mkdir()
    (metadata / 'METADATA').write_text(
        'Metadata-Version: 2.4\nName: universal-research-library\nVersion: 0.2.0.dev3\n',
        encoding='utf-8')
    record = metadata / 'RECORD'
    files = [source, metadata / 'METADATA', *(root / item for item in HELPERS.values())]
    rows = [[_record_path(path, site), _record_hash(path.read_bytes()), str(path.stat().st_size)]
            for path in files]
    rows.append([_record_path(record, site), '', ''])
    runtime = SimpleNamespace(prefix=str(prefix), executable=str(executable),
        flags=SimpleNamespace(isolated=1), dont_write_bytecode=True, pycache_prefix=None)
    distribution = importlib.metadata.Distribution.at(metadata)
    selected = []
    original_distribution = importlib.metadata.distribution
    def lookup(name):
        if name != 'universal-research-library':
            return original_distribution(name)
        selected.append(name)
        assert name == 'universal-research-library'
        return distribution
    targets = [tmp_path / name for name in ('program', 'data', 'recovery')]
    for path in targets:
        path.mkdir()
        (path / 'preserve.txt').write_bytes(b'Unchanged owner data.\n')
    fixture = SimpleNamespace(prefix=prefix, site=site, source=source, root=root,
        executable=executable, metadata=metadata, record=record, rows=rows,
        runtime=runtime, distribution=distribution, selected=selected, targets=targets)
    _write_record(fixture)
    # The actual imports below also suppress bytecode; the public host guard
    # receives the explicitly described location/flag fixture, not this process.
    monkeypatch.setattr(sys, 'dont_write_bytecode', True)
    monkeypatch.setattr(sys, 'pycache_prefix', None)
    monkeypatch.setattr(command, 'sys', runtime)
    monkeypatch.setattr(command, '__file__', str(source))
    monkeypatch.setattr(command.importlib.metadata, 'distribution', lookup)
    return fixture


def _load(host):
    return command._host_maintenance(*host.targets)


def _refuses_before_helper_execution(host, monkeypatch, message):
    def execute_forbidden(*args, **kwargs):
        pytest.fail('An unadmitted maintenance helper was executed.')
    with monkeypatch.context() as boundary:
        boundary.setattr(command, 'exec', execute_forbidden, raising=False)
        with pytest.raises(TrustError, match=message):
            _load(host)


def test_fixed_host_loads_the_actual_seven_sources_without_touching_target_data(host):
    before = {path: path.read_bytes() for root in host.targets for path in root.rglob('*')
              if path.is_file()}
    module, proof = _load(host)
    assert host.selected == ['universal-research-library']
    assert command._HOST_HELPERS == HELPERS
    assert set(module.HELPERS) == set(HELPERS)
    assert proof['schema'] == 'carr-installed-maintenance-host/1'
    assert proof['package_version'] == '0.2.0.dev3'
    assert proof['files'] == {
        name: sha256((ROOT / relative).read_bytes()).hexdigest()
        for name, relative in HELPERS.items()}
    for name, relative in HELPERS.items():
        assert module.HELPERS[name] == host.root / relative
        assert module.HELPERS[name].read_bytes() == (ROOT / relative).read_bytes()
    assert Path(module.lease_module.__file__) == module.HELPERS['installation_lease.py']
    assert Path(module.verifier.__file__) == module.HELPERS['bundle_verifier.py']
    assert Path(module.upgrade_protocol.__file__) == module.HELPERS['managed_installation.py']
    modules_before = set(sys.modules)
    try:
        api = module._process_api()
        for item, name in ((api.JobProcess, 'windows_job.py'),
                           (api.pending_cleanup, 'cleanup.py'),
                           (api.AudioCleanupPending, 'capture_types.py')):
            assert Path(sys.modules[item.__module__].__file__) == module.HELPERS[name]
    finally:
        for name in set(sys.modules) - modules_before:
            if name.startswith('_resonance_installer_process_'):
                del sys.modules[name]
    assert {path: path.read_bytes() for root in host.targets for path in root.rglob('*')
            if path.is_file()} == before
    assert {path.relative_to(host.root).as_posix() for path in host.root.rglob('*')
            if path.is_file()} == set(HELPERS.values())


@pytest.mark.parametrize('name', tuple(HELPERS))
def test_each_missing_fixed_helper_is_refused_before_execution(host, monkeypatch, name):
    (host.root / HELPERS[name]).unlink()
    _refuses_before_helper_execution(host, monkeypatch, 'inventory is incomplete')


@pytest.mark.parametrize('name', tuple(HELPERS))
def test_each_changed_helper_is_refused_against_the_real_installed_record(host, monkeypatch, name):
    path = host.root / HELPERS[name]
    path.write_bytes(path.read_bytes() + b'\n# Different from the installed wheel.\n')
    _refuses_before_helper_execution(host, monkeypatch, 'differs from its installed wheel record')


@pytest.mark.parametrize('change', ('missing', 'duplicate', 'wrong-hash', 'wrong-size', 'weak-hash'))
def test_helper_record_cannot_be_missing_duplicated_or_inconsistent(host, monkeypatch, change):
    selected = _record_path(host.root / HELPERS['maintenance.py'], host.site)
    row = next(row for row in host.rows if row[0] == selected)
    if change == 'missing':
        host.rows.remove(row)
    elif change == 'duplicate':
        host.rows.append(list(row))
    elif change == 'wrong-hash':
        row[1] = _record_hash(b'Other source bytes')
    elif change == 'wrong-size':
        row[2] = str(int(row[2]) + 1)
    else:
        row[1] = 'sha1=' + '0' * 40
    _write_record(host)
    _refuses_before_helper_execution(host, monkeypatch,
        'declare all seven|duplicate maintenance helper|differs from its installed wheel record')


@pytest.mark.parametrize('change', (
    'missing', 'duplicate', 'changed-command', 'foreign-origin', 'wrong-size', 'weak-hash',
))
def test_current_command_must_match_one_real_host_record(host, monkeypatch, change):
    selected = _record_path(host.source, host.site)
    row = next(row for row in host.rows if row[0] == selected)
    if change == 'missing':
        host.rows.remove(row)
    elif change == 'duplicate':
        host.rows.append(list(row))
    elif change == 'changed-command':
        host.source.write_bytes(host.source.read_bytes() + b'\n# Changed command.\n')
    elif change == 'foreign-origin':
        other = host.prefix / 'other-package/security/__main__.py'
        other.parent.mkdir(parents=True)
        other.write_bytes(host.source.read_bytes())
        row[0] = _record_path(other, host.site)
    elif change == 'wrong-size':
        row[2] = str(int(row[2]) + 1)
    else:
        row[1] = 'sha1=' + '0' * 40
    _write_record(host)
    _refuses_before_helper_execution(host, monkeypatch,
        'not from the selected installed host wheel|differs from its installed host wheel record')


@pytest.mark.parametrize('extra', ('foreign-file', 'foreign-directory', 'bytecode'))
def test_unlisted_helper_namespace_entries_are_refused(host, monkeypatch, extra):
    if extra == 'foreign-file':
        (host.root / 'packaging/windows_installer/other.py').write_bytes(b'Unlisted code.\n')
    elif extra == 'foreign-directory':
        (host.root / 'unlisted-empty-directory').mkdir()
    else:
        directory = host.root / 'packaging/windows_installer/__pycache__'
        directory.mkdir()
        (directory / 'maintenance.cpython-311.pyc').write_bytes(b'Unlisted bytecode.\n')
    _refuses_before_helper_execution(host, monkeypatch, 'Unexpected (file|directory)')


def test_record_cannot_admit_an_unlisted_helper_even_when_it_has_no_disk_file(host, monkeypatch):
    path = host.root / 'packaging/windows_installer/undeclared.py'
    host.rows.append([_record_path(path, host.site), _record_hash(b'Unknown'), '7'])
    _write_record(host)
    _refuses_before_helper_execution(host, monkeypatch, 'unexpected or duplicate maintenance helper')


@pytest.mark.parametrize('condition', ('absent', 'too-many'))
def test_host_provenance_is_required_and_bounded(host, monkeypatch, condition):
    if condition == 'absent':
        host.record.unlink()
    else:
        row = next(row for row in host.rows if row[0].endswith('/METADATA'))
        host.rows.extend([list(row) for _ in range(10001 - len(host.rows))])
        _write_record(host)
    _refuses_before_helper_execution(host, monkeypatch, 'no bounded file provenance')


@pytest.mark.parametrize('selected', range(3), ids=('program', 'data', 'recovery'))
@pytest.mark.parametrize('position', ('inside-host', 'contains-host', 'same-host'))
def test_host_must_be_disjoint_from_each_mutable_owner_root(host, monkeypatch, selected, position):
    if position == 'inside-host':
        path = host.prefix / 'selected-owner'
        path.mkdir()
    elif position == 'contains-host':
        path = host.prefix.parent
    else:
        path = host.prefix
    host.targets[selected] = path
    _refuses_before_helper_execution(host, monkeypatch, 'environment separate')


@pytest.mark.parametrize('selected', ('command', 'executable'))
def test_current_code_and_interpreter_must_be_inside_the_installed_host(host, monkeypatch, selected):
    outside = host.prefix.parent / ('outside-' + selected)
    outside.write_bytes(b'Foreign runtime location; never executed.\n')
    if selected == 'command':
        monkeypatch.setattr(command, '__file__', str(outside))
    else:
        host.runtime.executable = str(outside)
    _refuses_before_helper_execution(host, monkeypatch, 'installed external host wheel')


@pytest.mark.parametrize('condition', ('not-isolated', 'bytecode-writes', 'external-bytecode-cache'))
def test_fixed_host_requires_its_explicit_runtime_profile(host, monkeypatch, condition):
    if condition == 'not-isolated':
        host.runtime.flags.isolated = 0
    elif condition == 'bytecode-writes':
        host.runtime.dont_write_bytecode = False
    else:
        # cache_from_source includes the absolute source directory. Keep the
        # owned cache prefix short rather than duplicating pytest's long path.
        with TemporaryDirectory(prefix='c-') as directory:
            cache = Path(directory)
            host.runtime.pycache_prefix = str(cache)
            with monkeypatch.context() as runtime:
                runtime.setattr(sys, 'pycache_prefix', str(cache))
                source = host.root / HELPERS['installation_lease.py']
                destination = Path(importlib.util.cache_from_source(str(source)))
                destination.parent.mkdir(parents=True)
                py_compile.compile(str(source), cfile=str(destination), doraise=True)
                assert destination.is_file() and not destination.is_relative_to(host.root)
            _refuses_before_helper_execution(host, monkeypatch, 'external maintenance host|bytecode|cache')
        return
    _refuses_before_helper_execution(host, monkeypatch, 'external maintenance host|bytecode|cache')


def test_helper_hardlink_cannot_pass_as_a_private_regular_source(host, monkeypatch):
    source = host.root / HELPERS['maintenance.py']
    alias = host.prefix.parent / 'linked-maintenance.py'
    os.link(source, alias)
    assert source.stat().st_nlink == 2
    _refuses_before_helper_execution(host, monkeypatch, 'ordinary, unlinked local file')

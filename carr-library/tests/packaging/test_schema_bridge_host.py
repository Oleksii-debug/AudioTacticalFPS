"""Real file/Git/wheel binding for the external genuine schema5 command.

Tiny synthetic wheel archives exercise the existing source oracle. No product
wheel is built or installed, and these tests claim no Windows execution.
"""
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def host():
    spec = importlib.util.spec_from_file_location('actual_schema5_bridge_host_entry',
                ROOT / 'packaging/windows_installer/schema_bridge.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('operation', ['existing', 'new-recovery'])
def test_parent_alias_is_refused_before_host_loading(host, tmp_path, operation):
    source = tmp_path / 'actual-host'
    source.mkdir()
    nested = source / 'child'
    nested.mkdir()
    selected = nested / '..' / ('new-recovery' if operation == 'new-recovery' else '.')
    with pytest.raises(RuntimeError, match='parent aliases'):
        host._owner(selected, allow_absent=operation == 'new-recovery')
    assert not (source / 'new-recovery').exists()


def test_only_absent_recovery_leaf_is_allowed_and_existing_identities_are_resolved(host, tmp_path):
    existing = tmp_path / 'Existing Ω'
    existing.mkdir()
    before = existing.lstat()
    selected = host._owner(existing)
    assert selected == existing.resolve()
    assert (selected.stat().st_dev, selected.stat().st_ino) == (before.st_dev, before.st_ino)
    future = existing / 'new-recovery'
    assert host._owner(future, allow_absent=True) == future
    assert not future.exists()
    with pytest.raises(RuntimeError, match='existing program'):
        host._owner(future)


@pytest.mark.parametrize('relation', ['host-inside-owner', 'owner-inside-host', 'equal'])
def test_both_host_containment_directions_are_refused(host, tmp_path, relation):
    outer = tmp_path / 'actual-tree'
    inner = outer / 'child'
    inner.mkdir(parents=True)
    if relation == 'host-inside-owner':
        selected, owner = inner, outer
    elif relation == 'owner-inside-host':
        selected, owner = outer, inner
    else:
        selected = owner = outer
    with pytest.raises(RuntimeError, match='disjoint'):
        host._outside(selected, (owner,))


@pytest.mark.parametrize('interruption', [OSError, KeyboardInterrupt, SystemExit])
def test_fdopen_transfer_failure_closes_the_actual_descriptor(host, tmp_path, monkeypatch, interruption):
    path = tmp_path / 'actual-reviewed-file.py'
    path.write_bytes(b'pass\n')
    actual_open, opened = os.open, []
    def record(*args, **kwargs):
        fd = actual_open(*args, **kwargs)
        opened.append(fd)
        return fd
    def interrupted(*args, **kwargs):
        raise interruption('Transfer of the real owned descriptor failed.')
    with monkeypatch.context() as patch:
        patch.setattr(host.os, 'open', record)
        patch.setattr(host.os, 'fdopen', interrupted)
        with pytest.raises(interruption, match='descriptor'):
            host._file(path)
    assert len(opened) == 1
    with pytest.raises(OSError):
        os.fstat(opened[0])
    assert path.read_bytes() == b'pass\n'


def test_hardlinked_host_file_is_not_accepted_as_an_independent_helper(host, tmp_path):
    original = tmp_path / 'original.py'
    linked = tmp_path / 'linked.py'
    original.write_bytes(b'pass\n')
    os.link(original, linked)
    with pytest.raises(RuntimeError, match='ordinary files'):
        host._file(linked)
    assert original.read_bytes() == linked.read_bytes() == b'pass\n'


@pytest.fixture
def inert_host(host, tmp_path, monkeypatch):
    """Real inert files exercise the binder; no fake package is imported."""
    project = tmp_path / 'reviewed-external-host' / 'carr-library'
    here = project / 'packaging/windows_installer'
    source = project / 'src/carr_library'
    installed = tmp_path / 'external-environment/carr_library'
    source.mkdir(parents=True)
    here.mkdir(parents=True)
    for name, raw in {
        '__init__.py': b'"""Inert package identity fixture."""\n',
        'installation_lease.py': b'pass # inert lease source\n',
        'managed_installation.py': b'pass # inert protocol source\n',
        'audio/windows_job.py': b'pass # inert job source\n',
        'audio/cleanup.py': b'pass # inert cleanup source\n',
        'audio/capture_types.py': b'pass # inert types source\n',
        'notice.txt': b'Reviewed notice fixture.\n',
    }.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (here / 'maintenance.py').write_bytes(b'pass # inert current helper\n')
    (here / 'schema_bridge.py').write_bytes(b'pass # inert wrapper identity\n')
    (project / 'packaging/install_windows.py').write_bytes(b'pass # inert verifier\n')
    shutil.copytree(source, installed)
    bootstrap_source = project / 'bootstrap'
    for name in ('__init__.py', 'vendor/__init__.py',
                 'vendor/cairn_extractors/__init__.py', 'vendor/cairn_extractors/hasher.py'):
        path = bootstrap_source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'# Inert bundled bootstrap identity fixture.\n')
    bootstrap_installed = installed.parent / 'bootstrap'
    shutil.copytree(bootstrap_source, bootstrap_installed)
    owners = tuple(tmp_path / name for name in ('program', 'research', 'recovery'))
    for path in owners:
        path.mkdir()
    monkeypatch.setattr(host, 'HERE', here)
    monkeypatch.setattr(host, 'PROJECT', project)
    monkeypatch.setattr(host, '__file__', str(here / 'schema_bridge.py'))
    # The file itself remains the actual interpreter; resolve a POSIX launcher
    # alias so this portable binder test does not stand in for Windows execution.
    monkeypatch.setattr(host.sys, 'executable', str(Path(sys.executable).resolve()))
    original_spec = host.importlib.util.find_spec
    def selected_spec(name):
        root = {'carr_library': installed, 'bootstrap': bootstrap_installed}.get(name)
        if root is None:
            return original_spec(name)
        return SimpleNamespace(origin=str(root / '__init__.py'),
                               submodule_search_locations=[str(root)])
    monkeypatch.setattr(host.importlib.util, 'find_spec', selected_spec)
    return host, source, installed, here, owners


def test_host_requires_complete_installed_package_equality_before_loading_helpers(inert_host):
    host, source, installed, here, owners = inert_host
    selected, helpers, before = host._host(owners)
    assert selected == installed.resolve()
    assert before['package'] == host._inventory(source) == host._inventory(installed)
    assert set(helpers) == {'maintenance.py', 'installation_lease.py', 'bundle_verifier.py',
                           'managed_installation.py', 'windows_job.py', 'cleanup.py', 'capture_types.py'}
    (installed / 'notice.txt').write_bytes(b'Replaced notice.\n')
    with pytest.raises(RuntimeError, match='differs'):
        host._host(owners)


@pytest.mark.parametrize('change', ['extra', 'missing', 'override'])
def test_extra_missing_and_adjacent_override_files_cannot_change_host_authority(inert_host, change):
    host, source, installed, here, owners = inert_host
    if change == 'extra':
        (installed / 'foreign.py').write_bytes(b'pass\n')
    elif change == 'missing':
        (installed / 'notice.txt').unlink()
    else:
        (here / 'installation_lease.py').write_bytes((source / 'installation_lease.py').read_bytes())
    with pytest.raises(RuntimeError, match='differs|override'):
        host._host(owners)


def test_real_current_namespaces_retain_exact_installed_package_authority(host):
    import importlib
    import carr_library
    from carr_library.application import LibraryApp

    package = Path(carr_library.__file__).resolve().parent
    names = ('catalog', 'citations', 'extract', 'ingest', 'reader', 'research', 'search', 'storage')
    actual = [importlib.import_module('carr_library.' + name) for name in names]
    assert all(getattr(module, '__file__', None) is None for module in actual)
    before = host._inventory(package)
    assert LibraryApp.__module__ == 'carr_library.application'
    assert host._loaded_origins(package, before) is None
    assert host._inventory(package) == before


@pytest.mark.parametrize('change', ['foreign-only', 'second-portion', 'duplicate-portion'])
def test_real_namespace_cannot_gain_a_foreign_or_second_import_portion(
        host, tmp_path, monkeypatch, change):
    import importlib
    import carr_library

    namespace = importlib.import_module('carr_library.catalog')
    package = Path(carr_library.__file__).resolve().parent
    expected = package / 'catalog'
    foreign = tmp_path / 'foreign-catalog'
    foreign.mkdir()
    values = ([str(foreign)] if change == 'foreign-only'
              else [str(expected), str(foreign)] if change == 'second-portion'
              else [str(expected), str(expected)])
    before = host._inventory(package)
    with monkeypatch.context() as patch:
        patch.setattr(namespace, '__path__', values)
        patch.setattr(namespace.__spec__, 'submodule_search_locations', values)
        with pytest.raises(RuntimeError, match='namespace.*carr_library.catalog'):
            host._loaded_origins(package, before)
    assert host._loaded_origins(package, before) is None
    assert host._inventory(package) == before


def test_a_regular_current_module_cannot_drop_its_file_origin(host, monkeypatch):
    import carr_library
    from carr_library.ingest import writer_guard

    package = Path(carr_library.__file__).resolve().parent
    before = host._inventory(package)
    assert writer_guard.__spec__.origin == writer_guard.__file__
    with monkeypatch.context() as patch:
        patch.setattr(writer_guard, '__file__', None)
        with pytest.raises(RuntimeError, match='namespace.*carr_library.ingest.writer_guard'):
            host._loaded_origins(package, before)
    assert host._loaded_origins(package, before) is None


def test_foreign_loaded_file_is_still_refused(host, tmp_path, monkeypatch):
    from types import ModuleType
    import carr_library

    package = Path(carr_library.__file__).resolve().parent
    before = host._inventory(package)
    path = tmp_path / 'inert-foreign.py'
    path.write_text('raise AssertionError("This file must never execute.")\n', encoding='utf-8')
    foreign = ModuleType('carr_library.unreviewed_file')
    foreign.__file__ = str(path)
    with monkeypatch.context() as patch:
        patch.setitem(sys.modules, foreign.__name__, foreign)
        with pytest.raises(RuntimeError, match='another package root: carr_library.unreviewed_file'):
            host._loaded_origins(package, before)
    assert host._loaded_origins(package, before) is None


def test_namespace_directory_must_belong_to_complete_reviewed_inventory(host):
    import importlib
    import carr_library

    importlib.import_module('carr_library.catalog')
    package = Path(carr_library.__file__).resolve().parent
    before = host._inventory(package)
    missing = {name: value for name, value in before.items() if not name.startswith('catalog/')}
    assert len(missing) < len(before)
    with pytest.raises(RuntimeError, match='namespace.*carr_library.catalog'):
        host._loaded_origins(package, missing)
    assert host._loaded_origins(package, before) is None


@pytest.mark.parametrize('placement', ['source', 'installed'])
def test_actual_wrapper_refuses_mutable_cache_inside_reviewed_host_before_helper_admission(
        inert_host, monkeypatch, placement):
    host, source, installed, here, owners = inert_host
    cache = (source if placement == 'source' else installed) / 'not-created-transfer-cache'
    source_before, installed_before = host._inventory(source), host._inventory(installed)
    loads = []
    def forbidden(*args, **kwargs):
        loads.append(args)
        pytest.fail('An overlapping mutable cache cannot reach helper or maintenance admission.')
    # Only platform admission is modeled; path checks, actual file inventories
    # and the real main/binder control flow execute on this portable fixture.
    monkeypatch.setattr(host, 'os', SimpleNamespace(**{**vars(os), 'name': 'nt'}))
    monkeypatch.setattr(host, 'sys', SimpleNamespace(
        argv=[], flags=SimpleNamespace(isolated=True, dont_write_bytecode=True),
        executable=str(Path(sys.executable).resolve()), prefix=sys.prefix,
        modules=sys.modules))
    monkeypatch.setattr(host.importlib.util, 'spec_from_file_location', forbidden)
    args = ['apply', '--program', str(owners[0]), '--data', str(owners[1]),
            '--recovery', str(owners[2]), '--cache', str(cache),
            '--bridge-source-commit', '1' * 40, '--host-wheel', str(here / 'unused.whl')]
    with pytest.raises(RuntimeError, match='disjoint'):
        host.main(args)
    assert not loads and not cache.exists()
    assert host._inventory(source) == source_before
    assert host._inventory(installed) == installed_before
    assert all(not list(owner.iterdir()) for owner in owners)


def _git(repo, *arguments):
    import subprocess
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME='Synthetic Host', GIT_AUTHOR_EMAIL='host@example.invalid',
        GIT_COMMITTER_NAME='Synthetic Host', GIT_COMMITTER_EMAIL='host@example.invalid')
    return subprocess.check_output(['git', '-C', str(repo), *arguments],
        env=environment, timeout=20).decode().strip()


def _wheel(path, payload):
    import base64
    import csv
    import io
    from zipfile import ZipFile, ZIP_DEFLATED
    record = 'fixture_application-1.0.dist-info/RECORD'
    rows = [[name, 'sha256=' + base64.urlsafe_b64encode(sha256(raw).digest()).decode().rstrip('='),
             str(len(raw))] for name, raw in payload.items()]
    rows.append([record, '', ''])
    text = io.StringIO(newline='')
    csv.writer(text, lineterminator='\n').writerows(rows)
    with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
        for name, raw in payload.items():
            archive.writestr(name, raw)
        archive.writestr(record, text.getvalue().encode())
    return path


@pytest.fixture
def committed_host(inert_host, tmp_path):
    host, source, installed, here, owners = inert_host
    project, repository = here.parent.parent, here.parent.parent.parent
    (project / 'packaging/source_wheel.py').write_bytes((ROOT / 'packaging/source_wheel.py').read_bytes())
    (project / 'LICENSE').write_bytes(b'Synthetic source identity test.\n')
    (project / 'pyproject.toml').write_text('''[project]
name = "fixture-application"
version = "1.0"
license-files = ["LICENSE"]
[tool.setuptools]
packages = ["carr_library", "carr_library.audio", "bootstrap", "bootstrap.vendor", "bootstrap.vendor.cairn_extractors"]
package-dir = {"carr_library" = "src/carr_library", "bootstrap" = "bootstrap"}
[tool.setuptools.package-data]
"*" = ["*.txt"]
''', encoding='utf-8')
    _git(repository, 'init', '-q')
    _git(repository, 'add', '.')
    _git(repository, 'commit', '-qm', 'Synthetic exact bridge-host source')
    commit = _git(repository, 'rev-parse', 'HEAD')
    payload = {'carr_library/' + path.relative_to(source).as_posix(): path.read_bytes()
               for path in source.rglob('*') if path.is_file()}
    payload.update({'bootstrap/' + path.relative_to(project / 'bootstrap').as_posix(): path.read_bytes()
                    for path in (project / 'bootstrap').rglob('*') if path.is_file()})
    payload.update({
        'fixture_application-1.0.dist-info/METADATA':
            b'Metadata-Version: 2.4\nName: fixture-application\nVersion: 1.0\n',
        'fixture_application-1.0.dist-info/WHEEL':
            b'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        'fixture_application-1.0.dist-info/licenses/LICENSE': (project / 'LICENSE').read_bytes(),
    })
    wheel = _wheel(tmp_path / 'fixture_application-1.0-py3-none-any.whl', payload)
    return SimpleNamespace(host=host, source=source, installed=installed, here=here,
        owners=owners, project=project, repository=repository, commit=commit, wheel=wheel,
        payload=payload)


def admit(fixture):
    package, helpers, before = fixture.host._host(fixture.owners)
    evidence = fixture.host._committed_host(
        fixture.commit, fixture.wheel, helpers, before, fixture.owners)
    return package, helpers, before, evidence


def test_actual_wheel_oracle_binds_full_installed_package_and_all_host_helpers(committed_host):
    d = committed_host
    package, helpers, before, evidence = admit(d)
    assert package == d.installed.resolve()
    assert evidence['source_commit'] == d.commit
    assert evidence['wheel_sha256'] == sha256(d.wheel.read_bytes()).hexdigest()
    assert evidence['payload_files'] == len(before['package']) + len(evidence['bootstrap']['files'])
    assert len(helpers) == 7 and len(before['helpers']) == 8
    assert _git(d.repository, 'status', '--porcelain') == ''


@pytest.mark.parametrize('change', ('helper', 'oracle', 'both-packages', 'extra-both', 'bootstrap-source', 'bootstrap-installed', 'wheel'))
def test_working_files_and_wheel_cannot_relabel_uncommitted_bytes_as_reviewed_source(
        committed_host, change):
    d = committed_host
    if change == 'helper':
        (d.here / 'maintenance.py').write_bytes(b'raise AssertionError("must not execute")\n')
    elif change == 'oracle':
        (d.project / 'packaging/source_wheel.py').write_bytes(b'raise AssertionError("must not execute")\n')
    elif change == 'both-packages':
        for root in (d.source, d.installed):
            (root / '__init__.py').write_bytes(b'raise AssertionError("must not execute")\n')
    elif change == 'bootstrap-source':
        (d.project / 'bootstrap/vendor/cairn_extractors/hasher.py').write_bytes(b'uncommitted bootstrap source\n')
    elif change == 'bootstrap-installed':
        (d.installed.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').write_bytes(b'uncommitted bootstrap install\n')
    elif change == 'extra-both':
        for root in (d.source, d.installed):
            (root / 'uncommitted.py').write_bytes(b'raise AssertionError("must not execute")\n')
    else:
        changed = dict(d.payload)
        changed['carr_library/__init__.py'] = b'raise AssertionError("must not execute")\n'
        _wheel(d.wheel, changed)
    with pytest.raises((RuntimeError, ValueError), match='commit|source|oracle'):
        admit(d)


def test_private_helper_capture_uses_exact_bytes_and_rejects_subsequent_replacement(
        committed_host, tmp_path):
    d = committed_host
    _, helpers, before, _ = admit(d)
    private = tmp_path / 'fresh-helper-copy'
    private.mkdir()
    captured = d.host._capture_helpers(helpers, before, private)
    assert set(captured) == set(helpers)
    for name, path in captured.items():
        assert path.read_bytes() == helpers[name].read_bytes()
        assert path.stat().st_nlink == 1
    (helpers['maintenance.py']).write_bytes(b'changed after source admission\n')
    another = tmp_path / 'other-private-copy'
    another.mkdir()
    with pytest.raises(RuntimeError, match='changed before.*capture'):
        d.host._capture_helpers(helpers, before, another)
    assert not list(another.iterdir())


def test_package_loader_executes_verified_source_instead_of_matching_timestamp_pyc(host, tmp_path):
    import importlib.util
    import marshal
    import struct
    package = tmp_path / 'package'
    package.mkdir()
    source = package / '__init__.py'
    source.write_bytes(b'answer = "committed source"\n')
    cache = Path(importlib.util.cache_from_source(str(source)))
    cache.parent.mkdir()
    code = compile('answer = "unreviewed bytecode"', str(source), 'exec')
    cache.write_bytes(importlib.util.MAGIC_NUMBER + struct.pack('<III', 0,
        int(source.stat().st_mtime), source.stat().st_size) + marshal.dumps(code))
    finder = host._ExactPackage(package, {'__init__.py': sha256(source.read_bytes()).hexdigest()})
    spec = finder.find_spec('carr_library')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.answer == 'committed source'
    assert module.__file__ == str(source)
    assert cache.exists()


def test_package_source_is_verified_before_execution_and_namespace_cannot_escape(host, tmp_path):
    package = tmp_path / 'package'
    package.mkdir()
    source = package / 'actual.py'
    source.write_bytes(b'answer = 1\n')
    finder = host._ExactPackage(package, {'actual.py': sha256(source.read_bytes()).hexdigest()})
    source.write_bytes(b'raise AssertionError("replaced source must not execute")\n')
    with pytest.raises(ImportError, match='changed before execution'):
        finder.find_spec('carr_library.actual', [str(package)])
    with pytest.raises(ImportError, match='another parent'):
        finder.find_spec('carr_library.actual', [str(tmp_path / 'foreign')])
    with pytest.raises(ImportError, match='does not contain'):
        finder.find_spec('carr_library.missing', [str(package)])


def test_exact_loader_imports_the_real_bridge_closure_and_genuine_namespaces(host, tmp_path):
    import subprocess
    source = ROOT / 'src/carr_library'
    script = r'''
import importlib.util
from pathlib import Path
import sys
entry, package, bootstrap = map(Path, sys.argv[1:])
assert not any(n == root or n.startswith(root + ".") for n in sys.modules for root in ("carr_library", "bootstrap"))
spec = importlib.util.spec_from_file_location("actual_source_bound_bridge_entry", entry)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
before = host._inventory(package)
finder = host._ExactPackage(package, before)
sys.meta_path.insert(0, finder)
bootstrap_before = host._inventory(bootstrap)
sys.meta_path.insert(0, host._ExactPackage(bootstrap, bootstrap_before, package_name='bootstrap'))
from carr_library.application import LibraryApp
from carr_library.security.schema_transition_command import run_transition
from carr_library.storage import revisions
assert revisions.CURRENT_SCHEMA_VERSION == 5 and set(revisions.SCHEMAS) == {1,2,3,4,5}
host._loaded_origins(package, before)
host._loaded_origins(bootstrap, bootstrap_before, package_name='bootstrap')
assert host._inventory(package) == before
assert host._inventory(bootstrap) == bootstrap_before
assert len([n for n in sys.modules if n.startswith("carr_library.")]) > 30
print("REAL_BRIDGE_SOURCE_IMPORT_OK")
'''
    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', script,
        str(ROOT / 'packaging/windows_installer/schema_bridge.py'), str(source), str(ROOT / 'bootstrap')],
        cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == 'REAL_BRIDGE_SOURCE_IMPORT_OK'

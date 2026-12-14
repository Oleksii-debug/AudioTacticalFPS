"""Read-only host-path and byte binding for the external maintenance command."""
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
    spec = importlib.util.spec_from_file_location('actual_managed_host_entry',
                ROOT / 'packaging/windows_installer/managed_update.py')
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
    project = tmp_path / 'reviewed-external-host'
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
    (here / 'managed_update.py').write_bytes(b'pass # inert wrapper identity\n')
    (project / 'packaging/install_windows.py').write_bytes(b'pass # inert verifier\n')
    shutil.copytree(source, installed)
    bootstrap_source = project / 'bootstrap'
    for name in ('__init__.py', 'vendor/__init__.py',
                 'vendor/cairn_extractors/__init__.py',
                 'vendor/cairn_extractors/html_extractor.py',
                 'vendor/cairn_extractors/LICENSE'):
        path = bootstrap_source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'pass\n')
    shutil.copytree(bootstrap_source, installed.parent / 'bootstrap')
    (bootstrap_source / 'semantic_compat').mkdir()
    (bootstrap_source / 'semantic_compat/probe.py').write_bytes(b'pass\n')
    (bootstrap_source / 'requirements-external.txt').write_bytes(b'# source only\n')
    owners = tuple(tmp_path / name for name in ('program', 'research', 'recovery'))
    for path in owners:
        path.mkdir()
    monkeypatch.setattr(host, 'HERE', here)
    monkeypatch.setattr(host, 'PROJECT', project)
    monkeypatch.setattr(host, '__file__', str(here / 'managed_update.py'))
    # The file itself remains the actual interpreter; resolve a POSIX launcher
    # alias so this portable binder test does not stand in for Windows execution.
    monkeypatch.setattr(host.sys, 'executable', str(Path(sys.executable).resolve()))
    monkeypatch.setattr(host.sys, '_base_executable',
                       str(Path(getattr(sys, '_base_executable', sys.executable)).resolve()),
                       raising=False)
    monkeypatch.setattr(host.importlib.util, 'find_spec', lambda name:
        SimpleNamespace(origin=str(installed / '__init__.py'),
                        submodule_search_locations=[str(installed)]))
    return host, source, installed, here, owners


def test_host_requires_complete_installed_package_equality_before_loading_helpers(inert_host):
    host, source, installed, here, owners = inert_host
    selected, helpers, before = host._host(owners)
    assert selected == installed.resolve()
    assert before['package'] == host._inventory(source) == host._inventory(installed)
    assert before['bootstrap'] == host._inventory(installed.parent / 'bootstrap')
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
        argv=[], flags=SimpleNamespace(isolated=True),
        executable=str(Path(sys.executable).resolve()), prefix=sys.prefix,
        base_prefix=sys.base_prefix, base_exec_prefix=sys.base_exec_prefix,
        _base_executable=str(Path(getattr(sys, '_base_executable', sys.executable)).resolve()),
        modules=sys.modules))
    monkeypatch.setattr(host.importlib.util, 'spec_from_file_location', forbidden)
    args = ['apply', '--program', str(owners[0]), '--data', str(owners[1]),
            '--recovery', str(owners[2]), '--cache', str(cache)]
    with pytest.raises(RuntimeError, match='disjoint'):
        host.main(args)
    assert not loads and not cache.exists()
    assert host._inventory(source) == source_before
    assert host._inventory(installed) == installed_before
    assert all(not list(owner.iterdir()) for owner in owners)


@pytest.mark.parametrize('borrowed', ['base-prefix', 'base-exec-prefix', 'base-executable'])
def test_external_venv_cannot_borrow_a_runtime_from_the_changed_program(
        inert_host, monkeypatch, borrowed):
    host, source, installed, here, owners = inert_host
    environment = installed.parent
    launcher = environment / 'python.exe'
    launcher.write_bytes(b'Inert external launcher identity.\n')
    runtime = owners[0] / 'app/runtime'
    runtime.mkdir(parents=True)
    embedded = runtime / 'python.exe'
    embedded.write_bytes(b'Inert embedded base runtime identity.\n')
    before_source, before_installed = host._inventory(source), host._inventory(installed)
    before_owners = {
        str(path.relative_to(owner)): path.read_bytes()
        for owner in owners for path in owner.rglob('*') if path.is_file()
    }
    loads = []
    def forbidden(*args, **kwargs):
        loads.append(args)
        pytest.fail('A borrowed program runtime cannot reach package or helper admission.')
    monkeypatch.setattr(host, 'sys', SimpleNamespace(
        executable=str(launcher), prefix=str(environment),
        base_prefix=str(runtime if borrowed == 'base-prefix' else environment),
        base_exec_prefix=str(runtime if borrowed == 'base-exec-prefix' else environment),
        _base_executable=str(embedded if borrowed == 'base-executable' else launcher)))
    monkeypatch.setattr(host.importlib.util, 'find_spec', forbidden)
    monkeypatch.setattr(host.importlib.util, 'spec_from_file_location', forbidden)
    with pytest.raises(RuntimeError, match='disjoint'):
        host._host(owners)
    assert not loads
    assert host._inventory(source) == before_source
    assert host._inventory(installed) == before_installed
    assert {
        str(path.relative_to(owner)): path.read_bytes()
        for owner in owners for path in owner.rglob('*') if path.is_file()
    } == before_owners


@pytest.mark.parametrize('change', ['valid', 'root', 'unlisted', 'wrong-name',
                                    'spec-origin', 'spec-name', 'mutated', 'no-spec'])
def test_regular_module_origin_is_bound_to_exact_reviewed_bytes(host, tmp_path, monkeypatch, change):
    from types import ModuleType

    package = tmp_path / 'carr_library'
    package.mkdir()
    wanted = package / 'module.py'
    other = package / 'other.py'
    root = package / '__init__.py'
    for path in (wanted, other, root):
        path.write_bytes(b'pass\n')
    inventory = {p.name: sha256(p.read_bytes()).hexdigest() for p in (wanted, other, root)}
    name = 'carr_library' if change == 'root' else 'carr_library.module'
    origin = root if change == 'root' else wanted
    if change == 'unlisted':
        origin = package / 'unlisted.pyc'
        origin.write_bytes(b'inert fixture, never imported')
    if change == 'wrong-name':
        origin = other
    module = ModuleType(name)
    module.__file__ = str(origin)
    module.__spec__ = importlib.util.spec_from_file_location(name, origin)
    if change == 'root':
        module.__path__ = list(module.__spec__.submodule_search_locations)
    if change == 'spec-origin':
        module.__spec__.origin = str(other)
    if change == 'spec-name':
        module.__spec__.name = 'carr_library.other'
    if change == 'no-spec':
        module.__spec__ = None
    if change == 'mutated':
        wanted.write_bytes(b'# changed\n')
    monkeypatch.setattr(host, 'sys', SimpleNamespace(modules={name: module}))
    if change in ('valid', 'root'):
        assert host._loaded_origins(package, inventory) is None
    else:
        with pytest.raises(RuntimeError, match='exact installed file'):
            host._loaded_origins(package, inventory)


def test_wrong_preloaded_module_is_refused_before_helper_admission(host, tmp_path, monkeypatch):
    from types import ModuleType

    package = tmp_path / 'carr_library'
    package.mkdir()
    root = package / '__init__.py'
    root.write_bytes(b'pass\n')
    wrong = package / 'other.py'
    wrong.write_bytes(b'pass\n')
    inventory = {p.name: sha256(p.read_bytes()).hexdigest() for p in (root, wrong)}
    name = 'carr_library.module'
    module = ModuleType(name)
    module.__file__ = str(wrong)
    module.__spec__ = importlib.util.spec_from_file_location(name, wrong)
    monkeypatch.setattr(host, 'sys', SimpleNamespace(
        flags=SimpleNamespace(isolated=True), modules={name: module}))
    monkeypatch.setattr(host, 'os', SimpleNamespace(**{**vars(os), 'name': 'nt'}))
    monkeypatch.setattr(host, '_owner', lambda value, **kw: Path(value))
    monkeypatch.setattr(host, '_host', lambda owners: (package, {}, {'package': inventory}))
    def forbidden(*args, **kwargs):
        pytest.fail('A wrong preloaded origin must not reach helper loading.')
    monkeypatch.setattr(host.importlib.util, 'spec_from_file_location', forbidden)
    with pytest.raises(RuntimeError, match='exact installed file'):
        host.main(['apply', '--program', 'program', '--data', 'data',
                   '--recovery', 'recovery', '--cache', 'cache'])
    assert host._inventory(package) == inventory


@pytest.mark.parametrize('kind', ['root', 'nested'])
@pytest.mark.parametrize('change', ['valid', 'missing', 'foreign', 'extra', 'duplicate',
                                    'spec-foreign', 'spec-missing', 'alias'])
def test_regular_package_import_paths_are_bound(host, tmp_path, monkeypatch, kind, change):
    package = tmp_path / 'carr_library'
    expected = package if kind == 'root' else package / 'nested'
    expected.mkdir(parents=True)
    source = expected / '__init__.py'
    source.write_bytes(b'pass\n')
    foreign = tmp_path / 'foreign'
    foreign.mkdir()
    name = 'carr_library' if kind == 'root' else 'carr_library.nested'
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, source))
    assert tuple(module.__path__) == (str(expected),)
    if change == 'missing':
        del module.__path__
    elif change == 'foreign':
        module.__path__ = [str(foreign)]
    elif change == 'extra':
        module.__path__ = [str(expected), str(foreign)]
    elif change == 'duplicate':
        module.__path__ = [str(expected), str(expected)]
    elif change == 'spec-foreign':
        module.__spec__.submodule_search_locations = [str(foreign)]
    elif change == 'spec-missing':
        module.__spec__.submodule_search_locations = None
    elif change == 'alias':
        module.__path__ = [str(expected / '..' / expected.name)]
    monkeypatch.setattr(host, 'sys', SimpleNamespace(modules={name: module}))
    inventory = {source.relative_to(package).as_posix(): sha256(source.read_bytes()).hexdigest()}
    if change == 'valid':
        assert host._loaded_origins(package, inventory) is None
    else:
        with pytest.raises(RuntimeError, match='unexpected import paths'):
            host._loaded_origins(package, inventory)


@pytest.mark.parametrize('change', ['valid', 'module-path', 'spec-path', 'empty-path'])
def test_regular_nonpackage_cannot_gain_import_paths(host, tmp_path, monkeypatch, change):
    package = tmp_path / 'carr_library'
    package.mkdir()
    source = package / 'module.py'
    source.write_bytes(b'pass\n')
    name = 'carr_library.module'
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, source))
    if change == 'module-path':
        module.__path__ = [str(package)]
    elif change == 'spec-path':
        module.__spec__.submodule_search_locations = [str(package)]
    elif change == 'empty-path':
        module.__path__ = []
    monkeypatch.setattr(host, 'sys', SimpleNamespace(modules={name: module}))
    inventory = {source.name: sha256(source.read_bytes()).hexdigest()}
    if change == 'valid':
        assert host._loaded_origins(package, inventory) is None
    else:
        with pytest.raises(RuntimeError, match='unexpected import paths'):
            host._loaded_origins(package, inventory)


@pytest.mark.parametrize('cache_mode', ['absent', 'timestamp', 'unchecked-hash'])
def test_reviewed_helper_executes_admitted_source_not_bytecode(host, tmp_path, cache_mode):
    import py_compile

    path = tmp_path / 'maintenance.py'
    reviewed = b"VALUE = 'reviewed'\n"
    stale = b"VALUE = 'old-data'\n"
    assert len(reviewed) == len(stale)
    path.write_bytes(stale)
    stamp = path.stat()
    cache = Path(importlib.util.cache_from_source(str(path)))
    if cache_mode != 'absent':
        mode = (py_compile.PycInvalidationMode.TIMESTAMP if cache_mode == 'timestamp'
                else py_compile.PycInvalidationMode.UNCHECKED_HASH)
        py_compile.compile(str(path), cfile=str(cache), doraise=True, invalidation_mode=mode)
    path.write_bytes(reviewed)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    prior = cache.read_bytes() if cache.exists() else None
    module = host._load_reviewed_helper('reviewed_fixture', path, sha256(reviewed).hexdigest())
    assert module.VALUE == 'reviewed'
    assert module.__name__ == module.__spec__.name == 'reviewed_fixture'
    assert Path(module.__file__) == path
    assert (cache.read_bytes() if cache.exists() else None) == prior


@pytest.mark.parametrize('change', ['changed', 'missing', 'hardlink', 'oversized'])
def test_reviewed_helper_rejects_unadmitted_bytes_before_execution(host, tmp_path, monkeypatch, change):
    path = tmp_path / 'maintenance.py'
    reviewed = b'pass\n'
    path.write_bytes(reviewed)
    checksum = sha256(reviewed).hexdigest()
    if change == 'changed':
        path.write_bytes(b'raise AssertionError("Unexpected execution")\n')
    elif change == 'missing':
        path.unlink()
    elif change == 'hardlink':
        os.link(path, tmp_path / 'alias.py')
    else:
        monkeypatch.setattr(host, 'MAX_FILE', 1)
    def forbidden(*args, **kwargs):
        pytest.fail('Unadmitted helper cannot reach module creation.')
    monkeypatch.setattr(host.importlib.util, 'spec_from_file_location', forbidden)
    with pytest.raises((RuntimeError, FileNotFoundError)):
        host._load_reviewed_helper('reviewed_fixture', path, checksum)


def test_reviewed_helper_supports_python_source_encoding(host, tmp_path):
    path = tmp_path / 'maintenance.py'
    reviewed = "# coding: latin-1\nVALUE = 'caf\xe9'\n".encode('latin-1')
    path.write_bytes(reviewed)
    module = host._load_reviewed_helper('reviewed_encoding', path, sha256(reviewed).hexdigest())
    assert module.VALUE == 'caf\xe9'


def test_wrapper_rejects_changed_helper_after_host_admission(host, tmp_path, monkeypatch):
    path = tmp_path / 'maintenance.py'
    path.write_bytes(b'raise AssertionError("Unexpected execution")\n')
    before = {'package': {}, 'bootstrap': {},
              'helpers': {'maintenance.py': sha256(b'pass\n').hexdigest()}}
    monkeypatch.setattr(host, 'sys', SimpleNamespace(flags=SimpleNamespace(isolated=True), modules={}, meta_path=[]))
    monkeypatch.setattr(host, 'os', SimpleNamespace(**{**vars(os), 'name': 'nt'}))
    monkeypatch.setattr(host, '_owner', lambda value, **kw: Path(value))
    monkeypatch.setattr(host, '_host', lambda owners: (tmp_path, {'maintenance.py': path}, before))
    with pytest.raises(RuntimeError, match='changed before execution'):
        host.main(['apply', '--program', 'program', '--data', 'data',
                   '--recovery', 'recovery', '--cache', 'cache'])


def _nested_fixture(tmp_path):
    actual = ROOT / 'packaging/windows_installer/maintenance.py'
    path = tmp_path / 'maintenance.py'
    shutil.copyfile(actual, path)
    names = ('installation_lease.py', 'bundle_verifier.py', 'managed_installation.py')
    reviewed = b"VALUE = 'reviewed'\nplain = installation_lease = None\n"
    stale = b"VALUE = 'old-data'\nplain = installation_lease = None\n"
    assert len(reviewed) == len(stale)
    paths = {name: tmp_path / name for name in names}
    paths['maintenance.py'] = path
    checksums = {name: sha256(reviewed).hexdigest() for name in names}
    checksums['maintenance.py'] = sha256(path.read_bytes()).hexdigest()
    return paths, checksums, reviewed, stale


@pytest.mark.parametrize('cache_mode', ['absent', 'timestamp', 'unchecked-hash'])
def test_nested_maintenance_imports_execute_admitted_source(host, tmp_path, cache_mode):
    import py_compile

    paths, checksums, reviewed, stale = _nested_fixture(tmp_path)
    for name in ('installation_lease.py', 'bundle_verifier.py', 'managed_installation.py'):
        path = paths[name]
        path.write_bytes(stale)
        stamp = path.stat()
        if cache_mode != 'absent':
            mode = (py_compile.PycInvalidationMode.TIMESTAMP if cache_mode == 'timestamp'
                    else py_compile.PycInvalidationMode.UNCHECKED_HASH)
            py_compile.compile(str(path), doraise=True, invalidation_mode=mode)
        path.write_bytes(reviewed)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    module = host._load_reviewed_helper(
        'nested_maintenance_fixture', paths['maintenance.py'], checksums['maintenance.py'],
        nested_loader=host._nested_loader(paths, checksums))
    assert [module.lease_module.VALUE, module.verifier.VALUE,
            module.upgrade_protocol.VALUE] == ['reviewed'] * 3


@pytest.mark.parametrize('target', ['installation_lease.py', 'bundle_verifier.py', 'managed_installation.py'])
def test_nested_maintenance_refuses_changed_helper_before_execution(host, tmp_path, target):
    paths, checksums, reviewed, _ = _nested_fixture(tmp_path)
    for name, path in paths.items():
        if name != 'maintenance.py':
            path.write_bytes(reviewed)
    paths[target].write_bytes(b'raise AssertionError("Unadmitted helper executed")\n')
    with pytest.raises(RuntimeError, match='changed before execution'):
        host._load_reviewed_helper(
            'nested_maintenance_fixture', paths['maintenance.py'], checksums['maintenance.py'],
            nested_loader=host._nested_loader(paths, checksums))


@pytest.mark.parametrize('change', ['unknown-name', 'wrong-path', 'missing-digest'])
def test_nested_maintenance_loader_binds_name_path_and_digest(host, tmp_path, change):
    paths, checksums, reviewed, _ = _nested_fixture(tmp_path)
    path = paths['installation_lease.py']
    path.write_bytes(reviewed)
    name = 'resonance_installation_lease'
    if change == 'unknown-name':
        name = 'unknown_helper'
    elif change == 'wrong-path':
        path = paths['bundle_verifier.py']
        path.write_bytes(reviewed)
    else:
        del checksums['installation_lease.py']
    with pytest.raises(RuntimeError, match='admitted closure'):
        host._nested_loader(paths, checksums)(name, path)


def _process_fixture(tmp_path, monkeypatch):
    paths, checksums, reviewed, _ = _nested_fixture(tmp_path)
    for name in ('installation_lease.py', 'bundle_verifier.py', 'managed_installation.py'):
        paths[name].write_bytes(reviewed)
    source = ROOT / 'src/carr_library/audio'
    for name in ('capture_types.py', 'cleanup.py', 'windows_job.py'):
        paths[name] = tmp_path / name
        shutil.copyfile(source / name, paths[name])
        checksums[name] = sha256(paths[name].read_bytes()).hexdigest()
    namespace = '_resonance_installer_process_' + sha256(str(tmp_path).encode('utf-8')).hexdigest()[:24]
    # Undo the fixture's registrations even on failure; never touch other modules.
    for name in (namespace, *(namespace + '.' + x for x in ('capture_types', 'cleanup', 'windows_job'))):
        monkeypatch.delitem(sys.modules, name, raising=False)
        # monkeypatch.delitem on an absent key does not register teardown.
        monkeypatch.setitem(sys.modules, name, None)
        monkeypatch.delitem(sys.modules, name)
    return paths, checksums, namespace


def _process_owner(host, paths, checksums):
    return host._load_reviewed_helper(
        'process_maintenance_fixture', paths['maintenance.py'], checksums['maintenance.py'],
        nested_loader=host._nested_loader(paths, checksums),
        process_loader=host._reviewed_process_loader(paths, checksums))


@pytest.mark.parametrize('cache_mode', ['absent', 'timestamp', 'unchecked-hash'])
def test_reviewed_process_closure_ignores_cache(host, tmp_path, monkeypatch, cache_mode):
    import py_compile

    paths, checksums, namespace = _process_fixture(tmp_path, monkeypatch)
    for key in ('capture_types.py', 'cleanup.py', 'windows_job.py'):
        path = paths[key]
        reviewed = path.read_bytes()
        if cache_mode != 'absent':
            # Same-size benign stale source; no private data or native operation.
            stale = b'raise AssertionError("Unexpected stale process code")\n'
            assert len(stale) < len(reviewed)
            path.write_bytes(stale + b' ' * (len(reviewed) - len(stale)))
            stamp = path.stat()
            mode = (py_compile.PycInvalidationMode.TIMESTAMP if cache_mode == 'timestamp'
                    else py_compile.PycInvalidationMode.UNCHECKED_HASH)
            py_compile.compile(str(path), doraise=True, invalidation_mode=mode)
            path.write_bytes(reviewed)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    owner = _process_owner(host, paths, checksums)
    api = owner._process_api()
    assert api is owner._process_api()
    assert api.JobProcess is sys.modules[namespace + '.windows_job'].JobProcess
    assert api.pending_cleanup is sys.modules[namespace + '.cleanup'].pending_cleanup
    assert api.AudioCleanupPending is sys.modules[namespace + '.capture_types'].AudioCleanupPending
    assert sys.modules[namespace + '.cleanup'].AudioCleanupPending is api.AudioCleanupPending
    assert sys.modules[namespace].__path__ == []


@pytest.mark.parametrize('target', ['capture_types.py', 'cleanup.py', 'windows_job.py'])
def test_reviewed_process_closure_refuses_changed_bytes(host, tmp_path, monkeypatch, target):
    paths, checksums, namespace = _process_fixture(tmp_path, monkeypatch)
    owner = _process_owner(host, paths, checksums)
    paths[target].write_bytes(b'raise AssertionError("Unexpected changed helper")\n')
    with pytest.raises(RuntimeError, match='changed before execution'):
        owner._process_api()
    assert not any(key == namespace or key.startswith(namespace + '.') for key in sys.modules)
    # A failed load leaves no partial registry and can be retried after restoration.
    shutil.copyfile(ROOT / 'src/carr_library/audio' / target, paths[target])
    assert owner._process_api().JobProcess is not None


@pytest.mark.parametrize('change', ['missing-path', 'missing-digest', 'wrong-path'])
def test_reviewed_process_closure_binds_inventory(host, tmp_path, monkeypatch, change):
    paths, checksums, namespace = _process_fixture(tmp_path, monkeypatch)
    owner = _process_owner(host, paths, checksums)
    if change == 'missing-path':
        del paths['cleanup.py']
    elif change == 'missing-digest':
        del checksums['cleanup.py']
    else:
        paths['cleanup.py'] = paths['windows_job.py']
    with pytest.raises(RuntimeError, match='admitted closure'):
        owner._process_api()
    assert namespace not in sys.modules


@pytest.mark.parametrize('target', ['', '.cleanup'])
def test_reviewed_process_closure_rejects_preloaded_registry(host, tmp_path, monkeypatch, target):
    paths, checksums, namespace = _process_fixture(tmp_path, monkeypatch)
    owner = _process_owner(host, paths, checksums)
    foreign = SimpleNamespace(__path__=[str(tmp_path)])
    monkeypatch.setitem(sys.modules, namespace + target, foreign)
    with pytest.raises(RuntimeError, match='already registered'):
        owner._process_api()
    assert sys.modules[namespace + target] is foreign


@pytest.mark.parametrize('change', ['child', 'search-path'])
def test_reviewed_process_closure_rejects_registry_change(host, tmp_path, monkeypatch, change):
    paths, checksums, namespace = _process_fixture(tmp_path, monkeypatch)
    owner = _process_owner(host, paths, checksums)
    owner._process_api()
    if change == 'child':
        monkeypatch.setitem(sys.modules, namespace + '.cleanup', SimpleNamespace())
    else:
        sys.modules[namespace].__path__.append(str(tmp_path))
    with pytest.raises(RuntimeError, match='registration changed'):
        owner._process_api()


@pytest.fixture
def reviewed_package(host, tmp_path, monkeypatch):
    # The test runner already imports the application. Isolate only its
    # registrations, and restore them even when the guarded import fails.
    import importlib
    for name in tuple(sys.modules):
        if name == 'carr_library' or name.startswith('carr_library.'):
            monkeypatch.delitem(sys.modules, name)
    package = tmp_path / 'carr_library'
    package.mkdir()
    (package / '__init__.py').write_bytes(b"VALUE = 'reviewed'\n")
    (package / 'security').mkdir()
    (package / 'security/maintenance.py').write_bytes(
        b"from .. import VALUE\nfrom .nested import NESTED\n")
    (package / 'security/nested.py').write_bytes(b"NESTED = 'reviewed'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    return package, host._inventory(package)


@pytest.mark.parametrize('cache_mode', ['absent', 'timestamp', 'unchecked-hash'])
def test_installed_package_executes_admitted_source(host, reviewed_package, cache_mode):
    import importlib
    import py_compile

    package, inventory = reviewed_package
    paths = (package / '__init__.py', package / 'security/nested.py')
    for path in paths:
        reviewed = path.read_bytes()
        if cache_mode != 'absent':
            path.write_bytes(reviewed.replace(b'reviewed', b'old-data'))
            stamp = path.stat()
            mode = (py_compile.PycInvalidationMode.TIMESTAMP if cache_mode == 'timestamp'
                    else py_compile.PycInvalidationMode.UNCHECKED_HASH)
            py_compile.compile(str(path), doraise=True, invalidation_mode=mode)
            path.write_bytes(reviewed)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    before = tuple(sys.meta_path)
    with host._reviewed_package_imports(package, inventory):
        module = importlib.import_module('carr_library.security.maintenance')
        assert module.VALUE == module.NESTED == 'reviewed'
        assert host._loaded_origins(package, inventory) is None
        assert importlib.import_module(module.__name__) is module
    assert tuple(sys.meta_path) == before
    assert 'carr_library' not in sys.modules


@pytest.mark.parametrize('target', ['__init__.py', 'security/maintenance.py', 'security/nested.py'])
def test_installed_package_refuses_changed_source(host, reviewed_package, target):
    import importlib

    package, inventory = reviewed_package
    (package / target).write_bytes(b'raise AssertionError("Unexpected execution")\n')
    before = tuple(sys.meta_path)
    with pytest.raises(RuntimeError, match='changed before execution'):
        with host._reviewed_package_imports(package, inventory):
            importlib.import_module('carr_library.security.maintenance')
    assert tuple(sys.meta_path) == before
    assert not any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules)


@pytest.mark.parametrize('kind', ['source', 'sourceless'])
def test_uninventoried_application_import_never_falls_back(host, reviewed_package, kind):
    import importlib
    import py_compile

    package, inventory = reviewed_package
    path = package / 'extra.py'
    path.write_bytes(b'raise AssertionError("Unexpected fallback")\n')
    if kind == 'sourceless':
        py_compile.compile(str(path), cfile=str(package / 'extra.pyc'), doraise=True)
        path.unlink()
    with host._reviewed_package_imports(package, inventory):
        with pytest.raises(ModuleNotFoundError, match='not in the reviewed'):
            importlib.import_module('carr_library.extra')


@pytest.mark.parametrize('name', ['carr_library', 'carr_library.security.nested'])
def test_reviewed_package_rejects_preloaded_modules(host, reviewed_package, monkeypatch, name):
    package, inventory = reviewed_package
    module = SimpleNamespace()
    monkeypatch.setitem(sys.modules, name, module)
    with pytest.raises(RuntimeError, match='preloaded'):
        with host._reviewed_package_imports(package, inventory):
            pytest.fail('A preloaded application module cannot be admitted.')
    assert sys.modules[name] is module


def test_reviewed_package_rejects_redirected_parent(host, reviewed_package, tmp_path):
    import importlib

    package, inventory = reviewed_package
    with host._reviewed_package_imports(package, inventory):
        parent = importlib.import_module('carr_library.security')
        parent.__path__ = [str(tmp_path)]
        with pytest.raises(ImportError, match='parent package path'):
            importlib.import_module('carr_library.security.nested')


def test_reviewed_package_rejects_ambiguous_inventory(host, reviewed_package):
    import importlib

    package, inventory = reviewed_package
    (package / 'security.py').write_bytes(b'pass\n')
    (package / 'security/__init__.py').write_bytes(b'pass\n')
    inventory = host._inventory(package)
    with host._reviewed_package_imports(package, inventory):
        with pytest.raises(ImportError, match='Ambiguous'):
            importlib.import_module('carr_library.security')


def test_reviewed_package_rejects_reload(host, reviewed_package):
    import importlib

    package, inventory = reviewed_package
    with host._reviewed_package_imports(package, inventory):
        module = importlib.import_module('carr_library')
        with pytest.raises(ImportError, match='Unexpected maintenance package import'):
            importlib.reload(module)


def test_reviewed_package_imports_actual_maintenance_closure_in_fresh_process():
    """Import the real source closure; do not install or activate the product."""
    import subprocess

    code = r'''
import importlib.util
from pathlib import Path
import sys
wrapper, package = map(lambda value: Path(value).resolve(), sys.argv[1:])
# Source-only qualification: the guarded finder, not an ordinary sys.path
# import, must resolve the separately packaged reviewed bootstrap tree.
bootstrap = package.parent.parent / 'bootstrap'
spec = importlib.util.spec_from_file_location('actual_external_host', wrapper)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
inventory = host._inventory(package)
bootstrap_inventory = host._bootstrap_source_inventory(bootstrap)
with host._reviewed_package_imports(package, inventory,
                                   bootstrap=(bootstrap, bootstrap_inventory)):
    from carr_library.security.maintenance import main
    assert callable(main)
    # Exercise the actual vendor package and its relative import from base.
    # HTML extraction is optional and imports bs4; requiring that unrelated
    # dependency in the core maintenance host falsely rejects minimal hosts.
    from bootstrap.vendor.cairn_extractors import txt_extractor, base
    extractor = txt_extractor.TxtExtractor()
    assert isinstance(extractor, base.BaseExtractor)
    assert '.txt' in extractor.supported_extensions
    assert txt_extractor.__name__ == 'bootstrap.vendor.cairn_extractors.txt_extractor'
    assert base.__name__ == 'bootstrap.vendor.cairn_extractors.base'
    assert host._loaded_origins(package, inventory) is None
    assert host._loaded_origins(bootstrap, bootstrap_inventory, root_name='bootstrap') is None
    assert host._inventory(package) == inventory
    assert host._bootstrap_source_inventory(bootstrap) == bootstrap_inventory
    assert all(isinstance(module.__spec__.loader, host._ReviewedSourceLoader)
               for name, module in sys.modules.copy().items()
               if (name in ('carr_library', 'bootstrap') or
                   name.startswith(('carr_library.', 'bootstrap.')))
               and getattr(module, '__file__', None) is not None)
assert not any(name in ('carr_library', 'bootstrap') or
               name.startswith(('carr_library.', 'bootstrap.')) for name in sys.modules)
'''
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', code,
         str(ROOT / 'packaging/windows_installer/managed_update.py'),
         str(ROOT / 'src/carr_library')],
        capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


@pytest.mark.parametrize('change', ['missing', 'changed', 'extra', 'source-only',
                                    'missing-root', 'missing-nested-root'])
def test_bootstrap_host_requires_exact_packaged_projection(inert_host, change):
    host, source, installed, here, owners = inert_host
    root = installed.parent / 'bootstrap'
    if change == 'missing':
        (root / 'vendor/cairn_extractors/LICENSE').unlink()
    elif change == 'changed':
        (root / 'vendor/cairn_extractors/html_extractor.py').write_bytes(b'raise AssertionError()\n')
    elif change == 'extra':
        (root / 'extra.py').write_bytes(b'pass\n')
    elif change == 'source-only':
        shutil.copytree(host.PROJECT / 'bootstrap/semantic_compat', root / 'semantic_compat')
    elif change == 'missing-root':
        shutil.rmtree(root)
    else:
        (root / 'vendor/__init__.py').unlink()
    with pytest.raises((RuntimeError, FileNotFoundError)):
        host._host(owners)


def test_bootstrap_projection_matches_declared_package_layout(host):
    import tomllib
    config = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    setuptools = config['tool']['setuptools']
    packages = {name for name in setuptools['packages']
                if name == 'bootstrap' or name.startswith('bootstrap.')}
    assert packages == {'bootstrap', 'bootstrap.vendor', 'bootstrap.vendor.cairn_extractors'}
    assert setuptools['package-dir']['bootstrap'] == 'bootstrap'
    assert set(setuptools['package-data']['*']) == {
        '*.sql', '*.md', 'LICENSE', 'UPSTREAM.json', '_rispy_LICENSE'}
    root = ROOT / 'bootstrap'
    inventory = host._bootstrap_source_inventory(root)
    expected = {}
    for name in packages:
        directory = ROOT.joinpath(*name.split('.'))
        for path in directory.iterdir():
            if path.is_file() and (path.suffix in ('.py', '.sql', '.md') or
                                   path.name in ('LICENSE', 'UPSTREAM.json', '_rispy_LICENSE')):
                expected[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    assert inventory == expected
    assert 'vendor/cairn_extractors/LICENSE' in inventory


@pytest.fixture
def reviewed_bootstrap(host, reviewed_package, tmp_path, monkeypatch):
    for name in tuple(sys.modules):
        if name == 'bootstrap' or name.startswith('bootstrap.'):
            monkeypatch.delitem(sys.modules, name)
    package, inventory = reviewed_package
    bootstrap = tmp_path / 'bootstrap'
    nested = bootstrap / 'vendor/cairn_extractors'
    nested.mkdir(parents=True)
    (bootstrap / '__init__.py').write_bytes(b"VALUE = 'reviewed'\n")
    (nested.parent / '__init__.py').write_bytes(b'pass\n')
    (nested / '__init__.py').write_bytes(b'pass\n')
    (nested / 'helper.py').write_bytes(b"NESTED = 'reviewed'\n")
    (package / 'security/maintenance.py').write_bytes(
        b'from bootstrap import VALUE\nfrom bootstrap.vendor.cairn_extractors.helper import NESTED\n')
    return package, host._inventory(package), bootstrap, host._bootstrap_source_inventory(bootstrap)


@pytest.mark.parametrize('cache_mode', ['absent', 'timestamp', 'unchecked-hash'])
def test_bootstrap_imports_only_reviewed_bytes(host, reviewed_bootstrap, cache_mode):
    import importlib
    import py_compile
    package, inventory, bootstrap, boot_inventory = reviewed_bootstrap
    for path in (bootstrap / '__init__.py', bootstrap / 'vendor/cairn_extractors/helper.py'):
        reviewed = path.read_bytes()
        if cache_mode != 'absent':
            path.write_bytes(reviewed.replace(b'reviewed', b'old-data'))
            stamp = path.stat()
            mode = (py_compile.PycInvalidationMode.TIMESTAMP if cache_mode == 'timestamp'
                    else py_compile.PycInvalidationMode.UNCHECKED_HASH)
            py_compile.compile(str(path), doraise=True, invalidation_mode=mode)
            path.write_bytes(reviewed)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    before = tuple(sys.meta_path)
    with host._reviewed_package_imports(package, inventory, bootstrap=(bootstrap, boot_inventory)):
        module = importlib.import_module('carr_library.security.maintenance')
        assert module.VALUE == module.NESTED == 'reviewed'
        assert host._loaded_origins(bootstrap, boot_inventory, root_name='bootstrap') is None
    assert tuple(sys.meta_path) == before
    assert not any(name == 'bootstrap' or name.startswith('bootstrap.') for name in sys.modules)


@pytest.mark.parametrize('target', ['__init__.py', 'vendor/__init__.py',
                                    'vendor/cairn_extractors/helper.py'])
def test_bootstrap_imports_reject_changed_bytes(host, reviewed_bootstrap, target):
    import importlib
    package, inventory, bootstrap, boot_inventory = reviewed_bootstrap
    (bootstrap / target).write_bytes(b'raise AssertionError("Unexpected execution")\n')
    before = tuple(sys.meta_path)
    with pytest.raises(RuntimeError, match='changed before execution'):
        with host._reviewed_package_imports(package, inventory, bootstrap=(bootstrap, boot_inventory)):
            importlib.import_module('carr_library.security.maintenance')
    assert tuple(sys.meta_path) == before
    assert not any(name == 'bootstrap' or name.startswith('bootstrap.') for name in sys.modules)


@pytest.mark.parametrize('kind', ['source', 'sourceless'])
def test_bootstrap_imports_reject_unlisted_modules(host, reviewed_bootstrap, kind):
    import importlib
    import py_compile
    package, inventory, bootstrap, boot_inventory = reviewed_bootstrap
    path = bootstrap / 'vendor/extra.py'
    path.write_bytes(b'raise AssertionError("Unexpected fallback")\n')
    if kind == 'sourceless':
        py_compile.compile(str(path), cfile=str(path.with_suffix('.pyc')), doraise=True)
        path.unlink()
    with host._reviewed_package_imports(package, inventory, bootstrap=(bootstrap, boot_inventory)):
        with pytest.raises(ModuleNotFoundError, match='not in the reviewed'):
            importlib.import_module('bootstrap.vendor.extra')


@pytest.mark.parametrize('name', ['bootstrap', 'bootstrap.vendor.cairn_extractors.helper'])
def test_bootstrap_imports_reject_preloaded_modules(host, reviewed_bootstrap, monkeypatch, name):
    package, inventory, bootstrap, boot_inventory = reviewed_bootstrap
    module = SimpleNamespace()
    monkeypatch.setitem(sys.modules, name, module)
    with pytest.raises(RuntimeError, match='preloaded'):
        with host._reviewed_package_imports(package, inventory, bootstrap=(bootstrap, boot_inventory)):
            pytest.fail('A preloaded bootstrap module cannot be admitted.')
    assert sys.modules[name] is module


def test_bootstrap_imports_reject_redirected_parent(host, reviewed_bootstrap, tmp_path):
    import importlib
    package, inventory, bootstrap, boot_inventory = reviewed_bootstrap
    with host._reviewed_package_imports(package, inventory, bootstrap=(bootstrap, boot_inventory)):
        parent = importlib.import_module('bootstrap.vendor')
        parent.__path__ = [str(tmp_path)]
        with pytest.raises(ImportError, match='parent package path'):
            importlib.import_module('bootstrap.vendor.cairn_extractors')

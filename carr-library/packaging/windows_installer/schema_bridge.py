"""Source-bound external operator entry for the genuine schema5 bridge.

Run this exact committed checkout with its independently installed bridge wheel
in an isolated Windows environment outside every mutable transition root.
This command never imports the proposed B package into the operator process.
The signed plan and B target still require fresh TUF admission.
"""
import argparse
from hashlib import sha256
import importlib.abc
import importlib.machinery
import importlib.util
import json
import os
import re
from pathlib import Path
import stat
import sys
import subprocess
from tempfile import TemporaryDirectory
import tomllib
import types


HERE = Path(__file__).absolute().parent
PROJECT = HERE.parent.parent
MAX_FILES = 10000
MAX_BYTES = 128 * 1024**2
MAX_FILE = 16 * 1024**2


def _plain(path, *, folder=False):
    path = Path(path).absolute()
    for parent in reversed(path.parents):
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('The external maintenance host has a linked or redirected parent.')
    info = path.lstat()
    if (getattr(info, 'st_file_attributes', 0) & 0x400
            or (not stat.S_ISDIR(info.st_mode) if folder else
                not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        raise RuntimeError('The external maintenance host requires ordinary files and directories.')
    return info


def _read(path, maximum=MAX_FILE):
    before = _plain(path)
    if before.st_size > maximum:
        raise RuntimeError('A maintenance host file exceeds its finite identity bound.')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    stamp = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
                          item.st_ctime_ns, item.st_nlink)
    try:
        stream = os.fdopen(fd, 'rb')
    except BaseException as error:
        try:
            os.close(fd)
        except BaseException as close_error:
            error.add_note('Closing the untransferred host descriptor also failed: ' + repr(close_error))
        raise
    failure = None
    raw = None
    try:
        if stamp(os.fstat(stream.fileno())) != stamp(before):
            raise RuntimeError('A maintenance host file changed while opening.')
        raw = stream.read(maximum + 1)
        if len(raw) != before.st_size or stamp(os.fstat(stream.fileno())) != stamp(before):
            raise RuntimeError('A maintenance host file changed while reading.')
    except BaseException as error:
        failure = error
    try:
        stream.close()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Closing the host source also failed: ' + repr(error))
    if failure is not None:
        raise failure
    if stamp(_plain(path)) != stamp(before):
        raise RuntimeError('A maintenance host pathname changed during verification.')
    return raw


def _file(path):
    raw = _read(path)
    return len(raw), sha256(raw).hexdigest()


def _inventory(root):
    _plain(root, folder=True)
    result, total = {}, 0
    for current, folders, files in os.walk(root, followlinks=False):
        folders[:] = sorted(name for name in folders if name != '__pycache__')
        for name in folders:
            _plain(Path(current) / name, folder=True)
        for name in sorted(files):
            if name.endswith(('.pyc', '.pyo')):
                continue
            path = Path(current) / name
            size, checksum = _file(path)
            total += size
            if len(result) >= MAX_FILES or total > MAX_BYTES:
                raise RuntimeError('The maintenance host inventory exceeds its finite bound.')
            result[path.relative_to(root).as_posix()] = checksum
    if '__init__.py' not in result or not result:
        raise RuntimeError('The complete current package is required by the maintenance host.')
    return result


def _owner(value, *, allow_absent=False):
    raw = os.fspath(value)
    path = Path(raw).absolute()
    if raw.startswith(('//', '\\\\')) or any(part == '..' for part in path.parts):
        raise RuntimeError('Choose a direct local maintenance directory without parent aliases.')
    _plain(path.parent, folder=True)
    if os.path.lexists(path):
        before = _plain(path, folder=True)
        result = path.resolve(strict=True)
        current = _plain(result, folder=True)
        if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError('A maintenance directory identity changed while resolving.')
        return result
    if not allow_absent:
        raise RuntimeError('The existing program and research directories are required.')
    return path.parent.resolve(strict=True) / path.name


def _outside(path, owners):
    path = Path(path).absolute()
    if any(part == '..' for part in path.parts):
        raise RuntimeError('The external host cannot use parent aliases.')
    _plain(path, folder=stat.S_ISDIR(path.lstat().st_mode))
    path = path.resolve(strict=True)
    if any(path == root or path.is_relative_to(root) or root.is_relative_to(path)
           for root in owners):
        raise RuntimeError('Maintenance host trees and changed directories must be disjoint.')
    return path


def _package_root(name, source, owners):
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None or not spec.submodule_search_locations:
        raise RuntimeError('Install the exact reviewed bridge wheel in the independent maintenance environment.')
    package = _outside(Path(spec.origin).parent, owners)
    if (Path(spec.origin).name != '__init__.py'
            or tuple(Path(value).absolute() for value in spec.submodule_search_locations) != (package,)
            or package == source):
        raise RuntimeError('The isolated maintenance host must use its exact independently installed package.')
    return package


def _host(owners):
    _outside(Path(__file__), owners)
    project = _outside(PROJECT, owners)
    _outside(sys.executable, owners)
    _outside(sys.prefix, owners)
    _plain(sys.executable)
    _plain(sys.prefix, folder=True)
    source = _outside(project / 'src/carr_library', owners)
    package = _package_root('carr_library', source, owners)
    expected, installed = _inventory(source), _inventory(package)
    if installed != expected:
        raise RuntimeError('The installed maintenance package differs from the adjacent reviewed source.')
    helpers = {
        'maintenance.py': HERE / 'maintenance.py',
        'installation_lease.py': source / 'installation_lease.py',
        'bundle_verifier.py': project / 'packaging/install_windows.py',
        'managed_installation.py': source / 'managed_installation.py',
        'windows_job.py': source / 'audio/windows_job.py',
        'cleanup.py': source / 'audio/cleanup.py',
        'capture_types.py': source / 'audio/capture_types.py',
    }
    for name in helpers:
        if name != 'maintenance.py' and os.path.lexists(HERE / name):
            raise RuntimeError('An adjacent override cannot replace the reviewed current maintenance helper.')
    identity = {name: _file(_outside(path, owners))[1] for name, path in helpers.items()}
    identity['schema_bridge.py'] = _file(Path(__file__))[1]
    return package, helpers, {'package': expected, 'helpers': identity}



def _loaded_origins(package, inventory, *, package_name='carr_library'):
    """Bind real namespace portions as well as regular loaded package files."""
    from importlib.machinery import NamespaceLoader

    for name, module in tuple(sys.modules.items()):
        if name != package_name and not name.startswith(package_name + '.'):
            continue
        origin = getattr(module, '__file__', None)
        if origin is not None:
            selected = Path(origin).resolve(strict=True)
            if not selected.is_relative_to(package):
                raise RuntimeError('A loaded maintenance module belongs to another package root: ' + name)
            relative = selected.relative_to(package).as_posix()
            spec = getattr(module, '__spec__', None)
            if (spec is None or spec.name != name or spec.origin != origin
                    or relative not in inventory or _file(selected)[1] != inventory[relative]):
                raise RuntimeError('A loaded maintenance module differs from its committed source: ' + name)
            continue
        # Several canonical subpackages intentionally have no __init__.py.
        # Only their one exact, inventoried installed namespace is admitted.
        parts = name.split('.')
        spec = getattr(module, '__spec__', None)
        expected = package.joinpath(*parts[1:])
        locations = getattr(spec, 'submodule_search_locations', None)
        module_locations = getattr(module, '__path__', None)
        prefix = '/'.join(parts[1:]) + '/'
        if (name == package_name or any(not part.isidentifier() for part in parts)
                or spec is None or spec.name != name or spec.origin is not None
                or not isinstance(spec.loader, NamespaceLoader)
                or locations is None or module_locations is None
                or tuple(Path(value).absolute() for value in locations) != (expected,)
                or tuple(Path(value).absolute() for value in module_locations) != (expected,)
                or prefix + '__init__.py' in inventory
                or not any(relative.startswith(prefix) for relative in inventory)):
            raise RuntimeError('A loaded maintenance namespace differs from its exact installed package: ' + name)
        _plain(expected, folder=True)
        if expected.resolve(strict=True) != expected:
            raise RuntimeError('A loaded maintenance namespace changed its local directory: ' + name)



def _git(repository, *arguments):
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    try:
        result = subprocess.run(['git', '--no-replace-objects', '-C', str(repository),
            *arguments], capture_output=True, check=True, timeout=20, env=environment)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError('The exact committed bridge source is required locally.') from error
    return result.stdout


def _committed_host(source_commit, wheel, paths, before, owners):
    """Use the existing real wheel/Git byte oracle before any product import."""
    if type(source_commit) is not str or not re.fullmatch('[0-9a-f]{40}', source_commit):
        raise RuntimeError('Supply the exact full bridge source commit.')
    repository = _outside(PROJECT.parent, owners)
    resolved = _git(repository, 'rev-parse', '--verify',
                    source_commit + '^{commit}').decode('ascii').strip()
    if resolved != source_commit:
        raise RuntimeError('The bridge identity does not resolve to the exact commit.')
    oracle_path = _outside(PROJECT / 'packaging/source_wheel.py', owners)
    specifier = source_commit + ':carr-library/packaging/source_wheel.py'
    size = _git(repository, 'cat-file', '-s', specifier).decode('ascii').strip()
    if not size.isdecimal() or not 0 < int(size) <= MAX_FILE:
        raise RuntimeError('The committed wheel oracle exceeds its finite bound.')
    raw = _git(repository, 'cat-file', 'blob', specifier)
    if len(raw) != int(size) or raw != _read(oracle_path):
        raise RuntimeError('The wheel oracle differs from the exact bridge commit.')
    oracle = types.ModuleType('_resonance_committed_source_wheel')
    oracle.__file__ = str(oracle_path)
    exec(compile(raw, str(oracle_path), 'exec', dont_inherit=True), oracle.__dict__)
    wheel = _outside(wheel, owners)
    evidence = oracle.verify_application_wheel(wheel, repository, source_commit)
    if sha256(_read(wheel, oracle.MAX_WHEEL)).hexdigest() != evidence['wheel_sha256']:
        raise RuntimeError('The independently verified bridge wheel changed.')
    entries = oracle._tree(repository, source_commit)
    configuration = tomllib.loads(oracle._blob(
        repository, entries, 'carr-library/pyproject.toml').decode('utf-8'))
    admitted, _ = oracle._inventory(configuration, entries)
    expected, bootstrap = {}, {}
    for destination, source in admitted.items():
        if destination.startswith('carr_library/'):
            selected, relative = expected, destination.removeprefix('carr_library/')
        elif destination.startswith('bootstrap/'):
            selected, relative = bootstrap, destination.removeprefix('bootstrap/')
        else:
            raise RuntimeError('The bridge wheel contains another application package.')
        checksum = sha256(oracle._blob(repository, entries, source)).hexdigest()
        selected[relative] = checksum
        if selected is bootstrap:
            if _file(_outside(repository / source, owners))[1] != checksum:
                raise RuntimeError('A bundled bootstrap source differs from the exact bridge commit.')
    if expected != before['package']:
        raise RuntimeError('The installed bridge package differs from the exact committed wheel source.')
    bootstrap_source = _outside(PROJECT / 'bootstrap', owners)
    bootstrap_root = _package_root('bootstrap', bootstrap_source, owners)
    if not bootstrap or _inventory(bootstrap_root) != bootstrap:
        raise RuntimeError('The installed bundled bootstrap differs from the committed bridge wheel.')
    committed = {
        'maintenance.py': 'carr-library/packaging/windows_installer/maintenance.py',
        'installation_lease.py': 'carr-library/src/carr_library/installation_lease.py',
        'bundle_verifier.py': 'carr-library/packaging/install_windows.py',
        'managed_installation.py': 'carr-library/src/carr_library/managed_installation.py',
        'windows_job.py': 'carr-library/src/carr_library/audio/windows_job.py',
        'cleanup.py': 'carr-library/src/carr_library/audio/cleanup.py',
        'capture_types.py': 'carr-library/src/carr_library/audio/capture_types.py',
        'schema_bridge.py': 'carr-library/packaging/windows_installer/schema_bridge.py',
    }
    for name, relative in committed.items():
        if sha256(oracle._blob(repository, entries, relative)).hexdigest() != before['helpers'][name]:
            raise RuntimeError('A bridge host helper differs from the exact source: ' + name)
    return dict(evidence, oracle_sha256=sha256(raw).hexdigest(),
                bootstrap=dict(root=str(bootstrap_root), source=str(bootstrap_source), files=bootstrap))


class _ExactLoader(importlib.abc.Loader):
    """Execute the checked source bytes, never a pre-existing bytecode cache."""
    def __init__(self, raw, filename):
        self.raw, self.filename = raw, str(filename)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(compile(self.raw, self.filename, 'exec', dont_inherit=True), module.__dict__)


class _ExactPackage(importlib.abc.MetaPathFinder):
    def __init__(self, package, inventory, *, package_name='carr_library'):
        if package_name not in ('carr_library', 'bootstrap'):
            raise RuntimeError('The bridge loader accepts only its two committed package roots.')
        self.package, self.inventory = package, dict(inventory)
        self.package_name = package_name

    def find_spec(self, fullname, path=None, target=None):
        if fullname != self.package_name and not fullname.startswith(self.package_name + '.'):
            return None
        parts = fullname.split('.')
        if any(not part.isidentifier() for part in parts) or target is not None:
            raise ImportError('A bridge module cannot use an alias or reload authority.')
        parent = self.package.joinpath(*parts[1:-1])
        if fullname != self.package_name and tuple(
                Path(value).absolute() for value in (path or ())) != (parent,):
            raise ImportError('A bridge module has another parent import namespace.')
        relative = '/'.join(parts[1:])
        prefix = relative + '/' if relative else ''
        initializer = prefix + '__init__.py'
        module_name = relative + '.py'
        if initializer in self.inventory:
            selected, package = initializer, True
        elif module_name in self.inventory:
            selected, package = module_name, False
        elif relative and any(name.startswith(prefix) for name in self.inventory):
            directory = self.package / relative
            _plain(directory, folder=True)
            spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
            spec.submodule_search_locations = [str(directory)]
            return spec
        else:
            raise ImportError('The committed bridge does not contain module ' + fullname)
        filename = self.package / selected
        raw = _read(filename)
        if sha256(raw).hexdigest() != self.inventory[selected]:
            raise ImportError('The bridge module changed before execution: ' + fullname)
        return importlib.util.spec_from_file_location(fullname, filename,
            loader=_ExactLoader(raw, filename),
            submodule_search_locations=[str(filename.parent)] if package else None)


def _capture_helpers(paths, before, destination):
    result = {}
    for name, path in paths.items():
        raw = _read(path)
        if sha256(raw).hexdigest() != before['helpers'][name]:
            raise RuntimeError('A committed helper changed before its private capture: ' + name)
        target = destination / name
        failure = None
        stream = target.open('xb')
        try:
            if stream.write(raw) != len(raw):
                raise RuntimeError('A private helper capture was incomplete.')
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException as error:
            failure = error
        try:
            stream.close()
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note('Closing the helper capture also failed: ' + repr(error))
        if failure is not None:
            raise failure
        if _file(target)[1] != before['helpers'][name]:
            raise RuntimeError('The captured helper differs from its committed source.')
        result[name] = target
    return result


def _unchanged(package, before, owners, wheel, evidence, captured=None):
    after_package, _, after = _host(owners)
    if after_package != package or after != before:
        raise RuntimeError('The independent bridge host changed during the operation.')
    if sha256(_read(wheel, 64 * 1024**2)).hexdigest() != evidence['wheel_sha256']:
        raise RuntimeError('The reviewed bridge wheel changed during the operation.')
    if _file(PROJECT / 'packaging/source_wheel.py')[1] != evidence['oracle_sha256']:
        raise RuntimeError('The committed wheel oracle changed during the operation.')
    if captured is not None:
        for name, path in captured.items():
            if _file(path)[1] != before['helpers'][name]:
                raise RuntimeError('The private helper capture changed during maintenance.')
    _loaded_origins(package, before['package'])
    bootstrap = evidence['bootstrap']
    root = _package_root('bootstrap', Path(bootstrap['source']), owners)
    if str(root) != bootstrap['root'] or _inventory(root) != bootstrap['files']:
        raise RuntimeError('The independently installed bundled bootstrap changed.')
    for name, checksum in bootstrap['files'].items():
        if _file(Path(bootstrap['source']) / name)[1] != checksum:
            raise RuntimeError('The committed bootstrap source changed during maintenance.')
    _loaded_origins(root, bootstrap['files'], package_name='bootstrap')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (['--help'], ['-h']):
        print(__doc__)
        print('review|apply|recover --program PATH --data PATH --recovery PATH --cache PATH '
              '--bridge-source-commit COMMIT --host-wheel FILE --bootstrap FILE '
              '--bootstrap-sha256 SHA256 --product PRODUCT --channel CHANNEL --current-build N '
              '--anchor-profile PROFILE --anchor-reference REFERENCE '
              '[--repository PATH --plan-target NAME] '
              '[--plan-sha256 SHA256 --package-sha256 SHA256 --library-sha256 SHA256] '
              '[--capacity-profile large-source-v1] [--health-timeout SECONDS] [--describe-host]')
        return 0
    if os.name != 'nt' or not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        raise RuntimeError('Use a separate Windows Python host with -I -B for bridge maintenance.')
    host_parser = argparse.ArgumentParser(add_help=False)
    host_parser.add_argument('--host-wheel', required=True)
    host_parser.add_argument('--describe-host', action='store_true')
    selected_host, argv = host_parser.parse_known_args(argv)
    parser = argparse.ArgumentParser(add_help=False)
    for name in ('program', 'data', 'recovery', 'cache', 'bridge-source-commit'):
        parser.add_argument('--' + name, required=True)
    selected, _ = parser.parse_known_args(argv)
    owners = (_owner(selected.program), _owner(selected.data),
              _owner(selected.recovery, allow_absent=True), _owner(selected.cache, allow_absent=True))
    package, paths, before = _host(owners)
    if any(name == root or name.startswith(root + '.')
           for name in sys.modules for root in ('carr_library', 'bootstrap')):
        raise RuntimeError('Start a fresh isolated host without preloaded application modules.')
    wheel = _outside(Path(selected_host.host_wheel), owners)
    evidence = _committed_host(selected.bridge_source_commit, wheel, paths, before, owners)
    host_digest = sha256(json.dumps({'files': before, 'source': evidence},
        sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    proof = dict(schema='carr-schema5-bridge-host/1', host_sha256=host_digest,
        source_commit=selected.bridge_source_commit, wheel_sha256=evidence['wheel_sha256'],
        oracle_sha256=evidence['oracle_sha256'], package_files=len(before['package']),
        bootstrap_files=len(evidence['bootstrap']['files']),
        wrapper_sha256=before['helpers']['schema_bridge.py'],
        python_sha256=_file(Path(sys.executable))[1])
    if selected_host.describe_host:
        _unchanged(package, before, owners, wheel, evidence)
        print(json.dumps(dict(proof, status='host-review-only', executable_authority=False),
                         sort_keys=True), flush=True)
        return 0
    finders = (_ExactPackage(package, before['package']),
               _ExactPackage(Path(evidence['bootstrap']['root']), evidence['bootstrap']['files'],
                             package_name='bootstrap'))
    temporary = TemporaryDirectory(prefix='resonance-bridge-host-')
    failure = None
    captured = None
    result = None
    try:
        destination = _outside(Path(temporary.name), owners)
        captured = _capture_helpers(paths, before, destination)
        # Only the verified package loader is added. The private helper directory
        # never becomes a general Python import path.
        for finder in finders:
            sys.meta_path.insert(0, finder)
        spec = importlib.util.spec_from_file_location(
            '_resonance_exact_external_bridge_maintenance', captured['maintenance.py'])
        maintenance = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(maintenance)
        if {name: Path(path).absolute() for name, path in maintenance.HELPERS.items()} != captured:
            raise RuntimeError('The maintenance owner loaded another helper closure.')
        from carr_library.security.schema_transition_command import main as execute
        _loaded_origins(package, before['package'])
        result = execute(argv, maintenance=maintenance)
    except BaseException as error:
        failure = error
    try:
        _unchanged(package, before, owners, wheel, evidence, captured)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Final external host verification also failed: ' + repr(error))
    finally:
        for finder in finders:
            if finder in sys.meta_path:
                sys.meta_path.remove(finder)
    try:
        temporary.cleanup()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Private host cleanup also failed: ' + repr(error))
    if failure is not None:
        raise failure
    print(json.dumps(dict(proof, status='host-unchanged'), sort_keys=True), flush=True)
    return result


if __name__ == '__main__':
    raise SystemExit(main())

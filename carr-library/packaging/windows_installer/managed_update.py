"""Operator entry for apply/recover from a reviewed external host checkout.

Use an isolated Python environment with this exact checkout installed, outside
the program, research and recovery directories. This is an operator maintenance
entry; running installed applications are refused by their existing exclusive
maintenance lease. This wrapper does not accept an in-application handoff.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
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


def _read_file(path):
    before = _plain(path)
    if before.st_size > MAX_FILE:
        raise RuntimeError('A maintenance host file exceeds its finite identity bound.')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    stamp = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
                          item.st_ctime_ns, item.st_nlink)
    try:
        stream = os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise
    with stream:
        if stamp(os.fstat(stream.fileno())) != stamp(before):
            raise RuntimeError('A maintenance host file changed while opening.')
        raw = stream.read(MAX_FILE + 1)
        if len(raw) != before.st_size or stamp(os.fstat(stream.fileno())) != stamp(before):
            raise RuntimeError('A maintenance host file changed while reading.')
    if stamp(_plain(path)) != stamp(before):
        raise RuntimeError('A maintenance host pathname changed during verification.')
    return raw


def _file(path):
    raw = _read_file(path)
    return len(raw), sha256(raw).hexdigest()


def _load_reviewed_helper(name, path, checksum, *, nested_loader=None,
                          process_loader=None, register=False):
    """Execute the admitted source bytes, never a cached code object."""
    raw = _read_file(path)
    if sha256(raw).hexdigest() != checksum:
        raise RuntimeError('The reviewed maintenance helper changed before execution.')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if nested_loader is not None:
        module._reviewed_nested_loader = nested_loader
    if process_loader is not None:
        module._reviewed_process_loader = process_loader
    if register:
        if name in sys.modules:
            raise RuntimeError('A reviewed process module is already registered.')
        sys.modules[name] = module
    # SourceFileLoader.exec_module may read a .pyc even with -B or -I.
    # Compile the exact already checked bytes, retaining module metadata.
    try:
        exec(compile(raw, str(path), 'exec', dont_inherit=True), vars(module))
    except BaseException:
        if register and sys.modules.get(name) is module:
            del sys.modules[name]
        raise
    return module


def _nested_loader(paths, checksums):
    """Bind the external owner's direct helper imports to admitted bytes."""
    allowed = {
        'resonance_installation_lease': 'installation_lease.py',
        'resonance_trusted_bundle_verifier': 'bundle_verifier.py',
        'resonance_managed_upgrade_protocol': 'managed_installation.py',
    }

    def load(name, path):
        key = allowed.get(name)
        if (key is None or key not in paths or key not in checksums
                or Path(path).absolute() != paths[key]):
            raise RuntimeError('A nested maintenance helper differs from the admitted closure.')
        return _load_reviewed_helper(name, path, checksums[key])

    return load


def _reviewed_process_loader(paths, checksums):
    """Load the finite process-helper closure from admitted source bytes."""
    order = ('capture_types.py', 'cleanup.py', 'windows_job.py')
    registered = {}
    api = None

    def load(directory):
        nonlocal api
        directory = Path(directory).absolute()
        if any(key not in paths or key not in checksums
               or paths[key] != directory / key for key in order):
            raise RuntimeError('The process helper differs from the admitted closure.')
        name = '_resonance_installer_process_' + sha256(str(directory).encode('utf-8')).hexdigest()[:24]
        present = {key for key in sys.modules if key == name or key.startswith(name + '.')}
        if api is not None:
            if (present != set(registered)
                    or any(sys.modules.get(key) is not value for key, value in registered.items())
                    or registered[name].__path__ != []
                    or registered[name].__spec__.submodule_search_locations != []):
                raise RuntimeError('The reviewed process package registration changed.')
            return api
        if present:
            raise RuntimeError('The reviewed process package is already registered.')
        package = types.ModuleType(name)
        package.__package__ = name
        # The complete closure is explicitly registered below. No fallback
        # filesystem search (including cached bytecode) is permitted.
        package.__path__ = []
        package.__spec__ = importlib.util.spec_from_loader(name, loader=None, is_package=True)
        sys.modules[name] = registered[name] = package
        try:
            for key in order:
                stem = key[:-3]
                qualified = name + '.' + stem
                module = _load_reviewed_helper(qualified, paths[key], checksums[key], register=True)
                registered[qualified] = module
                setattr(package, stem, module)
            api = types.SimpleNamespace(
                JobProcess=package.windows_job.JobProcess,
                pending_cleanup=package.cleanup.pending_cleanup,
                AudioCleanupPending=package.capture_types.AudioCleanupPending)
        except BaseException:
            for key, value in reversed(tuple(registered.items())):
                if sys.modules.get(key) is value:
                    del sys.modules[key]
            registered.clear()
            raise
        return api

    return load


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


def _bootstrap_source_inventory(root):
    """Project reviewed source onto the declared setuptools bootstrap packages.

    The semantic_compat research directory and requirements-external.txt are
    source-only. Match the explicit bootstrap package directories and shared
    package-data declaration in pyproject.toml; extra installed files never
    become import authority.
    """
    inventory = _inventory(root)
    directories = {'.', 'vendor', 'vendor/cairn_extractors'}
    result = {}
    for relative, checksum in inventory.items():
        path = Path(relative)
        if path.parent.as_posix() not in directories:
            continue
        if path.suffix in ('.py', '.sql', '.md') or path.name in (
                'LICENSE', 'UPSTREAM.json', '_rispy_LICENSE'):
            result[relative] = checksum
    if not {'__init__.py', 'vendor/__init__.py',
            'vendor/cairn_extractors/__init__.py'} <= result.keys():
        raise RuntimeError('The complete reviewed bootstrap packages are required.')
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


def _host(owners):
    _outside(Path(__file__), owners)
    project = _outside(PROJECT, owners)
    _outside(sys.executable, owners)
    _outside(sys.prefix, owners)
    # A venv outside the installation can still borrow its base interpreter
    # and DLL/runtime directory from the program being replaced.
    _outside(sys.base_prefix, owners)
    _outside(sys.base_exec_prefix, owners)
    base_executable = getattr(sys, '_base_executable', sys.executable)
    _outside(base_executable, owners)
    _plain(sys.executable)
    _plain(sys.prefix, folder=True)
    _plain(sys.base_prefix, folder=True)
    _plain(sys.base_exec_prefix, folder=True)
    _plain(base_executable)
    source = _outside(project / 'src/carr_library', owners)
    spec = importlib.util.find_spec('carr_library')
    if spec is None or spec.origin is None or not spec.submodule_search_locations:
        raise RuntimeError('Install this reviewed checkout in the independent maintenance environment.')
    package = _outside(Path(spec.origin).parent, owners)
    if (Path(spec.origin).name != '__init__.py'
            or tuple(Path(value).absolute() for value in spec.submodule_search_locations) != (package,)
            or package == source):
        raise RuntimeError('The isolated maintenance host must use its exact independently installed package.')
    expected, installed = _inventory(source), _inventory(package)
    if installed != expected:
        raise RuntimeError('The installed maintenance package differs from the adjacent reviewed source.')
    # Both application-owned top-level namespaces share the independently
    # installed distribution. Bind bootstrap to that exact sibling rather
    # than to a same-named package selected by a generic import finder.
    bootstrap_source = _outside(project / 'bootstrap', owners)
    bootstrap = _outside(package.parent / 'bootstrap', owners)
    expected_bootstrap = _bootstrap_source_inventory(bootstrap_source)
    if bootstrap == bootstrap_source or _inventory(bootstrap) != expected_bootstrap:
        raise RuntimeError('The installed bootstrap package differs from the adjacent reviewed source.')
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
    identity['managed_update.py'] = _file(Path(__file__))[1]
    return package, helpers, {'package': expected, 'bootstrap': expected_bootstrap,
                              'helpers': identity}



def _loaded_origins(package, inventory, root_name='carr_library'):
    """Bind real namespace portions as well as regular loaded package files."""
    from importlib.machinery import NamespaceLoader

    for name, module in tuple(sys.modules.items()):
        if name != root_name and not name.startswith(root_name + '.'):
            continue
        origin = getattr(module, '__file__', None)
        if origin is not None:
            path = Path(origin).absolute()
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(package):
                raise RuntimeError('A loaded maintenance module belongs to another package root: ' + name)
            relative = resolved.relative_to(package).as_posix()
            spec = getattr(module, '__spec__', None)
            parts = name.split('.')
            stem = '/'.join(parts[1:])
            expected = (('__init__.py',) if not stem else
                        (stem + '.py', stem + '/__init__.py'))
            if (path != resolved or relative not in inventory or relative not in expected
                    or spec is None or spec.name != name
                    or spec.origin != origin or _file(path)[1] != inventory[relative]):
                raise RuntimeError('A loaded maintenance module differs from its exact installed file: ' + name)
            # A regular package can redirect future child imports even when
            # its own __init__.py and origin are exact. Bind both search paths.
            locations = spec.submodule_search_locations
            module_locations = getattr(module, '__path__', None)
            if path.name == '__init__.py':
                if (locations is None or module_locations is None
                        or tuple(Path(value) for value in locations) != (path.parent,)
                        or tuple(Path(value) for value in module_locations) != (path.parent,)):
                    raise RuntimeError('A loaded maintenance package has unexpected import paths: ' + name)
            elif locations is not None or module_locations is not None:
                raise RuntimeError('A loaded maintenance module has unexpected import paths: ' + name)
            continue
        # Several canonical subpackages intentionally have no __init__.py.
        # Only their one exact, inventoried installed namespace is admitted.
        parts = name.split('.')
        spec = getattr(module, '__spec__', None)
        expected = package.joinpath(*parts[1:])
        locations = getattr(spec, 'submodule_search_locations', None)
        module_locations = getattr(module, '__path__', None)
        prefix = '/'.join(parts[1:]) + '/'
        if (name == root_name or any(not part.isidentifier() for part in parts)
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

class _ReviewedSourceLoader(importlib.machinery.SourceFileLoader):
    def __init__(self, name, path, checksum):
        super().__init__(name, str(path))
        self.checksum = checksum

    def get_code(self, fullname):
        if fullname != self.name:
            raise ImportError('Unexpected maintenance module identity.')
        raw = _read_file(Path(self.path))
        if sha256(raw).hexdigest() != self.checksum:
            raise RuntimeError('The reviewed maintenance package changed before execution.')
        return compile(raw, self.path, 'exec', dont_inherit=True)


class _ReviewedPackageFinder:
    """Resolve one installed application namespace from its admitted inventory."""

    def __init__(self, package, inventory, root_name='carr_library'):
        self.package = package
        self.inventory = dict(inventory)
        self.root_name = root_name

    def find_spec(self, fullname, path=None, target=None):
        if fullname != self.root_name and not fullname.startswith(self.root_name + '.'):
            return None
        parts = fullname.split('.')[1:]
        if any(not part.isidentifier() for part in parts) or target is not None:
            raise ImportError('Unexpected maintenance package import.')
        if parts and (path is None or tuple(Path(value) for value in path) !=
                      (self.package.joinpath(*parts[:-1]),)):
            raise ImportError('Unexpected maintenance parent package path.')
        stem = '/'.join(parts)
        prefix = stem + '/' if stem else ''
        candidates = [prefix + '__init__.py']
        if stem:
            candidates.append(stem + '.py')
        matches = [relative for relative in candidates if relative in self.inventory]
        if len(matches) > 1:
            raise ImportError('Ambiguous maintenance module in reviewed inventory.')
        if matches:
            relative = matches[0]
            filename = self.package / relative
            loader = _ReviewedSourceLoader(fullname, filename, self.inventory[relative])
            return importlib.util.spec_from_file_location(fullname, filename, loader=loader)
        if stem and any(relative.startswith(prefix) for relative in self.inventory):
            directory = self.package.joinpath(*parts)
            _plain(directory, folder=True)
            if directory.resolve(strict=True) != directory:
                raise ImportError('Unexpected maintenance namespace directory.')
            spec = importlib.util.spec_from_loader(fullname, loader=None, is_package=True)
            spec.submodule_search_locations = [str(directory)]
            return spec
        # Raising rather than returning None prevents a fallback to .pyc,
        # extension modules or another finder outside the reviewed inventory.
        raise ModuleNotFoundError('Module is not in the reviewed maintenance inventory: ' + fullname,
                                  name=fullname)


@contextmanager
def _reviewed_package_imports(package, inventory, *, bootstrap=None):
    finders = [_ReviewedPackageFinder(package, inventory)]
    if bootstrap is not None:
        finders.append(_ReviewedPackageFinder(*bootstrap, root_name='bootstrap'))
    roots = tuple(finder.root_name for finder in finders)

    def owned(name):
        return any(name == root or name.startswith(root + '.') for root in roots)

    # Exact on-disk origins cannot attest to code which ran before admission.
    if any(owned(name) for name in sys.modules):
        raise RuntimeError('Use a fresh maintenance host without preloaded application modules.')
    sys.meta_path[:0] = finders
    try:
        yield
    finally:
        for finder in finders:
            if finder in sys.meta_path:
                sys.meta_path.remove(finder)
        # This is a one-shot operator host; never reuse an admitted module
        # under a subsequent, potentially different inventory.
        for name in tuple(sys.modules):
            if owned(name):
                del sys.modules[name]


class _PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'Invalid maintenance arguments. Use --help for the supported options.\n')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ['--help'] or argv == ['-h']:
        print(__doc__)
        print('apply|recover --program PATH --data PATH --recovery PATH '
              '--repository PATH --bootstrap FILE --bootstrap-sha256 SHA256 '
              '--product PRODUCT --channel CHANNEL --current-build INTEGER '
              '--cache PATH --target NAME --anchor-profile PROFILE '
              '--anchor-reference REFERENCE [--package-sha256 SHA256] '
              '[--describe-host] [--data-migration v5-to-v6-academic-edition]')
        return 0
    if os.name != 'nt' or not sys.flags.isolated:
        raise RuntimeError('Use a separate isolated Windows Python host for standard managed maintenance.')
    review_parser = _PrivateArgumentParser(prog='managed_update', add_help=False)
    review_parser.add_argument('--describe-host', action='store_true')
    review, argv = review_parser.parse_known_args(argv)
    roots = _PrivateArgumentParser(prog='managed_update', add_help=False)
    for name in ('program', 'data', 'recovery'):
        roots.add_argument('--' + name, required=True)
    if not review.describe_host:
        roots.add_argument('--cache', required=True)
    selected, _ = roots.parse_known_args(argv)
    owners = (_owner(selected.program), _owner(selected.data),
              _owner(selected.recovery, allow_absent=True))
    if not review.describe_host:
        # Transfer state is mutable too. Reject a cache inside any reviewed
        # host tree before loading helpers or constructing the local client.
        owners += (_owner(selected.cache, allow_absent=True),)
    package, paths, before = _host(owners)
    # Reject unexpected already-loaded module origins before loading the
    # external helper or opening any mutable research/installation owner.
    _loaded_origins(package, before['package'])
    bootstrap = package.parent / 'bootstrap'
    _loaded_origins(bootstrap, before['bootstrap'], root_name='bootstrap')
    host_digest = sha256(json.dumps(before, sort_keys=True,
                                   separators=(',', ':')).encode('utf-8')).hexdigest()
    if review.describe_host:
        # Identity review alone neither activates a package nor opens data.
        if argv != ['--program', selected.program, '--data', selected.data, '--recovery', selected.recovery]:
            raise RuntimeError('Host identity review accepts only the three changed directory bindings.')
        print(json.dumps({'schema': 'carr-maintenance-host-identity/1', 'host_sha256': host_digest,
                          'wrapper_sha256': _file(Path(__file__))[1],
                          'python_sha256': _file(Path(sys.executable))[1],
                          'package_files': len(before['package'])}, sort_keys=True), flush=True)
        return 0
    with _reviewed_package_imports(package, before['package'],
                                   bootstrap=(bootstrap, before['bootstrap'])):
        maintenance = _load_reviewed_helper('_resonance_reviewed_external_maintenance',
                                            paths['maintenance.py'],
                                            before['helpers']['maintenance.py'],
                                            nested_loader=_nested_loader(paths, before['helpers']),
                                            process_loader=_reviewed_process_loader(paths, before['helpers']))
        if {name: Path(path).absolute() for name, path in maintenance.HELPERS.items()} != paths:
            raise RuntimeError('The current maintenance owner loaded another helper closure.')
        try:
            from carr_library.security.maintenance import main as execute
            result = execute(argv, maintenance=maintenance)
        finally:
            after_package, _, after = _host(owners)
            if after_package != package or after != before:
                raise RuntimeError('The independent maintenance host changed during the operation.')
            _loaded_origins(package, before['package'])
            _loaded_origins(bootstrap, before['bootstrap'], root_name='bootstrap')
    print(json.dumps({'schema': 'carr-maintenance-host-proof/1',
                      'package_files': len(before['package']),
                      'host_sha256': host_digest,
                      'source_and_installed_unchanged': True}, sort_keys=True), flush=True)
    return result


def _cli(argv=None):
    try:
        return main(argv)
    except KeyboardInterrupt:
        print('Maintenance interrupted. Review recovery status before retrying.', file=sys.stderr)
        return 130
    except Exception:
        print('Maintenance failed. Check the reviewed host, local paths, trust inputs and recovery status.',
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(_cli())

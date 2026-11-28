"""Operator entry for apply/recover from a reviewed external host checkout.

Use an isolated Python environment with this exact checkout installed, outside
the program, research and recovery directories. This is an operator maintenance
entry. An explicitly configured installed Update view may transfer one reviewed
activation here; the host waits for the actual app and launcher to exit.
"""
import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys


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


def _file(path):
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


def _host(owners):
    _outside(Path(__file__), owners)
    project = _outside(PROJECT, owners)
    _outside(sys.executable, owners)
    _outside(sys.prefix, owners)
    _plain(sys.executable)
    _plain(sys.prefix, folder=True)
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
    return package, helpers, {'package': expected, 'helpers': identity}



def _loaded_origins(package, inventory):
    """Bind real namespace portions as well as regular loaded package files."""
    from importlib.machinery import NamespaceLoader

    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        origin = getattr(module, '__file__', None)
        if origin is not None:
            if not Path(origin).resolve(strict=True).is_relative_to(package):
                raise RuntimeError('A loaded maintenance module belongs to another package root: ' + name)
            continue
        # Several canonical subpackages intentionally have no __init__.py.
        # Only their one exact, inventoried installed namespace is admitted.
        parts = name.split('.')
        spec = getattr(module, '__spec__', None)
        expected = package.joinpath(*parts[1:])
        locations = getattr(spec, 'submodule_search_locations', None)
        module_locations = getattr(module, '__path__', None)
        prefix = '/'.join(parts[1:]) + '/'
        if (name == 'carr_library' or any(not part.isidentifier() for part in parts)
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

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ['--help'] or argv == ['-h']:
        print(__doc__)
        print('apply|recover --program PATH --data PATH --recovery PATH --configuration FILE '
              '--configuration-sha256 SHA256 --anchor-profile PROFILE --anchor-reference REFERENCE '
              '[--package-sha256 SHA256] [--describe-host] '
              '[--data-migration v5-to-v6-page-descriptor]')
        return 0
    if os.name != 'nt' or not sys.flags.isolated:
        raise RuntimeError('Use a separate isolated Windows Python host for standard managed maintenance.')
    handoff_parser = argparse.ArgumentParser(add_help=False)
    handoff_parser.add_argument('--application-handoff')
    handoff_parser.add_argument('--handoff-sha256')
    handoff_parser.add_argument('--describe-host', action='store_true')
    transfer, argv = handoff_parser.parse_known_args(argv)
    if bool(transfer.application_handoff) != bool(transfer.handoff_sha256):
        raise RuntimeError('The application handoff requires its exact independently carried digest.')
    if transfer.describe_host and transfer.application_handoff:
        raise RuntimeError('Host identity review cannot activate a package.')
    roots = argparse.ArgumentParser(add_help=False)
    for name in ('program', 'data', 'recovery'):
        roots.add_argument('--' + name, required=True)
    selected, _ = roots.parse_known_args(argv)
    owners = (_owner(selected.program), _owner(selected.data),
              _owner(selected.recovery, allow_absent=True))
    package, paths, before = _host(owners)
    host_digest = sha256(json.dumps(before, sort_keys=True,
                                   separators=(',', ':')).encode('utf-8')).hexdigest()
    if transfer.describe_host:
        # Operator provisioning only: identity is data, never a new authority.
        if argv != ['--program', selected.program, '--data', selected.data, '--recovery', selected.recovery]:
            raise RuntimeError('Host identity review accepts only the three changed directory bindings.')
        print(json.dumps({'schema': 'carr-maintenance-host-identity/1', 'host_sha256': host_digest,
                          'wrapper_sha256': _file(Path(__file__))[1],
                          'python_sha256': _file(Path(sys.executable))[1],
                          'package_files': len(before['package'])}, sort_keys=True), flush=True)
        return 0
    spec = importlib.util.spec_from_file_location('_resonance_reviewed_external_maintenance',
                                                  paths['maintenance.py'])
    maintenance = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maintenance)
    if {name: Path(path).absolute() for name, path in maintenance.HELPERS.items()} != paths:
        raise RuntimeError('The current maintenance owner loaded another helper closure.')
    handoff_root = None
    actual_result = None
    try:
        try:
            if transfer.application_handoff is None:
                from carr_library.security.maintenance import main as execute
                result = execute(argv, maintenance=maintenance)
            else:
                from carr_library.security.activation import await_application_exit
                from carr_library.security.maintenance import argument_parser, run_maintenance
                options = vars(argument_parser().parse_args(argv))
                handoff_root = await_application_exit(transfer.application_handoff,
                    transfer.handoff_sha256, options=options, host_sha256=host_digest)
                # Revalidate the whole independently installed host after waiting,
                # before the first existing maintenance operation is admitted.
                fresh_package, _, fresh = _host(owners)
                if fresh_package != package or fresh != before:
                    raise RuntimeError('The reviewed external host changed while awaiting the application.')
                actual_result = run_maintenance(**options, maintenance=maintenance)
                result = 0
        finally:
            after_package, _, after = _host(owners)
            if after_package != package or after != before:
                raise RuntimeError('The independent maintenance host changed during the operation.')
            _loaded_origins(package, before['package'])

    except Exception:
        if handoff_root is not None:
            from carr_library.security.activation import show_handoff_outcome
            try:
                show_handoff_outcome(complete=False,
                    log=Path(transfer.application_handoff).parent / 'host.log')
            except BaseException as observer_error:
                try:
                    print('The failed activation outcome could not be displayed: ' +
                          type(observer_error).__name__, file=sys.stderr, flush=True)
                except BaseException:
                    pass  # Preserve the original maintenance exception.
        raise
    if handoff_root is not None:
        from carr_library.security.activation import _fresh
        report_saved = True
        try:
            _fresh(handoff_root / 'result.json', {'schema': 'carr-activation-result/1',
                'request_sha256': transfer.handoff_sha256, 'host_sha256': host_digest,
                'application_and_launcher_exited': True, 'result': actual_result})
        except (OSError, ValueError):
            # The existing transaction already returned. A report observer must
            # not label a committed activation as failed or replay it.
            report_saved = False
            print('Activation returned; the optional handoff report could not be saved.', flush=True)
        print(json.dumps({'schema': 'carr-managed-maintenance/1', **actual_result},
                         sort_keys=True), flush=True)
    print(json.dumps({'schema': 'carr-maintenance-host-proof/1',
                      'package_files': len(before['package']),
                      'host_sha256': sha256(json.dumps(before, sort_keys=True,
                            separators=(',', ':')).encode('utf-8')).hexdigest(),
                      'source_and_installed_unchanged': True}, sort_keys=True), flush=True)
    if handoff_root is not None:
        from carr_library.security.activation import show_handoff_outcome
        try:
            show_handoff_outcome(complete=True, log=handoff_root / 'host.log', report_saved=report_saved)
        except BaseException as observer_error:
            try:
                print('Activation completed; its outcome dialog could not be displayed: ' +
                      type(observer_error).__name__, file=sys.stderr, flush=True)
            except BaseException:
                pass  # The completed transaction and its actual result remain authoritative.
    return result


if __name__ == '__main__':
    raise SystemExit(main())

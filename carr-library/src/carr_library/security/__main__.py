"""Explicit local verification and foreground managed maintenance commands.

The maintenance entrypoint requires an independently trusted, installed host
outside the program being replaced. It never loads helpers from target B.
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import asdict
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

from ..installation_lease import installed_entrypoint
from ._files import TrustError, directory, file_info, read_bytes
from .controller import TrustController
from .entitlements import PublicKey, TrustPolicy, verify_envelope
from .updates import LocalRepositoryClient, UpdatePolicy


_HOST_HELPERS = {
    'maintenance.py': 'packaging/windows_installer/maintenance.py',
    'bundle_verifier.py': 'packaging/install_windows.py',
    'installation_lease.py': 'src/carr_library/installation_lease.py',
    'managed_installation.py': 'src/carr_library/managed_installation.py',
    'windows_job.py': 'src/carr_library/audio/windows_job.py',
    'cleanup.py': 'src/carr_library/audio/cleanup.py',
    'capture_types.py': 'src/carr_library/audio/capture_types.py',
}


def _host_maintenance(program, data, work):
    """Read only the seven fixed helpers shipped in this trusted host wheel."""
    prefix = directory(sys.prefix)
    if sys.flags.isolated != 1 or not sys.dont_write_bytecode:
        raise TrustError('Run the external maintenance host with python -I -B -X utf8.')
    if sys.pycache_prefix is not None:
        raise TrustError('The fixed maintenance host cannot use an external Python bytecode cache.')
    code = Path(__file__).absolute()
    executable = Path(sys.executable).absolute()
    if not code.is_relative_to(prefix) or not executable.is_relative_to(prefix):
        raise TrustError('Managed maintenance requires the installed external host wheel.')
    file_info(code)
    file_info(executable)
    for selected in (program, data, work):
        if selected.is_relative_to(prefix) or prefix.is_relative_to(selected):
            raise TrustError('Keep the trusted maintenance environment separate from program, data and recovery.')
    root = directory(prefix / 'share' / 'resonance-maintenance')
    expected = set(_HOST_HELPERS.values())
    allowed_directories = {str(parent).replace(os.sep, '/')
                          for name in expected for parent in Path(name).parents if str(parent) != '.'}
    found, pending, entries = set(), [root], 0
    while pending:
        parent = pending.pop()
        for path in parent.iterdir():
            entries += 1
            if entries > 64:
                raise TrustError('The fixed maintenance helper inventory is too large.')
            relative = path.relative_to(root).as_posix()
            if path.is_dir():
                directory(path)
                if relative not in allowed_directories:
                    raise TrustError('Unexpected directory in the trusted maintenance helper inventory.')
                pending.append(path)
            else:
                file_info(path)
                if relative not in expected:
                    raise TrustError('Unexpected file in the trusted maintenance helper inventory.')
                found.add(relative)
    if found != expected:
        raise TrustError('The trusted maintenance helper inventory is incomplete.')
    distribution = importlib.metadata.distribution('universal-research-library')
    records = distribution.files
    if records is None or len(records) > 10000:
        raise TrustError('The installed host wheel has no bounded file provenance.')
    selected_records, code_records = {}, []
    for item in records:
        location = Path(os.path.abspath(str(distribution.locate_file(item))))
        if location == code:
            code_records.append(item)
        if location.is_relative_to(root):
            relative = location.relative_to(root).as_posix()
            if relative not in expected or relative in selected_records:
                raise TrustError('The host wheel declares an unexpected or duplicate maintenance helper.')
            selected_records[relative] = item
    if set(selected_records) != expected:
        raise TrustError('The installed host wheel does not declare all seven maintenance helpers.')
    if len(code_records) != 1:
        raise TrustError('The maintenance command is not from the selected installed host wheel.')
    command = read_bytes(code, 2 * 1024**2)
    command_record = code_records[0]
    if (command_record.hash is None or command_record.hash.mode != 'sha256'
            or command_record.size != len(command)
            or command_record.hash.value != base64.urlsafe_b64encode(sha256(command).digest()).rstrip(b'=').decode('ascii')):
        raise TrustError('The maintenance command differs from its installed host wheel record.')
    raw, hashes = {}, {}
    for name, relative in _HOST_HELPERS.items():
        item = selected_records[relative]
        value = read_bytes(root / relative, 2 * 1024**2)
        digest = sha256(value).digest()
        if (item.hash is None or item.hash.mode != 'sha256' or item.size != len(value)
                or item.hash.value != base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')):
            raise TrustError('A trusted host maintenance helper differs from its installed wheel record.')
        raw[relative], hashes[name] = value, digest.hex()
    path = root / _HOST_HELPERS['maintenance.py']
    spec = importlib.util.spec_from_file_location('_resonance_fixed_external_maintenance', path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw[_HOST_HELPERS['maintenance.py']], str(path), 'exec'), module.__dict__)
    return module, {'schema': 'carr-installed-maintenance-host/1',
                    'package_version': distribution.version, 'files': hashes,
                    'scope': 'Fixed helper bytes from the independently trusted external host wheel; no target code import.'}


def _managed_host(args, policy):
    if os.name != 'nt':
        raise TrustError('Standard managed maintenance requires Windows.')
    from ..application import LibraryApp
    from ..operations import ResourceBroker
    from .anchors import WindowsVaultAnchor
    from .managed_installation import ManagedUpdateTransaction, WindowsManagedSetupAdapter
    program, data = directory(args.program_root), directory(args.data_root)
    work = Path(args.work).absolute()
    for first, second in ((program, data), (program, work), (data, work)):
        if first.is_relative_to(second) or second.is_relative_to(first):
            raise TrustError('Program, research data and recovery must be separate directories.')
    file_info(data / 'library.sqlite')
    directory(data / 'originals')
    maintenance, proof = _host_maintenance(program, data, work)
    work = directory(work, create=True)
    active = WindowsVaultAnchor(args.active_reference, args.active_binding,
                                product=policy.product, profile_id=args.active_profile)
    pending = WindowsVaultAnchor(args.pending_reference, args.pending_binding,
                                 product=policy.product, profile_id=args.pending_profile)
    # Missing credentials refuse; this command never creates or resets authority.
    active.load()
    pending.load()
    app = LibraryApp(data, require_current_schema=True)
    broker = ResourceBroker.for_app(app.root)
    transaction = ManagedUpdateTransaction(app, program, work, policy, active,
        WindowsManagedSetupAdapter(maintenance), pending_anchor=pending, idle_lease=broker.idle)
    return transaction, proof


def _update_arguments(action):
    action.add_argument('--bootstrap', type=Path, required=True)
    action.add_argument('--bootstrap-sha256', required=True,
                        help='Digest obtained independently from the chosen repository.')
    action.add_argument('--product', required=True)
    action.add_argument('--channel', required=True)
    action.add_argument('--current-build', type=int, required=True)


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description='Local signed verification and explicit external managed maintenance.')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('status', help='Show the default private perpetual status.')
    entitlement = commands.add_parser('verify-permission', help='Verify a signed file without installing a grant.')
    entitlement.add_argument('file', type=Path)
    entitlement.add_argument('--public-key-hex', required=True)
    entitlement.add_argument('--product', required=True)
    entitlement.add_argument('--subject', required=True)
    entitlement.add_argument('--device')
    entitlement.add_argument('--policy-version', action='append', required=True)
    entitlement.add_argument('--feature', action='append', default=[])
    for name in ('check-update', 'download-update', 'apply-managed-update', 'recover-managed-update'):
        action = commands.add_parser(name)
        _update_arguments(action)
        if name != 'recover-managed-update':
            action.add_argument('--repository', type=Path, required=True)
            action.add_argument('--cache', type=Path, required=True)
            action.add_argument('--target', required=True)
        if name in ('download-update', 'apply-managed-update'):
            action.add_argument('--reviewed-sha256', required=True)
        if name in ('apply-managed-update', 'recover-managed-update'):
            action.add_argument('--program-root', type=Path, required=True)
            action.add_argument('--data-root', type=Path, required=True)
            action.add_argument('--work', type=Path, required=True)
            for kind in ('active', 'pending'):
                action.add_argument('--' + kind + '-reference', required=True)
                action.add_argument('--' + kind + '-binding', required=True)
                action.add_argument('--' + kind + '-profile', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'status':
            print(TrustController().status_text())
            return 0
        if args.command == 'verify-permission':
            policy = TrustPolicy(args.product, args.subject, args.device,
                (PublicKey(bytes.fromhex(args.public_key_hex)),),
                frozenset(args.policy_version), frozenset(args.feature))
            result = verify_envelope(read_bytes(args.file), policy, now=int(time.time()))
            print(json.dumps({'verified': True, 'imported': False, 'product': result.product,
                              'profile': result.profile, 'sequence': result.sequence,
                              'features': sorted(result.features), 'expires_at': result.expires_at}, sort_keys=True))
            return 0
        policy = UpdatePolicy(args.product, args.channel, read_bytes(args.bootstrap, 512000),
                              args.bootstrap_sha256, args.current_build)
        if args.command == 'recover-managed-update':
            transaction, host = _managed_host(args, policy)
            result = {'status': transaction.recover(), 'layout': 'standard-setup',
                      'data_retargeted': False, 'host': host}
        else:
            client = LocalRepositoryClient(args.cache, policy)
            if args.command == 'check-update':
                result = asdict(client.check(args.repository, args.target))
            else:
                package = client.download(args.repository, args.target,
                                          reviewed_sha256=args.reviewed_sha256)
                if args.command == 'apply-managed-update':
                    transaction, host = _managed_host(args, policy)
                    result = dict(transaction.apply(package), host=host)
                else:
                    result = {'release': asdict(package.release), 'package': str(package.path), 'activated': False}
        # ASCII-safe JSON keeps exact Unicode paths readable through legacy Windows pipes.
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return 0
    except KeyboardInterrupt:
        print('Operation interrupted. Retained download or maintenance state remains available for reviewed recovery.',
              file=sys.stderr)
        return 130
    except Exception:
        if args.command in ('apply-managed-update', 'recover-managed-update'):
            print('Managed maintenance did not complete. Keep the program and recovery directories. Close running jobs and run recover-managed-update from the same trusted external host with its original reviewed inputs.',
                  file=sys.stderr)
        else:
            # Repository/provider diagnostics can include private paths or headers.
            print('Verification failed. Check the independently trusted key/root, product, device, channel, validity, current build and input files.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

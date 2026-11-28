"""Explicit offline verification and owner-configured external managed updates.

No network, issuer, signing, authority provisioning or implicit restart commands.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

from ..installation_lease import installed_entrypoint
from ._files import TrustError, read_bytes
from .controller import TrustController
from .entitlements import PublicKey, TrustPolicy, verify_envelope
from .updates import LocalRepositoryClient, UpdatePolicy


def _managed_library(data, policy):
    """Open only an existing library at the admitted schema, without migration."""
    from contextlib import closing
    import sqlite3
    from .. import installation_lease as leases
    from ..application import CURRENT_SCHEMA_VERSION, LibraryApp
    data = Path(data).absolute()
    leases.plain(data, directory=True)
    leases.plain(data / 'originals', directory=True)
    database = data / 'library.sqlite'
    leases.plain(database)
    if policy.data_schema != CURRENT_SCHEMA_VERSION:
        raise TrustError('The update host does not support this library schema.')
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=5)) as connection:
        if connection.execute('PRAGMA user_version').fetchone()[0] != policy.data_schema:
            raise TrustError('Managed activation requires the existing supported library schema; migration needs a separately reviewed backup procedure.')
    return LibraryApp(data)


def _managed_command(args, maintenance):
    """Use only the current external host's fixed trusted maintenance module."""
    import os
    from types import ModuleType
    from .. import installation_lease as leases
    from ..assistant.credentials import WindowsCredentialVault
    from .anchors import WindowsVaultAnchor
    from .handoff import _external_runtime
    from .managed_handoff import ManagedUpdateHandoff
    from .managed_wrappers import WindowsManagedWrappers

    if (os.name != 'nt' or type(maintenance) is not ModuleType
            or not sys.flags.isolated):
        raise TrustError('Managed updates require the configured isolated external Windows helper.')
    root, work, data = (value.absolute() for value in (args.program_root, args.work, args.data))
    for path in (root, work, data):
        if '..' in path.parts or str(path).startswith(('//', '\\\\')):
            raise TrustError('Managed update paths must be plain local absolute locations.')
    for left, right in ((root, work), (root, data), (work, data)):
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise TrustError('Program, update workspace and library must be separate.')
    leases.plain(root, directory=True)
    leases.plain(work, directory=True, missing=True)
    leases.plain(data, directory=True)
    leases.plain(data / 'library.sqlite')
    _external_runtime(root, work, data, maintenance.verifier.verify)
    # Validate every current helper origin before opening a data store or
    # creating a download/work directory. Incoming B never supplies these.
    for value in (Path(__file__), Path(maintenance.__file__), maintenance.verify_source,
                  maintenance.lease_source, maintenance.process_source):
        path = Path(value).absolute()
        leases.plain(path)
        if any(place.is_relative_to(target) for place in (path, path.resolve(strict=True))
               for target in (root, work, data)):
            raise TrustError('The trusted update host must remain outside program, work and library directories.')
    policy = UpdatePolicy(args.product, args.channel, read_bytes(args.bootstrap, 512000),
                          args.bootstrap_sha256, args.current_build)
    vault = WindowsCredentialVault()
    active = WindowsVaultAnchor(args.active_reference, args.active_binding, product=args.product,
                                profile_id=args.profile_id, vault=vault)
    pending = WindowsVaultAnchor(args.pending_reference, args.pending_binding, product=args.product,
                                 profile_id=args.profile_id, vault=vault)
    if active.reference == pending.reference or active.binding == pending.binding:
        raise TrustError('Active build and pending transaction require separate protected identities.')
    if active.load().sequence <= 0:
        raise TrustError('The installed managed build must be provisioned independently.')
    pending.load()  # Never create/reset missing protected state in the updater.
    # Validate and authenticate apply inputs before opening the library facade.
    admission = None
    if args.command == 'apply-managed-update':
        from .managed_setup import (
            admit_managed_update, authenticate_installed_package, review_managed_package,
        )
        cache = args.cache.absolute()
        if '..' in cache.parts or str(cache).startswith(('//', '\\\\')):
            raise TrustError('The signed repository cache must be a plain local path.')
        for target in (root, work, data):
            if cache.is_relative_to(target) or target.is_relative_to(cache):
                raise TrustError('The signed repository cache must remain outside managed update roots.')
        installed = authenticate_installed_package(args.installed_package.absolute(), policy, active)
        client = LocalRepositoryClient(cache, policy)
        package = client.download(args.repository, args.target, reviewed_sha256=args.reviewed_sha256)
        incoming = review_managed_package(package, policy)
        admission = admit_managed_update(installed, incoming, policy, active,
                                         reviewed_sha256=args.reviewed_sha256)
    wrappers = WindowsManagedWrappers(maintenance)
    app = _managed_library(data, policy)
    handoff = ManagedUpdateHandoff(app, root, work, policy, active, pending, wrappers,
                                   timeout=args.timeout)
    if args.command == 'recover-managed-update':
        result = {'status': handoff.recover(), 'profile': 'managed-inno', 'restart': 'not-requested'}
    else:
        result = handoff.apply(admission)
    if args.restart and result['status'] == 'complete':
        try:
            restart = handoff.restart()
        except Exception:
            # Committed update success must survive a separate restart failure.
            result = dict(result, restart='unconfirmed',
                          restart_message='Update committed; restart was not confirmed. Start the application explicitly or use recovery.')
        else:
            result = dict(result, restart='requested', restart_result=restart)
    return result


@installed_entrypoint
def main(argv=None, *, maintenance=None):
    parser = argparse.ArgumentParser(description='Private status and independently trusted offline verification.')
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
    managed_commands = ('apply-managed-update', 'recover-managed-update')
    for name in ('check-update', 'download-update', *managed_commands):
        action = commands.add_parser(name)
        if name != 'recover-managed-update':
            action.add_argument('--repository', type=Path, required=True)
        action.add_argument('--bootstrap', type=Path, required=True)
        action.add_argument('--bootstrap-sha256', required=True, help='Digest obtained independently from the chosen repository.')
        action.add_argument('--product', required=True)
        action.add_argument('--channel', required=True)
        action.add_argument('--current-build', type=int, required=True)
        if name != 'recover-managed-update':
            action.add_argument('--cache', type=Path, required=True)
            action.add_argument('--target', required=True)
        if name in ('download-update', 'apply-managed-update'):
            action.add_argument('--reviewed-sha256', required=True)
        if name in managed_commands:
            action.add_argument('--program-root', type=Path, required=True)
            action.add_argument('--work', type=Path, required=True)
            action.add_argument('--data', type=Path, required=True)
            action.add_argument('--profile-id', required=True)
            action.add_argument('--active-reference', required=True)
            action.add_argument('--active-binding', required=True)
            action.add_argument('--pending-reference', required=True)
            action.add_argument('--pending-binding', required=True)
            action.add_argument('--timeout', type=int, default=900)
            action.add_argument('--restart', action='store_true',
                                help='Explicitly request restart only after a confirmed completed update.')
            if name == 'apply-managed-update':
                action.add_argument('--installed-package', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command in managed_commands:
            if maintenance is None:
                raise TrustError('Use the independently configured external managed update helper.')
            result = _managed_command(args, maintenance)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            return 3 if result.get('restart') == 'unconfirmed' else 0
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
        client = LocalRepositoryClient(args.cache, policy)
        if args.command == 'check-update':
            result = asdict(client.check(args.repository, args.target))
        else:
            package = client.download(args.repository, args.target, reviewed_sha256=args.reviewed_sha256)
            result = {'release': asdict(package.release), 'package': str(package.path), 'activated': False}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception:
        # Repository/provider diagnostics can include private paths or headers.
        if args.command in managed_commands:
            print('Managed update or recovery did not confirm completion. Use the configured external helper, '
                  'close other application instances, and preserve the retained versions, backup and update workspace for recovery.',
                  file=sys.stderr)
        else:
            print('Verification failed. Check the independently trusted key/root, product, device, channel, validity, current build and input files.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

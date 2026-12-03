"""Explicit local verification tools. No network, issuer or signing commands."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

from ..installation_lease import installed_entrypoint
from ._files import read_bytes
from .controller import TrustController
from .entitlements import PublicKey, TrustPolicy, verify_envelope
from .updates import LocalRepositoryClient, UpdatePolicy


@installed_entrypoint
def main(argv=None):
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
    for name in ('check-update', 'download-update', 'apply-update', 'recover-update'):
        action = commands.add_parser(name)
        if name != 'recover-update':
            action.add_argument('--repository', type=Path, required=True)
        action.add_argument('--bootstrap', type=Path, required=True)
        action.add_argument('--bootstrap-sha256', required=True, help='Digest obtained independently from the chosen repository.')
        action.add_argument('--product', required=True)
        action.add_argument('--channel', required=True)
        action.add_argument('--current-build', type=int, required=True)
        action.add_argument('--cache', type=Path, required=True)
        if name != 'recover-update':
            action.add_argument('--target', required=True)
        if name in ('download-update', 'apply-update'):
            action.add_argument('--reviewed-sha256', required=True)
        if name in ('apply-update', 'recover-update'):
            action.add_argument('--program', type=Path, required=True,
                                help='Existing owner-local program folder, outside this external maintenance host.')
            action.add_argument('--data-dir', type=Path, required=True, help='Existing research data folder.')
            action.add_argument('--work', type=Path, required=True, help='Stable recovery folder on the program filesystem.')
            action.add_argument('--profile-id', required=True)
            action.add_argument('--anchor-reference', required=True, help='Existing owner-provisioned protected update reference.')
            action.add_argument('--anchor-binding', required=True)
            action.add_argument('--trusted-installer', type=Path, required=True,
                                help='Reviewed host install_windows.py; never a proposed update helper.')
            action.add_argument('--trusted-installer-sha256', required=True,
                                help='Installer-verifier digest obtained independently from the update repository.')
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
        client = LocalRepositoryClient(args.cache, policy)
        if args.command == 'check-update':
            result = asdict(client.check(args.repository, args.target))
        elif args.command in ('apply-update', 'recover-update'):
            from ..application import open_existing_library
            from .anchors import WindowsVaultAnchor
            from .owner_local_updates import owner_local_transaction, trusted_installer_verifier
            anchor = WindowsVaultAnchor(args.anchor_reference, args.anchor_binding,
                                        product=args.product, profile_id=args.profile_id)
            # Missing protected state is an owner-recovery condition. Never
            # provision an anchor from repository metadata or current files.
            anchor.load()
            verify_bundle = trusted_installer_verifier(args.trusted_installer, args.trusted_installer_sha256)
            transaction = owner_local_transaction(open_existing_library(args.data_dir), args.program,
                args.work, policy, anchor, verify_bundle)
            if args.command == 'recover-update':
                result = {'status': transaction.recover()}
            else:
                release = client.check(args.repository, args.target)
                package = client.download(args.repository, args.target,
                    reviewed_sha256=args.reviewed_sha256, reviewed_release=release)
                result = transaction.apply(package)
        else:
            package = client.download(args.repository, args.target, reviewed_sha256=args.reviewed_sha256)
            result = {'release': asdict(package.release), 'package': str(package.path), 'activated': False}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception:
        # Repository/provider diagnostics can include private paths or headers.
        print('Verification or maintenance failed. Check the independently trusted key/root, product, device, channel, validity, current build and input files. For installation, close Resonance and use the reviewed external host, existing protected anchor and original recovery workspace.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

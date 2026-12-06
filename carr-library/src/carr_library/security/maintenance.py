"""Explicit external maintenance for the current standard installation owner.

The operator runs this from a separately reviewed host outside the installation,
data and recovery directories. It does not add an in-application installer,
provision a protected anchor, or turn a downloaded pathname into authority.
"""
from contextlib import contextmanager
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import time

from ..application import open_existing_library
from ..ingest.writer_guard import _maintenance_writer
from ..operations import ResourceBroker
from ._files import TrustError, directory, read_bytes
from .anchors import WindowsVaultAnchor
from .managed_installation import ManagedUpdateTransaction, WindowsManagedSetupAdapter
from .updates import LocalRepositoryClient, UpdatePolicy, _cancel, relative_path
from ..managed_installation import digest


def _separate(*paths):
    for index, first in enumerate(paths):
        for second in paths[index + 1:]:
            if first.is_relative_to(second) or second.is_relative_to(first):
                raise TrustError('Program, research, recovery and transfer-cache directories must be separate.')


@contextmanager
def _idle_library(app, cancelled):
    """Hold actual current admission and writer owners through the transaction.

    The same-thread snapshot calls inside full backup borrow these exact live
    native owners. Other threads and processes still have to acquire them.
    """
    _cancel(cancelled)
    broker = ResourceBroker.for_app(app.root, cancelled=cancelled)
    with broker._maintenance_gate(time.monotonic() + 5, cancelled):
        if broker._active(cancelled=cancelled):
            raise TrustError('Finish current library operations before managed maintenance.')
        with _maintenance_writer(app.root):
            _cancel(cancelled)
            yield


def run_maintenance(action, *, program, data, recovery, repository, bootstrap,
                    bootstrap_sha256, product, channel, current_build, cache, target,
                    anchor_profile, anchor_reference, maintenance,
                    package_sha256=None, data_migration=None,
                    cancelled=lambda: False):
    """Apply or recover using only the existing signed client and setup owner.

    The maintenance module is selected from the fixed adjacent external host,
    never from the proposed package or the installed app being changed.
    Explicit local trust arguments never select a constructor or callback.
    """
    if action not in ('apply', 'recover'):
        raise TrustError('Choose the explicit apply or recover maintenance operation.')
    if not callable(cancelled):
        raise TypeError('Maintenance cancellation must be callable.')
    from .academic_migration import NAME as ACADEMIC_MIGRATION
    if data_migration is not None and (
            type(data_migration) is not str or data_migration != ACADEMIC_MIGRATION):
        raise TrustError('Choose the explicit supported V5-to-V6 data migration.')
    expected_bootstrap = digest(bootstrap_sha256)
    if action == 'apply':
        reviewed_package = digest(package_sha256)
    elif package_sha256 is not None:
        raise TrustError('Recovery uses its existing journal, not a new package approval.')
    _cancel(cancelled)
    program, data = directory(program), directory(data)
    recovery = Path(recovery).absolute()
    directory(recovery.parent)
    if os.path.lexists(recovery):
        directory(recovery)
    _separate(program, data, recovery)
    # Local trust inputs are explicit command arguments, not an activation
    # configuration store or a remote repository implementation.
    repository, cache = Path(repository).absolute(), Path(cache).absolute()
    for selected in (repository, cache):
        directory(selected.parent)
        if os.path.lexists(selected):
            directory(selected)
    if action == 'apply':
        directory(repository)
    _separate(program, data, recovery, repository, cache)
    bootstrap = Path(bootstrap).absolute()
    if any(bootstrap.is_relative_to(owner) for owner in (program, data, recovery)):
        raise TrustError('Keep the reviewed publisher root outside program, research and recovery.')
    policy = UpdatePolicy(product, channel, read_bytes(bootstrap, 512000),
                          expected_bootstrap, current_build)
    relative_path(target)
    _cancel(cancelled)
    # Missing protected state is a refusal. This entry never calls vault.put
    # except through the existing transaction's guarded compare-and-set.
    anchor = WindowsVaultAnchor(anchor_reference, sha256(str(program).encode('utf-8')).hexdigest(),
                                product=policy.product, profile_id=anchor_profile)
    anchor.load()
    if action == 'apply':
        # Verify the signed target and reviewed digest before any library
        # binding or writable transaction owner can be admitted.
        client = LocalRepositoryClient(cache, policy)
        package = client.download(repository, target, reviewed_sha256=reviewed_package,
                                  cancelled=cancelled)
        _cancel(cancelled)
    app = open_existing_library(data, cancelled=cancelled,
        **({'_maintenance_schema': 5} if data_migration is not None else {}))
    adapter = WindowsManagedSetupAdapter(maintenance)
    transaction = ManagedUpdateTransaction(app, program, recovery, policy, anchor, adapter,
        idle_lease=lambda: _idle_library(app, cancelled), data_migration=data_migration)
    if action == 'recover':
        _cancel(cancelled)
        status = transaction.recover()
        result = {'status': status, 'operation': 'recover', 'layout': 'standard-setup',
                  'bootstrap_sha256': expected_bootstrap, 'source_kind': 'local',
                  'target': target, 'data_retargeted': False}
        if data_migration is not None:
            result['data_migration'] = data_migration
        return result
    result = transaction.apply(package, cancelled=cancelled)
    if data_migration is not None:
        result = dict(result, data_migration=data_migration)
    return dict(result, operation='apply', bootstrap_sha256=expected_bootstrap,
                source_kind='local', target=target,
                reviewed_package_sha256=reviewed_package)


class _PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'Invalid maintenance arguments. Use --help for the supported options.\n')


def argument_parser():
    parser = _PrivateArgumentParser(prog='managed_update', description=__doc__)
    parser.add_argument('action', choices=('apply', 'recover'))
    parser.add_argument('--program', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--recovery', required=True)
    parser.add_argument('--repository', required=True, help='Explicit local signed repository.')
    parser.add_argument('--bootstrap', required=True)
    parser.add_argument('--bootstrap-sha256', required=True,
                        help='Independently reviewed publisher root SHA256.')
    parser.add_argument('--product', required=True)
    parser.add_argument('--channel', required=True)
    parser.add_argument('--current-build', required=True, type=int)
    parser.add_argument('--cache', required=True)
    parser.add_argument('--target', required=True)
    parser.add_argument('--anchor-profile', required=True)
    parser.add_argument('--anchor-reference', required=True)
    parser.add_argument('--package-sha256')
    # Only the explicit external operator entry admits this fixed transition.
    parser.add_argument('--data-migration', choices=('v5-to-v6-academic-edition',),
                        default=argparse.SUPPRESS)
    return parser


def main(argv=None, *, maintenance):
    options = argument_parser().parse_args(argv)
    result = run_maintenance(**vars(options), maintenance=maintenance)
    print(json.dumps({'schema': 'carr-managed-maintenance/1', **result},
                     ensure_ascii=False, sort_keys=True, allow_nan=False), flush=True)
    return 0

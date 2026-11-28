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
from ._files import TrustError, directory
from .anchors import WindowsVaultAnchor
from .managed_installation import ManagedUpdateTransaction, WindowsManagedSetupAdapter
from .update_configuration import read_configuration
from .updates import _cancel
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
        if broker._active():
            raise TrustError('Finish current library operations before managed maintenance.')
        with _maintenance_writer(app.root):
            _cancel(cancelled)
            yield


def run_maintenance(action, *, program, data, recovery, configuration,
                    configuration_sha256, anchor_profile, anchor_reference,
                    maintenance, package_sha256=None, data_migration=None,
                    cancelled=lambda: False):
    """Apply or recover using only the existing signed client and setup owner.

    The maintenance module is selected from the fixed adjacent external host,
    never from the proposed package or the installed app being changed.
    No constructor or callback supplied by a configuration file is executed.
    """
    if action not in ('apply', 'recover'):
        raise TrustError('Choose the explicit apply or recover maintenance operation.')
    if not callable(cancelled):
        raise TypeError('Maintenance cancellation must be callable.')
    from .descriptor_migration import NAME as DESCRIPTOR_MIGRATION
    if data_migration is not None and data_migration != DESCRIPTOR_MIGRATION:
        raise TrustError('Choose the explicit supported V5-to-V6 data migration.')
    expected_configuration = digest(configuration_sha256)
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
    configuration = Path(configuration).absolute()
    if any(configuration.is_relative_to(owner) for owner in (program, data, recovery)):
        raise TrustError('Keep the reviewed update configuration outside program, research and recovery.')
    selected = read_configuration(configuration)
    if selected.source_sha256 != expected_configuration:
        raise TrustError('The update configuration differs from its explicitly reviewed digest.')
    _separate(program, data, recovery, selected.cache)
    if isinstance(selected.repository, Path):
        for owner in (program, data, recovery):
            if selected.repository.is_relative_to(owner) or owner.is_relative_to(selected.repository):
                raise TrustError('The signed repository must remain outside program, research and recovery.')
    _cancel(cancelled)
    # Missing protected state is a refusal. This entry never calls vault.put
    # except through the existing transaction's guarded compare-and-set.
    anchor = WindowsVaultAnchor(anchor_reference, sha256(str(program).encode('utf-8')).hexdigest(),
                                product=selected.policy.product, profile_id=anchor_profile)
    anchor.load()
    app = open_existing_library(data, cancelled=cancelled,
        **({'_maintenance_schema': 5} if data_migration is not None else {}))
    adapter = WindowsManagedSetupAdapter(maintenance)
    transaction = ManagedUpdateTransaction(app, program, recovery, selected.policy, anchor, adapter,
        idle_lease=lambda: _idle_library(app, cancelled), data_migration=data_migration)
    try:
        if action == 'recover':
            _cancel(cancelled)
            status = transaction.recover()
            result = {'status': status, 'operation': 'recover', 'layout': 'standard-setup',
                      'configuration_sha256': expected_configuration, 'data_retargeted': False}
            if data_migration is not None:
                result['data_migration'] = data_migration
            return result
        controller = selected.controller()
        # A new TUF verification issues the actual receipt in this process.
        # The independently reviewed digest is checked again by download().
        package = controller.updates.download(selected.repository, selected.target,
                                              reviewed_sha256=reviewed_package,
                                              cancelled=cancelled)
        _cancel(cancelled)
        result = transaction.apply(package, cancelled=cancelled)
        if data_migration is not None:
            result = dict(result, data_migration=data_migration)
        return dict(result, operation='apply', configuration_sha256=expected_configuration,
                    reviewed_package_sha256=reviewed_package)
    finally:
        close_search = getattr(app, 'close_search', None)
        if close_search is not None and close_search() is not True:
            raise TrustError('The external host has not released its library reader.')


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'recover'))
    parser.add_argument('--program', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--recovery', required=True)
    parser.add_argument('--configuration', required=True)
    parser.add_argument('--configuration-sha256', required=True)
    parser.add_argument('--anchor-profile', required=True)
    parser.add_argument('--anchor-reference', required=True)
    parser.add_argument('--package-sha256')
    # Normal installed-GUI handoff binds an exact argument set. This selector
    # belongs only to an explicitly reviewed external-host migration.
    parser.add_argument('--data-migration', choices=('v5-to-v6-page-descriptor',),
                        default=argparse.SUPPRESS)
    return parser


def main(argv=None, *, maintenance):
    options = argument_parser().parse_args(argv)
    result = run_maintenance(**vars(options), maintenance=maintenance)
    print(json.dumps({'schema': 'carr-managed-maintenance/1', **result},
                     ensure_ascii=False, sort_keys=True, allow_nan=False), flush=True)
    return 0

"""Explicit schema5 bridge maintenance from its exact external operator host.

The wrapper binds this installed package and the fixed setup helpers to the
same committed bridge wheel. Publisher plan and application admission still
come from fresh TUF metadata; a local review digest never replaces that chain.
Recovery reads its existing paired journal and never constructs LibraryApp.
"""
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import time

from ..managed_installation import digest
from ..operations import ResourceBroker
from ._files import TrustError, directory, read_bytes
from .anchors import WindowsVaultAnchor
from .managed_installation import WindowsManagedSetupAdapter
from .schema_transition import LocalSchemaTransitionReviewer
from .schema_transition_managed import ManagedSchemaTransition, WindowsStagedHealthRunner
from .schema_transition_records import _separate
from .updates import UpdatePolicy, _cancel, relative_path


@contextmanager
def _idle_library(root, cancelled):
    """Retain the actual admission gate; backup borrows this exact owner."""
    _cancel(cancelled)
    broker = ResourceBroker.for_app(root, cancelled=cancelled)
    with broker._maintenance_gate(time.monotonic() + 5, cancelled):
        if broker._active():
            raise TrustError('Finish current library operations before schema maintenance.')
        _cancel(cancelled)
        yield


def _future_directory(value):
    selected = Path(value).absolute()
    directory(selected.parent)
    if os.path.lexists(selected):
        return directory(selected)
    return selected


def _reviewed_bridge(adapter, program, source_commit):
    marker = adapter.verify_current(program)
    bundle = adapter.maintenance.bundle(program / 'app', marker['bundle_sha256'],
                                         allow_installed=True)
    if bundle['source_commit'] != source_commit:
        raise TrustError('Install the exact genuine schema5 bridge before this transition.')


def run_transition(action, *, program, data, recovery, cache, bootstrap,
                   bootstrap_sha256, product, channel, current_build,
                   bridge_source_commit, anchor_profile, anchor_reference,
                   maintenance, repository=None, plan_target=None,
                   plan_sha256=None, package_sha256=None, library_sha256=None,
                   capacity_profile=None, health_timeout=300, cancelled=lambda: False):
    """Review, apply the explicit review, or recover one fixed paired attempt.

    This is the service behind the source-bound external wrapper. The fixed
    maintenance module is supplied by that wrapper, never by B or a CLI path.
    Actual leases, TUF refresh and the protected anchor remain in the paired
    coordinator. No missing vault identity is provisioned here.
    """
    if action not in ('review', 'apply', 'recover') or not callable(cancelled):
        raise TrustError('Choose review, apply or recover with callable cancellation.')
    health = WindowsStagedHealthRunner(health_timeout)
    expected_bootstrap = digest(bootstrap_sha256)
    supplied = (plan_sha256, package_sha256, library_sha256)
    if action == 'apply':
        selected_review = tuple(digest(value) for value in supplied)
    elif any(value is not None for value in supplied):
        raise TrustError('Only apply accepts a reviewed plan, package and library digest.')
    if action in ('review', 'apply'):
        if repository is None or plan_target is None:
            raise TrustError('Review and apply require the explicit signed repository and plan.')
        relative_path(plan_target)
    elif repository is not None or plan_target is not None:
        raise TrustError('Recovery uses its existing journal, not a new repository or plan.')
    _cancel(cancelled)
    program, data = directory(program), directory(data)
    recovery, cache = _future_directory(recovery), _future_directory(cache)
    owners = (program, data, recovery, cache)
    _separate(*owners)
    if repository is not None:
        repository = directory(repository)
        _separate(*owners, repository)
    bootstrap = Path(bootstrap).absolute()
    if any(bootstrap.is_relative_to(owner) for owner in owners):
        raise TrustError('Keep the reviewed publisher root outside all mutable transition roots.')
    policy = UpdatePolicy(product, channel, read_bytes(bootstrap, 512000),
                          expected_bootstrap, current_build, data_schema=5)
    reviewer = LocalSchemaTransitionReviewer(cache, policy,
        bridge_source_commit=bridge_source_commit, capacity_profile=capacity_profile)
    anchor = WindowsVaultAnchor(anchor_reference,
        sha256(str(program).encode('utf-8')).hexdigest(),
        product=policy.product, profile_id=anchor_profile)
    anchor.load()
    adapter = WindowsManagedSetupAdapter(maintenance)
    if action == 'recover':
        # No initial library constructor, schema5 observer, repository read or
        # package download: the coordinator decides from protected commit state.
        transaction = ManagedSchemaTransition(data, program, recovery, reviewer, anchor, adapter,
            idle_lease=lambda: _idle_library(data, cancelled), health_runner=health)
        result = transaction.recover()
    else:
        with maintenance.installation_lease(program, exclusive=True):
            _reviewed_bridge(adapter, program, bridge_source_commit)
        reviewed = reviewer.review(repository, plan_target, data, cancelled=cancelled)
        if action == 'review':
            result = asdict(reviewed)
            result['library']['root'] = str(reviewed.library.root)
            result.update(status='review-only', executable_authority=False)
        else:
            actual = (reviewed.plan_sha256, reviewed.application.sha256,
                      reviewed.library.database_sha256)
            if actual != selected_review:
                raise TrustError('The plan, application or library changed; review the transition again.')
            transaction = ManagedSchemaTransition(data, program, recovery, reviewer, anchor, adapter,
                idle_lease=lambda: _idle_library(data, cancelled), health_runner=health)
            result = transaction.apply(repository, reviewed, cancelled=cancelled)
    return dict(result, operation=action, layout='standard-setup',
                bootstrap_sha256=expected_bootstrap, bridge_source_commit=bridge_source_commit,
                capacity_profile=capacity_profile, source_kind='local')


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('review', 'apply', 'recover'))
    for name in ('program', 'data', 'recovery', 'cache', 'bootstrap',
                 'bootstrap-sha256', 'product', 'channel', 'bridge-source-commit',
                 'anchor-profile', 'anchor-reference'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--current-build', required=True, type=int)
    parser.add_argument('--repository', help='Explicit local signed TUF repository for review/apply.')
    parser.add_argument('--plan-target', help='Exact signed transition-plan target for review/apply.')
    parser.add_argument('--plan-sha256')
    parser.add_argument('--package-sha256')
    parser.add_argument('--library-sha256')
    parser.add_argument('--health-timeout', type=int, default=300,
                        help='Bounded installed B staged-health seconds, from 1 to 1800.')
    parser.add_argument('--capacity-profile', choices=('large-source-v1',),
                        help='Explicit recognized large-library policy; omission retains ordinary bounds.')
    return parser


def main(argv=None, *, maintenance):
    arguments = vars(argument_parser().parse_args(argv))
    result = run_transition(**arguments, maintenance=maintenance)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0

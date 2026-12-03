"""Actual TUF, V5 data and paired command flow; setup/vault/child are synthetic.

These cases execute the external command service with the existing filesystem
setup fixture. They do not install a product, qualify Windows or represent a
publisher. The normal paired coordinator, resource gate and writer locks run.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import io
import json
import sqlite3
import sys

import pytest

from carr_library.operations import ResourceBroker, ResourceRequest
from carr_library.security._files import TrustError
from carr_library.security import schema_transition_command as command
from carr_library.security import schema_transition_managed as coordinator
from carr_library.security.schema_transition import LocalSchemaTransitionReviewer
from .test_managed_installation import managed
from .test_schema_transition_managed import paired
from .test_schema_transition_review import tree_bytes


@pytest.fixture
def operation(paired, tmp_path, clock, monkeypatch):
    data = paired
    bootstrap = tmp_path / 'reviewed-bootstrap.json'
    bootstrap.write_bytes(data.repository.bootstrap)
    monkeypatch.setattr(command, 'WindowsVaultAnchor', lambda *args, **kwargs: data.anchor)
    monkeypatch.setattr(command, 'WindowsManagedSetupAdapter', lambda *args, **kwargs: data.adapter)
    real = coordinator.ManagedSchemaTransition
    def transaction(*args, **kwargs):
        health = kwargs.pop('health_runner')
        assert isinstance(health, coordinator.WindowsStagedHealthRunner)
        data.command_health_timeout = health.timeout
        return real(*args, **kwargs, health_runner=data.child, clock=clock)
    monkeypatch.setattr(command, 'ManagedSchemaTransition', transaction)
    data.command = dict(program=data.root, data=data.app.root, recovery=data.transition.work,
        cache=tmp_path / 'command-cache', bootstrap=bootstrap,
        bootstrap_sha256=sha256(data.repository.bootstrap).hexdigest(),
        product='carr-test', channel='stable', current_build=1,
        bridge_source_commit='1' * 40, anchor_profile='synthetic-profile',
        anchor_reference='synthetic-reference', maintenance=data.adapter.maintenance)
    data.selection = dict(repository=data.repository.root, plan_target='transition.json')
    data.approval = dict(plan_sha256=data.review.plan_sha256,
        package_sha256=data.review.application.sha256,
        library_sha256=data.review.library.database_sha256)
    return data


def apply(data, **changes):
    return command.run_transition('apply', **{**data.command, **data.selection,
                                             **data.approval, **changes})


def test_review_returns_exact_non_executable_values_without_writable_library(operation):
    data = operation
    before = tree_bytes(data.app.root)
    result = command.run_transition('review', **data.command, **data.selection)
    assert result['status'] == 'review-only' and result['executable_authority'] is False
    assert result['plan_sha256'] == data.review.plan_sha256
    assert result['application']['sha256'] == data.review.application.sha256
    assert result['library']['database_sha256'] == sha256(data.old_database).hexdigest()
    assert result['library']['root'] == str(data.app.root)
    assert result['source_schema'] == 5 and result['destination_schema'] == 6
    assert result['capacity_profile'] is None
    assert data.adapter.started == data.child.calls == 0
    assert not data.transition.journal.exists()
    assert tree_bytes(data.app.root) == before


@pytest.mark.parametrize('field', ('plan_sha256', 'package_sha256', 'library_sha256'))
def test_apply_rechecks_each_explicit_review_digest_before_any_setup(operation, field):
    data = operation
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError, match='changed; review'):
        apply(data, **{field: '0' * 64})
    assert data.adapter.started == data.child.calls == 0
    assert not data.transition.journal.exists()
    assert tree_bytes(data.app.root) == before


def test_command_runs_actual_paired_transition_with_real_resource_and_writer_owners(operation):
    data = operation
    result = apply(data)
    assert result['status'] == 'complete' and result['schema'] == 6
    assert result['operation'] == 'apply' and result['capacity_profile'] is None
    assert data.child.calls == 1 and data.anchor.load().sequence == 2
    assert ResourceBroker.for_app(data.app.root).snapshot()['leases'] == []
    with closing(sqlite3.connect(data.app.database)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 6
        assert db.execute('SELECT notes, edition FROM academic_reference WHERE id=?',
            (data.reference.id,)).fetchone() == ('Keep this exact private note', '')
    assert data.adapter.maintenance.marker(data.root)['state'] == 'complete'


def test_real_live_reservation_refuses_apply_and_remains_owned(operation):
    data = operation
    broker = ResourceBroker.for_app(data.app.root)
    with broker.reserve(ResourceRequest(), operation_id='busy-source-fixture', timeout=0) as owner:
        with pytest.raises(TrustError, match='Finish current library operations'):
            apply(data)
        owner.checkpoint()
        assert len(broker.snapshot()['leases']) == 1
    assert data.adapter.started == data.child.calls == 0
    assert data.app.database.read_bytes() == data.old_database
    assert not data.transition.journal.exists()


def test_recovery_preserves_postcommit_edits_without_any_v5_library_constructor(
        operation, monkeypatch):
    data = operation
    with monkeypatch.context() as patch:
        def interrupted(*args, **kwargs):
            raise RuntimeError('Synthetic complete-marker interruption after protected commit')
        patch.setattr(data.adapter.maintenance, 'finish_upgrade', interrupted)
        with pytest.raises(RuntimeError, match='after protected commit'):
            apply(data)
    assert data.anchor.load().sequence == 2
    with closing(sqlite3.connect(data.app.database)) as db, db:
        db.execute('UPDATE academic_reference SET edition=?, notes=? WHERE id=?',
                   ('Second postcommit edition', 'New private V6 edit', data.reference.id))
    def forbidden(*args, **kwargs):
        pytest.fail('Recovery must not construct A LibraryApp or review a live V6 catalog.')
    monkeypatch.setattr(coordinator, 'LibraryApp', forbidden)
    monkeypatch.setattr(LocalSchemaTransitionReviewer, 'review', forbidden)
    result = command.run_transition('recover', **data.command)
    assert result['status'] == 'complete' and result['schema'] == 6
    with closing(sqlite3.connect(data.app.database)) as db:
        assert db.execute('SELECT edition, notes FROM academic_reference WHERE id=?',
            (data.reference.id,)).fetchone() == ('Second postcommit edition', 'New private V6 edit')
    assert data.adapter.maintenance.marker(data.root)['state'] == 'complete'


@pytest.mark.parametrize('action', ('review', 'apply'))
def test_wrong_installed_bridge_is_refused_before_plan_or_data_processing(operation, action):
    data = operation
    before = tree_bytes(data.app.root)
    arguments = {**data.command, **data.selection, 'bridge_source_commit': '3' * 40}
    if action == 'apply':
        arguments.update(data.approval)
    with pytest.raises(TrustError, match='exact genuine schema5 bridge'):
        command.run_transition(action, **arguments)
    assert tree_bytes(data.app.root) == before
    assert data.adapter.started == 0


def test_missing_protected_anchor_never_provisions_or_starts_setup(operation, monkeypatch):
    data = operation
    def unavailable():
        raise TrustError('Synthetic missing protected vault entry')
    monkeypatch.setattr(data.anchor, 'load', unavailable)
    with pytest.raises(TrustError, match='missing protected vault'):
        apply(data)
    assert data.adapter.started == 0 and data.app.database.read_bytes() == data.old_database
    assert not data.transition.journal.exists()


@pytest.mark.parametrize('extra', ({'repository': 'unused'}, {'plan_target': 'transition.json'},
                                  {'plan_sha256': '1' * 64}))
def test_recovery_refuses_new_replay_inputs_before_touching_roots(operation, extra):
    data = operation
    before = tree_bytes(data.app.root)
    with pytest.raises(TrustError, match='Recovery uses|Only apply'):
        command.run_transition('recover', **data.command, **extra)
    assert tree_bytes(data.app.root) == before
    assert data.adapter.started == 0


@pytest.mark.parametrize('profile', ('large-source-v2', 'LARGE-SOURCE-V1', True))
def test_unknown_capacity_never_weakens_the_default_command_policy(operation, profile):
    data = operation
    before = tree_bytes(data.app.root)
    with pytest.raises((TrustError, ValueError)):
        command.run_transition('review', **data.command, **data.selection, capacity_profile=profile)
    assert tree_bytes(data.app.root) == before
    assert data.adapter.started == 0


def test_cli_preserves_all_three_review_digests_and_explicit_profile():
    args = ['apply']
    fields = dict(program='P', data='D', recovery='R', cache='C', bootstrap='root.json',
        bootstrap_sha256='a' * 64, product='product', channel='stable', current_build='4',
        bridge_source_commit='b' * 40, anchor_profile='profile', anchor_reference='reference',
        repository='repo', plan_target='plan.json', plan_sha256='c' * 64,
        package_sha256='d' * 64, library_sha256='e' * 64, capacity_profile='large-source-v1')
    for name, value in fields.items():
        args.extend(('--' + name.replace('_', '-'), value))
    parsed = vars(command.argument_parser().parse_args(args))
    assert parsed == dict(fields, action='apply', current_build=4, health_timeout=300)


def test_explicit_bounded_health_timeout_reaches_the_fixed_child_runner(operation):
    data = operation
    assert apply(data, health_timeout=1200)['status'] == 'complete'
    assert data.command_health_timeout == 1200


@pytest.mark.parametrize('seconds', (0, 1801, True, 1.5))
def test_health_timeout_cannot_be_unbounded_or_inferred_from_large_capacity(operation, seconds):
    data = operation
    with pytest.raises(TrustError, match='bounded staged health timeout'):
        apply(data, health_timeout=seconds, capacity_profile='large-source-v1')
    assert data.adapter.started == data.child.calls == 0
    assert data.app.database.read_bytes() == data.old_database


@pytest.mark.parametrize('encoding', ('ascii', 'cp1252'))
@pytest.mark.parametrize('action', ('review', 'apply', 'recover'))
def test_cli_result_preserves_unicode_paths_on_strict_console(
        tmp_path, monkeypatch, encoding, action):
    """Exercise the real parser/printer; the already-completed service is synthetic."""
    root = str(tmp_path / 'Бібліотека — Prameň & AT&T 📖')
    fields = dict(program=root + '/програма', data=root + '/джерела',
        recovery=root + '/відновлення', cache=root + '/кеш',
        bootstrap=root + '/довірений-корінь.json', bootstrap_sha256='a' * 64,
        product='carr-test', channel='stable', current_build='1',
        bridge_source_commit='b' * 40, anchor_profile='synthetic-profile',
        anchor_reference='synthetic-reference')
    optional = dict(repository=None, plan_target=None, plan_sha256=None,
                    package_sha256=None, library_sha256=None)
    if action in ('review', 'apply'):
        fields.update(repository=root + '/видавець', plan_target='transition.json')
    if action == 'apply':
        fields.update(plan_sha256='c' * 64, package_sha256='d' * 64,
                      library_sha256='e' * 64)
    arguments = [action]
    for name, value in fields.items():
        arguments.extend(('--' + name.replace('_', '-'), value))
    maintenance = object()
    expected_arguments = dict(optional, **fields)
    expected_arguments.update(action=action, current_build=1,
                              health_timeout=300, capacity_profile=None,
                              maintenance=maintenance)
    result = dict(operation=action, bridge_source_commit='b' * 40)
    if action == 'review':
        result.update(status='review-only', executable_authority=False,
                      source_schema=5, destination_schema=6,
                      library=dict(root=fields['data'], database_sha256='e' * 64))
    else:
        result.update(status='complete', schema=6, library_root=fields['data'],
                      journal=fields['recovery'] + '/перехід.json',
                      previous=fields['program'] + '/попередня-версія',
                      backup=fields['recovery'] + '/резервна-копія',
                      backup_sha256='f' * 64, data_directory_replaced=False)
    completed = []

    def transition(**received):
        completed.append(received)
        return result

    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding=encoding, errors='strict', newline='\n')
    try:
        with monkeypatch.context() as patch:
            patch.setattr(command, 'run_transition', transition)
            patch.setattr(sys, 'stdout', stream)
            assert command.main(arguments, maintenance=maintenance) == 0
        stream.flush()
        encoded = buffer.getvalue()
    finally:
        stream.close()
    assert completed == [expected_arguments]
    assert encoded.isascii()
    assert encoded.endswith(b'\n') and encoded.count(b'\n') == 1
    assert json.loads(encoded.decode(encoding)) == result

"""Actual provider producers composed with the elected complete-backup merger.

Transport replies are authored fixtures. These tests qualify durable graphs,
immutable review identities and inert restore; they do not claim model quality.
"""
from hashlib import sha256
import json

import pytest

from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import result_names
from carr_library.provider_job_backup import DIRECTORY, state_paths, validate_state_tree
from carr_library.provider_jobs import ProviderJobs, unpack_request
from carr_library.provider_preferences import PREFERENCES_FILE, ProviderPreferences
from carr_library.providers import JobApproval, ProviderError, ProviderGateway, _digest
from carr_library.security._files import json_bytes
from tests.e2e.test_provider_jobs import setup, start


def tree_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


def job_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in state_paths(root)}


def library(s):
    app = LibraryApp(s.root)
    workspace = app.create_workspace('Provider merge source')
    app.add_text(workspace, 'Immutable original', 'Exact source. Український оригінал.')
    return app, workspace


def snapshot(app, path):
    digest = create_backup(app, path)
    verify_backup(path, digest)
    return path, digest


def review(first, second, destination):
    return merge.preview_merge(*first, *second, destination)


def apply(first, second, destination, inspected, choices):
    return merge.merge_backups(*first, *second, destination,
        review_sha256=inspected['review_sha256'], decisions=choices)


def no_dispatch(monkeypatch, s):
    count = len(s.transport.calls)
    attempts = []
    def forbidden(*args, **kwargs):
        attempts.append(True)
        raise AssertionError('Merging or reopening must not dispatch a provider task.')
    monkeypatch.setattr(ProviderGateway, 'perform', forbidden)
    return count, attempts


@pytest.mark.parametrize('side', ['first', 'second'])
def test_complete_atomic_jobs_choice_keeps_losing_graph_and_independent_inert_defaults(
        setup, tmp_path, monkeypatch, side):
    s = setup
    app, workspace = library(s)
    completed, completed_sha = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(completed, approved=True, expected_plan_sha256=completed_sha)
    pending, pending_sha = start(s, (s.step(s.local, 1),), mode='LOCAL_ONLY')
    preferences = ProviderPreferences(s.root)
    preferences.set_default('llm', s.local)
    first_jobs, first_defaults = job_bytes(s.root), preferences.path.read_bytes()
    first = snapshot(app, tmp_path / 'first-backup')

    s.jobs.run(pending, approved=True, expected_plan_sha256=pending_sha)
    queued, queued_sha = start(s, (s.step(s.local, 2),), mode='LOCAL_ONLY')
    preferences.set_default('llm', s.remote, mode='HYBRID')
    second_jobs, second_defaults = job_bytes(s.root), preferences.path.read_bytes()
    second = snapshot(app, tmp_path / 'second-backup')
    before = [tree_bytes(item[0]) for item in (first, second)]
    calls, attempts = no_dispatch(monkeypatch, s)
    destination = tmp_path / 'merged'
    inspected = review(first, second, destination)
    assert not destination.exists() and not inspected['blockers']
    assert {row['label'] for row in inspected['conflicts']} == {DIRECTORY, PREFERENCES_FILE}
    assert next(row for row in inspected['conflicts'] if row['label'] == DIRECTORY)[
        'display_type'] == 'Provider plans and history'
    other = 'second' if side == 'first' else 'first'
    choices = {row['id']: side if row['label'] == DIRECTORY else other
               for row in inspected['conflicts']}
    receipt = apply(first, second, destination, inspected, choices)
    chosen = first_jobs if side == 'first' else second_jobs
    losing = second_jobs if side == 'first' else first_jobs
    expected_defaults = second_defaults if side == 'first' else first_defaults
    result = LibraryApp(destination)
    assert result.search(workspace, 'Exact')[0].quote == app.search(workspace, 'Exact')[0].quote
    assert job_bytes(destination) == chosen
    assert (destination / PREFERENCES_FILE).read_bytes() == expected_defaults
    assert ProviderPreferences(destination).effective() == {
        'mode': 'LOCAL_ONLY', 'defaults': {}, 'restored_inactive': True}
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    assert receipt['verified'] and not receipt['execution_resumed'] and not receipt['credentials_copied']
    validate_state_tree(None, destination)

    archive = destination / history.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    archived = {row['label']: row for row in manifest['entries']
                if row['kind'] == 'component' and row['source'] == other
                and row['label'].startswith(DIRECTORY + '/')}
    assert set(archived) == set(losing)
    for path, raw in losing.items():
        entry = archived[path]
        assert entry['sha256'] == sha256(raw).hexdigest()
        assert (archive / 'files' / entry['sha256']).read_bytes() == raw

    reopened = ProviderJobs(destination)
    assert reopened.history.artifact(completed + '_0') == b'Result for local'
    assert all(not row['original_ledger'] and not row['can_reconcile']
               for row in reopened.history.records())
    for job, digest in ((completed, completed_sha), (pending, pending_sha)):
        with pytest.raises(ProviderError, match='moved or restored'):
            reopened.run(job, approved=True, expected_plan_sha256=digest)
    if side == 'second':
        with pytest.raises(ProviderError, match='moved or restored'):
            reopened.run(queued, approved=True, expected_plan_sha256=queued_sha)
    preserved = snapshot(result, tmp_path / 'merged-backup')
    restored = restore_backup(preserved[0], tmp_path / 'restored', preserved[1])
    assert job_bytes(restored) == chosen
    assert tree_bytes(restored / history.DIRECTORY) == tree_bytes(destination / history.DIRECTORY)
    assert (restored / PREFERENCES_FILE).read_bytes() == expected_defaults
    assert [tree_bytes(item[0]) for item in (first, second)] == before
    assert len(s.transport.calls) == calls == 2 and attempts == []


@pytest.mark.parametrize('change', ['plan', 'context', 'verified-result'])
def test_individually_valid_snapshots_cannot_merge_contradictory_provider_identity(
        setup, tmp_path, monkeypatch, change):
    s = setup
    app, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    first = snapshot(app, tmp_path / 'first-backup')
    plan_path = s.jobs.folder / (job + '.plan.json')
    state_path = s.jobs.folder / (job + '.state.json')
    plan, state = s.jobs.load(job)
    value = json.loads(s.jobs.history.path.read_bytes())
    row, = value['operations']
    if change == 'plan':
        plan['created'] += ' changed immutable review'
        state['plan_sha256'] = _digest(plan)
        plan_path.write_bytes(json_bytes(plan))
        state_path.write_bytes(json_bytes(state))
    elif change == 'context':
        row['context']['created'] += ' changed immutable operation'
        row['context_sha256'] = _digest(row['context'])
        s.jobs.history.path.write_bytes(json_bytes(value))
    else:
        raw_name, result_name = result_names(job + '_0')
        raw = json_bytes({'choices': [{'finish_reason': 'stop', 'message': {
            'role': 'assistant', 'content': 'Contradictory accepted result'}}]})
        artifact = b'Contradictory accepted result'
        (s.jobs.folder / raw_name).write_bytes(raw)
        (s.jobs.folder / result_name).write_bytes(artifact)
        row['receipt'].update(raw_sha256=sha256(raw).hexdigest(), raw_size=len(raw),
            artifact_sha256=sha256(artifact).hexdigest(), artifact_size=len(artifact), reported_usage=None)
        state['completed'][0].update(raw_sha256=row['receipt']['raw_sha256'],
            artifact_sha256=row['receipt']['artifact_sha256'])
        s.jobs.history.path.write_bytes(json_bytes(value))
        state_path.write_bytes(json_bytes(state))
    # Each input independently passes the actual typed backup validator.
    # Their shared immutable identity, not a corrupt file, prevents the union.
    validate_state_tree(None, s.root)
    second = snapshot(app, tmp_path / 'second-backup')
    before = [tree_bytes(item[0]) for item in (first, second)]
    calls, attempts = no_dispatch(monkeypatch, s)
    destination = tmp_path / 'refused'
    inspected = review(first, second, destination)
    blocker, = [row for row in inspected['blockers'] if row['label'] == DIRECTORY]
    assert {'plan': 'immutable definitions', 'context': 'immutable review context',
            'verified-result': 'verified retained results'}[change] in blocker['reason']
    with pytest.raises(ValueError, match='immutable'):
        apply(first, second, destination, inspected,
              {row['id']: 'first' for row in inspected['conflicts']})
    assert not destination.exists()
    assert [tree_bytes(item[0]) for item in (first, second)] == before
    assert len(s.transport.calls) == calls == 1 and attempts == []


@pytest.mark.parametrize('side', ['first', 'second'])
def test_unverified_diagnostic_response_and_verified_completion_remain_explicit_atomic_choice(
        setup, tmp_path, monkeypatch, side):
    s = setup
    app, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    plan, _ = s.jobs.load(job)
    step = plan['steps'][0]
    approval = dict(step['approval'])
    approval['request_hashes'] = tuple(approval['request_hashes'])
    s.jobs.history.prepare(s.local, unpack_request(step['request']), JobApproval(**approval),
        step['operation'], 0, step['output'], plan=job)
    raw_path = s.jobs.folder / result_names(step['operation'])[0]
    raw_path.write_bytes(b'Authored incomplete diagnostic bytes; no accepted receipt.')
    diagnostic = job_bytes(s.root)
    first = snapshot(app, tmp_path / 'diagnostic-backup')
    # The fixture discards only its unaccepted interruption bytes, then uses
    # the production job to make the independently valid completed snapshot.
    raw_path.unlink()
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    complete = job_bytes(s.root)
    second = snapshot(app, tmp_path / 'complete-backup')
    before = [tree_bytes(item[0]) for item in (first, second)]
    calls, attempts = no_dispatch(monkeypatch, s)
    destination = tmp_path / 'merged'
    inspected = review(first, second, destination)
    assert not inspected['blockers']
    conflict, = inspected['conflicts']
    assert conflict['label'] == DIRECTORY
    apply(first, second, destination, inspected, {conflict['id']: side})
    assert job_bytes(destination) == (diagnostic if side == 'first' else complete)
    restored = ProviderJobs(destination)
    if side == 'first':
        with pytest.raises(ProviderError, match='No verified retained output'):
            restored.history.artifact(step['operation'])
    else:
        assert restored.history.artifact(step['operation']) == b'Result for local'
    with pytest.raises(ProviderError, match='moved or restored'):
        restored.run(job, approved=True, expected_plan_sha256=digest)
    assert [tree_bytes(item[0]) for item in (first, second)] == before
    assert len(s.transport.calls) == calls == 1 and attempts == []


def test_identical_provider_graph_has_no_conflict_and_no_execution(setup, tmp_path, monkeypatch):
    s = setup
    app, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    original = job_bytes(s.root)
    source = snapshot(app, tmp_path / 'backup')
    calls, attempts = no_dispatch(monkeypatch, s)
    destination = tmp_path / 'merged'
    inspected = review(source, source, destination)
    assert inspected['conflicts'] == inspected['blockers'] == []
    apply(source, source, destination, inspected, {})
    assert job_bytes(destination) == original
    assert ProviderJobs(destination).history.artifact(job + '_0') == b'Result for local'
    assert len(s.transport.calls) == calls == 1 and attempts == []

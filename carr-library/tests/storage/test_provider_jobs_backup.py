"""Real complete backup/restore preserves plans, uncertainty and result bytes.

No live provider profile, key or ledger authority is transferred by these
sidecars. Controlled transport is the only provider used by the fixtures.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library import library_backup
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library import provider_jobs as jobs_module
from carr_library.provider_history import result_names, validate_history
from carr_library.provider_jobs import ProviderJobs, publish_artifact
from carr_library.provider_job_backup import DIRECTORY, state_paths
from carr_library.providers import BudgetLedger, ProviderError, ProviderGateway
from tests.e2e.test_provider_jobs import setup, start


def library(s):
    app = LibraryApp(s.root)
    workspace = app.create_workspace('Owned provider backup library')
    original = app.add_text(workspace, 'Immutable original', 'Exact source. Український оригінал.')
    return app, workspace, original


def test_real_reservation_death_full_backup_restore_rebackup_preserves_uncertainty(setup, tmp_path):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    witness = tmp_path / 'owned-dispatch-witness'
    code = '''import os, sys
from pathlib import Path
from carr_library.providers import BudgetLedger, ProviderGateway
from carr_library.provider_jobs import ProviderJobs
root, job, digest, witness = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
class ExitTransport:
 def post(self, *args, **kwargs):
  witness.write_text('one controlled dispatch')
  os._exit(77)
service = ProviderJobs(root, gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), transport=ExitTransport()))
service.run(job, approved=True, expected_plan_sha256=digest)
'''
    env = dict(os.environ, PYTHONPATH=str(Path(jobs_module.__file__).parents[1]))
    child = subprocess.run([sys.executable, '-c', code, str(s.root), job, digest, str(witness)],
                           env=env, capture_output=True, timeout=30)
    assert child.returncode == 77, child.stderr.decode(errors='replace')
    assert witness.read_text() == 'one controlled dispatch'
    assert s.ledger.report(job + '_0')[0]['state'] == 'reserved'
    prepared = validate_history(s.jobs.history.path.read_bytes())
    assert prepared['operations'][0]['recorded_state'] == 'prepared'
    backup = tmp_path / 'crash-backup'
    checksum = create_backup(app, backup)
    retained = (backup / 'sidecars' / DIRECTORY / 'history.json').read_bytes()
    reserved = validate_history(retained)
    assert reserved['operations'][0]['recorded_state'] == 'reserved'
    assert reserved['operations'][0]['context'] == prepared['operations'][0]['context']
    assert reserved['operations'][0]['receipt'] is None
    assert s.jobs.history.path.read_bytes() == retained
    restored_root = restore_backup(backup, tmp_path / 'restored-crash', checksum)
    assert not (restored_root / 'api-operations.sqlite').exists()
    rebackup = tmp_path / 'crash-rebackup'
    second_checksum = create_backup(LibraryApp(restored_root), rebackup)
    assert not (restored_root / 'api-operations.sqlite').exists()
    assert (rebackup / 'sidecars' / DIRECTORY / 'history.json').read_bytes() == retained
    second_root = restore_backup(rebackup, tmp_path / 'twice-restored-crash', second_checksum)
    assert not (second_root / 'api-operations.sqlite').exists()
    service = ProviderJobs(second_root, gateway=ProviderGateway(
        BudgetLedger(second_root / 'api-operations.sqlite'), transport=s.transport))
    record, = service.history.records()
    assert record['state'] == 'reserved' and not record['original_ledger'] and not record['can_reconcile']
    with pytest.raises(ProviderError, match='moved or restored'):
        service.run(job, approved=True, expected_plan_sha256=digest)
    assert not s.transport.calls and not service.history.ledger.report(job + '_0')
    assert witness.read_text() == 'one controlled dispatch'


def test_snapshot_does_not_observe_unrelated_ledger_or_rebind_copied_history(setup, tmp_path):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    copied = tmp_path / 'copied-root'
    shutil.copytree(s.root, copied)
    original = (copied / DIRECTORY / 'history.json').read_bytes()
    # A same-named unrelated ledger in a copied root cannot rewrite the original
    # record, release an uncertain charge, or establish new execution authority.
    other = BudgetLedger(copied / 'api-operations.sqlite')
    with other._db() as db:
        db.execute("UPDATE operation SET state='cancelled_before_send', output_sha256=NULL")
    backup = tmp_path / 'copied-backup'
    checksum = create_backup(LibraryApp(copied), backup)
    verify_backup(backup, checksum)
    assert (copied / DIRECTORY / 'history.json').read_bytes() == original
    assert (backup / 'sidecars' / DIRECTORY / 'history.json').read_bytes() == original
    assert len(s.transport.calls) == 1


def test_snapshot_refuses_changed_original_operation_binding_without_mutating_history(setup, tmp_path):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    original = s.jobs.history.path.read_bytes()
    with s.ledger._db() as db:
        db.execute('UPDATE operation SET request_hash=?', ('0' * 64,))
    with pytest.raises(ProviderError, match='original reviewed ledger'):
        create_backup(app, tmp_path / 'invalid-backup')
    assert s.jobs.history.path.read_bytes() == original and len(s.transport.calls) == 1


def test_real_full_backup_preserves_complete_pending_uncertain_and_reopens_inert(setup, tmp_path):
    s = setup
    app, workspace, original = library(s)
    complete, complete_sha = start(s)
    s.jobs.run(complete, approved=True, expected_plan_sha256=complete_sha)
    pending, pending_sha = start(s, (s.step(s.local, 2),), mode='LOCAL_ONLY')
    uncertain, uncertain_sha = start(s, (s.step(s.remote, 3),), mode='APPROVED_REMOTE')
    s.transport.fail_at = 3
    with pytest.raises(ProviderError, match='uncertain'):
        s.jobs.run(uncertain, approved=True, expected_plan_sha256=uncertain_sha)
    before = {p.relative_to(s.root).as_posix(): p.read_bytes() for p in state_paths(s.root)}
    backup = tmp_path / 'complete-provider-backup'
    checksum = create_backup(app, backup)
    manifest = verify_backup(backup, checksum)
    actual = {r['path']: r for r in manifest['sidecars'] if r['path'].startswith(DIRECTORY + '/')}
    assert set(actual) == set(before)
    for path, raw in before.items():
        assert actual[path]['sha256'] == sha256(raw).hexdigest()
        assert (backup / 'sidecars' / path).read_bytes() == raw
        assert b'synthetic-key-not-a-vendor-key' not in raw and b'url-api-' not in raw
    restored_root = restore_backup(backup, tmp_path / 'restored-provider-library', checksum)
    restored = LibraryApp(restored_root)
    assert restored.search(workspace, 'Exact')[0].quote == app.search(workspace, 'Exact')[0].quote
    assert not (restored.root / 'api-connections.json').exists()
    assert not (restored.root / 'api-operations.sqlite').exists()
    for path, raw in before.items():
        assert (restored.root / path).read_bytes() == raw
    # Remove the old external files: usable decoded bytes must come from the
    # restored library, not from stale paths outside the snapshot.
    s.step(s.local, 0).output.unlink()
    s.step(s.remote, 1).output.unlink()
    service = ProviderJobs(restored.root, gateway=ProviderGateway(
        BudgetLedger(restored.root / 'api-operations.sqlite'), transport=s.transport))
    rows = service.history.records()
    assert {r['state'] for r in rows} == {'complete', 'uncertain'}
    assert all(not r['original_ledger'] and not r['can_reconcile'] for r in rows)
    assert service.history.artifact(complete + '_1') == b'Result for remote'
    publish_artifact(restored.root, tmp_path / 'offline-recovered.txt', service.history.artifact(complete + '_1'))
    assert (tmp_path / 'offline-recovered.txt').read_bytes() == b'Result for remote'
    for job, digest in ((complete, complete_sha), (pending, pending_sha), (uncertain, uncertain_sha)):
        with pytest.raises(ProviderError, match='moved or restored'):
            service.run(job, approved=True, expected_plan_sha256=digest)
    row = next(r for r in rows if r['state'] == 'uncertain')
    with pytest.raises(ProviderError, match='read-only'):
        service.history.reconcile_no_charge(row['context']['operation'], confirmed=True,
                                            expected_context_sha256=row['context_sha256'])
    assert len(s.transport.calls) == 3
    second = tmp_path / 'rebackup'
    verify_backup(second, create_backup(restored, second))


def test_active_job_and_history_update_refuse_complete_backup_without_publishing(setup, tmp_path):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s)
    refused = tmp_path / 'active-provider-backup'
    with s.jobs.history.execution_guard():
        with pytest.raises(ValueError, match='provider job or history update is active'):
            create_backup(app, refused)
    assert not refused.exists() and not s.transport.calls
    from carr_library.security._files import locked
    with locked(s.jobs.folder, '.history.lock'):
        with pytest.raises(ValueError, match='provider job or history update is active'):
            create_backup(app, refused)
    assert not refused.exists()
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    verify_backup(refused, create_backup(app, refused))


@pytest.mark.parametrize('damage', ['missing-result', 'changed-raw', 'orphan-response', 'missing-history'])
def test_missing_changed_or_orphan_results_cannot_enter_accepted_backup(setup, tmp_path, damage):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s)
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    raw_name, result_name = result_names(job + '_0')
    if damage == 'missing-result':
        (s.jobs.folder / result_name).unlink()
    elif damage == 'changed-raw':
        (s.jobs.folder / raw_name).write_bytes(b'changed')
    elif damage == 'orphan-response':
        (s.jobs.folder / ('response-' + '0' * 64 + '.raw')).write_bytes(b'orphan')
    else:
        s.jobs.history.path.unlink()
    output = tmp_path / 'refused-provider-backup'
    with pytest.raises(ValueError):
        create_backup(app, output)
    assert not output.exists()
    assert len(s.transport.calls) == 2


def test_complete_backup_rechecks_inventory_after_capture(setup, tmp_path, monkeypatch):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s)
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    original = library_backup._copy_sidecar
    changed = []
    def add_untracked_response(root, name, target, info, cancelled):
        result = original(root, name, target, info, cancelled)
        if name.startswith(DIRECTORY + '/') and not changed:
            (s.jobs.folder / ('response-' + '1' * 64 + '.raw')).write_bytes(b'late owned mutation')
            changed.append(True)
        return result
    monkeypatch.setattr(library_backup, '_copy_sidecar', add_untracked_response)
    output = tmp_path / 'refused-mutating-provider-backup'
    with pytest.raises(ValueError, match='changed during backup'):
        create_backup(app, output)
    assert changed and not output.exists()


def test_partial_preparation_and_unaccepted_raw_survive_without_becoming_completed(setup, tmp_path):
    s = setup
    app, _, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    plan, state = s.jobs.load(job)
    step = plan['steps'][0]
    from carr_library.provider_jobs import unpack_request
    from carr_library.providers import JobApproval
    approval = dict(step['approval'])
    approval['request_hashes'] = tuple(approval['request_hashes'])
    s.jobs.history.prepare(s.local, unpack_request(step['request']), JobApproval(**approval),
        step['operation'], 0, step['output'], plan=job)
    # An interrupted retention may leave bytes with no accepted completion
    # receipt. They are retained for diagnosis and never offered as a result.
    (s.jobs.folder / result_names(step['operation'])[0]).write_bytes(b'partial uninterpreted response')
    backup = tmp_path / 'partial-provider-backup'
    checksum = create_backup(app, backup)
    target = restore_backup(backup, tmp_path / 'partial-reopened', checksum)
    recovered = ProviderJobs(target)
    assert recovered.history.records()[0]['state'] == 'prepared'
    with pytest.raises(ProviderError, match='No verified retained output'):
        recovered.history.artifact(step['operation'])
    with pytest.raises(ProviderError, match='moved or restored'):
        recovered.run(job, approved=True, expected_plan_sha256=digest)
    assert not s.transport.calls


def test_provider_inventory_preexisting_stop_even_when_folder_absent(tmp_path):
    with pytest.raises(InterruptedError, match='Provider history backup cancelled'):
        state_paths(tmp_path, cancelled=lambda: True)
    assert state_paths(tmp_path) == ()
    assert not (tmp_path / DIRECTORY).exists()


def test_provider_inventory_stop_after_final_file_observation(tmp_path, monkeypatch):
    from threading import Event
    from carr_library import provider_job_backup as component

    folder = tmp_path / DIRECTORY
    folder.mkdir(parents=True)
    retained = folder / ('response-' + 'a' * 64 + '.result')
    data = 'Retained provider derivative. Український текст.\n'.encode() * 4096
    retained.write_bytes(data)
    stop = Event()
    real_info = component.file_info

    def observe(path):
        result = real_info(path)
        assert path == retained
        stop.set()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(component, 'file_info', observe)
        with pytest.raises(InterruptedError, match='Provider history backup cancelled'):
            state_paths(tmp_path, cancelled=stop.is_set)
    assert stop.is_set() and retained.read_bytes() == data
    assert state_paths(tmp_path) == (retained,)


@pytest.mark.parametrize('boundary', ['eof', 'close'])
def test_retained_provider_result_final_stop_and_retry(setup, tmp_path, monkeypatch, boundary):
    from contextlib import contextmanager
    from threading import Event
    from carr_library import provider_job_backup as component

    s = setup
    app, _, _ = library(s)
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    backup = tmp_path / 'old-provider-backup'
    checksum = create_backup(app, backup)
    root = restore_backup(backup, tmp_path / 'restored-provider-stop', checksum)
    target = root / DIRECTORY / result_names(job + '_0')[1]
    prior = {p.relative_to(root): p.read_bytes() for p in state_paths(root)}
    original = target.read_bytes()
    expected = (sha256(original).hexdigest(), len(original))
    real_reader = component.snapshot_reader
    stop = Event()

    class ObservedReader:
        def __init__(self, stream):
            self.stream = stream

        def read(self, size):
            block = self.stream.read(size)
            if boundary == 'eof' and not block:
                stop.set()
            return block

    @contextmanager
    def observe(path, before):
        with real_reader(path, before) as stream:
            yield ObservedReader(stream) if path == target else stream
        if boundary == 'close' and path == target:
            stop.set()

    # Direct retained-result attestation must not report success after Stop.
    with monkeypatch.context() as patch:
        patch.setattr(component, 'snapshot_reader', observe)
        with pytest.raises(InterruptedError, match='Provider result verification cancelled'):
            component._digest_file(target, cancelled=stop.is_set)
        assert stop.is_set()
        # The same late boundary is exercised through the typed backup validator
        # on the old, ordinarily restored result and its real receipt.
        stop.clear()
        with pytest.raises(InterruptedError, match='Provider result verification cancelled'):
            component.validate_state_tree(None, root, cancelled=stop.is_set)
        assert stop.is_set()

    assert component._digest_file(target, cancelled=lambda: False) == expected
    component.validate_state_tree(None, root)
    assert {p.relative_to(root): p.read_bytes() for p in state_paths(root)} == prior
    assert not (root / 'api-operations.sqlite').exists()
    assert len(s.transport.calls) == 1
    verify_backup(backup, checksum)

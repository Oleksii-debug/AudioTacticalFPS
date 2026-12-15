"""Stop during saved provider validation must not authorize further work."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import socket

import pytest

from carr_library import provider_job_backup as backup
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import ProviderHistory, result_names
from carr_library.provider_jobs import ProviderJobs, ProviderStep
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderError,
                                    ProviderGateway, ProviderProfile, ProviderRequest)
from carr_library.security._files import json_bytes


def inventory(folder):
    return {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob('*') if p.is_file()}


@pytest.mark.parametrize('phase', ['plan', 'state', 'history', 'result'])
def test_backup_stops_at_provider_read_settlement_and_restores_exact_result(tmp_path, monkeypatch, phase):
    def no_network(*args, **kwargs):
        pytest.fail('A passive provider backup attempted network access.')
    monkeypatch.setattr(socket.socket, 'connect', no_network)
    monkeypatch.setattr(socket, 'getaddrinfo', no_network)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic provider history')
    app.add_text(workspace, 'Original', 'Exact source. Український оригінал.')
    store = ProfileStore(app.root / 'api-connections.json')
    profile = store.save(ProviderProfile('local', 'Synthetic local fixture', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'synthetic-local', ('llm',), local=True))
    calls = []

    class Transport:
        def post(self, *args, **kwargs):
            calls.append(True)
            return json_bytes({'choices': [{'finish_reason': 'stop', 'message': {
                'role': 'assistant', 'content': 'Exact synthetic retained result'}}]})

    transport = Transport()
    jobs = ProviderJobs(app.root, store=store, gateway=ProviderGateway(
        BudgetLedger(app.root / 'api-operations.sqlite'), transport=transport))
    output = tmp_path / 'output.txt'
    review = jobs.review((ProviderStep(profile, ProviderRequest('llm', 'Exact task'), output, 0),),
                         mode='LOCAL_ONLY')
    identity = jobs.submit(review, approved=True)
    assert jobs.run(identity, approved=True, expected_plan_sha256=review.fingerprint)['status'] == 'complete'
    operation = identity + '_0'
    artifact = jobs.history.artifact(operation)
    assert calls == [True] and output.read_bytes() == artifact
    output.unlink()
    old = tmp_path / 'old-backup'
    receipt = create_backup(app, old)
    verify_backup(old, receipt)
    old_hashes = inventory(old)
    before = {p.relative_to(app.root).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in backup.state_paths(app.root)}
    actual_read = backup.read_bytes
    actual_reader = backup.snapshot_reader
    actual_validate = backup.validate_state_tree
    target = {'plan': identity + '.plan.json', 'state': identity + '.state.json',
              'history': backup.HISTORY, 'result': result_names(operation)[1]}[phase]
    stopped, returned, continued = [], [], []

    def read(path, *args, **kwargs):
        if stopped:
            continued.append('read:' + Path(path).name)
        raw = actual_read(path, *args, **kwargs)
        if Path(path).name == target:
            stopped.append(True)
        return raw

    @contextmanager
    def reader(path, *args, **kwargs):
        if stopped:
            continued.append('reader:' + Path(path).name)
        with actual_reader(path, *args, **kwargs) as stream:
            yield stream
        if Path(path).name == target:
            stopped.append(True)

    def observed_validator(name, actual):
        def invoke(*args, **kwargs):
            if stopped:
                continued.append(name)
            return actual(*args, **kwargs)
        return invoke

    def validate(*args, **kwargs):
        result = actual_validate(*args, **kwargs)
        returned.append(True)
        return result

    with monkeypatch.context() as faults:
        faults.setattr(backup, 'read_bytes', read)
        faults.setattr(backup, 'snapshot_reader', reader)
        faults.setattr(backup, 'validate_state_tree', validate)
        for name in ('validate_plan', 'validate_state', 'validate_history'):
            faults.setattr(backup, name, observed_validator(name, getattr(backup, name)))
        with pytest.raises(InterruptedError):
            create_backup(app, tmp_path / 'interrupted', cancelled=lambda: bool(stopped))
        assert stopped == [True]
        assert not continued and not returned
    assert not (tmp_path / 'interrupted').exists()
    assert inventory(old) == old_hashes
    assert {p.relative_to(app.root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in backup.state_paths(app.root)} == before
    retry = tmp_path / 'retry'
    digest = create_backup(app, retry)
    verify_backup(retry, digest)
    restored = restore_backup(retry, tmp_path / 'restored', digest)
    assert all(sha256((restored / path).read_bytes()).hexdigest() == value
               for path, value in before.items())
    assert not (restored / 'api-connections.json').exists()
    assert not (restored / 'api-operations.sqlite').exists()
    history = ProviderHistory(restored)
    row, = history.records()
    assert row['state'] == 'complete' and not row['original_ledger'] and not row['can_reconcile']
    assert history.artifact(operation) == artifact and calls == [True]
    replay = ProviderJobs(restored, gateway=ProviderGateway(
        BudgetLedger(restored / 'api-operations.sqlite'), transport=transport))
    with pytest.raises(ProviderError, match='moved or restored'):
        replay.run(identity, approved=True, expected_plan_sha256=review.fingerprint)
    assert calls == [True]

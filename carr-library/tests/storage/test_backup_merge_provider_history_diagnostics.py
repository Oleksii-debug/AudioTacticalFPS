"""Retain the existing5d diagnostic-versus-accepted full-graph scenarios."""
import pytest
from carr_library import backup_merge as merge
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import result_names
from carr_library.provider_job_backup import DIRECTORY, state_paths
from carr_library.provider_jobs import ProviderJobs, unpack_request
from carr_library.providers import JobApproval, ProviderError, ProviderGateway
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




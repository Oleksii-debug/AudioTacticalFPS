"""One reviewed provider graph survives complete merging without live authority."""
from hashlib import sha256
from io import BytesIO
import json

from PIL import Image
import pytest

from carr_library import backup_merge as merge, backup_merge_history as archives
from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.provider_history import result_names
from carr_library.provider_jobs import ProviderJobs, ProviderStep, publish_artifact
from carr_library.provider_job_backup import DIRECTORY, HISTORY, state_paths
from carr_library.provider_ocr import OcrRequest
from carr_library.providers import ProviderError, ProviderProfile, _digest
from carr_library.security._files import json_bytes
from tests.e2e.test_provider_jobs import setup, start


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def retained(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in state_paths(root)}


@pytest.fixture
def provider_forks(setup, tmp_path):
    s = setup
    app = LibraryApp(s.root)
    workspace = app.create_workspace('Reviewed provider results — Київ')
    app.add_text(workspace, 'Immutable original', 'Exact retained quotation. Незмінна цитата.')
    original_hit, = app.search(workspace, 'retained')
    complete, complete_sha = start(s)
    s.jobs.run(complete, approved=True, expected_plan_sha256=complete_sha)
    pending, pending_sha = start(s, (s.step(s.local, 2),), mode='LOCAL_ONLY')
    uncertain, uncertain_sha = start(s, (s.step(s.remote, 3),), mode='APPROVED_REMOTE')
    s.transport.fail_at = 3
    with pytest.raises(ProviderError, match='uncertain'):
        s.jobs.run(uncertain, approved=True, expected_plan_sha256=uncertain_sha)
    first = tmp_path / 'first-provider-backup'
    first_sha = create_backup(app, first)
    first_files = retained(s.root)

    # A legitimate empty OCR derivative must survive both selected and losing
    # graph paths. It is not a missing or incomplete provider response.
    s.transport.fail_at = None
    s.transport.response = json_bytes({'choices': [{'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': ''}}]})
    image = BytesIO()
    with Image.new('RGB', (2, 1), 'white') as raster:
        raster.save(image, format='PNG')
    profile = s.store.save(ProviderProfile('ocr', 'Owned image fixture', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'synthetic-vision', ('ocr',), local=True))
    step = ProviderStep(profile, OcrRequest('blank.png', 'image/png', image.getvalue()),
                        tmp_path / 'empty-ocr.txt', 0)
    ocr, ocr_sha = start(s, (step,), mode='LOCAL_ONLY')
    s.jobs.run(ocr, approved=True, expected_plan_sha256=ocr_sha)
    assert step.output.read_bytes() == b''
    second = tmp_path / 'second-provider-backup'
    second_sha = create_backup(app, second)
    second_files = retained(s.root)
    assert len(s.transport.calls) == 4
    return {'source': s, 'app': app, 'workspace': workspace, 'hit': original_hit,
        'inputs': (first, first_sha, second, second_sha),
        'files': (first_files, second_files),
        'jobs': ((complete, complete_sha), (pending, pending_sha),
                 (uncertain, uncertain_sha), (ocr, ocr_sha)),
        'complete': complete, 'ocr': ocr}


@pytest.mark.parametrize('selected', [0, 1], ids=['first', 'second'])
def test_complete_merge_keeps_one_coupled_history_and_all_losing_bytes_inert(
        provider_forks, tmp_path, selected):
    f, s = provider_forks, provider_forks['source']
    inputs_before = [inventory(path) for path in f['inputs'][::2]]
    source_before = inventory(s.root)
    destination = tmp_path / 'merged-provider-library'
    review = merge.preview_merge(*f['inputs'], destination)
    assert not destination.exists() and not review['blockers']
    conflict, = review['conflicts']
    assert conflict['label'] == DIRECTORY and conflict['display_type'] == 'Provider task history'
    for index, side in enumerate(('first', 'second')):
        summary = conflict[side + '_preview']['provider_history']
        assert summary['operation_count'] == 3 + index
        assert summary['complete_result_count'] == 2 + index
        assert not summary['truncated']
        assert {row['state'] for row in summary['operations']} == {'complete', 'uncertain'}
    choice = ('first', 'second')[selected]
    receipt = merge.merge_backups(*f['inputs'], destination,
        review_sha256=review['review_sha256'], decisions={conflict['id']: choice})
    assert receipt['verified'] and not receipt['credentials_copied'] and not receipt['execution_resumed']
    assert retained(destination) == f['files'][selected]
    for excluded in ('api-connections.json', 'api-operations.sqlite', 'api-task-reviews'):
        assert not (destination / excluded).exists()

    archive = destination / archives.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    losing = {row['label']: row for row in manifest['entries'] if row['kind'] == 'component'}
    assert set(losing) == set(f['files'][1-selected])
    for path, raw in f['files'][1-selected].items():
        row = losing[path]
        assert row['source'] == ('second' if selected == 0 else 'first')
        assert (archive / 'files' / row['sha256']).read_bytes() == raw
    assert manifest['inputs'] == list(f['inputs'][1::2])

    # No operation can be redispatched or reconciled against a fresh ledger.
    restored_service = ProviderJobs(destination)
    rows = restored_service.history.records()
    assert len(rows) == 3 + selected
    assert all(not row['original_ledger'] and not row['can_reconcile'] for row in rows)
    assert restored_service.history.artifact(f['complete'] + '_1') == b'Result for remote'
    if selected:
        assert restored_service.history.artifact(f['ocr'] + '_0') == b''
    for job, digest in f['jobs'][:3 + selected]:
        with pytest.raises(ProviderError, match='moved or restored'):
            restored_service.run(job, approved=True, expected_plan_sha256=digest)
    row = next(row for row in rows if row['state'] == 'uncertain')
    with pytest.raises(ProviderError, match='read-only'):
        restored_service.history.reconcile_no_charge(row['context']['operation'], confirmed=True,
            expected_context_sha256=row['context_sha256'])
    exported = tmp_path / 'offline-retained-result.txt'
    publish_artifact(destination, exported, restored_service.history.artifact(f['complete'] + '_1'))
    assert exported.read_bytes() == b'Result for remote'

    merged = LibraryApp(destination)
    actual, = merged.search(f['workspace'], 'retained')
    assert (actual.revision, actual.quote, actual.citation) == (
        f['hit'].revision, f['hit'].quote, f['hit'].citation)
    backup = tmp_path / 'merged-provider-backup'
    checksum = create_backup(merged, backup)
    verify_backup(backup, checksum)
    reopened = restore_backup(backup, tmp_path / 'reopened-provider-library', checksum)
    assert retained(reopened) == f['files'][selected]
    assert inventory(reopened / archives.DIRECTORY) == inventory(destination / archives.DIRECTORY)
    assert all(not row['original_ledger'] for row in ProviderJobs(reopened).history.records())
    assert len(s.transport.calls) == 4
    assert [inventory(path) for path in f['inputs'][::2]] == inputs_before
    assert inventory(s.root) == source_before


@pytest.mark.parametrize('contradiction', ['review', 'result', 'plan'])
def test_same_provider_identity_cannot_select_contradictory_review_result_or_plan(
        provider_forks, tmp_path, contradiction):
    f = provider_forks
    first, first_sha, _, _ = f['inputs']
    copied = restore_backup(first, tmp_path / 'contradictory-copy', first_sha)
    folder = copied / DIRECTORY
    document = json.loads((folder / HISTORY).read_bytes())
    row = document['operations'][0]
    if contradiction == 'review':
        row['context']['output'] = str(tmp_path / 'different-reviewed-output.txt')
        row['context_sha256'] = _digest(row['context'])
        (folder / HISTORY).write_bytes(json_bytes(document))
    elif contradiction == 'result':
        operation = row['context']['operation']
        raw_name, result_name = result_names(operation)
        raw = json.loads((folder / raw_name).read_bytes())
        raw['choices'][0]['message']['content'] = 'Contradictory completed result'
        raw, result = json_bytes(raw), b'Contradictory completed result'
        (folder / raw_name).write_bytes(raw)
        (folder / result_name).write_bytes(result)
        row['receipt'].update(raw_sha256=sha256(raw).hexdigest(), raw_size=len(raw),
            artifact_sha256=sha256(result).hexdigest(), artifact_size=len(result))
        (folder / HISTORY).write_bytes(json_bytes(document))
        for path in folder.glob('*.state.json'):
            state = json.loads(path.read_bytes())
            for entry in state['completed']:
                if entry['operation'] == operation:
                    entry.update(raw_sha256=row['receipt']['raw_sha256'],
                                 artifact_sha256=row['receipt']['artifact_sha256'])
            path.write_bytes(json_bytes(state))
    else:
        pending = f['jobs'][1][0]
        plan_path, state_path = folder / (pending + '.plan.json'), folder / (pending + '.state.json')
        plan, state = json.loads(plan_path.read_bytes()), json.loads(state_path.read_bytes())
        plan['steps'][0]['output'] = str(tmp_path / 'different-pending-output.txt')
        state['plan_sha256'] = _digest(plan)
        plan_path.write_bytes(json_bytes(plan))
        state_path.write_bytes(json_bytes(state))
    # Both graphs independently satisfy their real producer; the merge must
    # additionally refuse contradictory immutable identity across the pair.
    other = tmp_path / 'contradictory-backup'
    other_sha = create_backup(LibraryApp(copied), other)
    verify_backup(other, other_sha)
    destination = tmp_path / 'never-published'
    review = merge.preview_merge(first, first_sha, other, other_sha, destination)
    blocker, = review['blockers']
    assert blocker['label'] == DIRECTORY
    assert blocker['reason'] == 'The same provider operation has contradictory review or result identity.'
    with pytest.raises(ValueError, match='Contradictory immutable identities'):
        merge.merge_backups(first, first_sha, other, other_sha, destination,
            review_sha256=review['review_sha256'], decisions={})
    assert not destination.exists() and len(f['source'].transport.calls) == 4

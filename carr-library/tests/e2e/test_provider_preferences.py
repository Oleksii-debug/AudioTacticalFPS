"""Persisted choices preselect tasks; they never grant network authority."""
from dataclasses import replace
import json
import shutil

import pytest

from carr_library.providers import BudgetLedger, ProviderError, ProviderProfile, ProviderRequest
from carr_library.provider_preferences import (
    SCOPE_FILENAME, ProfileChoice, ProviderPreferences, ProviderPreferenceStore)
from carr_library.ui.api_connections import ConnectionsController

LOCAL = ProviderProfile('local', 'Local account', 'openai-compatible',
    'http://127.0.0.1:8123/v1', 'local-model', ('llm',), local=True)
REMOTE = ProviderProfile('remote', 'Remote account', 'openai-compatible',
    'https://example.test/v1', 'remote-model', ('llm',))


class Vault:
    def __init__(self):
        self.values, self.reads = {}, 0
    def put(self, ref, binding, secret):
        self.values[ref, binding] = secret
    def get(self, ref, binding):
        self.reads += 1
        return self.values[ref, binding]
    def delete(self, ref, binding):
        self.values.pop((ref, binding), None)


class Transport:
    def __init__(self):
        self.calls, self.fail = [], False
    def post(self, profile, route, body, headers, **options):
        self.calls.append((profile, route, body))
        if self.fail:
            raise TimeoutError('controlled failure')
        return b'{"choices":[{"finish_reason":"stop","message":{"content":"Reviewed result"}}]}'


@pytest.fixture
def context(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    vault, transport = Vault(), Transport()
    controller = ConnectionsController(root, vault=vault, transport=transport)
    controller.store.save(LOCAL)
    remote = controller.store.save(REMOTE, secret='synthetic-key-do-not-export')
    return controller, remote, vault, transport


def test_saving_remote_defaults_does_not_authorize_or_contact_an_account(context, tmp_path):
    controller, remote, vault, transport = context
    saved = controller.preferences.save(ProviderPreferences(defaults=(('llm', ProfileChoice.of(remote)),)))
    assert saved.preferences.mode == 'LOCAL_ONLY' and vault.reads == 0 and not transport.calls
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        controller.preferences.task('llm')
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        controller.run(remote, ProviderRequest('llm', 'Only reviewed text'), tmp_path / 'out.txt',
                       approved=True, estimate_micros=1)
    assert not transport.calls and vault.reads == 0


@pytest.mark.parametrize('mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_explicit_job_override_persists_exact_mode_without_changing_project_defaults(context, tmp_path, mode):
    controller, remote, vault, transport = context
    controller.preferences.save(ProviderPreferences(defaults=(('llm', ProfileChoice.of(LOCAL)),)))
    before = controller.preferences.path.read_bytes()
    selected, policy = controller.preferences.task('llm', override=remote, mode=mode)
    request = ProviderRequest('llm', 'Private exact text must not enter the review record')
    output = tmp_path / 'result.txt'
    with pytest.raises(ProviderError, match='Review and approve'):
        controller.run(selected, request, output, estimate_micros=7, task_policy=policy)
    assert not transport.calls
    result = controller.run(selected, request, output, approved=True, estimate_micros=7, task_policy=policy)
    assert output.read_text() == 'Reviewed result' and result['mode'] == mode
    assert len(transport.calls) == vault.reads == 1 and controller.preferences.path.read_bytes() == before
    raw = (controller.root / 'api-task-reviews' / (result['job_id'] + '.json')).read_text()
    record = json.loads(raw)
    assert request.text not in raw and 'synthetic-key-do-not-export' not in raw and remote.credential_ref not in raw
    assert record['mode'] == mode and record['explicit_override'] is True
    assert record['request_hashes'] == [request.fingerprint(remote)]
    assert record['allowed_profiles'] == [{'id': remote.id, 'fingerprint': remote.fingerprint}]
    assert record['billed_cost'] == 'unknown' and record['budget_micros'] == 7
    row, = BudgetLedger(controller.root / 'api-operations.sqlite').report(result['job_id'])
    assert row['id'] == record['operation_id'] == result['operation']
    assert row['state'] == 'complete' and row['estimate_micros'] == 7


def test_hybrid_project_uses_explicit_accounts_without_fallback(context, tmp_path):
    controller, remote, _, transport = context
    controller.preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(LOCAL), ProfileChoice.of(remote)),
        (('llm', ProfileChoice.of(remote)),)), project='project-a')
    chosen, policy = controller.preferences.task('llm', project='project-a')
    local, local_policy = controller.preferences.task('llm', project='project-a', override=LOCAL)
    request = ProviderRequest('llm', 'Exact fixture')
    for selected, permit, name in ((chosen, policy, 'remote'), (local, local_policy, 'local')):
        assert controller.run(selected, request, tmp_path / (name + '.txt'), approved=True,
            estimate_micros=0, task_policy=permit)['mode'] == 'HYBRID'
    transport.fail = True
    with pytest.raises(ProviderError, match='uncertain charge'):
        controller.run(chosen, request, tmp_path / 'failed.txt', approved=True, estimate_micros=0, task_policy=policy)
    assert [row[0].id for row in transport.calls] == [remote.id, LOCAL.id, remote.id]
    assert not (tmp_path / 'failed.txt').exists()


def test_default_survives_reordering_and_reopen_but_never_selects_replacement(context):
    controller, _, _, transport = context
    second = controller.store.save(replace(LOCAL, id='second', name='Second'))
    controller.preferences.save(ProviderPreferences(defaults=(('llm', ProfileChoice.of(second)),)))
    controller.store.remove(LOCAL.id)
    controller.store.save(LOCAL)
    reopened = ProviderPreferenceStore(controller.root, controller.store)
    assert reopened.task('llm')[0] == second
    controller.store.remove(second.id)
    with pytest.raises(ProviderError, match='changed or was removed'):
        reopened.task('llm')
    assert not transport.calls


@pytest.mark.parametrize('change', ['profile', 'preferences', 'other-library'])
def test_changed_review_refuses_transmission(context, tmp_path, change):
    controller, _, _, transport = context
    selected, policy = controller.preferences.task('llm', override=LOCAL)
    if change == 'profile':
        controller.store.save(replace(LOCAL, model='changed-after-review'))
    elif change == 'preferences':
        controller.preferences.save(ProviderPreferences(mode='HYBRID'))
    else:
        other = tmp_path / 'other-library'
        other.mkdir()
        controller = ConnectionsController(other, transport=transport)
        controller.store.save(LOCAL)
    with pytest.raises(ProviderError):
        controller.run(selected, ProviderRequest('llm', 'Bound text'), tmp_path / 'out.txt',
                       approved=True, estimate_micros=0, task_policy=policy)
    assert not transport.calls and not (tmp_path / 'out.txt').exists()


def test_project_isolation_and_stale_save_preserve_exact_bytes(context):
    controller, remote, _, _ = context
    store = controller.preferences
    old = store.load('project-b')
    saved = store.save(ProviderPreferences('APPROVED_REMOTE', (ProfileChoice.of(remote),),
        (('llm', ProfileChoice.of(remote)),)), project='project-a')
    before = store.path.read_bytes()
    with pytest.raises(ProviderError, match='changed'):
        store.save(ProviderPreferences(), project='project-b', expected_token=old.token)
    assert store.path.read_bytes() == before
    assert store.load('project-b').preferences == ProviderPreferences()
    assert store.load('project-a').preferences == saved.preferences


def test_default_capability_and_allowed_accounts_are_rechecked(context):
    controller, remote, _, _ = context
    with pytest.raises(ProviderError, match='does not support'):
        controller.preferences.save(ProviderPreferences(defaults=(('tts', ProfileChoice.of(LOCAL)),)))
    assert not controller.preferences.path.exists()
    controller.preferences.save(ProviderPreferences('APPROVED_REMOTE', (), (('llm', ProfileChoice.of(remote)),)))
    with pytest.raises(ProviderError, match='not allowed'):
        controller.preferences.task('llm')


def test_copied_preferences_cannot_rebind_another_library(context, tmp_path):
    controller, _, _, _ = context
    controller.preferences.save(ProviderPreferences(mode='HYBRID'))
    other = tmp_path / 'restored'
    other.mkdir()
    (other / 'api-preferences.json').write_bytes(controller.preferences.path.read_bytes())
    before = (other / 'api-preferences.json').read_bytes()
    snapshot = ProviderPreferenceStore(other).load()
    assert snapshot.preferences == ProviderPreferences() and snapshot.restored_inactive
    assert (other / 'api-preferences.json').read_bytes() == before
    assert not (other / SCOPE_FILENAME).exists()


def test_real_backup_retains_inert_preferences_without_provider_authority(context, tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    controller, remote, vault, transport = context
    app = LibraryApp(controller.root)
    workspace = app.create_workspace('Reviewed project')
    app.add_text(workspace, 'Original', 'Preserved source content.')
    controller.preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(remote),),
        (('llm', ProfileChoice.of(remote)),)), project=workspace)
    selected, policy = controller.preferences.task('llm', project=workspace)
    controller.run(selected, ProviderRequest('llm', 'Reviewed task'), tmp_path / 'result.txt',
                   approved=True, estimate_micros=0, task_policy=policy)
    before, calls = controller.preferences.path.read_bytes(), (len(transport.calls), vault.reads)
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    manifest = verify_backup(backup, digest)
    target = tmp_path / 'restored'
    restore_backup(backup, target, digest)
    assert len(LibraryApp(target).search(workspace, 'Preserved')) == 1
    entry, = [row for row in manifest['sidecars']
              if row.get('path', row.get('filename')) == 'api-preferences.json']
    archived = backup / ('sidecars' if 'path' in entry else '') / 'api-preferences.json'
    assert archived.read_bytes() == (target / 'api-preferences.json').read_bytes() == before
    for folder in (backup, target):
        for private in ('api-connections.json', 'api-task-reviews', 'api-operations.sqlite'):
            assert not list(folder.rglob(private))
    fresh = ProviderPreferenceStore(target)
    assert fresh.profiles.profiles() == ()
    restored = fresh.load(workspace)
    assert restored.preferences == ProviderPreferences() and restored.restored_inactive
    assert not (target / SCOPE_FILENAME).exists()
    with pytest.raises(ProviderError, match='Choose an account'):
        fresh.task('llm', project=workspace)
    assert (len(transport.calls), vault.reads) == calls and controller.preferences.path.read_bytes() == before


@pytest.mark.parametrize('mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_unchanged_root_restart_and_ordinary_edits_retain_saved_choices(context, mode):
    controller, remote, vault, transport = context
    choices = ProviderPreferences(mode, (ProfileChoice.of(remote),),
        (('llm', ProfileChoice.of(remote)),))
    saved = controller.preferences.save(choices, project='workspace-a')
    before = controller.preferences.path.read_bytes()
    identity = (controller.root / SCOPE_FILENAME).read_bytes()
    (controller.root / 'ordinary-new-document.txt').write_text('An unrelated normal edit.')
    reopened = ProviderPreferenceStore(controller.root, controller.store)
    snapshot = reopened.load('workspace-a')
    assert snapshot == saved and not snapshot.restored_inactive
    selected, policy = reopened.task('llm', project='workspace-a')
    assert selected == remote and policy.mode == mode
    assert policy.library_scope == saved.library_scope
    assert reopened.path.read_bytes() == before
    assert (controller.root / SCOPE_FILENAME).read_bytes() == identity
    assert not transport.calls and vault.reads == 0


@pytest.mark.parametrize('copy_live_identity', [False, True])
def test_same_path_replacement_during_consent_refuses_exact_retained_policy(
        context, tmp_path, copy_live_identity):
    controller, remote, vault, transport = context
    controller.preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(remote),),
        (('llm', ProfileChoice.of(remote)),)))
    profile, policy = controller.preferences.task('llm')
    original = controller.preferences.path.read_bytes()
    root = controller.root

    def approve_review():
        # A normal library replacement occurs while the task awaits consent.
        # Retain exact settings/account bytes to isolate root continuity from
        # token and account changes; the later approval must still be refused.
        retained = tmp_path / 'previous-library'
        root.rename(retained)
        root.mkdir()
        for name in ('api-preferences.json', 'api-connections.json'):
            shutil.copyfile(retained / name, root / name)
        if copy_live_identity:
            shutil.copyfile(retained / SCOPE_FILENAME, root / SCOPE_FILENAME)
        return True

    approved = approve_review()
    restored = controller.preferences.load()
    assert restored.token == policy.preference_token
    assert restored.preferences == ProviderPreferences() and restored.restored_inactive
    assert restored.library_scope != policy.library_scope
    output = tmp_path / 'refused-result.txt'
    with pytest.raises(ProviderError, match='changed after review'):
        controller.run(profile, ProviderRequest('llm', 'Exact reviewed synthetic request'),
            output, approved=approved, estimate_micros=0, task_policy=policy)
    assert not transport.calls and vault.reads == 0 and not output.exists()
    assert controller.preferences.path.read_bytes() == original
    assert not (root / 'api-task-reviews').exists()
    assert not (root / 'api-operations.sqlite').exists()


def test_concurrent_review_publication_retains_one_exact_record(context):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    controller, _, _, transport = context
    selected, policy = controller.preferences.task('llm', override=LOCAL)
    request = ProviderRequest('llm', 'Exact task')
    approval = policy.approval(controller.preferences, selected, request, job_id='same-job', budget_micros=0)
    barrier = Barrier(2)
    def publish(operation):
        barrier.wait(timeout=5)
        try:
            return controller.preferences.record_review(policy, selected, request, approval, operation)
        except ProviderError as error:
            return str(error)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publish, ('operation-a', 'operation-b')))
    path = controller.root / 'api-task-reviews/same-job.json'
    assert results.count(path) == 1
    assert sum(isinstance(value, str) and 'already exists' in value for value in results) == 1
    before = path.read_bytes()
    with pytest.raises(ProviderError, match='already exists'):
        controller.preferences.record_review(policy, selected, request, approval, 'operation-c')
    assert path.read_bytes() == before and not transport.calls


def test_review_refuses_approval_for_other_request(context):
    controller, _, _, _ = context
    selected, policy = controller.preferences.task('llm', override=LOCAL)
    request = ProviderRequest('llm', 'Reviewed request')
    approval = policy.approval(controller.preferences, selected, request, job_id='reviewed-job', budget_micros=0)
    with pytest.raises(ProviderError, match='exact approved request'):
        controller.preferences.record_review(policy, selected, ProviderRequest('llm', 'Other request'), approval, 'operation')
    assert not (controller.root / 'api-task-reviews').exists()


@pytest.mark.parametrize('capability,provider,endpoint,model', [
    ('voice_cloning', 'elevenlabs', 'https://api.elevenlabs.io/v1', 'instant-voice-cloning'),
    ('transcription', 'openai-compatible', 'https://api.openai.com/v1', 'whisper-1'),
])
def test_typed_audio_default_persists_reopens_and_still_requires_authority(
        context, capability, provider, endpoint, model):
    from carr_library.providers import ProfileStore
    controller, _, vault, transport = context
    profile = controller.store.save(ProviderProfile('typed-audio', 'Typed audio account',
        provider, endpoint, model, (capability,)), secret='synthetic-audio-key')
    choice = ProfileChoice.of(profile)
    snapshot = controller.preferences.save(ProviderPreferences(defaults=((capability, choice),)))
    reopened = ProviderPreferenceStore(controller.root,
        ProfileStore(controller.store.path, vault))
    assert dict(reopened.load().preferences.defaults)[capability] == choice
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        reopened.task(capability)
    with pytest.raises(ProviderError):
        ProviderRequest(capability, 'Generic text must not replace a typed audio request')
    reopened.save(ProviderPreferences('APPROVED_REMOTE', (choice,), ((capability, choice),)),
                  expected_token=snapshot.token)
    again = ProviderPreferenceStore(controller.root, ProfileStore(controller.store.path, vault))
    selected, policy = again.task(capability)
    assert selected == profile and policy.allowed == (choice,)
    assert policy.mode == 'APPROVED_REMOTE' and policy.explicit_override is False
    assert not transport.calls and vault.reads == 0
    assert not (controller.root / 'api-operations.sqlite').exists()
    controller.store.remove(profile.id)
    with pytest.raises(ProviderError, match='changed or was removed'):
        again.task(capability)
    assert not transport.calls and vault.reads == 0
    assert not (controller.root / 'api-task-reviews').exists()

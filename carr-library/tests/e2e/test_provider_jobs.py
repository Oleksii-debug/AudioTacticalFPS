"""Finite provider plans, real durable files/ledger and controlled dispatch.

No vendor is contacted. The process-death case exits an owned subprocess in
its controlled transport after the real gateway has durably reserved a call.
"""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import wave

from PIL import Image
import pytest

from carr_library import provider_jobs as jobs_module
from carr_library.provider_history import ProviderHistory, result_names, validate_history
from carr_library.provider_jobs import (ProviderJobs, ProviderReview, ProviderStep, pack_request,
    unpack_request, validate_plan, publish_artifact)
from carr_library.provider_job_backup import snapshot_guard, state_paths, validate_state_tree
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
                                    ProviderGateway, ProviderProfile, ProviderRequest)
from carr_library.security._files import json_bytes, BusyError


class Vault:
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class Transport:
    def __init__(self):
        self.calls = []
        self.before = lambda *args: None
        self.fail_at = None
        self.response = None

    def post(self, profile, route, body, headers, **options):
        self.before(profile, route, body, headers)
        self.calls.append((profile.id, route, body, dict(headers)))
        if self.fail_at == len(self.calls):
            raise TimeoutError('synthetic remote uncertainty; not a vendor call')
        return self.response or json_bytes({'choices': [{'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': 'Result for ' + profile.id}}],
            'usage': {'prompt_tokens': 3, 'completion_tokens': 4, 'total_tokens': 7}})


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    vault, transport = Vault(), Transport()
    store = ProfileStore(root / 'api-connections.json', vault)
    local = store.save(ProviderProfile('local', 'Owned local model', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'synthetic-local', ('llm',), local=True))
    remote = store.save(ProviderProfile('remote', 'Owned remote fixture', 'openai-compatible',
        'https://example.invalid/v1', 'synthetic-remote', ('llm',)), secret='synthetic-key-not-a-vendor-key')
    ledger = BudgetLedger(root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    jobs = ProviderJobs(root, store=store, gateway=gateway)
    def step(profile, index, *, text=None):
        return ProviderStep(profile, ProviderRequest('llm', text or f'Exact selected task {index}'),
                            tmp_path / f'result-{index}.txt', 0 if profile.local else 100)
    return SimpleNamespace(root=root, vault=vault, transport=transport, store=store,
        local=local, remote=remote, ledger=ledger, gateway=gateway, jobs=jobs, step=step)


def start(s, steps=None, *, mode='HYBRID'):
    review = s.jobs.review(steps or (s.step(s.local, 0), s.step(s.remote, 1)), mode=mode)
    identity = s.jobs.submit(review, approved=True)
    return identity, review.fingerprint


def fresh(s):
    return ProviderJobs(s.root, store=ProfileStore(s.root / 'api-connections.json', s.vault),
        gateway=ProviderGateway(BudgetLedger(s.root / 'api-operations.sqlite'),
                                vault=s.vault, transport=s.transport))


def test_actual_hybrid_list_has_one_review_exact_independent_payloads_and_no_replay(setup):
    s = setup
    steps = (s.step(s.local, 0), s.step(s.remote, 1), s.step(s.remote, 2), s.step(s.local, 3))
    def before(profile, route, body, headers):
        rows = s.jobs.history.records()
        assert len(rows) == len(s.transport.calls) + 1
        assert rows[-1]['state'] == 'reserved'
        assert rows[-1]['context']['profile']['fingerprint'] == profile.fingerprint
        assert rows[-1]['context']['approval']['mode'] == 'HYBRID'
    s.transport.before = before
    job, digest = start(s, steps)
    result = s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert result['status'] == 'complete' and result['completed'] == result['total'] == 4
    assert result['estimate_micros'] == 200 and result['billed_cost'] == 'unknown'
    assert [json.loads(c[2])['messages'][0]['content'] for c in s.transport.calls] == [x.request.text for x in steps]
    assert [x.output.read_text() for x in steps] == ['Result for ' + x.profile.id for x in steps]
    assert 'Authorization' not in s.transport.calls[0][3]
    assert s.transport.calls[1][3]['Authorization'] == 'Bearer synthetic-key-not-a-vendor-key'
    assert fresh(s).run(job, approved=True, expected_plan_sha256=digest)['status'] == 'complete'
    assert len(s.transport.calls) == 4
    for row in s.jobs.history.records():
        assert row['receipt']['reported_usage'] == {'prompt_tokens': 3, 'completion_tokens': 4, 'total_tokens': 7}
        assert row['receipt']['billed_cost'] == 'unknown'
        assert set(s.ledger.report(row['context']['approval']['job_id'])[0]) == {
            'id', 'job', 'request_hash', 'estimate_micros', 'state', 'output_sha256'}
    validate_state_tree(None, s.root)


@pytest.mark.parametrize('mode,profiles', [('LOCAL_ONLY', ('remote',)), ('LOCAL_ONLY', ('local', 'remote')),
    ('APPROVED_REMOTE', ('local',)), ('APPROVED_REMOTE', ('remote', 'local')),
    ('HYBRID', ('local',)), ('HYBRID', ('remote',)), ('AUTO', ('local', 'remote'))])
def test_modes_are_real_execution_constraints_before_any_dispatch(setup, mode, profiles):
    s = setup
    with pytest.raises(ProviderError):
        s.jobs.review(tuple(s.step(getattr(s, p), i) for i, p in enumerate(profiles)), mode=mode)
    assert not s.transport.calls and not s.jobs.history.records()


def test_review_and_resume_require_explicit_exact_consent(setup):
    s = setup
    review = s.jobs.review((s.step(s.local, 0),), mode='LOCAL_ONLY')
    for approved in (False, 1, None):
        with pytest.raises(ProviderError):
            s.jobs.submit(review, approved=approved)
    job = s.jobs.submit(review, approved=True)
    with pytest.raises(ProviderError):
        s.jobs.run(job, expected_plan_sha256=review.fingerprint)
    with pytest.raises(ProviderError, match='changed'):
        s.jobs.run(job, approved=True, expected_plan_sha256='0' * 64)
    assert not s.transport.calls


def test_changed_profile_and_folder_are_refused_before_sending(setup):
    s = setup
    review = s.jobs.review((s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.store.save(replace(s.local, model='changed-after-review'))
    with pytest.raises(ProviderError, match='account changed'):
        s.jobs.submit(review, approved=True)
    assert not s.transport.calls


def test_plan_limits_duplicates_and_local_estimate_are_checked(setup):
    s = setup
    bad = [tuple(s.step(s.local, n) for n in range(17)),
           (s.step(s.local, 0), s.step(s.local, 0)),
           (replace(s.step(s.local, 0), estimate_micros=1),)]
    for steps in bad:
        with pytest.raises(ProviderError):
            s.jobs.review(steps, mode='LOCAL_ONLY')
    assert not s.transport.calls


def test_pause_after_a_completed_step_and_fresh_resume_never_replays_it(setup):
    s = setup
    job, digest = start(s)
    result = s.jobs.run(job, approved=True, expected_plan_sha256=digest,
                        cancelled=lambda: len(s.transport.calls) == 1)
    assert (result['status'], result['completed']) == ('paused', 1)
    assert fresh(s).run(job, approved=True, expected_plan_sha256=digest)['status'] == 'complete'
    assert [c[0] for c in s.transport.calls] == ['local', 'remote']


def test_uncertain_step_stops_batch_and_confirmed_no_charge_does_not_resend(setup):
    s = setup
    job, digest = start(s, (s.step(s.local, 0), s.step(s.remote, 1), s.step(s.remote, 2)))
    s.transport.fail_at = 2
    with pytest.raises(ProviderError, match='uncertain'):
        s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.transport.calls) == 2 and not s.step(s.remote, 2).output.exists()
    service = fresh(s)
    with pytest.raises(ProviderError, match='unresolved'):
        service.run(job, approved=True, expected_plan_sha256=digest)
    row = service.history.records()[-1]
    assert row['state'] == 'uncertain' and row['can_reconcile']
    for confirmed, context in ((False, row['context_sha256']), (True, '0' * 64)):
        with pytest.raises(ProviderError):
            service.history.reconcile_no_charge(row['context']['operation'], confirmed=confirmed,
                                                expected_context_sha256=context)
    service.history.reconcile_no_charge(row['context']['operation'], confirmed=True,
                                        expected_context_sha256=row['context_sha256'])
    assert service.history.records()[-1]['state'] == 'reconciled_no_charge'
    with pytest.raises(ProviderError, match='unresolved or reconciled'):
        service.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.transport.calls) == 2
    assert service.history.records()[-1]['receipt'] is None
    assert s.ledger.report(row['context']['approval']['job_id'])[0]['state'] == 'reconciled_no_charge'


def test_real_process_death_after_reservation_blocks_replay(setup):
    s = setup
    job, digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    code = '''import os, sys
from pathlib import Path
from carr_library.providers import BudgetLedger, ProviderGateway
from carr_library.provider_jobs import ProviderJobs
root, job, digest = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
class ExitTransport:
 def post(self, *args, **kwargs):
  (root / "owned-dispatch-witness").write_text("one controlled dispatch")
  os._exit(77)
service = ProviderJobs(root, gateway=ProviderGateway(BudgetLedger(root / "api-operations.sqlite"), transport=ExitTransport()))
service.run(job, approved=True, expected_plan_sha256=digest)
'''
    env = dict(os.environ, PYTHONPATH=str(Path(jobs_module.__file__).parents[1]))
    result = subprocess.run([sys.executable, '-c', code, str(s.root), job, digest],
                            env=env, capture_output=True, timeout=30)
    assert result.returncode == 77, result.stderr.decode(errors='replace')
    assert (s.root / 'owned-dispatch-witness').read_text() == 'one controlled dispatch'
    assert s.ledger.report(job + '_0')[0]['state'] == 'reserved'
    with pytest.raises(ProviderError, match='unresolved'):
        fresh(s).run(job, approved=True, expected_plan_sha256=digest)
    assert not s.transport.calls


def test_real_preparation_death_keeps_review_inactive_and_other_plans_visible(setup):
    s = setup
    healthy, healthy_digest = start(s, (s.step(s.local, 0),), mode='LOCAL_ONLY')
    s.jobs.run(healthy, approved=True, expected_plan_sha256=healthy_digest)
    review = s.jobs.review((s.step(s.local, 1),), mode='LOCAL_ONLY')
    job = validate_plan(review.data)['id']
    review_file = s.root.parent / 'owned-reviewed-inputs.json'
    review_file.write_bytes(review.data)
    code = '''import os, sys
from pathlib import Path
from carr_library.provider_jobs import ProviderJobs, ProviderReview
service = ProviderJobs(Path(sys.argv[1]))
def exit_before_first_state(*args):
 os._exit(78)
service._save_state = exit_before_first_state
service.submit(ProviderReview(Path(sys.argv[2]).read_bytes()), approved=True)
'''
    env = dict(os.environ, PYTHONPATH=str(Path(jobs_module.__file__).parents[1]))
    result = subprocess.run([sys.executable, '-c', code, str(s.root), str(review_file)],
                            env=env, capture_output=True, timeout=30)
    assert result.returncode == 78, result.stderr.decode(errors='replace')
    plan_path = s.jobs.folder / (job + '.plan.json')
    state_path = s.jobs.folder / (job + '.state.json')
    assert plan_path.read_bytes() == review.data and not state_path.exists()
    service = fresh(s)
    summaries = {row['id']: row for row in service.summaries()}
    assert summaries[healthy]['status'] == 'complete' and summaries[healthy]['completed'] == 1
    assert summaries[job]['status'] == 'attention' and summaries[job]['completed'] is None
    assert summaries[job]['state_available'] is False
    assert summaries[job]['inactive_reason'] == jobs_module.MISSING_PROGRESS
    plan, state = service.load(job, allow_missing_state=True)
    assert json_bytes(plan) == review.data and state is None
    for action in (lambda: service.load(job),
                   lambda: service.run(job, approved=True, expected_plan_sha256=review.fingerprint)):
        with pytest.raises(ProviderError, match='no progress record'):
            action()
    # Full backup's typed validator accepts the original partial review, but
    # neither listing, inspection nor refusal manufactures a progress record.
    validate_state_tree(None, s.root)
    assert plan_path.read_bytes() == review.data and not state_path.exists()
    assert not service.history.ledger.report(job + '_0')
    assert len(s.transport.calls) == 1


def test_completed_response_retained_before_export_failure_is_recovered_without_call(setup, monkeypatch):
    s = setup
    job, digest = start(s)
    original = jobs_module.publish_artifact
    monkeypatch.setattr(jobs_module, 'publish_artifact', lambda *a, **k: (_ for _ in ()).throw(OSError('owned full disk')))
    with pytest.raises(OSError):
        s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.transport.calls) == 1
    assert s.jobs.history.artifact(job + '_0') == b'Result for local'
    monkeypatch.setattr(jobs_module, 'publish_artifact', original)
    assert fresh(s).run(job, approved=True, expected_plan_sha256=digest)['status'] == 'complete'
    assert [c[0] for c in s.transport.calls] == ['local', 'remote']


def test_private_retention_failure_preserves_raw_and_public_output_without_claiming_success(setup, monkeypatch):
    s = setup
    job, digest = start(s)
    original = s.jobs.history._write
    writes = []
    def private_disk_full(value):
        writes.append(True)
        if len(writes) > 1:
            raise OSError('synthetic private journal volume is full')
        return original(value)
    monkeypatch.setattr(s.jobs.history, '_write', private_disk_full)
    with pytest.raises(ProviderError, match='private result history could not be saved') as caught:
        s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.transport.calls) == 1
    assert s.step(s.local, 0).output.read_bytes() == b'Result for local'
    raw_copy, = s.root.parent.glob('.provider-recovery-*.response')
    assert sha256(raw_copy.read_bytes()).hexdigest() == s.ledger.report(job + '_0')[0]['output_sha256']
    assert str(raw_copy) in str(caught.value) and str(s.step(s.local, 0).output) in str(caught.value)
    assert s.jobs.load(job)[1]['status'] == 'attention'
    assert s.jobs.load(job)[1]['completed'] == []
    assert not s.step(s.remote, 1).output.exists()
    # Journal writes work again; recover the already retained exact response,
    # verify the original public output, and send only the never-started step.
    monkeypatch.setattr(s.jobs.history, '_write', original)
    assert fresh(s).run(job, approved=True, expected_plan_sha256=digest)['status'] == 'complete'
    assert [c[0] for c in s.transport.calls] == ['local', 'remote']


def test_response_type_keeps_raw_when_every_private_result_write_fails(setup, monkeypatch):
    from carr_library import provider_history as history_module
    s = setup
    request = ProviderRequest('llm', 'exact recoverable response')
    approval = JobApproval('standalone', s.local.fingerprint, (request.fingerprint(s.local),),
                           mode='LOCAL_ONLY', allow_loopback=True)
    original = history_module.atomic_write
    def deny_result(path, raw, **options):
        if Path(path).suffix in ('.raw', '.result'):
            raise PermissionError('synthetic private result volume unavailable')
        return original(path, raw, **options)
    monkeypatch.setattr(history_module, 'atomic_write', deny_result)
    response = s.jobs.history.perform(s.gateway, s.local, request, approval=approval,
        operation_id='standalone-operation', estimated_micros=0, output=s.root.parent / 'standalone.txt')
    assert response.retention_warning and response.raw and response.recovery_path
    assert Path(response.recovery_path).read_bytes() == response.raw
    assert 'Result for local' not in repr(response)
    assert s.ledger.report('standalone')[0]['state'] == 'complete'
    assert len(s.transport.calls) == 1


@pytest.mark.parametrize('kind', ['raw', 'result'])
def test_tampered_retained_result_never_allows_replay(setup, kind):
    s = setup
    job, digest = start(s)
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    raw, artifact = result_names(job + '_0')
    (s.jobs.folder / (raw if kind == 'raw' else artifact)).write_bytes(b'changed retained result')
    with pytest.raises(ProviderError, match='no longer matches'):
        fresh(s).run(job, approved=True, expected_plan_sha256=digest)
    with pytest.raises(ValueError, match='differs'):
        validate_state_tree(None, s.root)
    assert len(s.transport.calls) == 2


def test_copied_history_and_results_remain_readable_without_transferring_permission(setup):
    s = setup
    job, digest = start(s)
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    for output in (s.step(s.local, 0).output, s.step(s.remote, 1).output):
        output.unlink()
    target = s.root.parent / 'restored'
    shutil.copytree(s.root, target)
    copied = ProviderJobs(target, gateway=ProviderGateway(BudgetLedger(target / 'api-operations.sqlite'),
                                                          transport=s.transport))
    validate_state_tree(None, target)
    assert all(not row['original_ledger'] and not row['can_reconcile'] for row in copied.history.records())
    assert copied.history.artifact(job + '_0') == b'Result for local'
    publish_artifact(target, s.root.parent / 'recovered.txt', copied.history.artifact(job + '_1'))
    assert (s.root.parent / 'recovered.txt').read_text() == 'Result for remote'
    with pytest.raises(ProviderError, match='moved or restored'):
        copied.run(job, approved=True, expected_plan_sha256=digest)
    assert len(s.transport.calls) == 2


def test_history_is_nonsecret_and_predispatch_failure_cannot_reserve(setup, monkeypatch):
    s = setup
    job, digest = start(s)
    monkeypatch.setattr(s.jobs.history, '_write', lambda value: (_ for _ in ()).throw(OSError('owned write failure')))
    with pytest.raises(OSError):
        s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    assert not s.transport.calls and s.ledger.report(job + '_0') == []
    monkeypatch.undo()
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    raw = s.jobs.history.path.read_bytes()
    assert b'synthetic-key-not-a-vendor-key' not in raw and b'url-api-' not in raw
    assert b'Exact selected task' not in raw and b'credential_ref' not in raw
    validate_history(raw)


def test_snapshot_guards_refuse_active_plan_and_retain_all_completed_artifacts(setup):
    s = setup
    job, digest = start(s)
    with s.jobs.history.execution_guard():
        with pytest.raises(RuntimeError, match='provider job or history update is active'):
            with snapshot_guard(s.root):
                pass
    s.jobs.run(job, approved=True, expected_plan_sha256=digest)
    with snapshot_guard(s.root):
        paths = state_paths(s.root)
        validate_state_tree(None, s.root)
    assert len(paths) == 7  # plan, state, history, two raw + two decoded outputs
    assert all('api-connections' not in str(p) and 'api-operations' not in str(p) for p in paths)


def wave_bytes():
    target = BytesIO()
    with wave.open(target, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x01' * 160)
    return target.getvalue()


def test_canonical_audio_and_ocr_codec_preserve_exact_fingerprints_and_rights(setup):
    from carr_library.provider_audio import AudioSample, ProviderAudioRequest
    from carr_library.provider_media import OcrRequest
    s = setup
    picture = BytesIO()
    with Image.new('RGB', (4, 3), 'white') as image:
        image.save(picture, format='PNG')
    requests = [ProviderAudioRequest('transcription', (AudioSample('sample-001.wav', wave_bytes()),), True),
        ProviderAudioRequest('voice_cloning', (AudioSample('sample-001.wav', wave_bytes()),), True, 'Authorized voice'),
        OcrRequest('page.png', 'image/png', picture.getvalue())]
    for request in requests:
        packed = pack_request(request)
        restored = unpack_request(json.loads(json_bytes(packed)))
        assert type(restored) is type(request)
        assert restored == request
        assert restored.fingerprint(s.local) == request.fingerprint(s.local)
    packed = pack_request(requests[0])
    packed['value']['rights_confirmed'] = False
    with pytest.raises(ProviderError):
        unpack_request(packed)


def test_tampered_payload_or_operation_is_refused_before_restart(setup):
    s = setup
    job, digest = start(s)
    path = s.jobs.folder / (job + '.plan.json')
    value = json.loads(path.read_bytes())
    value['steps'][0]['request']['value']['text'] = 'unreviewed replacement'
    path.write_bytes(json_bytes(value))
    with pytest.raises(ProviderError):
        fresh(s).run(job, approved=True, expected_plan_sha256=digest)
    assert not s.transport.calls


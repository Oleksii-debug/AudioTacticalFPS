"""Translation admission/continuation with a real SQLite reservation ledger.

The gateway, source authorization, language inventory and job-store adapter
are controlled. No model or external endpoint is invoked.
"""
from contextlib import nullcontext
from dataclasses import asdict
from hashlib import sha256
import json
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.assistant import translation as mod
from carr_library.providers import BudgetLedger, JobApproval, ProviderProfile, ProviderError

IDENTITY = 'a' * 32
LOCAL = 'libretranslate-local'
BASIC = 'google-translation-v2'
ADVANCED = 'google-translation-v3'
PROVIDERS = (LOCAL, BASIC, ADVANCED)
DIRECTIONS = (('en', 'uk'), ('uk', 'en'))
PARTS = ('Anna, 17 — Київ. “A bank.”', '\n\n', '第二部分: 42, ґрунт, €5.', '\n', 'Final section — 2026.')
MASK = (True, False, True, False, True)


def profile_for(provider):
    if provider == LOCAL:
        return ProviderProfile('p', 'Test local', provider, 'http://127.0.0.1:5000', 'fixture', ('translation',), local=True)
    endpoint, model = (('https://translation.googleapis.com/language/translate/v2', 'nmt') if provider == BASIC else
                       ('https://translation.googleapis.com/v3/projects/123/locations/global', 'general/nmt'))
    return ProviderProfile('p', 'Test remote', provider, endpoint, model, ('translation',), 'url-api-' + 'b'*32)


def catalog(provider):
    if provider == LOCAL:
        return [{'language':'en','name':'English','targets':['uk']}, {'language':'uk','name':'Українська','targets':['en']}]
    rows = [{'language':'en','name':'English'}, {'language':'uk','name':'Українська'}]
    if provider == ADVANCED:
        for row in rows:
            row.update(source=True, target=True)
    return rows


def digest(rows):
    return mod.text_hash(mod.canonical(list(rows)))


def job_profile(profile):
    return json.loads(json.dumps(asdict(profile)))


class JsonStore:
    """Durable synthetic store; the production TranslationStore is not substituted in claims."""
    def __init__(self, path):
        self.path = path
        self.history = []

    def lock(self, identity):
        assert identity == IDENTITY
        return nullcontext()

    def load(self, identity):
        assert identity == IDENTITY
        return json.loads(self.path.read_text(encoding='utf-8'))

    def save(self, value):
        temp = self.path.with_suffix('.tmp')
        payload = mod.canonical(value)
        temp.write_text(payload, encoding='utf-8')
        temp.replace(self.path)
        self.history.append(json.loads(payload))


class Request:
    def __init__(self, chunk, source, target):
        self.fields = [chunk, source, target]

    def fingerprint(self, profile):
        return mod.text_hash(mod.canonical([profile.fingerprint, *self.fields]))


def scenario(tmp_path, monkeypatch, provider, source, target):
    profile = profile_for(provider)
    rows = catalog(provider)
    state = SimpleNamespace(rows=rows, profile=profile, calls=[], stop=Event(), failure=None)
    ledger_path = tmp_path / 'api-operations.sqlite'
    store_path = tmp_path / 'job.json'
    request_hashes = tuple(Request(part, source, target).fingerprint(profile) for part, remote in zip(PARTS,MASK) if remote)
    estimate = 0 if provider == LOCAL else 7
    approval = JobApproval(IDENTITY, profile.fingerprint, request_hashes, budget_micros=3*estimate,
                           max_calls=3, mode='LOCAL_ONLY' if provider == LOCAL else 'APPROVED_REMOTE', allow_loopback=provider == LOCAL)
    monkeypatch.setattr(mod, 'job_parts', lambda job: (PARTS, MASK))
    monkeypatch.setattr(mod, 'approval_from_dict', lambda data: approval)
    monkeypatch.setattr(mod, 'is_advanced_job', lambda job: provider == ADVANCED)
    monkeypatch.setattr(mod, 'translation_request', lambda p, chunk, source, target, **kw: Request(chunk, source, target))
    def decode(request, raw, *, profile):
        result = {'text':raw.decode('utf-8'), 'detected_source':None}
        if provider == ADVANCED:
            result.update(reported_model='projects/123/locations/global/models/general/nmt', glossary='')
        return result
    monkeypatch.setattr(mod, 'decode_translation_response', decode)
    def service():
        obj = mod.TranslationService.__new__(mod.TranslationService)
        obj.root = tmp_path
        obj.jobs = JsonStore(store_path)
        obj._current_profile = lambda p: state.profile if p.fingerprint == state.profile.fingerprint else (_ for _ in ()).throw(PermissionError('profile changed'))
        obj.languages = lambda p: tuple(state.rows)
        obj._verify_structure_sources = lambda *a, **k: None
        ledger = BudgetLedger(ledger_path)
        def perform(p, request, *, approval, operation_id, estimated_micros, cancelled):
            assert request.fingerprint(p) in approval.request_hashes
            ledger.reserve(operation_id, approval, request.fingerprint(p), estimated_micros)
            if state.failure == 'unsent':
                ledger.cancel_before_send(operation_id)
                state.stop.set()
                raise ProviderError('cancelled before send')
            state.calls.append(operation_id)
            if state.failure == 'uncertain':
                ledger.finish(operation_id)
                state.stop.set()
                raise ProviderError('uncertain request')
            raw = ('DERIVATIVE: ' + request.fields[0]).encode('utf-8')
            ledger.finish(operation_id, output_sha256=sha256(raw).hexdigest())
            return raw
        obj.gateway = SimpleNamespace(ledger=ledger, perform=perform)
        return obj
    state.open = service
    obj = service()
    obj.jobs.save({'id':IDENTITY,'title':'Synthetic long batch','status':'queued','pending':None,'receipts':[],
        'approval':{},'source_language':source,'target_language':target,'library_root':str(tmp_path),
        'ledger_identity':obj._ledger_identity(),'profile':job_profile(profile),'language_catalog_sha256':digest(rows),
        'source_text':''.join(PARTS),'source_sha256':mod.text_hash(''.join(PARTS)),
        'allocations':[estimate if m else None for m in MASK], 'glossary':''})
    return state, obj


@pytest.mark.parametrize('provider',[BASIC,ADVANCED])
@pytest.mark.parametrize('source,target',DIRECTIONS)
@pytest.mark.parametrize('change',['missing','changed_name','reversed','removed_target'])
def test_remote_catalog_change_blocks_before_any_reservation(tmp_path, monkeypatch, provider, source,target,change):
    s,obj = scenario(tmp_path,monkeypatch,provider,source,target)
    if change == 'missing': s.rows = []
    elif change == 'changed_name': s.rows[0]['name'] += ' revised'
    elif change == 'reversed': s.rows.reverse()
    else: s.rows = [row for row in s.rows if row['language'] != target]
    with pytest.raises(ValueError,match='inventory changed'):
        obj.resume(IDENTITY)
    assert s.calls == [] and obj.gateway.ledger.report(IDENTITY) == []
    assert obj.jobs.load(IDENTITY)['pending'] is None


@pytest.mark.parametrize('source,target',DIRECTIONS)
@pytest.mark.parametrize('flag',['source','target'])
def test_advanced_direction_flags_are_checked_even_when_hash_matches(tmp_path,monkeypatch,source,target,flag):
    s,obj = scenario(tmp_path,monkeypatch,ADVANCED,source,target)
    selected = source if flag == 'source' else target
    next(row for row in s.rows if row['language']==selected)[flag] = False
    job=obj.jobs.load(IDENTITY); job['language_catalog_sha256']=digest(s.rows); obj.jobs.save(job)
    with pytest.raises(ValueError,match='source/target pair'):
        obj.resume(IDENTITY)
    assert not s.calls and not obj.gateway.ledger.report(IDENTITY)


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('source,target',DIRECTIONS)
def test_resume_preserves_completed_chunks_and_exact_sqlite_reservations(tmp_path,monkeypatch,provider,source,target):
    s,obj = scenario(tmp_path,monkeypatch,provider,source,target)
    def progress(done,total,label):
        if done == 3: s.stop.set()
    assert obj.resume(IDENTITY,cancelled=s.stop.is_set,progress=progress)['status']=='paused'
    saved=obj.jobs.load(IDENTITY); first=saved['receipts']; first_hash=mod.text_hash(mod.canonical(first))
    assert len(first)==3 and s.calls==[IDENTITY+'_0',IDENTITY+'_2']
    assert first[1]['text']=='\n\n' and first[1]['operation_id'] is None
    assert saved['pending'] is None
    s.stop.clear(); obj=s.open()
    assert obj.resume(IDENTITY)['status']=='complete'
    final=obj.jobs.load(IDENTITY)
    assert mod.text_hash(mod.canonical(final['receipts'][:3]))==first_hash
    assert final['source_text']==''.join(PARTS) and final['source_sha256']==saved['source_sha256']
    assert s.calls==[IDENTITY+'_0',IDENTITY+'_2',IDENTITY+'_4']
    report=obj.charge_report(IDENTITY)
    assert [row['state'] for row in report['operations']]==['complete']*3
    assert sum(row['estimate_micros'] for row in report['operations'])==(0 if provider==LOCAL else 21)
    assert obj.resume(IDENTITY)['status']=='complete' and len(s.calls)==3


@pytest.mark.parametrize('provider',PROVIDERS)
@pytest.mark.parametrize('source,target',DIRECTIONS)
def test_changed_inventory_after_first_receipt_preserves_it_and_stops(tmp_path,monkeypatch,provider,source,target):
    s,obj=scenario(tmp_path,monkeypatch,provider,source,target)
    def progress(done,total,label):
        if done==1: s.rows[0]['name']+=' changed'
    with pytest.raises(ValueError,match='inventory changed'):
        obj.resume(IDENTITY,progress=progress)
    job=obj.jobs.load(IDENTITY)
    assert job['status']=='attention' and job['pending'] is None
    assert s.calls==[IDENTITY+'_0'] and len(obj.gateway.ledger.report(IDENTITY))==1
    assert job['receipts'][0]['translation_sha256']==mod.text_hash('DERIVATIVE: '+PARTS[0])


@pytest.mark.parametrize('source,target',DIRECTIONS)
@pytest.mark.parametrize('failure',['unsent','uncertain'])
def test_local_real_ledger_distinguishes_unsent_from_uncertain(tmp_path,monkeypatch,source,target,failure):
    s,obj=scenario(tmp_path,monkeypatch,LOCAL,source,target)
    s.failure=failure
    if failure=='unsent':
        assert obj.resume(IDENTITY,cancelled=s.stop.is_set)['status']=='paused'
        assert s.calls==[]
    else:
        with pytest.raises(ProviderError,match='uncertain'):
            obj.resume(IDENTITY,cancelled=s.stop.is_set)
        assert s.calls==[IDENTITY+'_0']
    row=obj.gateway.ledger.report(IDENTITY)[0]
    assert row['state']==('cancelled_before_send' if failure=='unsent' else 'uncertain') and row['estimate_micros']==0
    s.failure=None;s.stop.clear();obj=s.open()
    if failure=='unsent':
        assert obj.resume(IDENTITY)['status']=='complete' and len(s.calls)==3
    else:
        with pytest.raises(ProviderError,match='not retried'):
            obj.resume(IDENTITY)
        assert len(s.calls)==1


@pytest.mark.parametrize('provider',PROVIDERS)
def test_cost_report_distinguishes_zero_reservation_from_unverified_bill(tmp_path,monkeypatch,provider):
    s,obj=scenario(tmp_path,monkeypatch,provider,'uk','en')
    report=obj.charge_report(IDENTITY)
    if provider==LOCAL:
        assert report['job']['billed_cost']=='zero remote reservation; runtime operating costs not measured'
        assert report['qualification']=='zero remote reservation; local runtime operating costs not measured'
    else:
        assert report['job']['billed_cost']=='unknown; local amounts are reservations only'
        assert report['qualification']=='local reservations and response hashes, not independently verified provider bills'
    assert s.calls==[]

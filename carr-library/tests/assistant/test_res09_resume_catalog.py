"""Resume preflight with real SQLite ledger and controlled local catalog/job store.

The synthetic accepted text is not model output; this checks direction and
recovery contracts, not translation quality or live server/model identity.
"""
from contextlib import nullcontext
from dataclasses import asdict
from types import SimpleNamespace
import json

import pytest
from carr_library.assistant import translation as mod
from carr_library.providers import BudgetLedger, JobApproval, ProviderProfile

ID = 'e' * 32
LOCAL = 'libretranslate-local'
PARTS = ('Олена, 17 — Kyiv. “Bank”, берег, банк.', '\n```python\nprint(17)\n```\n')
MASK = (True, False)


class Store:
    def __init__(self, path):
        self.path = path

    def lock(self, identity):
        assert identity == ID
        return nullcontext()

    def load(self, identity):
        assert identity == ID
        return json.loads(self.path.read_text(encoding='utf-8'))

    def save(self, value):
        temp = self.path.with_suffix('.tmp')
        temp.write_text(mod.canonical(value), encoding='utf-8')
        temp.replace(self.path)


def catalog():
    return [dict(language='uk', name='Українська', targets=['en']),
            dict(language='en', name='English', targets=['uk']),
            dict(language='de', name='Deutsch', targets=[])]


def fixture(tmp_path, monkeypatch, source, target, detected):
    profile = ProviderProfile('local', 'Synthetic local', LOCAL,
                              'http://127.0.0.1:5000', 'fixture', ('translation',), local=True)
    rows = catalog()
    ledger = BudgetLedger(tmp_path / 'api-operations.sqlite')
    request_hash = mod.text_hash('approved synthetic request')
    response_hash = mod.text_hash('synthetic response')
    approval = JobApproval(ID, profile.fingerprint, (request_hash,), max_calls=1, allow_loopback=True)
    operation = ID + '_0'
    ledger.reserve(operation, approval, request_hash, 0)
    ledger.finish(operation, output_sha256=response_hash)
    monkeypatch.setattr(mod, 'job_parts', lambda job: (PARTS, MASK))
    monkeypatch.setattr(mod, 'approval_from_dict', lambda data: approval)
    monkeypatch.setattr(mod, 'is_advanced_job', lambda job: False)
    obj = mod.TranslationService.__new__(mod.TranslationService)
    obj.root = tmp_path
    obj.jobs = Store(tmp_path / 'job.json')
    obj._current_profile = lambda p: profile
    state = SimpleNamespace(rows=rows, reads=0, calls=0)
    def languages(p):
        state.reads += 1
        return tuple(state.rows)
    def perform(*args, **kwargs):
        state.calls += 1
        pytest.fail('A confirmed translation must never be repeated.')
    obj.languages = languages
    obj.gateway = SimpleNamespace(ledger=ledger, perform=perform)
    obj.jobs.save(dict(schema=mod.LOCAL_SCHEMA, glossary='', id=ID, title='Synthetic restart', status='paused', pending=None,
                       profile=json.loads(json.dumps(asdict(profile))), library_root=str(tmp_path),
                       ledger_identity=obj._ledger_identity(), approval={}, allocations=[0,None],
                       source_language=source, target_language=target, source_text=''.join(PARTS),
                       source_sha256=mod.text_hash(''.join(PARTS)),
                       language_catalog_sha256=mod.text_hash(mod.canonical(rows)),
                       receipts=[dict(index=0, text='Synthetic derivative',
                                      source_sha256=mod.text_hash(PARTS[0]),
                                      translation_sha256=mod.text_hash('Synthetic derivative'),
                                      detected_source=detected, operation_id=operation,
                                      request_hash=request_hash, response_sha256=response_hash)]))
    return obj, state


def assert_unchanged(obj, state, saved, operations):
    assert obj.jobs.load(ID) == saved
    assert obj.gateway.ledger.report(ID) == operations
    assert state.calls == 0


@pytest.mark.parametrize('source,target',[('uk','en'),('en','uk')])
@pytest.mark.parametrize('change',['missing','changed_name','reordered','removed_pair'])
def test_catalog_changes_block_literal_only_tail(tmp_path,monkeypatch,source,target,change):
    obj,state = fixture(tmp_path,monkeypatch,source,target,None)
    saved, operations = obj.jobs.load(ID), obj.gateway.ledger.report(ID)
    if change == 'missing': state.rows=[]
    elif change == 'changed_name': state.rows[0]['name'] += ' revised'
    elif change == 'reordered': state.rows.reverse()
    else: next(row for row in state.rows if row['language']==source)['targets']=[]
    with pytest.raises(ValueError,match='inventory changed'):
        obj.resume(ID)
    assert_unchanged(obj,state,saved,operations)


@pytest.mark.parametrize('source,target',[('uk','en'),('en','uk'),('auto','en')])
def test_hash_alone_is_not_direction_authority(tmp_path,monkeypatch,source,target):
    obj,state=fixture(tmp_path,monkeypatch,source,target,'uk' if source=='auto' else None)
    for row in state.rows: row['targets']=[]
    saved=obj.jobs.load(ID)
    saved['language_catalog_sha256']=mod.text_hash(mod.canonical(state.rows))
    obj.jobs.save(saved)
    operations=obj.gateway.ledger.report(ID)
    with pytest.raises(ValueError,match='direction'):
        obj.resume(ID)
    assert_unchanged(obj,state,saved,operations)


@pytest.mark.parametrize('source,target,detected',[
    ('auto','en',None),('auto','en','en'),('auto','en','de'),('auto','en','zz'),
    ('auto','uk',None),('auto','uk','uk'),('auto','uk','de'),('auto','uk','zz'),
    ('uk','en','uk'),('en','uk','en'),
])
def test_prior_detection_must_match_reviewed_direction(tmp_path,monkeypatch,source,target,detected):
    obj,state=fixture(tmp_path,monkeypatch,source,target,detected)
    saved,operations=obj.jobs.load(ID),obj.gateway.ledger.report(ID)
    with pytest.raises(ValueError,match='accepted local receipt'):
        obj.resume(ID)
    assert_unchanged(obj,state,saved,operations)


@pytest.mark.parametrize('source,target,detected',[('uk','en',None),('en','uk',None),
                                                    ('auto','en','uk'),('auto','uk','en')])
def test_valid_receipt_resumes_exact_literal_tail_without_replay(tmp_path,monkeypatch,source,target,detected):
    obj,state=fixture(tmp_path,monkeypatch,source,target,detected)
    saved,operations=obj.jobs.load(ID),obj.gateway.ledger.report(ID)
    assert obj.resume(ID)['status']=='complete'
    final=obj.jobs.load(ID)
    assert final['source_text']==saved['source_text']
    assert final['source_sha256']==saved['source_sha256']
    assert final['receipts'][0]==saved['receipts'][0]
    assert final['receipts'][1]['text']==PARTS[1]
    assert final['receipts'][1]['operation_id'] is None
    assert state.calls==0 and obj.gateway.ledger.report(ID)==operations
    # Already complete jobs remain inspectable without a live catalog.
    state.rows=[]
    reads=state.reads
    assert obj.resume(ID)['status']=='complete' and state.reads==reads


def test_ledger_disagreement_still_blocks_before_catalog_admission(tmp_path,monkeypatch):
    obj,state=fixture(tmp_path,monkeypatch,'auto','en','uk')
    job=obj.jobs.load(ID)
    job['receipts'][0]['response_sha256']='f'*64
    obj.jobs.save(job)
    operations=obj.gateway.ledger.report(ID)
    with pytest.raises(PermissionError,match='ledger'):
        obj.resume(ID)
    assert_unchanged(obj,state,job,operations)
    assert state.reads==0


def test_unresolved_request_retains_priority_over_changed_catalog(tmp_path,monkeypatch):
    obj,state=fixture(tmp_path,monkeypatch,'uk','en',None)
    job=obj.jobs.load(ID)
    prior=job['receipts'].pop()
    # Model a crash after a durable provider receipt but before saving output.
    job['pending']=dict(index=0,operation_id=prior['operation_id'])
    obj.jobs.save(job)
    monkeypatch.setattr(mod,'translation_request',lambda *a,**k:
                        SimpleNamespace(fingerprint=lambda p:prior['request_hash']))
    state.rows=[]
    operations=obj.gateway.ledger.report(ID)
    with pytest.raises(mod.ProviderError,match='not retried'):
        obj.resume(ID)
    assert_unchanged(obj,state,job,operations)
    assert state.reads==0

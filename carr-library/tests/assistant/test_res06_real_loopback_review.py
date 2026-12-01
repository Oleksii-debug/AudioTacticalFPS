"""Actual loopback TCP and SQLite receipt; synthetic model, detached review only."""
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
from threading import Thread
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.assistant.models import Scope
from carr_library.assistant.planner import preview
from carr_library.assistant.service import AssistantService
from carr_library.assistant.validation import validate_arguments
from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile


SCRIPT = 'А: Що сталося?\nБ: Nothing happened.\n[pause 1]'
GOAL = 'Prepare a separate editable bilingual scene.'


class ReviewService(AssistantService):
    # Deliberately omit LibraryApp and all rendering/dispatch dependencies.
    # The real proposal path calls this boundary with a typed, inert Plan.
    def __init__(self):
        self.validated = []

    def validate(self, plan):
        for step in plan.steps:
            validate_arguments(step)
        self.validated.append(plan.digest)

    def submit(self, *args, **kwargs):
        raise AssertionError('A proposal must never submit a job.')

    def resume(self, *args, **kwargs):
        raise AssertionError('A proposal must never resume a job.')


@pytest.fixture
def endpoint(monkeypatch, tmp_path):
    raw_dns = socket.getaddrinfo
    def loopback_only(host, *args, **kwargs):
        assert host == '127.0.0.1', 'External resolution is forbidden in this test.'
        return raw_dns(host, *args, **kwargs)
    monkeypatch.setattr(socket, 'getaddrinfo', loopback_only)
    e = SimpleNamespace(calls=[], status=200, document={'schema':'carr-assistant-plan/1',
        'summary':'Review', 'steps':[{'tool':'audio.plan','arguments':{'text':SCRIPT,
        'input_kind':'script','voice_ids':['sapi5:fixture'],'language':'uk'}}]})
    def body():
        inner = e.document if isinstance(e.document, str) else json.dumps(e.document, ensure_ascii=False)
        return json.dumps({'choices':[{'index':0,'finish_reason':'stop',
            'message':{'role':'assistant','content':inner}}]}, ensure_ascii=False).encode('utf-8')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            incoming = self.rfile.read(int(self.headers['Content-Length']))
            e.calls.append((self.path, dict(self.headers), json.loads(incoming)))
            raw = body()
            self.send_response(e.status)
            if e.status == 302:
                self.send_header('Location', '/never-follow')
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    e.profile = ProviderProfile('fixture','Loopback fixture','openai-compatible',
        f'http://127.0.0.1:{server.server_port}/v1','fixture-model',('llm',),local=True)
    e.ledger = BudgetLedger(tmp_path/'operations.sqlite')
    e.gateway = ProviderGateway(e.ledger)
    e.service = ReviewService()
    e.approval = JobApproval('review', e.profile.fingerprint,
        (local_plan_request(GOAL).fingerprint(e.profile),), allow_loopback=True)
    output = tmp_path/'output'
    output.mkdir()
    e.scope = Scope(output_root=output)
    e.body = body
    def request(identity='one', **kwargs):
        return propose_local_plan(e.service, e.gateway, e.profile, kwargs.pop('goal', GOAL), e.scope,
            approval=kwargs.pop('approval', e.approval), operation_id=identity, **kwargs)
    e.request = request
    try:
        yield e
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_real_http_review_edit_and_receipt(endpoint, tmp_path):
    e = endpoint
    source = tmp_path/'private.txt'
    source.write_text('NOT FOR MODEL', encoding='utf-8')
    original = source.read_bytes()
    proposal = e.request()
    assert proposal.steps[0].tool == 'audio.plan' and e.service.validated == [proposal.digest]
    path, headers, wire = e.calls[0]
    assert path == '/v1/chat/completions' and wire['model'] == 'fixture-model' and wire['stream'] is False
    assert 'Authorization' not in headers and 'NOT FOR MODEL' not in json.dumps(wire)
    assert wire['messages'] == [{'role':'user','content':local_plan_request(GOAL).text}]
    draft = {key:value for key,value in proposal.to_dict().items() if key != 'scope'}
    draft['steps'][0]['arguments']['text'] = SCRIPT.replace('Nothing happened.', 'Everything is fine.')
    reviewed = preview(json.dumps(draft, ensure_ascii=False), e.scope)
    assert reviewed.digest != proposal.digest and proposal.steps[0].arguments['text'] == SCRIPT
    assert source.read_bytes() == original and not list(e.scope.output_root.iterdir())
    row, = e.ledger.report('review')
    assert row['state'] == 'complete' and row['estimate_micros'] == 0
    assert row['output_sha256'] == sha256(e.body()).hexdigest()
    for identity in ('one','second'):
        with pytest.raises(ValueError):
            e.request(identity)
    assert len(e.calls) == 1


@pytest.mark.parametrize('bad', ['duplicate','scope','unknown'])
def test_invalid_model_proposal_never_executes(endpoint,bad):
    e = endpoint
    if bad == 'duplicate':
        e.document = '{"schema":"carr-assistant-plan/1","summary":"Review","steps":[],"steps":[{"tool":"library.list"}]}'
    elif bad == 'scope':
        e.document['scope'] = {'allow_create':True}
    else:
        e.document['steps'] = [{'tool':'shell','arguments':{}}]
    with pytest.raises(ValueError):
        e.request()
    assert len(e.calls) == 1 and e.service.validated == []
    assert not list(e.scope.output_root.iterdir())
    assert e.ledger.report('review')[0]['state'] == 'complete'
    with pytest.raises(ValueError):
        e.request()
    assert len(e.calls) == 1


@pytest.mark.parametrize('status',[302,500])
def test_failed_http_does_not_repeat(endpoint,status):
    e = endpoint
    e.status = status
    with pytest.raises(ValueError):
        e.request()
    assert e.ledger.report('review')[0]['state'] == 'uncertain'
    with pytest.raises(ValueError):
        e.request()
    assert len(e.calls) == 1 and e.service.validated == []


@pytest.mark.parametrize('condition',['cancel','changed-goal','no-consent'])
def test_unapproved_or_cancelled_request_has_no_wire_call(endpoint,condition):
    e = endpoint
    kwargs = {'cancelled':lambda: True} if condition == 'cancel' else (
        {'goal':'Changed'} if condition == 'changed-goal' else {'approval':replace(e.approval,allow_loopback=False)})
    with pytest.raises((ValueError, PermissionError)):
        e.request(**kwargs)
    assert not e.calls and not e.ledger.report('review') and not e.service.validated


def test_exported_plan_arguments_are_detached_recursively():
    from carr_library.assistant.models import Plan, Step
    step = Step('audio.plan', {'script': {'roles': [{'voice':'fixture'}], 'clips':['rain.wav']}})
    plan = Plan(Scope(), (step,))
    original = plan.digest
    step.to_dict()['arguments']['script']['roles'][0]['voice'] = 'edited'
    draft = plan.to_dict()
    draft['steps'][0]['arguments']['script']['clips'].append('other.wav')
    assert plan.digest == original
    assert step.arguments['script'] == {'roles':[{'voice':'fixture'}], 'clips':['rain.wav']}

"""Local proposal authority, cancellation, and real loopback transport.

The HTTP server returns synthetic plan text, never model inference.
"""
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
from threading import Thread
from types import SimpleNamespace

import pytest
from carr_library.assistant import llm
from carr_library.assistant.models import Scope
from carr_library.assistant.service import AssistantService
from carr_library.assistant.validation import validate_arguments
from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway, ProviderProfile


GOAL = 'Prepare a separate editable scene: Привіт. Hello.'


class ReviewService(AssistantService):
    def __init__(self, root):
        self.app = SimpleNamespace(root=root)
        self.validated = []

    def validate(self, plan):
        for step in plan.steps:
            validate_arguments(step)
        self.validated.append(plan.digest)

    def submit(self, *args, **kwargs):
        raise AssertionError('A proposal cannot submit a job.')

    def resume(self, *args, **kwargs):
        raise AssertionError('A proposal cannot resume a job.')


class ObservedStore(ProfileStore):
    def __init__(self, path, profile):
        self.path, self.profile = path, profile
        self.reads = 0
        self.on_read = lambda: None

    def profiles(self):
        self.reads += 1
        self.on_read()
        return (self.profile,)


@pytest.fixture
def endpoint(monkeypatch, tmp_path):
    original_dns = socket.getaddrinfo
    def loopback_only(host, *args, **kwargs):
        assert host == '127.0.0.1'
        return original_dns(host, *args, **kwargs)
    monkeypatch.setattr(socket, 'getaddrinfo', loopback_only)
    e = SimpleNamespace(calls=[], stopped=False)
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Review first',
                'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Привіт. Hello.',
                    'voice_ids': ['sapi5:fixture'], 'language': 'uk'}}]}
    e.response = {'choices': [{'index': 0, 'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': json.dumps(document, ensure_ascii=False)}}]}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            request = self.rfile.read(int(self.headers['Content-Length']))
            e.calls.append((self.path, dict(self.headers), json.loads(request)))
            raw = json.dumps(e.response, ensure_ascii=False).encode('utf-8')
            e.response_digest = sha256(raw).hexdigest()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    e.source = root / 'original.txt'
    e.source.write_bytes(b'original must remain private')
    e.profile = ProviderProfile('fixture', 'Local fixture', 'openai-compatible',
        f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
    e.store = ObservedStore(root / 'api-connections.json', e.profile)
    e.ledger = BudgetLedger(root / 'api-operations.sqlite')
    e.gateway = ProviderGateway(e.ledger)
    e.service = ReviewService(root)
    e.scope = Scope(output_root=output)
    e.approval = JobApproval('review', e.profile.fingerprint,
        (llm.local_plan_request(GOAL).fingerprint(e.profile),), allow_loopback=True)
    def request(identity='first'):
        return llm.propose_local_plan(e.service, e.gateway, e.profile, GOAL, e.scope,
            approval=e.approval, operation_id=identity, cancelled=lambda: e.stopped,
            profile_store=e.store)
    e.request = request
    try:
        yield e
        assert e.source.read_bytes() == b'original must remain private'
        assert not list(output.iterdir())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def assert_received(e):
    assert len(e.calls) == 1
    path, headers, body = e.calls[0]
    assert path == '/v1/chat/completions'
    assert body['model'] == e.profile.model and body['stream'] is False
    assert 'Authorization' not in headers
    assert 'original must remain private' not in json.dumps(body)
    row, = e.ledger.report('review')
    assert row['state'] == 'complete' and row['estimate_micros'] == 0
    assert row['output_sha256'] == e.response_digest


@pytest.mark.parametrize('declared', ['another-model', '', None, 42, [], {}, True])
def test_contradictory_response_model_rejected(endpoint, declared):
    e = endpoint
    e.response['model'] = declared
    with pytest.raises(ValueError, match='different model'):
        e.request()
    assert_received(e)
    assert e.service.validated == []
    with pytest.raises(ValueError):
        e.request('retry')
    assert len(e.calls) == 1


@pytest.mark.parametrize('include_model', [False, True])
def test_compatible_response_remains_review_only(endpoint, include_model):
    e = endpoint
    if include_model:
        e.response['model'] = e.profile.model
    plan = e.request()
    assert_received(e)
    assert plan.scope == e.scope
    assert plan.steps[0].tool == 'audio.plan'
    assert e.service.validated == [plan.digest]
    # Two reads surround the final pre-transmission probe, one binds the
    # response, and two surround the final probe before returning the draft.
    assert e.store.reads == 5


def test_cancelled_before_profile_read(endpoint):
    e = endpoint
    e.stopped = True
    with pytest.raises(ValueError, match='cancelled'):
        e.request()
    assert e.store.reads == 0
    assert not e.calls and not e.ledger.report('review')


def test_profile_changed_during_request_construction(endpoint, monkeypatch):
    e = endpoint
    original = llm.local_plan_request
    def change(instruction, *, audio_selection=None):
        assert audio_selection is None
        request = original(instruction, audio_selection=audio_selection)
        e.store.profile = replace(e.profile, model='changed-model')
        return request
    monkeypatch.setattr(llm, 'local_plan_request', change)
    with pytest.raises(PermissionError, match='profile changed'):
        e.request()
    assert not e.calls and not e.ledger.report('review')
    assert not e.service.validated


def test_stop_after_request_construction_before_profile_read(endpoint, monkeypatch):
    e = endpoint
    original = llm.local_plan_request
    def stop(instruction, *, audio_selection=None):
        assert audio_selection is None
        request = original(instruction, audio_selection=audio_selection)
        e.stopped = True
        return request
    monkeypatch.setattr(llm, 'local_plan_request', stop)
    with pytest.raises(ValueError, match='cancelled'):
        e.request()
    assert e.store.reads == 0
    assert not e.calls and not e.ledger.report('review')


@pytest.mark.parametrize('boundary', ['wire', 'envelope', 'proposal', 'validation'])
def test_stop_after_boundary_skips_next_review_work(endpoint, monkeypatch, boundary):
    e = endpoint
    if boundary == 'wire':
        original = e.gateway.perform
        def stop(*args, **kwargs):
            result = original(*args, **kwargs)
            e.stopped = True
            return result
        monkeypatch.setattr(e.gateway, 'perform', stop)
    elif boundary == 'envelope':
        original = llm._object
        def stop(pairs):
            result = original(pairs)
            if 'choices' in result:
                e.stopped = True
            return result
        monkeypatch.setattr(llm, '_object', stop)
    elif boundary == 'proposal':
        original = llm.parse_local_proposal
        def stop(*args):
            result = original(*args)
            e.stopped = True
            return result
        monkeypatch.setattr(llm, 'parse_local_proposal', stop)
    else:
        original = e.service.validate
        def stop(plan):
            original(plan)
            e.stopped = True
        monkeypatch.setattr(e.service, 'validate', stop)
    with pytest.raises(InterruptedError, match='no assistant plan was approved'):
        e.request()
    assert_received(e)
    # Both pre-transmission reads are required. No later review revalidation
    # may occur after Stop, including the two final publication checks.
    assert e.store.reads == (2 if boundary == 'wire' else 3)
    assert len(e.service.validated) == (1 if boundary == 'validation' else 0)


def test_changed_profile_after_response_never_reaches_validation(endpoint, monkeypatch):
    e = endpoint
    original = e.gateway.perform
    def change(*args, **kwargs):
        result = original(*args, **kwargs)
        e.store.profile = replace(e.profile, model='changed-model')
        return result
    monkeypatch.setattr(e.gateway, 'perform', change)
    with pytest.raises(PermissionError, match='profile changed'):
        e.request()
    assert_received(e)
    assert e.service.validated == []


@pytest.mark.parametrize('boundary, prior_reads', [('transmission', 1), ('return', 4)])
def test_nonstopping_probe_cannot_change_profile_authority(endpoint, boundary, prior_reads):
    e = endpoint
    def cancelled():
        if e.store.reads == prior_reads:
            e.store.profile = replace(e.profile, model='changed-during-probe')
        return False
    with pytest.raises(PermissionError, match='profile changed'):
        llm.propose_local_plan(e.service, e.gateway, e.profile, GOAL, e.scope,
            approval=e.approval, operation_id='nonstopping-' + boundary,
            cancelled=cancelled, profile_store=e.store)
    assert e.store.reads == prior_reads + 1
    if boundary == 'transmission':
        assert not e.calls and not e.ledger.report('review')
        assert not e.service.validated
    else:
        assert_received(e)
        assert len(e.service.validated) == 1

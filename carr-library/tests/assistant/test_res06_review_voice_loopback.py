"""Real loopback TCP/SQLite; controlled response, planner and voice catalogue."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
import json
import socket
from threading import Thread
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.assistant.models import Scope
from carr_library.assistant.validation import validate_arguments
from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile
from tests.assistant.test_res06_review_voice_binding import setup, voice, VOICE, ReviewService


@pytest.mark.parametrize('case', ['bind-language', 'unknown-voice', 'missing-asset', 'editable-asset'])
def test_loopback_proposal_respects_shared_review(tmp_path, monkeypatch, case):
    selected = 'fixture:unknown' if case == 'unknown-voice' else VOICE
    clips = (SimpleNamespace(asset='missing.wav'),) if case in ('missing-asset', 'editable-asset') else ()
    adapter, _, _, output, _ = setup(tmp_path, monkeypatch, [voice()], selected=selected, clips=clips)
    service = ReviewService(adapter)
    validate = service.validate
    def checked(plan):
        for step in plan.steps:
            validate_arguments(step)
        validate(plan)
    service.validate = checked
    args = {'text': 'А: Привіт.\nБ: Hello.', 'voice_ids': [selected], 'input_kind': 'script'}
    if case != 'bind-language':
        args['language'] = 'uk'
    tool = 'audio.plan' if case in ('bind-language', 'editable-asset') else 'audio.produce'
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Review only',
                'steps': [{'tool': tool, 'arguments': args}]}
    raw = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0, 'finish_reason': 'stop',
                     'message': {'role': 'assistant', 'content': json.dumps(document)}}]}).encode()
    original = tmp_path / 'original.txt'
    original.write_bytes(b'unchanged private source')
    calls = []
    real_dns = socket.getaddrinfo
    def only_loopback(host, *a, **kw):
        assert host == '127.0.0.1'
        return real_dns(host, *a, **kw)
    monkeypatch.setattr(socket, 'getaddrinfo', only_loopback)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass
        def do_POST(self):
            calls.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        try:
            profile = ProviderProfile('fixture', 'Loopback fixture', 'openai-compatible',
                f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
            ledger = BudgetLedger(tmp_path / 'operations.sqlite')
            gateway = ProviderGateway(ledger)
            goal = 'Prepare a separate bilingual scene for review.'
            approval = JobApproval('review', profile.fingerprint,
                (local_plan_request(goal).fingerprint(profile),), allow_loopback=True)
            def request():
                return propose_local_plan(service, gateway, profile, goal, Scope(output_root=output),
                                          approval=approval, operation_id='one')
            if case in ('unknown-voice', 'missing-asset'):
                with pytest.raises(ValueError, match='available, unambiguous local voice|Audio Studio'):
                    request()
            else:
                plan = request()
                assert plan.steps[0].arguments == {**args, 'language': 'uk'}
                assert plan.steps[0].tool == 'audio.plan'
            assert len(calls) == 1
            path, wire = calls[0]
            assert path == '/v1/chat/completions' and wire['model'] == 'fixture-model' and wire['stream'] is False
            assert 'unchanged private source' not in json.dumps(wire)
            assert original.read_bytes() == b'unchanged private source' and not list(output.iterdir())
            row, = ledger.report('review')
            assert row['state'] == 'complete' and row['estimate_micros'] == 0
            assert row['output_sha256'] == sha256(raw).hexdigest()
            with pytest.raises(ValueError):
                request()
            assert len(calls) == 1
        finally:
            server.shutdown()
            thread.join(timeout=3)

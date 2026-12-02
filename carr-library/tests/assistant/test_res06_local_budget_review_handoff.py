"""Synthetic loopback replies must cross the actual review-only proposal boundary."""
import json
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.assistant.models import Scope
from carr_library.assistant.service import AssistantService
from carr_library.assistant.validation import validate_arguments
from carr_library.providers import (BudgetLedger, JobApproval, ProviderError,
                                    ProviderGateway, ProviderProfile)


LIMIT = 4 * 1024 * 1024


@pytest.mark.parametrize('framing', ['length', 'close', 'chunked'])
@pytest.mark.parametrize('case', ['valid', 'object', 'delta', 'audio', 'tool_call_id',
                                  'text', 'oversized'])
def test_local_http_review_preserves_original_and_never_approves(tmp_path, framing, case):
    root = tmp_path / 'library'
    output = tmp_path / 'output'
    root.mkdir()
    output.mkdir()
    source = root / 'source.txt'
    original = 'Незмінне джерело. Original.'.encode()
    source.write_bytes(original)
    proposed = {'schema': 'carr-assistant-plan/1', 'summary': 'Local review',
                'steps': [{'tool': 'audio.plan', 'arguments': {'text': 'Привіт. Hello.'}}]}
    message = {'role': 'assistant', 'content': json.dumps(proposed, ensure_ascii=False)}
    choice = {'index': 0, 'finish_reason': 'stop', 'message': message}
    document = {'object': 'chat.completion', 'model': 'fixture-model', 'choices': [choice]}
    if case == 'object':
        document['object'] = 'chat.completion.chunk'
    elif case == 'delta':
        choice['delta'] = {'content': 'Partial fragment'}
    elif case == 'audio':
        message['audio'] = {'id': 'not-a-review'}
    elif case == 'tool_call_id':
        message['tool_call_id'] = 'not-a-review'
    elif case == 'text':
        choice['text'] = 'Conflicting completion'
    elif case == 'oversized':
        document['padding'] = 'x' * LIMIT
    data = json.dumps(document, ensure_ascii=False).encode()
    calls = []
    reviewed = []

    class Service(AssistantService):
        def __init__(self):
            self.app = SimpleNamespace(root=root)
            self.production = None
            self.validation_cancelled = lambda: False

        def validate(self, plan, *, cancelled=lambda: False):
            assert not cancelled()
            for step in plan.steps:
                validate_arguments(step)
            reviewed.append(plan)

        def submit(self, *args, **kwargs):
            pytest.fail('A local model response cannot submit a job.')

        def run(self, *args, **kwargs):
            pytest.fail('A local model response cannot execute a job.')

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            if framing == 'length':
                self.send_header('Content-Length', str(len(data)))
            elif framing == 'chunked':
                self.send_header('Transfer-Encoding', 'chunked')
            else:
                self.send_header('Connection', 'close')
            self.end_headers()
            try:
                if framing == 'chunked':
                    for offset in range(0, len(data), 65536):
                        block = data[offset:offset+65536]
                        self.wfile.write(f'{len(block):x}\r\n'.encode() + block + b'\r\n')
                    self.wfile.write(b'0\r\n\r\n')
                else:
                    self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        selected = ProviderProfile('local-fixture', 'Local fixture', 'openai-compatible',
                                   f'http://127.0.0.1:{server.server_port}/v1',
                                   'fixture-model', ('llm',), local=True)
        instruction = 'Prepare a local audio proposal; do not render.'
        request = local_plan_request(instruction)
        approval = JobApproval('review', selected.fingerprint,
                               (request.fingerprint(selected),), allow_loopback=True)
        ledger = BudgetLedger(root / 'api-operations.sqlite')
        gateway = ProviderGateway(ledger)
        scope = Scope(input_roots=(root,), output_root=output)
        service = Service()
        def propose():
            return propose_local_plan(service, gateway, selected, instruction, scope,
                                      approval=approval, operation_id='proposal')
        try:
            if case == 'valid':
                plan = propose()
                assert reviewed == [plan]
                assert plan.scope is scope
                assert plan.steps[0].tool == 'audio.plan'
                assert plan.steps[0].arguments == proposed['steps'][0]['arguments']
            elif case == 'oversized':
                with pytest.raises(ProviderError, match='uncertain'):
                    propose()
                assert reviewed == []
            else:
                with pytest.raises(ValueError, match='supported text proposal'):
                    propose()
                assert reviewed == []
            row, = ledger.report('review')
            assert row['estimate_micros'] == 0
            assert row['state'] == ('uncertain' if case == 'oversized' else 'complete')
            assert row['output_sha256'] == (None if case == 'oversized' else sha256(data).hexdigest())
            with pytest.raises(ProviderError):
                propose()
            assert len(calls) == 1
            assert calls[0][0] == '/v1/chat/completions'
            assert calls[0][1]['model'] == 'fixture-model'
            assert calls[0][1]['stream'] is False
            assert source.read_bytes() == original
            assert not list(output.iterdir())
            assert not (root / 'state').exists()
        finally:
            server.shutdown()
            thread.join(timeout=3)

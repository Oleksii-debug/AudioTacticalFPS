"""Owned numeric TCP, real transport and durable provider state; synthetic replies.

No engine, external account, private credential or paid request is used. These
checks qualify adapter/lifecycle integration, not generation or language quality.
"""
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest

from carr_library.assistant import translation_qwen as qwen
from carr_library.providers import (
    BudgetLedger, DirectTransport, JobApproval, ProfileStore, ProviderError,
    ProviderGateway, ProviderProfile, ProviderRequest, decode_translation_response,
    decoded_translation_sha256, translation_request,
)


ADAPTERS = ('openai-compatible', 'libretranslate-local', 'qwen-local-translation')
SOURCE = 'Exact source QX-17. Український текст &amp; 🎵.'


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def _qwen_discovery():
    return {
        'object': 'list',
        'models': [{'name': qwen.MODEL, 'model': qwen.MODEL, 'type': 'model',
                    'capabilities': ['completion'], 'details': {'format': 'gguf'}}],
        'data': [{'id': qwen.MODEL, 'object': 'model', 'owned_by': 'llamacpp',
                  'meta': {'vocab_type': 2, 'n_ctx_train': 131072}}],
    }


def _qwen_reply(body):
    # Deliberately echo the authored source. An actual model is not represented
    # by this deterministic native-protocol fixture.
    user = body['prompt'].split('<|im_start|>user\n', 1)[1].split('<|im_end|>\n', 1)[0]
    original = json.loads(user)['source_text']
    return {
        'index': 0, 'content': json.dumps({'translation': original}, ensure_ascii=False),
        'model': qwen.MODEL, 'prompt': body['prompt'], 'stop': True,
        'stop_type': 'eos', 'stopping_word': '', 'truncated': False,
        'tokens_evaluated': 100, 'tokens_predicted': 40,
        'generation_settings': {
            'max_tokens': 1536, 'seed': 42, 'temperature': 0, 'top_k': 1,
            'top_p': 1, 'min_p': 0, 'repeat_penalty': 1,
            'ignore_eos': False, 'stream': False, 'stop': [],
        },
    }


@pytest.fixture
def owned_provider(tmp_path, monkeypatch):
    servers = []

    def create(adapter):
        assert not servers, 'Each case owns exactly one selected TCP listener.'
        assert adapter in ADAPTERS
        state = SimpleNamespace(calls=[], errors=[], responses=[], status=200,
                                raw=None, hold=False, entered=Event(), release=Event(),
                                credential_access=[])

        class NoCredentials:
            def get(self, *args):
                state.credential_access.append('get')
                raise AssertionError('The selected local profile cannot read a credential.')

            def put(self, *args):
                state.credential_access.append('put')
                raise AssertionError('The selected local profile cannot write a credential.')

            def delete(self, *args):
                state.credential_access.append('delete')
                raise AssertionError('The selected local profile cannot delete a credential.')

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def dispatch(self):
                try:
                    count = int(self.headers.get('Content-Length', '0'))
                    assert 0 <= count <= 512 * 1024
                    body = json.loads(self.rfile.read(count)) if count else None
                    state.calls.append((self.command, self.path, body, dict(self.headers)))
                    state.entered.set()
                    if state.hold:
                        assert state.release.wait(5), 'Owned response was not released.'
                    if self.command == 'GET':
                        if adapter == 'qwen-local-translation':
                            assert self.path == '/v1/models'
                            result = _qwen_discovery()
                        else:
                            assert adapter == 'libretranslate-local' and self.path == '/languages'
                            result = [
                                {'code': 'en', 'name': 'English', 'targets': ['uk']},
                                {'code': 'uk', 'name': 'Українська', 'targets': ['en']},
                            ]
                    elif adapter == 'openai-compatible':
                        assert self.path == '/v1/chat/completions'
                        result = {'choices': [{'finish_reason': 'stop',
                            'message': {'role': 'assistant', 'content': SOURCE}}]}
                    elif adapter == 'libretranslate-local':
                        assert self.path == '/translate'
                        result = {'translatedText': body['q']}
                    else:
                        assert self.path == '/completion'
                        result = _qwen_reply(body)
                    raw = state.raw if state.raw is not None else _encoded(result)
                    state.responses.append(raw)
                    self.send_response(state.status)
                    self.send_header('Content-Type', 'application/json; charset=utf-8')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as error:
                    # The real client closes the socket on tested cancellation.
                    # Windows reports WSAECONNABORTED where POSIX reports a
                    # broken pipe/reset. Admit it only for the held response
                    # released after the cancellation assertions completed.
                    if not (state.hold and state.release.is_set()):
                        state.errors.append(error)
                    self.close_connection = True
                except BaseException as error:
                    state.errors.append(error)
                    self.close_connection = True

            do_GET = dispatch
            do_POST = dispatch

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        # server_close joins every owned request handler, including the one
        # released after cancellation, before final error assertions run.
        server.daemon_threads = False
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        servers.append((server, thread, state))
        resolve = socket.getaddrinfo
        connect = socket.socket.connect

        def exact_resolve(host, port, *args, **kwargs):
            assert (host, port) == ('127.0.0.1', server.server_port), 'Unowned network destination.'
            return resolve(host, port, *args, **kwargs)

        def exact_connect(sock, address):
            assert address == ('127.0.0.1', server.server_port), 'Unowned TCP destination.'
            return connect(sock, address)

        monkeypatch.setattr(socket, 'getaddrinfo', exact_resolve)
        monkeypatch.setattr(socket.socket, 'connect', exact_connect)
        root = tmp_path / 'library'
        root.mkdir()
        vault = NoCredentials()
        store = ProfileStore(root / 'api-connections.json', vault)
        origin = f'http://127.0.0.1:{server.server_port}'
        profile = store.save(ProviderProfile(
            'selected', 'Controlled local service', adapter,
            origin + '/v1' if adapter == 'openai-compatible' else origin,
            qwen.MODEL if adapter == 'qwen-local-translation' else 'synthetic-only',
            ('llm',) if adapter == 'openai-compatible' else ('translation',), local=True))
        request = (ProviderRequest('llm', SOURCE) if adapter == 'openai-compatible'
                   else translation_request(profile, SOURCE, 'en', 'uk'))
        approval = JobApproval('approved-task', profile.fingerprint,
            (request.fingerprint(profile),), budget_micros=0, max_calls=2,
            mode='LOCAL_ONLY', allow_loopback=True)
        ledger = BudgetLedger(root / 'api-operations.sqlite')

        def gateway():
            # Reopen both durable records for every call, retaining exact bytes.
            reopened, = ProfileStore(store.path, vault).profiles()
            assert reopened == profile
            return ProviderGateway(BudgetLedger(ledger.path), vault=vault,
                                   transport=DirectTransport())

        def perform(operation='operation-one', *, permit=None, task=None,
                    estimate=0, cancelled=lambda: False):
            return gateway().perform(profile, task or request,
                approval=permit or approval, operation_id=operation,
                estimated_micros=estimate, cancelled=cancelled)

        assert not state.calls and not state.credential_access
        return SimpleNamespace(profile=profile, request=request, approval=approval,
            state=state, store=store, ledger=ledger, gateway=gateway, perform=perform)

    try:
        yield create
    finally:
        for server, thread, state in servers:
            state.release.set()
            server.shutdown()
            server.server_close()
            thread.join(3)
            assert not thread.is_alive(), 'Owned listener did not terminate.'
            assert not state.errors, state.errors
            assert not state.credential_access


@pytest.mark.parametrize('adapter', ADAPTERS)
def test_real_transport_keeps_exact_wire_receipt_and_never_repeats_completed_operation(owned_provider, adapter):
    local = owned_provider(adapter)
    raw = local.perform()
    assert raw == local.state.responses[0]
    method, route, body, headers = local.state.calls[0]
    assert method == 'POST'
    assert not {'authorization', 'xi-api-key', 'x-goog-api-key'}.intersection(
        name.lower() for name in headers)
    if adapter == 'openai-compatible':
        assert route == '/v1/chat/completions'
        assert body == {'model': 'synthetic-only',
                        'messages': [{'role': 'user', 'content': SOURCE}], 'stream': False}
    elif adapter == 'libretranslate-local':
        assert route == '/translate'
        assert body == {'q': SOURCE, 'source': 'en', 'target': 'uk', 'format': 'text'}
    else:
        assert route == '/completion'
        assert body['model'] == qwen.MODEL and body['n_predict'] == 1536
        assert body['seed'] == 42 and body['temperature'] == 0 and body['stream'] is False
        user = body['prompt'].split('<|im_start|>user\n', 1)[1].split('<|im_end|>\n', 1)[0]
        assert json.loads(user) == {'source_text': SOURCE}
    row, = BudgetLedger(local.ledger.path).report('approved-task')
    assert row == {'id': 'operation-one', 'job': 'approved-task',
                   'request_hash': local.request.fingerprint(local.profile),
                   'estimate_micros': 0, 'state': 'complete',
                   'output_sha256': sha256(raw).hexdigest()}
    if adapter != 'openai-compatible':
        assert decode_translation_response(local.request, raw, profile=local.profile) == {
            'text': SOURCE, 'detected_source': None}
        assert BudgetLedger(local.ledger.path).translation_receipts('approved-task') == {
            'operation-one': decoded_translation_sha256(SOURCE, None)}
    with pytest.raises(ProviderError):
        local.perform()
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('adapter', ADAPTERS[1:])
def test_real_discovery_is_separately_approved_and_does_not_send_task_text(owned_provider, adapter):
    local = owned_provider(adapter)
    task = translation_request(local.profile, operation='languages')
    permit = replace(local.approval, job_id='inventory',
                     request_hashes=(task.fingerprint(local.profile),), max_calls=1)
    raw = local.perform('discovery', permit=permit, task=task)
    assert local.state.calls[0][:3] == (
        'GET', '/v1/models' if adapter == 'qwen-local-translation' else '/languages', None)
    rows = decode_translation_response(task, raw, profile=local.profile)['languages']
    assert {row['language'] for row in rows} == {'en', 'uk'}
    assert local.ledger.report('approved-task') == []
    assert local.ledger.report('inventory')[0]['state'] == 'complete'
    assert SOURCE not in json.dumps(local.state.calls, ensure_ascii=False)
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('adapter', ADAPTERS)
@pytest.mark.parametrize('boundary', ['initial', 'reserved'])
def test_before_send_cancellation_is_unsent_and_exact_approval_can_resume(owned_provider, adapter, boundary):
    local = owned_provider(adapter)
    checks = iter([True] if boundary == 'initial' else [False, True])
    with pytest.raises(ProviderError):
        local.perform(cancelled=lambda: next(checks))
    assert local.state.calls == []
    rows = BudgetLedger(local.ledger.path).report('approved-task')
    if boundary == 'initial':
        assert rows == []
    else:
        assert rows[0]['state'] == 'cancelled_before_send'
    assert local.perform() == local.state.responses[0]
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('adapter', ADAPTERS)
def test_actual_http_failure_survives_reopen_without_retry_or_budget_release(owned_provider, adapter):
    local = owned_provider(adapter)
    local.state.status = 500
    with pytest.raises(ProviderError):
        local.perform()
    row, = BudgetLedger(local.ledger.path).report('approved-task')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    local.state.status = 200
    for operation in ('operation-one', 'operation-two'):
        with pytest.raises(ProviderError):
            local.perform(operation)
    assert len(local.state.calls) == 1
    with pytest.raises(ProviderError):
        BudgetLedger(local.ledger.path).reconcile_no_charge('operation-one')
    assert BudgetLedger(local.ledger.path).report('approved-task') == [row]


@pytest.mark.parametrize('adapter', ADAPTERS)
def test_explicit_controlled_no_charge_reconciliation_does_not_reuse_operation_identity(owned_provider, adapter):
    local = owned_provider(adapter)
    local.state.status = 500
    with pytest.raises(ProviderError):
        local.perform()
    reopened = BudgetLedger(local.ledger.path)
    reopened.reconcile_no_charge('operation-one', confirmed=True)
    local.state.status = 200
    with pytest.raises(ProviderError):
        local.perform()
    assert len(local.state.calls) == 1
    local.perform('operation-two')
    assert [row['state'] for row in reopened.report('approved-task')] == [
        'reconciled_no_charge', 'complete']
    assert len(local.state.calls) == 2


@pytest.mark.parametrize('adapter', ADAPTERS)
def test_cancel_after_real_dispatch_retains_uncertain_intent_and_no_duplicate(owned_provider, adapter):
    local = owned_provider(adapter)
    local.state.hold = True
    cancelled, errors = Event(), []

    def run():
        try:
            local.perform(cancelled=cancelled.is_set)
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=run)
    worker.start()
    try:
        assert local.state.entered.wait(3), 'Owned listener did not receive the request.'
        started = monotonic()
        cancelled.set()
        worker.join(3)
        assert not worker.is_alive() and monotonic() - started < 3
        assert len(errors) == 1 and isinstance(errors[0], ProviderError)
        row, = BudgetLedger(local.ledger.path).report('approved-task')
        assert row['state'] == 'uncertain' and row['output_sha256'] is None
        with pytest.raises(ProviderError):
            local.perform('operation-two')
        assert len(local.state.calls) == 1
    finally:
        cancelled.set()
        local.state.release.set()
        worker.join(3)
        assert not worker.is_alive(), 'Owned client did not terminate.'


@pytest.mark.parametrize('adapter', ADAPTERS)
@pytest.mark.parametrize('change', ['permission', 'request', 'budget'])
def test_actual_endpoint_receives_nothing_outside_exact_approval(owned_provider, adapter, change):
    local = owned_provider(adapter)
    options = ({'permit': replace(local.approval, allow_loopback=False)} if change == 'permission'
               else {'permit': replace(local.approval, request_hashes=('a' * 64,))} if change == 'request'
               else {'estimate': 1})
    with pytest.raises(ProviderError):
        local.perform(**options)
    assert local.state.calls == []
    assert BudgetLedger(local.ledger.path).report('approved-task') == []


@pytest.mark.parametrize('adapter', ADAPTERS)
def test_call_limit_and_existing_approval_cannot_be_reset_after_real_completion(owned_provider, adapter):
    local = owned_provider(adapter)
    permit = replace(local.approval, max_calls=1)
    local.perform(permit=permit)
    with pytest.raises(ProviderError):
        local.perform('operation-two', permit=permit)
    with pytest.raises(ProviderError):
        local.perform('operation-two', permit=replace(permit, max_calls=2))
    assert len(local.state.calls) == 1
    assert len(BudgetLedger(local.ledger.path).report('approved-task')) == 1


def test_real_tcp_incomplete_text_is_not_settled_as_complete_or_retried(owned_provider):
    local = owned_provider('openai-compatible')
    local.state.raw = _encoded({'choices': [{'finish_reason': 'length',
        'message': {'role': 'assistant', 'content': 'This source stopped mid-sentence'}}]})
    with pytest.raises(ProviderError):
        local.perform()
    row, = BudgetLedger(local.ledger.path).report('approved-task')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    with pytest.raises(ProviderError):
        local.perform('operation-two')
    assert len(local.state.calls) == 1

"""Actual owned OCR TCP and durable settlement, with no external model call.

The sole listener is a synthetic numeric-loopback fixture. Resolver/connect
guards reject every other destination, including proxy configuration. This
proves transport, exact selected bytes, consent and recovery, not OCR quality.
"""
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import socket
from threading import Event, Thread
from types import SimpleNamespace

from PIL import Image
import pytest

from carr_library.provider_media import (
    MAX_OCR_REQUEST, MAX_OCR_RESPONSE, OCR_INSTRUCTION, OcrRequest, decode_ocr_response,
)
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile


def image_bytes():
    target = BytesIO()
    with Image.new('RGB', (5, 3), 'white') as image:
        image.save(target, format='PNG')
    return target.getvalue()


def result(text='Synthetic response. Український текст.'):
    return json.dumps({'choices': [{'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': text}}]}, ensure_ascii=False).encode()


@pytest.fixture
def owned_ocr(tmp_path, monkeypatch):
    state = SimpleNamespace(calls=[], errors=[], entered=Event(), release=Event(), hold=False,
        status=200, content_type='application/json; charset=utf-8', declared=None, response=result())

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == '/v1/chat/completions'
                length = int(self.headers['Content-Length'])
                assert 0 < length <= MAX_OCR_REQUEST
                raw = self.rfile.read(length)
                assert len(raw) == length
                state.calls.append((self.path, dict(self.headers), raw))
                state.entered.set()
                if state.hold:
                    assert state.release.wait(5), 'Owned reply was not released.'
                self.send_response(state.status)
                self.send_header('Content-Type', state.content_type)
                self.send_header('Content-Length', str(state.declared if state.declared is not None else len(state.response)))
                self.end_headers()
                self.wfile.write(state.response)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                if not (state.hold or state.declared is not None or state.status != 200
                        or state.content_type != 'application/json; charset=utf-8'):
                    state.errors.append('Unexpected owned peer closure.')
                self.close_connection = True
            except BaseException as error:
                state.errors.append(error)
                self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = False
    port = server.server_address[1]
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    original_resolve, original_connect = socket.getaddrinfo, socket.socket.connect

    def resolve(host, target_port, *args, **kwargs):
        assert host == '127.0.0.1' and target_port == port
        return original_resolve(host, target_port, *args, **kwargs)

    def connect(sock, address):
        assert address[:2] == ('127.0.0.1', port)
        return original_connect(sock, address)

    monkeypatch.setattr(socket, 'getaddrinfo', resolve)
    monkeypatch.setattr(socket.socket, 'connect', connect)
    monkeypatch.setenv('HTTP_PROXY', 'http://unapproved-proxy.invalid:8123')
    monkeypatch.setenv('HTTPS_PROXY', 'http://unapproved-proxy.invalid:8123')
    profile = ProviderProfile('owned-ocr', 'Owned synthetic image endpoint', 'openai-compatible',
        f'http://127.0.0.1:{port}/v1', 'synthetic-vision-model', ('ocr',),
        credential_ref='url-api-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', local=True)
    source = tmp_path / 'приватна-назва-оригіналу.png'
    source.write_bytes(image_bytes())
    request = OcrRequest.from_path(source)
    def credential(reference, binding):
        assert reference == profile.credential_ref and binding == profile.credential_binding
        return 'synthetic-media-secret'
    vault = SimpleNamespace(get=credential)
    ledger = BudgetLedger(tmp_path / 'image-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault)
    approval = JobApproval('synthetic-image-job', profile.fingerprint,
        (request.fingerprint(profile),), budget_micros=0, max_calls=1,
        mode='LOCAL_ONLY', allow_loopback=True)

    def run(**changes):
        args = dict(approval=approval, operation_id='exact-image-operation', estimated_micros=0)
        args.update(changes)
        return gateway.perform(profile, request, **args)

    try:
        yield SimpleNamespace(state=state, profile=profile, request=request, ledger=ledger,
            approval=approval, gateway=gateway, vault=vault, run=run, source=source, port=port)
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive() and not state.errors


def test_actual_ocr_json_upload_exact_reviewed_image_and_durable_completed_receipt(owned_ocr):
    local = owned_ocr
    original = local.request.data
    local.source.write_bytes(b'Changed after review; never upload this replacement.')
    raw = local.run()
    assert decode_ocr_response(raw) == {'text': 'Synthetic response. Український текст.'}
    assert len(local.state.calls) == 1
    route, headers, body = local.state.calls[0]
    assert route == '/v1/chat/completions'
    assert headers['Content-Type'] == headers['Accept'] == 'application/json'
    assert headers['Authorization'] == 'Bearer synthetic-media-secret'
    assert not any(key.lower() == 'proxy-authorization' for key in headers)
    payload = json.loads(body)
    assert payload['model'] == 'synthetic-vision-model' and payload['stream'] is False
    text, image = payload['messages'][0]['content']
    assert text == {'type': 'text', 'text': OCR_INSTRUCTION}
    assert image['image_url']['detail'] == 'auto'
    assert image['image_url']['url'].startswith('data:image/png;base64,')
    assert b64decode(image['image_url']['url'].split(',', 1)[1], validate=True) == original
    assert local.source.name.encode() not in body and str(local.source).encode() not in body
    row, = BudgetLedger(local.ledger.path).report('synthetic-image-job')
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(raw).hexdigest()
    reopened = ProviderGateway(BudgetLedger(local.ledger.path), vault=local.vault)
    with pytest.raises(ProviderError):
        reopened.perform(local.profile, local.request, approval=local.approval,
                         operation_id='exact-image-operation', estimated_micros=0)
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('variant', ['no-loopback', 'different-image-hash', 'before-cancel'])
def test_unapproved_or_changed_ocr_never_reaches_owned_tcp(owned_ocr, variant):
    local = owned_ocr
    if variant == 'no-loopback':
        kwargs = dict(approval=replace(local.approval, allow_loopback=False))
    elif variant == 'different-image-hash':
        kwargs = dict(approval=replace(local.approval, request_hashes=('a' * 64,)))
    else:
        kwargs = dict(cancelled=lambda: True)
    with pytest.raises(ProviderError):
        local.run(**kwargs)
    assert local.state.calls == [] and local.ledger.report('synthetic-image-job') == []


def test_actual_ocr_cancel_after_upload_retains_uncertain_and_never_resends(owned_ocr):
    local = owned_ocr
    local.state.hold = True
    cancelled = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(local.run, cancelled=cancelled.is_set)
        assert local.state.entered.wait(3), 'The one owned upload was not observed.'
        cancelled.set()
        local.state.release.set()
        with pytest.raises(ProviderError):
            running.result(timeout=5)
    row, = BudgetLedger(local.ledger.path).report('synthetic-image-job')
    assert row['state'] == 'uncertain'
    with pytest.raises(ProviderError):
        local.run()
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('variant', ['non-json-type', 'too-large', 'ambiguous', 'http-error',
                                     'partial-json', 'truncated-result', 'secret-metadata'])
def test_actual_ocr_rejected_response_stays_uncertain_and_cannot_replay(owned_ocr, variant):
    local = owned_ocr
    if variant == 'non-json-type':
        local.state.content_type = 'image/png'
    elif variant == 'too-large':
        local.state.declared = MAX_OCR_RESPONSE + 1
    elif variant == 'ambiguous':
        local.state.response = b'{"choices":[],"choices":[]}'
    elif variant == 'http-error':
        local.state.status = 429
    elif variant == 'partial-json':
        local.state.response = b'{"choices":['
    else:
        value = json.loads(result())
        if variant == 'truncated-result':
            value['choices'][0]['finish_reason'] = 'length'
        else:
            value['usage'] = {'metadata': 'synthetic-media&#45;secret'}
        local.state.response = json.dumps(value).encode()
    with pytest.raises(ProviderError):
        local.run()
    row, = BudgetLedger(local.ledger.path).report('synthetic-image-job')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    with pytest.raises(ProviderError):
        local.run()
    assert len(local.state.calls) == 1


def test_actual_ocr_no_visible_text_is_an_explicit_empty_completed_result(owned_ocr):
    local = owned_ocr
    local.state.response = result('')
    assert decode_ocr_response(local.run()) == {'text': ''}
    row, = BudgetLedger(local.ledger.path).report('synthetic-image-job')
    assert row['state'] == 'complete'

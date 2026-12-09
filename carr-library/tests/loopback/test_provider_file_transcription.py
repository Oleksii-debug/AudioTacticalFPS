"""Real owned TCP multipart and settlement; synthetic audio/response only.

No external provider, model inference, private audio, credential or paid request
is contacted. The listener and resolver permit only this case's numeric port.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import socket
from threading import Event, Thread
from types import SimpleNamespace
import wave

import pytest

from carr_library.provider_transcription import (
    MAX_TRANSCRIPTION_REQUEST, MAX_TRANSCRIPTION_RESPONSE, TranscriptionRequest,
    decode_transcription_response,
)
from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile


def audio():
    result = io.BytesIO()
    with wave.open(result, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x00' * 1600)
    return result.getvalue()


@pytest.fixture
def owned_transcriber(tmp_path, monkeypatch):
    state = SimpleNamespace(calls=[], errors=[], entered=Event(), release=Event(), hold=False,
        status=200, content_type='application/json; charset=utf-8', declared=None,
        response=json.dumps({'text': 'Synthetic Ukrainian transcript. Слава миру.',
                             'languages': [{'code': 'uk'}]}, ensure_ascii=False).encode())

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == '/v1/audio/transcriptions'
                length = int(self.headers['Content-Length'])
                assert 0 < length <= MAX_TRANSCRIPTION_REQUEST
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
                # The tested client may reject a response after headers or
                # cancellation; never treat an arbitrary handler error as PASS.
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
    monkeypatch.setenv('HTTP_PROXY', 'http://not-an-approved-proxy.invalid:8123')
    monkeypatch.setenv('HTTPS_PROXY', 'http://not-an-approved-proxy.invalid:8123')
    profile = ProviderProfile('owned-stt', 'Owned synthetic transcription endpoint',
        'openai-compatible', f'http://127.0.0.1:{port}/v1', 'synthetic-stt-model', ('stt',), local=True)
    source = tmp_path / 'private-original-filename.wav'
    source.write_bytes(audio())
    request = TranscriptionRequest.from_path(source)
    ledger = BudgetLedger(tmp_path / 'operations.sqlite')
    gateway = ProviderGateway(ledger)
    approval = JobApproval('synthetic-transcription', profile.fingerprint,
        (request.fingerprint(profile),), budget_micros=0, mode='LOCAL_ONLY', allow_loopback=True)

    def run(**changes):
        args = dict(approval=approval, operation_id='exact-upload', estimated_micros=0)
        args.update(changes)
        return gateway.perform(profile, request, **args)

    try:
        yield SimpleNamespace(state=state, profile=profile, request=request, ledger=ledger,
                              approval=approval, gateway=gateway, run=run, source=source)
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        assert not thread.is_alive() and not state.errors


def test_real_multipart_upload_exact_audio_and_completed_receipt(owned_transcriber):
    local = owned_transcriber
    original = local.request.audio
    local.source.write_bytes(b'Changed after review; never transmit this version.')
    raw = local.run()
    assert decode_transcription_response(raw) == 'Synthetic Ukrainian transcript. Слава миру.'
    assert len(local.state.calls) == 1
    route, headers, body = local.state.calls[0]
    assert route == '/v1/audio/transcriptions'
    assert headers['Accept'] == 'application/json'
    assert not any(key.lower() in ('authorization', 'xi-api-key', 'proxy-authorization') for key in headers)
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + headers['Content-Type'] + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + body)
    assert message.is_multipart() and not message.defects
    parts = {p.get_param('name', header='Content-Disposition'): p for p in message.iter_parts()}
    assert set(parts) == {'file', 'model', 'response_format', 'stream'}
    assert parts['file'].get_payload(decode=True) == original
    assert parts['file'].get_filename() == 'audio.wav'
    assert parts['file'].get_content_type() == 'audio/wav'
    assert parts['model'].get_payload(decode=True) == b'synthetic-stt-model'
    assert parts['response_format'].get_payload(decode=True) == b'json'
    assert parts['stream'].get_payload(decode=True) == b'false'
    assert local.source.name.encode() not in body and str(local.source).encode() not in body
    row, = BudgetLedger(local.ledger.path).report('synthetic-transcription')
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(raw).hexdigest()
    with pytest.raises(ProviderError):
        local.run()
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('variant', ['no-loopback', 'different-audio', 'before-cancel'])
def test_no_consent_or_different_audio_never_reaches_owned_tcp(owned_transcriber, variant):
    local = owned_transcriber
    if variant == 'no-loopback':
        kwargs = dict(approval=replace(local.approval, allow_loopback=False))
    elif variant == 'different-audio':
        kwargs = dict(approval=replace(local.approval, request_hashes=('a' * 64,)))
    else:
        kwargs = dict(cancelled=lambda: True)
    with pytest.raises(ProviderError):
        local.run(**kwargs)
    assert local.state.calls == [] and local.ledger.report('synthetic-transcription') == []


def test_actual_cancel_after_upload_retains_uncertain_and_never_resends(owned_transcriber):
    local = owned_transcriber
    local.state.hold = True
    cancelled = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(local.run, cancelled=cancelled.is_set)
        assert local.state.entered.wait(3), 'The one owned upload was not observed.'
        cancelled.set()
        local.state.release.set()
        with pytest.raises(ProviderError):
            running.result(timeout=5)
    row, = BudgetLedger(local.ledger.path).report('synthetic-transcription')
    assert row['state'] == 'uncertain'
    with pytest.raises(ProviderError):
        local.run()
    assert len(local.state.calls) == 1


@pytest.mark.parametrize('variant', ['non-json-type', 'too-large', 'ambiguous', 'http-error', 'partial-json'])
def test_actual_bad_response_keeps_uncertain_charge_and_no_completed_output(owned_transcriber, variant):
    local = owned_transcriber
    if variant == 'non-json-type':
        local.state.content_type = 'audio/mpeg'
    elif variant == 'too-large':
        local.state.declared = MAX_TRANSCRIPTION_RESPONSE + 1
    elif variant == 'ambiguous':
        local.state.response = b'{"text":"first","text":"second"}'
    elif variant == 'http-error':
        local.state.status = 429
    else:
        local.state.response = b'{"text":"unfinished'
    with pytest.raises(ProviderError):
        local.run()
    row, = BudgetLedger(local.ledger.path).report('synthetic-transcription')
    assert row['state'] == 'uncertain' and row['output_sha256'] is None
    with pytest.raises(ProviderError):
        local.run()
    assert len(local.state.calls) == 1


def test_actual_empty_no_speech_json_is_a_valid_completed_response(owned_transcriber):
    local = owned_transcriber
    local.state.response = b'{"text":"","languages":[]}'
    assert decode_transcription_response(local.run()) == ''
    row, = local.ledger.report('synthetic-transcription')
    assert row['state'] == 'complete'

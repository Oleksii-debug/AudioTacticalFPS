"""Real local HTTP wire with modeled DNS/TLS; no public service or real secret.

The production profile and transport retain the official HTTPS destination.
Only this fixture maps its pinned socket to one numeric-loopback test server.
"""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import socket
from threading import Event, Thread
from types import SimpleNamespace
import wave

import pytest

from carr_library import providers
from carr_library.providers import (AudioTranscriptionRequest, BudgetLedger, DirectTransport,
    JobApproval, ProfileStore, ProviderError, ProviderGateway, ProviderProfile,
    MAX_TRANSCRIPTION_RESPONSE)


def source():
    out = BytesIO()
    with wave.open(out, 'wb') as writer:
        writer.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        writer.writeframes(b'\x34\x12' * 8000)
    return out.getvalue()


@pytest.fixture
def local(tmp_path, monkeypatch):
    state = SimpleNamespace(calls=[], status=200, content_type='application/json',
        declared='actual', tls=[], headers={}, reply=json.dumps({
            'language_code': 'en', 'language_probability': .9, 'text': 'synthetic audio',
            'words': [{'text': 'synthetic', 'type': 'word', 'start': 0, 'end': .4, 'logprob': -.1},
                      {'text': ' ', 'type': 'spacing'},
                      {'text': 'audio', 'type': 'word', 'start': .4, 'end': .9, 'logprob': -.2}],
            'audio_duration_secs': 1}).encode())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            size = int(self.headers['Content-Length'])
            if not 0 < size <= len(source()) + 8192:
                raise AssertionError('The fixture only accepts its small explicit audio payload.')
            body = self.rfile.read(size)
            state.calls.append((self.path, body, dict(self.headers)))
            self.send_response(state.status)
            self.send_header('Content-Type', state.content_type)
            self.send_header('Connection', 'close')
            if state.declared is not None:
                self.send_header('Content-Length',
                    str(len(state.reply)) if state.declared == 'actual' else str(state.declared))
            for key, value in state.headers.items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(state.reply)
            except (BrokenPipeError, ConnectionResetError):
                pass
            self.close_connection = True
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
    thread.start()
    original_dns = socket.getaddrinfo
    actual_connection = providers.http.client.HTTPConnection
    def dns(host, port, *args, **kwargs):
        if host == 'api.elevenlabs.io' and port == 443:
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('8.8.8.8', 443))]
        if host == '127.0.0.1' and port == server.server_port:
            return original_dns(host, port, *args, **kwargs)
        raise AssertionError('The fixture forbids every other resolver destination.')
    class LoopbackConnection(actual_connection):
        def __init__(self, host, port, **kwargs):
            assert (host, port) == ('8.8.8.8', 443)
            super().__init__('127.0.0.1', server.server_port, **kwargs)
    class TLSModel:
        def __init__(self, protocol):
            assert protocol == providers.ssl.PROTOCOL_TLS_CLIENT
        def load_default_certs(self):
            state.tls.append('default-certs-requested')
        def set_alpn_protocols(self, values):
            assert values == ['http/1.1']
        def wrap_socket(self, sock, *, server_hostname):
            assert server_hostname == 'api.elevenlabs.io'
            state.tls.append(server_hostname)
            return sock
    monkeypatch.setattr(socket, 'getaddrinfo', dns)
    monkeypatch.setattr(providers.http.client, 'HTTPConnection', LoopbackConnection)
    monkeypatch.setattr(providers, 'ssl', SimpleNamespace(
        SSLContext=TLSModel, PROTOCOL_TLS_CLIENT=providers.ssl.PROTOCOL_TLS_CLIENT))
    class SyntheticVault:
        def get(self, reference, binding):
            assert reference == 'url-api-' + 'a' * 32 and binding == profile.credential_binding
            return 'synthetic_http_key_0123456789'
    profile = ProviderProfile('wire', 'Synthetic HTTP only', 'elevenlabs',
        'https://api.elevenlabs.io/v1', 'scribe_v2', ('stt',),
        credential_ref='url-api-' + 'a' * 32)
    request = AudioTranscriptionRequest(source(), 'en')
    approval = JobApproval('wire-review', profile.fingerprint,
        (request.fingerprint(profile),), mode='APPROVED_REMOTE', budget_micros=1)
    ledger = BudgetLedger(tmp_path / 'operations.sqlite')
    gateway = ProviderGateway(ledger, vault=SyntheticVault(), transport=DirectTransport())
    try:
        yield SimpleNamespace(state=state, profile=profile, request=request,
            approval=approval, ledger=ledger, gateway=gateway)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)
        assert not thread.is_alive()


def run(local, **options):
    return local.gateway.perform(local.profile, local.request, approval=local.approval,
        operation_id='wire-operation', estimated_micros=1, **options)


def test_actual_loopback_receives_exact_multipart_and_returns_bounded_json(local):
    result = run(local)
    assert result == local.state.reply and len(local.state.calls) == 1
    path, body, headers = local.state.calls[0]
    assert path == '/v1/speech-to-text'
    assert headers['Host'] == 'api.elevenlabs.io'
    assert headers['Accept'] == 'application/json'
    assert headers['xi-api-key'] == 'synthetic_http_key_0123456789'
    boundary = 'carr-' + sha256(source()).hexdigest()
    assert headers['Content-Type'] == 'multipart/form-data; boundary=' + boundary
    assert body.count(source()) == 1 and b'filename="audio.wav"' in body
    assert b'name="model_id"\r\n\r\nscribe_v2\r\n' in body
    assert b'name="language_code"\r\n\r\nen\r\n' in body
    assert local.state.tls == ['default-certs-requested', 'api.elevenlabs.io']
    row = local.ledger.report(local.approval.job_id)[0]
    assert row['state'] == 'complete' and row['output_sha256'] == sha256(result).hexdigest()


@pytest.mark.parametrize('status', [202, 302, 413, 429, 500])
def test_actual_http_rejections_never_redirect_retry_or_publish(local, status):
    local.state.status = status
    local.state.headers = {'Location': 'https://unapproved.example/private'}
    with pytest.raises(ProviderError, match='uncertain charge'):
        run(local)
    assert len(local.state.calls) == 1
    assert local.ledger.report(local.approval.job_id)[0]['state'] == 'uncertain'


@pytest.mark.parametrize('content_type', ['text/plain', 'audio/wav', 'text/html'])
def test_actual_http_requires_json_type_for_transcription(local, content_type):
    local.state.content_type = content_type
    with pytest.raises(ProviderError):
        run(local)
    assert len(local.state.calls) == 1
    assert local.ledger.report(local.approval.job_id)[0]['output_sha256'] is None


@pytest.mark.parametrize('declared', ['invalid', MAX_TRANSCRIPTION_RESPONSE + 1, 'truncated'])
def test_actual_http_enforces_declared_response_bounds_and_completion(local, declared):
    local.state.declared = len(local.state.reply) + 1 if declared == 'truncated' else declared
    with pytest.raises(ProviderError):
        run(local)
    assert len(local.state.calls) == 1
    assert local.ledger.report(local.approval.job_id)[0]['state'] == 'uncertain'


def test_actual_http_caps_undeclared_body_before_json_acceptance(local):
    local.state.declared = None
    local.state.reply = b'x' * (MAX_TRANSCRIPTION_RESPONSE + 1)
    with pytest.raises(ProviderError):
        run(local)
    assert len(local.state.calls) == 1
    assert local.ledger.report(local.approval.job_id)[0]['output_sha256'] is None


def test_actual_http_cancellation_after_send_keeps_uncertain_charge(local):
    with pytest.raises(ProviderError):
        run(local, cancelled=lambda: bool(local.state.calls))
    assert len(local.state.calls) == 1
    assert local.ledger.report(local.approval.job_id)[0]['state'] == 'uncertain'


def test_cancelled_before_send_never_opens_actual_http(local):
    with pytest.raises(ProviderError):
        run(local, cancelled=lambda: True)
    assert local.state.calls == []
    assert local.ledger.report(local.approval.job_id) == []


def test_actual_http_escaped_credential_response_is_never_accepted(local):
    secret = 'synthetic_http_key_0123456789'
    value = json.loads(local.state.reply)
    value['text'] = secret
    local.state.reply = json.dumps(value).encode().replace(
        secret.encode(), ''.join(f'\\u{ord(char):04x}' for char in secret).encode())
    with pytest.raises(ProviderError) as caught:
        run(local)
    assert secret not in str(caught.value)
    assert local.ledger.report(local.approval.job_id)[0]['state'] == 'uncertain'

"""Owned synthetic TLS wire lifecycle for the fixed STT adapter.

No provider, DNS or paid account is contacted. Only DNS and connection location
are replaced: the unchanged DirectTransport negotiates verified TLS with a
temporary certificate and an owned numeric-loopback HTTP server. This proves
the client lifecycle, not ElevenLabs engine output or account availability.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.parser import BytesParser
from email.policy import default
import http.client
import http.server
import io
import socket
import socketserver
import ssl
import threading
from types import SimpleNamespace
import wave

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from carr_library import providers
from carr_library import provider_stt as wire
from carr_library.providers import BudgetLedger, DirectTransport, ProfileStore, ProviderGateway, ProviderProfile, ProviderError
from carr_library.remote_transcription import RemoteTranscriptionService

SECRET = 'owned-synthetic-stt-key-with-no-real-account'
REPLY = wire.canonical({'language_code': 'en', 'language_probability': 0.9,
    'text': 'Synthetic retained text.', 'words': [
        {'type': 'word', 'text': 'Synthetic', 'start': 0, 'end': .03},
        {'type': 'word', 'text': 'retained', 'start': .03, 'end': .06},
        {'type': 'word', 'text': 'text.', 'start': .06, 'end': .1}], 'audio_duration_secs': .1})


class Vault:
    def __init__(self):
        self.data, self.reads = {}, 0
    def put(self, ref, binding, secret):
        self.data[ref, binding] = secret
    def get(self, ref, binding):
        self.reads += 1
        return self.data[ref, binding]
    def delete(self, ref, binding):
        self.data.pop((ref, binding), None)


@contextmanager
def owned_tls(tmp_path, monkeypatch, behavior='ordinary'):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Owned synthetic STT client test')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName('api.elevenlabs.io')]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256()))
    pem = certificate.public_bytes(serialization.Encoding.PEM)
    cert, private = tmp_path / 'owned.crt', tmp_path / 'owned.key'
    cert.write_bytes(pem)
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    observations, errors, snis, contexts, connections = [], [], [], [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            length = int(self.headers['Content-Length'])
            if not 0 < length < 65536:
                raise AssertionError('The fixture received an unexpected upload size.')
            data = self.rfile.read(length)
            observations.append({'path': self.path, 'headers': dict(self.headers), 'body': data})
            body = b'{"text":"partial"}' if behavior == 'malformed' else REPLY
            self.send_response(503 if behavior == 'failure' else 200)
            self.send_header('Content-Type', 'text/html' if behavior == 'content-type' else 'application/json')
            declared = wire.MAX_RESPONSE_BYTES + 1 if behavior == 'oversized' else len(body) + (10 if behavior == 'truncated' else 0)
            self.send_header('Content-Length', str(declared))
            self.send_header('Connection', 'close')
            self.end_headers()
            try:
                self.wfile.write(body)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                pass  # The admitted client may already have rejected the reply.

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = False
        block_on_close = True
        def server_bind(self):
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address
        def get_request(self):
            accepted, address = super().get_request()
            accepted.settimeout(3)
            return accepted, address
        def handle_error(self, request, client_address):
            import sys
            errors.append(type(sys.exc_info()[1]).__name__)

    server = Server(('127.0.0.1', 0), Handler)
    listener = server.server_address
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, private)
    context.set_servername_callback(lambda sock, host, selected: snis.append(host))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02})
    thread.start()
    original_connection = http.client.HTTPConnection
    original_connect, original_dns = socket.socket.connect, socket.getaddrinfo
    pinned_address = '93.184.216.34'

    class OwnedConnection(original_connection):
        def __init__(self, host, port, **kwargs):
            assert (host, port) == (pinned_address, 443)
            connections.append((host, port))
            super().__init__(listener[0], listener[1], **kwargs)

    def resolve(host, port, *args, **kwargs):
        if host == 'api.elevenlabs.io':
            assert port == 443
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (pinned_address, port))]
        assert (host, port) == listener
        return original_dns(host, port, *args, **kwargs)

    def connect(sock, address):
        assert address == listener, 'A test socket attempted to leave the owned listener.'
        return original_connect(sock, address)

    def client_context(protocol):
        assert protocol == ssl.PROTOCOL_TLS_CLIENT
        value = ssl.SSLContext(protocol)
        value.load_verify_locations(cadata=pem.decode('ascii'))
        contexts.append(value)
        return value

    try:
        with monkeypatch.context() as changes:
            changes.setattr(providers.http.client, 'HTTPConnection', OwnedConnection)
            changes.setattr(providers.socket, 'getaddrinfo', resolve)
            changes.setattr(socket.socket, 'connect', connect)
            changes.setattr(providers, 'ssl', SimpleNamespace(SSLContext=client_context, PROTOCOL_TLS_CLIENT=ssl.PROTOCOL_TLS_CLIENT))
            yield SimpleNamespace(observations=observations, contexts=contexts, snis=snis, connections=connections)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert errors == []


def prepared(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b'\0\0' * 1600)
    source = tmp_path / 'authored-synthetic-silence.wav'
    source.write_bytes(stream.getvalue())
    vault = Vault()
    profiles = ProfileStore(root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile('stt', 'Owned synthetic account', wire.PROVIDER,
        wire.ENDPOINT, wire.MODEL, ('stt',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault, transport=DirectTransport())
    service = RemoteTranscriptionService(root, profiles=profiles, gateway=gateway)
    review = service.prepare(source, profile=profile, language='en', estimate_micros=100,
        budget_micros=100, mode='APPROVED_REMOTE')
    return service, review, source, vault


def test_real_owned_tls_posts_exact_reviewed_multipart_and_retains_result(tmp_path, monkeypatch):
    service, review, source, vault = prepared(tmp_path)
    with owned_tls(tmp_path, monkeypatch) as site:
        result = service.run(review, approval=review.approval(confirmed=True))
        assert len(site.observations) == 1
        request = site.observations[0]
        assert request['path'] == '/v1' + wire.ROUTE
        assert request['headers']['Host'] == 'api.elevenlabs.io'
        assert request['headers']['xi-api-key'] == SECRET
        assert request['headers']['Accept'] == 'application/json'
        mime = BytesParser(policy=default).parsebytes(
            b'Content-Type: ' + request['headers']['Content-Type'].encode() + b'\r\n\r\n' + request['body'])
        parts = {p.get_param('name', header='content-disposition'): p for p in mime.iter_parts()}
        assert parts['file'].get_payload(decode=True) == source.read_bytes()
        assert parts['file'].get_filename() == 'selected-audio.wav'
        assert set(parts) == set(wire.SpeechToTextRequest(source.read_bytes(), '.wav', 'en').metadata()['fields']) | {'file'}
        assert parts['model_id'].get_payload(decode=True) == b'scribe_v2'
        assert parts['webhook'].get_payload(decode=True) == b'false'
        assert parts['diarize'].get_payload(decode=True) == b'false'
        assert site.snis == ['api.elevenlabs.io']
        assert len(site.contexts) == 1 and site.contexts[0].check_hostname
        assert site.contexts[0].verify_mode == ssl.CERT_REQUIRED
        assert site.contexts[0].keylog_filename is None
        assert service.completed(review.job_id)['receipt'] == result['receipt']
        assert service.run(review, approval=review.approval(confirmed=True)) == result
        assert len(site.observations) == 1
    assert vault.reads == 1


@pytest.mark.parametrize('behavior', ['failure', 'malformed', 'content-type', 'oversized', 'truncated'])
def test_real_tls_sent_failures_keep_uncertain_charge_and_reopen_never_resends(tmp_path, monkeypatch, behavior):
    service, review, _, vault = prepared(tmp_path)
    with owned_tls(tmp_path, monkeypatch, behavior) as site:
        with pytest.raises(ProviderError):
            service.run(review, approval=review.approval(confirmed=True))
        assert service.gateway.ledger.report(review.job_id)[0]['state'] == 'uncertain'
        reopened = RemoteTranscriptionService(service.library_root, profiles=service.profiles,
            gateway=ProviderGateway(BudgetLedger(service.library_root / 'api-operations.sqlite'), vault=vault))
        with pytest.raises(PermissionError):
            reopened.run(review, approval=review.approval(confirmed=True))
        assert len(site.observations) == len(site.connections) == 1


def test_stopped_or_changed_approval_never_connects_to_owned_tls(tmp_path, monkeypatch):
    from dataclasses import replace
    service, review, _, vault = prepared(tmp_path)
    with owned_tls(tmp_path, monkeypatch) as site:
        with pytest.raises(InterruptedError):
            service.run(review, approval=review.approval(confirmed=True), cancelled=lambda: True)
        with pytest.raises(PermissionError):
            service.run(review, approval=replace(review.approval(confirmed=True), budget_micros=99))
        assert site.observations == site.connections == []
    assert vault.reads == 0
    assert service.gateway.ledger.report(review.job_id) == []

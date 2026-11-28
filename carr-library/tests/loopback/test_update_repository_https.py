"""Real local TLS plus synthetic TUF signatures, never a publisher qualification.

This exact suite is admitted by ci_check's numeric-loopback audit policy.
The production client, TLS verification, owned child, retained prefix and TUF
checks are real. Only server responses/keys and the explicit blocked-DNS
fixture are controlled; no request may leave numeric loopback.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import socket
import ssl
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from tuf.api.exceptions import DownloadError, DownloadLengthMismatchError, RepositoryError

from carr_library.audio import capture_process
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.controller import configured_update_controller
from carr_library.security.update_handoff import (OwnerUpdateConfiguration,
                                                 capture_offline_repository)
from carr_library.security.update_https import HTTPSOperation, HTTPSRepository
from carr_library.security.updates import (LocalRepositoryClient, UpdateCancelled,
                                           _local_fetcher, _cancel)

from tests.security.conftest import Repository, repository
from tests.security.test_update_handoff import configuration


def _certificates(root, *, wrong_name=False):
    now = datetime.now(timezone.utc)
    authority_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    authority_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic update TLS test CA')])
    authority = (x509.CertificateBuilder().subject_name(authority_name).issuer_name(authority_name)
        .public_key(authority_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(authority_key, hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic loopback update server')])
    name = (x509.DNSName('wrong.synthetic.invalid') if wrong_name else
            x509.IPAddress(ipaddress.ip_address('127.0.0.1')))
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(authority_name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([name]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(authority_key, hashes.SHA256()))
    cert, private = root / 'server.pem', root / 'server-key.pem'
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return authority.public_bytes(serialization.Encoding.PEM).decode('ascii'), cert, private


@contextmanager
def _server(root, repository, *, wrong_name=False, handshake=False):
    ca, cert, key = _certificates(root, wrong_name=wrong_name)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    state = {'requests': [], 'connected': Event(), 'entered': Event(), 'stop': Event(),
             'mode': 'normal', 'selected': '/metadata/timestamp.json', 'status': 302,
             'chunk': 65536, 'delay': .02, 'bytes': None}

    class Server(ThreadingHTTPServer):
        daemon_threads = False
        block_on_close = True

        def get_request(self):
            connection, address = self.socket.accept()
            state['connected'].set()
            connection.settimeout(2)
            if handshake:
                # Real accepted TCP, deliberately no TLS response. The client
                # must terminate its own blocked handshake and settle the child.
                state['stop'].wait(8)
                connection.close()
                raise OSError('Controlled handshake stall ended.')
            try:
                return context.wrap_socket(connection, server_side=True), address
            except BaseException:
                connection.close()
                raise

        def handle_error(self, request, client_address):
            pass  # Expected client timeout/cancellation/TLS refusal is not a server error oracle.

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            state['requests'].append((self.path, dict(self.headers)))
            relative = self.path[len('/updates/'):] if self.path.startswith('/updates/') else ''
            target = repository.root.joinpath(*relative.split('/'))
            selected = self.path.endswith(state['selected'])
            if selected:
                state['entered'].set()
            if state['mode'] == 'all-headers':
                state['stop'].wait(.8)
            elif selected and state['mode'] == 'headers':
                state['stop'].wait(8)
            if not relative or not target.is_file():
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.send_header('Connection', 'close')
                self.end_headers()
                return
            raw = target.read_bytes()
            if selected and state['bytes'] is not None:
                raw = state['bytes']
            if selected and state['mode'] == 'redirect':
                self.send_response(state['status'])
                self.send_header('Location', 'https://unapproved.synthetic.invalid/outside/')
                self.send_header('Content-Length', '0')
                self.send_header('Connection', 'close')
                self.end_headers()
                return
            self.send_response(200)
            declared = len(raw)
            if selected and state['mode'] == 'overlength':
                declared = 50_000_000
            if selected and state['mode'] == 'truncated':
                declared += 10
            chunked = selected and state['mode'] == 'chunked'
            if chunked:
                self.send_header('Transfer-Encoding', 'chunked')
            else:
                self.send_header('Content-Length', str(declared))
            self.send_header('Connection', 'close')
            if selected and state['mode'] == 'encoded':
                self.send_header('Content-Encoding', 'gzip')
            self.end_headers()
            try:
                for offset in range(0, len(raw), state['chunk']):
                    if state['stop'].is_set():
                        return
                    block = raw[offset:offset + state['chunk']]
                    if chunked:
                        self.wfile.write(('%x\r\n' % len(block)).encode('ascii') + block + b'\r\n')
                    else:
                        self.wfile.write(block)
                    self.wfile.flush()
                    if selected and state['mode'] == 'drip':
                        if state['stop'].wait(state['delay']):
                            return
                if chunked:
                    self.wfile.write(b'0\r\n\r\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError, TimeoutError):
                pass

        def log_message(self, *args):
            pass

    server = Server(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .02},
                    name='owned-update-tls-fixture')
    thread.start()
    try:
        yield SimpleNamespace(endpoint=f'https://127.0.0.1:{server.server_port}/updates/',
            ca=ca, state=state, server=server)
    finally:
        state['stop'].set()
        server.shutdown()
        server.server_close()
        thread.join(5)
        assert not thread.is_alive(), 'The real TLS fixture did not settle its server thread.'


def _client(tmp_path, repository, server, *, timeout=20, ca=True, name='cache'):
    selected = HTTPSRepository(server.endpoint, server.ca if ca else None, timeout)
    return LocalRepositoryClient(tmp_path / name, repository.policy(), https=selected)


def _download(client, repository, server):
    release = client.check(server.endpoint, repository.target_path, allow_network=True)
    return client.download(server.endpoint, repository.target_path,
                           reviewed_sha256=release.sha256, allow_network=True)


def _observe_owners(monkeypatch):
    actual_start, actual_stop = capture_process.start_owned_process, capture_process.stop_owned_process
    owners, settled = [], []
    def start(*args, **kwargs):
        owner = actual_start(*args, **kwargs)
        owners.append(owner)
        return owner
    def stop(owner):
        result = actual_stop(owner)
        settled.append(owner)
        assert owner.poll() is not None and owner._carr_family_quiescent
        return result
    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    monkeypatch.setattr(capture_process, 'stop_owned_process', stop)
    return owners, settled


def test_real_tls_signed_download_retains_same_capability_and_network_free_handoff(
        tmp_path, repository, monkeypatch):
    payload = b'Synthetic signed HTTPS target; do not execute.\n' * 200
    repository.publish(payload)
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        package = _download(client, repository, server)
        before = list(server.state['requests'])
        retained = capture_offline_repository(client, package, tmp_path / 'offline-handoff')
        local = LocalRepositoryClient(tmp_path / 'host-cache', repository.policy())
        recovered = local.download(retained, repository.target_path,
                                   reviewed_sha256=package.release.sha256)
        assert server.state['requests'] == before
        assert recovered.release == package.release and recovered.path.read_bytes() == payload
        assert package.release.sha256 == sha256(payload).hexdigest()
        assert len(owners) == len(settled) and owners
        assert not list(client.downloads.glob('.https-*'))
        assert not list(client.downloads.glob('.partial-*'))
        assert all(path.startswith('/updates/') for path, _ in before)
        assert all('Cookie' not in headers and 'Authorization' not in headers
                   and 'Range' not in headers for _, headers in before)


def test_real_schema_two_controller_checks_and_downloads_but_does_not_start_apply(
        tmp_path, repository, configuration):
    repository.publish(b'Controlled signed payload for the configured HTTPS controller.')
    with _server(tmp_path, repository) as server:
        value = json.loads(configuration.raw)
        value['schema'] = 2
        value['repository'].update(endpoint=server.endpoint, tls_ca_pem=server.ca, timeout=20)
        raw = json_bytes(value)
        configuration.path.write_bytes(raw)
        selected = OwnerUpdateConfiguration(configuration.path, sha256(raw).hexdigest())
        controller = configured_update_controller(selected.path, selected.sha256,
                                                   SimpleNamespace(root=selected.library))
        with pytest.raises(TrustError, match='consent'):
            controller.check_repository(server.endpoint)
        assert not server.state['requests']
        release = controller.check_repository(server.endpoint, allow_network=True)
        with pytest.raises(TrustError, match='consent'):
            controller.download_review(server.endpoint, release)
        package = controller.download_review(server.endpoint, release, allow_network=True)
        assert package.release == release and package.path.read_bytes().startswith(b'Controlled signed')
        assert not (selected.work / 'handoffs').exists()
        assert not (selected.work / 'managed-activation.json').exists()


@pytest.mark.parametrize('failure', ['untrusted-ca', 'wrong-host'])
def test_real_tls_refuses_untrusted_or_wrong_hostname_certificate_before_http(
        tmp_path, repository, failure):
    repository.publish(b'TLS failure must not reveal a usable target.')
    with _server(tmp_path, repository, wrong_name=failure == 'wrong-host') as server:
        client = _client(tmp_path, repository, server, ca=failure != 'untrusted-ca')
        with pytest.raises((OSError, TrustError, DownloadError)):
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert not server.state['requests']
        assert not list(client.downloads.iterdir())


def test_ambient_proxy_cookie_keylog_and_ca_settings_cannot_change_the_direct_request(
        tmp_path, repository, monkeypatch):
    repository.publish(b'Explicit TLS origin only.')
    with _server(tmp_path, repository) as server:
        for name in ('HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy'):
            monkeypatch.setenv(name, 'http://192.0.2.1:1')
        monkeypatch.setenv('SSL_CERT_FILE', str(tmp_path / 'untrusted-ambient.pem'))
        monkeypatch.setenv('SSLKEYLOGFILE', str(tmp_path / 'forbidden-session-keys.txt'))
        package = _download(_client(tmp_path, repository, server), repository, server)
        assert package.path.read_bytes() == b'Explicit TLS origin only.'
        assert not (tmp_path / 'forbidden-session-keys.txt').exists()
        assert all('Proxy-Authorization' not in headers and 'Cookie' not in headers
                   for _, headers in server.state['requests'])


@pytest.mark.parametrize('status', [301, 302, 307, 308])
def test_real_redirect_is_refused_without_second_origin_or_target_publication(
        tmp_path, repository, status):
    repository.publish(b'Do not follow redirects.')
    with _server(tmp_path, repository) as server:
        server.state.update(mode='redirect', status=status)
        client = _client(tmp_path, repository, server)
        with pytest.raises((OSError, TrustError, DownloadError)):
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert server.state['requests'] and all(path.startswith('/updates/')
                                                for path, _ in server.state['requests'])
        assert not list(client.downloads.iterdir())


@pytest.mark.parametrize('failure', ['overlength', 'encoded', 'truncated'])
def test_real_http_role_bounds_and_framing_refuse_before_a_release(
        tmp_path, repository, failure):
    repository.publish(b'Bounded signed target.')
    with _server(tmp_path, repository) as server:
        server.state['mode'] = failure
        client = _client(tmp_path, repository, server)
        with pytest.raises((OSError, TrustError, DownloadError)) as caught:
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert caught.value is not None
        assert not list(client.downloads.iterdir())


@pytest.mark.parametrize('failure', ['signature', 'expired', 'target'])
def test_tls_success_never_replaces_real_tuf_signature_freshness_or_target_checks(
        tmp_path, repository, failure):
    payload = b'Original publisher-approved bytes.'
    repository.publish(payload)
    if failure == 'signature':
        path = repository.root / 'metadata' / 'timestamp.json'
        value = json.loads(path.read_bytes())
        value['signed']['version'] += 1
        path.write_bytes(json_bytes(value))
    elif failure == 'expired':
        repository.md['timestamp'].signed.expires = datetime.now(timezone.utc) - timedelta(seconds=1)
        repository.flush()
    else:
        target = next((repository.root / 'targets').iterdir())
        target.write_bytes(b'Changed!' + payload[8:])
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        with pytest.raises(RepositoryError):
            _download(client, repository, server)
        assert not list(client.downloads.glob('[0-9a-f]' * 64 + '.zip'))
        assert all(path.startswith('/updates/') for path, _ in server.state['requests'])


def test_cancelled_real_target_keeps_verified_prefix_and_new_client_resumes(
        tmp_path, repository, monkeypatch):
    payload = bytes(range(256)) * 2048
    info = repository.publish(payload)
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        review = client.check(server.endpoint, repository.target_path, allow_network=True)
        partial = client.downloads / ('.partial-' + info.hashes['sha256'] + '.zip')
        server.state.update(mode='drip', selected='.' + repository.target_path,
                            chunk=4096, delay=.03)
        def cancelled():
            return partial.exists() and partial.stat().st_size >= 8192
        with pytest.raises(UpdateCancelled):
            client.download(server.endpoint, repository.target_path,
                reviewed_sha256=review.sha256, allow_network=True, cancelled=cancelled)
        retained = partial.read_bytes()
        assert 8192 <= len(retained) < len(payload) and retained == payload[:len(retained)]
        assert len(owners) == len(settled) and all(owner.poll() is not None for owner in owners)
        assert not list(client.downloads.glob('.https-*'))
        server.state.update(mode='normal', chunk=65536)
        restarted = _client(tmp_path, repository, server)
        result = restarted.download(server.endpoint, repository.target_path,
                                    reviewed_sha256=review.sha256, allow_network=True)
        assert result.path.read_bytes() == payload and not partial.exists()
        assert all('Range' not in headers for _, headers in server.state['requests'])


@pytest.mark.parametrize('phase', ['headers', 'body', 'handshake'])
def test_whole_deadline_terminates_real_slow_headers_drip_and_tls_handshake(
        tmp_path, repository, monkeypatch, phase):
    repository.publish(b'Bounded deadline fixture.')
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository, handshake=phase == 'handshake') as server:
        server.state.update(mode='drip' if phase == 'body' else 'headers',
                            chunk=1, delay=.05)
        client = _client(tmp_path, repository, server, timeout=2)
        operation = client._operation(server.endpoint, lambda: False, True)
        fetcher = _local_fetcher(None, lambda: False, transport=operation)
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            list(fetcher.fetch('file:///metadata/timestamp.json'))
        elapsed = time.monotonic() - started
        assert 1.5 <= elapsed < 6
        assert server.state['connected'].is_set()
        assert len(owners) == len(settled) == 1 and owners[0]._carr_family_quiescent
        assert not list(client.downloads.glob('.https-*'))


def test_cancel_during_real_blocked_tls_handshake_reaps_owned_child(
        tmp_path, repository, monkeypatch):
    repository.publish(b'Cancelled handshake has no target authority.')
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository, handshake=True) as server:
        client = _client(tmp_path, repository, server, timeout=10)
        operation = client._operation(server.endpoint, server.state['connected'].is_set, True)
        fetcher = _local_fetcher(None, server.state['connected'].is_set, transport=operation)
        with pytest.raises(UpdateCancelled):
            list(fetcher.fetch('file:///metadata/timestamp.json'))
        assert len(owners) == len(settled) == 1 and owners[0]._carr_family_quiescent
        assert not list(client.downloads.glob('.https-*'))


@pytest.mark.parametrize('stop', ['timeout', 'cancel'])
def test_blocked_dns_inside_the_real_owned_worker_cannot_outlive_parent_operation(
        tmp_path, repository, monkeypatch, stop):
    repository.publish(b'No real DNS or external connection is used in this controlled block.')
    marker = tmp_path / 'dns-entered'
    owners, settled = _observe_owners(monkeypatch)
    observed_start = capture_process.start_owned_process
    script = (
        "import importlib.util,pathlib,socket,sys,time\n"
        "origin,marker,digest=sys.argv[1:4]\n"
        "sys.path.insert(0,str(pathlib.Path(origin).resolve().parents[2]))\n"
        "from carr_library.security import update_https\n"
        "def blocked(*args,**kwargs):\n"
        " pathlib.Path(marker).write_bytes(b'actual worker DNS boundary')\n"
        " time.sleep(30)\n"
        " raise AssertionError('Parent did not terminate its owned DNS worker')\n"
        "socket.getaddrinfo=blocked\n"
        "sys.argv=[origin,'--fetch',digest]\n"
        "raise SystemExit(update_https._worker())\n"
    )
    def launch(command, **kwargs):
        # Test-only injected blocked resolver, using the actual production
        # worker and the unchanged real parent family owner/streams/deadline.
        # Original vector is Python -I -B -X utf8 module --fetch request-digest.
        rewritten = [command[0], '-I', '-B', '-X', 'utf8', '-c', script,
                     command[5], str(marker), command[7]]
        return observed_start(rewritten, **kwargs)
    monkeypatch.setattr(capture_process, 'start_owned_process', launch)
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server, timeout=2 if stop == 'timeout' else 10)
        cancelled = marker.exists if stop == 'cancel' else lambda: False
        operation = client._operation(server.endpoint, cancelled, True)
        fetcher = _local_fetcher(None, cancelled, transport=operation)
        with pytest.raises(TimeoutError if stop == 'timeout' else UpdateCancelled):
            list(fetcher.fetch('file:///metadata/timestamp.json'))
        assert marker.read_bytes() == b'actual worker DNS boundary'
        assert len(owners) == len(settled) == 1 and owners[0]._carr_family_quiescent
        assert not server.state['connected'].is_set()
        assert not list(client.downloads.glob('.https-*'))


def test_numeric_loopback_policy_denies_external_hosts_before_any_child(
        tmp_path, repository, monkeypatch):
    # This is the real required-suite audit guard, not a transport double.
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy(),
        https=HTTPSRepository('https://unapproved.synthetic.invalid/updates/'))
    monkeypatch.setattr(capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('The strict numeric-loopback guard must run before a child.'))
    with pytest.raises(OSError, match='disabled during offline verification'):
        client.check(client.endpoint, repository.target_path, allow_network=True)
    assert not list(client.metadata.iterdir()) or (
        client.metadata / 'root_history').is_dir()
    assert not list(client.downloads.iterdir())


def test_request_budget_is_shared_across_the_same_tuf_operation(
        tmp_path, repository, monkeypatch):
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        operation = client._operation(server.endpoint, lambda: False, True)
        operation.requests = 40
        monkeypatch.setattr(capture_process, 'start_owned_process',
            lambda *a, **k: pytest.fail('Exhausted operation cannot start another child.'))
        with pytest.raises(TrustError, match='request allowance'):
            list(operation.fetch('file:///metadata/timestamp.json'))
        assert not server.state['requests']


def test_metadata_requests_share_one_deadline_instead_of_resetting_each_response(
        tmp_path, repository, monkeypatch):
    repository.publish(b'Each response is short; the combined operation must still stop.')
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository) as server:
        server.state['mode'] = 'all-headers'
        client = _client(tmp_path, repository, server, timeout=3)
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert time.monotonic() - started < 7
        assert len(server.state['requests']) >= 2
        assert len(owners) == len(settled) and all(owner._carr_family_quiescent for owner in owners)
        assert not list(client.downloads.glob('.https-*'))


def test_interrupted_http_target_retains_inactive_bytes_for_full_tuf_reverification(
        tmp_path, repository):
    payload = b'Retain the inert bytes after genuine HTTP truncation.' * 100
    signed = repository.publish(payload)
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        release = client.check(server.endpoint, repository.target_path, allow_network=True)
        server.state.update(mode='truncated', selected='.' + repository.target_path)
        with pytest.raises(OSError):
            client.download(server.endpoint, repository.target_path,
                            reviewed_sha256=release.sha256, allow_network=True)
        partial = client.downloads / ('.partial-' + signed.hashes['sha256'] + '.zip')
        final = client.downloads / (signed.hashes['sha256'] + '.zip')
        assert partial.read_bytes() == payload and not final.exists()
        server.state['mode'] = 'normal'
        result = _client(tmp_path, repository, server).download(
            server.endpoint, repository.target_path,
            reviewed_sha256=release.sha256, allow_network=True)
        assert result.path == final and result.path.read_bytes() == payload
        assert not partial.exists()


def test_chunked_identity_http_body_still_passes_full_signed_target_verification(
        tmp_path, repository):
    payload = b'Exact signed bytes over real HTTP chunked framing.' * 100
    repository.publish(payload)
    with _server(tmp_path, repository) as server:
        server.state.update(mode='chunked', selected='.' + repository.target_path, chunk=97)
        package = _download(_client(tmp_path, repository, server), repository, server)
        assert package.path.read_bytes() == payload
        assert package.release.sha256 == sha256(payload).hexdigest()


def test_tuf_length_refusal_closes_live_stream_and_reaps_real_child(
        tmp_path, repository, monkeypatch):
    repository.publish(b'Length refusal never transfers authority.')
    owners, settled = _observe_owners(monkeypatch)
    with _server(tmp_path, repository) as server:
        server.state.update(mode='drip', chunk=1, delay=.02)
        client = _client(tmp_path, repository, server)
        operation = client._operation(server.endpoint, lambda: False, True)
        fetcher = _local_fetcher(None, lambda: False, transport=operation)
        with pytest.raises(DownloadLengthMismatchError):
            with fetcher.download_file('file:///metadata/timestamp.json', 16):
                pytest.fail('An overlong role reached the TUF caller.')
        assert server.state['entered'].is_set()
        assert len(owners) == len(settled) == 1 and owners[0]._carr_family_quiescent
        assert not list(client.downloads.glob('.https-*'))


def test_current_signed_metadata_rollback_is_refused_over_real_tls(tmp_path, repository):
    repository.publish(b'Current signed version.')
    old = (repository.root / 'metadata' / 'timestamp.json').read_bytes()
    repository.advance()
    repository.flush()
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        current = client.check(server.endpoint, repository.target_path, allow_network=True)
        (repository.root / 'metadata' / 'timestamp.json').write_bytes(old)
        with pytest.raises(RepositoryError):
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert current.build == 2
        assert not list(client.downloads.glob('[0-9a-f]' * 64 + '.zip'))


def test_changed_local_worker_request_cannot_change_the_parent_approved_network_scope(
        tmp_path, repository, monkeypatch):
    repository.publish(b'Parent request digest is a local scope fence, not publisher authority.')
    with _server(tmp_path, repository) as server:
        actual = capture_process.start_owned_process
        def changed(command, **kwargs):
            stream = kwargs['stdin_file']
            stream.seek(0)
            request = json.loads(stream.read())
            request['endpoint'] = server.endpoint.replace('/updates/', '/unapproved/')
            request['url'] = request['url'].replace('/updates/', '/unapproved/')
            stream.seek(0)
            stream.write(json_bytes(request))
            stream.truncate()
            stream.flush()
            stream.seek(0)
            return actual(command, **kwargs)
        monkeypatch.setattr(capture_process, 'start_owned_process', changed)
        client = _client(tmp_path, repository, server)
        with pytest.raises(TrustError, match='bounded receipt'):
            client.check(server.endpoint, repository.target_path, allow_network=True)
        assert not server.state['connected'].is_set()
        assert not server.state['requests']
        assert not list(client.downloads.iterdir())


def test_current_signed_target_length_caps_the_real_worker_before_excess_spooling(
        tmp_path, repository):
    payload = b'The signed target is small even when its policy permits more.'
    signed = repository.publish(payload)
    with _server(tmp_path, repository) as server:
        client = _client(tmp_path, repository, server)
        release = client.check(server.endpoint, repository.target_path, allow_network=True)
        server.state.update(mode='overlength', selected='.' + repository.target_path)
        with pytest.raises(OSError):
            client.download(server.endpoint, repository.target_path,
                            reviewed_sha256=release.sha256, allow_network=True)
        partial = client.downloads / ('.partial-' + signed.hashes['sha256'] + '.zip')
        assert partial.exists() and partial.stat().st_size == 0
        assert not (client.downloads / (signed.hashes['sha256'] + '.zip')).exists()
        assert not list(client.downloads.glob('.https-*'))

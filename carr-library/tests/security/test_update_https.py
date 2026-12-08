"""Real local TLS/TUF transfers; explicit loopback-only test gate is required.

Synthetic keys/certificates and packages stay in tmp_path. These cases do not
contact a publisher, install an application, or qualify production TLS setup.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.server
import ipaddress
import os
from pathlib import Path
import socket
import socketserver
import ssl
import threading
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from carr_library.security._files import TrustError
from carr_library.security.update_transport import HttpsRepositoryClient
from carr_library.security.updates import UpdateCancelled

from .conftest import Repository


@contextmanager
def site(tmp_path, repository, *, behavior='ordinary'):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic localhost update test')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256()))
    pem = certificate.public_bytes(serialization.Encoding.PEM)
    cert, private = tmp_path / 'tls.crt', tmp_path / 'tls.key'
    cert.write_bytes(pem)
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    observations = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            observations.append((self.path, self.headers.get('Range')))
            if not self.path.startswith('/updates/'):
                self.send_error(404)
                return
            relative = self.path[len('/updates/'):]
            source = repository.root / relative
            if not source.is_file():
                self.send_error(404)
                return
            data = source.read_bytes()
            target = relative.startswith('targets/')
            if target and behavior == 'redirect':
                self.send_response(302)
                self.send_header('Location', 'https://unapproved.invalid/never-request')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            if target and behavior in ('compressed', 'duplicate-encoding', 'empty-transfer', 'empty-range'):
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                if behavior == 'compressed':
                    self.send_header('Content-Encoding', 'gzip')
                elif behavior == 'duplicate-encoding':
                    self.send_header('Content-Encoding', 'identity')
                    self.send_header('Content-Encoding', 'gzip')
                elif behavior == 'empty-transfer':
                    self.send_header('Transfer-Encoding', '')
                else:
                    self.send_header('Content-Range', '')
                self.end_headers()
                if behavior != 'compressed':
                    try:
                        self.wfile.write(data)
                    except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                        pass
                return
            if target and (behavior == 'tamper' or (behavior == 'tamper-once' and
                    sum('/targets/' in row[0] for row in observations) == 1)):
                data = bytes([data[0] ^ 1]) + data[1:]
            offset = 0
            if self.headers.get('Range') and behavior != 'ignore-range':
                value = self.headers['Range']
                assert value.startswith('bytes=') and value.endswith('-')
                offset = int(value[6:-1])
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {offset}-{len(data) - 1}/{len(data)}')
            else:
                self.send_response(200)
            length = len(data) - offset
            self.send_header('Content-Length', str(length))
            self.end_headers()
            try:
                for start in range(offset, len(data), 8192):
                    self.wfile.write(data[start:start + 8192])
                    self.wfile.flush()
                    if target and behavior in ('slow', 'ignore-range'):
                        time.sleep(.01)
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                pass  # The owned client was really cancelled or refused framing.

    class NumericLoopbackServer(http.server.ThreadingHTTPServer):
        def server_bind(self):
            # Keep the current numeric-only CI policy: no reverse DNS lookup.
            socketserver.TCPServer.server_bind(self)
            self.server_name = '127.0.0.1'
            self.server_port = self.server_address[1]

    server = NumericLoopbackServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = False
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, private)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02})
    thread.start()
    try:
        yield f'https://127.0.0.1:{server.server_address[1]}/updates/', pem.decode('ascii'), observations
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


@pytest.mark.parametrize('existing', [False, True], ids=['absent', 'empty-existing'])
def test_configured_ca_validation_does_not_create_or_modify_ambient_keylog(tmp_path, monkeypatch, existing):
    repository = Repository(tmp_path / 'repo')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic no-network CA')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256()))
    ca = certificate.public_bytes(serialization.Encoding.PEM).decode('ascii')
    ambient = tmp_path / 'outside-cache-keylog.txt'
    if existing:
        ambient.write_bytes(b'')
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))

    client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
        endpoint='https://configured.example/updates/', ca_pem=ca)

    assert client.ca_pem == ca
    if existing:
        assert ambient.read_bytes() == b''
    else:
        assert not ambient.exists()


def test_real_tls_tuf_download_authenticates_exact_target_and_reuses_verified_cache(tmp_path, monkeypatch):
    # Exercise the actual isolated TLS child, not only parent CA parsing.
    ambient = tmp_path / 'outside-cache-keylog.txt'
    marker = b'pre-existing synthetic log\n'
    ambient.write_bytes(marker)
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    package = b'Synthetic signed update bytes' * 3000
    repository.publish(package)
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert result.path.read_bytes() == package and result.release == review
        targets = [row for row in requests if '/targets/' in row[0]]
        assert targets == [('/updates/targets/' + sha256(package).hexdigest() + '.release.zip', None)]
        assert not tuple(client.partials.iterdir())
        again = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert again == result
        assert [row for row in requests if '/targets/' in row[0]] == targets
    assert ambient.read_bytes() == marker
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)


@pytest.mark.parametrize('behavior', ['slow', 'ignore-range'])
def test_cancelled_real_transfer_retains_prefix_and_resumes_with_full_signed_verification(tmp_path, behavior, monkeypatch):
    ambient = tmp_path / 'outside-cache-keylog.txt'
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    package = bytes(range(256)) * 3500
    repository.publish(package)
    stopped = threading.Event()
    with site(tmp_path, repository, behavior=behavior) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        def progress(completed, total, phase):
            assert total == len(package) and 'not yet verified' in phase
            if 65536 <= completed < total:
                stopped.set()
        with pytest.raises(UpdateCancelled):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            cancelled=stopped.is_set, progress=progress)
        partial = client.partials / review.sha256 / 'response.part'
        prefix = partial.read_bytes()
        assert 0 < len(prefix) < len(package) and prefix == package[:len(prefix)]
        assert not (client.downloads / (review.sha256 + '.zip')).exists()
        stopped.clear()
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert result.path.read_bytes() == package
        targets = [row for row in requests if '/targets/' in row[0]]
        assert len(targets) == 2 and targets[1][1] == f'bytes={len(prefix)}-'
        assert not partial.exists()
    assert not ambient.exists()
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)


@pytest.mark.parametrize('behavior', ['redirect', 'compressed', 'tamper', 'duplicate-encoding', 'empty-transfer', 'empty-range'])
def test_real_https_refuses_redirect_encoded_or_tampered_body_without_activating(tmp_path, behavior):
    repository = Repository(tmp_path / 'repo')
    repository.publish(b'Exact reviewed synthetic bytes')
    with site(tmp_path, repository, behavior=behavior) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        with pytest.raises(Exception):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert not (client.downloads / (review.sha256 + '.zip')).exists()
        assert all(path.startswith('/updates/') for path, _ in requests)
        assert len([row for row in requests if '/targets/' in row[0]]) == 1


def test_actual_tls_certificate_is_required_before_any_signed_metadata(tmp_path, monkeypatch):
    ambient = tmp_path / 'outside-cache-keylog.txt'
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    repository.publish(b'Synthetic')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, timeout=15)
        with pytest.raises(TrustError):
            client.check(endpoint, repository.target_path)
        assert requests == [] and not tuple(client.downloads.glob('*.zip'))
    assert not ambient.exists()
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)


def test_review_change_refuses_before_target_transfer_and_never_uses_alternate_site(tmp_path):
    repository = Repository(tmp_path / 'repo')
    repository.publish(b'First reviewed package')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        repository.advance()
        repository.publish(b'Another package', build=3)
        with pytest.raises(TrustError, match='changed after review'):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        count = len(requests)
        with pytest.raises(TrustError, match='exact configured'):
            client.check(endpoint.replace('/updates/', '/elsewhere/'), repository.target_path)
        assert len(requests) == count and not any('/targets/' in row[0] for row in requests)


def test_parent_deadline_reaps_actual_tls_worker_and_preserves_unverified_prefix(tmp_path):
    repository = Repository(tmp_path / 'repo')
    repository.publish(bytes(range(256)) * 3500)
    with site(tmp_path, repository, behavior='slow') as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        client.timeout = 1
        started = time.monotonic()
        with pytest.raises((TrustError, TimeoutError)):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert time.monotonic() - started < 8
        assert not (client.downloads / (review.sha256 + '.zip')).exists()
        # run_process must settle its real Job/process group before returning.
        partial = client.partials / review.sha256 / 'response.part'
        if partial.exists():
            before = partial.read_bytes()
            time.sleep(.1)
            assert partial.read_bytes() == before


@pytest.mark.parametrize('bad', ['http://localhost/', 'https://localhost/',
    'https://name.invalid/%2e/', 'https://name.invalid/path/?secret=x',
    'https://user:password@name.invalid/', 'https://name.invalid/no-trailing-slash'])
def test_network_configuration_is_explicit_and_cannot_supply_unsafe_url_authority(tmp_path, bad):
    repository = Repository(tmp_path / 'repo')
    if bad == 'https://localhost/':
        # A legitimate hostname is not consent for a different repository argument.
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(), endpoint=bad)
        with pytest.raises(TrustError):
            client.check('https://another.invalid/', 'release.zip')
    else:
        with pytest.raises(TrustError):
            HttpsRepositoryClient(tmp_path / 'cache', repository.policy(), endpoint=bad)



@pytest.mark.parametrize('bad', [
    'https://name.invalid:/',
    'https://name.invalid:/updates/',
    'https://[v1.example]/',
    'https://[v1.example]:443/updates/',
    'https://[v1.example]ignored/',
    'https://[v1.example]ignored:443/',
    'https://[::1]/',
    'https://name.invalid:0/',
    'https://name.invalid:65536/',
    'https://name.invalid:abc/',
])
def test_raw_update_authority_rejected_before_client_setup(tmp_path, bad):
    from carr_library.security.update_http_worker import _endpoint

    repository = Repository(tmp_path / 'repo')
    with pytest.raises(TrustError, match=r'^Invalid configured HTTPS repository\.(tmp_path, monkeypatch):
    """Reuse the current final-publication integrity admission for HTTPS."""
    from carr_library.security import updates

    repository = Repository(tmp_path / 'repo')
    expected = b'Actual signed bytes must survive the last returning observer.' * 200
    repository.publish(expected)
    observed = {'candidate': None, 'mutated': False}
    original = updates._verify_download_bytes
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)

        def verified(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path.name == 'package.zip' and path.parent.name.startswith('.download-'):
                observed['candidate'] = path
            return result

        def returning_observer():
            candidate = observed['candidate']
            if candidate is not None and candidate.exists() and not observed['mutated']:
                candidate.write_bytes(b'X' * len(expected))
                observed['mutated'] = True
            return False

        monkeypatch.setattr(updates, '_verify_download_bytes', verified)
        with pytest.raises(TrustError):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review, cancelled=returning_observer)
        assert observed['mutated']
        assert not (client.downloads / (review.sha256 + '.zip')).exists()


def test_complete_review_refuses_changed_signed_notes_for_same_package(tmp_path):
    repository = Repository(tmp_path / 'repo')
    package = b'Exact package, changed signed description.'
    repository.publish(package)
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        repository.advance()
        repository.publish(package, custom={'notes': 'Unreviewed new notes.'})
        with pytest.raises(TrustError, match='changed after review'):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_wrong_tuf_root_refuses_https_even_with_valid_tls(tmp_path):
    repository = Repository(tmp_path / 'repo')
    other = Repository(tmp_path / 'other')
    repository.publish(b'Untrusted publisher despite valid TLS.')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', other.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        with pytest.raises(Exception):
            client.check(endpoint, repository.target_path)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_retry_recovers_complete_corrupt_private_prefix(tmp_path):
    repository = Repository(tmp_path / 'repo')
    expected = b'Authentic retry bytes after the first corrupt reply.' * 100
    repository.publish(expected)
    with site(tmp_path, repository, behavior='tamper-once') as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        with pytest.raises(Exception):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        prefix = client.partials / review.sha256 / 'response.part'
        assert prefix.stat().st_size == len(expected)
        assert prefix.read_bytes() != expected
        assert not tuple(client.downloads.glob('*.zip'))
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                                 reviewed_release=review)
        assert result.path.read_bytes() == expected
        assert not prefix.exists()
        targets = [row for row in requests if '/targets/' in row[0]]
        assert len(targets) == 2 and targets[1][1] is None


@pytest.mark.parametrize('phase', ['before-observer', 'after-observer'])
def test_operation_deadline_rejects_late_observer(monkeypatch, phase):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    calls = []
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))

    def observer():
        calls.append(True)
        clock[0] = 15.0
        return False

    guard = transport._OperationGuard(5, observer)
    if phase == 'before-observer':
        clock[0] = 15.0
    with pytest.raises(TimeoutError, match='operation deadline'):
        guard()
    assert len(calls) == (0 if phase == 'before-observer' else 1)


def test_fetcher_does_not_restart_the_operation_clock(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    guard = transport._OperationGuard(5, lambda: False)
    clock[0] = 14.0
    fetcher = transport._fetcher(SimpleNamespace(timeout=5), guard)
    assert fetcher.deadline == 15.0
    clock[0] = 15.0
    with pytest.raises(TimeoutError):
        fetcher.check()


def test_expired_cached_verification_does_not_return_receipt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport, updates

    repository = Repository(tmp_path / 'repo')
    package = b'Exact signed cached bytes' * 100
    repository.publish(package)
    offset = [0]
    monkeypatch.setattr(transport, 'time',
                        SimpleNamespace(monotonic=lambda: time.monotonic() + offset[0]))
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        saved = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        verify = updates._verify_download_bytes

        def late_verify(path, release, cancelled, **kwargs):
            if path == saved.path:
                offset[0] = 31
            return verify(path, release, cancelled, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(updates, '_verify_download_bytes', late_verify)
            with pytest.raises(TimeoutError, match='operation deadline'):
                client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert saved.path.read_bytes() == package
        offset[0] = 0
        assert client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256) == saved
        assert len([row for row in requests if '/targets/' in row[0]]) == 1


def test_download_does_not_reclassify_committed_result_as_timeout(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    client = object.__new__(HttpsRepositoryClient)
    client.timeout = 5
    committed = object()

    def base_download(self, repository, target, *, cancelled, **kwargs):
        assert not cancelled()
        clock[0] = 16.0  # Simulate the common publisher's irreversible boundary.
        return committed

    monkeypatch.setattr(transport.LocalRepositoryClient, 'download', base_download)
    assert client.download('repository', 'release.zip', reviewed_sha256='0' * 64) is committed


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('configured_ca', [False, True])
def test_direct_worker_tls_context_never_enables_ambient_keylog(tmp_path, monkeypatch,
                                                              existing, configured_ca):
    from carr_library.security.update_http_worker import _tls_context

    ambient = tmp_path / 'outside-cache-keylog.txt'
    marker = b'pre-existing synthetic log\n'
    if existing:
        ambient.write_bytes(marker)
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    with site(tmp_path, repository) as (_, ca, requests):
        context = _tls_context(ca if configured_ca else None)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert context.keylog_filename is None
        assert requests == []
    if existing:
        assert ambient.read_bytes() == marker
    else:
        assert not ambient.exists()
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)

# The worker protocol has a narrower contract than generic integer bounds.
# Exercise its parent admission without network, private data, or model weights.
@pytest.mark.parametrize('status,start,size,offset,total,observed,valid', [
    (200, 0, 8, 0, 0, 8, True),
    (200, 0, 10, 4, 10, 10, True),  # Server ignored Range; full replacement.
    (206, 4, 10, 4, 10, 10, True),
    (404, 0, 0, 0, 0, 0, True),
    (404, 4, 4, 4, 10, 4, True),
    (200, 4, 10, 4, 10, 10, False),
    (206, 0, 10, 4, 10, 10, False),
    (206, 3, 10, 4, 10, 10, False),
    (206, 0, 10, 0, 10, 10, False),
    (206, 0, 8, 0, 0, 8, False),
    (404, 0, 4, 4, 10, 4, False),
    (404, 4, 5, 4, 10, 5, False),
    (404, 0, 1, 0, 0, 1, False),
    (200, 0, 0, 0, 0, 0, False),
    (206, 4, 9, 4, 10, 9, False),
    (200, 0, 10, 0, 10, 9, False),
    (200, 0, 11, 0, 10, 11, False),
    (302, 0, 8, 0, 0, 8, False),
    (200, False, 8, 0, 0, 8, False),
    (200, 0, 8.0, 0, 0, 8, False),
])
def test_parent_admits_only_request_bound_https_receipt(status, start, size, offset,
                                                        total, observed, valid):
    from carr_library.security.update_transport import _validate_transfer_receipt
    reply = {'schema': 1, 'status': status, 'bytes': size, 'start': start}
    kwargs = dict(offset=offset, maximum=total or 10, total=total, observed=observed)
    if valid:
        assert _validate_transfer_receipt(reply, **kwargs) == status
    else:
        with pytest.raises(TrustError):
            _validate_transfer_receipt(reply, **kwargs)


@pytest.mark.parametrize('endpoint', [
    'https://bücher.example/updates/',
    'https://приклад.example/',
    'https://ｅxample.invalid/',
    'https://example。invalid/',
])
def test_non_ascii_endpoint_rejected_before_cache_creation(tmp_path, endpoint):
    repository = Repository(tmp_path / 'repo')
    cache = tmp_path / 'cache'
    with pytest.raises(TrustError, match='Invalid configured HTTPS repository'):
        HttpsRepositoryClient(cache, repository.policy(), endpoint=endpoint)
    assert not cache.exists()


@pytest.mark.parametrize('endpoint, expected', [
    ('https://xn--bcher-kva.example/updates/', ('xn--bcher-kva.example', 443, '/updates/')),
    ('https://127.0.0.1:8443/updates/', ('127.0.0.1', 8443, '/updates/')),
    ('https://EXAMPLE.invalid/', ('example.invalid', 443, '/')),
])
def test_explicit_ascii_endpoint_remains_supported(endpoint, expected):
    from carr_library.security.update_http_worker import _endpoint

    assert _endpoint(endpoint) == expected
):
        _endpoint(bad)
    with pytest.raises(TrustError, match=r'^Invalid configured HTTPS repository\.(tmp_path, monkeypatch):
    """Reuse the current final-publication integrity admission for HTTPS."""
    from carr_library.security import updates

    repository = Repository(tmp_path / 'repo')
    expected = b'Actual signed bytes must survive the last returning observer.' * 200
    repository.publish(expected)
    observed = {'candidate': None, 'mutated': False}
    original = updates._verify_download_bytes
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)

        def verified(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path.name == 'package.zip' and path.parent.name.startswith('.download-'):
                observed['candidate'] = path
            return result

        def returning_observer():
            candidate = observed['candidate']
            if candidate is not None and candidate.exists() and not observed['mutated']:
                candidate.write_bytes(b'X' * len(expected))
                observed['mutated'] = True
            return False

        monkeypatch.setattr(updates, '_verify_download_bytes', verified)
        with pytest.raises(TrustError):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review, cancelled=returning_observer)
        assert observed['mutated']
        assert not (client.downloads / (review.sha256 + '.zip')).exists()


def test_complete_review_refuses_changed_signed_notes_for_same_package(tmp_path):
    repository = Repository(tmp_path / 'repo')
    package = b'Exact package, changed signed description.'
    repository.publish(package)
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        repository.advance()
        repository.publish(package, custom={'notes': 'Unreviewed new notes.'})
        with pytest.raises(TrustError, match='changed after review'):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_wrong_tuf_root_refuses_https_even_with_valid_tls(tmp_path):
    repository = Repository(tmp_path / 'repo')
    other = Repository(tmp_path / 'other')
    repository.publish(b'Untrusted publisher despite valid TLS.')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', other.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        with pytest.raises(Exception):
            client.check(endpoint, repository.target_path)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_retry_recovers_complete_corrupt_private_prefix(tmp_path):
    repository = Repository(tmp_path / 'repo')
    expected = b'Authentic retry bytes after the first corrupt reply.' * 100
    repository.publish(expected)
    with site(tmp_path, repository, behavior='tamper-once') as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        with pytest.raises(Exception):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        prefix = client.partials / review.sha256 / 'response.part'
        assert prefix.stat().st_size == len(expected)
        assert prefix.read_bytes() != expected
        assert not tuple(client.downloads.glob('*.zip'))
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                                 reviewed_release=review)
        assert result.path.read_bytes() == expected
        assert not prefix.exists()
        targets = [row for row in requests if '/targets/' in row[0]]
        assert len(targets) == 2 and targets[1][1] is None


@pytest.mark.parametrize('phase', ['before-observer', 'after-observer'])
def test_operation_deadline_rejects_late_observer(monkeypatch, phase):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    calls = []
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))

    def observer():
        calls.append(True)
        clock[0] = 15.0
        return False

    guard = transport._OperationGuard(5, observer)
    if phase == 'before-observer':
        clock[0] = 15.0
    with pytest.raises(TimeoutError, match='operation deadline'):
        guard()
    assert len(calls) == (0 if phase == 'before-observer' else 1)


def test_fetcher_does_not_restart_the_operation_clock(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    guard = transport._OperationGuard(5, lambda: False)
    clock[0] = 14.0
    fetcher = transport._fetcher(SimpleNamespace(timeout=5), guard)
    assert fetcher.deadline == 15.0
    clock[0] = 15.0
    with pytest.raises(TimeoutError):
        fetcher.check()


def test_expired_cached_verification_does_not_return_receipt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport, updates

    repository = Repository(tmp_path / 'repo')
    package = b'Exact signed cached bytes' * 100
    repository.publish(package)
    offset = [0]
    monkeypatch.setattr(transport, 'time',
                        SimpleNamespace(monotonic=lambda: time.monotonic() + offset[0]))
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        saved = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        verify = updates._verify_download_bytes

        def late_verify(path, release, cancelled, **kwargs):
            if path == saved.path:
                offset[0] = 31
            return verify(path, release, cancelled, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(updates, '_verify_download_bytes', late_verify)
            with pytest.raises(TimeoutError, match='operation deadline'):
                client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert saved.path.read_bytes() == package
        offset[0] = 0
        assert client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256) == saved
        assert len([row for row in requests if '/targets/' in row[0]]) == 1


def test_download_does_not_reclassify_committed_result_as_timeout(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    client = object.__new__(HttpsRepositoryClient)
    client.timeout = 5
    committed = object()

    def base_download(self, repository, target, *, cancelled, **kwargs):
        assert not cancelled()
        clock[0] = 16.0  # Simulate the common publisher's irreversible boundary.
        return committed

    monkeypatch.setattr(transport.LocalRepositoryClient, 'download', base_download)
    assert client.download('repository', 'release.zip', reviewed_sha256='0' * 64) is committed


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('configured_ca', [False, True])
def test_direct_worker_tls_context_never_enables_ambient_keylog(tmp_path, monkeypatch,
                                                              existing, configured_ca):
    from carr_library.security.update_http_worker import _tls_context

    ambient = tmp_path / 'outside-cache-keylog.txt'
    marker = b'pre-existing synthetic log\n'
    if existing:
        ambient.write_bytes(marker)
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    with site(tmp_path, repository) as (_, ca, requests):
        context = _tls_context(ca if configured_ca else None)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert context.keylog_filename is None
        assert requests == []
    if existing:
        assert ambient.read_bytes() == marker
    else:
        assert not ambient.exists()
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)

# The worker protocol has a narrower contract than generic integer bounds.
# Exercise its parent admission without network, private data, or model weights.
@pytest.mark.parametrize('status,start,size,offset,total,observed,valid', [
    (200, 0, 8, 0, 0, 8, True),
    (200, 0, 10, 4, 10, 10, True),  # Server ignored Range; full replacement.
    (206, 4, 10, 4, 10, 10, True),
    (404, 0, 0, 0, 0, 0, True),
    (404, 4, 4, 4, 10, 4, True),
    (200, 4, 10, 4, 10, 10, False),
    (206, 0, 10, 4, 10, 10, False),
    (206, 3, 10, 4, 10, 10, False),
    (206, 0, 10, 0, 10, 10, False),
    (206, 0, 8, 0, 0, 8, False),
    (404, 0, 4, 4, 10, 4, False),
    (404, 4, 5, 4, 10, 5, False),
    (404, 0, 1, 0, 0, 1, False),
    (200, 0, 0, 0, 0, 0, False),
    (206, 4, 9, 4, 10, 9, False),
    (200, 0, 10, 0, 10, 9, False),
    (200, 0, 11, 0, 10, 11, False),
    (302, 0, 8, 0, 0, 8, False),
    (200, False, 8, 0, 0, 8, False),
    (200, 0, 8.0, 0, 0, 8, False),
])
def test_parent_admits_only_request_bound_https_receipt(status, start, size, offset,
                                                        total, observed, valid):
    from carr_library.security.update_transport import _validate_transfer_receipt
    reply = {'schema': 1, 'status': status, 'bytes': size, 'start': start}
    kwargs = dict(offset=offset, maximum=total or 10, total=total, observed=observed)
    if valid:
        assert _validate_transfer_receipt(reply, **kwargs) == status
    else:
        with pytest.raises(TrustError):
            _validate_transfer_receipt(reply, **kwargs)


@pytest.mark.parametrize('endpoint', [
    'https://bücher.example/updates/',
    'https://приклад.example/',
    'https://ｅxample.invalid/',
    'https://example。invalid/',
])
def test_non_ascii_endpoint_rejected_before_cache_creation(tmp_path, endpoint):
    repository = Repository(tmp_path / 'repo')
    cache = tmp_path / 'cache'
    with pytest.raises(TrustError, match='Invalid configured HTTPS repository'):
        HttpsRepositoryClient(cache, repository.policy(), endpoint=endpoint)
    assert not cache.exists()


@pytest.mark.parametrize('endpoint, expected', [
    ('https://xn--bcher-kva.example/updates/', ('xn--bcher-kva.example', 443, '/updates/')),
    ('https://127.0.0.1:8443/updates/', ('127.0.0.1', 8443, '/updates/')),
    ('https://EXAMPLE.invalid/', ('example.invalid', 443, '/')),
])
def test_explicit_ascii_endpoint_remains_supported(endpoint, expected):
    from carr_library.security.update_http_worker import _endpoint

    assert _endpoint(endpoint) == expected
):
        HttpsRepositoryClient(tmp_path / 'cache', repository.policy(), endpoint=bad)
    assert not (tmp_path / 'cache').exists()


@pytest.mark.parametrize('url,expected', [
    ('https://name.invalid/', ('name.invalid', 443, '/')),
    ('https://NAME.invalid:443/updates/', ('name.invalid', 443, '/updates/')),
    ('https://127.0.0.1:8443/updates/', ('127.0.0.1', 8443, '/updates/')),
    ('https://localhost:65535/', ('localhost', 65535, '/')),
    ('https://xn--e1afmkfd.invalid/', ('xn--e1afmkfd.invalid', 443, '/')),
    ('https://name.invalid:0443/', ('name.invalid', 443, '/')),
])
def test_raw_update_authority_preserves_supported_endpoint(url, expected):
    from carr_library.security.update_http_worker import _endpoint

    assert _endpoint(url) == expected


def test_returning_cancellation_observer_cannot_modify_the_final_verified_candidate(tmp_path, monkeypatch):
    """Reuse the current final-publication integrity admission for HTTPS."""
    from carr_library.security import updates

    repository = Repository(tmp_path / 'repo')
    expected = b'Actual signed bytes must survive the last returning observer.' * 200
    repository.publish(expected)
    observed = {'candidate': None, 'mutated': False}
    original = updates._verify_download_bytes
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)

        def verified(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path.name == 'package.zip' and path.parent.name.startswith('.download-'):
                observed['candidate'] = path
            return result

        def returning_observer():
            candidate = observed['candidate']
            if candidate is not None and candidate.exists() and not observed['mutated']:
                candidate.write_bytes(b'X' * len(expected))
                observed['mutated'] = True
            return False

        monkeypatch.setattr(updates, '_verify_download_bytes', verified)
        with pytest.raises(TrustError):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review, cancelled=returning_observer)
        assert observed['mutated']
        assert not (client.downloads / (review.sha256 + '.zip')).exists()


def test_complete_review_refuses_changed_signed_notes_for_same_package(tmp_path):
    repository = Repository(tmp_path / 'repo')
    package = b'Exact package, changed signed description.'
    repository.publish(package)
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        repository.advance()
        repository.publish(package, custom={'notes': 'Unreviewed new notes.'})
        with pytest.raises(TrustError, match='changed after review'):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_wrong_tuf_root_refuses_https_even_with_valid_tls(tmp_path):
    repository = Repository(tmp_path / 'repo')
    other = Repository(tmp_path / 'other')
    repository.publish(b'Untrusted publisher despite valid TLS.')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', other.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        with pytest.raises(Exception):
            client.check(endpoint, repository.target_path)
        assert not any('/targets/' in row[0] for row in requests)
        assert not tuple(client.downloads.glob('*.zip'))


def test_retry_recovers_complete_corrupt_private_prefix(tmp_path):
    repository = Repository(tmp_path / 'repo')
    expected = b'Authentic retry bytes after the first corrupt reply.' * 100
    repository.publish(expected)
    with site(tmp_path, repository, behavior='tamper-once') as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        with pytest.raises(Exception):
            client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                            reviewed_release=review)
        prefix = client.partials / review.sha256 / 'response.part'
        assert prefix.stat().st_size == len(expected)
        assert prefix.read_bytes() != expected
        assert not tuple(client.downloads.glob('*.zip'))
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256,
                                 reviewed_release=review)
        assert result.path.read_bytes() == expected
        assert not prefix.exists()
        targets = [row for row in requests if '/targets/' in row[0]]
        assert len(targets) == 2 and targets[1][1] is None


@pytest.mark.parametrize('phase', ['before-observer', 'after-observer'])
def test_operation_deadline_rejects_late_observer(monkeypatch, phase):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    calls = []
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))

    def observer():
        calls.append(True)
        clock[0] = 15.0
        return False

    guard = transport._OperationGuard(5, observer)
    if phase == 'before-observer':
        clock[0] = 15.0
    with pytest.raises(TimeoutError, match='operation deadline'):
        guard()
    assert len(calls) == (0 if phase == 'before-observer' else 1)


def test_fetcher_does_not_restart_the_operation_clock(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    guard = transport._OperationGuard(5, lambda: False)
    clock[0] = 14.0
    fetcher = transport._fetcher(SimpleNamespace(timeout=5), guard)
    assert fetcher.deadline == 15.0
    clock[0] = 15.0
    with pytest.raises(TimeoutError):
        fetcher.check()


def test_expired_cached_verification_does_not_return_receipt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport, updates

    repository = Repository(tmp_path / 'repo')
    package = b'Exact signed cached bytes' * 100
    repository.publish(package)
    offset = [0]
    monkeypatch.setattr(transport, 'time',
                        SimpleNamespace(monotonic=lambda: time.monotonic() + offset[0]))
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        saved = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        verify = updates._verify_download_bytes

        def late_verify(path, release, cancelled, **kwargs):
            if path == saved.path:
                offset[0] = 31
            return verify(path, release, cancelled, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(updates, '_verify_download_bytes', late_verify)
            with pytest.raises(TimeoutError, match='operation deadline'):
                client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert saved.path.read_bytes() == package
        offset[0] = 0
        assert client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256) == saved
        assert len([row for row in requests if '/targets/' in row[0]]) == 1


def test_download_does_not_reclassify_committed_result_as_timeout(monkeypatch):
    from types import SimpleNamespace
    from carr_library.security import update_transport as transport

    clock = [10.0]
    monkeypatch.setattr(transport, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    client = object.__new__(HttpsRepositoryClient)
    client.timeout = 5
    committed = object()

    def base_download(self, repository, target, *, cancelled, **kwargs):
        assert not cancelled()
        clock[0] = 16.0  # Simulate the common publisher's irreversible boundary.
        return committed

    monkeypatch.setattr(transport.LocalRepositoryClient, 'download', base_download)
    assert client.download('repository', 'release.zip', reviewed_sha256='0' * 64) is committed


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('configured_ca', [False, True])
def test_direct_worker_tls_context_never_enables_ambient_keylog(tmp_path, monkeypatch,
                                                              existing, configured_ca):
    from carr_library.security.update_http_worker import _tls_context

    ambient = tmp_path / 'outside-cache-keylog.txt'
    marker = b'pre-existing synthetic log\n'
    if existing:
        ambient.write_bytes(marker)
    monkeypatch.setenv('SSLKEYLOGFILE', str(ambient))
    repository = Repository(tmp_path / 'repo')
    with site(tmp_path, repository) as (_, ca, requests):
        context = _tls_context(ca if configured_ca else None)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert context.keylog_filename is None
        assert requests == []
    if existing:
        assert ambient.read_bytes() == marker
    else:
        assert not ambient.exists()
    assert os.environ['SSLKEYLOGFILE'] == str(ambient)

# The worker protocol has a narrower contract than generic integer bounds.
# Exercise its parent admission without network, private data, or model weights.
@pytest.mark.parametrize('status,start,size,offset,total,observed,valid', [
    (200, 0, 8, 0, 0, 8, True),
    (200, 0, 10, 4, 10, 10, True),  # Server ignored Range; full replacement.
    (206, 4, 10, 4, 10, 10, True),
    (404, 0, 0, 0, 0, 0, True),
    (404, 4, 4, 4, 10, 4, True),
    (200, 4, 10, 4, 10, 10, False),
    (206, 0, 10, 4, 10, 10, False),
    (206, 3, 10, 4, 10, 10, False),
    (206, 0, 10, 0, 10, 10, False),
    (206, 0, 8, 0, 0, 8, False),
    (404, 0, 4, 4, 10, 4, False),
    (404, 4, 5, 4, 10, 5, False),
    (404, 0, 1, 0, 0, 1, False),
    (200, 0, 0, 0, 0, 0, False),
    (206, 4, 9, 4, 10, 9, False),
    (200, 0, 10, 0, 10, 9, False),
    (200, 0, 11, 0, 10, 11, False),
    (302, 0, 8, 0, 0, 8, False),
    (200, False, 8, 0, 0, 8, False),
    (200, 0, 8.0, 0, 0, 8, False),
])
def test_parent_admits_only_request_bound_https_receipt(status, start, size, offset,
                                                        total, observed, valid):
    from carr_library.security.update_transport import _validate_transfer_receipt
    reply = {'schema': 1, 'status': status, 'bytes': size, 'start': start}
    kwargs = dict(offset=offset, maximum=total or 10, total=total, observed=observed)
    if valid:
        assert _validate_transfer_receipt(reply, **kwargs) == status
    else:
        with pytest.raises(TrustError):
            _validate_transfer_receipt(reply, **kwargs)


@pytest.mark.parametrize('endpoint', [
    'https://bücher.example/updates/',
    'https://приклад.example/',
    'https://ｅxample.invalid/',
    'https://example。invalid/',
])
def test_non_ascii_endpoint_rejected_before_cache_creation(tmp_path, endpoint):
    repository = Repository(tmp_path / 'repo')
    cache = tmp_path / 'cache'
    with pytest.raises(TrustError, match='Invalid configured HTTPS repository'):
        HttpsRepositoryClient(cache, repository.policy(), endpoint=endpoint)
    assert not cache.exists()


@pytest.mark.parametrize('endpoint, expected', [
    ('https://xn--bcher-kva.example/updates/', ('xn--bcher-kva.example', 443, '/updates/')),
    ('https://127.0.0.1:8443/updates/', ('127.0.0.1', 8443, '/updates/')),
    ('https://EXAMPLE.invalid/', ('example.invalid', 443, '/')),
])
def test_explicit_ascii_endpoint_remains_supported(endpoint, expected):
    from carr_library.security.update_http_worker import _endpoint

    assert _endpoint(endpoint) == expected

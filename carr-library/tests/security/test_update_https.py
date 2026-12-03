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


def test_real_tls_tuf_download_authenticates_exact_target_and_reuses_verified_cache(tmp_path):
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


@pytest.mark.parametrize('behavior', ['slow', 'ignore-range'])
def test_cancelled_real_transfer_retains_prefix_and_resumes_with_full_signed_verification(tmp_path, behavior):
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


def test_actual_tls_certificate_is_required_before_any_signed_metadata(tmp_path):
    repository = Repository(tmp_path / 'repo')
    repository.publish(b'Synthetic')
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(tmp_path / 'cache', repository.policy(),
                                       endpoint=endpoint, timeout=15)
        with pytest.raises(TrustError):
            client.check(endpoint, repository.target_path)
        assert requests == [] and not tuple(client.downloads.glob('*.zip'))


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


def test_real_tls_target_under_long_digest_directory_uses_original_absolute_paths(tmp_path):
    """A real target cwd of 259 characters must not prevent its owned transfer."""
    tmp_path = tmp_path.resolve(strict=True)
    repository = Repository(tmp_path / 'repo')
    package = b'Original signed bytes in a long private digest directory' * 2000
    repository.publish(package)
    # Reproduce the actual installed cache geometry without shortening any
    # request/response path or substituting the production owned process.
    cache = tmp_path / ('c' * max(1, 176 - len(str(tmp_path)) - 1))
    original = {path.relative_to(repository.root).as_posix(): sha256(path.read_bytes()).hexdigest()
                for path in repository.root.rglob('*') if path.is_file()}
    with site(tmp_path, repository) as (endpoint, ca, requests):
        client = HttpsRepositoryClient(cache, repository.policy(),
                                       endpoint=endpoint, ca_pem=ca, timeout=30)
        review = client.check(endpoint, repository.target_path)
        partial = client.partials / review.sha256
        assert len(str(client.cache)) < 259 and len(str(partial)) >= 259
        result = client.download(endpoint, repository.target_path, reviewed_sha256=review.sha256)
        assert result.path.read_bytes() == package and result.release == review
        assert result.path.parent == client.downloads
        assert [row for row in requests if '/targets/' in row[0]] == [
            ('/updates/targets/' + sha256(package).hexdigest() + '.release.zip', None)]
        assert not tuple(client.partials.iterdir())
    assert original == {path.relative_to(repository.root).as_posix(): sha256(path.read_bytes()).hexdigest()
                        for path in repository.root.rglob('*') if path.is_file()}

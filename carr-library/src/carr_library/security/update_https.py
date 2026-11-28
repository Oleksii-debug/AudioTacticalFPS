"""Explicit HTTPS acquisition for the existing TUF repository client.

Only an owner-selected HTTPS origin/base is contacted. The parent owns one
monotonic operation deadline and the existing native process family, including
DNS, connect, TLS, headers and body reads. Neither this module nor its private
worker accepts update authority, executes a download, or changes an installation.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

if __package__ in (None, ''):
    # The fixed installed/source module is the only child entrypoint. -I ignores
    # ambient Python paths; this is its own package root, never a downloaded path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from carr_library.security._files import TrustError, component, json_bytes, json_value


def _endpoint(value):
    if (type(value) is not str or not 1 <= len(value) <= 2048
            or not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value)
            or any(c in value for c in ('\\', '%', '?', '#', '@'))):
        raise TrustError('Use one canonical HTTPS repository origin and base path.')
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise TrustError('Invalid HTTPS repository address.') from None
    if parts.scheme != 'https' or not host or parts.username or parts.password:
        raise TrustError('Only the configured HTTPS repository is allowed.')
    if host != host.lower() or host.endswith('.'):
        raise TrustError('Use the canonical lowercase HTTPS hostname.')
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if (len(host) > 253 or not all(re.fullmatch(
                r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                for label in host.split('.'))
                or all(c in '0123456789.' for c in host)):
            raise TrustError('Invalid canonical HTTPS hostname.') from None
        authority = host
    else:
        if str(address) != host:
            raise TrustError('Use the canonical numeric HTTPS address.')
        authority = '[' + host + ']' if address.version == 6 else host
    if port is not None:
        if not 1 <= port <= 65535 or port == 443:
            raise TrustError('Omit the default HTTPS port; other ports must be explicit.')
        authority += ':' + str(port)
    if parts.netloc != authority or not parts.path.startswith('/') or not parts.path.endswith('/'):
        raise TrustError('Use the exact canonical HTTPS origin and a trailing-slash base path.')
    if parts.path != '/':
        for name in parts.path[1:-1].split('/'):
            component(name)
            if not re.fullmatch(r'[A-Za-z0-9._~-]+', name):
                raise TrustError('HTTPS repository path components must be canonical ASCII names.')
    if value != 'https://' + authority + parts.path:
        raise TrustError('HTTPS repository addresses must not contain aliases.')
    return value


def _public_ca(value):
    if value is None:
        return None
    if type(value) is not str or not value.isascii() or not 1 <= len(value) <= 32768:
        raise TrustError('Supply only a bounded public CA certificate PEM.')
    blocks = re.findall(r'-----BEGIN CERTIFICATE-----\r?\n[A-Za-z0-9+/=\r\n]+'
                        r'-----END CERTIFICATE-----', value)
    if (not 1 <= len(blocks) <= 8
            or ''.join(value.split()) != ''.join(''.join(blocks).split())):
        raise TrustError('Only public CA certificates are allowed; never private keys or TLS bypasses.')
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=value)
    except (ssl.SSLError, ValueError):
        raise TrustError('The public CA certificate PEM is invalid.') from None
    return value


@dataclass(frozen=True)
class HTTPSRepository:
    endpoint: str
    tls_ca_pem: str | None = None
    timeout: float = 60

    def __post_init__(self):
        _endpoint(self.endpoint)
        _public_ca(self.tls_ca_pem)
        if (type(self.timeout) not in (int, float) or not .05 <= self.timeout <= 3600
                or not math.isfinite(self.timeout)):
            raise TrustError('HTTPS update operations require a finite bounded deadline.')

    def resource(self, virtual_url, max_target_bytes):
        # TUF retains its existing synthetic namespace. Mapping happens once
        # here; metadata and signed target text never supply a second origin.
        if (type(virtual_url) is not str or len(virtual_url) > 4096
                or not virtual_url.isascii() or '%' in virtual_url or '\\' in virtual_url
                or any(ord(c) <= 32 or ord(c) == 127 for c in virtual_url)):
            raise TrustError('Invalid canonical repository object path.')
        parsed = urlsplit(virtual_url)
        if (parsed.scheme != 'file' or parsed.netloc or parsed.query or parsed.fragment
                or virtual_url != 'file://' + parsed.path):
            raise TrustError('An update object cannot change the configured HTTPS origin.')
        names = parsed.path[1:].split('/')
        if len(names) < 2 or names[0] not in ('metadata', 'targets'):
            raise TrustError('Unknown HTTPS repository namespace.')
        for name in names:
            component(name)
            if not re.fullmatch(r'[A-Za-z0-9._~-]+', name):
                raise TrustError('HTTPS repository object names must be canonical ASCII.')
        maximum = max_target_bytes
        if names[0] == 'metadata':
            match = re.fullmatch(r'(?:[1-9][0-9]*\.)?(root|timestamp|snapshot|targets)\.json', names[-1])
            if len(names) != 2 or match is None:
                raise TrustError('Unsupported HTTPS metadata role.')
            maximum = {'root': 512000, 'timestamp': 16384,
                       'snapshot': 2_000_000, 'targets': 5_000_000}[match[1]]
        return self.endpoint + '/'.join(names), maximum


class HTTPSOperation:
    """One explicitly consented check/download, using the normal TUF verifier."""
    def __init__(self, repository, staging, max_target_bytes, check_cancel):
        if type(repository) is not HTTPSRepository or not callable(check_cancel):
            raise TrustError('Use the explicit HTTPS repository configuration.')
        self.repository = repository
        self.staging = Path(staging)
        self.max_target_bytes = max_target_bytes
        self.check_cancel = check_cancel
        self.deadline = time.monotonic() + repository.timeout
        self.requests = 0

    def check(self):
        self.check_cancel()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('The signed repository operation exceeded its whole-operation deadline.')
        return remaining

    @contextmanager
    def download_file(self, fetcher, url, max_length):
        # Match FetcherInterface's bounded temporary-file contract while always
        # closing its iterator, including length refusal before exhaustion.
        from tuf.api.exceptions import DownloadLengthMismatchError
        with tempfile.TemporaryFile() as stream:
            chunks, count = fetcher.fetch(url), 0
            try:
                for block in chunks:
                    self.check()
                    count += len(block)
                    if count > max_length:
                        raise DownloadLengthMismatchError('HTTPS object exceeds its signed or role length allowance.')
                    stream.write(block)
                self.check()
                stream.seek(0)
                yield stream
            finally:
                chunks.close()

    def fetch(self, virtual_url, *, max_length=None):
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        from tuf.api.exceptions import DownloadHTTPError

        self.check()
        url, maximum = self.repository.resource(virtual_url, self.max_target_bytes)
        if max_length is not None:
            if type(max_length) is not int or max_length <= 0:
                raise TrustError('Use the current positive signed target length.')
            maximum = min(maximum, max_length)
        self.requests += 1
        if self.requests > 40:
            raise TrustError('HTTPS update request allowance exhausted.')
        address = urlsplit(self.repository.endpoint)
        # Preserve the caller's actual audit policy before moving blocking DNS
        # into the child. Required CI allows only its explicit numeric-loopback
        # suites; an offline caller cannot escape that policy via this worker.
        sys.audit('socket.getaddrinfo', address.hostname, address.port or 443,
                  socket.AF_UNSPEC, socket.SOCK_STREAM, 0)
        request = json_bytes({'schema': 1, 'endpoint': self.repository.endpoint,
            'url': url, 'tls_ca_pem': self.repository.tls_ca_pem,
            'timeout': self.check(), 'maximum': maximum})
        if len(request) > 65536:
            raise TrustError('HTTPS request exceeds its local protocol allowance.')
        environment = {k: v for k, v in os.environ.items() if k.casefold() not in {
            'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy', 'sslkeylogfile',
            'ssl_cert_file', 'ssl_cert_dir', 'pythonpath', 'pythonhome'}}
        request_digest = hashlib.sha256(request).hexdigest()
        process = None
        with tempfile.TemporaryDirectory(prefix='.https-', dir=self.staging) as temporary:
            root = Path(temporary)
            # Distinct open descriptions: child writes cannot seek the parent's
            # reader. Only inert bytes enter the existing retained-prefix owner.
            with (tempfile.TemporaryFile(mode='w+b') as sent,
                  (root / 'body.bin').open('x+b', buffering=0) as body,
                  (root / 'status.json').open('x+b', buffering=0) as status):
                sent.write(request)
                sent.flush()
                sent.seek(0)
                identity = os.fstat(body.fileno())
                with (root / 'body.bin').open('rb', buffering=0) as reader:
                    offset = 0
                    try:
                        process = start_owned_process(
                            [str(Path(sys.executable).resolve()), '-I', '-B', '-X', 'utf8',
                             str(Path(__file__).resolve()), '--fetch', request_digest],
                            cwd=str(root), env=environment, stdin_file=sent,
                            stdout=body, stderr=status)
                        while True:
                            self.check()
                            info = os.fstat(reader.fileno())
                            current = (root / 'body.bin').lstat()
                            if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                                    or getattr(current, 'st_file_attributes', 0) & 0x400
                                    or (info.st_dev, info.st_ino) != (identity.st_dev, identity.st_ino)
                                    or (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino)
                                    or info.st_size > maximum or current.st_size > maximum
                                    or os.fstat(status.fileno()).st_size > 4096):
                                raise TrustError('HTTPS worker output exceeded or changed its owned boundary.')
                            block = reader.read(min(65536, maximum - offset + 1))
                            if block:
                                offset += len(block)
                                if offset > maximum:
                                    raise TrustError('HTTPS repository object exceeds its resource budget.')
                                yield block
                                continue
                            if process.poll() is not None:
                                # The writer may finish between the empty read
                                # and poll. Drain once after its confirmed exit.
                                block = reader.read(min(65536, maximum - offset + 1))
                                if block:
                                    offset += len(block)
                                    if offset > maximum:
                                        raise TrustError('HTTPS repository object exceeds its resource budget.')
                                    yield block
                                    continue
                                break
                            try:
                                process.wait(timeout=min(.02, self.check()))
                            except subprocess.TimeoutExpired:
                                pass
                    finally:
                        if process is not None:
                            # Quiescence precedes file closure/removal on every
                            # exit, including caller cancellation and generator.close.
                            stop_owned_process(process)
                    self.check()
                    status.seek(0)
                    result = json_value(status.read(4097), maximum=4096)
                    if (type(result) is not dict
                            or set(result) != {'schema', 'status', 'http_status', 'length', 'request_sha256'}
                            or result['request_sha256'] != request_digest
                            or type(result['schema']) is not int or result['schema'] != 1
                            or type(result['length']) is not int
                            or result['length'] != offset or type(result['http_status']) is not int):
                        raise TrustError('HTTPS worker did not return a complete bounded receipt.')
                    if result['status'] == 'not_found' and result['http_status'] == 404:
                        raise DownloadHTTPError('Configured repository object is absent.', 404)
                    if result['http_status'] not in (0, 200):
                        raise DownloadHTTPError('Configured HTTPS response was refused.', result['http_status'])
                    if process.returncode != 0 or result['status'] != 'complete' or result['http_status'] != 200:
                        raise OSError('The configured HTTPS repository transfer was refused or interrupted.')


def _worker():
    """Private body-only stdout / bounded status-only stderr protocol."""
    length, http_status, outcome = 0, 0, 'transfer'
    request_digest = ''
    connection = None
    try:
        if (len(sys.argv) != 3 or sys.argv[1] != '--fetch'
                or not re.fullmatch(r'[0-9a-f]{64}', sys.argv[2])):
            raise ValueError('Invalid private transport invocation.')
        raw = sys.stdin.buffer.read(65537)
        request_digest = hashlib.sha256(raw).hexdigest()
        if request_digest != sys.argv[2]:
            raise ValueError('The parent-owned HTTPS request changed.')
        request = json_value(raw, maximum=65536)
        if (type(request) is not dict or set(request) != {
                'schema', 'endpoint', 'url', 'tls_ca_pem', 'timeout', 'maximum'}
                or request['schema'] != 1
                or type(request['maximum']) is not int
                or not 1 <= request['maximum'] <= 16 * 1024**3):
            raise ValueError('Invalid private HTTPS request.')
        if (type(request['timeout']) not in (int, float)
                or not math.isfinite(request['timeout'])
                or not 0 < request['timeout'] <= 3600):
            raise ValueError('Invalid HTTPS request deadline.')
        # Parent termination remains authoritative when less than 50 ms is left.
        repository = HTTPSRepository(request['endpoint'], request['tls_ca_pem'],
                                     max(.05, request['timeout']))
        url = request['url']
        if type(url) is not str or not url.startswith(repository.endpoint):
            raise ValueError('Invalid HTTPS request scope.')
        suffix = url[len(repository.endpoint):]
        admitted, role_maximum = repository.resource('file:///' + suffix, request['maximum'])
        if admitted != url or request['maximum'] > role_maximum:
            raise ValueError('Invalid HTTPS request budget or object.')
        maximum = request['maximum']
        parsed = urlsplit(url)
        context = (ssl.create_default_context() if repository.tls_ca_pem is None else
                   ssl.create_default_context(cadata=repository.tls_ca_pem))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
            raise ValueError('Verified TLS is required.')
        connection = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443,
                                                timeout=repository.timeout, context=context)
        connection.request('GET', parsed.path, headers={
            'Accept-Encoding': 'identity', 'Connection': 'close',
            'User-Agent': 'Resonance-signed-update/1'})
        response = connection.getresponse()
        http_status = response.status
        headers = response.getheaders()
        if len(headers) > 64 or sum(len(a) + len(b) + 4 for a, b in headers) > 16384:
            raise ValueError('HTTP headers exceed the allowance.')
        values = {}
        for name, value in headers:
            name = name.casefold()
            if name in values and name in ('content-length', 'transfer-encoding', 'content-encoding'):
                raise ValueError('Ambiguous HTTP response headers.')
            values[name] = value
        if http_status == 404:
            outcome = 'not_found'
            return 1
        if http_status != 200:
            raise ValueError('Redirects and non-success HTTP responses are refused.')
        if values.get('content-encoding', 'identity').casefold() != 'identity' or 'content-range' in values:
            raise ValueError('Encoded and ranged responses are not accepted.')
        declared = values.get('content-length')
        transfer = values.get('transfer-encoding')
        if transfer is not None and (transfer.casefold() != 'chunked' or declared is not None):
            raise ValueError('Ambiguous HTTP framing.')
        if declared is not None and (not re.fullmatch(r'0|[1-9][0-9]*', declared)
                                     or int(declared) > maximum):
            raise ValueError('HTTP content length exceeds the allowance.')
        while True:
            block = response.read1(min(65536, maximum - length + 1))
            if not block:
                break
            if length + len(block) > maximum:
                raise ValueError('HTTP body exceeds the allowance.')
            sys.stdout.buffer.write(block)
            sys.stdout.buffer.flush()
            length += len(block)
        if declared is not None and length != int(declared):
            raise ValueError('HTTP body is truncated.')
        outcome = 'complete'
        return 0
    except Exception:
        return 1
    finally:
        if connection is not None:
            connection.close()
        sys.stderr.buffer.write(json_bytes({'schema': 1, 'status': outcome,
                                             'http_status': http_status, 'length': length,
                                             'request_sha256': request_digest}))
        sys.stderr.buffer.flush()


if __name__ == '__main__':
    raise SystemExit(_worker())

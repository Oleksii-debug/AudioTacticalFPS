"""Explicit finite publisher-only P7 resource acquisition; no model execution.

Never called by the product or the score collector. Every resource is pinned
before this program can run; first responses and failures are retained. There
are no retries, resume requests, package installers or remote code imports.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import plan6_p7_development as development
from carr_library import semantic_p7 as candidate
from carr_library import semantic_p7_registry as registry

ACQUISITION_SECONDS = 300.0
SOCKET_SECONDS = 20.0
CHUNK_BYTES = 64 * 1024
MAX_REDIRECTS = 5
ALLOWED_HOSTS = frozenset({
    'huggingface.co', 'cdn-lfs.huggingface.co', 'cdn-lfs-us-1.huggingface.co',
    'cdn-lfs-eu-1.huggingface.co', 'cas-bridge.xethub.hf.co',
    'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co',
})


def checked_url(url):
    value = urlsplit(url)
    if (value.scheme != 'https' or value.hostname not in ALLOWED_HOSTS
            or value.username is not None or value.password is not None
            or value.port not in (None, 443) or value.fragment):
        raise ValueError('Unexpected P7 publisher transport destination.')
    return value.hostname


class PublisherRedirects(HTTPRedirectHandler):
    def __init__(self):
        super().__init__()
        self.hosts = []

    def redirect_request(self, request, response, code, message, headers, newurl):
        host = checked_url(newurl)
        if len(self.hosts) >= MAX_REDIRECTS:
            raise ValueError('P7 publisher redirect bound exceeded.')
        self.hosts.append(host)
        return super().redirect_request(request, response, code, message, headers, newurl)


def download_first(row, destination, *, deadline, checkpoint):
    """One bounded GET; injectable stdlib opener is used only by inert tests."""
    url = 'https://huggingface.co/' + registry.REPO + '/resolve/' + registry.REVISION + '/' + row['path']
    checked_url(url)
    record = dict(path=row['path'], local=row['local'], url=url, status='STARTED', requests_started=0,
                  bytes_received=0, sha256=None, redirects=[], response_status=None)
    checkpoint(record)
    partial = destination.with_name(destination.name + '.partial')
    digest = sha256()
    redirect = PublisherRedirects()
    opener = build_opener(redirect)
    try:
        if monotonic() >= deadline:
            raise TimeoutError('Finite P7 acquisition deadline exceeded before request.')
        request = Request(url, headers={'User-Agent': 'Resonance-P7-Development/1', 'Accept-Encoding': 'identity'})
        with partial.open('xb') as stream:
            record['requests_started'] = 1
            checkpoint(record)
            with opener.open(request, timeout=min(SOCKET_SECONDS, max(.001, deadline - monotonic()))) as response:
                record['response_status'] = response.status
                record['final_host'] = checked_url(response.geturl())
                record['redirects'] = list(redirect.hosts)
                if response.status != 200:
                    raise ValueError('P7 requires an original complete HTTP200 response.')
                encoding = response.headers.get('Content-Encoding')
                if encoding not in (None, 'identity'):
                    raise ValueError('P7 publisher transformed the pinned bytes in transit.')
                raw_length = response.headers.get('Content-Length')
                record['content_length_header'] = raw_length
                if raw_length is not None:
                    if not raw_length.isascii() or not raw_length.isdecimal():
                        raise ValueError('Invalid publisher Content-Length.')
                    length = int(raw_length)
                    if not 0 < length <= row['maximum_bytes'] or row['bytes'] is not None and length != row['bytes']:
                        raise ValueError('Publisher size differs from the frozen P7 resource.')
                    record['content_length'] = length
                while True:
                    if monotonic() >= deadline:
                        raise TimeoutError('Finite P7 acquisition deadline exceeded.')
                    block = response.read(min(CHUNK_BYTES, row['maximum_bytes'] - record['bytes_received'] + 1))
                    if not block:
                        break
                    stream.write(block)
                    digest.update(block)
                    record['bytes_received'] += len(block)
                    if record['bytes_received'] > row['maximum_bytes']:
                        raise ValueError('P7 response exceeded its sealed resource bound.')
                stream.flush()
                os.fsync(stream.fileno())
                record['sha256'] = digest.hexdigest()
                if (record['bytes_received'] == 0 or row['bytes'] is not None and record['bytes_received'] != row['bytes']
                        or 'content_length' in record and record['bytes_received'] != record['content_length']
                        or record['sha256'] != row['sha256']):
                    raise ValueError('First P7 publisher response failed its pinned byte identity.')
                if monotonic() >= deadline:
                    raise TimeoutError('First P7 publisher response completed after its deadline.')
        # Both paths are inside one fresh private directory. No existing bundle
        # or prior failed download can be replaced by this first acquisition.
        if destination.exists() or destination.is_symlink():
            raise ValueError('Refusing to replace an existing P7 resource.')
        partial.rename(destination)
        record['status'] = 'VERIFIED'
    except (Exception, KeyboardInterrupt) as exc:
        if isinstance(exc, HTTPError):
            record['response_status'] = exc.code
            record['redirects'] = list(redirect.hosts)
            # Preserve the bounded original error body, never issue another GET.
            # Signed redirect queries are intentionally absent from the receipt.
            if monotonic() < deadline:
                try:
                    body = exc.read(8193)
                    error_path = destination.with_name(destination.name + '.http-error')
                    with error_path.open('xb') as stream:
                        stream.write(body[:8192])
                    record['http_error_body'] = dict(path=error_path.name, bytes=min(len(body), 8192),
                        sha256=sha256(body[:8192]).hexdigest(), truncated=len(body) > 8192)
                except Exception as body_error:
                    record['http_error_body'] = {'status': 'UNAVAILABLE', 'type': type(body_error).__name__}
            else:
                record['http_error_body'] = {'status': 'NOT_READ_AFTER_DEADLINE'}
        record.update(status='FAIL', sha256=digest.hexdigest(),
                      error={'type': type(exc).__name__, 'message': str(exc)})
        checkpoint(record)
        raise
    checkpoint(record)
    return record


def acquire(directory, expected_source, checkpoint):
    began = monotonic()
    report = dict(schema='plan6-p7-first-resource-acquisition/1', status='INCOMPLETE',
                  source_commit=expected_source, manifest=registry.manifest(), resources=[],
                  automatic_retry=False, model_imports=False, model_calls=0, production_activation=False)
    checkpoint(report)
    try:
        report['preflight'] = development.preflight(expected_source)
        root = Path(directory).absolute()
        if '..' in root.parts or root.exists() or root.is_symlink():
            raise ValueError('P7 acquisition requires a new private local directory.')
        for path in (*reversed(root.parent.parents), root.parent):
            candidate._unlinked_directory(path)
        root.mkdir(mode=0o700)
        for row in registry.manifest()['files']:
            report['resources'].append({})
            def progress(value):
                report['resources'][-1] = dict(value)
                checkpoint(report)
            download_first(row, root / row['local'], deadline=began + ACQUISITION_SECONDS, checkpoint=progress)
        candidate.verify_bundle(root)
        if monotonic() - began >= ACQUISITION_SECONDS:
            raise TimeoutError('P7 bundle verification exceeded the finite acquisition deadline.')
        report['status'] = 'VERIFIED_NO_MODEL_LOAD'
        report['model_identity'] = registry.manifest_identity()
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='FAIL', error={'type': type(exc).__name__, 'message': str(exc)})
    report['elapsed_seconds'] = monotonic() - began
    if report['elapsed_seconds'] >= ACQUISITION_SECONDS:
        report['status'] = 'FAIL'
        report.setdefault('error', {'type': 'TimeoutError', 'message': 'P7 acquisition completed after its fixed deadline.'})
    checkpoint(report)
    if monotonic() - began >= ACQUISITION_SECONDS and report['status'] == 'VERIFIED_NO_MODEL_LOAD':
        report.update(status='FAIL', elapsed_seconds=monotonic() - began,
                      error={'type': 'TimeoutError', 'message': 'P7 acquisition receipt publication exceeded its fixed deadline.'})
        checkpoint(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    if args.receipt.absolute().is_relative_to(args.destination.absolute()):
        parser.error('Acquisition receipt must be outside the exact model bundle.')
    with args.receipt.open('xb') as stream:
        stream.write(b'{"status":"INCOMPLETE"}\n')

    def checkpoint(value):
        with NamedTemporaryFile(dir=args.receipt.parent, prefix=args.receipt.name + '.', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(development.canonical(value) + b'\n')
        try:
            os.replace(temporary, args.receipt)
        finally:
            temporary.unlink(missing_ok=True)

    report = acquire(args.destination, args.expected_source, checkpoint)
    print(json.dumps({'status': report['status'], 'model_calls': 0, 'receipt': str(args.receipt)}))
    return 0 if report['status'] == 'VERIFIED_NO_MODEL_LOAD' else 1


if __name__ == '__main__':
    raise SystemExit(main())

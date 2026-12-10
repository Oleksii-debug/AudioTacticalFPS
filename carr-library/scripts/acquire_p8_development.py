"""One bounded first-CI transport of the exact prior P8 preparation artifact.

No publisher/model requests, export, native session, retry, resume or application
installation. The two verified runtime files are separate from original metadata.
The Actions artifact is an initial CI transport, never a permanent publisher.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import stat
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile

import plan6_p8_development as development
from carr_library import semantic_p8 as candidate
from carr_library import semantic_p8_registry as registry

REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
API = 'https://api.github.com/repos/' + REPOSITORY
ORIGINAL_SOURCE = '40ad8e881a4f6c08f2d55b03ad317209daf18045'
ORIGINAL_RUN = 48481060941
ORIGINAL_JOB = 148928493418
ORIGINAL_BRANCH = 'res11/plan6-p8-qwen3-resource-preparation-20261209'
ORIGINAL_WORKFLOW = '.github/workflows/res11-p8-qwen3-resource-preparation.yml'
ACQUISITION_SECONDS = 300.0
SOCKET_SECONDS = 20.0
CHUNK_BYTES = 64 * 1024
MAX_REDIRECTS = 3
MAX_API_BYTES = 1024 * 1024
MAX_ZIP_ENTRIES = 128
MAX_ZIP_UNCOMPRESSED = 1075455672 + 64 * 1024 * 1024


class AcquisitionError(ValueError):
    """Constant local reasons; never include signed redirect URLs or tokens."""


def require(condition, reason):
    if not condition:
        raise AcquisitionError(reason)


def remaining(deadline):
    value = deadline - monotonic()
    if value <= 0:
        raise TimeoutError('P8 acquisition deadline exceeded.')
    return value


def fixed_error(exc):
    return dict(type=type(exc).__name__,
                reason=str(exc) if isinstance(exc, AcquisitionError) else
                    'deadline_exceeded' if isinstance(exc, TimeoutError) else 'first_operation_failed')


def checked_url(url, *, api_only=False):
    require(type(url) is str and 0 < len(url) <= 16384, 'url_length')
    try:
        parsed = urlsplit(url)
        host, port = (parsed.hostname or '').lower(), parsed.port
    except ValueError:
        raise AcquisitionError('url_parse') from None
    require(parsed.scheme == 'https' and not parsed.username and not parsed.password
            and port in (None, 443) and not parsed.fragment, 'url_not_https')
    if api_only:
        require(host == 'api.github.com' and parsed.path.startswith('/repos/' + REPOSITORY + '/'),
                'unexpected_api_target')
    else:
        require(host == 'api.github.com' or host.endswith('.blob.core.windows.net')
                or host.endswith('.actions.githubusercontent.com')
                or host.endswith('.amazonaws.com') and '.s3' in host,
                'unexpected_artifact_host')
    return host


class NoAutomaticRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_first(url, destination, *, token, deadline, maximum, checkpoint,
                   expected_bytes=None, expected_sha256=None, allow_redirects=False):
    """Stream one logical GET and bounded redirects; authenticate only its first API request."""
    checked_url(url, api_only=True)
    require(type(token) is str and 20 <= len(token) <= 1024
            and '\r' not in token and '\n' not in token, 'missing_read_token')
    require(not destination.exists() and not destination.is_symlink(), 'existing_first_destination')
    record = dict(url=url, status='STARTED', logical_attempts=1, requests_started=0,
                  bytes_received=0, sha256=None, redirects=[], response_status=None,
                  automatic_retry=False)
    checkpoint(record)
    partial = destination.with_name(destination.name + '.partial')
    digest = sha256()
    opener = build_opener(NoAutomaticRedirect())
    current = url
    try:
        with partial.open('xb') as output:
            for redirect in range(MAX_REDIRECTS + 1):
                remaining(deadline)
                host = checked_url(current, api_only=redirect == 0 or not allow_redirects)
                headers = {'User-Agent': 'Resonance-P8-Development/1',
                           'Accept': 'application/vnd.github+json',
                           'Accept-Encoding': 'identity',
                           'X-GitHub-Api-Version': '2022-11-28'}
                if redirect == 0:
                    headers['Authorization'] = 'Bearer ' + token
                request = Request(current, headers=headers, method='GET')
                record['requests_started'] += 1
                checkpoint(record)
                try:
                    response = opener.open(request, timeout=min(SOCKET_SECONDS, remaining(deadline)))
                except HTTPError as exc:
                    record['response_status'] = exc.code
                    if exc.code in (301, 302, 303, 307, 308):
                        location = exc.headers.get('Location')
                        exc.close()
                        require(allow_redirects and redirect < MAX_REDIRECTS and location,
                                'unexpected_or_excess_redirect')
                        current = urljoin(current, location)
                        record['redirects'].append(checked_url(current))
                        continue
                    if monotonic() < deadline:
                        try:
                            body = exc.read(8193)
                            error_path = destination.with_name(destination.name + '.http-error')
                            with error_path.open('xb') as error_output:
                                error_output.write(body[:8192])
                            record['http_error_body'] = dict(path=error_path.name, bytes=min(len(body), 8192),
                                sha256=sha256(body[:8192]).hexdigest(), truncated=len(body) > 8192)
                        except Exception as body_error:
                            record['http_error_body'] = dict(status='UNAVAILABLE', type=type(body_error).__name__)
                    exc.close()
                    raise AcquisitionError('http_status_' + str(record['response_status'])) from None
                with response:
                    record['response_status'] = response.status
                    record['final_host'] = checked_url(response.geturl(), api_only=not allow_redirects)
                    require(response.status == 200, 'original_complete_http200_required')
                    require(response.headers.get('Content-Encoding') in (None, 'identity'),
                            'transformed_http_body')
                    declared = response.headers.get('Content-Length')
                    record['content_length_header'] = declared
                    if declared is not None:
                        require(declared.isascii() and declared.isdecimal()
                                and 0 < int(declared) <= maximum
                                and (expected_bytes is None or int(declared) == expected_bytes),
                                'http_content_length')
                        record['content_length'] = int(declared)
                    while True:
                        remaining(deadline)
                        block = response.read(min(CHUNK_BYTES, maximum - record['bytes_received'] + 1))
                        if not block:
                            break
                        output.write(block)
                        digest.update(block)
                        record['bytes_received'] += len(block)
                        require(record['bytes_received'] <= maximum, 'http_body_byte_bound')
                    output.flush()
                    os.fsync(output.fileno())
                    record['sha256'] = digest.hexdigest()
                    require(record['bytes_received'] > 0
                            and (expected_bytes is None or record['bytes_received'] == expected_bytes)
                            and (declared is None or record['bytes_received'] == int(declared))
                            and (expected_sha256 is None or record['sha256'] == expected_sha256),
                            'first_response_byte_identity')
                    remaining(deadline)
                    break
            else:
                raise AcquisitionError('redirect_exhausted')
        require(not destination.exists() and not destination.is_symlink(), 'existing_first_destination')
        partial.rename(destination)
        record['status'] = 'VERIFIED'
    except (Exception, KeyboardInterrupt) as exc:
        record.update(status='FAIL', sha256=digest.hexdigest(), error=fixed_error(exc))
        checkpoint(record)
        raise
    checkpoint(record)
    return record


def validate_original_metadata(run, jobs, artifacts):
    artifact = registry.manifest()['preparation_provenance']['original_artifact']
    require(type(run) is dict and type(run.get('id')) is int and run['id'] == ORIGINAL_RUN
            and run.get('head_sha') == ORIGINAL_SOURCE and run.get('head_branch') == ORIGINAL_BRANCH
            and type(run.get('run_attempt')) is int and run['run_attempt'] == 1
            and run.get('status') == 'completed' and run.get('conclusion') == 'success'
            and run.get('event') == 'push' and run.get('path') == ORIGINAL_WORKFLOW
            and run.get('repository', {}).get('full_name') == REPOSITORY,
            'original_run_identity_or_completion')
    require(type(jobs) is dict and type(jobs.get('total_count')) is int and jobs['total_count'] == 1
            and type(jobs.get('jobs')) is list and len(jobs['jobs']) == 1, 'original_job_count')
    job = jobs['jobs'][0]
    require(type(job.get('id')) is int and job['id'] == ORIGINAL_JOB
            and job.get('run_id') == ORIGINAL_RUN and type(job.get('run_attempt')) is int and job['run_attempt'] == 1
            and job.get('head_sha') == ORIGINAL_SOURCE
            and job.get('name') == 'PREPARATION_ONLY one fixed resource, zero inference'
            and job.get('status') == 'completed' and job.get('conclusion') == 'success',
            'original_job_identity_or_completion')
    require(type(artifacts) is dict and type(artifacts.get('total_count')) is int and artifacts['total_count'] == 1
            and type(artifacts.get('artifacts')) is list and len(artifacts['artifacts']) == 1,
            'original_artifact_count')
    value = artifacts['artifacts'][0]
    require(type(value.get('id')) is int and value['id'] == artifact['id']
            and value.get('name') == artifact['name']
            and type(value.get('size_in_bytes')) is int and value['size_in_bytes'] == artifact['bytes']
            and value.get('digest') == 'sha256:' + artifact['sha256'] and value.get('expired') is False
            and value.get('archive_download_url') == API + '/actions/artifacts/' + str(artifact['id']) + '/zip'
            and value.get('workflow_run', {}).get('id') == ORIGINAL_RUN
            and value['workflow_run'].get('head_sha') == ORIGINAL_SOURCE
            and value['workflow_run'].get('head_branch') == ORIGINAL_BRANCH,
            'original_artifact_identity_or_expiry')
    return artifact


def inspect_zip(archive, expected_rows):
    infos = archive.infolist()
    require(0 < len(infos) <= MAX_ZIP_ENTRIES, 'zip_entry_count')
    names, total, records = set(), 0, []
    expected = {row['path']: row for row in expected_rows}
    require(len(expected) == len(expected_rows), 'duplicate_sealed_member')
    selected = {}
    for info in infos:
        name = info.orig_filename
        require(name == info.filename, 'noncanonical_zip_path')
        require(type(name) is str and 0 < len(name) <= 300 and '\x00' not in name
                and '\\' not in name and ':' not in name and not name.startswith('/'),
                'unsafe_zip_path')
        path = PurePosixPath(name)
        require(all(part not in ('', '.', '..') for part in name.rstrip('/').split('/'))
                and name not in names and not path.is_absolute(), 'duplicate_or_unsafe_zip_path')
        names.add(name)
        mode = (info.external_attr >> 16) & 0xffff
        require(stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                and not info.flag_bits & 1
                and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                'unsafe_zip_member_type')
        require(type(info.file_size) is int and 0 <= info.file_size <= MAX_ZIP_UNCOMPRESSED,
                'zip_member_size')
        if info.is_dir():
            require(info.file_size == 0 and stat.S_IFMT(mode) in (0, stat.S_IFDIR), 'zip_directory_data')
        else:
            require(stat.S_IFMT(mode) in (0, stat.S_IFREG), 'zip_file_mode')
        total += info.file_size
        require(total <= MAX_ZIP_UNCOMPRESSED, 'zip_total_size')
        records.append(dict(path=name, bytes=info.file_size, compressed_bytes=info.compress_size,
                            crc32='%08x' % info.CRC, selected=name in expected))
        if name in expected:
            require(not info.is_dir() and info.file_size == expected[name]['bytes'],
                    'sealed_zip_member_size')
            selected[name] = info
    require(set(selected) == set(expected), 'missing_sealed_zip_member')
    return selected, records


def extract_first(archive, info, row, destination, *, deadline, checkpoint):
    record = dict(path=info.filename, local=row['local'], status='STARTED', bytes=0, sha256=None)
    checkpoint(record)
    require(not destination.exists() and not destination.is_symlink(), 'existing_extracted_destination')
    partial = destination.with_name(destination.name + '.partial')
    digest = sha256()
    try:
        with archive.open(info, 'r') as source, partial.open('xb') as output:
            while True:
                remaining(deadline)
                block = source.read(min(CHUNK_BYTES, row['bytes'] - record['bytes'] + 1))
                if not block:
                    break
                output.write(block)
                digest.update(block)
                record['bytes'] += len(block)
                require(record['bytes'] <= row['bytes'], 'extracted_member_byte_bound')
            output.flush()
            os.fsync(output.fileno())
        require(record['bytes'] == row['bytes'] and digest.hexdigest() == row['sha256'],
                'extracted_member_identity')
        remaining(deadline)
        require(not destination.exists() and not destination.is_symlink(), 'existing_extracted_destination')
        partial.rename(destination)
        record.update(status='VERIFIED', sha256=digest.hexdigest(), crc32='%08x' % info.CRC)
    except (Exception, KeyboardInterrupt) as exc:
        record.update(status='FAIL', sha256=digest.hexdigest(), error=fixed_error(exc))
        checkpoint(record)
        raise
    checkpoint(record)
    return record


def new_private_directory(path):
    root = Path(path).absolute()
    require('..' not in root.parts and not root.exists() and not root.is_symlink(),
            'new_private_directory_required')
    for parent in (*reversed(root.parent.parents), root.parent):
        candidate._unlinked_directory(parent)
    root.mkdir(mode=0o700)
    return root


def acquire(directory, evidence_directory, expected_source, checkpoint):
    began = monotonic()
    report = dict(schema='plan6-p8-first-resource-acquisition/1', status='INCOMPLETE',
                  source_commit=expected_source, manifest=registry.manifest(), resources=[],
                  metadata=[], transport=[], automatic_retry=False, model_imports=False,
                  model_calls=0, native_operator_calls=0, exports=0, publisher_requests=0,
                  production_activation=False, permanent_distribution=False)
    checkpoint(report)
    try:
        try:
            report['preflight'] = development.preflight(expected_source)
        except ValueError as exc:
            raise AcquisitionError('source_preflight: ' + str(exc)[:240]) from None
        model_path, evidence_path = Path(directory).absolute(), Path(evidence_directory).absolute()
        require(not model_path.is_relative_to(evidence_path) and not evidence_path.is_relative_to(model_path),
                'bundle_and_evidence_must_be_disjoint')
        evidence = new_private_directory(evidence_path)
        model = new_private_directory(model_path)
        metadata_directory = new_private_directory(evidence / 'metadata')
        token = os.environ.get('GH_TOKEN', '')
        bodies = []
        routes = (
            ('original-run-api.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/attempts/1'),
            ('original-jobs-api.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/attempts/1/jobs?per_page=100'),
            ('original-artifacts-api.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/artifacts?per_page=100'),
        )
        for name, route in routes:
            report['transport'].append({})
            def progress(value):
                report['transport'][-1] = dict(value)
                checkpoint(report)
            download_first(API + route, evidence / name, token=token,
                           deadline=began + ACQUISITION_SECONDS, maximum=MAX_API_BYTES, checkpoint=progress)
            bodies.append(development.decode(development.read_bytes(evidence / name, MAX_API_BYTES)))
        artifact = validate_original_metadata(*bodies)
        report['original_metadata_verified'] = True
        archive_path = evidence / 'original-preparation.zip'
        report['transport'].append({})
        def progress(value):
            report['transport'][-1] = dict(value)
            checkpoint(report)
        download_first(API + '/actions/artifacts/' + str(artifact['id']) + '/zip', archive_path,
                       token=token, deadline=began + ACQUISITION_SECONDS, maximum=artifact['bytes'],
                       expected_bytes=artifact['bytes'], expected_sha256=artifact['sha256'],
                       allow_redirects=True, checkpoint=progress)
        manifest = registry.manifest()
        with zipfile.ZipFile(archive_path, 'r') as archive:
            selected, inventory = inspect_zip(archive, manifest['files'] + manifest['metadata_files'])
            with (evidence / 'zip-inventory.json').open('xb') as output:
                output.write(development.canonical(dict(schema='plan6-p8-original-zip-inventory/1',
                    artifact_id=artifact['id'], zip_sha256=artifact['sha256'], entries=inventory)) + b'\n')
            for category, rows, destination in (
                    ('resources', manifest['files'], model),
                    ('metadata', manifest['metadata_files'], metadata_directory)):
                for row in rows:
                    report[category].append({})
                    def extracted(value):
                        report[category][-1] = dict(value)
                        checkpoint(report)
                    extract_first(archive, selected[row['path']], row, destination / row['local'],
                                  deadline=began + ACQUISITION_SECONDS, checkpoint=extracted)
        candidate.verify_bundle(model)
        remaining(began + ACQUISITION_SECONDS)
        report.update(status='VERIFIED_NO_MODEL_LOAD', model_identity=registry.manifest_identity(),
                      original_artifact=artifact, metadata_bytes=sum(row['bytes'] for row in manifest['metadata_files']),
                      model_bundle_bytes=registry.BUNDLE_BYTES)
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='FAIL', error=fixed_error(exc))
    report['elapsed_seconds'] = monotonic() - began
    if report['elapsed_seconds'] >= ACQUISITION_SECONDS:
        report['status'] = 'FAIL'
        report.setdefault('error', dict(type='TimeoutError', reason='deadline_exceeded'))
    checkpoint(report)
    if monotonic() - began >= ACQUISITION_SECONDS and report['status'] == 'VERIFIED_NO_MODEL_LOAD':
        report.update(status='FAIL', elapsed_seconds=monotonic() - began,
                      error=dict(type='TimeoutError', reason='receipt_publication_after_deadline'))
        checkpoint(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--evidence-directory', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    if any(args.receipt.absolute().is_relative_to(path.absolute())
           for path in (args.destination, args.evidence_directory)):
        parser.error('Acquisition receipt must be outside both fresh private directories.')
    with args.receipt.open('xb') as output:
        output.write(b'{"status":"INCOMPLETE"}\n')

    def checkpoint(value):
        with NamedTemporaryFile(dir=args.receipt.parent, prefix=args.receipt.name + '.', delete=False) as output:
            temporary = Path(output.name)
            output.write(development.canonical(value) + b'\n')
        try:
            os.replace(temporary, args.receipt)
        finally:
            temporary.unlink(missing_ok=True)

    report = acquire(args.destination, args.evidence_directory, args.expected_source, checkpoint)
    print(json.dumps({'status': report['status'], 'model_calls': 0, 'receipt': str(args.receipt)}))
    return 0 if report['status'] == 'VERIFIED_NO_MODEL_LOAD' else 1


if __name__ == '__main__':
    raise SystemExit(main())

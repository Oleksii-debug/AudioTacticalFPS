"""Preserve the first p7-ordinary campaign artifacts without model or product execution.

The checked-in manifest fixes one campaign, all three artifact identities and one
role per job. This reader makes read-only GitHub GETs, keeps the original ZIP,
checks all members without extracting them, and emits bounded base64 copies of
the ZIP and relevant original receipts. It never imports application code,
calls a model/evaluator, replaces outputs, or declares product acceptance.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import signal
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
import zipfile

REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
ORIGINAL_SOURCE = '8812860db7ba03cc9dc9fe213017eabbeba1bf50'
ORIGINAL_RUN = 48468655819
ORIGINAL_ATTEMPT = 1
ORIGINAL_BRANCH = 'res11/plan6-p7-ordinary-regression-20261209'
ORIGINAL_WORKFLOW = '.github/workflows/res11-p7-ordinary-regression.yml'
CUSTODY_BRANCH = 'res11/plan6-p7-ordinary-custody-sized-20261209'
API = 'https://api.github.com/repos/' + REPOSITORY
ROLES = ('ubuntu-source', 'windows-source', 'ordinary')
MAX_ZIP = 4 * 1024 * 1024
MAX_MEMBER = 8 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_MEMBERS = 4096
MAX_MANIFEST = 128 * 1024
MAX_STDOUT = 2 * MAX_TOTAL  # Fixed 64 MiB hard transport ceiling; ZIP bounds stay unchanged.
STDOUT_MARGIN = 64 * 1024
CHUNK_CHARS = 16384
COOPERATIVE_SECONDS = 240
HARD_SECONDS = 250
KILL_GRACE_SECONDS = 10

class CustodyError(Exception):
    """Messages are fixed codes, never URLs, response bodies or credentials."""


def require(condition, code):
    if not condition:
        raise CustodyError(code)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate_json_key')
        result[key] = value
    return result


def parse_json(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_ZIP, 'json_byte_bound')

    def constant(_):
        raise CustodyError('nonfinite_json')

    def number(value):
        result = float(value)
        require(math.isfinite(result), 'nonfinite_json')
        return result

    try:
        return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                          parse_constant=constant, parse_float=number)
    except (UnicodeError, ValueError, TypeError) as exc:
        raise CustodyError('invalid_json') from None


def first_bytes(path, raw):
    require(type(raw) is bytes, 'output_requires_bytes')
    with path.open('xb') as stream:
        stream.write(raw)


def first_json(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, indent=2) + '\n').encode('utf-8')
    first_bytes(path, raw)


def fixed_error(exc):
    if isinstance(exc, CustodyError):
        return str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        return 'http_status_' + str(exc.code)
    # URL-bearing exception strings and tracebacks must never reach output.
    return type(exc).__name__


def allowed_target(url, *, api_only=False):
    require(type(url) is str and len(url) <= 16384, 'redirect_length')
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or '').lower()
        port = parsed.port
    except ValueError:
        raise CustodyError('redirect_parse') from None
    require(parsed.scheme == 'https' and not parsed.username and not parsed.password
            and port in (None, 443) and not parsed.fragment, 'redirect_not_https')
    if api_only:
        require(host == 'api.github.com' and parsed.path.startswith('/repos/' + REPOSITORY + '/'),
                'unexpected_api_target')
    else:
        allowed = (host == 'api.github.com'
                   or host.endswith('.blob.core.windows.net')
                   or host.endswith('.actions.githubusercontent.com')
                   or (host.endswith('.amazonaws.com') and '.s3' in host))
        require(allowed, 'unexpected_artifact_host')
    return parsed


def request_headers(url, token, *, authenticated):
    allowed_target(url, api_only=authenticated)
    headers = {'User-Agent': 'res11-p7-ordinary-original-custody/1',
               'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28'}
    if authenticated:
        require(type(token) is str and 20 <= len(token) <= 1024
                and '\r' not in token and '\n' not in token, 'missing_read_token')
        headers['Authorization'] = 'Bearer ' + token
    return headers


class NoAutomaticRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def remaining(deadline):
    value = deadline - time.monotonic()
    require(value > 0, 'cooperative_deadline')
    return value


def fetch(url, *, token, deadline, maximum, allow_redirects, partial=None):
    """Read once; at most three HTTPS redirects; authenticate only first API GET."""
    allowed_target(url, api_only=True)
    opener = urllib.request.build_opener(NoAutomaticRedirect)
    current = url
    for redirect in range(4):
        # A signed artifact redirect receives no Authorization header, even if
        # a later redirect returns to api.github.com.
        headers = request_headers(current, token, authenticated=redirect == 0)
        request = urllib.request.Request(current, headers=headers, method='GET')
        try:
            response = opener.open(request, timeout=min(40.0, remaining(deadline)))
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                location = exc.headers.get('Location')
                exc.close()
                require(allow_redirects and redirect < 3 and location,
                        'unexpected_or_excess_redirect')
                current = urllib.parse.urljoin(current, location)
                allowed_target(current)
                continue
            code = exc.code
            exc.close()
            raise CustodyError('http_status_' + str(code)) from None
        with response:
            require(response.status == 200, 'unexpected_http_status')
            declared = response.headers.get('Content-Length')
            if declared is not None:
                require(declared.isdecimal() and 0 < int(declared) <= maximum,
                        'http_content_length')
            chunks = []
            total = 0
            with (partial.open('xb') if partial is not None else contextlib.nullcontext()) as output:
                while True:
                    remaining(deadline)
                    block = response.read(min(65536, maximum + 1 - total))
                    if not block:
                        break
                    total += len(block)
                    require(total <= maximum, 'http_body_byte_bound')
                    chunks.append(block)
                    if output is not None:
                        output.write(block)
            require(total > 0 and (declared is None or total == int(declared)),
                    'incomplete_http_body')
            return b''.join(chunks)
    raise CustodyError('redirect_exhausted')


def exact_keys(value, keys, code):
    require(type(value) is dict and set(value) == set(keys), code)


def positive_integer(value, maximum, code):
    require(type(value) is int and 0 < value <= maximum, code)


def expected_artifact_name(role):
    prefix = {'ubuntu-source': 'res11-p7-source-ubuntu-24.04-',
              'windows-source': 'res11-p7-source-windows-2022-',
              'ordinary': 'res11-p7-model-evaluation-'}.get(role)
    require(prefix is not None, 'unknown_artifact_role')
    return prefix + ORIGINAL_SOURCE


def validate_manifest(value):
    exact_keys(value, ('schema', 'repository', 'run', 'jobs', 'artifacts'),
               'manifest_keys')
    require(value['schema'] == 'res11-fixed-campaign-artifact-custody/1'
            and value['repository'] == REPOSITORY, 'manifest_schema_or_repository')
    run = value['run']
    exact_keys(run, ('id', 'attempt', 'source', 'branch', 'event', 'conclusion',
                     'workflow_path'), 'manifest_run_keys')
    require(run['id'] == ORIGINAL_RUN and type(run['id']) is int
            and run['attempt'] == ORIGINAL_ATTEMPT and type(run['attempt']) is int
            and run['source'] == ORIGINAL_SOURCE
            and run['event'] == 'push'
            and run['conclusion'] in ('success', 'failure')
            and run['branch'] == ORIGINAL_BRANCH
            and run['workflow_path'] == ORIGINAL_WORKFLOW,
            'manifest_run_binding')
    require(type(value['jobs']) is list and len(value['jobs']) == len(ROLES),
            'manifest_job_count')
    job_ids = set()
    names = set()
    for job in value['jobs']:
        exact_keys(job, ('id', 'name', 'conclusion'), 'manifest_job_keys')
        positive_integer(job['id'], 2**53 - 1, 'manifest_job_id')
        require(job['id'] not in job_ids
                and type(job['name']) is str and 0 < len(job['name']) <= 240
                and job['name'] not in names
                and job['conclusion'] in ('success', 'failure', 'cancelled', 'skipped',
                                           'timed_out', 'action_required',
                                           'neutral', 'stale'),
                'manifest_job_binding')
        job_ids.add(job['id'])
        names.add(job['name'])
    require(type(value['artifacts']) is list
            and len(value['artifacts']) == len(ROLES), 'manifest_artifact_count')
    roles = set()
    artifact_ids = set()
    artifact_names = set()
    artifact_jobs = set()
    for artifact in value['artifacts']:
        exact_keys(artifact, ('role', 'id', 'name', 'bytes', 'sha256', 'job_id'),
                   'manifest_artifact_keys')
        positive_integer(artifact['id'], 2**53 - 1, 'manifest_artifact_id')
        positive_integer(artifact['bytes'], MAX_ZIP, 'manifest_artifact_bytes')
        require(artifact['role'] in ROLES and artifact['role'] not in roles
                and artifact['id'] not in artifact_ids
                and type(artifact['name']) is str
                and re.fullmatch(r'[A-Za-z0-9_.-]{1,240}', artifact['name']) is not None
                and artifact['name'] not in artifact_names
                and artifact['name'] == expected_artifact_name(artifact['role'])
                and type(artifact['sha256']) is str
                and re.fullmatch(r'[0-9a-f]{64}', artifact['sha256']) is not None
                and type(artifact['job_id']) is int
                and artifact['job_id'] in job_ids
                and artifact['job_id'] not in artifact_jobs,
                'manifest_artifact_binding')
        roles.add(artifact['role'])
        artifact_ids.add(artifact['id'])
        artifact_names.add(artifact['name'])
        artifact_jobs.add(artifact['job_id'])
    require(roles == set(ROLES) and artifact_jobs == job_ids, 'manifest_role_coverage')
    return value


def read_manifest(path):
    with path.open('rb') as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    require(0 < len(raw) <= MAX_MANIFEST, 'manifest_byte_bound')
    return raw, validate_manifest(parse_json(raw))


def selected_member(role, name):
    # Preserve all JSON/TXT originals at every safe ZIP depth, irrespective of
    # ordinary status. Other original members remain in the exact ZIP.
    return role in ROLES and name.endswith(('.json', '.txt'))


def inspect_zip(raw, *, max_member=MAX_MEMBER, max_total=MAX_TOTAL,
                max_members=MAX_MEMBERS, role=None, selected=None, forbidden=b''):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_ZIP, 'zip_byte_bound')
    require(not forbidden or forbidden not in raw, 'artifact_contains_current_token')
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError):
        raise CustodyError('invalid_zip') from None
    with archive:
        members = archive.infolist()
        require(0 < len(members) <= max_members, 'zip_member_count')
        names = set()
        folded = set()
        total = 0
        inventory = []
        for member in members:
            name = member.filename
            original = getattr(member, 'orig_filename', name)
            parts = name[:-1].split('/') if name.endswith('/') else name.split('/')
            require(name and len(name) <= 512 and all(ord(c) >= 32 and ord(c) != 127 for c in name)
                    and '\x00' not in original and '\\' not in name and ':' not in name
                    and not PurePosixPath(name).is_absolute()
                    and all(part and part not in ('.', '..') for part in parts)
                    and name not in names and name.casefold() not in folded,
                    'unsafe_zip_member_name')
            names.add(name)
            folded.add(name.casefold())
            kind = stat.S_IFMT(member.external_attr >> 16)
            require(kind in (0, stat.S_IFREG, stat.S_IFDIR), 'unsafe_zip_member_type')
            require(not (member.flag_bits & 1), 'encrypted_zip_member')
            require(member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    'unexpected_zip_compression')
            require(0 <= member.file_size <= max_member, 'zip_member_byte_bound')
            total += member.file_size
            require(total <= max_total, 'zip_total_byte_bound')
            # Opening each bounded member checks the actual decompressed length
            # and CRC; no member is extracted to a filesystem path.
            try:
                with archive.open(member, 'r') as stream:
                    content = stream.read(max_member + 1)
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError):
                raise CustodyError('zip_member_crc_or_stream') from None
            require(len(content) == member.file_size and len(content) <= max_member,
                    'zip_actual_member_size')
            require(not forbidden or forbidden not in content, 'artifact_contains_current_token')
            if selected is not None and not member.is_dir() and selected_member(role, name):
                selected[name] = content
            inventory.append({'name': name, 'bytes': len(content),
                              'sha256': hashlib.sha256(content).hexdigest(),
                              'crc32': format(member.CRC, '08x'),
                              'directory': member.is_dir()})
        return {'members': len(members), 'uncompressed_bytes': total, 'files': inventory}


def validate_metadata(manifest, run, jobs, artifacts):
    expected = manifest['run']
    require(type(run) is dict and run.get('id') == expected['id']
            and run.get('run_attempt') == expected['attempt']
            and run.get('head_sha') == expected['source']
            and run.get('head_branch') == expected['branch']
            and run.get('path') == expected['workflow_path']
            and run.get('event') == expected['event']
            and run.get('status') == 'completed'
            and run.get('conclusion') == expected['conclusion']
            and run.get('repository', {}).get('full_name') == REPOSITORY,
            'original_run_identity')
    expected_jobs = {j['id']: j for j in manifest['jobs']}
    require(type(jobs) is dict and jobs.get('total_count') == len(expected_jobs)
            and type(jobs.get('jobs')) is list
            and len(jobs['jobs']) == len(expected_jobs), 'original_job_count')
    actual_jobs = {j.get('id'): j for j in jobs['jobs']}
    require(set(actual_jobs) == set(expected_jobs), 'original_job_ids')
    for job_id, pin in expected_jobs.items():
        actual = actual_jobs[job_id]
        require(actual.get('run_id') == ORIGINAL_RUN
                and actual.get('run_attempt') == ORIGINAL_ATTEMPT
                and actual.get('head_sha') == ORIGINAL_SOURCE
                and actual.get('head_branch') == expected['branch']
                and actual.get('name') == pin['name']
                and actual.get('status') == 'completed'
                and actual.get('conclusion') == pin['conclusion'],
                'original_job_binding')
    expected_artifacts = {a['id']: a for a in manifest['artifacts']}
    require(type(artifacts) is dict
            and artifacts.get('total_count') == len(expected_artifacts)
            and type(artifacts.get('artifacts')) is list
            and len(artifacts['artifacts']) == len(expected_artifacts),
            'original_artifact_count')
    actual_artifacts = {a.get('id'): a for a in artifacts['artifacts']}
    require(set(actual_artifacts) == set(expected_artifacts), 'original_artifact_ids')
    for artifact_id, pin in expected_artifacts.items():
        actual = actual_artifacts[artifact_id]
        require(actual.get('name') == pin['name']
                and actual.get('size_in_bytes') == pin['bytes']
                and actual.get('digest') == 'sha256:' + pin['sha256']
                and actual.get('expired') is False
                and actual.get('workflow_run', {}).get('id') == ORIGINAL_RUN
                and actual.get('workflow_run', {}).get('head_sha') == ORIGINAL_SOURCE,
                'original_artifact_binding')


def execution_context():
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
            and os.environ.get('GITHUB_EVENT_NAME') == 'push'
            and os.environ.get('GITHUB_REF') == 'refs/heads/' + CUSTODY_BRANCH,
            'custody_execution_context')


def emit_payload(pin, kind, path, raw, manifest_sha256):
    encoded = base64.b64encode(raw).decode('ascii')
    count = math.ceil(len(encoded) / CHUNK_CHARS)
    stream_id = kind + ':' + path
    summary = {'schema': 'res11-original-custody-payload/1',
               'stream_id': stream_id, 'kind': kind, 'artifact_id': pin['id'],
               'role': pin['role'], 'path': path, 'bytes': len(raw),
               'sha256': hashlib.sha256(raw).hexdigest(), 'chunks': count,
               'encoding': 'base64', 'manifest_sha256': manifest_sha256,
               'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
               'original_source': ORIGINAL_SOURCE}
    print('P7_ORDINARY_CUSTODY_V1_START ' + json.dumps(summary, sort_keys=True), flush=True)
    for index in range(count):
        print('P7_ORDINARY_CUSTODY_V1_CHUNK ' + json.dumps({
            'stream_id': stream_id, 'artifact_id': pin['id'], 'index': index,
            'base64': encoded[index * CHUNK_CHARS:(index + 1) * CHUNK_CHARS]},
            sort_keys=True), flush=True)
    print('P7_ORDINARY_CUSTODY_V1_END ' + json.dumps(summary, sort_keys=True), flush=True)


def payload_wire_size(pin, kind, path, size, manifest_sha256):
    """Count unchanged ASCII JSON framing and exact base64 expansion from a byte size."""
    require(type(size) is int and 0 <= size <= MAX_MEMBER, 'budget_payload_size')
    require(type(path) is str and 0 < len(path) <= 512, 'budget_payload_path')
    encoded = 4 * ((size + 2) // 3)
    chunks = (encoded + CHUNK_CHARS - 1) // CHUNK_CHARS
    stream_id = kind + ':' + path
    summary = {'schema': 'res11-original-custody-payload/1',
               'stream_id': stream_id, 'kind': kind, 'artifact_id': pin['id'],
               'role': pin['role'], 'path': path, 'bytes': size,
               'sha256': '0' * 64, 'chunks': chunks,
               'encoding': 'base64', 'manifest_sha256': manifest_sha256,
               'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
               'original_source': ORIGINAL_SOURCE}
    def framed(marker, value):
        return len((marker + ' ' + json.dumps(value, sort_keys=True) + '\n').encode('utf-8'))
    headers = framed('P7_ORDINARY_CUSTODY_V1_START', summary)
    headers += framed('P7_ORDINARY_CUSTODY_V1_END', summary)
    for index in range(chunks):
        headers += framed('P7_ORDINARY_CUSTODY_V1_CHUNK', {
            'stream_id': stream_id, 'artifact_id': pin['id'], 'index': index,
            'base64': ''})
    return {'kind': kind, 'path': path, 'raw_bytes': size,
            'base64_bytes': encoded, 'chunks': chunks, 'framing_bytes': headers,
            'wire_bytes': encoded + headers}


def transport_budget(pin, payload_sizes, inspection, receipt, result, manifest_sha256):
    """Derive one finite transport bound after all original ZIP checks have passed."""
    require(type(inspection['members']) is int
            and 0 < inspection['members'] <= MAX_MEMBERS
            and type(inspection['uncompressed_bytes']) is int
            and 0 <= inspection['uncompressed_bytes'] <= MAX_TOTAL,
            'budget_original_zip_limits')
    require(len(payload_sizes) <= MAX_MEMBERS + 5, 'budget_stream_count')
    payloads = [payload_wire_size(pin, kind, path, size, manifest_sha256)
                for kind, path, size in payload_sizes]
    intake_bytes = len(('P7_ORDINARY_CUSTODY_V1_INTAKE '
                       + json.dumps(receipt, sort_keys=True) + '\n').encode('utf-8'))
    # The hard ceiling has at least as many decimal digits as the derived limit.
    upper_result = dict(result, stdout_maximum_bytes=MAX_STDOUT)
    result_bytes = len(('P7_ORDINARY_CUSTODY_V1_RESULT '
                       + json.dumps(upper_result, sort_keys=True) + '\n').encode('utf-8'))
    report = {'schema': 'res11-p7-ordinary-custody-transport-budget/1',
              'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
              'original_source': ORIGINAL_SOURCE, 'role': pin['role'],
              'original_zip_bytes': pin['bytes'], 'original_zip_sha256': pin['sha256'],
              'manifest_sha256': manifest_sha256,
              'original_members': inspection['members'],
              'original_uncompressed_bytes': inspection['uncompressed_bytes'],
              'original_uncompressed_limit_bytes': MAX_TOTAL,
              'original_member_limit_bytes': MAX_MEMBER,
              'payloads': payloads,
              'base64_payload_bytes': sum(p['base64_bytes'] for p in payloads),
              'payload_framing_bytes': sum(p['framing_bytes'] for p in payloads),
              'intake_frame_bytes': intake_bytes, 'result_frame_upper_bytes': result_bytes,
              'budget_frame_upper_bytes': MAX_STDOUT,
              'fixed_margin_bytes': STDOUT_MARGIN,
              'hard_stdout_ceiling_bytes': MAX_STDOUT,
              'derived_stdout_limit_bytes': MAX_STDOUT,
              'model_calls': 0, 'evaluation_calls': 0}
    def budget_line(value):
        return ('P7_ORDINARY_TRANSPORT_BUDGET '
                + json.dumps(value, sort_keys=True) + '\n').encode('utf-8')
    budget_upper = len(budget_line(report))
    limit = (report['base64_payload_bytes'] + report['payload_framing_bytes']
             + intake_bytes + result_bytes + budget_upper + STDOUT_MARGIN)
    require(limit <= MAX_STDOUT, 'derived_stdout_hard_ceiling')
    report['budget_frame_upper_bytes'] = budget_upper
    report['derived_stdout_limit_bytes'] = limit
    line = budget_line(report)
    require(len(line) <= budget_upper, 'budget_record_byte_bound')
    return report, line


def collect(directory, manifest_path, role):
    execution_context()
    started = time.monotonic()
    deadline = started + COOPERATIVE_SECONDS
    manifest_raw, manifest = read_manifest(manifest_path)
    manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
    require(role in ROLES, 'unknown_custody_role')
    pin = next(a for a in manifest['artifacts'] if a['role'] == role)
    require(directory.is_dir(), 'owned_output_missing')
    first_bytes(directory / 'fixed-manifest.json', manifest_raw)
    token = os.environ.get('P7_ORDINARY_CUSTODY_GITHUB_TOKEN', '')
    fetched = {}
    raw_metadata = {}
    for name, suffix in (
            ('run.json', '/actions/runs/' + str(ORIGINAL_RUN)),
            ('jobs.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/jobs?per_page=100'),
            ('artifacts.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/artifacts?per_page=100')):
        raw = fetch(API + suffix, token=token, deadline=deadline,
                    maximum=MAX_ZIP, allow_redirects=False)
        first_bytes(directory / name, raw)
        fetched[name] = parse_json(raw)
        raw_metadata[name] = raw
    validate_metadata(manifest, fetched['run.json'], fetched['jobs.json'],
                      fetched['artifacts.json'])
    originals = directory / 'originals'
    originals.mkdir(exist_ok=False)
    raw = fetch(API + '/actions/artifacts/' + str(pin['id']) + '/zip',
                token=token, deadline=deadline, maximum=MAX_ZIP,
                allow_redirects=True, partial=originals / (role + '.zip.partial'))
    require(len(raw) == pin['bytes'] and hashlib.sha256(raw).hexdigest() == pin['sha256'],
            'original_zip_digest_or_size')
    # The exact original is preserved before inspection; failure never overwrites it.
    first_bytes(originals / (role + '.zip'), raw)
    selected = {}
    inspection = inspect_zip(raw, role=role, selected=selected,
                             forbidden=token.encode('utf-8'))
    source_members = []
    for name, content in selected.items():
        if PurePosixPath(name).name in ('source-commit.txt', 'tested-commit.txt'):
            require(content.decode('utf-8-sig').strip() == ORIGINAL_SOURCE,
                    'source_commit_member_binding')
            source_members.append(name)
    selected_inventory = [{'name': name, 'bytes': len(content),
                           'sha256': hashlib.sha256(content).hexdigest()}
                          for name, content in sorted(selected.items())]
    receipt = {'schema': 'res11-p7-ordinary-original-zip-intake/1', 'status': 'VERIFIED',
               **pin, 'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
               'original_source': ORIGINAL_SOURCE, 'manifest_sha256': manifest_sha,
               'inspection': inspection, 'selected_text_members': selected_inventory,
               'source_commit_members_verified': source_members,
               'original_bytes_repacked': False, 'members_extracted': False,
               'source_of_member_selection': 'frozen generic paths, before new outputs read',
               'payload_semantics': 'original bytes; no model/evaluator/quality judgment'}
    first_json(directory / 'intake.json', receipt)
    result = {'schema': 'res11-p7-ordinary-original-custody/1', 'status': 'PASS',
              'source_commit': os.environ.get('GITHUB_SHA'),
              'custody_run_id': os.environ.get('GITHUB_RUN_ID'),
              'custody_run_attempt': 1, 'original_source': ORIGINAL_SOURCE,
              'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
              'manifest_sha256': manifest_sha,
              'verified_artifact': {k: pin[k] for k in ('id', 'role', 'name', 'bytes', 'sha256', 'job_id')},
              'members_verified': inspection['members'],
              'selected_members_transferred': len(selected_inventory),
              'model_calls': 0, 'evaluation_calls': 0, 'automatic_retry': False,
              'original_outputs_replaced': False, 'artifact_download_attempts': 1,
              'metadata_requests': 3, 'stdout_maximum_bytes': MAX_STDOUT,
              'elapsed_seconds': round(time.monotonic() - started, 6),
              'independent_quality': 'NOT_ASSESSED_BY_CUSTODY_READER',
              'plan6_acceptance': 'NOT_DECIDED'}
    payload_sizes = [('manifest', 'fixed-manifest.json', len(manifest_raw))]
    payload_sizes += [('metadata', name, len(content))
                      for name, content in sorted(raw_metadata.items())]
    payload_sizes.append(('zip', role + '.zip', len(raw)))
    payload_sizes += [('member', name, len(content))
                      for name, content in sorted(selected.items())]
    budget, budget_line = transport_budget(pin, payload_sizes, inspection,
                                           receipt, result, manifest_sha)
    result['stdout_maximum_bytes'] = budget['derived_stdout_limit_bytes']
    first_json(directory / 'transport-budget.json', budget)
    sys.stdout.buffer.write(budget_line)
    sys.stdout.buffer.flush()
    # Assemble before publishing: an oversized stream cannot leave an apparently
    # complete subset in stdout. ZIP and first intake remain in the upload.
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        print('P7_ORDINARY_CUSTODY_V1_INTAKE ' + json.dumps(receipt, sort_keys=True))
        emit_payload(pin, 'manifest', 'fixed-manifest.json', manifest_raw, manifest_sha)
        for name, content in sorted(raw_metadata.items()):
            emit_payload(pin, 'metadata', name, content, manifest_sha)
        emit_payload(pin, 'zip', role + '.zip', raw, manifest_sha)
        for name, content in sorted(selected.items()):
            emit_payload(pin, 'member', name, content, manifest_sha)
        print('P7_ORDINARY_CUSTODY_V1_RESULT ' + json.dumps(result, sort_keys=True))
    stdout = buffer.getvalue().encode('utf-8')
    remaining(deadline)
    require(len(budget_line) + len(stdout) <= budget['derived_stdout_limit_bytes']
            <= MAX_STDOUT, 'stdout_total_byte_bound')
    first_json(directory / 'custody-summary.json', result)
    sys.stdout.buffer.write(stdout)
    sys.stdout.buffer.flush()
    return 0


def supervise(directory, manifest_path, role):
    execution_context()
    manifest_raw, _ = read_manifest(manifest_path)
    manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
    require(role in ROLES, 'unknown_custody_role')
    expected = os.environ.get('GITHUB_SHA', '')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                     text=True, stderr=subprocess.DEVNULL).strip()
    require(len(expected) == 40 and expected == actual, 'custody_source_checkout')
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD', '--'])
    directory.mkdir(exist_ok=False)
    started = time.monotonic()
    process = subprocess.Popen([sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                'collect', '--output', str(directory.resolve()),
                                '--manifest', str(manifest_path.resolve()), '--role', role],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    timed_out = False
    termination_confirmed = False
    try:
        stdout, stderr = process.communicate(timeout=HARD_SECONDS)
        termination_confirmed = process.poll() is not None
    except subprocess.TimeoutExpired as first_timeout:
        timed_out = True
        stdout = first_timeout.output or b''
        stderr = first_timeout.stderr or b''
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            stdout, stderr = process.communicate(timeout=KILL_GRACE_SECONDS / 2)
        except subprocess.TimeoutExpired as second_timeout:
            stdout = second_timeout.output or stdout
            stderr = second_timeout.stderr or stderr
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                stdout, stderr = process.communicate(timeout=KILL_GRACE_SECONDS / 2)
            except subprocess.TimeoutExpired as final_timeout:
                stdout = final_timeout.output or stdout
                stderr = final_timeout.stderr or stderr
        termination_confirmed = process.poll() is not None
    # The child only emits fixed metadata and verified base64 originals. Its
    # failures are fixed codes. Never print raw urllib exceptions or stderr.
    first_bytes(directory / 'custody-stdout.log', stdout)
    first_bytes(directory / 'custody-stderr.log', stderr)
    record = {'schema': 'res11-p7-ordinary-custody-process/1',
              'source_commit': actual, 'role': role, 'hard_seconds': HARD_SECONDS,
              'custody_run_id': os.environ.get('GITHUB_RUN_ID'),
              'custody_run_attempt': 1, 'manifest_sha256': manifest_sha,
              'kill_grace_seconds': KILL_GRACE_SECONDS, 'attempts': 1,
              'automatic_retry': False, 'timed_out': timed_out,
              'termination_confirmed': termination_confirmed,
              'returncode': process.returncode,
              'elapsed_seconds': round(time.monotonic() - started, 6),
              'model_calls': 0, 'evaluation_calls': 0}
    first_json(directory / 'custody-process.json', record)
    sys.stdout.buffer.write(stdout)
    sys.stdout.buffer.flush()
    print('P7_ORDINARY_CUSTODY_V1_PROCESS ' + json.dumps(record, sort_keys=True), flush=True)
    require(not timed_out and termination_confirmed and process.returncode == 0,
            'custody_worker_incomplete')
    return 0


def self_test():
    checks = []

    def passed(name, action):
        action()
        checks.append(name)

    def rejected(action):
        try:
            action()
        except (CustodyError, zipfile.BadZipFile):
            return
        raise AssertionError('Expected rejection')

    def make_zip(entries):
        out = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_STORED) as archive:
                for name, data in entries:
                    archive.writestr(name, data)
        return out.getvalue()

    valid = make_zip([('receipt.json', b'{"status":"original"}')])
    passed('valid ZIP CRC and exact member bytes',
           lambda: require(inspect_zip(valid)['members'] == 1, 'test_valid_zip'))
    for name in ('../escape', '/absolute', 'C:/drive', 'a\\b', './hidden'):
        passed('reject member ' + name,
               lambda name=name: rejected(lambda: inspect_zip(make_zip([(name, b'x')]))))
    passed('reject duplicate member',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'x'), ('a', b'y')]))))
    passed('reject case-fold duplicate',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'x'), ('A', b'y')]))))
    link = zipfile.ZipInfo('link')
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    passed('reject symbolic link',
           lambda: rejected(lambda: inspect_zip(make_zip([(link, b'target')]))))
    passed('reject member byte overflow',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'abc')]), max_member=2)))
    passed('reject total byte overflow',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'ab'), ('b', b'cd')]), max_total=3)))
    passed('reject member count overflow',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'a'), ('b', b'b')]), max_members=1)))
    corrupt = bytearray(valid)
    pos = bytes(corrupt).find(b'{"status":"original"}')
    require(pos >= 0, 'test_crc_payload')
    corrupt[pos] ^= 1
    passed('reject CRC mutation', lambda: rejected(lambda: inspect_zip(bytes(corrupt))))
    for bad in ('http://api.github.com/repos/' + REPOSITORY + '/x',
                'https://token@api.github.com/repos/' + REPOSITORY + '/x',
                'https://api.github.com.evil.invalid/x',
                'https://localhost/x'):
        passed('reject unsafe HTTPS target',
               lambda bad=bad: rejected(lambda: allowed_target(bad)))
    passed('authorize only fixed GitHub API origin',
           lambda: require('Authorization' in request_headers(API + '/actions/runs/1',
                                   'x' * 40, authenticated=True), 'test_initial_auth'))
    passed('strip authorization from artifact redirect',
           lambda: require('Authorization' not in request_headers(
               'https://example.blob.core.windows.net/artifact?sig=placeholder',
               'x' * 40, authenticated=False), 'test_redirect_auth'))
    passed('reject API redirect with credentials',
           lambda: rejected(lambda: request_headers(
               'https://example.blob.core.windows.net/x', 'x' * 40, authenticated=True)))
    passed('reject duplicate JSON',
           lambda: rejected(lambda: parse_json(b'{"x":1,"x":2}')))
    passed('reject nonfinite JSON',
           lambda: rejected(lambda: parse_json(b'{"x":1e999}')))
    raw = b'custody-round-trip' * 2000
    pin = {'id': 1, 'role': 'ubuntu-source'}
    with contextlib.redirect_stdout(io.StringIO()) as capture:
        emit_payload(pin, 'member', 'synthetic.txt', raw, '0' * 64)
    records = capture.getvalue().splitlines()
    chunks = [json.loads(line[len('P7_ORDINARY_CUSTODY_V1_CHUNK '):])
              for line in records if line.startswith('P7_ORDINARY_CUSTODY_V1_CHUNK ')]
    passed('base64 markers preserve exact bytes and consecutive chunk order',
           lambda: require([c['index'] for c in chunks] == list(range(len(chunks)))
                           and all(len(c['base64']) <= CHUNK_CHARS for c in chunks)
                           and base64.b64decode(''.join(c['base64'] for c in chunks), validate=True) == raw,
                           'test_base64_chunks'))
    passed('strip authorization when redirect returns to API',
           lambda: require('Authorization' not in request_headers(
               API + '/actions/artifacts/1/zip', 'x' * 40, authenticated=False),
               'test_return_api_auth'))
    passed('select all original ordinary receipts without status filtering',
           lambda: require(all(selected_member('ordinary', name)
                       for name in ('features.json', 'selection.json', 'acquisition.json',
                                    'preflight.json', 'collection-process.json',
                                    'firewall-before.json', 'firewall-after.json',
                                    'firewall-cleanup.json', 'first-error.txt')),
                           'test_selected_ordinary'))
    passed('select every nested JSON and TXT original',
           lambda: require(selected_member('ordinary', 'nested/first-failure.txt')
                           and selected_member('ubuntu-source', 'nested/source-results.json')
                           and selected_member('windows-source', 'tested-commit.txt'),
                           'test_nested_selection'))
    passed('keep nontext members only in original ZIP and reject foreign roles',
           lambda: require(not selected_member('ordinary', 'graph.onnx')
                           and not selected_member('source', 'features.json'),
                           'test_selection_scope'))
    picked = {}
    selection_zip = make_zip([('features.json', b'not valid JSON'),
                              ('nested/first-failure.txt', b'first error remains original'),
                              ('unchanged.bin', b'kept in ZIP')])
    selection_intake = inspect_zip(selection_zip, role='ordinary', selected=picked)
    passed('preserve failed or malformed original receipts as exact bytes',
           lambda: require(picked == {'features.json': b'not valid JSON',
                                     'nested/first-failure.txt': b'first error remains original'}
                           and selection_intake['members'] == 3, 'test_malformed_original'))
    passed('reject current token in decompressed original',
           lambda: rejected(lambda: inspect_zip(make_zip([('a', b'a-secret-token')]),
                                                forbidden=b'secret-token')))
    passed('reject control characters in member names',
           lambda: rejected(lambda: inspect_zip(make_zip([('unsafe\nname', b'x')]))))
    synthetic_manifest = {
        'schema': 'res11-fixed-campaign-artifact-custody/1',
        'repository': REPOSITORY,
        'run': {'id': ORIGINAL_RUN, 'attempt': 1, 'source': ORIGINAL_SOURCE,
                'branch': ORIGINAL_BRANCH, 'event': 'push',
                'conclusion': 'failure', 'workflow_path': ORIGINAL_WORKFLOW},
        'jobs': [{'id': i + 1, 'name': role, 'conclusion': 'success'}
                 for i, role in enumerate(ROLES)],
        'artifacts': [{'role': role, 'id': i + 100, 'name': expected_artifact_name(role),
                       'bytes': 1, 'sha256': '0' * 64, 'job_id': i + 1}
                      for i, role in enumerate(ROLES)],
    }
    passed('accept complete fixed campaign manifest',
           lambda: validate_manifest(synthetic_manifest))

    def changed_manifest(change):
        clone = json.loads(json.dumps(synthetic_manifest))
        change(clone)
        return clone

    passed('reject missing campaign artifact role',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['artifacts'].pop()))))
    passed('reject substituted original source',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['run'].__setitem__('source', '0' * 40)))))
    passed('reject duplicate artifact role',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['artifacts'][1].__setitem__('role', 'ubuntu-source')))))
    passed('reject oversized fixed artifact',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['artifacts'][0].__setitem__('bytes', MAX_ZIP + 1)))))
    passed('reject unpinned manifest keys',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m.__setitem__('alternate_download_url', 'https://example.invalid')))))
    passed('reject output paths disguised as artifact roles',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['artifacts'][0].__setitem__('role', '../escape')))))
    passed('reject duplicate artifact-to-job mapping',
           lambda: rejected(lambda: validate_manifest(changed_manifest(
               lambda m: m['artifacts'][1].__setitem__('job_id', 1)))))
    synthetic_run = {
        'id': ORIGINAL_RUN, 'run_attempt': 1, 'head_sha': ORIGINAL_SOURCE,
        'head_branch': synthetic_manifest['run']['branch'],
        'path': synthetic_manifest['run']['workflow_path'], 'event': 'push',
        'status': 'completed', 'conclusion': 'failure',
        'repository': {'full_name': REPOSITORY},
    }
    synthetic_jobs = {'total_count': len(ROLES), 'jobs': [
        {'id': job['id'], 'run_id': ORIGINAL_RUN, 'run_attempt': 1,
         'head_sha': ORIGINAL_SOURCE, 'head_branch': synthetic_manifest['run']['branch'],
         'name': job['name'], 'status': 'completed', 'conclusion': job['conclusion']}
        for job in synthetic_manifest['jobs']]}
    synthetic_artifacts = {'total_count': len(ROLES), 'artifacts': [
        {'id': pin['id'], 'name': pin['name'], 'size_in_bytes': pin['bytes'],
         'digest': 'sha256:' + pin['sha256'], 'expired': False,
         'workflow_run': {'id': ORIGINAL_RUN, 'head_sha': ORIGINAL_SOURCE}}
        for pin in synthetic_manifest['artifacts']]}
    passed('accept complete exact API run jobs and artifact metadata',
           lambda: validate_metadata(synthetic_manifest, synthetic_run,
                                     synthetic_jobs, synthetic_artifacts))

    def mutated_metadata(target, change):
        run, jobs, artifacts = json.loads(json.dumps(
            [synthetic_run, synthetic_jobs, synthetic_artifacts]))
        change({'run': run, 'jobs': jobs, 'artifacts': artifacts}[target])
        validate_metadata(synthetic_manifest, run, jobs, artifacts)

    passed('reject API run from another source',
           lambda: rejected(lambda: mutated_metadata('run',
               lambda r: r.__setitem__('head_sha', '0' * 40))))
    passed('reject API original attempt two',
           lambda: rejected(lambda: mutated_metadata('run',
               lambda r: r.__setitem__('run_attempt', 2))))
    passed('reject API artifact digest mutation',
           lambda: rejected(lambda: mutated_metadata('artifacts',
               lambda a: a['artifacts'][0].__setitem__('digest', 'sha256:' + '1' * 64))))
    passed('reject API artifact bound to another run',
           lambda: rejected(lambda: mutated_metadata('artifacts',
               lambda a: a['artifacts'][0]['workflow_run'].__setitem__('id', ORIGINAL_RUN + 1))))
    passed('reject expired original artifact',
           lambda: rejected(lambda: mutated_metadata('artifacts',
               lambda a: a['artifacts'][0].__setitem__('expired', True))))
    passed('reject API job name substitution',
           lambda: rejected(lambda: mutated_metadata('jobs',
               lambda j: j['jobs'][0].__setitem__('name', 'different-job'))))
    passed('reject API job conclusion substitution',
           lambda: rejected(lambda: mutated_metadata('jobs',
               lambda j: j['jobs'][0].__setitem__('conclusion', 'failure'))))
    passed('reject incomplete API artifact collection',
           lambda: rejected(lambda: mutated_metadata('artifacts',
               lambda a: a['artifacts'].pop())))
    def check_payload_budget(raw, path):
        pin = {'id': 1, 'role': 'ordinary'}
        with contextlib.redirect_stdout(io.StringIO()) as captured:
            emit_payload(pin, 'member', path, raw, '0' * 64)
        expected = payload_wire_size(pin, 'member', path, len(raw), '0' * 64)
        require(len(captured.getvalue().encode('utf-8')) == expected['wire_bytes'],
                'test_payload_budget_exact')

    passed('transport budget exact empty and base64 remainder framing',
           lambda: [check_payload_budget(b'x' * size, 'receipt.json')
                    for size in (0, 1, 2, 3)])
    passed('transport budget exact multichunk Unicode framing',
           lambda: check_payload_budget(b'x' * (CHUNK_CHARS + 1),
                                         '\u0442\u0435\u0441\u0442/\U0001f680.txt'))
    def check_derived_budget():
        pin = {'id': 1, 'role': 'ordinary', 'bytes': 1, 'sha256': '0' * 64}
        inspection = {'members': 1, 'uncompressed_bytes': 3}
        receipt = {'synthetic': True}
        result = {'synthetic': True, 'stdout_maximum_bytes': MAX_STDOUT}
        sizes = [('member', 'receipt.json', 3)]
        budget, line = transport_budget(pin, sizes, inspection, receipt, result, '0' * 64)
        calculated = (budget['base64_payload_bytes'] + budget['payload_framing_bytes']
                      + budget['intake_frame_bytes'] + budget['result_frame_upper_bytes']
                      + budget['budget_frame_upper_bytes'] + STDOUT_MARGIN)
        require(budget['derived_stdout_limit_bytes'] == calculated
                and len(line) <= budget['budget_frame_upper_bytes']
                and calculated < MAX_STDOUT, 'test_derived_budget')
    passed('transport budget fixed margin and finite ceiling', check_derived_budget)
    passed('transport budget retains original uncompressed limit',
           lambda: rejected(lambda: transport_budget(
               {'id': 1, 'role': 'ordinary', 'bytes': 1, 'sha256': '0' * 64}, [],
               {'members': 1, 'uncompressed_bytes': MAX_TOTAL + 1}, {}, {}, '0' * 64)))
    result = {'schema': 'res11-p7-ordinary-custody-self-tests/1', 'status': 'PASS',
              'passed': len(checks), 'checks': checks, 'network_calls': 0,
              'model_calls': 0, 'original_artifacts_read': 0}
    print(json.dumps(result, sort_keys=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('self-test', 'collect', 'supervise'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--role', choices=ROLES)
    args = parser.parse_args()
    if args.mode == 'self-test':
        if any(value is not None for value in (args.output, args.manifest, args.role)):
            parser.error('self-test has no campaign inputs')
    elif any(value is None for value in (args.output, args.manifest, args.role)):
        parser.error('--output, --manifest and --role are required')
    try:
        if args.mode == 'self-test':
            return self_test()
        if args.mode == 'collect':
            return collect(args.output, args.manifest, args.role)
        return supervise(args.output, args.manifest, args.role)
    except BaseException as exc:
        print('P7_ORDINARY_CUSTODY_V1_ERROR ' + json.dumps({'status': 'FAIL',
              'error_code': fixed_error(exc), 'model_calls': 0,
              'original_outputs_replaced': False}, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

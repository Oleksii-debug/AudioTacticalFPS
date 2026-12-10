"""Recover the three immutable e719 artifacts after the local executor outage.

This is custody work only: standard-library HTTPS and ZIP inspection. It never
imports the application, starts a model, reruns an evaluator, changes an
original, chooses a threshold, writes a branch, builds or installs anything.
Only read-only GitHub contents/actions access is needed. First attempt only.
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
ORIGINAL_SOURCE = 'e719f0881823f39e42c2c3159e0aa59564d800ad'
ORIGINAL_RUN = 48435583429
ORIGINAL_ATTEMPT = 1
API = 'https://api.github.com/repos/' + REPOSITORY
MAX_ZIP = 4 * 1024 * 1024
MAX_MEMBER = 8 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_MEMBERS = 4096
CHUNK_CHARS = 16384
COOPERATIVE_SECONDS = 240
HARD_SECONDS = 250
KILL_GRACE_SECONDS = 10

ARTIFACTS = (
    {'id': 16350372197, 'file': 'model.zip', 'bytes': 313910, 'members': 72,
     'name': 'res11-p5-model-evaluation-' + ORIGINAL_SOURCE,
     'sha256': 'e24f1449100266ca6db861321450509c32ea6e1c721708d363cf75c4f27f91c6'},
    {'id': 16348543987, 'file': 'windows-source.zip', 'bytes': 70339, 'members': 5,
     'name': 'res11-p5-source-windows-2022-' + ORIGINAL_SOURCE,
     'sha256': '5be284eca15e6d880de007a8bee6401b8b03cbe47eb353fa73b5a4a5041c92e9'},
    {'id': 16349966382, 'file': 'ubuntu-source.zip', 'bytes': 71411, 'members': 5,
     'name': 'res11-p5-source-ubuntu-24.04-' + ORIGINAL_SOURCE,
     'sha256': '6662e950f40fdc02b0adaa079065472f5f6a99fa9071c25a0e030152cba5e9f6'},
)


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
    headers = {'User-Agent': 'res11-e719-original-custody/1',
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


def inspect_zip(raw, *, max_member=MAX_MEMBER, max_total=MAX_TOTAL,
                max_members=MAX_MEMBERS):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_ZIP, 'zip_byte_bound')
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
            require(name and '\x00' not in original and '\\' not in name and ':' not in name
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
            inventory.append({'name': name, 'bytes': len(content),
                              'sha256': hashlib.sha256(content).hexdigest(),
                              'crc32': format(member.CRC, '08x'),
                              'directory': member.is_dir()})
        return {'members': len(members), 'uncompressed_bytes': total, 'files': inventory}


def require_original_invalid(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = [n for n in archive.namelist()
                 if PurePosixPath(n).name == 'p5-regression-qualification.json']
        require(len(names) == 1, 'original_invalid_receipt_missing')
        original_receipt_bytes = archive.read(names[0])
        receipt = parse_json(original_receipt_bytes)
    require(type(receipt) is dict
            and receipt.get('schema') == 'res11-p5-regression-qualification/1'
            and receipt.get('status') == 'INVALID'
            and receipt.get('expected_source') == ORIGINAL_SOURCE
            and receipt.get('qualifier_model_calls') == 0
            and receipt.get('production_activation') is False
            and receipt.get('error', {}).get('type') == 'ValueError'
            and receipt.get('error', {}).get('message')
                == 'Legacy receipt is not the frozen ordinary product profile.',
            'original_invalid_receipt_changed')
    return {'member': names[0], 'status': 'INVALID', 'original_source': ORIGINAL_SOURCE,
            'sha256': hashlib.sha256(original_receipt_bytes).hexdigest()}


def validate_metadata(run, jobs, artifacts):
    require(type(run) is dict and run.get('id') == ORIGINAL_RUN
            and run.get('run_attempt') == ORIGINAL_ATTEMPT
            and run.get('head_sha') == ORIGINAL_SOURCE
            and run.get('head_branch') == 'res11/plan6-p5-ordinary-regression-20261209'
            and run.get('event') == 'push' and run.get('status') == 'completed'
            and run.get('conclusion') == 'failure', 'original_run_identity')
    require(type(jobs) is dict and jobs.get('total_count') == 3
            and {j.get('id') for j in jobs.get('jobs', [])}
                == {148773396616, 148773397158, 148775485436},
            'original_job_identity')
    for job in jobs['jobs']:
        expected = 'failure' if job['id'] == 148775485436 else 'success'
        require(job.get('conclusion') == expected, 'original_job_conclusion')
    require(type(artifacts) is dict and artifacts.get('total_count') == 3
            and len(artifacts.get('artifacts', [])) == 3, 'original_artifact_count')
    by_id = {a['id']: a for a in artifacts['artifacts']}
    require(set(by_id) == {a['id'] for a in ARTIFACTS}, 'original_artifact_ids')
    for pin in ARTIFACTS:
        actual = by_id[pin['id']]
        require(actual.get('name') == pin['name']
                and actual.get('size_in_bytes') == pin['bytes']
                and actual.get('digest') == 'sha256:' + pin['sha256']
                and actual.get('expired') is False
                and actual.get('workflow_run', {}).get('id') == ORIGINAL_RUN
                and actual.get('workflow_run', {}).get('head_sha') == ORIGINAL_SOURCE,
                'original_artifact_binding')
    return by_id


def emit_payload(pin, raw):
    encoded = base64.b64encode(raw).decode('ascii')
    count = math.ceil(len(encoded) / CHUNK_CHARS)
    summary = {'artifact_id': pin['id'], 'file': pin['file'], 'bytes': len(raw),
               'sha256': pin['sha256'], 'chunks': count, 'encoding': 'base64',
               'original_run': ORIGINAL_RUN, 'original_source': ORIGINAL_SOURCE}
    print('CUSTODY_V1_START ' + json.dumps(summary, sort_keys=True), flush=True)
    for index in range(count):
        print('CUSTODY_V1_CHUNK ' + json.dumps({
            'artifact_id': pin['id'], 'index': index,
            'base64': encoded[index * CHUNK_CHARS:(index + 1) * CHUNK_CHARS]},
            sort_keys=True), flush=True)
    print('CUSTODY_V1_END ' + json.dumps(summary, sort_keys=True), flush=True)


def collect(directory):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
            and os.environ.get('GITHUB_EVENT_NAME') == 'push',
            'custody_worker_execution_context')
    started = time.monotonic()
    deadline = started + COOPERATIVE_SECONDS
    token = os.environ.get('P5_CUSTODY_GITHUB_TOKEN', '')
    require(directory.is_dir(), 'owned_output_missing')
    fetched = {}
    for name, suffix in (
            ('run.json', '/actions/runs/' + str(ORIGINAL_RUN)),
            ('jobs.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/jobs?per_page=100'),
            ('artifacts.json', '/actions/runs/' + str(ORIGINAL_RUN) + '/artifacts?per_page=100')):
        raw = fetch(API + suffix, token=token, deadline=deadline,
                    maximum=MAX_ZIP, allow_redirects=False)
        first_bytes(directory / name, raw)
        fetched[name] = parse_json(raw)
    validate_metadata(fetched['run.json'], fetched['jobs.json'], fetched['artifacts.json'])
    originals = directory / 'originals'
    originals.mkdir(exist_ok=False)
    receipts = []
    failures = []
    for pin in ARTIFACTS:
        try:
            raw = fetch(API + '/actions/artifacts/' + str(pin['id']) + '/zip',
                        token=token, deadline=deadline, maximum=MAX_ZIP,
                        allow_redirects=True, partial=originals / (pin['file'] + '.partial'))
            require(len(raw) == pin['bytes']
                    and hashlib.sha256(raw).hexdigest() == pin['sha256'],
                    'original_zip_digest_or_size')
            inspection = inspect_zip(raw)
            require(inspection['members'] == pin['members'], 'original_member_count')
            invalid = require_original_invalid(raw) if pin['file'] == 'model.zip' else None
            first_bytes(originals / pin['file'], raw)
            receipt = {'schema': 'res11-e719-original-zip-intake/1', 'status': 'VERIFIED',
                       **pin, 'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
                       'original_source': ORIGINAL_SOURCE, 'inspection': inspection,
                       'original_qualifier': invalid, 'original_bytes_repacked': False}
            first_json(directory / (pin['file'] + '.intake.json'), receipt)
            receipts.append(receipt)
            print('CUSTODY_V1_INTAKE ' + json.dumps(receipt, sort_keys=True), flush=True)
            emit_payload(pin, raw)
        except BaseException as exc:
            failure = {'artifact_id': pin['id'], 'file': pin['file'],
                       'status': 'INCOMPLETE', 'error_code': fixed_error(exc)}
            first_json(directory / (pin['file'] + '.failure.json'), failure)
            failures.append(failure)
    result = {'schema': 'res11-e719-original-custody/1',
              'status': 'PASS' if len(receipts) == 3 and not failures else 'FAIL',
              'source_commit': os.environ.get('GITHUB_SHA'),
              'custody_run_id': os.environ.get('GITHUB_RUN_ID'),
              'custody_run_attempt': 1, 'original_source': ORIGINAL_SOURCE,
              'original_run': ORIGINAL_RUN, 'original_attempt': ORIGINAL_ATTEMPT,
              'verified_artifacts': [{k: r[k] for k in ('id', 'file', 'bytes', 'sha256', 'members')}
                                     for r in receipts],
              'failures': failures, 'model_calls': 0, 'evaluation_calls': 0,
              'automatic_retry': False, 'original_outputs_replaced': False,
              'elapsed_seconds': round(time.monotonic() - started, 6),
              'original_qualifier_status': ('INVALID_PRESERVED' if any(r['file'] == 'model.zip'
                                                     for r in receipts) else 'NOT_REVERIFIED'),
              'independent_quality': 'NOT_ASSESSED_BY_CUSTODY_READER',
              'plan6_acceptance': 'NOT_DECIDED'}
    first_json(directory / 'custody-summary.json', result)
    print('CUSTODY_V1_RESULT ' + json.dumps(result, sort_keys=True), flush=True)
    return 0 if result['status'] == 'PASS' else 1


def supervise(directory):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
            and os.environ.get('GITHUB_EVENT_NAME') == 'push',
            'custody_execution_context')
    expected = os.environ.get('GITHUB_SHA', '')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                     text=True, stderr=subprocess.DEVNULL).strip()
    require(len(expected) == 40 and expected == actual, 'custody_source_checkout')
    subprocess.check_call(['git', 'diff', '--quiet', 'HEAD', '--'])
    directory.mkdir(exist_ok=False)
    started = time.monotonic()
    process = subprocess.Popen([sys.executable, '-I', '-B', str(Path(__file__).resolve()),
                                'collect', '--output', str(directory.resolve())],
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
    record = {'schema': 'res11-e719-custody-process/1',
              'source_commit': actual, 'hard_seconds': HARD_SECONDS,
              'kill_grace_seconds': KILL_GRACE_SECONDS, 'attempts': 1,
              'automatic_retry': False, 'timed_out': timed_out,
              'termination_confirmed': termination_confirmed,
              'returncode': process.returncode,
              'elapsed_seconds': round(time.monotonic() - started, 6),
              'model_calls': 0, 'evaluation_calls': 0}
    first_json(directory / 'custody-process.json', record)
    sys.stdout.buffer.write(stdout)
    sys.stdout.buffer.flush()
    print('CUSTODY_V1_PROCESS ' + json.dumps(record, sort_keys=True), flush=True)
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
    pin = {'id': 1, 'file': 'synthetic.zip', 'sha256': hashlib.sha256(raw).hexdigest()}
    with contextlib.redirect_stdout(io.StringIO()) as capture:
        emit_payload(pin, raw)
    records = capture.getvalue().splitlines()
    chunks = [json.loads(line[len('CUSTODY_V1_CHUNK '):])
              for line in records if line.startswith('CUSTODY_V1_CHUNK ')]
    passed('base64 markers preserve exact bytes and consecutive chunk order',
           lambda: require([c['index'] for c in chunks] == list(range(len(chunks)))
                           and all(len(c['base64']) <= CHUNK_CHARS for c in chunks)
                           and base64.b64decode(''.join(c['base64'] for c in chunks), validate=True) == raw,
                           'test_base64_chunks'))
    result = {'schema': 'res11-e719-custody-self-tests/1', 'status': 'PASS',
              'passed': len(checks), 'checks': checks, 'network_calls': 0,
              'model_calls': 0, 'original_artifacts_read': 0}
    print(json.dumps(result, sort_keys=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('self-test', 'collect', 'supervise'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if (args.mode == 'self-test') == (args.output is not None):
        parser.error('--output is required only for collect/supervise')
    try:
        if args.mode == 'self-test':
            return self_test()
        if args.mode == 'collect':
            return collect(args.output)
        return supervise(args.output)
    except BaseException as exc:
        print('CUSTODY_V1_ERROR ' + json.dumps({'status': 'FAIL',
              'error_code': fixed_error(exc), 'model_calls': 0,
              'original_outputs_replaced': False}, sort_keys=True), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

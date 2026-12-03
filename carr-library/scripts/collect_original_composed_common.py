"""Collect authenticated original bytes from one failed Windows source job.

No test, application, model or native binary is executed. Partial/empty logs and
missing completion receipts are evidence, never manufactured PASS verdicts.
"""
from __future__ import annotations
import base64
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
RUN = 47160063345
JOB = 144444747479
ARTIFACT = 15755439808
SOURCE = '4fe643454d0a5564e67a9fe69db8e2a93f063abd'
SOURCE_TREE = '20197533ae625f413ba5b3e935edafc7e4d8a2e7'
BRANCH = 'verification/res11-composed-product-source-20261203'
WORKFLOW = '.github/workflows/res11-composed-product-source.yml'
WORKFLOW_BLOB = '1b7e903a881ffdaf45109265bfbfc34d94bd4b37'
PRODUCT = 'c034269e998ea9632d5b2a9899f12aab557b3a2a'
PRODUCT_TREE = 'b8e0234970a408deb6c54ce6bcc639553ff11b96'
APP_TREE = '0147a05aef4156b528e4cd45ba5efd368b8bcb9c'
BOOTSTRAP_TREE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
CI_BLOB = '011d1eeff6c0721a71201848bb98a08d028baf7c'
CONTROL_APP_TREE = 'f15bdfec2bb12835eef78dd8109bd0c69eb5fb3d'
MANIFEST_SHA256 = '2c8af68ff1576c5e8106942e983d67964ed97fef73f0cca4ccbd4ebf82095d23'
DRIVER_SHA256 = '2a013fc434ab864d1d1b8d165576cbfe3d39d3be291cd33690b8a0c03cdab474'
COMMON_SUITES_SHA256 = 'd1e04cc4265307140be35a7a2ecf1aec02b151eee5ef9e701a2723135d618632'
ARCHIVE_BYTES = 247421
ARCHIVE_SHA256 = '23cba1234f98caaab00e0acdd86481c0c3c0e7b1a8426e0012f961c6c7f6bd57'
ARTIFACT_NAME = 'composed-source-windows-2022-' + SOURCE + '-1'
DEADLINE = time.monotonic() + 180
# The whole authenticated ZIP is the byte authority. Per-member hashes have not
# been observed yet: compute and report them, never invent or trust caller pins.
REQUIRED = {'common.log': 64 * 1024**2, 'common-invocation.json': 1024**2,
            'identity.json': 4 * 1024**2}
OPTIONAL = {'common.json': 4 * 1024**2, 'common-failure.txt': 1024**2}
SOURCE_PATHS = ('carr-library/src', 'carr-library/bootstrap', 'carr-library/scripts',
                'carr-library/tests', 'carr-library/packaging', 'carr-library/pyproject.toml')
HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(primary, later, label):
    if primary is None:
        return later
    primary.add_note(label + ': ' + type(later).__name__ + ': ' + str(later))
    return primary


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate original JSON field.')
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          ValueError('Non-finite original JSON value.')))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(kind, value):
    line = kind + ' ' + json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False)
    require(len((line + '\n').encode('utf-8')) <= 16 * 1024,
            'Primary diagnostic frame exceeds16KiB.')
    print(line, flush=True)

def git(*args):
    result = subprocess.run(['git', '--no-replace-objects', '-c', 'core.fsmonitor=false',
        '-C', str(ROOT), *args], check=True, capture_output=True, timeout=20)
    require(len(result.stdout) <= 131072 and len(result.stderr) <= 65536, 'Unexpected Git output.')
    return result.stdout.decode('utf-8').strip()


def source_identity():
    commit = os.environ['GITHUB_SHA']
    require(re.fullmatch('[0-9a-f]{40}', commit) is not None and git('rev-parse', 'HEAD') == commit,
            'The collector checkout differs from the triggering commit.')
    require(git('rev-parse', 'HEAD:carr-library/src') == CONTROL_APP_TREE,
            'The collector must leave its own application subtree unchanged.')
    require(not git('status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *SOURCE_PATHS), 'Changed or extra executable source is not admitted.')
    relative = HERE.relative_to(ROOT).as_posix()
    raw = HERE.read_bytes()
    observed = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git('rev-parse', 'HEAD:' + relative) == observed, 'Collector source differs from Git.')
    return dict(commit=commit, tree=git('rev-parse', 'HEAD^{tree}'), application_source_tree=CONTROL_APP_TREE,
                collector=dict(path=relative, bytes=len(raw), sha256=digest(raw), git_blob=observed))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def bounded(response, maximum):
    value = bytearray()
    while True:
        require(time.monotonic() < DEADLINE, 'Original diagnostic acquisition exceeded180seconds.')
        part = response.read(min(65536, maximum + 1 - len(value)))
        if not part:
            return bytes(value)
        value.extend(part)
        require(len(value) <= maximum, 'Original response exceeds its fixed byte allowance.')


def api(path, *, archive=False):
    request = urllib.request.Request('https://api.github.com/repos/' + REPOSITORY + path,
        headers={'Authorization': 'Bearer ' + os.environ['GH_READ_TOKEN'],
                 'Accept': 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2022-11-28'})
    opener = urllib.request.build_opener(NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get('Location', '')
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or '').lower()
        require(parsed.scheme == 'https' and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host.endswith('.blob.core.windows.net')
                     or host.endswith('.actions.githubusercontent.com')),
                'Original artifact redirect is outside admitted HTTPS artifact hosts.')
        # Never forward the repository token to the signed artifact URL.
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return bounded(body, ARCHIVE_BYTES)
    with response:
        return bounded(response, ARCHIVE_BYTES if archive else 131072)

def original_identity():
    run = decode(api('/actions/runs/' + str(RUN)))
    require(run['id'] == RUN and run['head_sha'] == SOURCE and run['head_branch'] == BRANCH
            and run['run_attempt'] == 1 and run['event'] == 'push'
            and run['status'] == 'completed' and run['conclusion'] == 'failure'
            and run['path'] == WORKFLOW and run['repository']['full_name'] == REPOSITORY,
            'The exact completed failed original run changed.')
    job = decode(api('/actions/jobs/' + str(JOB)))
    require(job['id'] == JOB and job['run_id'] == RUN and job['head_sha'] == SOURCE
            and job['status'] == 'completed' and job['conclusion'] == 'failure'
            and job['name'] == 'Composed source / windows-2022',
            'The exact failed Windows job changed.')
    common = [row for row in job['steps']
              if row['name'] == 'Require all 251 common complete offline modules']
    require(len(common) == 1 and common[0]['number'] == 11
            and common[0]['status'] == 'completed' and common[0]['conclusion'] == 'failure',
            'The original failed common step changed.')
    artifact = decode(api('/actions/artifacts/' + str(ARTIFACT)))
    recorded = artifact['workflow_run']
    require(artifact['id'] == ARTIFACT and artifact['name'] == ARTIFACT_NAME
            and artifact['size_in_bytes'] == ARCHIVE_BYTES
            and artifact['digest'] == 'sha256:' + ARCHIVE_SHA256 and artifact['expired'] is False
            and recorded['id'] == RUN and recorded['head_sha'] == SOURCE
            and recorded['head_branch'] == BRANCH, 'The exact original artifact changed.')
    return dict(run={k: run[k] for k in
        ('id', 'head_sha', 'head_branch', 'run_attempt', 'event', 'status', 'conclusion', 'path')},
        job={k: job[k] for k in ('id', 'run_id', 'head_sha', 'status', 'conclusion', 'name')},
        failed_common_step={k: common[0][k] for k in ('number', 'name', 'status', 'conclusion')},
        artifact={k: artifact[k] for k in
        ('id', 'name', 'size_in_bytes', 'digest', 'expired', 'workflow_run')})


def unpack_original(raw):
    require(len(raw) == ARCHIVE_BYTES and digest(raw) == ARCHIVE_SHA256,
            'Original archive bytes differ from the fixed authenticated digest.')
    inventory, selected, names = [], {}, set()
    selected_limits = dict(REQUIRED, **OPTIONAL)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 512
                and sum(row.file_size for row in entries) <= 96 * 1024**2,
                'Original ZIP inventory exceeds its finite allowance.')
        for item in entries:
            require(time.monotonic() < DEADLINE, 'Original ZIP observation exceeded its deadline.')
            name, mode = PurePosixPath(item.filename), item.external_attr >> 16
            require(item.orig_filename == item.filename and item.filename.casefold() not in names
                    and len(item.filename) <= 1024
                    and not name.is_absolute() and name.as_posix() == item.filename
                    and 1 <= len(name.parts) <= 10 and all(
                        part not in ('', '.', '..') and ':' not in part and not part.endswith((' ', '.'))
                        for part in name.parts)
                    and '\\' not in item.filename and '\0' not in item.filename
                    and not item.flag_bits & 1 and not stat.S_ISLNK(mode)
                    and not item.is_dir() and 0 <= item.file_size <= 64 * 1024**2,
                    'Unexpected original ZIP member identity.')
            names.add(item.filename.casefold())
            payload = archive.read(item)  # Full-member CRC check, never extraction or execution.
            require(len(payload) == item.file_size, 'Original member length differs.')
            row = dict(path=item.filename, bytes=len(payload), sha256=digest(payload), crc_verified=True)
            inventory.append(row)
            if item.filename in selected_limits:
                require(len(payload) <= selected_limits[item.filename],
                        'A literal original diagnostic member exceeds its bounded read.')
                selected[item.filename] = payload
    require(set(REQUIRED) <= set(selected), 'An exact original required member is missing.')
    return inventory, selected


def original_source_identity():
    return dict(product=dict(commit=PRODUCT, tree=PRODUCT_TREE, source_tree=APP_TREE,
                    bootstrap_tree=BOOTSTRAP_TREE, ci_check_blob=CI_BLOB),
                control_commit=SOURCE, control_tree=SOURCE_TREE,
                manifest_sha256=MANIFEST_SHA256, driver_sha256=DRIVER_SHA256)


def admit_original(payloads):
    identity = decode(payloads['identity.json'])
    expected = original_source_identity()
    require(identity.get('schema') == 1 and identity.get('phase') == 'identity'
            and identity.get('status') == 'PASS'
            and identity.get('identity_before') == expected
            and identity.get('identity_after') == expected,
            'The retained original source admission identity differs.')
    invocation = decode(payloads['common-invocation.json'])
    modules, command, cwd = invocation.get('required_suites'), invocation.get('command'), invocation.get('cwd')
    require(type(modules) is list and len(modules) == 251
            and len(set(modules)) == 251 and all(type(row) is str for row in modules)
            and digest(json.dumps(modules, separators=(',', ':'), ensure_ascii=True).encode('ascii'))
                == COMMON_SUITES_SHA256
            and invocation.get('source') == expected,
            'The exact original common invocation source or ordered full-module inventory changed.')
    require(type(command) is list and all(type(item) is str for item in command)
            and len(command) == 259 and command[1:5] == ['-I', '-B', '-X', 'utf8']
            and command[6:8] == ['--jobs', '2'] and command[8:] == modules
            and type(cwd) is str and PureWindowsPath(cwd).is_absolute()
            and PureWindowsPath(command[5]) == PureWindowsPath(cwd) / 'scripts/ci_check.py',
            'The original strict common command differs from the actual receiver contract.')
    completion = {'present': 'common.json' in payloads, 'synthetic_verdict': 'NONE'}
    if completion['present']:
        completion['bytes'] = len(payloads['common.json'])
        try:
            value = decode(payloads['common.json'])
            completion['declared_status'] = value.get('status') if type(value) is dict else None
        except (ValueError, UnicodeError) as error:
            completion['parse_observation'] = type(error).__name__ + ': ' + str(error)
    return dict(original_run_status='FAILURE', original_common_step='FAILED_AFTER_32_MINUTE_OUTER_TIMEOUT',
                source=expected, ordered_common_modules=251,
                common_log=dict(bytes=len(payloads['common.log']), sha256=digest(payloads['common.log']),
                                empty=len(payloads['common.log']) == 0),
                original_common_receipt=completion,
                common_test_verdict='NOT_SYNTHESIZED_BY_COLLECTION',
                timeout_cause='REQUIRES_REVIEW_OF_ORIGINAL_PARTIAL_LOG')


def write_new(path, raw):
    stream = Path(path).open('xb')
    primary = None
    try:
        count = stream.write(raw)
        require(type(count) is int and count == len(raw), 'Incomplete original evidence write.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.close()
        except BaseException as error:
            primary = retain(primary, error, 'Original evidence close also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use isolated no-bytecode UTF-8 Python.')
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong repository.')
    for distribution in ('universal-research-library', 'carr-library'):
        require(not list(importlib.metadata.distributions(name=distribution)),
                'The application must remain uninstalled.')
    evidence = Path(os.environ['RUNNER_TEMP']) / 'composed-common-original-diagnostics'
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status='FAIL', original_run=RUN, original_job=JOB,
        original_artifact=ARTIFACT, original_control=SOURCE, product=PRODUCT,
        collector_commit=os.environ['GITHUB_SHA'], python=sys.version,
        original_run_conclusion='failure', tests='NOT_REPEATED',
        application_build_install='NOT_RUN', model_inference='NOT_RUN',
        partial_log_or_missing_receipt='PRESERVED_WITHOUT_SYNTHETIC_VERDICT')
    primary = None
    try:
        report['source_before'] = source_identity()
        before = original_identity()
        raw = api('/actions/artifacts/' + str(ARTIFACT) + '/zip', archive=True)
        inventory, payloads = unpack_original(raw)
        after = original_identity()
        require(after == before, 'Original run/job/artifact identity changed during collection.')
        selected = {name: dict(bytes=len(value), sha256=digest(value)) for name, value in payloads.items()}
        report.update(original_before=before, original_after=after,
            archive=dict(bytes=len(raw), sha256=digest(raw), full_crc_verified=True),
            selected=selected, inventory=inventory,
            absent_optional=sorted(set(OPTIONAL) - set(payloads)))
        # Emit authenticated originals before semantic JSON inspection so a
        # partial/empty receipt is retained even if its later identity parse fails.
        for relative in sorted(payloads):
            payload = payloads[relative]
            path = evidence / 'originals' / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            write_new(path, payload)
            chunks = [payload[i:i + 6144] for i in range(0, len(payload), 6144)] or [b'']
            emit('ORIGINAL_COMPOSED_MEMBER', dict(path=relative, **selected[relative],
                                                encoding='base64', chunks=len(chunks)))
            for index, chunk in enumerate(chunks):
                emit('ORIGINAL_COMPOSED_BYTES', dict(path=relative, index=index,
                    chunks=len(chunks), bytes=len(chunk), sha256=digest(chunk),
                    base64=base64.b64encode(chunk).decode('ascii')))
        for row in inventory:
            emit('ORIGINAL_COMPOSED_ARCHIVE_MEMBER', row)
        write_new(evidence / 'archive-inventory.json',
                  (json.dumps(inventory, ensure_ascii=True, indent=2) + '\n').encode('utf-8'))
        report['original'] = admit_original(payloads)
        report['source_after'] = source_identity()
        require(report['source_after'] == report['source_before'], 'Collector source changed.')
        report['status'] = 'COLLECTED'
    except BaseException as error:
        primary = error
        report['error'] = dict(type=type(error).__name__, message=str(error))
    finally:
        try:
            report['source_after'] = source_identity()
            if 'source_before' in report:
                require(report['source_after'] == report['source_before'], 'Collector source changed.')
        except BaseException as error:
            primary = retain(primary, error, 'Final collector source observation also failed')
            report['status'] = 'FAIL'
        try:
            write_new(evidence / 'collection.json',
                      (json.dumps(report, ensure_ascii=True, indent=2) + '\n').encode('utf-8'))
        except BaseException as error:
            primary = retain(primary, error, 'Collection receipt also failed')
        try:
            emit('ORIGINAL_COMPOSED_COLLECTION', {key: report.get(key) for key in
                ('schema', 'status', 'original_run', 'original_job', 'original_artifact',
                 'original_control', 'product', 'collector_commit', 'original_run_conclusion',
                 'tests', 'application_build_install', 'model_inference',
                 'partial_log_or_missing_receipt', 'absent_optional', 'original', 'error')})
        except BaseException as error:
            primary = retain(primary, error, 'Collection primary frame also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

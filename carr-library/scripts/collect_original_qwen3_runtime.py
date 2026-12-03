"""Read the exact completed Qwen3 artifact; no model, application or runtime execution."""
from __future__ import annotations
import base64
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path, PurePosixPath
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
RUN = 47146847571
JOB = 144397085491
ARTIFACT = 15751809378
SOURCE = 'e84a91f359edb39f2d7f1590ca37fc97117eda88'
BRANCH = 'verification/res09-qwen3-runtime-20261203'
PRODUCT = '4d24865b49c7ad4bc7c746694cbdb40d770f00d9'
PRODUCT_TREE = '36ab17853447c72fbb4ce4c250f3b3093940d7b5'
APP_TREE = 'f15bdfec2bb12835eef78dd8109bd0c69eb5fb3d'
ARCHIVE_BYTES = 491911
ARCHIVE_SHA256 = '92dbff1b184079dca26183104c4def4f34a1373f028dd11d2c187d0f900879f9'
ARTIFACT_NAME = 'res09-qwen3-public80-' + SOURCE
PREFIX = 'res09-qwen3-public80-runtime/'
DEADLINE = time.monotonic() + 180
SELECTED = {
    "invocation.json": {
        "bytes": 1347,
        "sha256": "ae83e561913ae6314dfaf1a756ce98a146844e7ef77291bd14d97a96faecbafd"
    },
    "qualification.json": {
        "bytes": 18527,
        "sha256": "f7ba1db80ed0947d37e8271ff74302da3223222ada13dc0a8e0a64eda259e154"
    },
    "probe.process.json": {
        "bytes": 1241,
        "sha256": "09073fe2f3a34fe775ea93c86dc3b81d84cf2a41c4439d77dbc93b82dd754d80"
    },
    "server.stderr.log": {
        "bytes": 89362,
        "sha256": "031957069396b41dad8de05c6888219bdf853a32343d0721655d8696b1cac474"
    },
    "probe/runtime-evidence.json": {
        "bytes": 147141,
        "sha256": "b2280af2c19c4769311323ba6a70ae1e7ee5bcf9acb5540309f641736af87263"
    },
    "probe/http-1.response.json": {
        "bytes": 567,
        "sha256": "0e76b0faaa4016933ffec1b78fdceaaca47499b7c2b61aab821f2dfd6b219152"
    },
    "probe/http-2.request.json": {
        "bytes": 1141,
        "sha256": "b1ac86474dfe3fcc7e1e339f5f08b870d023142642509d1b29134ed2bfa64852"
    },
    "probe/http-2.response.json": {
        "bytes": 2285,
        "sha256": "e234734d7c36238785e665d4e3af3be953a23dadd8505ca026210844d2941f47"
    },
    "probe/http-5.request.json": {
        "bytes": 1119,
        "sha256": "dd6ac5e78b0f896cb8a16cf50dd7168592585dd8b12dab4e28b2c886da0a6f95"
    },
    "probe/http-5.response.json": {
        "bytes": 2209,
        "sha256": "90d1621d17cbd368ec6f7ab111a37989d42f10cf6793105979bcfeec208f7331"
    },
    "probe/http-8.request.json": {
        "bytes": 1120,
        "sha256": "22f6ba38a920b60e9e485bc17d5c383d428846aae92d3598034b0a1d38ee4707"
    },
    "probe/http-8.response.json": {
        "bytes": 2202,
        "sha256": "4c35896789dc381f0bec0a474f14a7163cb0c1dd80ab130b89bd88d2f9b1c1ec"
    }
}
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
    require(git('rev-parse', 'HEAD:carr-library/src') == APP_TREE,
            'The collector must leave the rejected application source unchanged.')
    require(not git('status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *SOURCE_PATHS), 'Changed or extra executable source is not admitted.')
    relative = HERE.relative_to(ROOT).as_posix()
    raw = HERE.read_bytes()
    observed = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git('rev-parse', 'HEAD:' + relative) == observed, 'Collector source differs from Git.')
    return dict(commit=commit, tree=git('rev-parse', 'HEAD^{tree}'), application_source_tree=APP_TREE,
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
            and run['status'] == 'completed' and run['conclusion'] == 'success'
            and run['path'] == '.github/workflows/res09-qwen3-public80.yml'
            and run['repository']['full_name'] == REPOSITORY,
            'The exact original completed run changed.')
    job = decode(api('/actions/jobs/' + str(JOB)))
    require(job['id'] == JOB and job['run_id'] == RUN and job['head_sha'] == SOURCE
            and job['status'] == 'completed' and job['conclusion'] == 'success'
            and job['name'] == 'qualification', 'The original job identity changed.')
    artifact = decode(api('/actions/artifacts/' + str(ARTIFACT)))
    recorded = artifact['workflow_run']
    require(artifact['id'] == ARTIFACT and artifact['name'] == ARTIFACT_NAME
            and artifact['size_in_bytes'] == ARCHIVE_BYTES
            and artifact['digest'] == 'sha256:' + ARCHIVE_SHA256 and artifact['expired'] is False
            and recorded['id'] == RUN and recorded['head_sha'] == SOURCE
            and recorded['head_branch'] == BRANCH, 'The original retained artifact changed.')
    return dict(run={k: run[k] for k in
        ('id', 'head_sha', 'head_branch', 'run_attempt', 'event', 'status', 'conclusion', 'path')},
        job={k: job[k] for k in ('id', 'run_id', 'head_sha', 'status', 'conclusion', 'name')},
        artifact={k: artifact[k] for k in
        ('id', 'name', 'size_in_bytes', 'digest', 'expired', 'workflow_run')})


def unpack_original(raw):
    require(len(raw) == ARCHIVE_BYTES and digest(raw) == ARCHIVE_SHA256,
            'Original archive bytes differ from the retained API digest.')
    inventory, selected, names = [], {}, set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 768 and sum(row.file_size for row in entries) <= 16 * 1024**2,
                'Original ZIP inventory exceeds its finite allowance.')
        for item in entries:
            require(time.monotonic() < DEADLINE, 'Original ZIP observation exceeded its deadline.')
            name, mode = PurePosixPath(item.filename), item.external_attr >> 16
            require(item.orig_filename == item.filename and item.filename.casefold() not in names
                    and not name.is_absolute() and name.as_posix() == item.filename
                    and 1 <= len(name.parts) <= 10 and all(
                        part not in ('', '.', '..') and ':' not in part and not part.endswith((' ', '.'))
                        for part in name.parts)
                    and '\\' not in item.filename and '\0' not in item.filename
                    and not item.flag_bits & 1 and not stat.S_ISLNK(mode)
                    and not item.is_dir() and 0 <= item.file_size <= 4 * 1024**2,
                    'Unexpected original ZIP member identity.')
            names.add(item.filename.casefold())
            payload = archive.read(item)  # Full CRC validation; no extraction or execution.
            require(len(payload) == item.file_size, 'Original member length differs.')
            row = dict(path=item.filename, bytes=len(payload), sha256=digest(payload), crc_verified=True)
            inventory.append(row)
            if item.filename.startswith(PREFIX):
                relative = item.filename[len(PREFIX):]
                if relative in SELECTED:
                    require(SELECTED[relative] == dict(bytes=len(payload), sha256=digest(payload)),
                            'Selected original member differs from its primary-log pin: ' + relative)
                    selected[relative] = payload
    require(set(selected) == set(SELECTED), 'A literal original diagnostic member is missing.')
    return inventory, selected


def admit_original(payloads):
    qualification = decode(payloads['qualification.json'])
    require(qualification['schema'] == 'res09-qwen3-source-qualification/1'
            and qualification['status'] == 'SOURCE_RUNTIME_PATH_PASS'
            and qualification['source']['commit'] == PRODUCT
            and qualification['source']['tree'] == PRODUCT_TREE
            and qualification['source']['application_source_tree'] == APP_TREE
            and qualification['family'] == 'qwen3-8b-q6_k-nonthinking'
            and qualification['frozen_cases'] == 64 and qualification['holdout_cases'] == 16
            and qualification['quality_acceptance'] == 'NOT_ACCEPTED'
            and qualification['linguistic_quality'] == 'NOT_REVIEWED'
            and qualification['server_process']['owned_family_settled'] is True
            and qualification['probe_process']['owned_family_settled'] is True,
            'Original source/runtime qualification identity differs.')
    invocation = decode(payloads['invocation.json'])
    process = decode(payloads['probe.process.json'])
    require(invocation['source'] == qualification['source']
            and invocation['source_lock_sha256'] == qualification['source_lock_sha256']
            and process == qualification['probe_process'],
            'Original invocation and process receipts disagree.')
    probe = decode(payloads['probe/runtime-evidence.json'])
    require(probe['schema'] == 'res09-qwen3-runtime-probe/1'
            and probe['status'] == 'APPLICATION_PATH_PASS' and probe['source_commit'] == PRODUCT
            and len(probe['frozen_cases']) == 64 and len(probe['holdout_cases']) == 16
            and probe['quality_acceptance'] == 'NOT_ACCEPTED',
            'Original application-probe receipt differs.')
    return dict(technical_status=qualification['status'], quality_acceptance='NOT_ACCEPTED',
                original_linguistic_review=qualification['linguistic_quality'],
                actual_corpus_rows=80, configuration=qualification['sampling'],
                source=qualification['source'])


def write_new(path, raw):
    with Path(path).open('xb') as stream:
        require(stream.write(raw) == len(raw), 'Incomplete original evidence write.')
        stream.flush()
        os.fsync(stream.fileno())


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use isolated no-bytecode UTF-8 Python.')
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong repository.')
    for distribution in ('universal-research-library', 'carr-library'):
        require(not list(importlib.metadata.distributions(name=distribution)),
                'The application must remain uninstalled.')
    evidence = Path(os.environ['RUNNER_TEMP']) / 'qwen3-original80-diagnostics'
    evidence.mkdir(exist_ok=False)
    report = dict(schema=1, status='FAIL', original_run=RUN, original_job=JOB,
        original_artifact=ARTIFACT, original_control=SOURCE, product=PRODUCT,
        collector_commit=os.environ['GITHUB_SHA'], python=sys.version,
        model_inference='NOT_REPEATED', application_build_install='NOT_RUN',
        parameter_changes='NONE', linguistic_acceptance='NOT_GRANTED_BY_COLLECTION')
    primary = None
    try:
        report['source_before'] = source_identity()
        before = original_identity()
        raw = api('/actions/artifacts/' + str(ARTIFACT) + '/zip', archive=True)
        inventory, payloads = unpack_original(raw)
        report['original'] = admit_original(payloads)
        after = original_identity()
        require(after == before, 'Original run/job/artifact identity changed during collection.')
        report.update(original_before=before, original_after=after,
            archive=dict(bytes=len(raw), sha256=digest(raw), full_crc_verified=True),
            selected=SELECTED, inventory=inventory)
        for relative in sorted(payloads):
            payload = payloads[relative]
            path = evidence / 'originals' / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            write_new(path, payload)
            chunks = [payload[i:i + 6144] for i in range(0, len(payload), 6144)] or [b'']
            emit('ORIGINAL_QWEN3_MEMBER', dict(path=relative, **SELECTED[relative],
                                             encoding='base64', chunks=len(chunks)))
            for index, chunk in enumerate(chunks):
                emit('ORIGINAL_QWEN3_BYTES', dict(path=relative, index=index,
                     chunks=len(chunks), bytes=len(chunk), sha256=digest(chunk),
                     base64=base64.b64encode(chunk).decode('ascii')))
        write_new(evidence / 'archive-inventory.json',
                  (json.dumps(inventory, ensure_ascii=True, indent=2) + '\n').encode('utf-8'))
        report['source_after'] = source_identity()
        require(report['source_after'] == report['source_before'], 'Collector source changed.')
        report['status'] = 'COLLECTED'
    except BaseException as error:
        primary = error
        report['error'] = dict(type=type(error).__name__, message=str(error))
    finally:
        try:
            write_new(evidence / 'collection.json',
                      (json.dumps(report, ensure_ascii=True, indent=2) + '\n').encode('utf-8'))
        except BaseException as error:
            primary = retain(primary, error, 'Collection receipt also failed')
        try:
            emit('ORIGINAL_QWEN3_COLLECTION', {key: report.get(key) for key in
                ('schema', 'status', 'original_run', 'original_job', 'original_artifact',
                 'original_control', 'product', 'collector_commit', 'model_inference',
                 'application_build_install', 'parameter_changes', 'linguistic_acceptance', 'error')})
        except BaseException as error:
            primary = retain(primary, error, 'Collection primary frame also failed')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

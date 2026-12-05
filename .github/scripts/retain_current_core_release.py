#!/usr/bin/env python3
"""Retain the exact current fifteen CORE originals in an unpublished owner draft.

The default is an offline plan. Readiness is metadata-only; preflight receives
and verifies without mutations. Publishing additionally requires an actual
successful preflight on this exact control commit. No payload is executed.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from urllib.parse import unquote, urlsplit
import zipfile

REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
REPOSITORY_ID = 1341777614
PREFIX = '/repos/' + REPOSITORY
SOURCE = '2adac96b248a8069cb4827fdd2613ec084357b9d'
TREE = 'e4db193eb3d8c0a979c71a80ddc9b4b9844a584a'
PRODUCT_TREE = '3fa3d1c40d8f7ab1c68c3570f2445775392e838f'
RECEIVER_COMMIT = 'd2bd3b9e9f8b3f5c533fa6821f2db26947e706e3'
RECEIVER_TREE = '3bc10c46cef2e28846adc7292b4f924fb1ca15f6'
RECEIVER_PINS = {
    '.github/scripts/canonical_core_receiver_profile.json': 'e711167abd9bd4e4d4afa41a2333cf75083a8426',
    '.github/scripts/receive_canonical_core.py': '3a55988d01ac86e8a08872b3c7afa42a3fe3c556',
    '.github/scripts/receiver_sources/res02_receive_final_artifact.py': '542f7113675019fecb83ae4ac03dd3c02dd12efe',
    '.github/scripts/receiver_sources/verify_standard_artifact.py': '94c177dc3a3ffbc5b85125a7df5d550aa0418f09',
}
LEGACY_PATH = 'carr-library/scripts/retain_owner_release.py'
LEGACY_BLOB = '6a3bc5d92584aa570b5b7145bfb89cff64755885'
SCRIPT_PATH = '.github/scripts/retain_current_core_release.py'
WORKFLOW_PATH = '.github/workflows/resonance-current-core-retention.yml'
TEST_PATH = 'carr-library/tests/packaging/test_current_core_retention.py'
CONTROL_PATHS = frozenset((SCRIPT_PATH, WORKFLOW_PATH, TEST_PATH))
PREFLIGHT_BRANCH = 'resonance/release-preflight-2ada-20261205'
PUBLISH_BRANCH = 'resonance/release-draft-2ada-20261205'
TAG = 'resonance-v0.2.0.dev3-2adac96b248a'
RELEASE_NAME = 'Resonance 0.2.0.dev3 - Windows 11 x64 - current CORE'
PRODUCER = {
    'run': 47448624967, 'source': SOURCE, 'tree': TREE,
    'branch': 'resonance/canonical-focused-product-composed-20261204',
    'workflow_id': 440658545,
    'workflow_path': '.github/workflows/resonance-canonical-focused-product.yml',
    'workflow_blob': '156483fd8a97bacd0ffb85259b3113543ce64c76',
    'jobs': {145444395116: 'Windows / exact current source / full installed and transferable core'},
}
COMPLETION = {
    'run': 47448711593, 'source': SOURCE, 'tree': TREE,
    'branch': 'resonance/product-completion-release-20261204',
    'workflow_id': 441406031,
    'workflow_path': '.github/workflows/resonance-product-completion.yml',
    'workflow_blob': '52c71f3e838bc99b358e5adc412b083a766f21ef',
    'jobs': {145444689222: 'ubuntu-24.04 / source and installed wheel',
             145444688922: 'windows-2022 / source and installed wheel'},
}
CORE_ARTIFACT = 'Resonance-canonical-core-candidate-' + SOURCE
EVIDENCE_ARTIFACT = 'carr-windows-' + SOURCE + '-1'
SMALL_RECEIPT = 'canonical-delivery.json'
CHUNK = 1024 * 1024
SMALL_ARCHIVE_LIMIT = 512 * CHUNK
TOTAL_SECONDS = 55 * 60
RECEIVE_SECONDS = 30 * 60
PUBLISH_SECONDS = 25 * 60


def require(value, message):
    if not value:
        raise ValueError(message)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def git(root, *args):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(root), *args],
                                   env=env, timeout=30).decode('utf-8').strip()


def regular_bytes(path, maximum):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= maximum, 'Source must be a bounded ordinary single-link file.')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as incoming:
        stamp = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
        require(stamp(os.fstat(incoming.fileno())) == stamp(before), 'Source changed while opening.')
        raw = incoming.read(maximum + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(incoming.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), 'Source changed while reading.')
    return raw


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save_json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as outgoing:
        json.dump(value, outgoing, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        outgoing.write('\n')
        outgoing.flush()
        os.fsync(outgoing.fileno())


def load_dependencies(product_root, receiver_root):
    """Pin both checkouts and executable helpers before importing any helper."""
    for root, commit, tree in ((product_root, SOURCE, TREE),
                               (receiver_root, RECEIVER_COMMIT, RECEIVER_TREE)):
        require(git(root, 'rev-parse', 'HEAD') == commit
                and git(root, 'rev-parse', 'HEAD^{tree}') == tree
                and not git(root, 'status', '--porcelain', '--untracked-files=no'),
                'An exact clean immutable source checkout is required.')
    for relative, expected in RECEIVER_PINS.items():
        require(blob(regular_bytes(receiver_root / relative, 256 * 1024)) == expected
                and git(receiver_root, 'rev-parse', 'HEAD:' + relative) == expected,
                'Accepted receiver source bytes changed.')
    require(blob(regular_bytes(product_root / LEGACY_PATH, 128 * 1024)) == LEGACY_BLOB
            and git(product_root, 'rev-parse', 'HEAD:' + LEGACY_PATH) == LEGACY_BLOB,
            'Original draft retention implementation changed.')
    legacy = load_module('_original_owner_retention', product_root / LEGACY_PATH)
    receiver = load_module('_accepted_current_core_receiver',
                           receiver_root / '.github/scripts/receive_canonical_core.py')
    transport, offline = receiver.reused_sources()
    base = receiver.profile(require_artifact=False)
    require(base['artifact'] is None and base['core_manifest_sha256'] is None,
            'The preparation profile must stay unbound to hypothetical output.')
    publisher, wheel_source = receiver.trusted_product(product_root, base, offline)
    require(receiver.SOURCE == SOURCE and receiver.TREE == TREE
            and receiver.PRODUCT_TREE == PRODUCT_TREE,
            'Accepted receiver and immutable product differ.')
    configure_legacy(legacy)
    return legacy, receiver, transport, offline, base, publisher, wheel_source


def configure_legacy(legacy):
    """Configure only this finite route; original transport/verifier functions stay unchanged."""
    legacy.OWNER = copy.deepcopy(PRODUCER)
    legacy.CARR = copy.deepcopy(COMPLETION)
    legacy.WORKFLOW_PATH = WORKFLOW_PATH
    legacy.SCRIPT_PATH = SCRIPT_PATH
    legacy.PREFLIGHT_BRANCH = PREFLIGHT_BRANCH
    legacy.PUBLISH_BRANCH = PUBLISH_BRANCH
    legacy.TAG = TAG
    legacy.RELEASE_NAME = RELEASE_NAME
    # 30 minutes receiving + 25 minutes retaining; each old file deadline remains 15 minutes.
    legacy.TOTAL_SECONDS = TOTAL_SECONDS


def validate_artifact(metadata, name, maximum):
    row = metadata.get('workflow_run', {})
    digest = metadata.get('digest', '')
    require(type(metadata.get('id')) is int and metadata['id'] > 0
            and metadata.get('name') == name and metadata.get('expired') is False
            and type(metadata.get('size_in_bytes')) is int
            and 0 < metadata['size_in_bytes'] <= maximum
            and type(digest) is str and re.fullmatch(r'sha256:[0-9a-f]{64}', digest)
            and row.get('id') == PRODUCER['run'] and row.get('head_sha') == SOURCE
            and row.get('head_branch') == PRODUCER['branch']
            and row.get('repository_id') == row.get('head_repository_id') == REPOSITORY_ID,
            'Artifact metadata is not the exact successful current producer output.')
    return {'id': metadata['id'], 'name': name, 'bytes': metadata['size_in_bytes'],
            'sha256': digest.removeprefix('sha256:')}


def discover_artifacts(client, receiver):
    document = client.get(PREFIX + '/actions/runs/' + str(PRODUCER['run'])
                          + '/artifacts?per_page=100', 'producer-artifacts')
    rows = document.get('artifacts')
    require(type(rows) is list and type(document.get('total_count')) is int
            and document['total_count'] == len(rows) <= 100,
            'The producer artifact inventory exceeds its finite admission.')
    chosen = []
    for name, maximum in ((CORE_ARTIFACT, receiver.MAX_ARCHIVE),
                           (EVIDENCE_ARTIFACT, SMALL_ARCHIVE_LIMIT)):
        found = [row for row in rows if row.get('name') == name]
        require(len(found) == 1, 'Exactly one current CORE and one evidence artifact are required.')
        chosen.append(validate_artifact(found[0], name, maximum))
    require(chosen[0]['id'] != chosen[1]['id'], 'CORE and evidence cannot be the same archive.')
    return tuple(chosen)


def read_small_receipt(path, item, receiver, offline):
    """Read only the fixed independently retained receipt after exact transport admission."""
    require(0 < item['bytes'] <= SMALL_ARCHIVE_LIMIT, 'Evidence artifact exceeds its fixed bound.')
    with offline.held_file(path, SMALL_ARCHIVE_LIMIT) as (incoming, size):
        require(size == item['bytes'] and hashlib.file_digest(incoming, 'sha256').hexdigest() == item['sha256'],
                'Evidence archive size or SHA256 changed.')
        incoming.seek(0)
        end = zipfile._EndRecData(incoming)
        require(end is not None and 0 < end[zipfile._ECD_ENTRIES_TOTAL] <= 50000
                and end[zipfile._ECD_ENTRIES_TOTAL] == end[zipfile._ECD_ENTRIES_THIS_DISK]
                and end[zipfile._ECD_SIZE] <= 32 * CHUNK
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0,
                'Evidence archive directory is split or exceeds its fixed bounds.')
        incoming.seek(0)
        with zipfile.ZipFile(incoming) as archive:
            rows = archive.infolist()
            require(len(rows) == end[zipfile._ECD_ENTRIES_TOTAL]
                    and sum(row.file_size for row in rows) <= 2 * 1024 ** 3,
                    'Evidence archive expanded inventory exceeds its fixed bounds.')
            matches = [row for row in rows if row.filename.casefold() == SMALL_RECEIPT]
            require(len(matches) == 1 and matches[0].filename == SMALL_RECEIPT,
                    'Evidence must retain exactly the canonical-delivery.json original.')
            row = matches[0]
            require(0 < row.file_size <= CHUNK and not row.is_dir() and not row.flag_bits & 1
                    and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                    'The independent receipt is not a bounded ordinary ZIP member.')
            with archive.open(row) as source:
                raw = source.read(CHUNK + 1)
                require(len(raw) == row.file_size and not source.read(1),
                        'The independent receipt changed its declared size.')
    receiver.decode(raw, CHUNK)
    return raw


def bind_profile(base, artifact, receipt_raw, receiver):
    require(base.get('artifact') is None and base.get('core_manifest_sha256') is None,
            'Only the reviewed unbound profile may be bound.')
    receipt = receiver.decode(receipt_raw, CHUNK)
    require(receipt.get('schema') == 'resonance.canonical-transferable-candidate/1'
            and receipt.get('status') == 'PASS_RETAINED_CANDIDATE'
            and receipt.get('source_commit') == SOURCE and receipt.get('source_tree') == TREE,
            'The independent receipt belongs to different production.')
    files = receipt.get('files')
    require(type(files) is dict and set(files) == set(receiver.MEMBERS) - {SMALL_RECEIPT},
            'The independent receipt must name the original fourteen other members.')
    for name, row in files.items():
        require(type(row) is dict and set(row) == {'bytes', 'sha256'}
                and receiver.positive(row['bytes']) and row['bytes'] <= receiver.MEMBERS[name]
                and receiver.checksum(row['sha256']), 'An independently retained member binding is invalid.')
    core = receipt.get('bundle_manifest_sha256')
    require(receiver.checksum(core) and core == files['bundle-manifest.json']['sha256'],
            'Independent CORE M and original manifest member disagree.')
    selected = copy.deepcopy(base)
    selected['artifact'] = {key: artifact[key] for key in ('id', 'bytes', 'sha256')}
    selected['core_manifest_sha256'] = core
    require({key: value for key, value in selected.items() if key not in ('artifact', 'core_manifest_sha256')}
            == {key: value for key, value in base.items() if key not in ('artifact', 'core_manifest_sha256')},
            'Dynamic binding changed an immutable source or execution gate.')
    return selected


def validate_observed(observed, receiver):
    require(type(observed) is dict and set(observed) == set(receiver.MEMBERS) and len(observed) == 15,
            'All fifteen admitted originals, including the candidate receipt, are required.')
    for name, row in observed.items():
        require(type(row) is dict and set(row) == {'bytes', 'sha256'}
                and receiver.positive(row['bytes']) and row['bytes'] <= receiver.MEMBERS[name]
                and receiver.checksum(row['sha256']), 'The admitted original identity is invalid.')


def copy_originals(path, out, selected, observed, receiver, offline):
    """Copy only post-admission originals, with no overwrite or pathname extraction."""
    validate_observed(observed, receiver)
    expected = selected['artifact']
    require(not out.exists() and not out.is_symlink(), 'The originals directory must be new.')
    with offline.held_file(path, receiver.MAX_ARCHIVE) as (incoming, size):
        require(size == expected['bytes'] and hashlib.file_digest(incoming, 'sha256').hexdigest() == expected['sha256'],
                'The admitted original archive changed before retention.')
        incoming.seek(0)
        with zipfile.ZipFile(incoming) as archive:
            rows = archive.infolist()
            require(len(rows) == 15 and {row.filename for row in rows} == set(observed),
                    'Post-admission member names changed.')
            out.mkdir(mode=0o700)
            before = out.lstat()
            directory_fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                def check_directory():
                    held, named = os.fstat(directory_fd), out.lstat()
                    require(stat.S_ISDIR(named.st_mode) and named.st_uid == held.st_uid == os.getuid()
                            and not named.st_mode & 0o077 and not held.st_mode & 0o077
                            and (held.st_dev, held.st_ino) == (before.st_dev, before.st_ino)
                            == (named.st_dev, named.st_ino), 'The owned originals directory was replaced.')
                check_directory()
                for row in rows:
                    item = observed[row.filename]
                    require(row.file_size == item['bytes'] and not row.is_dir() and not row.flag_bits & 1
                            and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                            and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG),
                            'A retained original changed shape after admission.')
                    check_directory()
                    count, value = 0, hashlib.sha256()
                    fd = os.open(row.filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=directory_fd)
                    with os.fdopen(fd, 'wb') as target, archive.open(row) as source:
                        while block := source.read(min(CHUNK, item['bytes'] - count + 1)):
                            count += len(block)
                            require(count <= item['bytes'], 'A copied original exceeds its admitted size.')
                            target.write(block)
                            value.update(block)
                        target.flush()
                        os.fsync(target.fileno())
                    require(count == item['bytes'] and value.hexdigest() == item['sha256'],
                            'A copied original differs from the admitted all-fifteen inventory.')
                check_directory()
            finally:
                os.close(directory_fd)
        incoming.seek(0)
        require(hashlib.file_digest(incoming, 'sha256').hexdigest() == expected['sha256'],
                'The outer original changed during retention copying.')
    verify_originals(out, observed, offline)
    return copy.deepcopy(observed)


def verify_originals(directory, observed, offline):
    before = directory.lstat()
    require(stat.S_ISDIR(before.st_mode) and before.st_uid == os.getuid()
            and not before.st_mode & 0o077, 'Use the private owned originals directory.')
    require({path.name for path in directory.iterdir()} == set(observed), 'Retained file inventory changed.')
    for name, item in observed.items():
        path = directory / name
        require(path.lstat().st_nlink == 1, 'Retained originals cannot have hard-link aliases.')
        with offline.held_file(path, item['bytes']) as (stream, size):
            require(size == item['bytes'] and hashlib.file_digest(stream, 'sha256').hexdigest() == item['sha256'],
                    'A retained original changed before draft admission.')
    after = directory.lstat()
    require((before.st_dev, before.st_ino, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_ctime_ns),
            'The owned originals directory changed during verification.')


class HeldSource:
    """Old Client.upload's path-shaped input; open() duplicates the already held fd."""
    def __init__(self, name, stream):
        self.name, self.stream = name, stream

    def __truediv__(self, name):
        require(name == self.name, 'Upload requested an unadmitted filename.')
        return self

    @contextlib.contextmanager
    def open(self, mode):
        require(mode == 'rb', 'Held originals are read-only.')
        self.stream.seek(0)
        with os.fdopen(os.dup(self.stream.fileno()), 'rb') as duplicate:
            yield duplicate


def held_upload(client, release_id, item, directory, offline):
    path = directory / item['name']
    before = directory.lstat()
    require(stat.S_ISDIR(before.st_mode) and before.st_uid == os.getuid()
            and not before.st_mode & 0o077 and path.lstat().st_nlink == 1,
            'Upload requires private owned single-link originals.')
    with offline.held_file(path, item['bytes']) as (source, size):
        require(size == item['bytes'] and hashlib.file_digest(source, 'sha256').hexdigest() == item['sha256'],
                'An original changed before upload.')
        source.seek(0)
        # No pathname is reopened by the unchanged original Client.upload method.
        result = client.upload(release_id, item, HeldSource(item['name'], source))
        source.seek(0)
        require(hashlib.file_digest(source, 'sha256').hexdigest() == item['sha256'],
                'An original changed while uploading; partial draft retained.')
    after = directory.lstat()
    require((before.st_dev, before.st_ino) == (after.st_dev, after.st_ino),
            'The originals directory was replaced; partial draft retained.')
    return result


def repository_url(value, kind, filename=None):
    require(type(value) is str, 'GitHub did not return a retained download URL.')
    parts = urlsplit(value)
    require(parts.scheme == 'https' and parts.netloc == 'github.com' and not parts.query
            and not parts.fragment and not parts.username and not parts.password,
            'Returned retained URL has another origin or credentials.')
    prefix = '/' + REPOSITORY + '/releases/' + ('tag/' if kind == 'release' else 'download/')
    require(parts.path.startswith(prefix), 'Returned retained URL has another repository or route.')
    tail = parts.path[len(prefix):].split('/')
    require(len(tail) == (1 if kind == 'release' else 2)
            and all(segment and re.fullmatch(r'[A-Za-z0-9._%-]+', segment) for segment in tail)
            and all(unquote(segment) not in ('.', '..') and '/' not in unquote(segment) for segment in tail),
            'Returned retained URL has an unsafe path.')
    if filename is not None:
        require(unquote(tail[-1]) == filename, 'Returned download URL names another original.')
    # Preserve GitHub's actual untagged-... draft route, never synthesize one from TAG.
    return value


def release_files(observed, receiver):
    validate_observed(observed, receiver)
    return tuple(dict(name=name, bytes=row['bytes'], sha256=row['sha256'],
                      content_type=('application/zip' if name.endswith('.zip') else
                                    'application/json' if name.endswith('.json') else
                                    'text/plain' if name.endswith('.txt') else 'application/octet-stream'))
                 for name, row in sorted(observed.items()))


def release_body(selected, files):
    return ('Resonance 0.2.0.dev3 для Windows 11 x64. Чернетка випуску для власника.\n\n'
            'Початкові Application ZIP і Sources ZIP збережено без перепакування. '
            'Розпакуйте обидва в одну нову папку, відкрийте Universal-Research-Library '
            'та запустіть SetupOnThisPC.cmd. '
            'Він запитає згоду на завантаження фіксованих компонентів для цього ПК. '
            'START_HERE_UK.txt та INSTALLER_SCOPE.txt збережені без змін.\n\n'
            'Exact source: ' + SOURCE + '\nCORE M: ' + selected['core_manifest_sha256']
            + '\nProducer: 47448624967/1; completion: 47448711593/1.\n'
            'Усі 15 файлів прийняті незмінним повним receiver та оригінальним two-ZIP verifier. '
            'У цьому збереженні installer/application не виконуються. '
            'EXE не має Authenticode-підпису; NVDA та приватний join мають окремі gates. '
            'Чернетка не є твердженням про завершене приймання цілого продукту.\n\nSHA256:\n'
            + ''.join(item['sha256'] + '  ' + item['name'] + '\n' for item in files))


def verify_context(client, mode, control_root):
    expected_branch = PREFLIGHT_BRANCH if mode in ('preflight', 'readiness') else PUBLISH_BRANCH
    sha, run_id = os.environ.get('GITHUB_SHA', ''), os.environ.get('GITHUB_RUN_ID', '')
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
            and os.environ.get('GITHUB_EVENT_NAME') == 'push'
            and os.environ.get('GITHUB_REF') == 'refs/heads/' + expected_branch
            and os.environ.get('GITHUB_RUN_ATTEMPT') == '1'
            and re.fullmatch(r'[0-9a-f]{40}', sha) and run_id.isdecimal(),
            'Retention execution context is not the exact controlled push branch.')
    require(git(control_root, 'rev-parse', 'HEAD') == sha
            and git(control_root, 'rev-parse', 'HEAD^') == SOURCE
            and set(git(control_root, 'diff', '--name-only', SOURCE, 'HEAD').splitlines()) == CONTROL_PATHS
            and not git(control_root, 'status', '--porcelain', '--untracked-files=no'),
            'Only the three reviewed control additions over the immutable product are allowed.')
    run = client.api(PREFIX + '/actions/runs/' + run_id)
    require(run.get('id') == int(run_id) and run.get('head_sha') == sha
            and run.get('head_branch') == expected_branch and run.get('path') == WORKFLOW_PATH
            and run.get('event') == 'push' and run.get('run_attempt') == 1
            and type(run.get('workflow_id')) is int and run['workflow_id'] > 0,
            'Actual retention run identity differs from its controlled context.')
    for key in ('repository', 'head_repository'):
        require(run.get(key, {}).get('id') == REPOSITORY_ID
                and run[key].get('full_name') == REPOSITORY and run[key].get('private') is False,
                'Actual retention run repository differs.')
    sources = {}
    for relative in sorted(CONTROL_PATHS):
        raw = regular_bytes(control_root / relative, 256 * 1024)
        remote = client.api(PREFIX + '/contents/' + relative + '?ref=' + sha)
        require(remote.get('sha') == blob(raw) == git(control_root, 'rev-parse', 'HEAD:' + relative),
                'Retention control bytes differ from the actual run source.')
        sources[relative] = {'blob': blob(raw), 'bytes': len(raw), 'sha256': sha256(raw)}
    return run, {'commit': sha, 'run_id': int(run_id), 'attempt': 1,
                 'branch': expected_branch, 'source_files': sources}


def admission(client, legacy, recorded, receiver, offline, base):
    # Exact legacy job IDs/workflow IDs and the receiver's all-58 step contract both apply.
    legacy.verify_run(client, PRODUCER)
    legacy.verify_run(client, COMPLETION)
    core, evidence = discover_artifacts(recorded, receiver)
    intermediate = copy.deepcopy(base)
    intermediate['artifact'] = {key: core[key] for key in ('id', 'bytes', 'sha256')}
    gates = receiver.admit_api(recorded, intermediate, offline)
    legacy.verify_artifact(client, core)
    legacy.verify_artifact(client, evidence)
    return core, evidence, gates


def receive(work, product_root, dependencies, client, token, report):
    legacy, receiver, transport, offline, base, publisher, wheel_source = dependencies
    api = work / 'api'
    api.mkdir(mode=0o700)
    recorded = transport.RecordedGitHub(token, api)
    try:
        core, evidence, gates = admission(client, legacy, recorded, receiver, offline, base)
        report['current_execution_gates'] = gates
        report['artifacts'] = {'core': core, 'evidence': evidence}
        require(shutil.disk_usage(work).free >= 3 * core['bytes'] + evidence['bytes'] + 256 * CHUNK,
                'Insufficient free space for exact originals and bounded verification copies.')
        evidence_path = work / 'producer-evidence.zip'
        recorded.download(PREFIX + '/actions/artifacts/' + str(evidence['id']) + '/zip', evidence_path, evidence)
        independent = read_small_receipt(evidence_path, evidence, receiver, offline)
        with (work / 'independent-canonical-delivery.json').open('xb') as output:
            output.write(independent)
        selected = bind_profile(base, core, independent, receiver)
        save_json(work / 'bound-receiver-profile.json', selected)
        require(receiver.profile(work / 'bound-receiver-profile.json') == selected,
                'The runtime-bound profile failed the unchanged receiver admission.')
        report['core_manifest_sha256'] = selected['core_manifest_sha256']
        report['independent_receipt_sha256'] = sha256(independent)
        original, containers = work / 'canonical-core-artifact.zip', work / 'containers'
        containers.mkdir(mode=0o700)
        recorded.download(PREFIX + '/actions/artifacts/' + str(core['id']) + '/zip', original, core)
        observed, bodies = receiver.read_artifact(original, containers, selected, offline)
        require(bodies[SMALL_RECEIPT] == independent,
                'CORE and independent evidence must retain byte-identical canonical receipts.')
        manifest, parsed = receiver.verify_receipts(observed, bodies, selected, publisher)
        report['archives'] = receiver.verify_zip_union(containers, bodies, parsed, publisher)
        report['application_wheel'] = receiver.retain_firstparty(containers, work / 'firstparty', bodies,
                                        manifest, parsed, publisher, wheel_source, product_root)
        handoff = {path.name: {'bytes': path.stat().st_size, 'sha256': transport.file_sha(path)}
                   for path in (work / 'firstparty').iterdir()}
        expected = {receiver.WHEEL: manifest['files']['wheelhouse/' + receiver.WHEEL],
                    'application-source.json': manifest['files']['application-source.json'],
                    'bundle-manifest.json': selected['core_manifest_sha256']}
        require(set(handoff) == set(expected)
                and all(handoff[name]['sha256'] == value for name, value in expected.items()),
                'The exact source-verified first-party handoff changed.')
        receiver.trusted_product(product_root, selected, offline)
        copy_originals(original, work / 'originals', selected, observed, receiver, offline)
        report.update(members=observed, handoff_members=handoff,
                      receiver_status='EXACT_CURRENT_CORE_TRANSFER_VERIFIED',
                      verified_core_payload_files=len(manifest['files']))
        return selected, observed
    finally:
        report['api_snapshots'] = recorded.records


def publish_originals(client, legacy, directory, selected, observed, receiver, offline, report):
    legacy.FILES = release_files(observed, receiver)
    legacy.RELEASE_BODY = release_body(selected, legacy.FILES)
    verify_originals(directory, observed, offline)
    legacy.verify_tag(client)
    release = legacy.find_release(client)
    existing = legacy.verify_release(client, release) if release is not None else {}
    client.mutations_admitted = True
    if release is None:
        report.setdefault('mutation_attempts', []).append({'operation': 'create_draft', 'tag': TAG})
        release = client.api(PREFIX + '/releases', method='POST', payload={
            'tag_name': TAG, 'target_commitish': SOURCE, 'name': RELEASE_NAME,
            'body': legacy.RELEASE_BODY, 'draft': True, 'prerelease': True,
            'generate_release_notes': False, 'make_latest': 'false'})
        report['created_release_id'] = release.get('id')
        existing = legacy.verify_release(client, release)
    report['release_id'] = release['id']
    report['assets'] = []
    for item in legacy.FILES:
        asset_id = (existing[item['name']]['id'] if item['name'] in existing else
                    held_upload(client, release['id'], item, directory, offline))
        for attempt in range(7):
            asset = client.api(PREFIX + '/releases/assets/' + str(asset_id))
            if asset.get('digest') or attempt == 6:
                break
            client.remaining()
            time.sleep(5)
        checked = legacy.verify_asset(asset, item)
        checked['browser_download_url'] = repository_url(checked['browser_download_url'], 'asset', item['name'])
        report['assets'].append(checked)
    final = client.api(PREFIX + '/releases/' + str(release['id']))
    require(len(legacy.verify_release(client, final)) == 15, 'Final draft does not contain all fifteen originals.')
    legacy.verify_tag(client)
    verify_originals(directory, observed, offline)
    report.update(result='DRAFT_READY', draft=True, prerelease=True, originals_unchanged=True,
                  release_url=repository_url(final.get('html_url'), 'release'))


def execute(mode, work, product_root, receiver_root, control_root):
    require(sys.platform == 'linux' and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode,
            'Use isolated Linux CPython 3.11.18 with -I -B.')
    require(work.is_absolute() and not work.exists() and not work.is_symlink(), 'Use one new absolute output directory.')
    if mode != 'offline-preflight':
        parent = Path(os.environ.get('RUNNER_TEMP', '')).resolve(strict=True)
        expected = 'resonance-retention-' + os.environ.get('GITHUB_RUN_ID', '') + '-' + os.environ.get('GITHUB_RUN_ATTEMPT', '')
        require(work.parent.resolve(strict=True) == parent and work.name == expected,
                'Use the exact owned runner-temporary directory.')
    work.mkdir(mode=0o700)
    report = {'schema': 'resonance.current-core-draft-retention/1', 'mode': mode, 'result': 'FAIL',
              'source_commit': SOURCE, 'source_tree': TREE, 'receiver_commit': RECEIVER_COMMIT,
              'artifact': None, 'core_manifest_sha256': None, 'release_mutation_admitted': False,
              'installer_execution': 'NOT_RUN', 'application_execution': 'NOT_RUN',
              'private_join': 'NOT_ADMITTED', 'current_nvda': 'SEPARATE_REQUIRED_GATE',
              'whole_product_readiness': 'NOT_ESTABLISHED_BY_RETENTION',
              'budgets_seconds': {'total': TOTAL_SECONDS, 'receive': RECEIVE_SECONDS, 'publish': PUBLISH_SECONDS}}
    client, status, started = None, 2, time.monotonic()
    def timeout(_signal, _frame):
        raise TimeoutError('The finite retention stage deadline expired.')
    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(RECEIVE_SECONDS)
    try:
        dependencies = load_dependencies(product_root, receiver_root)
        legacy, receiver, transport, offline, base, _publisher, _wheel = dependencies
        report['reused_source_blobs'] = dict(RECEIVER_PINS, **{LEGACY_PATH: LEGACY_BLOB})
        if mode == 'offline-preflight':
            report.update(result='OFFLINE_PREFLIGHT_PASS', mutations='NONE', network='NOT_USED')
            status = 0
            return status
        token = os.environ.pop('GITHUB_TOKEN', '')
        require(type(token) is str and token and '\r' not in token and '\n' not in token,
                'The exact repository job token is required.')
        client = legacy.Client(token, 'publish' if mode == 'publish' else 'preflight', report)
        current, report['publisher'] = verify_context(client, mode, control_root)
        if mode == 'publish':
            report['preflight'] = legacy.verify_prior_preflight(client, current)
        if mode == 'readiness':
            api = work / 'api'
            api.mkdir(mode=0o700)
            recorded = transport.RecordedGitHub(token, api)
            try:
                core, evidence, gates = admission(client, legacy, recorded, receiver, offline, base)
                report.update(result='READINESS_PASS', artifacts={'core': core, 'evidence': evidence},
                              current_execution_gates=gates, mutations='NONE', payload_download='NOT_RUN')
            finally:
                report['api_snapshots'] = recorded.records
            status = 0
            return status
        selected, observed = receive(work, product_root, dependencies, client, token, report)
        report['artifact'] = selected['artifact']
        legacy.FILES = release_files(observed, receiver)
        legacy.RELEASE_BODY = release_body(selected, legacy.FILES)
        report['tag'] = legacy.verify_tag(client)
        existing = legacy.find_release(client)
        if existing is not None:
            legacy.verify_release(client, existing)
        report['existing_release_id'] = None if existing is None else existing['id']
        if mode == 'preflight':
            report.update(result='PREFLIGHT_PASS', mutations='NONE')
            status = 0
            return status
        # Re-read unchanged source/execution/metadata boundaries immediately before mutation.
        signal.alarm(min(PUBLISH_SECONDS, max(1, int(TOTAL_SECONDS - (time.monotonic() - started)))))
        client.deadline = min(client.deadline, time.monotonic() + PUBLISH_SECONDS)
        reread_dir = work / 'api-before-mutation'
        reread_dir.mkdir(mode=0o700)
        recorded = transport.RecordedGitHub(token, reread_dir)
        try:
            core, evidence, gates = admission(client, legacy, recorded, receiver, offline, base)
            require({'core': core, 'evidence': evidence} == report['artifacts'],
                    'Artifact metadata changed after complete receiver admission.')
            receiver.trusted_product(product_root, selected, offline)
            legacy.verify_prior_preflight(client, current)
            verify_originals(work / 'originals', observed, offline)
            publish_originals(client, legacy, work / 'originals', selected, observed, receiver, offline, report)
        finally:
            report['pre_mutation_api_snapshots'] = recorded.records
        status = 0
        return status
    except BaseException as error:
        report['error_type'] = type(error).__name__
        if isinstance(error, (ValueError, TimeoutError)) or type(error).__name__ == 'Failure':
            report['error'] = str(error)[:1000]
        report['partial_draft_policy'] = 'PRESERVED_NO_AUTOMATIC_OVERWRITE_OR_DELETE'
        return status
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        report['process_exit'] = status
        report['elapsed_seconds'] = round(time.monotonic() - started, 3)
        report['release_mutation_admitted'] = bool(client and client.mutations_admitted)
        save_json(work / 'release-retention.json', report)
        print(json.dumps(report, sort_keys=True, ensure_ascii=True, allow_nan=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('plan', 'offline-preflight', 'readiness', 'preflight', 'publish'),
                        nargs='?', default='plan')
    parser.add_argument('--product-root', type=Path)
    parser.add_argument('--receiver-root', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if args.mode == 'plan':
        print(json.dumps({'result': 'PLAN_ONLY_NO_NETWORK', 'source_commit': SOURCE,
              'receiver_commit': RECEIVER_COMMIT, 'producer_run': PRODUCER['run'],
              'completion_run': COMPLETION['run'], 'artifact': None, 'core_manifest_sha256': None,
              'publication': 'OWNER_DRAFT_ONLY_AFTER_SAME_CONTROL_PREFLIGHT', 'mutations': 'NONE'}, indent=2))
        return 0
    require(args.product_root is not None and args.receiver_root is not None and args.output is not None,
            'Explicit source checkout, receiver checkout and new output are required.')
    return execute(args.mode, args.output, args.product_root.resolve(strict=True),
                   args.receiver_root.resolve(strict=True), Path(__file__).resolve().parents[2])


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'result': 'REFUSED', 'error_type': type(error).__name__}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)

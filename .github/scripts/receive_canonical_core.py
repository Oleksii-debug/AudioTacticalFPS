#!/usr/bin/env python3
"""Receive the one current canonical CORE without running its payload.

Reuse the previously executed GET transport and offline API admission unchanged,
and the selected product's existing complete two-ZIP and source-wheel verifiers.
Only the selected ZIP containers and exact first-party wheel are copied into a
fresh owned directory. Neither the EXE nor application/model payload is run.
Actual artifact/M pins are required before any authenticated request.
"""
from __future__ import annotations

import argparse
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
import zipfile

HERE = Path(__file__).resolve().parent
REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
SOURCE = '2adac96b248a8069cb4827fdd2613ec084357b9d'
TREE = 'e4db193eb3d8c0a979c71a80ddc9b4b9844a584a'
PRODUCT_TREE = '3fa3d1c40d8f7ab1c68c3570f2445775392e838f'
PRODUCER_RUN = 47448624967
COMPLETION_RUN = 47448711593
PROFILE = HERE / 'canonical_core_receiver_profile.json'
REUSED = {
    'res02_receive_final_artifact.py': '542f7113675019fecb83ae4ac03dd3c02dd12efe',
    'verify_standard_artifact.py': '94c177dc3a3ffbc5b85125a7df5d550aa0418f09',
}
WHEEL = 'universal_research_library-0.2.0.dev3-py3-none-any.whl'
APP = 'Universal-Research-Library-Application-' + SOURCE[:12] + '.zip'
SOURCES = 'Universal-Research-Library-Sources-' + SOURCE[:12] + '.zip'
CHUNK = 1024 * 1024
MAX_ARCHIVE = 2 * 1024 ** 3 + 8 * CHUNK
TOTAL_SECONDS = 30 * 60
MEMBERS = {
    'ResonanceSetup.exe': 2 * 1024 ** 3,
    APP: 2 * 1024 ** 3 - 1,
    SOURCES: 2 * 1024 ** 3 - 1,
    'START_HERE_UK.txt': 64 * 1024,
    'INSTALLER_SCOPE.txt': 64 * 1024,
    'bundle-manifest.json': 8 * CHUNK,
    'setup-build.json': 128 * 1024,
    'standard-installer-qualification.json': 128 * 1024,
    'toolchain-receipt.json': 64 * 1024,
    'core-relationship.json': CHUNK,
    'delivery-verification.json': CHUNK,
    'canonical-delivery.json': CHUNK,
    'owner-local-install-receipt.json': 256 * 1024,
    'owner-local-native-checks.json': 256 * 1024,
    'owner-local-qualification.json': 256 * 1024,
}
LIFECYCLE = (
    'actual_inno_install', 'actual_offline_runtime_bootstrap', 'per_user_start_menu',
    'per_user_repair_uninstall_registration', 'fresh_shortcut_collision_refused',
    'uninstaller_wrapper_removed', 'native_launcher_prelaunch_lease', 'live_job_preserved',
    'repair_retains_modified_and_foreign_files', 'actual_repair', 'actual_uninstall',
    'populated_library_bytes_preserved',
)
OWNER_PHASES = ('helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare',
                'native-attach', 'offline-install', 'local-audio')


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def positive(value):
    return type(value) is int and value > 0


def checksum(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def decode(raw, limit=8 * CHUNK):
    require(len(raw) <= limit, 'JSON exceeds its fixed input limit.')
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON field.')
            result[key] = value
        return result
    def nonfinite(_value):
        raise ValueError('Non-finite JSON value.')
    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    require(type(value) is dict, 'A JSON object is required.')
    return value


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reused_sources():
    loaded = {}
    for name, expected in REUSED.items():
        path = HERE / 'receiver_sources' / name
        raw = path.read_bytes()
        require(len(raw) <= 128 * 1024 and blob(raw) == expected,
                'The previously executed receiver source changed.')
        loaded[name] = load_module('_exact_' + name.removesuffix('.py'), path)
    transport = loaded['res02_receive_final_artifact.py']
    offline = loaded['verify_standard_artifact.py']
    require(transport.REPOSITORY == offline.REPOSITORY == REPOSITORY
            and offline.PRIVATE_JOIN_APPROVAL is None,
            'Only the unchanged public read-only receiver is admitted.')
    return transport, offline


def profile(path=PROFILE, *, require_artifact=True):
    selected = decode(path.read_bytes(), 64 * 1024)
    require(selected.get('schema') == 'resonance.canonical-core-receiver-profile/1'
            and selected.get('source_commit') == SOURCE and selected.get('source_tree') == TREE
            and selected.get('product_tree') == PRODUCT_TREE,
            'This receiver only admits the reviewed current product source.')
    for role, run_id, branch, names in (
        ('producer', PRODUCER_RUN, 'resonance/canonical-focused-product-composed-20261204',
         ['Windows / exact current source / full installed and transferable core']),
        ('completion', COMPLETION_RUN, 'resonance/product-completion-release-20261204',
         ['ubuntu-24.04 / source and installed wheel', 'windows-2022 / source and installed wheel']),
    ):
        row = selected.get(role, {})
        require(row.get('run_id') == run_id and row.get('run_attempt') == 1
                and row.get('branch') == branch and row.get('job_names') == names,
                'The exact current producer/completion profile is required.')
    steps = selected['producer'].get('required_steps')
    require(type(steps) is list and len(steps) == len(set(steps)) == 58
            and all(type(step) is str and step for step in steps),
            'All fifty-eight reviewed producer steps are required.')
    if require_artifact:
        row = selected.get('artifact')
        require(type(row) is dict and set(row) == {'id', 'bytes', 'sha256'}
                and positive(row['id']) and positive(row['bytes']) and row['bytes'] <= MAX_ARCHIVE
                and checksum(row['sha256']) and checksum(selected.get('core_manifest_sha256')),
                'Actual successful artifact and CORE M are not yet bound; no network request is authorized.')
    return selected


def git(root, *args):
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(root), *args],
                                   env=environment, timeout=30).decode('utf-8').strip()


def trusted_product(root, selected, offline):
    require(git(root, 'rev-parse', 'HEAD') == SOURCE
            and git(root, 'rev-parse', 'HEAD^{tree}') == TREE
            and git(root, 'rev-parse', 'HEAD:carr-library') == PRODUCT_TREE,
            'The read-only product checkout must be the exact original producer source.')
    require(not git(root, 'status', '--porcelain', '--untracked-files=no'),
            'Tracked product checkout files changed.')
    expected_names = {
        '.github/workflows/resonance-canonical-focused-product.yml',
        '.github/workflows/resonance-product-completion.yml',
        'carr-library/packaging/create_delivery.py',
        'carr-library/packaging/install_windows.py',
        'carr-library/packaging/source_wheel.py',
    }
    require(set(selected['source_pins']) == expected_names, 'Unexpected trusted verifier source inventory.')
    for relative, expected in selected['source_pins'].items():
        with offline.held_file(root / relative, 2 * CHUNK) as (stream, size):
            raw = stream.read(2 * CHUNK + 1)
            require(len(raw) == size and blob(raw) == expected
                    and git(root, 'rev-parse', 'HEAD:' + relative) == expected,
                    'Trusted verifier/producer bytes differ from the selected source.')
    packaging = root / 'carr-library/packaging'
    return (load_module('_current_delivery_verifier', packaging / 'create_delivery.py'),
            load_module('_current_wheel_verifier', packaging / 'source_wheel.py'))


def admit_api(client, selected, offline):
    base = '/repos/' + REPOSITORY
    commit = client.get(base + '/git/commits/' + SOURCE, 'source-commit')
    tree = client.get(base + '/git/trees/' + TREE + '?recursive=1', 'source-tree')
    paths = offline.source_tree_paths(commit, tree, REPOSITORY, SOURCE, TREE)
    require(paths.get('carr-library', {}).get('sha') == PRODUCT_TREE
            and paths['carr-library'].get('type') == 'tree', 'The product subtree differs.')
    for relative, expected in selected['source_pins'].items():
        offline.require_blob(paths, relative, expected)
    gates = {}
    for role in ('producer', 'completion'):
        chosen = selected[role]
        run = client.get(base + '/actions/runs/' + str(chosen['run_id']), role + '-run')
        require(run.get('id') == chosen['run_id'] and run.get('run_attempt') == 1
                and run.get('event') == 'push' and run.get('head_branch') == chosen['branch'],
                'Workflow origin or attempt changed.')
        jobs = client.get(base + '/actions/runs/' + str(chosen['run_id'])
                          + '/attempts/1/jobs?per_page=100', role + '-jobs')
        gate = offline.workflow_gate({'run': run, 'jobs': jobs}, repository=REPOSITORY,
            source=SOURCE, path=chosen['path'], blob=selected['source_pins'][chosen['path']],
            names=set(chosen['job_names']))
        require(gate['status'] == 'PASS', 'A required current-source execution gate is not complete.')
        if role == 'producer':
            steps = jobs['jobs'][0].get('steps', [])
            require(type(steps) is list, 'The actual producer steps are missing.')
            for name in chosen['required_steps']:
                found = [step for step in steps if step.get('name') == name]
                require(len(found) == 1 and found[0].get('status') == 'completed'
                        and found[0].get('conclusion') == 'success',
                        'An original producer, installation, or retention step is incomplete.')
        gates[role] = gate
    expected = selected['artifact']
    artifact = client.get(base + '/actions/artifacts/' + str(expected['id']), 'artifact')
    require(artifact.get('id') == expected['id'] and artifact.get('expired') is False
            and artifact.get('name') == 'Resonance-canonical-core-candidate-' + SOURCE
            and artifact.get('size_in_bytes') == expected['bytes']
            and artifact.get('digest') == 'sha256:' + expected['sha256']
            and artifact.get('workflow_run', {}).get('id') == PRODUCER_RUN
            and artifact['workflow_run'].get('head_sha') == SOURCE,
            'The retained artifact is not the independently selected current producer output.')
    return gates


def read_artifact(path, containers, selected, offline):
    """Stream the exact 15-member envelope; copy only its two ZIP containers."""
    expected = selected['artifact']
    observed, bodies = {}, {}
    with offline.held_file(path, MAX_ARCHIVE) as (stream, size):
        outer = hashlib.sha256()
        while block := stream.read(CHUNK):
            outer.update(block)
        require(size == expected['bytes'] and outer.hexdigest() == expected['sha256'],
                'The actual downloaded outer artifact bytes changed.')
        stream.seek(0)
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == len(MEMBERS)
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == len(MEMBERS)
                and end[zipfile._ECD_SIZE] <= 64 * 1024
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0,
                'The bounded fifteen-member artifact directory is required.')
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == len(MEMBERS) and {row.filename for row in infos} == set(MEMBERS)
                    and len({row.filename.casefold() for row in infos}) == len(MEMBERS)
                    and min(row.header_offset for row in infos) == 0
                    and len({row.header_offset for row in infos}) == len(MEMBERS)
                    and sum(row.file_size for row in infos) <= MAX_ARCHIVE,
                    'Artifact members, offsets, or expanded byte budget differ.')
            for row in infos:
                require(row.orig_filename == row.filename and not row.is_dir()
                        and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                        and not row.external_attr & (0x10 | 0x400)
                        and not row.flag_bits & (1 | 0x40 | 0x2000)
                        and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 < row.file_size <= MEMBERS[row.filename],
                        'Unexpected, linked, encrypted, empty, or oversized artifact entry.')
                kept, count, value = [], 0, hashlib.sha256()
                destination = (containers / row.filename).open('xb') if row.filename in (APP, SOURCES) else None
                try:
                    with archive.open(row) as source:
                        while block := source.read(CHUNK):
                            count += len(block)
                            require(count <= row.file_size, 'An artifact member exceeded its declared length.')
                            value.update(block)
                            if destination is not None:
                                destination.write(block)
                            elif row.filename != 'ResonanceSetup.exe':
                                kept.append(block)
                    require(count == row.file_size, 'Truncated artifact member.')
                    if destination is not None:
                        destination.flush()
                        os.fsync(destination.fileno())
                finally:
                    if destination is not None:
                        destination.close()
                observed[row.filename] = {'bytes': count, 'sha256': value.hexdigest()}
                if row.filename not in (APP, SOURCES, 'ResonanceSetup.exe'):
                    bodies[row.filename] = b''.join(kept)
    return observed, bodies


def verify_receipts(observed, bodies, selected, publisher):
    parsed = {name: decode(raw, MEMBERS[name]) for name, raw in bodies.items() if name.endswith('.json')}
    candidate = parsed['canonical-delivery.json']
    require(candidate.get('schema') == 'resonance.canonical-transferable-candidate/1'
            and candidate.get('status') == 'PASS_RETAINED_CANDIDATE'
            and candidate.get('source_commit') == SOURCE and candidate.get('source_tree') == TREE
            and candidate.get('files') == {name: value for name, value in observed.items()
                                           if name != 'canonical-delivery.json'},
            'The retained candidate does not bind every exact member to the current source.')
    manifest_raw = bodies['bundle-manifest.json']
    core = digest(manifest_raw)
    require(core == selected['core_manifest_sha256'] == candidate.get('bundle_manifest_sha256'),
            'The actual current CORE M differs from its independent pin.')
    manifest = publisher._manifest(manifest_raw, SOURCE)
    publisher._require_transferable_runtime_inventory(manifest)
    require(manifest.get('source_tree') == TREE
            and all(manifest.get(key) is True for key in ('bundled_python', 'bundled_model', 'bundled_ocr', 'bundled_launcher'))
            and manifest.get('bundled_audio_runtime') is False
            and manifest.get('bundled_native_runtime', False) is False,
            'The current transferable complete CORE profile is required.')
    require(all(candidate.get(key) == 'PASS' for key in (
        'actual_standard_install_repair_uninstall', 'same_source_full_bundle_checks', 'complete_archive_inverse',
        'ordinary_setup_on_this_pc_with_audio', 'owner_local_native_checks'))
        and candidate.get('owner_local_process_cleanup') == 'CONFIRMED'
        and candidate.get('authenticode_verified') is False
        and candidate.get('installed_nvda') == candidate.get('native_prerequisite_bootstrap_in_installer') == 'NOT_RUN'
        and candidate.get('supplemental_native_payload') == candidate.get('ffmpeg_payload') == 'NOT_INCLUDED'
        and candidate.get('whole_product_qualification') == 'PENDING_OTHER_CANONICAL_WORKFLOWS_AND_FINAL_RECEIVER'
        and candidate.get('separate_voice_translation_music_components') == 'NOT_QUALIFIED_BY_THIS_LIFECYCLE',
        'The candidate overstates or omits a required current qualification boundary.')
    build = parsed['setup-build.json']
    native = parsed['standard-installer-qualification.json']
    exe = observed['ResonanceSetup.exe']
    for receipt in (build, native):
        require(type(receipt.get('schema')) is int and receipt['schema'] == 1
                and receipt.get('source_commit') == SOURCE
                and receipt.get('bundle_manifest_sha256') == core
                and receipt.get('setup_sha256') == exe['sha256'],
                'The standard EXE build/lifecycle belongs to different bytes or CORE M.')
    require(build.get('status') == 'BUILT_NOT_INSTALLED' and build.get('setup_bytes') == exe['bytes']
            and build.get('toolchain') == parsed['toolchain-receipt.json']
            and candidate.get('setup_sha256') == exe['sha256'] and candidate.get('setup_bytes') == exe['bytes'],
            'The standard EXE compiler receipt or exact size differs.')
    require(native.get('status') == 'PASS' and all(native.get(key) is True for key in LIFECYCLE)
            and native.get('authenticode_verified') is False and native.get('nvda_verified') is False
            and native.get('unprivileged_account_qualification') == native.get('native_network_trace') == 'NOT_RUN',
            'The exact standard EXE did not retain every original lifecycle gate and limitation.')
    relationship = parsed['core-relationship.json']
    require(relationship.get('schema') == 'resonance.canonical-core-relationship/1'
            and relationship.get('status') == 'PASS' and relationship.get('source_commit') == SOURCE
            and relationship.get('source_tree') == TREE and relationship.get('transferable_manifest_sha256') == core
            and relationship.get('transferred_file_count') == len(manifest['files'])
            and relationship.get('all_transferred_files_identical_to_tested_full_bundle') is True
            and relationship.get('standard_lifecycle_sha256') == digest(bodies['standard-installer-qualification.json'])
            and relationship.get('supplemental_native_transfer') is False and relationship.get('ffmpeg_transfer') is False
            and checksum(relationship.get('actual_full_manifest_sha256')),
            'The current tested full-bundle to CORE relationship is incomplete.')
    excluded = relationship.get('excluded_local_only_files')
    require(type(excluded) is dict and bool(excluded)
            and all(name.startswith(('audio-runtime/', 'native-runtime/')) and checksum(value)
                    for name, value in excluded.items())
            and not set(excluded) & set(manifest['files']),
            'A transferred file was hidden as a locally installed supplement.')
    owner = parsed['owner-local-install-receipt.json']
    checks = parsed['owner-local-native-checks.json']
    qualified = parsed['owner-local-qualification.json']
    require(qualified.get('schema') == 'resonance.canonical-owner-local-qualification/1'
            and qualified.get('status') == 'PASS' and qualified.get('source_commit') == SOURCE
            and qualified.get('source_tree') == TREE and qualified.get('source_manifest_sha256') == core
            and qualified.get('receipt_sha256') == digest(bodies['owner-local-install-receipt.json'])
            and qualified.get('native_checks_sha256') == digest(bodies['owner-local-native-checks.json'])
            and relationship.get('owner_local_setup') == qualified
            and qualified.get('transferred_files_unchanged') is True
            and qualified.get('process_cleanup') == 'CONFIRMED'
            and qualified.get('native_extension_checks') == qualified.get('local_audio_inventory') == 'PASS'
            and positive(qualified.get('local_only_native_file_count'))
            and qualified.get('interactive_consent_UI') == qualified.get('native_gui') == qualified.get('audio_generation') == 'NOT_RUN',
            'The separate actual owner-local route is not bound to this exact CORE.')
    require(owner.get('source_commit') == SOURCE and owner.get('source_tree') == TREE
            and all(owner.get(key) == 'PASS' for key in ('status', 'installation', 'audio'))
            and owner.get('source_manifest_sha256') == core
            and owner.get('installed_manifest_sha256') == qualified.get('local_manifest_sha256')
            and checksum(qualified.get('local_manifest_sha256'))
            and owner.get('process_cleanup') == 'CONFIRMED', 'The owner-local installation receipt differs.')
    steps = owner.get('steps')
    require(type(steps) is list and [row.get('name') for row in steps] == list(OWNER_PHASES)
            and all(row.get('status') == 'PASS' and type(row.get('exit_code')) is int and row['exit_code'] == 0 for row in steps)
            and set(qualified.get('actual_phases', {})) == set(OWNER_PHASES),
            'An original owner-local child phase is missing or failed.')
    require(checks.get('schema') == 'resonance.canonical-owner-local-native/1'
            and checks.get('status') == 'PASS' and checks.get('supplemental_payload_transfer') is False
            and checks.get('native_gui') == checks.get('audio_generation') == 'NOT_RUN'
            and checks.get('native_checks', {}).get('status') == 'PASS'
            and checks['native_checks'].get('windows_execution') == 'PASS',
            'The retained owner-local native observation is incomplete.')
    delivery = parsed['delivery-verification.json']
    require(type(delivery.get('schema')) is int and delivery['schema'] == 1
            and delivery.get('source_commit') == SOURCE and delivery.get('source_tree') == TREE
            and delivery.get('manifest_sha256') == core and delivery.get('manifest_bytes') == len(manifest_raw)
            and delivery.get('manifest_payload_files') == len(manifest['files'])
            and set(delivery.get('archives', {})) == {'application', 'sources'},
            'Both complete delivery archives must bind the same immutable CORE M.')
    for key, name in (('application', APP), ('sources', SOURCES)):
        row = delivery['archives'][key]
        require(row.get('path') == name and row.get('sha256') == observed[name]['sha256']
                and row.get('bytes') == observed[name]['bytes'], 'The archived delivery ZIP identity differs.')
    return manifest, parsed


def verify_zip_union(containers, bodies, parsed, publisher):
    checked = publisher.verify_archives(containers / APP, containers / SOURCES,
                                        bodies['bundle-manifest.json'], SOURCE)
    for name, row in checked.items():
        expected = parsed['delivery-verification.json']['archives'][name]
        require(all(row[key] == expected[key] for key in ('sha256', 'bytes', 'entries', 'payload_bytes')),
                'The existing complete two-ZIP inverse differs from the original delivery receipt.')
    return {name: {key: value for key, value in row.items() if not key.startswith('_')}
            for name, row in checked.items()}


def retain_firstparty(containers, handoff, bodies, manifest, parsed, publisher, wheel_source, source_root):
    names = [name for name in manifest['files'] if name.startswith('wheelhouse/universal_research_library-')
             and name.endswith('.whl')]
    require(names == ['wheelhouse/' + WHEEL], 'Exactly the current first-party wheel must be retained.')
    selected = {'wheelhouse/' + WHEEL: (WHEEL, 64 * CHUNK),
                'application-source.json': ('application-source.json', CHUNK)}
    handoff.mkdir(mode=0o700)
    with publisher._file(containers / APP) as source, zipfile.ZipFile(source) as archive:
        for relative, (destination, maximum) in selected.items():
            value, total = hashlib.sha256(), 0
            with archive.open(publisher.PREFIX + relative) as incoming, (handoff / destination).open('xb') as outgoing:
                while block := incoming.read(CHUNK):
                    total += len(block)
                    require(total <= maximum, 'A selected first-party handoff member is oversized.')
                    outgoing.write(block)
                    value.update(block)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            require(value.hexdigest() == manifest['files'][relative], 'A copied first-party member differs from CORE M.')
    proof = wheel_source.verify_application_wheel(handoff / WHEEL, source_root, SOURCE)
    require(proof == decode((handoff / 'application-source.json').read_bytes())
            and proof == parsed['core-relationship.json']['application_wheel']
            and proof['source_tree'] == TREE and proof['payload_files'] == 561
            and proof['required_runtime_files'] == 489
            and proof['wheel_sha256'] == manifest['files']['wheelhouse/' + WHEEL]
            and parsed['owner-local-install-receipt.json'].get('wheel_sha256') == proof['wheel_sha256'],
            'The transferred, actually installed and source-verified first-party wheel differs.')
    publisher._write_verified_bytes(handoff / 'bundle-manifest.json', bodies['bundle-manifest.json'], lambda: False)
    return proof


def execute(work, source_root):
    # No credentials are read and no request is possible until actual output pins exist.
    selected = profile()
    require(sys.platform == 'linux' and sys.version_info[:2] == (3, 11)
            and sys.flags.isolated and sys.dont_write_bytecode,
            'Use isolated Linux CPython 3.11 for the read-only receiver.')
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Use the selected public repository job.')
    parent = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    name = 'resonance-current-core-' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    require(work.is_absolute() and work.parent.resolve(strict=True) == parent and work.name == name and not work.exists(),
            'Use one new owned runner-temporary directory.')
    work.mkdir(mode=0o700)
    evidence, containers = work / 'evidence', work / 'containers'
    evidence.mkdir(mode=0o700)
    containers.mkdir(mode=0o700)
    api = evidence / 'api'
    api.mkdir(mode=0o700)
    transport, offline = reused_sources()
    report = {'schema': 'resonance.canonical-core-receiver/1', 'status': 'FAIL',
        'source_commit': SOURCE, 'source_tree': TREE, 'product_tree': PRODUCT_TREE,
        'producer_run_id': PRODUCER_RUN, 'core_manifest_sha256': selected['core_manifest_sha256'],
        'artifact': selected['artifact'], 'receiver_control_commit': os.environ.get('GITHUB_SHA'),
        'reused_source_blobs': REUSED, 'installer_execution': 'NOT_RUN', 'application_execution': 'NOT_RUN',
        'complete_core_installation_here': 'NOT_RUN', 'private_join': 'NOT_ADMITTED',
        'current_nvda': 'SEPARATE_REQUIRED_GATE', 'whole_product_readiness': 'NOT_ESTABLISHED_BY_THIS_RECEIVER'}
    client, exit_code, started = None, 2, time.monotonic()
    def timeout(_signal, _frame):
        raise TimeoutError('The complete read-only receiver deadline expired.')
    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(TOTAL_SECONDS)
    try:
        report['phase'] = 'trusted-current-verifiers'
        publisher, wheel_source = trusted_product(source_root, selected, offline)
        token = os.environ.pop('RES02_RECEIVER_TOKEN', '')
        client = transport.RecordedGitHub(token, api)
        report['phase'] = 'actual-current-api-admission'
        report['current_execution_gates'] = admit_api(client, selected, offline)
        report['phase'] = 'exact-original-download'
        require(shutil.disk_usage(work).free >= 2 * selected['artifact']['bytes'] + 256 * CHUNK,
                'There is insufficient room for the original artifact and its two ZIP containers.')
        original = work / 'canonical-core-artifact.zip'
        report['download'] = client.download('/repos/' + REPOSITORY + '/actions/artifacts/'
            + str(selected['artifact']['id']) + '/zip', original, selected['artifact'])
        report['phase'] = 'complete-member-and-receipt-admission'
        observed, bodies = read_artifact(original, containers, selected, offline)
        manifest, parsed = verify_receipts(observed, bodies, selected, publisher)
        report['phase'] = 'original-complete-two-archive-verifier'
        report['archives'] = verify_zip_union(containers, bodies, parsed, publisher)
        report['phase'] = 'exact-first-party-handoff'
        handoff = work / 'firstparty'
        report['application_wheel'] = retain_firstparty(containers, handoff, bodies, manifest, parsed,
                                                       publisher, wheel_source, source_root)
        handoff_rows = {path.name: {'bytes': path.stat().st_size, 'sha256': transport.file_sha(path)}
                        for path in handoff.iterdir()}
        expected_handoff = {WHEEL: manifest['files']['wheelhouse/' + WHEEL],
                            'application-source.json': manifest['files']['application-source.json'],
                            'bundle-manifest.json': selected['core_manifest_sha256']}
        require(set(handoff_rows) == set(expected_handoff)
                and all(handoff_rows[name]['sha256'] == value for name, value in expected_handoff.items()),
                'The exact first-party handoff changed after source verification.')
        # A second exact outer read covers any change while containers were checked.
        with offline.held_file(original, MAX_ARCHIVE) as (stream, size):
            require(size == selected['artifact']['bytes']
                    and hashlib.file_digest(stream, 'sha256').hexdigest() == selected['artifact']['sha256'],
                    'The retained original artifact changed during receiver verification.')
        trusted_product(source_root, selected, offline)
        report.update(status='EXACT_CURRENT_CORE_TRANSFER_VERIFIED', phase='complete',
                      members=observed, verified_core_payload_files=len(manifest['files']),
                      handoff_members=handoff_rows,
                      actual_standard_lifecycle='BOUND_TO_SUCCESSFUL_ORIGINAL_PRODUCER',
                      owner_local_route='BOUND_TO_SUCCESSFUL_ORIGINAL_PRODUCER')
        exit_code = 0
        return 0
    except BaseException as error:
        report['error_type'] = type(error).__name__
        if type(error) in (ValueError, TimeoutError):
            report['error'] = str(error)[:1000]
        exit_code = 124 if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) else 2
        return exit_code
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        report['process_exit'] = exit_code
        report['elapsed_seconds'] = round(time.monotonic() - started, 3)
        report['api_snapshots'] = [] if client is None else client.records
        if exit_code == 0:
            transport.save_json(work / 'firstparty/receiver.json', report)
        transport.save_json(evidence / 'receiver.json', report)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--work', type=Path)
    parser.add_argument('--source-root', type=Path)
    args = parser.parse_args(argv)
    if not args.execute:
        selected = profile(require_artifact=False)
        print(json.dumps({'status': 'PLAN_ONLY_NO_NETWORK', 'source_commit': SOURCE,
            'producer_run_id': PRODUCER_RUN, 'artifact': selected['artifact'],
            'core_manifest_sha256': selected['core_manifest_sha256'], 'expected_members': sorted(MEMBERS),
            'application_execution': 'NOT_RUN'}, indent=2, sort_keys=True))
        return 0
    require(args.work is not None and args.source_root is not None, 'Explicit owned work and exact product checkout are required.')
    return execute(args.work, args.source_root.resolve(strict=True))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'REFUSED', 'error_type': type(error).__name__,
                          'error': str(error)[:1000]}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)

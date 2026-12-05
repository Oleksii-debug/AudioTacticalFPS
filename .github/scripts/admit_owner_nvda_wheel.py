"""Admit one successful owner producer's unchanged tested wheel for fresh NVDA.

No inference, application rebuilding, owner installation or archive execution.
Producer identities stay unbound until the actual final owner run is selected.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import runpy
import stat
import urllib.request
import zipfile


PROFILE = {
    'repository': 'Oleksii-debug/AudioTacticalFPS',
    'source_commit': '16f7bcbb512a7355bf555a53433530ca0d19dba3',
    'source_tree': 'e07b4bf9e51577846a6aacd0aefaed67bc30b415',
    'run_id': 47469752589, 'run_attempt': 1, 'workflow_id': 438995974, 'job_id': 145515197798,
    'workflow_path': '.github/workflows/resonance-owner-install.yml',
    'branch': 'resonance/owner-canonical-convergence-20261204',
    'job_key': 'owner-install',
    'job_name': 'Windows x64 / real owner setup and transferred base',
}
WHEEL = 'tested-application-wheel/universal_research_library-0.2.0.dev3-py3-none-any.whl'
MIB = 1024 * 1024
SELECTED = {
    WHEEL: 64 * MIB,
    'source-wheel-proof.json': MIB,
    'tested-application-wheel.json': MIB,
    'application-source.json': MIB,
    'assembly.json': MIB,
    'transfer-base-manifest.json': 8 * MIB,
    'installed-bundle-manifest.json': 8 * MIB,
    'local-install-receipt.json': 8 * MIB,
    'focused-source-cohort.json': 8 * MIB,
    'focused-installed-cohort.json': 8 * MIB,
    'actual-owner-cmd/receipt.json': MIB,
}
REFERENCES = {
    'wheel': WHEEL,
    'source_wheel_proof': 'source-wheel-proof.json',
    'application_source': 'application-source.json',
    'base_manifest': 'transfer-base-manifest.json',
    'installed_manifest': 'installed-bundle-manifest.json',
    'assembly_receipt': 'assembly.json',
    'local_install_receipt': 'local-install-receipt.json',
    'focused_source_receipt': 'focused-source-cohort.json',
    'focused_installed_receipt': 'focused-installed-cohort.json',
    'owner_command_receipt': 'actual-owner-cmd/receipt.json',
}


def require(value, message):
    if not value:
        raise ValueError(message)


def decoded(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON key.')
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError('Non-finite JSON number.')

    result = json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    require(type(result) is dict, 'An object receipt is required.')
    return result


def binding(profile=None):
    selected = dict(PROFILE if profile is None else profile)
    for key in ('source_commit', 'source_tree'):
        require(type(selected.get(key)) is str
                and re.fullmatch('[0-9a-f]{40}', selected[key]), 'Producer source is unbound.')
    for key in ('run_id', 'run_attempt', 'workflow_id', 'job_id'):
        require(type(selected.get(key)) is int and selected[key] > 0, 'Producer run/job is unbound.')
    for key in ('repository', 'workflow_path', 'branch', 'job_key', 'job_name'):
        require(selected.get(key) == PROFILE[key], 'Unexpected owner producer route.')
    return selected


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read(path, limit):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400,
            'An independent regular input is required.')
    require(0 < before.st_size <= limit, 'Input exceeds its finite byte limit.')
    with path.open('rb', buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Input changed before read.')
        raw = stream.read(limit + 1)
        require(len(raw) == before.st_size, 'Input size changed.')
        stream.seek(0)
        require(stream.read(limit + 1) == raw, 'Input bytes changed during read.')
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Held input changed.')
        require(stamp(path.lstat()) == stamp(before), 'Named input changed.')
    return raw


def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def write_raw(path, raw):
    with Path(path).open('xb', buffering=0) as stream:
        require(stream.write(raw) == len(raw), 'Incomplete receipt write.')
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path, max(len(raw), 1)) == raw, 'Receipt readback differs.')


def write_new(path, value):
    write_raw(path, (json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8'))


def admit_run(run, jobs, selected):
    p = binding(selected)
    require(type(run.get('id')) is int and run['id'] == p['run_id']
            and run.get('workflow_id') == p['workflow_id']
            and run.get('head_sha') == p['source_commit']
            and run.get('head_branch') == p['branch']
            and run.get('path') == p['workflow_path']
            and run.get('event') == 'push'
            and type(run.get('run_attempt')) is int and run['run_attempt'] == p['run_attempt']
            and run.get('status') == 'completed' and run.get('conclusion') == 'success',
            'The exact owner producer run has not succeeded.')
    require(jobs.get('total_count') == 1 and type(jobs.get('jobs')) is list
            and len(jobs['jobs']) == 1, 'The exact single owner job is required.')
    job = jobs['jobs'][0]
    require(type(job.get('id')) is int and job['id'] == p['job_id']
            and job.get('run_id') == p['run_id'] and job.get('head_sha') == p['source_commit']
            and job.get('name') == p['job_name']
            and job.get('status') == 'completed' and job.get('conclusion') == 'success',
            'The final exact owner job has not succeeded.')
    require(type(job.get('steps')) is list and bool(job['steps'])
            and type(job.get('runner_id')) is int and job['runner_id'] > 0,
            'The owner job lacks actual runner execution.')
    return {'run_id': p['run_id'], 'run_attempt': p['run_attempt'],
            'workflow_id': p['workflow_id'], 'job_id': p['job_id'],
            'job_name': p['job_name'], 'status': 'SUCCESS'}


def admit_artifact(listing, selected):
    p = binding(selected)
    require(type(listing.get('total_count')) is int and 0 < listing['total_count'] <= 100
            and type(listing.get('artifacts')) is list
            and len(listing['artifacts']) == listing['total_count'], 'Incomplete artifact listing.')
    name = 'Resonance-owner-install-evidence-' + p['source_commit']
    matches = [row for row in listing['artifacts'] if row.get('name') == name]
    require(len(matches) == 1, 'One exact original owner evidence artifact is required.')
    row = matches[0]
    require(type(row.get('id')) is int and row['id'] > 0 and row.get('expired') is False
            and type(row.get('size_in_bytes')) is int and 0 < row['size_in_bytes'] <= 512 * MIB
            and type(row.get('digest')) is str and re.fullmatch('sha256:[0-9a-f]{64}', row['digest'])
            and row.get('workflow_run', {}).get('id') == p['run_id']
            and row['workflow_run'].get('head_sha') == p['source_commit'],
            'The original owner artifact identity is invalid.')
    return {key: row[key] for key in ('id', 'name', 'size_in_bytes', 'digest')}


def api_admission(output):
    p = binding()  # Unknown identities fail before token access or networking.
    require(os.environ.get('GITHUB_REPOSITORY') == p['repository'], 'Unexpected repository.')
    token = os.environ['ACTIONS_READ_TOKEN']
    require(bool(token), 'A read-only Actions token is required.')

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    client = urllib.request.build_opener(NoRedirect())
    def get(relative):
        request = urllib.request.Request('https://api.github.com/repos/' + p['repository'] + relative,
            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                     'X-GitHub-Api-Version': '2022-11-28'})
        with client.open(request, timeout=30) as response:
            require(response.status == 200, 'Actions metadata was not returned.')
            raw = response.read(2 * MIB + 1)
        require(len(raw) <= 2 * MIB, 'Actions metadata exceeds its bound.')
        return raw, decoded(raw)

    prefix = '/actions/runs/' + str(p['run_id'])
    run_raw, run = get(prefix)
    jobs_raw, jobs = get(prefix + '/attempts/' + str(p['run_attempt']) + '/jobs?per_page=100')
    owner = admit_run(run, jobs, p)
    artifact_raw, listing = get(prefix + '/artifacts?per_page=100')
    artifact = admit_artifact(listing, p)
    originals = {}
    for name, raw in [('owner-producer-run.json', run_raw), ('owner-producer-attempt-jobs.json', jobs_raw),
                      ('owner-producer-artifacts.json', artifact_raw)]:
        write_raw(output.parent / name, raw)
        originals[name] = identity(raw)
    record = {'schema': 1, 'status': 'EXACT_SUCCESSFUL_OWNER_PRODUCER', 'binding': p,
              'owner_job': owner, 'artifact': artifact,
              'original_api_metadata': originals}
    write_new(output, record)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
        stream.write('artifact_id=' + str(artifact['id']) + '\n')
    return record


def extract_inputs(download, destination, admission, selected=None):
    p = binding(selected)
    require(admission.get('status') == 'EXACT_SUCCESSFUL_OWNER_PRODUCER'
            and admission.get('binding') == p, 'Artifact admission is not for this producer.')
    require(admission.get('owner_job') == {
        'run_id': p['run_id'], 'run_attempt': p['run_attempt'], 'workflow_id': p['workflow_id'],
        'job_id': p['job_id'], 'job_name': p['job_name'], 'status': 'SUCCESS'},
        'Exact successful owner job admission is absent.')
    artifact = admission['artifact']
    require(artifact.get('name') == 'Resonance-owner-install-evidence-' + p['source_commit']
            and type(artifact.get('id')) is int and artifact['id'] > 0
            and type(artifact.get('size_in_bytes')) is int and artifact['size_in_bytes'] > 0
            and type(artifact.get('digest')) is str and re.fullmatch('sha256:[0-9a-f]{64}', artifact['digest']),
            'Saved original owner artifact identity differs.')
    entries = list(download.iterdir())
    require(len(entries) == 1, 'One original downloaded artifact file is required.')
    incoming = entries[0]
    before = incoming.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400, 'Invalid artifact file.')
    require(before.st_size == artifact['size_in_bytes'] <= 512 * MIB, 'Artifact byte count differs.')
    require(not destination.exists(), 'A new owned evidence directory is required.')
    retained = {}
    with incoming.open('rb', buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Artifact identity changed.')
        checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        require('sha256:' + checksum == artifact['digest'], 'Artifact digest differs before ZIP parsing.')
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_SIZE] <= 32 * MIB
                and end[zipfile._ECD_ENTRIES_TOTAL] <= 50000
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == end[zipfile._ECD_ENTRIES_TOTAL]
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0
                and 0 <= end[zipfile._ECD_OFFSET] <= end[zipfile._ECD_OFFSET] + end[zipfile._ECD_SIZE] <= before.st_size,
                'ZIP central directory exceeds the existing finite contract.')
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == end[zipfile._ECD_ENTRIES_TOTAL]
                    and sum(info.file_size for info in infos) <= 2 * 1024 * MIB,
                    'ZIP entry count or total unpacked size exceeds its bound.')
            chosen = {}
            for info in infos:
                require(len(info.filename) <= 1024, 'ZIP member name exceeds its bound.')
                if info.filename not in SELECTED:
                    continue
                require(info.filename not in chosen and info.orig_filename == info.filename
                        and not info.is_dir() and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                        and not info.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 < info.file_size <= SELECTED[info.filename], 'Invalid selected ZIP member.')
                chosen[info.filename] = info
            require(set(chosen) == set(SELECTED), 'Every literal owner proof input is required once.')
            destination.mkdir()
            for relative, limit in SELECTED.items():
                path = destination / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                count, digest = 0, hashlib.sha256()
                with archive.open(chosen[relative]) as source, path.open('xb', buffering=0) as output:
                    while block := source.read(MIB):
                        count += len(block)
                        require(count <= limit and count <= chosen[relative].file_size, 'ZIP member grew.')
                        require(output.write(block) == len(block), 'Incomplete selected member write.')
                        digest.update(block)
                    output.flush()
                    os.fsync(output.fileno())
                require(count == chosen[relative].file_size, 'Selected member byte count differs.')
                retained[relative] = identity(read(path, limit))
                require(retained[relative] == {'bytes': count, 'sha256': digest.hexdigest()}, 'Selected bytes changed.')
        stream.seek(0)
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == checksum
                and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(incoming.lstat()) == stamp(before), 'Original artifact changed during extraction.')
    for relative, expected in retained.items():
        require(identity(read(destination / relative, SELECTED[relative])) == expected,
                'Earlier retained input changed during later copy/flush.')
    return {'schema': 1, 'status': 'OWNER_WHEEL_INPUTS_RETAINED', 'binding': p, 'artifact': artifact,
            'selected_inputs': retained, 'archive_entries': len(infos),
            'archive_declared_unpacked_bytes': sum(info.file_size for info in infos),
            'application_execution': 'NOT_RUN', 'execution_profile': 'fresh_venv_exact_tested_owner_wheel',
            'owner_installed_I_execution': 'NOT_RUN'}


def admit_owner_inputs(incoming, expected_proof, selected=None):
    p = binding(selected)
    raw = {name: read(incoming / name, limit) for name, limit in SELECTED.items()}
    rows = {name: decoded(data) for name, data in raw.items() if name != WHEEL}
    tested = rows['tested-application-wheel.json']
    require(tested.get('schema') == 'resonance.owner-tested-wheel/1' and tested.get('status') == 'PASS'
            and tested.get('source_commit') == p['source_commit'] and tested.get('source_tree') == p['source_tree']
            and type(tested.get('source_run_id')) is int and tested['source_run_id'] == p['run_id']
            and type(tested.get('source_run_attempt')) is int and tested['source_run_attempt'] == p['run_attempt']
            and tested.get('source_job') == p['job_key'] and tested.get('source_job_name') == p['job_name']
            and tested.get('source_workflow') == p['workflow_path']
            and tested.get('scope') == 'ORIGINAL_WHEEL_FROM_UNCHANGED_TRANSFER_B_AND_ACTUAL_OWNER_INSTALLED_I'
            and tested.get('consumer_admission') == 'REQUIRES_FINAL_SUCCESS_OF_THIS_EXACT_OWNER_RUN_AND_JOB'
            and tested.get('wheel_rebuilt_for_retention') is False
            and tested.get('transferred_supplemental_runtime') is False and tested.get('transferred_ffmpeg') is False
            and tested.get('payload_files') == 561 and tested.get('required_runtime_files') == 489,
            'Tested wheel receipt belongs to a different owner job.')
    for key, name in REFERENCES.items():
        require(tested.get(key) == {'relative_path': name, **identity(raw[name])}, 'Retained input hash differs: ' + key)
    proof = expected_proof
    require(proof.get('source_commit') == p['source_commit'] and proof.get('source_tree') == p['source_tree']
            and proof.get('payload_files') == 561 and proof.get('required_runtime_files') == 489
            and proof.get('wheel_sha256') == identity(raw[WHEEL])['sha256'], 'Wheel is not the exact current561/489 source payload.')
    require(rows['source-wheel-proof.json'] == dict(status='PASS', **proof)
            and rows['application-source.json'] == proof, 'Original source-wheel proof differs.')
    base, installed = rows['transfer-base-manifest.json'], rows['installed-bundle-manifest.json']
    bsha, isha = (identity(raw[name])['sha256'] for name in ('transfer-base-manifest.json', 'installed-bundle-manifest.json'))
    require(tested.get('base_manifest_sha256') == bsha and tested.get('installed_manifest_sha256') == isha,
            'Original B/I manifest identity differs.')
    for manifest in (base, installed):
        require(type(manifest.get('schema')) is int and manifest['schema'] == 1
                and manifest.get('source_commit') == p['source_commit'] and manifest.get('source_tree') == p['source_tree']
                and all(manifest.get(key) is True for key in ('bundled_python', 'bundled_model', 'bundled_ocr', 'bundled_launcher'))
                and not manifest.get('bundled_audio_runtime', False), 'Invalid exact owner manifest.')
    require(base.get('bundled_native_runtime', False) is False and installed.get('bundled_native_runtime') is True,
            'B/I native supplement roles differ.')
    require(not any(name.startswith(('native-runtime/', 'audio-runtime/')) for name in base['files']), 'Transfer base contains a local supplement.')
    added = set(installed['files']) - set(base['files'])
    require(added and all(name.startswith('native-runtime/') for name in added)
            and all(installed['files'].get(name) == digest for name, digest in base['files'].items())
            and installed == dict(base, bundled_native_runtime=True, files=installed['files']),
            'Installed I changes the original transfer base beyond its declared native supplement.')
    require(base['files'].get('wheelhouse/' + Path(WHEEL).name) == proof['wheel_sha256']
            and base['files'].get('application-source.json') == identity(raw['application-source.json'])['sha256'],
            'Retained wheel/source proof is not sealed in B and I.')
    assembly, local = rows['assembly.json'], rows['local-install-receipt.json']
    require(assembly.get('schema') == 1 and assembly.get('status') == 'ASSEMBLED_NOT_QUALIFIED'
            and assembly.get('source_commit') == p['source_commit'] and assembly.get('manifest_sha256') == bsha
            and assembly.get('installation_route') == 'owner-local' and assembly.get('setup_entrypoint') == 'SetupOnThisPC.cmd'
            and assembly.get('local_native_runtime') == assembly.get('local_audio_runtime') == 'NOT_TRANSFERRED',
            'Original owner assembly receipt differs.')
    require(local.get('schema') == 1 and local.get('status') == local.get('installation') == local.get('audio') == 'PASS'
            and local.get('process_cleanup') == 'CONFIRMED' and 'error' not in local
            and local.get('source_commit') == p['source_commit'] and local.get('source_tree') == p['source_tree']
            and local.get('source_manifest_sha256') == bsha and local.get('installed_manifest_sha256') == isha
            and local.get('wheel_sha256') == proof['wheel_sha256'] and local.get('source_bundle') == assembly.get('bundle'),
            'Actual owner installation receipt differs.')
    bundle = PureWindowsPath(local['bundle'])
    require(bundle.is_absolute() and '..' not in bundle.parts
            and PureWindowsPath(local['installed_python']) == bundle / '.venv/Scripts/python.exe',
            'Owner installed interpreter identity differs.')
    steps = local['steps']
    require(type(steps) is list and [row['name'] for row in steps] == [
        'helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare', 'native-attach', 'offline-install', 'local-audio']
        and all(row.get('status') == 'PASS' and type(row.get('exit_code')) is int and row['exit_code'] == 0 for row in steps),
        'Every actual owner setup stage must have passed.')
    cohorts = [rows['focused-source-cohort.json'], rows['focused-installed-cohort.json']]
    owners = []
    for mode, cohort in zip(('source', 'installed'), cohorts):
        require(cohort.get('status') == 'PASS' and cohort.get('mode') == mode
                and cohort.get('producer_commit') == p['source_commit'] and cohort.get('producer_tree') == p['source_tree']
                and cohort.get('collected') == 3408 and cohort.get('passed') == 3402 and cohort.get('skipped') == 6
                and cohort.get('unchanged_production_files') == 566 and len(cohort['records']) == 69
                and all(row['status'] == 'PASS' for row in cohort['records']) and not cohort.get('errors'),
                'Exact source/installed whole focused cohort did not pass.')
        owner = cohort['owner_before'];owners.append(owner)
        require(owner == cohort['owner_after'] and owner.get('scope') == 'ORIGINAL_TRANSFER_B_TO_ACTUAL_OWNER_INSTALLED_I'
                and owner.get('source_commit') == p['source_commit'] and owner.get('source_tree') == p['source_tree']
                and owner.get('base_manifest') == identity(raw['transfer-base-manifest.json'])
                and owner.get('installed_manifest') == identity(raw['installed-bundle-manifest.json'])
                and owner.get('assembly_receipt_sha256') == identity(raw['assembly.json'])['sha256']
                and owner.get('setup_receipt_sha256') == identity(raw['local-install-receipt.json'])['sha256']
                and owner.get('application_wheel') == {'path': 'wheelhouse/' + Path(WHEEL).name, 'sha256': proof['wheel_sha256']}
                and owner.get('bundle') == local['bundle'], 'Focused B/I evidence identity differs.')
    require(owners[0] == owners[1] and cohorts[0]['module_blobs'] == cohorts[1]['module_blobs']
            and cohorts[1].get('exact_source_installed_case_identity') is True
            and cohorts[1].get('installed_package_and_original_complete_seal') == 'UNCHANGED'
            and cohorts[1]['installed_identity']['declared_python_files'] == 489,
            'Installed owner cohort has no exact source parity and unchanged seal.')
    source_cases = [case for row in cohorts[0]['records'] for case in row['cases']]
    installed_cases = [case for row in cohorts[1]['records'] for case in row['cases']]
    left = {row['nodeid']: row for row in source_cases}
    right = {row['nodeid']: row for row in installed_cases}
    require(len(left) == len(right) == len(source_cases) == len(installed_cases) == 3408
            and left == right and sum(row['outcome'] == 'PASSED' for row in source_cases) == 3402
            and sum(row['outcome'] == 'SKIPPED' for row in source_cases) == 6,
            'Retained source and installed case identities/outcomes differ.')
    command = rows['actual-owner-cmd/receipt.json']
    require(command.get('schema') == 'resonance.owner-command/1' and command.get('status') == 'PASS'
            and command.get('source_commit') == p['source_commit'] and command.get('source_tree') == p['source_tree']
            and command.get('entrypoint') == 'SetupOnThisPC.cmd' and command.get('process_type') == 'JobProcess'
            and type(command.get('exit_code')) is int and command['exit_code'] == 0
            and command.get('process_cleanup') == 'CONFIRMED' and command.get('transfer_base_unchanged') is True
            and command.get('base_manifest_sha256') == bsha and command.get('installed_manifest_sha256') == isha
            and command.get('local_install_receipt_sha256') == identity(raw['local-install-receipt.json'])['sha256']
            and command.get('errors') == [], 'Original owner command did not pass for these exact B/I bytes.')
    for name, data in raw.items():
        require(read(incoming / name, SELECTED[name]) == data, 'Owner input changed after provenance admission.')
    return {'schema': 1, 'status': 'EXACT_OWNER_TESTED_WHEEL_ADMITTED', 'binding': p,
            'application_wheel': proof, 'base_manifest_sha256': bsha, 'installed_manifest_sha256': isha,
            'retained_inputs': {name: identity(data) for name, data in raw.items()},
            'owner_job_evidence': 'ORIGINAL_B_TO_ACTUAL_I_RECEIPTS',
            'execution_profile': 'fresh_venv_exact_tested_owner_wheel', 'owner_installed_I_execution': 'NOT_RUN',
            'application_rebuild': 'NOT_RUN', 'native_nvda': 'NOT_RUN', 'manual_nvda': 'NOT_RUN'}


def verify_owner_wheel(incoming, project):
    p = binding()
    verifier = runpy.run_path(str(project / 'packaging/source_wheel.py'))
    proof = verifier['verify_application_wheel'](incoming / WHEEL, project.parent, p['source_commit'])
    return admit_owner_inputs(incoming, proof, p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('api', 'extract'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--admission', type=Path)
    parser.add_argument('--download', type=Path)
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    if args.operation == 'api':
        result = api_admission(args.output)
    else:
        binding()
        require(args.admission and args.download and args.destination, 'Extraction paths are required.')
        result = extract_inputs(args.download, args.destination, decoded(read(args.admission, 2 * MIB)))
        write_new(args.output, result)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

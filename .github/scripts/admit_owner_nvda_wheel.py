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
import subprocess
import urllib.request
import zipfile


PROFILE = {
    'repository': 'Oleksii-debug/AudioTacticalFPS',
    'source_commit': 'UNBOUND_FINAL_PRODUCER_SOURCE',
    'source_tree': 'UNBOUND_FINAL_PRODUCER_TREE',
    'run_id': 0, 'run_attempt': 0, 'workflow_id': 0, 'job_id': 0,
    'workflow_path': '.github/workflows/resonance-owner-install.yml',
    'branch': 'resonance/owner-canonical-convergence-20261204',
    'job_key': 'owner-install',
    'job_name': 'Windows x64 / real owner setup and transferred base',
}
# Filled only from independent collection of the reviewed final producer source.
# Neither an execution receipt nor a successful run may define these expectations.
SOURCE_EXPECTATIONS = None
CONTROLLER_PATH = '.github/scripts/run_canonical_focused_cohort.py'
DRIVER_PATH = 'carr-library/scripts/ci_check.py'
RETAINED_MODULES = tuple(json.loads('["tests/assistant/test_res06_real_studio_production.py","tests/assistant/test_res06_render_stop_contract.py","tests/audio/test_clip_crossfade.py","tests/audio/test_dordiai_native_child.py","tests/audio/test_engine_boundaries.py","tests/audio/test_engine_profiles.py","tests/audio/test_engine_registry_transaction.py","tests/audio/test_engines.py","tests/audio/test_kx47_omnivoice.py","tests/audio/test_local_setup_runtime.py","tests/audio/test_model_manifest.py","tests/audio/test_omnivoice_avx2_admission.py","tests/audio/test_omnivoice_avx2_contract.py","tests/audio/test_omnivoice_avx2_handoff.py","tests/audio/test_omnivoice_avx2_legacy_compatibility.py","tests/audio/test_omnivoice_cpu_runtime.py","tests/audio/test_omnivoice_output_signal.py","tests/audio/test_omnivoice_profile_cancel.py","tests/audio/test_omnivoice_runtime_inventory.py","tests/audio/test_production_integrity.py","tests/audio/test_production.py","tests/audio/test_res01_copy_enrollment.py","tests/audio/test_res01_dialog_manifest_authority.py","tests/audio/test_res01_omnivoice_final_admission.py","tests/audio/test_res02_engine_unavailable_status.py","tests/audio/test_res03_master_playback_preflight.py","tests/audio/test_res03_speech_boundaries.py","tests/audio/test_res04_output_inventory.py","tests/audio/test_res05_encoded_production.py","tests/audio/test_res12_audio_snapshot_reads.py","tests/audio/test_voice_profile_exchange.py","tests/audio/test_voice_profiles.py","tests/packaging/test_installer_launcher_streams.py","tests/packaging/test_prepare_omnivoice_avx2_toolkit.py","tests/reader/test_live_playback_controls.py","tests/reader/test_live_speech.py","tests/reader/test_omnivoice_avx2_lease_routing.py","tests/reader/test_res02_live_source_boundaries.py","tests/reader/test_res02_live_transport.py","tests/reader/test_res02_long_language_route.py","tests/reader/test_res02_native_newlines.py","tests/reader/test_res02_speech_commit_guard.py","tests/reader/test_utterance_boundaries.py","tests/storage/test_voice_profile_backup.py","tests/ui/test_api_connections_locale.py","tests/ui/test_api_connections.py","tests/ui/test_audio_studio.py","tests/ui/test_engine_settings.py","tests/ui/test_managed_voice_profiles.py","tests/ui/test_omnivoice_toolkit_setup.py","tests/ui/test_res13_engine_locale.py","tests/ui/test_res13_engine_projection.py","tests/ui/test_res13_studio_action_locale.py","tests/ui/test_studio_control_language.py","tests/packaging/test_local_model_setup.py","tests/test_transcription_diarization.py","tests/e2e/test_res06_local_llm_wait.py","tests/e2e/test_provider_transport_boundaries.py","tests/assistant/test_res06_prompt_studio_contract.py","tests/assistant/test_local_llm.py","tests/assistant/test_planning_handlers.py","tests/assistant/test_res06_proposal_review_source.py","tests/assistant/test_res06_final_review_admission.py","tests/assistant/test_res06_proposal_authority.py","tests/assistant/test_res09_local_header_budget.py","tests/audio/test_res01_named_openvoice_output_authority.py","tests/ui/test_res12_save_revision.py","tests/audio/test_res04_consolidation_receipt_bounds.py","tests/packaging/test_ci_check_spawn_origins.py"]'))
MANDATORY_CONTRACT_MODULES = (
    'tests/ui/test_media_conversion.py',
    'tests/storage/test_incremental_media_cancellation.py',
    'tests/storage/test_incremental_backup_cli.py',
    'tests/ui/test_incremental_backup_dialog.py',
)
EXACT_SCRIPT_CONTRACT_MODULES = (
    'scripts/qualification/res07/test_product_diarization_probe.py',
    'scripts/qualification/res07/test_product_smoke_matrix.py',
    'scripts/qualification/res07/test_score_observation.py',
)
EXACT_POSIX_SKIPS = json.loads('{"tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-snapshot]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-snapshot]":"POSIX FIFO/symlink race"}')
SUBSETS = {
    'retained_audio': ('SEVEN_MODULES', 'RETAINED_AUDIO_NODE_SHA256'),
    'final_regression': ('FINAL_REGRESSION_MODULES', 'FINAL_REGRESSION_NODE_SHA256'),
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
    source_expectations(selected)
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
    admit_contract_steps(job, p)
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


def nodes_digest(nodes):
    require(len(nodes) == len(set(nodes)), 'Duplicate primary case identity.')
    return hashlib.sha256(json.dumps(sorted(nodes), ensure_ascii=True,
        separators=(',', ':')).encode('ascii')).hexdigest()


def contract_module_path(name):
    return type(name) is str and (
        re.fullmatch(r'tests/(?:[A-Za-z0-9_]+/)*test_[A-Za-z0-9_]+\.py', name) is not None
        or name in EXACT_SCRIPT_CONTRACT_MODULES)


def source_expectations(selected):
    expected = SOURCE_EXPECTATIONS
    require(type(expected) is dict, 'Reviewed source expectations are unbound.')
    require(expected.get('source_commit') == selected['source_commit']
            and expected.get('source_tree') == selected['source_tree'],
            'Source expectations belong to another producer.')
    for key in ('controller_blob', 'driver_blob'):
        require(type(expected.get(key)) is str and re.fullmatch('[0-9a-f]{40}', expected[key]),
                'Source authority blob is unbound.')
    for key in ('collection_sha256', 'nodeids_sha256'):
        require(type(expected.get(key)) is str and re.fullmatch('[0-9a-f]{64}', expected[key]),
                'Independent source collection fingerprint is unbound.')
    for key in ('collected', 'production_files', 'production_python_files',
                'runtime_python_files', 'wheel_payload_files', 'locked_dependencies'):
        require(type(expected.get(key)) is int and expected[key] > 0,
                'Source inventory count is unbound.')
    modules = expected.get('modules')
    require(type(modules) is dict and set(RETAINED_MODULES) <= set(modules),
            'An original whole focused source module is absent.')
    for name, row in modules.items():
        require(type(name) is str and re.fullmatch(r'tests/(?:[A-Za-z0-9_]+/)*test_[A-Za-z0-9_]+\.py', name)
                and type(row) is dict and set(row) == {'blob', 'case_count', 'nodeids_sha256'},
                'A complete source module identity is required.')
        require(type(row['blob']) is str and re.fullmatch('[0-9a-f]{40}', row['blob'])
                and type(row['case_count']) is int and row['case_count'] > 0
                and type(row['nodeids_sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['nodeids_sha256']),
                'Source module expectation is unbound.')
    require(sum(row['case_count'] for row in modules.values()) == expected['collected']
            and expected['collected'] > len(EXACT_POSIX_SKIPS), 'Source collection total differs.')
    subsets = expected.get('subsets')
    require(type(subsets) is dict and set(subsets) == set(SUBSETS), 'Source subset expectations are absent.')
    for row in subsets.values():
        require(type(row) is dict and set(row) == {'modules', 'case_count', 'nodeids_sha256'}
                and type(row['modules']) is list and bool(row['modules'])
                and len(row['modules']) == len(set(row['modules']))
                and set(row['modules']) <= set(modules), 'Invalid source subset inventory.')
        require(type(row['case_count']) is int
                and row['case_count'] == sum(modules[name]['case_count'] for name in row['modules'])
                and type(row['nodeids_sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['nodeids_sha256']),
                'Invalid source subset fingerprint.')
    paired = expected.get('paired_contracts')
    require(type(paired) is dict and set(paired) == {'workflow_blob', 'module_blobs', 'gates'}
            and type(paired['workflow_blob']) is str
            and re.fullmatch('[0-9a-f]{40}', paired['workflow_blob']),
            'Paired owner contract expectations are unbound.')
    contract_modules = paired['module_blobs']
    require(type(contract_modules) is dict and set(MANDATORY_CONTRACT_MODULES) <= set(contract_modules),
            'A mandatory paired whole module is absent.')
    for name, digest in contract_modules.items():
        require(contract_module_path(name)
                and type(digest) is str and re.fullmatch('[0-9a-f]{40}', digest),
                'Paired module source identity is unbound.')
    gates = paired['gates']
    require(type(gates) is dict and set(gates) == {'source', 'installed'},
            'Both owner whole-module contract gates are required.')
    for gate in gates.values():
        require(type(gate) is dict and set(gate) == {'step_name', 'step_sha256', 'command_sha256', 'selectors'}
                and type(gate['step_name']) is str and 0 < len(gate['step_name']) <= 256
                and '\n' not in gate['step_name'] and '\r' not in gate['step_name'],
                'Owner contract step identity is unbound.')
        require(all(type(gate[key]) is str and re.fullmatch('[0-9a-f]{64}', gate[key])
                    for key in ('step_sha256', 'command_sha256')), 'Owner contract digest is unbound.')
        selectors = gate['selectors']
        require(type(selectors) is list and bool(selectors)
                and all(contract_module_path(name)
                        for name in selectors)
                and len(selectors) == len(set(selectors)) and set(contract_modules) <= set(selectors),
                'Paired whole-module selector coverage differs.')
    require(gates['source']['step_name'] != gates['installed']['step_name'],
            'Source and installed contract gates must be separate steps.')
    return expected


def owner_contract_step(workflow, name):
    text = workflow.decode('utf-8')
    header = '      - name: ' + name + '\n'
    require(text.count(header) == 1, 'Required owner workflow step is missing or duplicated.')
    start = text.index(header)
    end = text.find('\n      - ', start + len(header))
    require(end >= 0, 'Required owner contract step boundary is absent.')
    block = text[start:end]
    require(block.count('        run: |\n') == 1
            and not re.search(r'^        (?:if|continue-on-error):', block, re.M),
            'Owner contract step is conditional or permits ignored errors.')
    return block.encode('utf-8')


def owner_contract_command(step, mode):
    require(mode in ('source', 'installed'), 'Unknown owner contract mode.')
    suffix = " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
    lines = [line.strip() for line in step.decode('utf-8').splitlines()
             if 'scripts/ci_check.py ' in line and line.strip().endswith(suffix)]
    require(len(lines) == 1, 'One exact original whole-module invocation is required.')
    command = lines[0]
    prefix = ('python -B scripts/ci_check.py ' if mode == 'source' else
              '& $installed -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 ')
    require(command.startswith(prefix), 'Owner source/installed invocation mode differs.')
    selectors = command[len(prefix):-len(suffix)].split()
    if mode == 'source' and len(selectors) >= 2 and selectors[0] == '--jobs':
        require(selectors[1] in ('1', '2', '3', '4'), 'Invalid source job count.')
        selectors = selectors[2:]
    require(selectors and len(selectors) == len(set(selectors))
            and all(contract_module_path(name)
                    for name in selectors), 'Contract invocation does not select complete whole modules.')
    return selectors, hashlib.sha256(command.encode('utf-8')).hexdigest()


def admit_contract_steps(job, selected):
    gates = source_expectations(selected)['paired_contracts']['gates']
    steps = job.get('steps')
    require(type(steps) is list and all(type(step) is dict for step in steps),
            'Original owner step metadata is absent.')
    for gate in gates.values():
        matches = [step for step in steps if step.get('name') == gate['step_name']]
        require(len(matches) == 1 and matches[0].get('status') == 'completed'
                and matches[0].get('conclusion') == 'success',
                'A required owner contract step was missing, duplicated, skipped or unsuccessful.')


def expectations_digest(expected):
    return hashlib.sha256(json.dumps(expected, ensure_ascii=True, sort_keys=True,
        separators=(',', ':')).encode('ascii')).hexdigest()


def verify_source_expectations(project):
    selected = binding()
    expected = source_expectations(selected)
    root = project.parent
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(root), *args], text=True).strip()
    require(git('rev-parse', 'HEAD') == selected['source_commit']
            and git('rev-parse', 'HEAD^{tree}') == selected['source_tree']
            and not git('status', '--porcelain', '--untracked-files=no'), 'Final source checkout differs.')
    def source_file(relative, wanted=None):
        raw = read(root / relative, 2 * MIB)
        digest = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(digest == git('rev-parse', 'HEAD:' + relative)
                and (wanted is None or digest == wanted), 'Reviewed source bytes differ: ' + relative)
        return raw
    controller_raw = source_file(CONTROLLER_PATH, expected['controller_blob'])
    source_file(DRIVER_PATH, expected['driver_blob'])
    control = {'__name__': '_reviewed_owner_cohort', '__file__': str(root / CONTROLLER_PATH)}
    exec(compile(controller_raw, str(root / CONTROLLER_PATH), 'exec'), control)
    require(control['MODULES'] == {name: row['blob'] for name, row in expected['modules'].items()}
            and control['EXPECTED_COHORT_CASES'] == expected['collected']
            and control['EXPECTED_PRODUCTION_FILES'] == expected['production_files']
            and control['EXPECTED_PRODUCTION_PYTHON_FILES'] == expected['production_python_files']
            and control['EXPECTED_INSTALLED_PYTHON_FILES'] == expected['runtime_python_files']
            and control['EXPECTED_SKIPS'] == EXACT_POSIX_SKIPS, 'Frozen expectations differ from final source controls.')
    require(set(control['KNOWN_COUNTS']) <= set(expected['modules'])
            and all(expected['modules'][name]['case_count'] == count
                    for name, count in control['KNOWN_COUNTS'].items()), 'Known source module count differs.')
    for key, (module_key, digest_key) in SUBSETS.items():
        row = expected['subsets'][key]
        require(row['modules'] == list(control[module_key]) and row['nodeids_sha256'] == control[digest_key],
                'Source-owned subset expectation differs.')
    for name, row in expected['modules'].items():
        source_file('carr-library/' + name, row['blob'])
    lock = source_file('carr-library/packaging/windows-semantic-cp311.lock').decode('utf-8')
    require(len(re.findall(r'^([A-Za-z0-9_.-]+)==([^\s]+)', lock, re.M)) == expected['locked_dependencies'],
            'Final source dependency count differs.')
    paired = expected['paired_contracts']
    workflow = source_file(selected['workflow_path'], paired['workflow_blob'])
    for name, digest in paired['module_blobs'].items():
        source_file('carr-library/' + name, digest)
    for mode, gate in paired['gates'].items():
        step = owner_contract_step(workflow, gate['step_name'])
        require(hashlib.sha256(step).hexdigest() == gate['step_sha256'],
                'Reviewed owner contract step bytes differ.')
        selectors, command_sha256 = owner_contract_command(step, mode)
        require(selectors == gate['selectors'] and command_sha256 == gate['command_sha256'],
                'Reviewed owner contract invocation differs.')
    source_file(selected['workflow_path'], paired['workflow_blob'])
    source_file(CONTROLLER_PATH, expected['controller_blob'])
    require(not git('status', '--porcelain', '--untracked-files=no'), 'Source changed during expectation admission.')
    return expected


def admit_cohort(cohort, mode, selected):
    expected = source_expectations(selected)
    modules = expected['modules']
    require(cohort.get('status') == 'PASS' and cohort.get('mode') == mode
            and cohort.get('producer_commit') == selected['source_commit']
            and cohort.get('producer_tree') == selected['source_tree']
            and cohort.get('collected') == expected['collected']
            and cohort.get('passed') == expected['collected'] - len(EXACT_POSIX_SKIPS)
            and cohort.get('skipped') == len(EXACT_POSIX_SKIPS)
            and cohort.get('unchanged_production_files') == expected['production_files']
            and cohort.get('unchanged_production_python_files') == expected['production_python_files']
            and cohort.get('errors') == []
            and all(type(cohort.get(key)) is int for key in ('collected', 'passed', 'skipped',
                'unchanged_production_files', 'unchanged_production_python_files')),
            'Exact source/installed whole focused cohort did not pass.')
    require(cohort.get('module_blobs') == {name: row['blob'] for name, row in modules.items()},
            'Cohort module map differs from reviewed source.')
    records = cohort.get('records')
    require(type(records) is list and len(records) == len(modules)
            and all(type(row) is dict and type(row.get('module')) is str for row in records)
            and {row['module'] for row in records} == set(modules), 'Whole source module coverage differs.')
    all_cases, by_module = [], {}
    for row in records:
        name = row['module']; wanted = modules[name]
        require(row.get('blob') == wanted['blob'] and row.get('status') == 'PASS'
                and type(row.get('pytest_exit')) is int and row['pytest_exit'] == 0
                and row.get('errors') == [] and row.get('failed') == row.get('case_errors') == 0
                and all(type(row.get(key)) is int for key in ('collected', 'passed', 'skipped', 'failed', 'case_errors')),
                'Whole source module did not pass with its exact blob.')
        cases = row.get('cases')
        require(type(cases) is list and len(cases) == wanted['case_count']
                and all(type(case) is dict and type(case.get('nodeid')) is str
                        and case['nodeid'].startswith(name + '::') for case in cases),
                'Primary source case inventory differs.')
        require(nodes_digest([case['nodeid'] for case in cases]) == wanted['nodeids_sha256'],
                'Primary source case fingerprint differs.')
        skips = {node: reason for node, reason in EXACT_POSIX_SKIPS.items() if node.startswith(name + '::')}
        observed = {}
        for case in cases:
            if case['nodeid'] in skips:
                skip = case.get('skip')
                require(case.get('outcome') == 'SKIPPED' and type(skip) is dict
                        and skip.get('type') == 'pytest.skip' and skip.get('message') == skips[case['nodeid']],
                        'Exact source POSIX skip differs.')
                observed[case['nodeid']] = skips[case['nodeid']]
            else:
                require(case.get('outcome') == 'PASSED' and case.get('skip') is None,
                        'A required source case did not pass.')
        require(observed == skips and row.get('collected') == wanted['case_count']
                and row.get('skipped') == len(skips) and row.get('passed') == wanted['case_count'] - len(skips),
                'Source module outcome totals differ.')
        by_module[name] = cases; all_cases.extend(cases)
    require(len(all_cases) == expected['collected']
            and nodes_digest([case['nodeid'] for case in all_cases]) == expected['nodeids_sha256'],
            'Complete source primary case inventory differs.')
    for key, row in expected['subsets'].items():
        nodes = [case['nodeid'] for name in row['modules'] for case in by_module[name]]
        require(len(nodes) == row['case_count'] and nodes_digest(nodes) == row['nodeids_sha256']
                and cohort.get(key + '_cases') == row['case_count']
                and cohort.get(key + '_node_sha256') == row['nodeids_sha256'],
                'Source-owned subset receipt differs.')
    return {case['nodeid']: case for case in all_cases}


def admit_owner_inputs(incoming, expected_proof, selected=None):
    p = binding(selected)
    expected = source_expectations(p)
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
            and tested.get('payload_files') == expected['wheel_payload_files'] and tested.get('required_runtime_files') == expected['runtime_python_files'],
            'Tested wheel receipt belongs to a different owner job.')
    for key, name in REFERENCES.items():
        require(tested.get(key) == {'relative_path': name, **identity(raw[name])}, 'Retained input hash differs: ' + key)
    proof = expected_proof
    require(proof.get('source_commit') == p['source_commit'] and proof.get('source_tree') == p['source_tree']
            and proof.get('payload_files') == expected['wheel_payload_files'] and proof.get('required_runtime_files') == expected['runtime_python_files']
            and proof.get('wheel_sha256') == identity(raw[WHEEL])['sha256'], 'Wheel is not the exact reviewed source payload.')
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
        admit_cohort(cohort, mode, p)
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
            and cohorts[1]['installed_identity']['declared_python_files'] == expected['runtime_python_files'],
            'Installed owner cohort has no exact source parity and unchanged seal.')
    source_cases = [case for row in cohorts[0]['records'] for case in row['cases']]
    installed_cases = [case for row in cohorts[1]['records'] for case in row['cases']]
    left = {row['nodeid']: row for row in source_cases}
    right = {row['nodeid']: row for row in installed_cases}
    require(len(left) == len(right) == len(source_cases) == len(installed_cases) == expected['collected']
            and left == right and sum(row['outcome'] == 'PASSED' for row in source_cases) == expected['collected'] - len(EXACT_POSIX_SKIPS)
            and sum(row['outcome'] == 'SKIPPED' for row in source_cases) == len(EXACT_POSIX_SKIPS),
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
            'source_expectations_sha256': expectations_digest(expected),
            'application_wheel': proof, 'base_manifest_sha256': bsha, 'installed_manifest_sha256': isha,
            'retained_inputs': {name: identity(data) for name, data in raw.items()},
            'owner_job_evidence': 'ORIGINAL_B_TO_ACTUAL_I_RECEIPTS',
            'execution_profile': 'fresh_venv_exact_tested_owner_wheel', 'owner_installed_I_execution': 'NOT_RUN',
            'application_rebuild': 'NOT_RUN', 'native_nvda': 'NOT_RUN', 'manual_nvda': 'NOT_RUN'}


def verify_owner_wheel(incoming, project):
    p = binding()
    verify_source_expectations(project)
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

"""A separate authenticated AVX2/FMA counterpart of the exact 3eda experiment.

Only the producer family and its mandatory CPU/OS guard differ. Original public
reference/request/model bytes, eight steps, CFG2, seed19, two slots and 600 seconds
are retained. This source cannot grant application runtime or profile authority.
"""
from __future__ import annotations
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import time
import unittest
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import qualify_res02_omnivoice_cpu_inference as baseline
import res02_omnivoice_avx2 as avx2
from qualify_res02_omnivoice_cpu_inference import (
    producer, models, reader, affinity, require, retain, error_record, checked_json, file_row,
    source_tuple, held_files, verify_layout, inspect_file, require_runtime)
for module in (baseline, avx2, producer, models, reader):
    require(Path(module.__file__).resolve().parent == HERE, 'Use only exact source-local qualification helpers.')

REPOSITORY = baseline.REPOSITORY
PRODUCER_RUN = 47221659574
PRODUCER_JOB = 144665532015
PRODUCER_ATTEMPT = 1
PRODUCER_HEAD = 'f72400e646a550d70cf5d77b1170c7ea9c559337'
PRODUCER_TREE = '620630823f6a7b83f763b9d5239fbddbb8144dc4'
PRODUCER_BRANCH = 'verification/res02-omnivoice-avx2-source-20261203'
PRODUCER_WORKFLOW = '.github/workflows/res02-omnivoice-avx2-source.yml'
PRODUCER_WORKFLOW_BLOB = '5a063d4737d9c96df5b618d379f2bc6ba5172ffe'
ARTIFACT_NAME = 'res02-omnivoice-avx2-observations-' + PRODUCER_HEAD
# Actual f724 successful output observations. The baseline observer identity is
# admitted only from both original build receipts plus actual extracted bytes
# inside this exact authenticated whole ZIP, then printed before any launch.
OBSERVED_ARTIFACT = (15782596861, 5165163,
    '6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691')
OBSERVED_DLL = (2716672,
    '6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65')
CAPABILITY_AUTHORITY = 'TWO_ORIGINAL_RECEIPTS_AND_BYTES_IN_EXACT_AUTHENTICATED_ARTIFACT'
PRODUCER_PRODUCT = baseline.PRODUCER_PRODUCT
CONSUMER = baseline.CONSUMER
PREFIX = baseline.PREFIX
MAX_ZIP, MAX_JSON, MAX_DLL = baseline.MAX_ZIP, baseline.MAX_JSON, baseline.MAX_DLL
MAX_PCM = baseline.MAX_PCM
TEXT = baseline.TEXT
SELECTED = ('qualification.json', 'build-a-receipt.json', 'build-b-receipt.json',
    *(name + '/' + leaf for name in ('build-a', 'build-b') for leaf in (
        'libomnivoice.dll', 'pe-observation.json', 'abi-layout.json', 'native-abi.json',
        'source-derivative.json', 'native-affinity.json', 'backend-original.h',
        'backend-affinity.h', 'backend-affinity.patch', 'repack-original.cpp',
        'repack-derived.cpp', 'ggml-const.patch', 'variant.json', 'compiler-observation.json',
        'compile_commands.json', 'capability.exe', 'capability.c', 'capability-before-build.json',
        'guarded-abi.json', 'guarded-affinity.json')))
CONTRACTS = baseline.CONTRACTS + (
    ('tests/packaging/test_res02_omnivoice_avx2.py', 24),
    ('tests/packaging/test_res02_omnivoice_avx2_inference.py', 16),
)


PRIMARY_CHUNK_BYTES = 6 * 1024
PRIMARY_FRAME_BYTES = 16 * 1024
PRIMARY_SOURCE_BYTES = 16 * 1024**2
PRIMARY_NATIVE_BYTES = 32 * 1024**2


def original_plan(phase):
    if phase == 'source':
        return (
            ('source-contracts.json', MAX_JSON),
            ('historical-resource-broker-contracts-command.json', MAX_JSON),
            ('historical-resource-broker-contracts.stdout.log', baseline.MAX_LOG),
            ('historical-resource-broker-contracts.stderr.log', baseline.MAX_LOG),
        )
    require(phase == 'native', 'Choose the finite source or native original inventory.')
    return (
        ('inference-qualification.json', MAX_JSON),
        ('original-producer-native-observations.json', MAX_JSON),
        ('public-request.json', 16000),
        ('original-public-reference/public_piper_reference_24000.wav', 2 * 1024**2),
        ('omnivoice-cpu-uk.wav', MAX_PCM),
        ('omnivoice-inference-command.json', MAX_JSON),
        ('omnivoice-inference.stdout.log', baseline.MAX_LOG),
        ('omnivoice-inference.stderr.log', baseline.MAX_LOG),
        ('omnivoice-phase.log', MAX_JSON),
        ('omnivoice-phase-observation.json', MAX_JSON),
        *(('avx2-capability-commands/' + str(index).zfill(2) + '-inference-capability-' + site + suffix, maximum)
          for index, site in enumerate(('native-abi', 'native-library-load'))
          for suffix, maximum in (('.json', 65536), ('.stdout.log', avx2.MAX_CAPABILITY_BYTES),
                                  ('.stderr.log', baseline.MAX_LOG))),
    )


def primary_frame(tag, value):
    require(tag in ('BEGIN', 'CHUNK', 'END', 'COMPLETE'), 'Unknown original-evidence frame.')
    line = 'OMNI_ORIGINAL_' + tag + ' ' + json.dumps(
        value, ensure_ascii=True, sort_keys=True, allow_nan=False) + '\n'
    require(len(line.encode('ascii')) <= PRIMARY_FRAME_BYTES, 'Original evidence frame exceeds its bound.')
    written = sys.stdout.write(line)
    if written != len(line):
        raise OSError('The original evidence frame was not completely written.')
    sys.stdout.flush()


def emit_original_file(output, relative, expected, *, phase, maximum):
    # The only callers supply the finite original_plan names. No model/DLL/archive
    # binary is selected. The exact source/native owner has already settled.
    require((relative, maximum) in original_plan(phase), 'Unexpected original evidence file.')
    require(type(expected) is dict and set(expected) == {'bytes', 'sha256'}
            and type(expected['bytes']) is int and 0 <= expected['bytes'] <= maximum
            and type(expected['sha256']) is str and re.fullmatch('[0-9a-f]{64}', expected['sha256']),
            'The original file observation is not bounded.')
    path = output / relative
    count = max(1, (expected['bytes'] + PRIMARY_CHUNK_BYTES - 1) // PRIMARY_CHUNK_BYTES)
    metadata = dict(schema=1, phase=phase, path=relative, **expected, chunks=count)
    # Keep a deny-write/delete reader through all chunks and post-verification.
    # A complete END is printed only after the real retained reader has closed.
    with avx2.held_input(path, expected):
        with producer.closing_primary(avx2.open_reader(path)) as stream:
            raw = stream.read(maximum + 1)
        require(len(raw) == expected['bytes'] and sha256(raw).hexdigest() == expected['sha256'],
                'The original evidence bytes changed before framing.')
        primary_frame('BEGIN', metadata)
        for index in range(count):
            block = raw[index * PRIMARY_CHUNK_BYTES:(index + 1) * PRIMARY_CHUNK_BYTES]
            primary_frame('CHUNK', dict(schema=1, phase=phase, path=relative, index=index,
                chunks=count, bytes=len(block), sha256=sha256(block).hexdigest(),
                base64=base64.b64encode(block).decode('ascii')))
    primary_frame('END', metadata)
    return metadata


def retain_primary_originals(output, *, phase, control_commit, first=None):
    require(type(control_commit) is str and re.fullmatch('[0-9a-f]{40}', control_commit),
            'Primary originals require the exact control commit.')
    plan = original_plan(phase)
    maximum_total = PRIMARY_SOURCE_BYTES if phase == 'source' else PRIMARY_NATIVE_BYTES
    operation_failed, prepared, originals, missing, errors, total = first is not None, [], [], [], [], 0
    # Check the whole finite inventory before emitting any body. Missing native
    # outputs on an original failure remain explicit absences, never fake PCM.
    for relative, maximum in plan:
        path = output / relative
        try:
            if not os.path.lexists(path):
                missing.append(relative)
                if not operation_failed:
                    raise ValueError('Successful qualification lacks original file: ' + relative)
                continue
            observed = file_row(path, maximum)
            total += observed['bytes']
            require(total <= maximum_total, 'The full primary original inventory exceeds its bound.')
            prepared.append((relative, maximum, observed))
        except BaseException as error:
            errors.append(dict(path=relative, error=error_record(error)))
            first = retain(first, error, 'Original evidence preflight also failed: ' + relative)
    for relative, maximum, observed in prepared:
        try:
            originals.append(emit_original_file(
                output, relative, observed, phase=phase, maximum=maximum))
        except BaseException as error:
            errors.append(dict(path=relative, error=error_record(error)))
            first = retain(first, error, 'Original primary retention also failed: ' + relative)
    receipt = dict(schema=1, kind='res02-omnivoice-exact-original-retention',
        phase=phase, source_control=control_commit, source_product=CONSUMER,
        operation_status='FAIL' if operation_failed else 'PASS',
        gate_status='FAIL' if first is not None else 'PASS',
        retention_status='INCOMPLETE' if errors else ('AVAILABLE_FAILURE_ORIGINALS' if missing else 'COMPLETE'),
        expected_files=[relative for relative, _ in plan], originals=originals, missing=missing, errors=errors,
        total_bytes=sum(row['bytes'] for row in originals), maximum_total_bytes=maximum_total,
        artifact_upload='SEPARATE_OPTIONAL_WORKFLOW_OUTCOME',
        native_or_source_acceptance='UNCHANGED; COMPLETE_PRIMARY_REQUIRED_FOR_SUCCESS')
    try:
        primary_frame('COMPLETE', receipt)
    except BaseException as error:
        first = retain(first, error, 'Primary original-retention completion also failed')
    return first


def require_observed_pins():
    for label, row, width in (('artifact', OBSERVED_ARTIFACT, 3),
                              ('DLL', OBSERVED_DLL, 2)):
        require(type(row) is tuple and len(row) == width
                and all(type(value) is int and value > 0 for value in row[:-1])
                and type(row[-1]) is str and re.fullmatch('[0-9a-f]{64}', row[-1]),
                'Actual reviewed ' + label + ' output observations are still required.')
    require(OBSERVED_ARTIFACT[1] <= MAX_ZIP and OBSERVED_DLL[0] <= MAX_DLL,
            'Observed native artifacts exceed their finite bounds.')


def binding(product, control_commit):
    admitted = baseline.binding(product, control_commit)
    for name in ('qualify_res02_omnivoice_avx2_inference.py',
                 'res02_omnivoice_avx2_inference_worker.py',
                 'res02_omnivoice_avx2.py', 'prepare_res02_omnivoice_avx2.py'):
        reader.checked_source(admitted.control, HERE / name)
    avx2.definition()
    return admitted


class ArtifactClient(baseline.ArtifactClient):
    """The unchanged artifact transport plus one exact read-only jobs route."""
    def response(self, path, archive=False):
        expected = '/actions/runs/' + str(PRODUCER_RUN) + '/jobs?per_page=100'
        if path != expected:
            return super().response(path, archive=archive)
        require(archive is False, 'The fixed jobs route is metadata, never a download redirect.')
        self.check()
        url = 'https://api.github.com/repos/' + REPOSITORY + path
        request = urllib.request.Request(url, headers={
            'Authorization': 'Bearer ' + self.token, 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28', 'Accept-Encoding': 'identity'})
        try:
            response = self.opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            raise RuntimeError('The fixed producer jobs request failed with HTTP ' + str(code)) from None
        if (response.status != 200 or response.geturl() != url
                or response.headers.get('Content-Encoding', 'identity') != 'identity'):
            response.close()
            raise ValueError('Require complete unredirected original job metadata.')
        return response


def validate_jobs(value):
    rows = value.get('jobs') if type(value) is dict else None
    require(type(rows) is list and type(value.get('total_count')) is int
            and value['total_count'] == len(rows) == 3,
            'Require all three jobs from the exact successful original attempt.')
    expected = {144665188789: 'Producer contracts / windows-2022',
                144665189394: 'Producer contracts / ubuntu-24.04',
                PRODUCER_JOB: 'Two explicit AVX2 DLLs and guarded native ABI/count witnesses'}
    require(len({row.get('id') for row in rows if type(row) is dict}) == 3,
            'The original job inventory has duplicate identities.')
    for row in rows:
        require(type(row) is dict and type(row.get('id')) is int
                and row['id'] in expected and row.get('name') == expected[row['id']]
                and type(row.get('run_id')) is int and row['run_id'] == PRODUCER_RUN
                and type(row.get('run_attempt')) is int and row['run_attempt'] == 1
                and row.get('head_sha') == PRODUCER_HEAD and row.get('status') == 'completed'
                and row.get('conclusion') == 'success',
                'An original source or guarded-native job lacks its exact successful identity.')
    return value



def validate_run(value):
    require(type(value) is dict and value.get('id') == PRODUCER_RUN
            and type(value.get('run_attempt')) is int and value['run_attempt'] == PRODUCER_ATTEMPT
            and value.get('head_sha') == PRODUCER_HEAD and value.get('head_branch') == PRODUCER_BRANCH
            and value.get('event') == 'push' and value.get('path') == PRODUCER_WORKFLOW
            and value.get('status') == 'completed' and value.get('conclusion') == 'success'
            and value.get('repository', {}).get('full_name') == REPOSITORY
            and value.get('head_repository', {}).get('full_name') == REPOSITORY,
            'The one fixed original producer run has not completed successfully.')
    return value

def validate_artifact(value):
    require(type(value) is dict and type(value.get('id')) is int and value['id'] > 0
            and value.get('name') == ARTIFACT_NAME and value.get('expired') is False
            and type(value.get('size_in_bytes')) is int and 0 < value['size_in_bytes'] <= MAX_ZIP
            and type(value.get('digest')) is str
            and re.fullmatch(r'sha256:[0-9a-f]{64}', value['digest']) is not None,
            'The producer artifact identity, lifetime or byte bound differs.')
    require((value['id'], value['size_in_bytes'], value['digest'].removeprefix('sha256:'))
            == OBSERVED_ARTIFACT,
            'The authenticated artifact differs from the observed successful producer identity.')
    run = value.get('workflow_run', {})
    require(run.get('id') == PRODUCER_RUN and run.get('head_sha') == PRODUCER_HEAD
            and run.get('head_branch') == PRODUCER_BRANCH,
            'The artifact belongs to another run, head or branch.')
    return value

def acquire_artifact(client, output):
    require_observed_pins()
    run = client.json('/actions/runs/' + str(PRODUCER_RUN))
    producer.write_json(output / 'api-run-original.json', run)
    validate_run(run)
    attempt = client.json('/actions/runs/' + str(PRODUCER_RUN)
                          + '/attempts/' + str(PRODUCER_ATTEMPT))
    producer.write_json(output / 'api-run-attempt.json', attempt)
    validate_run(attempt)
    jobs = validate_jobs(client.json('/actions/runs/' + str(PRODUCER_RUN) + '/jobs?per_page=100'))
    producer.write_json(output / 'api-producer-jobs.json', jobs)
    listed = client.json('/actions/runs/' + str(PRODUCER_RUN) + '/artifacts?per_page=100')
    producer.write_json(output / 'api-artifacts.json', listed)
    rows = listed.get('artifacts')
    require(type(rows) is list and type(listed.get('total_count')) is int
            and listed['total_count'] == len(rows) <= 100,
            'The complete bounded producer artifact inventory is required.')
    selected = [row for row in rows if row.get('name') == ARTIFACT_NAME]
    require(len(selected) == 1, 'Exactly one named original producer artifact is required.')
    artifact = validate_artifact(selected[0])
    actual = client.json('/actions/artifacts/' + str(artifact['id']))
    producer.write_json(output / 'api-artifact.json', actual)
    validate_artifact(actual)
    fields = ('id', 'name', 'expired', 'size_in_bytes', 'digest', 'workflow_run')
    require(all(actual.get(key) == artifact.get(key) for key in fields),
            'Actions artifact metadata changed between observations.')
    producer.write_json(output / 'producer-api.json', dict(run=run, attempt=attempt, jobs=jobs, artifact=actual))
    raw = output / 'producer-original.zip'
    receipt = client.download(actual, raw)
    # Fail if a concurrent rerun replaced the run's current attempt.
    after = client.json('/actions/runs/' + str(PRODUCER_RUN))
    producer.write_json(output / 'api-run-after.json', after)
    validate_run(after)
    return raw, dict(run=PRODUCER_RUN, attempt=PRODUCER_ATTEMPT, job=PRODUCER_JOB, head=PRODUCER_HEAD,
                    branch=PRODUCER_BRANCH, artifact=actual, archive=receipt)


def extract_artifact(path, destination, archive_row, *, admitted, check):
    expected = {key: archive_row[key] for key in ('bytes', 'sha256')}
    require((expected['bytes'], expected['sha256']) == OBSERVED_ARTIFACT[1:],
            'Only the exact authenticated optimized artifact may be extracted.')
    readers = {}
    with held_files(admitted, {'original-avx2-zip': (path, expected)}, check, readers=readers) as use:
        result = baseline._extract_members(readers['original-avx2-zip'], destination, check,
                                           prefix=PREFIX, selected_names=SELECTED)
    result['archive_use'] = use
    # Only the explicit baseline capability EXE is extracted. The archived ABI
    # layout executable remains unselected, never extracted and never run.
    result['extracted_capability_executable'] = True
    return result


def expected_derivative(original, key, definition):
    require(type(original) is dict and type(original.get('files')) is dict
            and type(original.get('bytes')) is int and original['bytes'] > 0,
            'The original source inventory is incomplete.')
    if key == 'upstream':
        change = definition['affinity']
        path, old, new = change['changed_path'], change['original_git_blob'], change['derived_git_blob']
        delta = change['derived']['bytes'] - change['original']['bytes']
    else:
        change = definition['ggml']
        path, old, new = change['path'], change['original']['git_blob'], change['derived']['git_blob']
        delta = change['derived']['bytes'] - change['original']['bytes']
    require(original['files'].get(path) == old, 'The pristine changed source member is not the pinned original.')
    files = dict(original['files'])
    files[path] = new
    return dict(commit=original['commit'], tree=original['tree'], files=files, bytes=original['bytes'] + delta)


def validate_derivative(package, row, qualification):
    definition = avx2.definition()
    expected = dict(kind=definition['kind'], variant=definition['variant'], definition=definition,
                    upstream=expected_derivative(row['source'], 'upstream', definition),
                    ggml=expected_derivative(row['ggml'], 'ggml', definition))
    require(qualification.get('derivative') == definition and row.get('derivative') == expected
            and producer.read_json(package / 'source-derivative.json', MAX_JSON) == expected,
            'Only the two exact approved source changes define this optimized family.')
    affinity = definition['affinity']
    for filename, pin in (
        ('backend-original.h', affinity['original']),
        ('backend-affinity.h', affinity['derived']),
        ('backend-affinity.patch', affinity['patch']),
        ('repack-original.cpp', definition['ggml']['original']),
        ('repack-derived.cpp', definition['ggml']['derived']),
        ('ggml-const.patch', definition['ggml']['patch']),
        ('capability.c', definition['capability_source'])):
        require(file_row(package / filename, 1024**2) ==
                {key: pin[key] for key in ('bytes', 'sha256')}, 'The exact derivative input bytes differ: ' + filename)
    require(producer.read_json(package / 'variant.json') == avx2.CONTRACT,
            'The original producer selected a different explicit optimized family.')
    return expected


def validate_compilation(package, row):
    configure = row.get('command_configuration')
    options = avx2.cmake_options()
    require(type(configure) is list and all(type(item) is str for item in configure)
            and configure[-len(options):] == options
            and configure.count('-S') == configure.count('-B') == 1,
            'The actual producer configure vector differs from the explicit fixed recipe.')
    source = PureWindowsPath(configure[configure.index('-S') + 1])
    build = PureWindowsPath(configure[configure.index('-B') + 1])
    require(source.is_absolute() and build.is_absolute(), 'Original compiler roots are not absolute Windows paths.')
    raw = producer.read_json(package / 'compile_commands.json', MAX_JSON)
    require(type(raw) is list and 1 <= len(raw) <= 5000, 'Original compiler inventory is incomplete.')
    selected, observed = {}, []
    for item in raw:
        require(type(item) is dict and type(item.get('command')) is str
                and type(item.get('file')) is str and type(item.get('directory')) is str,
                'Actual compiler fields are malformed.')
        command = item['command']
        require(len(command.encode('utf-8')) <= 65536 and '\0' not in command,
                'Actual compile command exceeds the original bound.')
        flags = [token.strip('"') for token in command.split() if token.strip('"').startswith('-m')]
        require(flags.count('-march=x86_64') == flags.count('-mtune=x86_64') == 1
                and all(not flag.startswith(('-march=', '-mtune=', '-mcpu='))
                        or flag in ('-march=x86_64', '-mtune=x86_64') for flag in flags)
                and not any(flag.startswith(('-mavx512', '-mavxvnni', '-mavx-vnni', '-mamx'))
                        or flag in ('-mf16c', '-mbmi2', '-mavx10.1-256', '-mavx10.1-512') for flag in flags),
                'Actual compiler flags selected an unreviewed host or vector extension.')
        file = PureWindowsPath(item['file'])
        require(file.is_absolute() and not any(x == '..' for x in file.parts),
                'Actual compiler source spelling escapes its original root.')
        if file.is_relative_to(source):
            relative = file.relative_to(source).as_posix()
        else:
            require(file.is_relative_to(build), 'Actual compiler source escaped both admitted roots.')
            relative = 'build/' + file.relative_to(build).as_posix()
        if relative in ('ggml/src/ggml-cpu/arch/x86/quants.c', 'ggml/src/ggml-cpu/arch/x86/repack.cpp'):
            require(relative not in selected and all(flags.count(x) == 1 for x in ('-mavx', '-mavx2', '-mfma')),
                    'Both original vector kernels must contain exactly AVX, AVX2 and FMA.')
            selected[relative] = dict(command=command, flags=flags)
        observed.append(dict(file=relative, flags=flags))
    require(len(selected) == 2, 'Both original vector kernels are required.')
    expected = dict(kind='actual-avx2-compiler-observation', selected=selected, command_count=len(raw),
                    commands_sha256=producer.digest(package / 'compile_commands.json'), flags=observed)
    require(row.get('compiler_observation') == expected
            and producer.read_json(package / 'compiler-observation.json', MAX_JSON) == expected,
            'The original compiler observation differs from its literal compile command bytes.')
    return expected


def validate_capability(package, row, runtime, native, count):
    capability = producer.read_json(package / 'capability-before-build.json', MAX_JSON)
    binary = file_row(package / 'capability.exe', 4 * 1024**2)
    require(0 < binary['bytes'] <= 4 * 1024**2
            and capability == row.get('capability')
            and capability.get('binary') == binary
            and capability.get('source') == avx2.CONTRACT['capability_source'],
            'The baseline capability observer differs from its measured authenticated producer identity.')
    image = inspect_file(package / 'capability.exe')
    require(not image['dll'] and image['subsystem'] == 3 and capability.get('image') == image,
            'Require the actual original baseline console observer image.')
    argv = capability.get('argv')
    require(type(argv) is list and all(type(x) is str for x in argv)
            and argv[1:-3] == ['cc', '-target', 'x86_64-windows-gnu', '-std=c11',
                '-O2', '-Werror', '-Wall', '-Wextra', '-pedantic',
                *avx2.BASELINE_FLAGS, avx2.LINK_FLAGS]
            and PureWindowsPath(argv[-3]).name == 'capability.c'
            and argv[-2] == '-o' and PureWindowsPath(argv[-1]).name == 'capability.exe',
            'The observer must retain its non-AVX baseline compile contract.')
    avx2.validate_capabilities(capability.get('observation'))
    guarded = {}
    for mode, original in (('abi', native), ('affinity', count)):
        value = producer.read_json(package / ('guarded-' + mode + '.json'), MAX_JSON)
        require(type(value) is dict and value.get('schema') == 1
                and value.get('kind') == 'omnivoice-avx2-guarded-native-observation'
                and value.get('variant') == avx2.CONTRACT['variant']
                and value.get('status') == 'GUARDED_NATIVE_PASS' and value.get('mode') == mode
                and value.get('capability_binary') == binary
                and value.get('capability_source') == avx2.CONTRACT['capability_source']
                and value.get('runtime') == value.get('runtime_after') == runtime
                and value.get('native') == original and value.get('model_inference') == 'NOT_RUN'
                and value.get('product_profile_admission') == 'NOT_GRANTED',
                'The original native observation lacked its exact CPU/OS guard.')
        avx2.validate_capabilities(value.get('capability'))
        guarded[mode] = value
    return dict(binary=binary, image=image, before_build=capability, guarded=guarded)


def validate_native_count(package, row, artifact, native):
    count = producer.read_json(package / 'native-affinity.json', MAX_JSON)
    count_abi = count.get('native_abi', {})
    require(count == row.get('native_affinity')
            and type(count.get('schema')) is int and count['schema'] == 1
            and count.get('kind') == 'omnivoice-native-configured-cpu-count'
            and count.get('status') == 'AFFINITY_CONTRACT_PASS'
            and count.get('runtime') == artifact and count.get('runtime_after') == artifact
            and type(count_abi) is dict
            and type(count_abi.get('pid')) is int and count_abi['pid'] > 0
            and {key: value for key, value in count_abi.items() if key != 'pid'}
                == {key: value for key, value in native.items() if key != 'pid'}
            and count.get('model_input') == 'ABSENT'
            and count.get('model_inference') == 'NOT_RUN'
            and count.get('active_worker_thread_count') == 'NOT_OBSERVED'
            and count.get('application_build_install') == 'NOT_RUN'
            and count.get('product_runtime_admission') == 'NOT_GRANTED',
            'The actual affinity witness is missing or belongs to another runtime.')
    mask = count.get('original_process_mask')
    require(type(mask) is int and 0 < mask < 2**64
            and type(count.get('restored_process_mask')) is int
            and count['restored_process_mask'] == mask,
            'The affinity witness did not restore its actual original allowance.')
    expected_masks = list(dict.fromkeys((mask & -mask, mask)))
    observations = count.get('observations')
    require(type(observations) is list and len(observations) == len(expected_masks),
            'Every required native affinity observation must be present exactly once.')
    logical = None
    for observed, selected in zip(observations, expected_masks):
        require(type(observed) is dict
                and type(observed.get('process_mask')) is int and observed['process_mask'] == selected
                and type(observed.get('permitted_cpu_count')) is int
                and observed['permitted_cpu_count'] == selected.bit_count()
                and observed.get('initialization_return') == 'NULL',
                'The native count observation differs from its admitted mask.')
        expected_threads = affinity.expected_count(observed.get('logical_processors'), selected)
        require(type(observed.get('configured_ggml_threads')) is int
                and observed['configured_ggml_threads'] == expected_threads
                and type(observed.get('expected_affinity_threads')) is int
                and observed['expected_affinity_threads'] == expected_threads
                and affinity.configured_count(observed.get('messages')) == expected_threads,
                'The actual configured count differs from the derivative contract.')
        if logical is None:
            logical = observed['logical_processors']
        require(observed['logical_processors'] == logical
                and type(observed.get('expected_missing_model_error')) is str
                and 'absent-affinity-observer-model.gguf' in observed['expected_missing_model_error']
                and 'pipeline_tts_load failed' in observed['expected_missing_model_error'],
                'The count witness did not reach its exact model-free native boundary.')
    return count


def validate_producer(directory):
    require_observed_pins()
    qualification = producer.read_json(directory / 'qualification.json', MAX_JSON)
    require(qualification.get('schema') == 1
            and qualification.get('kind') == 'res02-omnivoice-explicit-avx2-fma-producer'
            and qualification.get('status') == 'EXPLICIT_AVX2_FMA_BUILD_AND_GUARDED_NATIVE_ABI_PASS'
            and qualification.get('variant') == avx2.CONTRACT['variant']
            and qualification.get('variant_sha256') == producer.digest(avx2.DATA / 'variant.json')
            and qualification.get('binary_reproducibility') == 'MATCH'
            and all(qualification.get(key) == 'NOT_RUN' for key in (
                'application_build_install', 'model_inference', 'product_profile_admission', 'listening')),
            'The exact optimized producer has not qualified both guarded native builds.')
    source = qualification['source']
    source_tuple(source['control'], (PRODUCER_HEAD, PRODUCER_TREE))
    source_tuple(source['product'], PRODUCER_PRODUCT)
    lock = producer.read_json(producer.LOCK_PATH)
    require(qualification.get('source_lock') == lock
            and qualification.get('source_lock_sha256') == producer.digest(producer.LOCK_PATH),
            'The original upstream, affinity and tool lock differs.')
    for name in ('upstream', 'ggml'):
        source_tuple(qualification[name], (lock[name]['commit'], lock[name]['tree']))
    rows = qualification.get('builds')
    require(type(rows) is list and len(rows) == 2, 'Both independent optimized builds are required.')
    admitted = {}
    for label, row in zip(('build-a', 'build-b'), rows):
        require(type(row) is dict and row.get('name') == label
                and row.get('variant') == avx2.CONTRACT['variant']
                and producer.read_json(directory / (label + '-receipt.json'), MAX_JSON) == row,
                'The complete original optimized build receipt differs.')
        for name, key in (('source', 'upstream'), ('ggml', 'ggml')):
            source_tuple(row[name], (lock[key]['commit'], lock[key]['tree']))
        package = directory / label
        runtime = file_row(package / 'libomnivoice.dll', MAX_DLL)
        require(runtime == row.get('artifact')
                and (runtime['bytes'], runtime['sha256']) == OBSERVED_DLL,
                'The optimized runtime differs from the measured immutable original.')
        image = inspect_file(package / 'libomnivoice.dll', exports=True)
        require_runtime(image)
        require(image == row.get('image')
                and image == producer.read_json(package / 'pe-observation.json', MAX_JSON),
                'The original optimized PE/import/export observation differs.')
        layout = verify_layout(producer.read_json(package / 'abi-layout.json', 65536))
        native = producer.read_json(package / 'native-abi.json', MAX_JSON)
        require(native == row.get('native') and native.get('result') == 'NATIVE_ABI_PASS'
                and native.get('runtime') == image and native.get('layout') == layout
                and native.get('version') == lock['upstream']['version']
                and native.get('model_inference') == 'NOT_RUN',
                'The original actual C/native layout, defaults or ABI differs.')
        derivative = validate_derivative(package, row, qualification)
        count = validate_native_count(package, row, runtime, native)
        compilation = validate_compilation(package, row)
        capability = validate_capability(package, row, runtime, native, count)
        admitted[label] = dict(artifact=runtime, image=image, layout=layout, native=native,
            derivative=derivative, native_affinity=count, compiler_observation=compilation,
            capability=capability)
    require(admitted['build-a']['artifact'] == admitted['build-b']['artifact']
            and admitted['build-a']['capability']['binary'] == admitted['build-b']['capability']['binary'],
            'Both independently located DLLs and baseline guard executables must reproduce exact bytes.')
    return dict(status='AUTHENTICATED_OPTIMIZED_PRODUCER_OBSERVED', variant=avx2.CONTRACT['variant'],
        builds=admitted, selected_build='build-a', qualification_only=True, product_runtime_admission=False)


def verify_guarded_child(receipt, artifacts, reference, request, pcm, *, cpu_observation, output, control_commit):
    baseline.verify_child(receipt, artifacts, reference, request, pcm,
                          cpu_slots=2, cpu_observation=cpu_observation)
    chosen = artifacts['builds']['build-a']
    expected = chosen['capability']['binary']
    require(receipt.get('variant') == avx2.CONTRACT['variant']
            and receipt.get('capability_binary') == expected
            and receipt.get('capability_source') == avx2.CONTRACT['capability_source']
            and receipt.get('guard_source_control') == control_commit,
            'The actual inference child lacks the exact optimized runtime and guard identity.')
    rows = receipt.get('capabilities_before_load')
    require(type(rows) is list and len(rows) == 2, 'Both native DLL load sites require original guard results.')
    mask, system = receipt['cpu_budget']['observed_mask'], receipt['cpu_budget']['system_mask']
    for index, (site, row) in enumerate(zip(('native-abi', 'native-library-load'), rows)):
        require(type(row) is dict and row.get('site') == site
                and row.get('capability_binary') == expected
                and type(row.get('loader_process_mask')) is int and row['loader_process_mask'] == mask
                and type(row.get('loader_system_mask')) is int and row['loader_system_mask'] == system,
                'The fresh native guard belongs to another load site or CPU allowance.')
        avx2.validate_capabilities(row.get('capability'), expected_process_mask=mask)
        prefix = str(index).zfill(2) + '-inference-capability-' + site
        stream = output / 'avx2-capability-commands' / (prefix + '.stdout.log')
        require(row.get('original') == dict(path=stream.name, **file_row(stream, avx2.MAX_CAPABILITY_BYTES))
                and producer.read_json(stream, avx2.MAX_CAPABILITY_BYTES) == row['capability'],
                'The actual fresh CPU/OS result differs from its original retained stdout.')
        command = producer.read_json(stream.with_name(prefix + '.json'), 65536)
        require(command.get('label') == 'inference-capability-' + site
                and command.get('status') == 'PASS' and type(command.get('exit_code')) is int
                and command['exit_code'] == 0 and type(command.get('pid')) is int
                and command['pid'] == row['capability']['pid']
                and command.get('stdout') == stream.name and command.get('stderr') == prefix + '.stderr.log',
                'The capability command did not return its own completed native result.')
    expected_after = dict(capability=expected, runtime=chosen['artifact'],
                          layout=file_row(output / 'original-producer/build-a/abi-layout.json', 65536))
    require(receipt.get('capability_inputs_after') == expected_after,
            'The capability observer, DLL or ABI layout changed before owned-worker completion.')
    return receipt


def qualify(args):
    require_observed_pins()
    require(args.accept_personal_noncommercial_public is True,
            'Explicit personal/noncommercial public model and authored-reference selection is required.')
    require(sys.platform == 'win32' and sys.maxsize > 2**32 and sys.version_info[:3] == (3, 11, 18),
            'Use the pinned Windows x64 CPython 3.11.18 controller.')
    cpu_slots = 2
    admitted = binding(args.product, args.control_commit)
    check = models._budget(3600, lambda: False)
    work = producer.new_directory(args.work, (admitted.product, admitted.control))
    output = producer.new_directory(args.output, (admitted.product, admitted.control, work))
    report = dict(schema=1, status='FAIL', kind='res02-avx2-two-cpu-inference-qualification',
        source=admitted.source, original_producer=dict(run=PRODUCER_RUN, attempt=PRODUCER_ATTEMPT, job=PRODUCER_JOB,
            commit=PRODUCER_HEAD, tree=PRODUCER_TREE, workflow=PRODUCER_WORKFLOW,
            workflow_blob=PRODUCER_WORKFLOW_BLOB, product=PRODUCER_PRODUCT),
        variant=avx2.CONTRACT['variant'], baseline_comparison='EXACT_3EDA_TWO_CPU_REQUEST',
        application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED',
        product_adapter='NOT_RUN', reader='NOT_RUN', nvda='NOT_RUN',
        physical_playback='NOT_RUN', listening='NOT_RUN', private_recording_input=False,
        selection='explicit-personal-noncommercial-public-download', python=sys.version,
        hardware_configuration=dict(cpu_slots=cpu_slots, timeout_seconds=600,
            comparison='EXPLICIT_AVX2_FMA_TWO_CPU_COUNTERPART'))
    first, started = None, time.monotonic()
    try:
        token = os.environ.pop('GH_READ_TOKEN', '')
        client = ArtifactClient(token, time.monotonic() + 600)
        archive, report['producer_api'] = acquire_artifact(client, output)
        reference, report['public_reference'] = baseline.acquire_reference(client, output, admitted=admitted, check=check)
        del client, token
        directory = output / 'original-producer'
        report['archive_inventory'] = extract_artifact(
            archive, directory, report['producer_api']['archive'], admitted=admitted, check=check)
        report['producer_observation'] = validate_producer(directory)
        # These are the original authenticated receipt values, admitted and
        # recomputed before any model acquisition or candidate DLL invocation.
        original_native = dict(schema=1, producer_run=PRODUCER_RUN,
            producer_head=PRODUCER_HEAD, producer_tree=PRODUCER_TREE, producer_job=PRODUCER_JOB,
            capability_authority=CAPABILITY_AUTHORITY,
            artifact=report['producer_api']['artifact'],
            builds={label: dict(artifact=row['artifact'], native_abi=row['native'],
                                native_affinity=row['native_affinity'], capability=row['capability'])
                    for label, row in report['producer_observation']['builds'].items()})
        producer.write_json(output / 'original-producer-native-observations.json', original_native)
        print('OMNI_ORIGINAL_PRODUCER_OBSERVATIONS ' +
              json.dumps(original_native, ensure_ascii=True, sort_keys=True), flush=True)
        model_directory = work / 'public-models'
        report['model_preparation'] = models.prepare(model_directory, product=admitted.product,
            control_commit=args.control_commit, accept_personal_noncommercial_public=True,
            seconds=1800, cancelled=check)
        reference_row = file_row(reference, 2 * 1024**2)
        request = dict(transcript=reader.REFERENCE_TEXT, text=TEXT, language='uk')
        request_path = output / 'public-request.json'
        producer.write_json(request_path, request)
        request_row = file_row(request_path, 16000)
        require(reference_row == dict(zip(('bytes', 'sha256'), baseline.REFERENCE_WAV))
                and request_row == dict(zip(('bytes', 'sha256'), baseline.REFERENCE_REQUEST)),
                'The optimized counterpart changed the original WAV or serialized request.')
        input_rows = {name: (directory / name, {key: row[key] for key in ('bytes', 'sha256')})
                      for name, row in report['archive_inventory']['selected'].items()}
        input_rows.update(reference=(reference, reference_row), request=(request_path, request_row))
        native_before = report['producer_observation']
        def verify():
            require(validate_producer(directory) == native_before, 'The retained native package changed.')
            models._readmit(admitted)
        # Both nested scopes remain active until the actual owned family has
        # returned or wait_for_cleanup has observed its quiescent event.
        with models.verified_models(model_directory, product=admitted.product,
                control_commit=args.control_commit, seconds=1200, cancelled=check) as model_evidence:
            report['model_use'] = model_evidence
            with held_files(admitted, input_rows, check, verify=verify) as input_evidence:
                report['input_use'] = input_evidence
                package = directory / 'build-a'
                target = output / 'omnivoice-cpu-uk.wav'
                arguments = [sys.executable, '-I', '-B', '-X', 'utf8',
                    str(HERE / 'res02_omnivoice_avx2_inference_worker.py'),
                    '--dll', str(package / 'libomnivoice.dll'), '--models', str(model_directory),
                    '--reference', str(reference), '--layout', str(package / 'abi-layout.json'),
                    '--output', str(target),
                    '--dll-sha256', native_before['builds']['build-a']['artifact']['sha256'],
                    '--reference-sha256', reference_row['sha256'],
                    '--request-file', str(request_path), '--request-sha256', request_row['sha256'],
                    '--seconds', '600', '--phase-log', str(output / 'omnivoice-phase.log'),
                    '--cpu-slots', '2', '--product', str(admitted.product),
                    '--control-commit', args.control_commit,
                    '--capability-exe', str(package / 'capability.exe'),
                    '--capability-bytes', str(native_before['builds']['build-a']['capability']['binary']['bytes']),
                    '--capability-sha256', native_before['builds']['build-a']['capability']['binary']['sha256']]
                report['native_phases'] = {}
                report['cpu_resource_accounting'] = {}
                with baseline.two_cpu_resources(work / 'two-cpu-resources', check=check,
                        evidence=report['cpu_resource_accounting']) as lease:
                    def checked_lease():
                        if check():
                            return True
                        lease.checkpoint()
                        return False
                    result, report['native_command'] = baseline.observed_inference(arguments, output=output,
                        target=target, check=checked_lease, observation=report['native_phases'], cpu_slots=2)
                native = checked_json(result.stdout)
                _, pcm = reader.pcm_snapshot(target, 24000, minimum_seconds=0, maximum_seconds=120)
                report['native_inference'] = verify_guarded_child(native, native_before, reference_row, request_row, pcm,
                    cpu_observation=report['native_command'].get('cpu_configuration'),
                    output=output, control_commit=args.control_commit)
                report['pcm'] = pcm
        report['source_after'] = models._readmit(admitted)
        check()
        report['status'] = 'QUALIFICATION_AVX2_TWO_CPU_INFERENCE_PASS'
    except BaseException as error:
        first = error
    finally:
        try:
            report['elapsed_seconds'] = time.monotonic() - started
            target = output / 'omnivoice-cpu-uk.wav'
            if target.exists():
                report['retained_pcm_file'] = file_row(target, MAX_PCM)
            report['loaded_origins'] = reader.loaded_origins(admitted.product)
        except BaseException as error:
            first = retain(first, error, 'Final evidence also failed')
        if first is not None:
            report['status'], report['error'] = 'FAIL', error_record(first)
        try:
            producer.write_json(output / 'inference-qualification.json', report)
            print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
        except BaseException as error:
            first = retain(first, error, 'Qualification receipt also failed')
        try:
            first = retain_primary_originals(output, phase='native', control_commit=args.control_commit, first=first)
        except BaseException as error:
            first = retain(first, error, 'Native original-retention setup also failed')
    if first is not None:
        raise first
    return report

def contracts(args):
    admitted = binding(args.product, args.control_commit)
    output = producer.new_directory(args.output, (admitted.product, admitted.control))
    suite, inventory = unittest.TestSuite(), []
    for index, (relative, expected) in enumerate(CONTRACTS):
        path = HERE.parent / relative
        reader.checked_source(admitted.control, path)
        module = models._load(path, '_res02_cpu_full_contract_' + str(index))
        selected = unittest.defaultTestLoader.loadTestsFromModule(module)
        require(selected.countTestCases() == expected and expected > 0,
                'The full selected contract-module inventory changed: ' + relative)
        inventory.append(dict(module=relative, expected=expected))
        suite.addTests(selected)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    first = None
    if (not result.wasSuccessful() or result.skipped
            or result.testsRun != sum(row['expected'] for row in inventory)):
        first = RuntimeError('Every complete source contract is required without skips.')
    resource_evidence = None
    try:
        resource_evidence = baseline.resource_contracts(admitted, output)
    except BaseException as error:
        first = retain(first, error, 'Complete historical resource-broker contracts also failed')
    source = None
    try:
        source = models._readmit(admitted)
    except BaseException as error:
        first = retain(first, error, 'Post-contract source admission also failed')
    receipt = dict(schema=1, status='FAIL' if first else 'PASS',
        scope='complete source contracts only', source=source,
        modules=inventory, resource_broker_contracts=resource_evidence,
        tests=result.testsRun, failures=len(result.failures),
        errors=len(result.errors), skips=len(result.skipped),
        native_inference='NOT_RUN', producer_artifact_acquisition='NOT_RUN',
        application_build_install='NOT_RUN')
    if first:
        receipt['error'] = error_record(first)
    try:
        producer.write_json(output / 'source-contracts.json', receipt)
    except BaseException as error:
        first = retain(first, error, 'Source-contract receipt also failed')
    try:
        first = retain_primary_originals(output, phase='source', control_commit=args.control_commit, first=first)
    except BaseException as error:
        first = retain(first, error, 'Source original-retention setup also failed')
    if first is not None:
        raise first


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'contracts', 'qualify'))
    parser.add_argument('--product', type=Path)
    parser.add_argument('--control-commit')
    parser.add_argument('--work', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--accept-personal-noncommercial-public', action='store_true')
    args = parser.parse_args(argv)
    if args.action == 'plan':
        print(json.dumps(dict(status='PLAN_ONLY', variant=avx2.CONTRACT['variant'],
            producer_run=PRODUCER_RUN, producer_head=PRODUCER_HEAD, producer_tree=PRODUCER_TREE,
            observed_artifact=OBSERVED_ARTIFACT, observed_runtime=OBSERVED_DLL,
            capability_authority=CAPABILITY_AUTHORITY, consumer=CONSUMER,
            models=models.plan(), native_inference='NOT_RUN', cpu_slots=2, timeout_seconds=600,
            reference_reuse=baseline.REFERENCE_ARTIFACT, request=baseline.REFERENCE_REQUEST,
            application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED'),
            ensure_ascii=True, indent=2))
        return 0
    if args.product is None or args.control_commit is None or args.output is None:
        parser.error('Choose the fixed product, exact control commit and new external output.')
    if args.action == 'contracts':
        contracts(args)
    else:
        if args.work is None:
            parser.error('Native qualification requires a new external owned work directory.')
        qualify(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

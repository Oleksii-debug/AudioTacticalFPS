"""Qualify one fixed public CPU producer artifact; never grant product runtime authority.

The native DLL is selected only through authenticated immutable Actions provenance.
No caller-provided receipt, executable, model URL, profile or producer selector exists.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import importlib.metadata
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import prepare_res02_omnivoice_cpu as producer
import prepare_res02_omnivoice_models as models
import res02_omnivoice_reader_probe as reader
import res02_omnivoice_cpu_phases as phases
import res02_omnivoice_cpu_affinity as affinity
from res02_omnivoice_cpu_abi import verify_layout
from res02_omnivoice_cpu_pe import inspect_file, require_runtime

REPOSITORY = 'Oleksii-debug/AudioTacticalFPS'
PRODUCER_RUN = 47179611532
PRODUCER_ATTEMPT = 1
PRODUCER_HEAD = '681cb9cbe8cd6f577a69ed70f2888e07efa15835'
PRODUCER_TREE = '81f99b660b812b4226767f0235f8173711ad7fbd'
PRODUCER_BRANCH = 'verification/res02-omnivoice-cpu-affinity-20261203'
PRODUCER_WORKFLOW = '.github/workflows/res02-omnivoice-cpu-source.yml'
ARTIFACT_NAME = 'res02-omnivoice-cpu-observations-' + PRODUCER_HEAD
# Observed from the successful immutable exact-affinity681 run; fresh authenticated API
# metadata and every downloaded byte must still match before native admission.
OBSERVED_ARTIFACT = (15762049416, 4097064,
    '63af43977b59b9ba9fec1d96975a1902739359fe38700073b599f0d169907001')
OBSERVED_DLL = (2370560,
    'af769930f9ceca667433017fdfc81baaefb2a90827d91c9e8909dfb8d2ddbd91')
PRODUCER_PRODUCT = ('4fb660975d74a13e4d20b484bfb60d2715fb83b4',
                    'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c',
                    'c0bbd74f553e238af8c39d2030144f75dd8e7620')
CONSUMER = ('4fb660975d74a13e4d20b484bfb60d2715fb83b4',
            'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c',
            'c0bbd74f553e238af8c39d2030144f75dd8e7620')
PREFIX = 'omnivoice-cpu-observations/'
MAX_ZIP = 512 * 1024**2
MAX_EXPANDED = 512 * 1024**2
MAX_DLL = 128 * 1024**2
MAX_JSON = 4 * 1024**2
MAX_LOG = 4 * 1024**2
MAX_PCM = 120 * 24000 * 2 + 65536
SELECTED = ('qualification.json', 'build-a-receipt.json', 'build-b-receipt.json',
            *(name + '/' + file for name in ('build-a', 'build-b')
              for file in ('libomnivoice.dll', 'pe-observation.json',
                           'abi-layout.json', 'native-abi.json',
                           'source-derivative.json', 'native-affinity.json',
                           'backend-original.h', 'backend-affinity.h', 'backend-affinity.patch')))
TEXT = 'На горі стоїть ста́рий за́мок. На дверях висить нови́й замо́к.'
CONTRACTS = (
    ('tests/packaging/test_res02_omnivoice_cpu_producer.py', 39),
    ('tests/packaging/test_res02_omnivoice_cpu_affinity.py', 10),
    ('tests/packaging/test_res02_omnivoice_models.py', 22),
    ('tests/packaging/test_res02_omnivoice_cpu_inference_worker.py', 32),
    ('tests/reader/test_res02_omnivoice_reader_probe.py', 26),
    ('tests/packaging/test_res02_omnivoice_cpu_inference.py', 36),
    ('tests/packaging/test_res02_omnivoice_two_cpu.py', 12),
)



REFERENCE_RUN = 47195588300
REFERENCE_HEAD = 'b0ec941ee06e78769d603382b2f336a5640bb0ae'
REFERENCE_TREE = '667210e9515f1c2bc4e2c63147a8a3a69bffcedd'
REFERENCE_BRANCH = 'verification/res02-omnivoice-cpu-inference-20261203'
REFERENCE_WORKFLOW = '.github/workflows/res02-omnivoice-cpu-inference.yml'
REFERENCE_ARTIFACT = (15771916760, 7611107,
    '4e47b9b29382278bb742870dfed3b094e313d928e5d0132e91aa7e1c1e623235')
REFERENCE_NAME = 'res02-fixed-cpu-native-observations-' + REFERENCE_HEAD
REFERENCE_PREFIX = 'omnivoice-inference-observations/'
REFERENCE_WAV = (239708, 'afd66ffb4fd029c77c6990ffbed25e0dd2676ab62cbffdf5f19f5a9446ff6b68')
REFERENCE_REQUEST = (770, '181641224e179b652c04d779b7fa3a7dba596bd5350a7e43f01e2a5a8b9121e4')
REFERENCE_MEMBERS = ('public_piper_reference_24000.wav', 'public-request.json',
                     'inference-qualification.json')
CPU_ENVIRONMENT = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')


def validate_reference_run(value):
    require(type(value) is dict and type(value.get('id')) is int and value['id'] == REFERENCE_RUN
            and type(value.get('run_attempt')) is int and value['run_attempt'] == 1
            and value.get('head_sha') == REFERENCE_HEAD and value.get('head_branch') == REFERENCE_BRANCH
            and value.get('event') == 'push' and value.get('path') == REFERENCE_WORKFLOW
            and value.get('status') == 'completed' and value.get('conclusion') == 'failure'
            and value.get('repository', {}).get('full_name') == REPOSITORY
            and value.get('head_repository', {}).get('full_name') == REPOSITORY,
            'Require the literal completed original one-CPU failure; never relabel its outcome.')
    return value


def validate_reference_artifact(value):
    require(type(value) is dict and type(value.get('id')) is int
            and type(value.get('size_in_bytes')) is int and type(value.get('digest')) is str
            and (value['id'], value['size_in_bytes'],
                 value.get('digest', '').removeprefix('sha256:')) == REFERENCE_ARTIFACT
            and value.get('digest') == 'sha256:' + REFERENCE_ARTIFACT[2]
            and value.get('name') == REFERENCE_NAME and value.get('expired') is False,
            'The original public reference artifact identity differs.')
    original = value.get('workflow_run', {})
    require(original.get('id') == REFERENCE_RUN and original.get('head_sha') == REFERENCE_HEAD
            and original.get('head_branch') == REFERENCE_BRANCH,
            'The public reference artifact belongs to another source or run.')
    return value


def validate_reference_payload(directory):
    reference = directory / REFERENCE_MEMBERS[0]
    request_path = directory / REFERENCE_MEMBERS[1]
    expected = dict(zip(('bytes', 'sha256'), REFERENCE_WAV))
    require(file_row(reference, 2 * 1024**2) == expected
            and file_row(request_path, 16000) == dict(zip(('bytes', 'sha256'), REFERENCE_REQUEST)),
            'The counterpart must use the exact original public WAV and request bytes.')
    original = producer.read_json(directory / 'inference-qualification.json', MAX_JSON)
    require(original.get('schema') == 1 and original.get('status') == 'FAIL'
            and original.get('kind') == 'res02-fixed-cpu-inference-qualification'
            and original.get('error', {}).get('type') == 'AudioError'
            and original.get('error', {}).get('message') ==
                'Audio worker exceeded its time allowance; completed chunks remain reusable.',
            'Preserve the original one-CPU timeout as a failed observation.')
    source = original.get('source', {})
    require(source.get('control_commit') == REFERENCE_HEAD
            and source.get('control_tree') == REFERENCE_TREE
            and tuple(source.get(key) for key in ('product_commit', 'product_tree', 'product_source')) == CONSUMER,
            'The original reference was produced under different source inputs.')
    public = original.get('public_reference', {})
    require(public.get('private_recording_input') is False
            and public.get('transcript') == reader.REFERENCE_TEXT
            and public.get('transcript_sha256') == sha256(reader.REFERENCE_TEXT.encode('utf-8')).hexdigest()
            and public.get('model_revision') == '0f820d155f56c1eff931a0089e248431b2194181'
            and public.get('manifest_sha256') == '4df9cff3864bad025752ea29415fd67ff456de34e4d513c6aaa03b4d48f8bfb2'
            and public.get('converted') == dict(expected, frames=119815, sample_rate=24000)
            and public.get('native_inference') == 'Piper registered adapter',
            'The literal reference is not the observed public synthetic Piper voice.')
    for label in ('before', 'after'):
        rows = original.get('input_use', {}).get(label, {})
        require(rows.get('reference') == expected
                and rows.get('request') == dict(zip(('bytes', 'sha256'), REFERENCE_REQUEST)),
                'Original held-reference or request readback differs.')
    require(producer.read_json(request_path, 16000) ==
            dict(transcript=reader.REFERENCE_TEXT, text=TEXT, language='uk'),
            'The counterpart request differs from the exact original text or transcript.')
    _, pcm = reader.pcm_snapshot(reference, 24000, minimum_seconds=3, maximum_seconds=30)
    require(pcm['bytes'] == expected['bytes'] and pcm['sha256'] == expected['sha256']
            and pcm['frames'] == 119815, 'The original reference PCM geometry differs.')
    return reference, dict(status='REUSED_EXACT_PUBLIC_REFERENCE',
        original_run=REFERENCE_RUN, original_head=REFERENCE_HEAD, original_outcome='FAIL',
        original_public_reference=public, reference=expected,
        request=dict(zip(('bytes', 'sha256'), REFERENCE_REQUEST)),
        reference_generation='NOT_REPEATED', private_recording_input=False)


def acquire_reference(client, output, *, admitted, check):
    run = validate_reference_run(client.json('/actions/runs/' + str(REFERENCE_RUN)))
    attempt = validate_reference_run(client.json('/actions/runs/' + str(REFERENCE_RUN) + '/attempts/1'))
    listed = client.json('/actions/runs/' + str(REFERENCE_RUN) + '/artifacts?per_page=100')
    rows = listed.get('artifacts')
    require(type(rows) is list and type(listed.get('total_count')) is int
            and listed['total_count'] == len(rows) <= 100,
            'Require the complete bounded original-reference artifact list.')
    matches = [row for row in rows if row.get('name') == REFERENCE_NAME]
    require(len(matches) == 1, 'Require exactly one original reference artifact.')
    listed_artifact = validate_reference_artifact(matches[0])
    actual = validate_reference_artifact(client.json('/actions/artifacts/' + str(REFERENCE_ARTIFACT[0])))
    fields = ('id', 'name', 'expired', 'size_in_bytes', 'digest', 'workflow_run')
    require(all(actual.get(key) == listed_artifact.get(key) for key in fields),
            'Original reference artifact metadata changed between observations.')
    archive = output / 'one-cpu-original.zip'
    row = client.download(actual, archive)
    require(row.get('bytes') == REFERENCE_ARTIFACT[1] and row.get('sha256') == REFERENCE_ARTIFACT[2]
            and row.get('authenticated_metadata') is True,
            'The downloaded reference ZIP differs from its literal original identity.')
    directory = output / 'original-public-reference'
    readers = {}
    with held_files(admitted, {'reference-archive': (archive, dict(zip(('bytes', 'sha256'), REFERENCE_ARTIFACT[1:])))},
                    check, readers=readers) as archive_use:
        inventory = _extract_members(readers['reference-archive'], directory, check,
                                     prefix=REFERENCE_PREFIX, selected_names=REFERENCE_MEMBERS)
        reference, observation = validate_reference_payload(directory)
    after = validate_reference_run(client.json('/actions/runs/' + str(REFERENCE_RUN)))
    final_artifact = validate_reference_artifact(client.json('/actions/artifacts/' + str(REFERENCE_ARTIFACT[0])))
    require(all(actual.get(key) == final_artifact.get(key) for key in fields),
            'Original reference artifact changed after byte admission.')
    observation.update(api=dict(run=run, attempt=attempt, after=after, artifact=actual,
                                artifact_after=final_artifact),
                       archive=row, archive_use=archive_use, inventory=inventory)
    producer.write_json(output / 'original-public-reference.json', observation)
    return reference, observation


def validate_two_cpu_budget(value):
    keys = {'slots', 'allowed_mask', 'selected_mask', 'observed_mask', 'system_mask',
            'logical_processors', 'expected_native_threads', 'thread_environment'}
    require(type(value) is dict and set(value) == keys,
            'Require the complete actual two-CPU affinity observation.')
    for key in keys - {'thread_environment'}:
        require(type(value[key]) is int, 'CPU observations must contain exact integers.')
    require(value['slots'] == value['expected_native_threads'] == 2
            and 0 < value['allowed_mask'] < 2**64 and 0 < value['system_mask'] < 2**64
            and value['allowed_mask'] & ~value['system_mask'] == 0
            and 0 < value['selected_mask'] < 2**64 and value['selected_mask'].bit_count() == 2
            and value['selected_mask'] & ~value['allowed_mask'] == 0
            and value['observed_mask'] == value['selected_mask']
            and 4 <= value['logical_processors'] <= 64
            and affinity.expected_count(value['logical_processors'], value['selected_mask']) == 2
            and value['thread_environment'] == {name: '2' for name in CPU_ENVIRONMENT},
            'Actual affinity, derivative count or thread environment differs from the two-CPU case.')
    return value


def observe_two_cpu_log(stream, *, completed):
    require(type(completed) is bool and type(stream) is dict
            and stream.get('content_status') == 'FULL_UTF8' and type(stream.get('text')) is str,
            'Require the complete unchanged native stderr before claiming a CPU configuration.')
    raw = stream['text'].encode('utf-8')
    require(len(raw) == stream.get('bytes') and sha256(raw).hexdigest() == stream.get('sha256'),
            'Actual CPU log bytes differ from the settled original stream.')
    lines = stream['text'].splitlines()
    before = [line[len('OMNI_CPU_AFFINITY '):] for line in lines if line.startswith('OMNI_CPU_AFFINITY ')]
    after = [line[len('OMNI_CPU_AFFINITY_AFTER '):] for line in lines if line.startswith('OMNI_CPU_AFFINITY_AFTER ')]
    counts = [int(match[1]) for line in lines
              if (match := re.fullmatch(r'\[Load\] LM backend: CPU \(CPU threads: ([1-9][0-9]*)\)', line))]
    require(len(before) == 1 and counts == [2] and len(after) <= 1
            and (not completed or len(after) == 1),
            'Require exactly one actual configured-two native log and its bounded affinity observations.')
    initial = validate_two_cpu_budget(checked_json(before[0].encode('utf-8'), 16384))
    final = validate_two_cpu_budget(checked_json(after[0].encode('utf-8'), 16384)) if after else None
    require(final is None or final == initial, 'The native CPU allowance changed after inference.')
    return dict(status='OBSERVED_CONFIGURED_TWO', before=initial,
                after=final if final is not None else 'NOT_RECORDED',
                native_configured_threads=2,
                original_stderr={key: stream[key] for key in ('bytes', 'sha256')})


@contextmanager
def two_cpu_resources(directory, *, check, evidence):
    """Own a real two-slot cooperative lease until the native family settles.

    This CPU-only reservation is not a measured RAM, utilization or OS job quota.
    The worker separately enforces and reads back its native affinity subset.
    """
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
    require(not os.path.lexists(directory), 'Use a new owned CPU coordinator directory.')
    limits = ResourceLimits(cpu_slots=2, memory_bytes=0, disk_bytes=0,
                            min_free_disk_bytes=512 * 1024**2, max_leases=1)
    broker = ResourceBroker(directory, limits=limits, cancelled=check)
    evidence.update(scope='CPU_ONLY_COOPERATIVE_RESERVATION_WITH_NATIVE_CHILD_AFFINITY',
                    before=broker.snapshot(cancelled=check), status='NOT_ACQUIRED')
    require(evidence['before']['usage']['cpu_slots'] == 0
            and not evidence['before']['leases'], 'The new CPU coordinator is not empty.')
    owner = broker.reserve(ResourceRequest(cpu_slots=2), operation_id='res02-omnivoice-two-cpu',
                           cancelled=check, timeout=0, run_timeout=None)
    lease, first = None, None
    try:
        lease = owner.__enter__()
        held = broker.snapshot(cancelled=check)
        require(held['usage']['cpu_slots'] == 2 and len(held['leases']) == 1
                and held['leases'][0] == lease.record and lease.request.cpu_slots == 2,
                'The actual retained resource lease does not account for both CPU slots.')
        evidence.update(status='HELD', held=held)
        yield lease
    except BaseException as error:
        first = error
    finally:
        if lease is not None:
            try:
                held_after = broker.snapshot()
                require(held_after['usage']['cpu_slots'] == 2 and len(held_after['leases']) == 1
                        and held_after['leases'][0] == lease.record,
                        'The CPU reservation was released before native-family settlement.')
                evidence['held_after_command_settlement'] = held_after
            except BaseException as error:
                first = retain(first, error, 'Retained CPU lease readback also failed')
            try:
                owner.__exit__(None, None, None)
            except BaseException as error:
                first = retain(first, error, 'CPU reservation release also failed')
            try:
                released = broker.snapshot()
                require(released['usage']['cpu_slots'] == 0 and not released['leases'],
                        'The completed owned CPU reservation did not release cleanly.')
                evidence.update(status='RELEASED_AFTER_COMMAND_SCOPE', after=released)
            except BaseException as error:
                first = retain(first, error, 'Released CPU accounting also failed')
        if first is not None:
            evidence['error'] = error_record(first)
            raise first


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, error, label):
    return models._retain(first, error, label)


def error_record(error):
    return dict(type=type(error).__name__, message=str(error),
                notes=list(getattr(error, '__notes__', ())))


def checked_json(raw, maximum=MAX_JSON):
    require(len(raw) <= maximum, 'JSON exceeds its finite byte allowance.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=producer.unique)


def file_row(path, maximum):
    path = producer.plain(path)
    size = path.stat().st_size
    require(0 <= size <= maximum, 'A retained evidence file exceeds its finite bound.')
    return dict(bytes=size, sha256=producer.digest(path))


def binding(product, control_commit):
    require((models.PRODUCT_COMMIT, models.PRODUCT_TREE, models.PRODUCT_SOURCE) == CONSUMER,
            'Model and inference consumers must select the same compiled source.')
    admitted = models._admit(product, control_commit)
    for name in ('qualify_res02_omnivoice_cpu_inference.py',
                 'res02_omnivoice_cpu_inference_worker.py',
                 'res02_omnivoice_cpu_phases.py',
                 'res02_omnivoice_cpu_affinity.py'):
        reader.checked_source(admitted.control, HERE / name)
    return admitted


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def artifact_location(value):
    row = urllib.parse.urlsplit(value)
    host = (row.hostname or '').lower()
    require(row.scheme == 'https' and not row.username and not row.password
            and row.port in (None, 443) and not row.fragment
            and (host.endswith('.blob.core.windows.net')
                 or host.endswith('.actions.githubusercontent.com')),
            'The artifact redirect left the admitted HTTPS blob hosts.')
    return value


class ArtifactClient:
    """A token is used only at literal GitHub API URLs; never on blob requests."""
    def __init__(self, token, deadline, opener=None):
        require(type(token) is str and token and '\r' not in token and '\n' not in token,
                'An explicit Actions read token is required.')
        self.token, self.deadline = token, deadline
        self.opener = opener or urllib.request.build_opener(NoRedirect)

    def check(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError('The original artifact acquisition exceeded its deadline.')

    def response(self, path, archive=False):
        require(re.fullmatch(r'/actions/(?:runs/\d+(?:/attempts/\d+|/artifacts\?per_page=100)?'
                             r'|artifacts/\d+(?:/zip)?)', path),
                'Only fixed repository Actions resources are admitted.')
        self.check()
        url = 'https://api.github.com/repos/' + REPOSITORY + path
        request = urllib.request.Request(url, headers={
            'Authorization': 'Bearer ' + self.token, 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28', 'Accept-Encoding': 'identity'})
        try:
            response = self.opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            code = error.code
            location = error.headers.get('Location', '') if archive else ''
            error.close()
            if not archive or code not in (301, 302, 303, 307, 308):
                raise RuntimeError('The fixed GitHub API request failed with HTTP ' + str(code)) from None
            target = artifact_location(location)
            self.check()
            try:
                response = self.opener.open(urllib.request.Request(target,
                    headers={'Accept-Encoding': 'identity'}), timeout=30)
            except urllib.error.HTTPError as error:
                code = error.code
                error.close()
                raise RuntimeError('The original artifact body failed with HTTP ' + str(code)) from None
            # NoRedirect also prevents forwarding the signed URL to another host.
            if response.geturl() != target:
                response.close()
                raise ValueError('The artifact body unexpectedly redirected.')
        if response.status != 200 or response.headers.get('Content-Encoding', 'identity') != 'identity':
            response.close()
            raise ValueError('Expected a complete unencoded original response.')
        return response

    def json(self, path):
        with producer.closing_primary(self.response(path)) as incoming:
            data = bytearray()
            while True:
                self.check()
                part = incoming.read(min(65536, MAX_JSON + 1 - len(data)))
                if not part:
                    break
                data.extend(part)
                require(len(data) <= MAX_JSON, 'Actions metadata exceeded its finite bound.')
        return checked_json(bytes(data))

    def download(self, artifact, destination):
        expected_size = artifact['size_in_bytes']
        checksum = artifact['digest'].removeprefix('sha256:')
        count, hashed = 0, sha256()
        with producer.closing_primary(self.response(
                '/actions/artifacts/' + str(artifact['id']) + '/zip', archive=True)) as incoming:
            with producer.closing_primary(Path(destination).open('xb')) as output:
                while True:
                    self.check()
                    block = incoming.read(min(1024**2, expected_size + 1 - count))
                    if not block:
                        break
                    count += len(block)
                    require(count <= expected_size, 'The artifact ZIP exceeds authenticated metadata.')
                    output.write(block)
                    hashed.update(block)
                output.flush()
                os.fsync(output.fileno())
        require(count == expected_size and hashed.hexdigest() == checksum,
                'Original ZIP bytes differ from authenticated Actions metadata.')
        return dict(bytes=count, sha256=hashed.hexdigest(), authenticated_metadata=True)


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
    run = client.json('/actions/runs/' + str(PRODUCER_RUN))
    producer.write_json(output / 'api-run-original.json', run)
    validate_run(run)
    attempt = client.json('/actions/runs/' + str(PRODUCER_RUN)
                          + '/attempts/' + str(PRODUCER_ATTEMPT))
    producer.write_json(output / 'api-run-attempt.json', attempt)
    validate_run(attempt)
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
    producer.write_json(output / 'producer-api.json', dict(run=run, attempt=attempt, artifact=actual))
    raw = output / 'producer-original.zip'
    receipt = client.download(actual, raw)
    # Fail if a concurrent rerun replaced the run's current attempt.
    after = client.json('/actions/runs/' + str(PRODUCER_RUN))
    producer.write_json(output / 'api-run-after.json', after)
    validate_run(after)
    return raw, dict(run=PRODUCER_RUN, attempt=PRODUCER_ATTEMPT, head=PRODUCER_HEAD,
                    branch=PRODUCER_BRANCH, artifact=actual, archive=receipt)


def extract_artifact(path, destination, archive_row, *, admitted, check=lambda: False):
    expected = {key: archive_row[key] for key in ('bytes', 'sha256')}
    require(type(expected['bytes']) is int and 0 < expected['bytes'] <= MAX_ZIP
            and type(expected['sha256']) is str
            and re.fullmatch('[0-9a-f]{64}', expected['sha256']) is not None,
            'Only the authenticated original ZIP may be extracted.')
    streams = {}
    # Hash, read and revalidate one retained original snapshot. In particular,
    # ZipFile must not reopen an unheld pathname after authentication.
    with held_files(admitted, {'original-zip': (path, expected)}, check,
                    readers=streams) as archive_use:
        result = _extract_members(streams['original-zip'], destination, check)
    result['archive_use'] = archive_use
    return result


def _extract_members(stream, destination, check, *, prefix=None, selected_names=None):
    destination.mkdir(exist_ok=False)
    prefix = PREFIX if prefix is None else prefix
    selected_names = SELECTED if selected_names is None else selected_names
    expected = {prefix + name: name for name in selected_names}
    seen, inventory, selected, declared = set(), {}, {}, 0
    with producer.closing_primary(zipfile.ZipFile(stream)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= 4096, 'The original artifact has too many entries.')
        for item in entries:
            check()
            # ZipInfo normalizes Windows separators and truncates NULs.
            # Admit the original central-directory spelling before using any
            # normalized member identity or reading its local header/payload.
            require(item.orig_filename == item.filename and len(item.orig_filename) <= 512,
                    'The original artifact has normalized or oversized member spelling.')
            name = producer.member_name(item.orig_filename).as_posix()
            require(len(name.split('/')) <= 12, 'An artifact member is too deeply nested.')
            key = name.casefold()
            mode = (item.external_attr >> 16) & 0xffff
            require(key not in seen and not item.flag_bits & 1
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR),
                    'The original artifact has an aliased, linked or unsupported member.')
            seen.add(key)
            declared += item.file_size
            require(0 <= item.file_size <= MAX_DLL and declared <= MAX_EXPANDED,
                    'The original artifact exceeds its finite expansion bound.')
            if item.is_dir():
                require(item.file_size == 0, 'A directory carries unexpected artifact bytes.')
                continue
            require(not stat.S_ISDIR(mode), 'A file member claims directory metadata.')
            relative = expected.get(name)
            if relative is not None and not relative.endswith('.dll'):
                require(item.file_size <= MAX_JSON, 'A selected producer receipt is oversized.')
            target = destination / relative if relative is not None else None
            if target is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
            count, hashed = 0, sha256()
            with ExitStack() as held:
                incoming = held.enter_context(producer.closing_primary(archive.open(item)))
                output = held.enter_context(producer.closing_primary(target.open('xb'))) if target else None
                while block := incoming.read(1024**2):
                    check()
                    count += len(block)
                    require(count <= item.file_size, 'Actual expanded bytes exceed the declared member.')
                    hashed.update(block)
                    if output is not None:
                        output.write(block)
                require(count == item.file_size, 'The original member is truncated.')
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
            row = dict(bytes=count, sha256=hashed.hexdigest(), crc_verified=True)
            inventory[name] = row
            if relative is not None:
                selected[relative] = row
    require(set(selected) == set(selected_names), 'The fixed complete producer evidence inventory is missing.')
    # Every original file was read to EOF, validating its CRC; only fixed members
    # were written. In particular no archived layout EXE is ever extracted/run.
    return dict(members=inventory, selected=selected, expanded_bytes=declared,
                extracted_layout_executable=False)


def source_tuple(row, expected):
    require(type(row) is dict and (row.get('commit'), row.get('tree')) == expected[:2]
            and type(row.get('files')) is dict and row['files'],
            'The original receipt has another committed source identity.')


def validate_affinity_derivative(package, row, qualification, artifact, native):
    """Require the actual fixed derivative and both native count witnesses."""
    definition = affinity.definition()
    original = row['source']
    require(original['files'].get(definition['changed_path']) == definition['original_git_blob']
            and type(original.get('bytes')) is int,
            'The derivative original header or source-byte inventory changed.')
    files = dict(original['files'])
    files[definition['changed_path']] = definition['derived_git_blob']
    expected = dict(kind=definition['kind'], variant=definition['variant'],
                    upstream_commit=definition['upstream_commit'],
                    upstream_tree=definition['upstream_tree'], definition=definition,
                    files=files,
                    bytes=original['bytes'] + definition['derived']['bytes'] - definition['original']['bytes'])
    require(qualification.get('derivative') == definition
            and row.get('derivative') == expected
            and producer.read_json(package / 'source-derivative.json', MAX_JSON) == expected,
            'The exact one-header derivative identity differs from the qualified source.')
    for filename, expected_row in (
            ('backend-original.h', definition['original']),
            ('backend-affinity.h', definition['derived']),
            ('backend-affinity.patch', definition['patch'])):
        require(file_row(package / filename, 128 * 1024) == expected_row,
                'The original/derived header or exact patch bytes changed.')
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
    return dict(derivative=expected, native_affinity=count)


def validate_producer(directory):
    qualification = producer.read_json(directory / 'qualification.json', MAX_JSON)
    require(qualification.get('schema') == 1
            and qualification.get('kind') == 'res02-omnivoice-third-party-cpu-producer'
            and qualification.get('status') == 'THIRD_PARTY_BUILD_AND_NATIVE_ABI_PASS'
            and qualification.get('binary_reproducibility') == 'MATCH'
            and all(qualification.get(key) == 'NOT_RUN' for key in (
                'application_build_install', 'model_inference', 'product_profile_admission', 'listening')),
            'The actual producer did not qualify its two native CPU artifacts.')
    source = qualification['source']
    source_tuple(source['control'], (PRODUCER_HEAD, PRODUCER_TREE))
    source_tuple(source['product'], PRODUCER_PRODUCT)
    lock = producer.read_json(producer.LOCK_PATH)
    require(qualification.get('source_lock') == lock
            and qualification.get('source_lock_sha256') == producer.digest(producer.LOCK_PATH),
            'The original upstream/tool source lock differs from the fixed producer.')
    for name in ('upstream', 'ggml'):
        source_tuple(qualification[name], (lock[name]['commit'], lock[name]['tree']))
    rows = qualification.get('builds')
    require(type(rows) is list and len(rows) == 2, 'Both independent original builds are required.')
    admitted = {}
    for label, row in zip(('build-a', 'build-b'), rows):
        require(row.get('name') == label
                and producer.read_json(directory / (label + '-receipt.json'), MAX_JSON) == row,
                'The original build receipt differs from the complete qualification.')
        for name, lock_key in (('source', 'upstream'), ('ggml', 'ggml')):
            source_tuple(row[name], (lock[lock_key]['commit'], lock[lock_key]['tree']))
        package = directory / label
        observed = file_row(package / 'libomnivoice.dll', MAX_DLL)
        require(observed == row.get('artifact'), 'The original DLL bytes differ from its own build receipt.')
        require((observed['bytes'], observed['sha256']) == OBSERVED_DLL,
                'The original DLL bytes differ from the observed qualified runtime identity.')
        image = inspect_file(package / 'libomnivoice.dll', exports=True)
        require_runtime(image)
        require(image == row.get('image')
                and image == producer.read_json(package / 'pe-observation.json', MAX_JSON),
                'Actual PE exports or dependencies differ from the original observation.')
        layout = verify_layout(producer.read_json(package / 'abi-layout.json', 65536))
        native = producer.read_json(package / 'native-abi.json', MAX_JSON)
        require(native == row.get('native') and native.get('result') == 'NATIVE_ABI_PASS'
                and native.get('runtime') == image and native.get('layout') == layout
                and native.get('version') == lock['upstream']['version']
                and native.get('model_inference') == 'NOT_RUN',
                'The actual original C layout/native ABI observation differs.')
        derivative = validate_affinity_derivative(package, row, qualification, observed, native)
        admitted[label] = dict(artifact=observed, image=image, layout=layout, native=native,
                               **derivative)
    require(admitted['build-a']['artifact'] == admitted['build-b']['artifact'],
            'The actual two original DLL builds do not reproduce identical bytes.')
    return dict(status='AUTHENTICATED_PRODUCER_ARTIFACT_OBSERVED', builds=admitted,
                selected_build='build-a', qualification_only=True, product_runtime_admission=False)


@contextmanager
def held_files(admitted, rows, check, *, verify=lambda: None, readers=None):
    """Retain original native readers through the caller and final source checks."""
    held, first, entered = ExitStack(), None, False
    record = dict(status='HOLDING', before={}, after={})
    try:
        for name, (path, row) in rows.items():
            stream = admitted.setup._hold(held, path, row, check)
            if readers is not None:
                readers[name] = stream
            record['before'][name] = dict(row)
        entered = True
        yield record
    except BaseException as error:
        first = error
    finally:
        if entered:
            for name, (path, row) in rows.items():
                try:
                    admitted.setup._hold(held, path, row, check)
                    record['after'][name] = dict(row)
                except BaseException as error:
                    first = retain(first, error, 'Input post-verification failed: ' + name)
            try:
                verify()
            except BaseException as error:
                first = retain(first, error, 'Artifact/source post-verification also failed')
        try:
            held.close()
        except BaseException as error:
            first = retain(first, error, 'Input ownership release also failed')
    record['status'] = 'FAIL' if first else 'VERIFIED'
    if first is not None:
        raise first


def owned_command(arguments, *, output, label, watch, seconds, check, helpers=None):
    """Use the exact qualified product family runner; a pending owner stays held."""
    if helpers is None:
        from carr_library.audio.capture_process import run_process, wait_for_cleanup
        from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
        helpers = run_process, wait_for_cleanup, AudioBudget, AudioCleanupPending
    run, settle, budget_type, pending_type = helpers
    require(type(seconds) is int and 1 <= seconds <= 600, 'Keep the native child deadline at most 600 seconds.')
    require(re.fullmatch('[a-z0-9-]+', label), 'Choose a fixed diagnostic command label.')
    started, first, result = time.monotonic(), None, None
    row = dict(argv=list(arguments), status='RUNNING', timeout_seconds=seconds,
               owned_family_cleanup='NOT_CONFIRMED', diagnostics='NOT_RETURNED')
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ('GH_READ_TOKEN', 'GITHUB_TOKEN', 'ACTIONS_RUNTIME_TOKEN')}
    environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                       OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    try:
        result = run(arguments, owned_tree=True, allow_failure=True, env=environment,
            cwd=str(output), cancelled=check, watch=tuple(watch),
            budget=budget_type(timeout=seconds, max_output_bytes=16 * 1024**2,
                max_log_bytes=MAX_LOG, reserve_disk_bytes=512 * 1024**2, threads=1))
        row['owned_family_cleanup'] = 'SETTLED'
    except pending_type as error:
        first = error.__cause__ or error
        event = error.cleanup_owner.quiescent_event
        while True:
            try:
                if event.is_set():
                    break
                settle(error)
                if not event.is_set():
                    # Keep every observation and fallback wait inside the
                    # retained-owner boundary, including repeated interrupts.
                    # A command/job deadline is not a settlement witness.
                    event.wait(.25)
            except BaseException as secondary:
                first = retain(first, secondary, 'Owned child cleanup wait also reported')
        row['owned_family_cleanup'] = 'SETTLED_AFTER_PENDING'
        first = retain(first, error, 'Native family initially required retained cleanup')
    except BaseException as error:
        # A failure is never promoted into a synthetic settlement receipt.
        first = error
    if result is not None:
        if result.returncode != 0:
            first = retain(first, RuntimeError(label + ' exited with status ' + str(result.returncode)),
                           'Native command also failed')
        row.update(exit_code=result.returncode, elapsed_seconds=result.elapsed,
                   diagnostics='ACTUAL_COMPLETE_CAPTURED_STREAMS')
        for key in ('stdout', 'stderr'):
            try:
                raw = getattr(result, key)
                require(type(raw) is bytes and len(raw) <= MAX_LOG, 'Captured native diagnostics exceed their bound.')
                path = output / (label + '.' + key + '.log')
                with producer.closing_primary(path.open('xb')) as stream:
                    stream.write(raw)
                row[key] = dict(path=path.name, bytes=len(raw), sha256=sha256(raw).hexdigest())
            except BaseException as error:
                first = retain(first, error, 'Native ' + key + ' evidence also failed')
    try:
        row['controller_elapsed_seconds'] = time.monotonic() - started
    except BaseException as error:
        first = retain(first, error, 'Command clock also failed')
    row['status'] = 'FAIL' if first else 'PASS'
    if first:
        row['error'] = error_record(first)
    try:
        producer.write_json(output / (label + '-command.json'), row)
    except BaseException as error:
        first = retain(first, error, 'Native command receipt also failed')
    if first is not None:
        raise first
    return result, row


def file_owned_command(arguments, *, output, label, watch, seconds, check, helpers=None, cpu_slots=1):
    """Retain actual native streams even when the bounded inference times out.

    This uses the same explicit file handles and start/stop owners as the
    reviewed producer Commands. The qualified product's stop_owned_process
    settles its family before returning or propagating an interrupt; an
    explicit pending owner is retained here until its real quiescent event.
    Only this consumer's inference call selects file-backed diagnostics.
    """
    from carr_library.audio.capture_process import ProcessResult
    from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError
    if helpers is None:
        from carr_library.audio.capture_process import (
            start_owned_process, stop_owned_process, wait_for_cleanup)
        from carr_library.audio.capture_types import AudioCleanupPending
        helpers = start_owned_process, stop_owned_process, wait_for_cleanup, AudioCleanupPending
    start, stop, settle, pending_type = helpers
    require(type(cpu_slots) is int and cpu_slots in (1, 2), 'Choose the declared one- or two-CPU case.')
    require(type(seconds) is int and 1 <= seconds <= 600,
            'Keep the native child deadline at most 600 seconds.')
    require(type(label) is str and re.fullmatch('[a-z0-9-]+', label),
            'Choose a fixed diagnostic command label.')
    require(isinstance(arguments, (list, tuple)) and arguments
            and all(type(item) is str and '\x00' not in item for item in arguments)
            and Path(arguments[0]).is_absolute(), 'Use an absolute explicit native argument vector.')
    output = producer.plain(output, directory=True)
    budget = AudioBudget(timeout=seconds, max_output_bytes=16 * 1024**2,
        max_log_bytes=MAX_LOG, reserve_disk_bytes=512 * 1024**2, threads=cpu_slots)
    watched = tuple(Path(path) for path in watch)
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ('GH_READ_TOKEN', 'GITHUB_TOKEN', 'ACTIONS_RUNTIME_TOKEN')}
    environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                       OMP_NUM_THREADS=str(cpu_slots), OPENBLAS_NUM_THREADS=str(cpu_slots), MKL_NUM_THREADS=str(cpu_slots))
    paths = {key: output / (label + '.' + key + '.log') for key in ('stdout', 'stderr')}
    streams, final_identity, observations, captured = {}, {}, {}, {}
    process, first, code, elapsed = None, None, None, None
    started = time.monotonic()
    row = dict(argv=list(arguments), status='RUNNING', timeout_seconds=seconds,
               owned_family_cleanup='NOT_STARTED', diagnostics='NOT_RETURNED',
               log_owner='EXCLUSIVE_FILES_HELD_THROUGH_NATIVE_FAMILY_SCOPE')

    def identity(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def settle_pending(error):
        nonlocal first
        first = retain(first, error.__cause__ or error, 'Native family initially required retained cleanup')
        event = error.cleanup_owner.quiescent_event
        while True:
            try:
                if event.is_set():
                    break
                settle(error)
                if not event.is_set():
                    event.wait(.25)
            except BaseException as secondary:
                first = retain(first, secondary, 'Owned child cleanup wait also reported')
        row['owned_family_cleanup'] = 'SETTLED_AFTER_PENDING'
        first = retain(first, error, 'Retained native cleanup completed')

    def guard():
        # Preserve the exact previous run_process cancellation, time, log,
        # watched-output, staging-file and free-disk allowances.
        if check():
            raise AudioCancelled('Audio operation cancelled; incomplete output discarded.')
        if any(os.fstat(stream.fileno()).st_size > budget.max_log_bytes
               for stream in streams.values()):
            raise AudioError('Audio worker exceeded its diagnostic output budget.')
        if time.monotonic() - started > budget.timeout:
            raise AudioError('Audio worker exceeded its time allowance; completed chunks remain reusable.')
        total, count, pending = 0, 0, list(watched)
        while pending:
            path = pending.pop()
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise AudioError('Audio worker output is not a regular file.')
            if stat.S_ISDIR(info.st_mode):
                with os.scandir(path) as entries:
                    for entry in entries:
                        count += 1
                        if count > budget.max_staging_files:
                            raise AudioError('Audio worker exceeded its staging file budget.')
                        pending.append(Path(entry.path))
                continue
            if not stat.S_ISREG(info.st_mode):
                raise AudioError('Audio worker output is not a regular file.')
            total += info.st_size
            if total > budget.max_output_bytes:
                raise AudioError('Audio worker exceeded its output disk budget.')
        if watched and shutil.disk_usage(watched[0].parent).free < budget.reserve_disk_bytes:
            raise AudioError('Audio render stopped to preserve the configured free disk reserve.')

    try:
        guard()
        for key, path in paths.items():
            streams[key] = path.open('xb')
        process = start(arguments, cwd=output, env=environment,
                        stdout=streams['stdout'], stderr=streams['stderr'])
        row.update(pid=process.pid, owned_family_cleanup='NOT_CONFIRMED')
        while True:
            code = process.poll()
            guard()  # Also required when a fast child exits before the first poll.
            if code is not None:
                break
            time.sleep(.05)
        if code != 0:
            raise RuntimeError(label + ' exited with status ' + str(code))
    except pending_type as error:
        settle_pending(error)
    except BaseException as error:
        first = retain(first, error, 'Native command also failed')
    finally:
        if process is not None:
            try:
                require(stop(process) is True, 'The exact native owner did not confirm settlement.')
                row['owned_family_cleanup'] = 'SETTLED'
            except pending_type as error:
                settle_pending(error)
            except BaseException as error:
                # The exact qualified stop wrapper settles before an interrupt
                # escapes. Keep the error; never invent a successful command.
                first = retain(first, error, 'Native family cleanup also reported')
        # These are the original file handles supplied at native acquisition.
        # No log observation or file release precedes the owner boundary above.
        for key, stream in streams.items():
            try:
                stream.flush()
                os.fsync(stream.fileno())
                final_identity[key] = identity(os.fstat(stream.fileno()))
            except BaseException as error:
                first = retain(first, error, 'Native ' + key + ' durability also failed')
        for key, stream in reversed(tuple(streams.items())):
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, 'Native ' + key + ' close also failed')
        try:
            elapsed = time.monotonic() - started
        except BaseException as error:
            first = retain(first, error, 'Command clock also failed')

    # Use the reviewed producer's stable original-file observer. It reports
    # the complete hash/size and at most 256 KiB literal UTF-8 or base64 per
    # stream, retaining larger bounded originals in the existing artifact.
    for key, path in paths.items():
        if key not in streams:
            observations[key] = dict(path=path.name, content_status='NOT_CREATED_BY_THIS_COMMAND')
            continue
        try:
            closed_identity = identity(path.stat())
            require(key in final_identity and closed_identity[:3] == final_identity[key][:3],
                    'A native diagnostic pathname no longer identifies the acquired stream.')
            # Windows may finalize last-write metadata on the last writer close.
            # Preserve the acquired file ID/size, then bind the settled metadata.
            final_identity[key] = closed_identity
            observed = producer.command_log_observation(path)
            require(identity(path.stat()) == final_identity[key],
                    'The original native diagnostic changed during observation.')
            require(observed['bytes'] <= budget.max_log_bytes,
                    'Captured native diagnostics exceed their unchanged bound.')
            observations[key] = observed
            row[key] = {name: observed[name] for name in ('path', 'bytes', 'sha256')}
            if first is None:
                with producer.closing_primary(path.open('rb')) as stream:
                    require(identity(os.fstat(stream.fileno())) == final_identity[key],
                            'The admitted native diagnostic changed before result decoding.')
                    raw = stream.read(budget.max_log_bytes + 1)
                    require(len(raw) == observed['bytes'] and sha256(raw).hexdigest() == observed['sha256']
                            and identity(os.fstat(stream.fileno())) == final_identity[key],
                            'The actual native result differs from its retained diagnostic.')
                require(identity(path.stat()) == final_identity[key],
                        'The admitted native diagnostic pathname changed after decoding.')
                captured[key] = raw
        except BaseException as error:
            observations[key] = dict(path=path.name, content_status='OBSERVATION_FAILED',
                                     error=error_record(error))
            first = retain(first, error, 'Native ' + key + ' evidence also failed')
    if first is None:
        try:
            require(row['owned_family_cleanup'] == 'SETTLED' and code == 0
                    and set(captured) == {'stdout', 'stderr'},
                    'The native command lacks its complete settled original result.')
        except BaseException as error:
            first = error
    if cpu_slots == 2:
        try:
            row['cpu_configuration'] = observe_two_cpu_log(observations.get('stderr'), completed=first is None)
        except BaseException as error:
            row['cpu_configuration'] = dict(status='NOT_CONFIRMED', error=error_record(error))
            first = retain(first, error, 'Actual two-CPU native evidence also failed')
    row.update(declared_cpu_slots=cpu_slots, audio_budget_threads=budget.threads,
               thread_environment={name: environment[name] for name in CPU_ENVIRONMENT},
               exit_code=code, elapsed_seconds=elapsed, controller_elapsed_seconds=elapsed,
               status='FAIL' if first else 'PASS',
               diagnostics='ACTUAL_ORIGINAL_FILE_OBSERVATIONS', streams=observations)
    if first is not None:
        row['error'] = error_record(first)
    try:
        producer.write_json(output / (label + '-command.json'), row)
    except BaseException as error:
        first = retain(first, error, 'Native command receipt also failed')
        row.update(status='FAIL', error=error_record(first))
    try:
        print('OMNI_NATIVE_COMMAND_DIAGNOSTIC ' +
              json.dumps(row, ensure_ascii=True, sort_keys=True), flush=True)
    except BaseException as error:
        first = retain(first, error, 'Native primary diagnostic emission also failed')
    if first is not None:
        raise first
    return ProcessResult(captured['stdout'], captured['stderr'], elapsed, code), row


def observed_inference(arguments, *, output, target, check, observation, cpu_slots=1):
    """Inspect durable worker phases only after the existing owner has settled."""
    first, result, command = None, None, None
    phase_log = output / 'omnivoice-phase.log'
    try:
        result, command = file_owned_command(arguments, output=output,
            label='omnivoice-inference', watch=(target, phase_log), seconds=600, check=check,
            **({'cpu_slots': 2} if cpu_slots == 2 else {}))
    except BaseException as error:
        first = error
    try:
        actual = phases.observe(phase_log)
        observation.update(actual)
        producer.write_json(output / 'omnivoice-phase-observation.json', actual)
        print('OMNI_NATIVE_PHASES ' + json.dumps(actual, ensure_ascii=True, sort_keys=True), flush=True)
        if first is None:
            require(actual['completed'] is True,
                    'The successful native command lacks its completed phase observation.')
    except BaseException as error:
        first = retain(first, error, 'Durable native phase observation also failed')
    if first is not None:
        raise first
    return result, command


def prepare_media(admitted, work, output, check):
    from carr_library.audio import runtime
    archive = work / 'ffmpeg-original.zip'
    row = dict(url=runtime.FFMPEG_ARCHIVE_URL, bytes=runtime.FFMPEG_ARCHIVE_BYTES,
               sha256=runtime.FFMPEG_ARCHIVE_SHA256)
    # Exact existing fixed public release download and existing safe extraction.
    producer.download(row, archive, deadline=time.monotonic() + 600)
    path = admitted.product / 'carr-library/packaging/prepare_ffmpeg_runtime.py'
    reader.checked_source(admitted.product, path)
    setup = models._load(path, '_res02_cpu_existing_ffmpeg_setup')
    directory = work / 'ffmpeg'
    setup.prepare(archive, directory, verify_native=False)
    before = runtime.verify_runtime(directory)
    selected = directory / 'ffmpeg.exe'
    result, command = owned_command([sys.executable, '-I', '-B', '-X', 'utf8',
        str(path), '--archive', str(archive), '--destination', str(directory), '--verify-native'],
        output=output, label='ffmpeg-native', watch=(), seconds=180, check=check)
    actual = runtime.verify_runtime(directory)
    require(actual.get('native_validation', {}).get('status') == 'PASS',
            'The pinned FFmpeg package did not pass its actual native observation.')
    producer.write_json(output / 'ffmpeg-runtime.json', actual)
    return selected, runtime.FFMPEG_WINDOWS_SHA256


def verify_child(receipt, artifacts, reference, request, pcm, *, cpu_slots=1, cpu_observation=None):
    require(type(cpu_slots) is int and cpu_slots in (1, 2), 'Use the explicit CPU observation.')
    require(type(receipt) is dict and receipt.get('status') == 'NATIVE_CPU_INFERENCE_PASS'
            and receipt.get('runtime_admission') == 'NOT_GRANTED_BY_THIS_OBSERVATION'
            and receipt.get('application_build_install') == 'NOT_RUN'
            and receipt.get('registered_product_adapter') == 'NOT_RUN'
            and receipt.get('reader') == 'NOT_RUN' and receipt.get('listening') == 'NOT_RUN',
            'A complete bounded native inference observation is required.')
    inputs = receipt.get('inputs', {})
    require(inputs == receipt.get('inputs_after')
            and inputs.get('runtime') == artifacts['builds']['build-a']['artifact']
            and inputs.get('reference') == reference and inputs.get('request') == request
            and inputs.get('models') == {role: {key: row[key] for key in ('bytes', 'sha256')}
                                        for role, row in models.model_rows().items()},
            'Actual child inputs differ from the parent-held identities.')
    output = receipt.get('output', {})
    require(all(output.get(key) == pcm[key] for key in ('bytes', 'sha256'))
            and receipt.get('language') == 'uk'
            and receipt.get('native_declared_language_count') == 646
            and receipt.get('cpu_budget', {}).get('slots') == cpu_slots
            and type(receipt.get('seconds')) in (int, float)
            and math.isfinite(receipt['seconds']) and 0 <= receipt['seconds'] <= 600,
            'Actual PCM, native language or CPU/time observation differs.')
    native = receipt.get('native_abi', {})
    require(native.get('result') == 'NATIVE_ABI_PASS'
            and native.get('runtime') == artifacts['builds']['build-a']['image']
            and native.get('layout') == artifacts['builds']['build-a']['layout'],
            'The new owned child did not repeat the same actual native ABI/PE observation.')
    if cpu_slots == 2:
        budget = validate_two_cpu_budget(receipt.get('cpu_budget'))
        require(receipt.get('cpu_budget_after') == budget and type(cpu_observation) is dict
                and cpu_observation.get('status') == 'OBSERVED_CONFIGURED_TWO'
                and cpu_observation.get('before') == cpu_observation.get('after') == budget
                and cpu_observation.get('native_configured_threads') == 2,
                'The two-CPU receipt lacks matching actual affinity and native thread observations.')
    return receipt


def qualify(args):
    require(args.accept_personal_noncommercial_public is True,
            'Explicit personal/noncommercial public model and authored-reference selection is required.')
    require(sys.platform == 'win32' and sys.maxsize > 2**32 and sys.version_info[:3] == (3, 11, 18),
            'Use the pinned Windows x64 CPython 3.11.18 controller.')
    cpu_slots = getattr(args, 'cpu_slots', 1)
    require(type(cpu_slots) is int and cpu_slots in (1, 2), 'Choose the explicit one- or two-CPU case.')
    admitted = binding(args.product, args.control_commit)
    check = models._budget(3600, lambda: False)
    work = producer.new_directory(args.work, (admitted.product, admitted.control))
    output = producer.new_directory(args.output, (admitted.product, admitted.control, work))
    report = dict(schema=1, status='FAIL', kind='res02-fixed-cpu-inference-qualification',
        source=admitted.source, original_producer=dict(run=PRODUCER_RUN, attempt=PRODUCER_ATTEMPT,
            commit=PRODUCER_HEAD, product=PRODUCER_PRODUCT),
        application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED',
        product_adapter='NOT_RUN', reader='NOT_RUN', nvda='NOT_RUN',
        physical_playback='NOT_RUN', listening='NOT_RUN', private_recording_input=False,
        selection='explicit-personal-noncommercial-public-download', python=sys.version,
        hardware_configuration=dict(cpu_slots=cpu_slots, timeout_seconds=600,
            comparison='EXPLICIT_TWO_CPU_COUNTERPART' if cpu_slots == 2 else 'ORIGINAL_ONE_CPU'))
    first, started = None, time.monotonic()
    try:
        token = os.environ.pop('GH_READ_TOKEN', '')
        client = ArtifactClient(token, time.monotonic() + 600)
        archive, report['producer_api'] = acquire_artifact(client, output)
        reference = None
        if cpu_slots == 2:
            reference, report['public_reference'] = acquire_reference(client, output, admitted=admitted, check=check)
        del client, token
        directory = output / 'original-producer'
        report['archive_inventory'] = extract_artifact(
            archive, directory, report['producer_api']['archive'], admitted=admitted, check=check)
        report['producer_observation'] = validate_producer(directory)
        # These are the original authenticated receipt values, admitted and
        # recomputed before any model acquisition or candidate DLL invocation.
        original_native = dict(schema=1, producer_run=PRODUCER_RUN,
            producer_head=PRODUCER_HEAD, producer_tree=PRODUCER_TREE,
            artifact=report['producer_api']['artifact'],
            builds={label: dict(artifact=row['artifact'], native_abi=row['native'],
                                native_affinity=row['native_affinity'])
                    for label, row in report['producer_observation']['builds'].items()})
        producer.write_json(output / 'original-producer-native-observations.json', original_native)
        print('OMNI_ORIGINAL_PRODUCER_OBSERVATIONS ' +
              json.dumps(original_native, ensure_ascii=True, sort_keys=True), flush=True)
        model_directory = work / 'public-models'
        report['model_preparation'] = models.prepare(model_directory, product=admitted.product,
            control_commit=args.control_commit, accept_personal_noncommercial_public=True,
            seconds=1800, cancelled=check)
        if cpu_slots == 1:
            ffmpeg, ffmpeg_sha = prepare_media(admitted, work, output, check)
            from carr_library.application import LibraryApp
            app = LibraryApp(work / 'synthetic-reference-library')
            reference, report['public_reference'] = reader.public_reference(
                app, work, output, admitted.product, ffmpeg, ffmpeg_sha, check)
        reference_row = file_row(reference, 2 * 1024**2)
        request = dict(transcript=reader.REFERENCE_TEXT, text=TEXT, language='uk')
        request_path = output / 'public-request.json'
        producer.write_json(request_path, request)
        request_row = file_row(request_path, 16000)
        if cpu_slots == 2:
            require(reference_row == dict(zip(('bytes', 'sha256'), REFERENCE_WAV))
                    and request_row == dict(zip(('bytes', 'sha256'), REFERENCE_REQUEST)),
                    'The counterpart changed the original WAV or serialized request.')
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
                    str(HERE / 'res02_omnivoice_cpu_inference_worker.py'),
                    '--dll', str(package / 'libomnivoice.dll'), '--models', str(model_directory),
                    '--reference', str(reference), '--layout', str(package / 'abi-layout.json'),
                    '--output', str(target),
                    '--dll-sha256', native_before['builds']['build-a']['artifact']['sha256'],
                    '--reference-sha256', reference_row['sha256'],
                    '--request-file', str(request_path), '--request-sha256', request_row['sha256'],
                    '--seconds', '600', '--phase-log', str(output / 'omnivoice-phase.log')]
                report['native_phases'] = {}
                if cpu_slots == 2:
                    arguments.extend(['--cpu-slots', '2'])
                    report['cpu_resource_accounting'] = {}
                    with two_cpu_resources(work / 'two-cpu-resources', check=check,
                            evidence=report['cpu_resource_accounting']) as lease:
                        def checked_lease():
                            if check():
                                return True
                            lease.checkpoint()
                            return False
                        result, report['native_command'] = observed_inference(arguments, output=output,
                            target=target, check=checked_lease, observation=report['native_phases'], cpu_slots=2)
                else:
                    result, report['native_command'] = observed_inference(arguments, output=output,
                        target=target, check=check, observation=report['native_phases'])
                native = checked_json(result.stdout)
                _, pcm = reader.pcm_snapshot(target, 24000, minimum_seconds=0, maximum_seconds=120)
                report['native_inference'] = verify_child(native, native_before, reference_row, request_row, pcm,
                    cpu_slots=cpu_slots, cpu_observation=report['native_command'].get('cpu_configuration'))
                report['pcm'] = pcm
        report['source_after'] = models._readmit(admitted)
        check()
        report['status'] = 'QUALIFICATION_CPU_INFERENCE_PASS'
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
    if first is not None:
        raise first
    return report



def resource_contract_verdict(raw):
    text = raw.decode('utf-8', 'strict')
    pattern = (r'^PASS: tests/operations/test_resources\.py: junit_passed=([1-9][0-9]*), '
               r'failed=0, skipped=0, pytest_exit=0, elapsed_seconds=([0-9]+\.[0-9]{2})\r?$')
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    require(len(matches) == 1
            and len(re.findall(r'^(?:PASS|FAIL): tests/operations/test_resources\.py:', text, flags=re.MULTILINE)) == 1,
            'Require the one complete historical resource-broker module without failures or skips.')
    return dict(module='tests/operations/test_resources.py', passed=int(matches[0][0]),
                failed=0, skipped=0, pytest_exit=0, elapsed_seconds=matches[0][1])


def resource_contracts(admitted, output):
    runner = admitted.product / 'carr-library/scripts/ci_check.py'
    suite = admitted.product / 'carr-library/tests/operations/test_resources.py'
    runner_source = reader.checked_source(admitted.product, runner)
    suite_source = reader.checked_source(admitted.product, suite)
    result, command = owned_command([sys.executable, '-I', '-B', '-X', 'utf8',
        str(runner), '--jobs', '1', 'tests/operations/test_resources.py'],
        output=output, label='historical-resource-broker-contracts', watch=(),
        seconds=600, check=lambda: False)
    verdict = resource_contract_verdict(result.stdout)
    return dict(source_product=CONSUMER, runner_source=runner_source, suite_source=suite_source,
                result=verdict, command=command, current_product_broker_claim='NOT_MADE')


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
        resource_evidence = resource_contracts(admitted, output)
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
    parser.add_argument('--cpu-slots', type=int, choices=(1, 2), default=1)
    args = parser.parse_args(argv)
    if args.action == 'plan':
        print(json.dumps(dict(status='PLAN_ONLY', producer_run=PRODUCER_RUN,
            producer_head=PRODUCER_HEAD, producer_attempt=PRODUCER_ATTEMPT,
            observed_artifact=OBSERVED_ARTIFACT, observed_runtime=OBSERVED_DLL,
            consumer=CONSUMER, models=models.plan(), native_inference='NOT_RUN',
            cpu_slots=args.cpu_slots, timeout_seconds=600,
            reference_reuse=REFERENCE_ARTIFACT if args.cpu_slots == 2 else 'EXISTING_PUBLIC_PIPER_PROCEDURE',
            application_build_install='NOT_RUN', product_runtime_admission='NOT_GRANTED'),
            ensure_ascii=True, indent=2))
        return 0
    if args.product is None or args.control_commit is None or args.output is None:
        parser.error('Choose the fixed product checkout, exact control commit and new external output.')
    if args.action == 'contracts':
        contracts(args)
    else:
        if args.work is None:
            parser.error('Native qualification requires a new external owned work directory.')
        qualify(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

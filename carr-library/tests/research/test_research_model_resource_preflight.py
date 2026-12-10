"""Synthetic host/pointer observations only; no model, real network or resource setup."""
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts import research_model_resource_preflight as gate


SOURCE = 'a' * 40
CAMPAIGN = 'b' * 64
MOUNT = '31 24 0:27 / /sys/fs/cgroup rw - cgroup2 cgroup rw\n'


def host(*, mode=0, platform='linux'):
    memory = gate.MEMORY_REQUIRED + 1024**3
    result = dict(platform=platform, observed_at='INERT_SYNTHETIC_OBSERVATION',
        disk=dict(path='/inert-resource', free_bytes=64 * 1024**3,
                  total_bytes=80 * 1024**3, used_bytes=16 * 1024**3))
    if platform == 'linux':
        result.update(meminfo_raw=('MemTotal: 67108864 kB\n'
            + 'MemAvailable: ' + str(memory // 1024) + ' kB\n'
            + 'CommitLimit: ' + str(memory // 1024) + ' kB\nCommitted_AS: 0 kB\n'),
            overcommit_memory_raw=str(mode) + '\n',
            cgroup=dict(version=2, membership_raw='0::/job\n', mountinfo_raw=MOUNT,
                controllers_raw='cpu memory pids\n', root='/sys/fs/cgroup', entries=[
                    dict(path='/sys/fs/cgroup/job', kind='OBSERVED',
                         maximum_raw='max\n', current_raw='0\n'),
                    dict(path='/sys/fs/cgroup', kind='GLOBAL_ROOT_WITHOUT_MEMORY_FILES',
                         maximum_raw=None, current_raw=None)]))
    else:
        result['memory_status_ex'] = dict(ullTotalPhys=64 * 1024**3, ullAvailPhys=memory,
            ullTotalPageFile=64 * 1024**3, ullAvailPageFile=memory)
    return result


def receipt(phase='before-acquisition'):
    snapshot = host()
    return dict(schema=gate.SCHEMA, status='PASS', source_commit=SOURCE,
        campaign_sha256=CAMPAIGN, cohort='regression-v1', phase=phase,
        policy=deepcopy(gate.POLICY), resource=deepcopy(gate.RESOURCE),
        inference_calls=0, weight_downloads=0, retries=0, host_settings_changed=False,
        metadata_requests=1 if phase == 'before-acquisition' else 0,
        pointer_sha256=sha256(gate.POINTER).hexdigest(), pointer_bytes=len(gate.POINTER),
        host=snapshot, assessment=gate.assess_host(snapshot, acquired=phase == 'before-load'))


def verify(value, pointer=gate.POINTER, phase='before-acquisition'):
    return gate.verify_receipt(value, pointer, source=SOURCE, campaign_sha256=CAMPAIGN,
                               cohort='regression-v1', phase=phase)


@pytest.mark.parametrize('platform', ['linux', 'win32'])
def test_exact_fixed_memory_and_available_disk_boundaries(platform):
    value = host(platform=platform)
    required = gate.MEMORY_REQUIRED
    if platform == 'linux':
        value['meminfo_raw'] = ('MemTotal: 67108864 kB\nMemAvailable: ' + str(required // 1024)
            + ' kB\nCommitLimit: ' + str(required // 1024) + ' kB\nCommitted_AS: 0 kB\n')
        value['overcommit_memory_raw'] = '2\n'
    else:
        value['memory_status_ex'].update(ullAvailPhys=required, ullAvailPageFile=required)
    disk = gate.WEIGHT_BYTES + gate.RUNTIME_ARCHIVE_BYTES[platform] + gate.DISK_MARGIN
    value['disk'].update(free_bytes=disk, used_bytes=0, total_bytes=disk)
    assert gate.assess_host(value)['status'] == 'PASS'
    value['disk']['free_bytes'] -= 1
    assert gate.assess_host(value)['checks']['disk_headroom'] is False


@pytest.mark.parametrize('mode', [0, 1, 2])
def test_linux_commit_is_observed_in_all_modes_and_hard_only_in_mode_two(mode):
    value = host(mode=mode)
    value['meminfo_raw'] += ''
    value['meminfo_raw'] = value['meminfo_raw'].replace('Committed_AS: 0 kB', 'Committed_AS: 67108864 kB')
    result = gate.assess_host(value)
    assert result['commit_available_bytes'] < 0
    assert result['overcommit_memory'] == mode
    assert result['commit_hard_gate'] is (mode == 2)
    assert result['status'] == ('FAIL' if mode == 2 else 'PASS')


@pytest.mark.parametrize('field', ['ullAvailPhys', 'ullAvailPageFile'])
def test_windows_total_memory_cannot_substitute_for_available_headroom(field):
    value = host(platform='win32')
    value['memory_status_ex'][field] = gate.MEMORY_REQUIRED - 1
    assert gate.assess_host(value)['status'] == 'FAIL'


@pytest.mark.parametrize('field,value', [('ullAvailPhys', None), ('ullAvailPhys', True),
    ('ullAvailPageFile', -1), ('ullAvailPageFile', '999999999999')])
def test_windows_unavailable_or_invalid_counters_fail_closed(field, value):
    snapshot = host(platform='win32')
    snapshot['memory_status_ex'][field] = value
    with pytest.raises(gate.PreflightError):
        gate.assess_host(snapshot)


@pytest.mark.parametrize('mutation', ['missing', 'duplicate', 'unknown-units', 'unknown-mode',
    'physical-short', 'zero-total'])
def test_linux_counter_failures_cannot_become_unlimited_or_total_ram(mutation):
    value = host()
    if mutation == 'missing':
        value['meminfo_raw'] = '\n'.join(line for line in value['meminfo_raw'].splitlines()
                                        if not line.startswith('MemAvailable:'))
    elif mutation == 'duplicate':
        value['meminfo_raw'] += 'CommitLimit: 1 kB\n'
    elif mutation == 'unknown-units':
        value['meminfo_raw'] = value['meminfo_raw'].replace(' kB', ' MB')
    elif mutation == 'unknown-mode':
        value['overcommit_memory_raw'] = '3\n'
    elif mutation == 'zero-total':
        value['meminfo_raw'] = value['meminfo_raw'].replace('MemTotal: 67108864 kB', 'MemTotal: 0 kB')
    else:
        value['meminfo_raw'] = value['meminfo_raw'].replace(
            'MemAvailable: ' + str((gate.MEMORY_REQUIRED + 1024**3) // 1024),
            'MemAvailable: ' + str(gate.MEMORY_REQUIRED // 1024 - 1))
        assert gate.assess_host(value)['status'] == 'FAIL'
        return
    with pytest.raises(gate.PreflightError):
        gate.assess_host(value)


def test_finite_parent_cgroup_remaining_limit_controls_an_unlimited_child():
    value = host()
    cg = value['cgroup']
    cg['membership_raw'] = '0::/parent/job\n'
    cg['entries'][0]['path'] = '/sys/fs/cgroup/parent/job'
    cg['entries'].insert(1, dict(path='/sys/fs/cgroup/parent', kind='OBSERVED',
        maximum_raw=str(gate.MEMORY_REQUIRED + 1000) + '\n', current_raw='1000\n'))
    assert gate.assess_host(value)['status'] == 'PASS'
    cg['entries'][1]['current_raw'] = '1001\n'
    result = gate.assess_host(value)
    assert result['status'] == 'FAIL'
    assert result['cgroup']['remaining_bytes'] == gate.MEMORY_REQUIRED - 1
    cg['entries'][1]['current_raw'] = str(2 * gate.MEMORY_REQUIRED)
    assert gate.assess_host(value)['cgroup']['remaining_bytes'] < 0


@pytest.mark.parametrize('mutation', ['missing-child-limit', 'fake-unlimited-child', 'omitted-parent',
    'changed-root', 'unavailable-controller', 'hidden-mount-parent', 'duplicate-membership'])
def test_unknown_cgroup_state_cannot_mean_unlimited(mutation):
    value = host()
    cg = value['cgroup']
    if mutation == 'missing-child-limit':
        cg['entries'][0]['maximum_raw'] = None
    elif mutation == 'fake-unlimited-child':
        cg['entries'][0].update(kind='GLOBAL_ROOT_WITHOUT_MEMORY_FILES', maximum_raw=None, current_raw=None)
    elif mutation == 'omitted-parent':
        cg['entries'].pop()
    elif mutation == 'changed-root':
        cg['root'] = '/sys/fs/cgroup/other'
    elif mutation == 'unavailable-controller':
        cg['controllers_raw'] = 'cpu pids\n'
    elif mutation == 'hidden-mount-parent':
        cg['mountinfo_raw'] = MOUNT.replace(' / /sys/', ' /hidden /sys/')
    else:
        cg['membership_raw'] += '0::/other\n'
    with pytest.raises((gate.PreflightError, KeyError, TypeError)):
        gate.assess_host(value)


def test_actual_counter_reader_distinguishes_known_global_root_from_missing_child():
    files = {'/proc/self/cgroup': '0::/job\n', '/proc/self/mountinfo': MOUNT,
        '/sys/fs/cgroup/cgroup.controllers': 'memory cpu\n',
        '/sys/fs/cgroup/job/memory.max': 'max\n', '/sys/fs/cgroup/job/memory.current': '0\n'}
    def reader(path):
        if path not in files:
            raise FileNotFoundError(path)
        return files[path]
    cg = gate.cgroup_snapshot(reader)
    assert gate.cgroup_remaining(cg) == {'state': 'KNOWN_UNLIMITED', 'remaining_bytes': None}
    del files['/sys/fs/cgroup/job/memory.max']
    with pytest.raises(gate.PreflightError, match='unavailable'):
        gate.cgroup_snapshot(reader)


@pytest.mark.parametrize('phase', ['before-acquisition', 'before-load'])
def test_receipt_recomputes_all_original_available_counters(phase):
    value = receipt(phase)
    assert verify(value, phase=phase)['status'] == 'PASS'
    value['host']['disk']['free_bytes'] = 0
    with pytest.raises(gate.PreflightError):
        verify(value, phase=phase)


@pytest.mark.parametrize('mutation', ['source', 'campaign', 'cohort', 'resource', 'policy', 'decision',
    'action', 'bool-action', 'pointer', 'phase', 'assessment', 'counter'])
def test_valid_hash_or_claimed_pass_does_not_override_a_changed_preflight(mutation):
    value = receipt()
    pointer = gate.POINTER
    if mutation == 'source': value['source_commit'] = 'c' * 40
    elif mutation == 'campaign': value['campaign_sha256'] = 'c' * 64
    elif mutation == 'cohort': value['cohort'] = 'regression-v2'
    elif mutation == 'resource': value['resource']['sha256'] = '0' * 64
    elif mutation == 'policy': value['policy']['workspace_reserve_bytes'] -= 1
    elif mutation == 'decision': value['status'] = 'STARTED'
    elif mutation == 'action': value['weight_downloads'] = 1
    elif mutation == 'bool-action': value['inference_calls'] = False
    elif mutation == 'pointer': pointer = gate.POINTER.replace(b'size ', b'size 1')
    elif mutation == 'phase': value['phase'] = 'before-load'
    elif mutation == 'assessment': value['assessment']['physical_available_bytes'] += 1
    else: value['host']['cgroup']['entries'][0]['maximum_raw'] = '1\n'
    with pytest.raises((gate.PreflightError, KeyError, TypeError)):
        verify(value, pointer)


class Response:
    status = 200
    def __init__(self, raw):
        self.body = io.BytesIO(raw)
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def geturl(self): return gate.POINTER_URL
    def read1(self, length): return self.body.read(length)


@pytest.mark.parametrize('body,success', [(gate.POINTER, True), (b'not a pointer', False),
    (gate.POINTER.replace(b'size ', b'size 1'), False), (b'x' * 10000, False)])
def test_metadata_transport_reads_once_and_retains_the_first_bounded_body(monkeypatch, tmp_path, body, success):
    calls = []
    response = Response(body)
    def opening(request, timeout):
        calls.append((request.full_url, timeout))
        return response
    monkeypatch.setattr(gate.urllib.request, 'build_opener',
                        lambda *handlers: SimpleNamespace(open=opening))
    target = tmp_path/'original-pointer.txt'
    if success:
        assert gate.fetch_pointer(target) == gate.POINTER
    else:
        with pytest.raises(gate.PreflightError):
            gate.fetch_pointer(target)
    assert calls == [(gate.POINTER_URL, 15)]
    assert target.read_bytes() == body[:2049]
    assert len(target.read_bytes()) <= 2049


def test_metadata_redirect_is_refused_before_any_alternate_request():
    with pytest.raises(gate.PreflightError, match='redirected'):
        gate.NoRedirect().redirect_request(None, None, 302, 'Found', {},
            'https://huggingface.co/resolve-not-the-pointer')


def test_host_failure_preserves_receipt_and_performs_no_metadata_or_weight_request(monkeypatch, tmp_path):
    output, destination = tmp_path/'evidence', tmp_path/'resource'
    output.mkdir(); destination.mkdir()
    snapshot = host()
    snapshot['disk']['free_bytes'] = 0
    monkeypatch.setattr(gate, 'host_snapshot', lambda _: snapshot)
    monkeypatch.setattr(gate.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=(SOURCE+'\n').encode()))
    def no_fetch(*args): raise AssertionError('No HTTP attempt is permitted after failed fit.')
    monkeypatch.setattr(gate, 'fetch_pointer', no_fetch)
    args = SimpleNamespace(source_commit=SOURCE, campaign_sha256=CAMPAIGN, cohort='regression-v1',
        output=str(output), destination=str(destination), phase='before-acquisition')
    assert gate.run(args) == 2
    value = json.loads((output/'resource-preflight.json').read_text())
    assert value['status'] == 'FAIL' and value['metadata_requests'] == 0
    assert value['inference_calls'] == value['weight_downloads'] == 0
    first = (output/'resource-preflight.json').read_bytes()
    with pytest.raises(gate.PreflightError, match='cannot be replaced'):
        gate.run(args)
    assert (output/'resource-preflight.json').read_bytes() == first


def test_before_load_reuses_the_original_pointer_without_a_second_request(monkeypatch, tmp_path):
    output, destination = tmp_path/'evidence', tmp_path/'resource'
    output.mkdir(); destination.mkdir()
    (output/'resource-preflight.json').write_text(gate.canonical(receipt()), encoding='utf-8')
    (output/'resource-lfs-pointer.txt').write_bytes(gate.POINTER)
    monkeypatch.setattr(gate, 'host_snapshot', lambda _: host())
    monkeypatch.setattr(gate.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=(SOURCE+'\n').encode()))
    def no_fetch(*args): raise AssertionError('The original pointer cannot be fetched again.')
    monkeypatch.setattr(gate, 'fetch_pointer', no_fetch)
    args = SimpleNamespace(source_commit=SOURCE, campaign_sha256=CAMPAIGN, cohort='regression-v1',
        output=str(output), destination=str(destination), phase='before-load')
    assert gate.run(args) == 0
    value = json.loads((output/'resource-preflight-before-load.json').read_text())
    assert verify(value, phase='before-load')['status'] == 'PASS'
    assert value['metadata_requests'] == value['inference_calls'] == value['weight_downloads'] == 0

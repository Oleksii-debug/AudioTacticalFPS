"""Synthetic contract tests, not physical GPU thermal qualification."""
from datetime import datetime, timedelta
from dataclasses import replace
import time
import sys

import pytest

from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
from carr_library.operations.models import ResourceCancelled, ResourceConflict, ResourceUnavailable
from carr_library.operations import thermal
from carr_library.operations.policy_backup import decode_policy
from carr_library.ui.operations_dialog import policy_fields, policy_from_fields
from carr_library.ui.operations_labels import task_text
import json


UUID = 'GPU-01234567-89ab-cdef-0123-456789abcdef'
POLICY = thermal.ThermalPolicy(UUID, 78)


def raw(now, value='50', uuid=UUID):
    return f'{uuid}, {value}, {now:%Y/%m/%d %H:%M:%S.%f}\n'.encode('ascii')


def test_driver_wire_exact_identity_and_current_query():
    now = datetime.now()
    assert thermal.parse_nvidia_sample(raw(now), POLICY, now=now) == 50
    assert thermal.parse_nvidia_sample(raw(now, value='50.25'), POLICY, now=now) == 50.25


@pytest.mark.parametrize('bad', [
    lambda now: raw(now, value='N/A'),
    lambda now: raw(now, uuid='GPU-11234567-89ab-cdef-0123-456789abcdef'),
    lambda now: raw(now - timedelta(seconds=20)),
    lambda now: raw(now + timedelta(seconds=20)),
    lambda now: raw(now, value='151'),
    lambda now: raw(now) + raw(now),
    lambda now: b'',
    lambda now: b'X' * 513,
])
def test_untrusted_or_stale_telemetry_refused(bad):
    now = datetime.now()
    with pytest.raises(thermal.ThermalError):
        thermal.parse_nvidia_sample(bad(now), POLICY, now=now)


@pytest.mark.parametrize('uuid,limit', [('', 78), (UUID, True), (UUID, 0),
                                         (UUID, 121), ('cuda:0', 78)])
def test_policy_is_explicit_and_bound(uuid, limit):
    with pytest.raises(ValueError):
        thermal.ThermalPolicy(uuid, limit)


def test_backward_compatible_saved_policy_and_native_fields():
    old = ResourceLimits()
    assert 'thermal' not in old.to_dict()
    assert ResourceLimits.from_dict(old.to_dict()) == old
    enabled = replace(old, thermal=POLICY)
    assert ResourceLimits.from_dict(enabled.to_dict()) == enabled
    assert decode_policy(json.dumps({'schema': 'carr-resource-policy/1',
                                    'limits': enabled.to_dict()})) == enabled
    fields = policy_fields(enabled)
    assert policy_from_fields(**fields, previous=enabled) == enabled
    fields['thermal_celsius'] = 0
    fields['thermal_uuid'] = ''
    assert policy_from_fields(**fields, previous=enabled) == old
    assert task_text('uk', 'Enter an exact NVIDIA GPU UUID and a temperature limit from 1 to 120 C.') != 'Enter an exact NVIDIA GPU UUID and a temperature limit from 1 to 120 C.'


@pytest.mark.parametrize('temperature', [78, 79, None])
def test_initial_thermal_failure_never_admits_or_leaks_lease(tmp_path, monkeypatch, temperature):
    def read(_):
        if temperature is None:
            raise thermal.ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.')
        return temperature
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', read)
    broker = ResourceBroker(tmp_path / 'runtime', limits=ResourceLimits(thermal=POLICY))
    with pytest.raises(ResourceUnavailable):
        with broker.reserve(ResourceRequest(), operation_id='thermal-initial'):
            pytest.fail('heavy work was admitted without safe telemetry')
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('next_value', [80, None])
def test_continuous_stop_latches_and_retains_lease_until_cleanup(tmp_path, monkeypatch, next_value):
    calls = []
    def read(_):
        calls.append(True)
        if len(calls) == 1:
            return 50
        if next_value is None:
            raise thermal.ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.')
        return next_value
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', read)
    monkeypatch.setattr(thermal, '_POLL_SECONDS', .01)
    broker = ResourceBroker(tmp_path / 'runtime', limits=ResourceLimits(thermal=POLICY))
    with broker.reserve(ResourceRequest(), operation_id='thermal-continuous') as lease:
        deadline = time.monotonic() + 2
        # The background poll must run even though the worker is not polling.
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(.005)
        while not lease.cancelled() and time.monotonic() < deadline:
            time.sleep(.005)
        assert len(calls) >= 2 and lease.cancelled()
        assert len(broker.snapshot()['leases']) == 1
        with pytest.raises(ResourceCancelled, match='NVIDIA'):
            lease.checkpoint()
        with pytest.raises(ResourceConflict):
            broker.configure(ResourceLimits())
    assert broker.snapshot()['leases'] == []
    broker.configure(ResourceLimits())
    assert broker.limits.thermal is None


def test_overdue_monitor_fault_is_latched(monkeypatch):
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', lambda _: 50)
    monitor = thermal.ThermalMonitor(POLICY)
    monitor._sample()
    assert monitor.fault() is None
    monitor._sampled -= thermal._MAX_AGE_SECONDS + 1
    assert 'stale' in monitor.fault()
    monitor._sample()
    assert 'stale' in monitor.fault()


def test_disabled_policy_never_calls_hardware(tmp_path, monkeypatch):
    def unexpected(_):
        pytest.fail('disabled thermal policy queried a driver')
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', unexpected)
    broker = ResourceBroker(tmp_path / 'runtime')
    with broker.reserve(ResourceRequest(), operation_id='disabled') as lease:
        assert not lease.cancelled()
        lease.checkpoint()


def test_overdue_observation_cannot_be_replaced_without_consumer_poll(monkeypatch):
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', lambda _: 50)
    monitor = thermal.ThermalMonitor(POLICY)
    monitor._sample()
    monitor._sampled -= thermal._MAX_AGE_SECONDS + 1
    monitor._sample()
    assert 'stale' in monitor.fault()


def test_driver_query_uses_owned_bounded_process_and_explicit_environment(monkeypatch):
    from pathlib import Path
    from carr_library.audio import capture_process
    monkeypatch.setenv('THERMAL_TEST_PRIVATE_TOKEN', 'must-not-inherit')
    monkeypatch.setattr(thermal, '_driver_tool', lambda: Path(sys.executable))
    def run(args, **kwargs):
        assert args == [sys.executable, '--id=' + UUID,
                        '--query-gpu=uuid,temperature.gpu,timestamp',
                        '--format=csv,noheader,nounits']
        assert kwargs['owned_tree'] is True
        assert kwargs['budget'].timeout == thermal._QUERY_TIMEOUT
        assert kwargs['budget'].max_log_bytes == 1024
        assert 'THERMAL_TEST_PRIVATE_TOKEN' not in kwargs['env']
        return capture_process.ProcessResult(raw(datetime.now()), b'', .01)
    monkeypatch.setattr(capture_process, 'run_process', run)
    assert thermal.read_nvidia_temperature(POLICY) == 50


def test_thermal_stop_cleans_actual_owned_worker_before_lease_release(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    from carr_library.audio.capture_types import AudioBudget, AudioCancelled
    marker = tmp_path / 'worker-started'
    accepted = tmp_path / 'accepted-checkpoint'
    accepted.write_bytes(b'accepted')
    monkeypatch.setattr(thermal, 'read_nvidia_temperature',
                        lambda _: 80 if marker.exists() else 50)
    monkeypatch.setattr(thermal, '_POLL_SECONDS', .01)
    broker = ResourceBroker(tmp_path / 'runtime', limits=ResourceLimits(thermal=POLICY))
    original = capture_process._close_owned_family
    cleaned = []
    def close(process):
        assert len(broker.snapshot()['leases']) == 1
        result = original(process)
        assert result is True and process._carr_family_quiescent
        cleaned.append(True)
        return result
    monkeypatch.setattr(capture_process, '_close_owned_family', close)
    with broker.reserve(ResourceRequest(), operation_id='actual-worker') as lease:
        with pytest.raises(AudioCancelled):
            capture_process.run_process([sys.executable, '-c',
                'import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text("started"); time.sleep(30)',
                str(marker)], budget=AudioBudget(timeout=10), cancelled=lease.cancelled,
                owned_tree=True)
        assert marker.exists() and cleaned and lease.cancelled()
        assert len(broker.snapshot()['leases']) == 1
    assert broker.snapshot()['leases'] == []
    assert accepted.read_bytes() == b'accepted'

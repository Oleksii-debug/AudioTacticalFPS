"""Final content reads retain owned Stop state without caller reentry."""
from types import SimpleNamespace
import time

import pytest

from carr_library.operations import ResourceBroker, ResourceRequest
from carr_library.operations import broker as broker_module
from carr_library.operations import thermal


def test_observed_stop_does_not_call_the_observer_and_retains_latched_stop(tmp_path):
    calls = []
    stop = [False]

    def observer():
        calls.append(True)
        return stop[0]

    broker = ResourceBroker(tmp_path / 'runtime')
    with broker.reserve(ResourceRequest(), operation_id='final-content', cancelled=observer) as lease:
        before = len(calls)
        assert not lease.observed_cancelled()
        assert len(calls) == before
        stop[0] = True
        assert lease.cancelled()
        before = len(calls)
        stop[0] = False
        assert lease.observed_cancelled()
        assert len(calls) == before
        assert [row['id'] for row in broker.snapshot()['leases']] == [lease.id]
    assert lease.observed_cancelled()
    assert not broker.snapshot()['leases']


def test_observed_stop_retains_execution_deadline_without_observer(tmp_path, monkeypatch):
    clock = [0.0]
    calls = []
    monkeypatch.setattr(broker_module, 'time', SimpleNamespace(
        monotonic=lambda: clock[0], sleep=time.sleep, time=time.time))
    broker = ResourceBroker(tmp_path / 'runtime')
    with broker.reserve(ResourceRequest(), operation_id='final-content', run_timeout=1,
                        cancelled=lambda: calls.append(True) or False) as lease:
        before = len(calls)
        assert not lease.observed_cancelled()
        clock[0] = 1.0
        assert lease.observed_cancelled()
        assert len(calls) == before
        assert [row['id'] for row in broker.snapshot()['leases']] == [lease.id]
    assert not broker.snapshot()['leases']


@pytest.mark.parametrize('fault', ['temperature', 'stale'])
def test_observed_stop_retains_cached_thermal_fault_without_driver_or_observer(
        tmp_path, monkeypatch, fault):
    # This validates cached-state propagation only, not a physical GPU.
    driver_calls, caller_calls = [], []
    temperature = [50]
    monkeypatch.setattr(thermal, 'read_nvidia_temperature',
                        lambda _: driver_calls.append(True) or temperature[0])
    policy = thermal.ThermalPolicy('GPU-12345678-1234-1234-1234-123456789abc', 78)
    monitor = thermal.ThermalMonitor(policy)
    monitor._sample()
    broker = ResourceBroker(tmp_path / 'runtime')
    with broker.reserve(ResourceRequest(), operation_id='final-content',
                        cancelled=lambda: caller_calls.append(True) or False) as lease:
        lease._thermal_monitor = monitor
        assert not lease.observed_cancelled()
        if fault == 'temperature':
            temperature[0] = 80
            monitor._sample()
        else:
            monitor._sampled -= thermal._MAX_AGE_SECONDS + 1
        before = len(driver_calls), len(caller_calls)
        assert lease.observed_cancelled()
        assert (len(driver_calls), len(caller_calls)) == before
        assert [row['id'] for row in broker.snapshot()['leases']] == [lease.id]
    assert not broker.snapshot()['leases']

"""Content authority with coincident timestamps and a pure final Stop query."""
import hashlib
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library import native_file_metadata
from carr_library.audio import jobs, production
from carr_library.audio.jobs import RenderCancelled
from carr_library.operations.broker import ResourceLease
from tests.audio import test_res03_retained_asset_review as retained
from tests.audio.test_res04_completed_output_set import change, make_output
from tests.audio.test_res04_stage_output_set import (
    stage_output, test_mutated_stage_never_reaches_native_rename as original_stage_case,
)


def equal_metadata(monkeypatch):
    """Keep real inode/size and first metadata; mutate real bytes as before."""
    original = jobs.file_identity
    timestamps = {}

    def identity(info):
        value = original(info)
        return timestamps.setdefault(value[:3], value)

    monkeypatch.setattr(jobs, 'file_identity', identity)
    monkeypatch.setattr(production, 'file_identity', identity)
    monkeypatch.setattr(retained, 'file_identity', identity)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 4242)
    monkeypatch.setattr(production, 'stream_change_time', lambda stream: 4242)


@pytest.mark.parametrize('boundary', ['earlier-input', 'output-during-input-review', 'complete-first-guard'])
def test_original_mutations_are_rejected_when_metadata_coincides(tmp_path, monkeypatch, boundary):
    equal_metadata(monkeypatch)
    if boundary == 'earlier-input':
        retained.test_earlier_input_changed_while_later_input_hashed(tmp_path, monkeypatch)
    elif boundary == 'output-during-input-review':
        def stage(root):
            directory = root / 'staged'
            directory.mkdir()
            output = directory / 'master.wav'
            retained.pcm(output, 3)
            _, snapshots = production._collect_output_records(directory, cancelled=lambda: False)
            return directory, output, snapshots
        monkeypatch.setattr(retained, 'stage', stage)
        retained.test_final_atomic_directory_boundary(tmp_path, monkeypatch, boundary)
    else:
        original_stage_case(tmp_path, monkeypatch, 'complete.json', 'overwrite', 'first_guard')


@pytest.mark.parametrize('kind', ['input', 'output'])
def test_last_observer_cannot_write_after_final_content_read(tmp_path, monkeypatch, kind):
    armed = changed = False
    reads = 0
    original = production._sha256_stream
    if kind == 'input':
        root, target, _, digests, identities = retained.fixture(tmp_path)
        count = len(digests)
    else:
        _, _, _, _, snapshots = stage_output(tmp_path)
        target, count = snapshots[0][0], len(snapshots)
    before = target.read_bytes()

    def observe():
        nonlocal changed
        if armed and not changed:
            change(target, 'overwrite')
            changed = True
        return False

    def read_then_arm(stream, size, **kwargs):
        nonlocal reads, armed
        result = original(stream, size, **kwargs)
        reads += 1
        if reads == count:
            armed = True
        return result

    if kind == 'input':
        check = retained.review(root, digests, identities, observe)
    else:
        check = lambda: production._verify_output_snapshots(snapshots, cancelled=observe)
    monkeypatch.setattr(production, '_sha256_stream', read_then_arm)
    check()
    assert armed and reads == count
    assert not changed, 'An external observer ran after the final content fence'
    assert target.read_bytes() == before


def test_publication_final_observer_cannot_publish_changed_bytes(tmp_path, monkeypatch):
    equal_metadata(monkeypatch)
    stage, output, _, _, snapshots = stage_output(tmp_path)
    target = snapshots[0][0]
    original = production._sha256_stream
    reads = 0
    changed = False

    def read_content(stream, size, **kwargs):
        nonlocal reads
        result = original(stream, size, **kwargs)
        reads += 1
        return result

    def observe():
        nonlocal changed
        if reads >= len(snapshots) and not changed:
            change(target, 'overwrite')
            changed = True
        return False

    monkeypatch.setattr(production, '_sha256_stream', read_content)
    with pytest.raises(RuntimeError, match='changed'):
        production._publish_verified_output(stage, output, snapshots,
            cancelled=observe, source_guard=lambda: None)
    assert changed and stage.is_dir() and not output.exists()


@pytest.mark.parametrize('kind', ['complete', 'book-source'])
def test_json_digest_binds_the_exact_decoded_bytes(tmp_path, monkeypatch, kind):
    equal_metadata(monkeypatch)
    plan, _ = make_output(tmp_path, 48000)
    provenance = {'source': 'accepted book part'}
    options = {}
    if kind == 'book-source':
        (tmp_path / 'book-source.json').write_text(json.dumps(provenance), encoding='utf-8')
        options['book_source'] = provenance
    target = tmp_path / (kind + '.json')
    original = production._read_json
    attempted = False

    def decode_then_change(path, *args, **kwargs):
        nonlocal attempted
        result = original(path, *args, **kwargs)
        if Path(path) == target:
            attempted = True
            change(target, 'overwrite')
        return result

    monkeypatch.setattr(production, '_read_json', decode_then_change)
    try:
        result = production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan, **options)
    except RuntimeError as error:
        assert 'changed' in str(error).lower()
        result = None
    assert attempted
    assert result is None, 'The decoded receipt was bound to bytes written after decoding'


@pytest.mark.parametrize('kind', ['input', 'output'])
@pytest.mark.parametrize('query', ['direct-event', 'explicit-pure'])
def test_final_content_read_stops_after_one_chunk(tmp_path, monkeypatch, kind, query):
    folder = tmp_path / ('assets' if kind == 'input' else 'stage')
    folder.mkdir()
    payload = folder / 'source.wav'
    data = b'a' * (2 * 1024 * 1024 + 17)
    payload.write_bytes(data)
    stopped = Event()
    observed = []

    def observer():
        observed.append(True)
        return False

    cancelled = stopped.is_set if query == 'direct-event' else observer
    options = {} if query == 'direct-event' else {'content_cancelled': stopped.is_set}
    if kind == 'input':
        check = production._verify_render_assets(tmp_path,
            {payload.name: hashlib.sha256(data).hexdigest()},
            {payload.name: jobs.file_identity(jobs.regular_file(payload))},
            cancelled=cancelled, **options)
    else:
        _, snapshots = production._collect_output_records(folder, cancelled=lambda: False)
        check = lambda: production._verify_output_snapshots(snapshots, cancelled=cancelled, **options)
    original = production._sha256_stream
    requests, observers_at_read = [], []

    def stop_after_read(stream, size, **kwargs):
        class Reader:
            def read(self, count):
                requests.append(count)
                observers_at_read.append(len(observed))
                value = stream.read(count)
                stopped.set()
                return value
        return original(Reader(), size, **kwargs)

    monkeypatch.setattr(production, '_sha256_stream', stop_after_read)
    with pytest.raises(RenderCancelled):
        check()
    assert stopped.is_set() and requests == [1024 * 1024]
    assert len(observed) == observers_at_read[-1]
    assert payload.read_bytes() == data


@pytest.mark.parametrize('kind', ['input', 'output'])
@pytest.mark.parametrize('failure', ['thermal-limit', 'stale-telemetry'])
def test_final_content_read_keeps_thermal_stop_without_observer(tmp_path, monkeypatch, kind, failure):
    """Real broker/file reads with synthetic telemetry; no physical GPU claim."""
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
    from carr_library.operations import thermal

    policy = thermal.ThermalPolicy('GPU-01234567-89ab-cdef-0123-456789abcdef', 78)
    monkeypatch.setattr(thermal, 'read_nvidia_temperature', lambda _: 50)
    # Keep this deterministic observation from being overwritten by a new
    # healthy synthetic sample; the monitor's real close still joins its thread.
    monkeypatch.setattr(thermal, '_POLL_SECONDS', 999)
    broker = ResourceBroker(tmp_path / 'broker', limits=ResourceLimits(thermal=policy))
    folder = tmp_path / ('assets' if kind == 'input' else 'stage')
    folder.mkdir()
    payload = folder / 'source.wav'
    data = b'a' * (2 * 1024 * 1024 + 17)
    payload.write_bytes(data)
    observed, requests, observers_at_read = [], [], []

    def observer():
        observed.append(True)
        return False

    with broker.reserve(ResourceRequest(), operation_id='final-content-thermal', cancelled=observer) as lease:
        pure = production._lease_content_query(lease, lambda: False)
        assert pure() is False
        if kind == 'input':
            check = production._verify_render_assets(tmp_path,
                {payload.name: hashlib.sha256(data).hexdigest()},
                {payload.name: jobs.file_identity(jobs.regular_file(payload))},
                cancelled=lease.cancelled, content_cancelled=pure)
        else:
            _, snapshots = production._collect_output_records(folder, cancelled=lambda: False)
            check = lambda: production._verify_output_snapshots(snapshots,
                cancelled=lease.cancelled, content_cancelled=pure)
        original = production._sha256_stream

        def stop_after_read(stream, size, **kwargs):
            class Reader:
                def read(self, count):
                    requests.append(count)
                    observers_at_read.append(len(observed))
                    value = stream.read(count)
                    if failure == 'thermal-limit':
                        lease._thermal_monitor._latch('Synthetic selected GPU thermal limit reached.')
                    else:
                        lease._thermal_monitor._sampled = (
                            production.time.monotonic() - thermal._MAX_AGE_SECONDS - 1)
                    return value
            return original(Reader(), size, **kwargs)

        monkeypatch.setattr(production, '_sha256_stream', stop_after_read)
        with pytest.raises(RenderCancelled):
            check()
        assert requests == [1024 * 1024]
        assert len(observed) == observers_at_read[-1], 'A callback ran inside the final content fence'
        assert pure() is True
        assert len(broker.snapshot()['leases']) == 1
    assert broker.snapshot()['leases'] == []
    assert payload.read_bytes() == data


@pytest.mark.parametrize('state', ['live', 'released', 'foreign-pid', 'latched-stop', 'expired', 'pure-stop', 'no-deadline'])
def test_pure_lease_query_preserves_existing_stop_states(monkeypatch, state):
    now = 106.0
    # Honest unit state only: this constructs no broker/native ownership.
    lease = ResourceLease.__new__(ResourceLease)
    lease._released, lease._pid, lease._stopped = False, os.getpid(), False
    lease._timeout, lease._started = 10.0, 100.0
    lease._thermal_monitor = None
    if state == 'released':
        lease._released = True
    elif state == 'foreign-pid':
        lease._pid += 1
    elif state == 'latched-stop':
        lease._stopped = True
    elif state == 'expired':
        lease._timeout = 5.0
    elif state == 'no-deadline':
        lease._timeout = None
        now = 1000000.0
    lease.cancelled = lambda: pytest.fail('The arbitrary lease observer ran in a content fence')
    monkeypatch.setattr(production.time, 'monotonic', lambda: now)
    query = production._lease_content_query(lease, lambda: state == 'pure-stop')
    assert query() is (state not in ('live', 'no-deadline'))


def test_legacy_lease_retains_explicit_pure_query_without_observer():
    stopped = Event()
    def unexpected():
        pytest.fail('A legacy observer/checkpoint was treated as a pure content query')
    lease = SimpleNamespace(cancelled=unexpected, checkpoint=unexpected)
    pure = stopped.is_set
    query = production._lease_content_query(lease, pure)
    assert query is pure and query() is False
    stopped.set()
    assert query() is True

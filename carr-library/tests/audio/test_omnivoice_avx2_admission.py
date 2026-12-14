"""Real broker ownership plus inert process/receipt boundaries; no model execution."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from types import SimpleNamespace
import threading
import wave

import pytest

from carr_library.audio import omnivoice_avx2 as adapter
from carr_library.audio import omnivoice_avx2_contract as native
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.operations import (
    ResourceBroker, ResourceLimits, ResourceRequest, ResourceCancelled,
    ResourceStateError, ResourceTimeout, ResourceUnavailable)


@pytest.fixture
def admitted(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    broker = ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=64 * 1024**2, min_free_disk_bytes=0))
    return SimpleNamespace(library_root=root), broker


def reserve(broker, **values):
    return broker.reserve(ResourceRequest(cpu_slots=values.pop('cpu_slots', 2),
        memory_bytes=values.pop('memory_bytes', broker.limits.memory_bytes), **values),
        operation_id='omnivoice-source-contract', timeout=0)


def test_borrowing_uses_exact_live_current_process_request_without_nested_reservation(admitted, monkeypatch):
    store, broker = admitted
    with reserve(broker) as lease:
        monkeypatch.setattr(broker, 'reserve', lambda *a, **k: pytest.fail('Nested resource reservation.'))
        stopped = adapter.borrowed_lease(store, lease, lambda: False)
        assert stopped() is False
        assert broker.snapshot()['leases'] == [lease.record]
        assert lease.record['owner_pid'] == os.getpid()
        assert broker.snapshot()['usage']['cpu_slots'] == 2
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('value', [None, object(), SimpleNamespace(cpu_slots=2)])
def test_plain_claim_is_not_live_native_resource_ownership(admitted, value):
    store, _ = admitted
    with pytest.raises(ResourceUnavailable, match='current admitted speech resource lease'):
        adapter.borrowed_lease(store, value, lambda: False)


@pytest.mark.parametrize('cpu,memory', [(1, None), (2, 0)])
def test_inadequate_shared_request_never_starts_native_work(admitted, cpu, memory):
    store, broker = admitted
    memory = broker.limits.memory_bytes if memory is None else memory
    with reserve(broker, cpu_slots=cpu, memory_bytes=memory) as lease:
        with pytest.raises(ResourceUnavailable, match='at least two CPU slots'):
            adapter.borrowed_lease(store, lease, lambda: False)


@pytest.mark.parametrize('change', ['library', 'policy', 'record'])
def test_actual_lease_cannot_authorize_another_library_or_unpublished_record(admitted, tmp_path, change):
    store, broker = admitted
    with reserve(broker) as lease:
        original_policy, original_record = broker.policy_path, deepcopy(lease.record)
        try:
            selected_store = store
            if change == 'library':
                other = tmp_path / 'other-library'
                other.mkdir()
                selected_store = SimpleNamespace(library_root=other)
            elif change == 'policy':
                broker.policy_path = broker.root / 'other-policy.json'
            else:
                lease.record['owner_pid'] += 1
            with pytest.raises(ResourceUnavailable):
                adapter.borrowed_lease(selected_store, lease, lambda: False)
        finally:
            broker.policy_path = original_policy
            lease.record.clear()
            lease.record.update(original_record)


def test_released_lease_is_not_reusable_even_with_same_record(admitted):
    store, broker = admitted
    with reserve(broker) as lease:
        callback = adapter.borrowed_lease(store, lease, lambda: False)
    with pytest.raises(ResourceStateError, match='not held'):
        callback()
    with pytest.raises(ResourceStateError, match='not held'):
        adapter.borrowed_lease(store, lease, lambda: False)


def test_nested_request_record_mutation_cannot_change_borrowed_authority(admitted):
    store, broker = admitted
    with reserve(broker) as lease:
        original = deepcopy(lease.record)
        callback = adapter.borrowed_lease(store, lease, lambda: False)
        try:
            lease.record['request']['cpu_slots'] = 1
            with pytest.raises(ResourceUnavailable, match='request changed'):
                callback()
        finally:
            lease.record.clear()
            lease.record.update(original)


def test_borrowed_callback_preserves_real_broker_stop_type(admitted):
    store, broker = admitted
    stopped = threading.Event()
    with broker.reserve(ResourceRequest(cpu_slots=2, memory_bytes=broker.limits.memory_bytes),
            operation_id='stop-omnivoice', cancelled=stopped.is_set, timeout=0) as lease:
        callback = adapter.borrowed_lease(store, lease, lambda: False)
        stopped.set()
        with pytest.raises(ResourceCancelled):
            callback()
        assert broker.snapshot()['leases'] == [lease.record]
    assert broker.snapshot()['leases'] == []


def test_pending_owned_tree_holds_actual_lease_through_positive_settlement(admitted, monkeypatch):
    store, broker = admitted
    owner = SimpleNamespace(quiescent_event=threading.Event())
    pending = AudioCleanupPending('Owned native child is still alive.', cleanup_owner=owner)
    first = RuntimeError('First native process failure.')
    attempts = []
    with reserve(broker) as lease:
        stopped = adapter.borrowed_lease(store, lease, lambda: False)
        def launch(command, **options):
            assert options['owned_tree'] is True
            assert options['cancelled'] is stopped
            raise pending from first
        def finish(value):
            assert value is pending
            lease.checkpoint()
            assert broker.snapshot()['leases'] == [lease.record]
            with pytest.raises(ResourceTimeout):
                with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='competitor', timeout=0):
                    pytest.fail('Live native cleanup released its CPU reservation.')
            attempts.append(len(attempts))
            if len(attempts) == 1:
                raise OSError('Secondary settlement observation.')
            owner.quiescent_event.set()
        monkeypatch.setattr(adapter, 'run_process', launch)
        monkeypatch.setattr(adapter, 'wait_for_cleanup', finish)
        with pytest.raises(RuntimeError) as raised:
            adapter.owned_call(['fixed-worker'], budget=AudioBudget(), cancelled=stopped,
                               cwd=store.library_root, env={})
        assert raised.value is first and owner.quiescent_event.is_set()
        assert len(attempts) == 2
        assert any('Secondary settlement observation' in note for note in first.__notes__)
        assert broker.snapshot()['leases'] == [lease.record]
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('error_type', [RuntimeError, InterruptedError, OSError, ValueError, KeyboardInterrupt])
def test_private_stage_cleanup_cannot_replace_first_error(tmp_path, monkeypatch, error_type):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import traceback

    first = error_type('First input failure.')
    actual = TemporaryDirectory(prefix='.fixture-', dir=tmp_path)
    marker = Path(actual.name) / 'synthetic-private-reference.wav'
    cleanup_error = PermissionError('Synthetic secondary cleanup failure: ' + str(marker))

    def fail_cleanup():
        raise cleanup_error

    monkeypatch.setattr(adapter, 'TemporaryDirectory',
        lambda **kwargs: SimpleNamespace(name=actual.name, cleanup=fail_cleanup))
    try:
        with pytest.raises(error_type) as raised:
            with adapter._private_stage(tmp_path, '.fixture-') as stage:
                assert stage == Path(actual.name)
                marker.write_bytes(b'synthetic private scratch')
                raise first
        assert raised.value is first
        assert str(marker) not in ''.join(traceback.format_exception(first))
        assert first.__notes__ == [
            'Private voice stage cleanup also failed; local cleanup is still required.']
        assert marker.read_bytes() == b'synthetic private scratch'
    finally:
        actual.cleanup()


def test_private_stage_cleanup_without_primary_is_not_silenced(tmp_path, monkeypatch):
    from tempfile import TemporaryDirectory

    actual = TemporaryDirectory(prefix='.fixture-', dir=tmp_path)
    failure = PermissionError('Synthetic cleanup failure without a primary error.')

    def fail_cleanup():
        raise failure

    monkeypatch.setattr(adapter, 'TemporaryDirectory',
        lambda **kwargs: SimpleNamespace(name=actual.name, cleanup=fail_cleanup))
    try:
        with pytest.raises(PermissionError) as raised:
            with adapter._private_stage(tmp_path, '.fixture-') as stage:
                (stage / 'synthetic-reference.wav').write_bytes(b'synthetic')
        assert raised.value is failure
    finally:
        actual.cleanup()


@pytest.fixture
def result(tmp_path):
    output = tmp_path / 'speech.wav'
    with wave.open(str(output), 'wb') as stream:
        stream.setparams((1, 2, native.RATE, 4, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x10' * 4)
    manifest = SimpleNamespace(files=((adapter.WAV, '1' * 64), (adapter.TRANSCRIPT, '2' * 64)))
    cpu = dict(slots=2, expected_native_threads=2, selected_mask=3, observed_mask=3,
        allowed_mask=255, system_mask=255, logical_processors=8,
        thread_environment={name: '2' for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')})
    capability = dict(schema=1, kind='windows-avx2-os-state', pid=123, processor_group=0,
        process_mask=3, process_mask_after=3, system_mask=255, system_mask_after=255,
        thread_mask_before=3, thread_mask_after=3,
        processors=[dict(bit=i, maximum_leaf=7, leaf1_ecx=native.REQUIRED_LEAF1,
                        leaf7_ebx=native.REQUIRED_LEAF7, xgetbv_called=True, xcr0=6) for i in (0, 1)])
    value = dict(schema=1, status='GENERATED', family=native.FAMILY,
        runtime=adapter.runtime_id(), language='uk', text_sha256=sha256('Тест.'.encode()).hexdigest(),
        reference_sha256='1' * 64, transcript_sha256='2' * 64,
        parameters={'steps': 8, 'guidance': 2., 'seed': 19, 'cpu_slots': 2},
        native_threads=2, native_version=native.VERSION,
        native_language_catalog=native.catalog.inventory_identity(),
        inputs_before=deepcopy(native.ASSETS), inputs_after=deepcopy(native.ASSETS),
        cpu_before=deepcopy(cpu), cpu_after=deepcopy(cpu), capability=capability,
        output=dict(bytes=output.stat().st_size, sha256=sha256(output.read_bytes()).hexdigest(),
                    frames=4, sample_rate=native.RATE, channels=1))
    return value, manifest, output


def inspect(result, raw=None):
    value, manifest, output = result
    if raw is None:
        raw = b'OMNIVOICE_AVX2_RESULT ' + json.dumps(value, ensure_ascii=True).encode()
    return adapter._worker_result(raw, manifest, 'uk', 'Тест.', output)


def test_exact_native_receipt_is_bound_to_actual_output_bytes_and_saved_request(result):
    assert inspect(result) == result[0]


@pytest.mark.parametrize('fault', [
    'schema', 'family', 'language', 'runtime', 'reference', 'transcript', 'text', 'seed',
    'thread-count', 'version', 'model-before', 'model-after', 'cpu-after',
    'guard', 'output-bytes', 'output-hash', 'output-frames', 'output-rate', 'output-channels',
])
def test_substituted_native_receipt_or_pcm_is_refused(result, fault):
    value, manifest, output = result
    direct = {'schema': ('schema', True), 'family': ('family', 'legacy'),
              'language': ('language', 'en'), 'runtime': ('runtime', '0' * 64),
              'reference': ('reference_sha256', '0' * 64), 'transcript': ('transcript_sha256', '0' * 64),
              'text': ('text_sha256', '0' * 64), 'thread-count': ('native_threads', 4),
              'version': ('native_version', 'another build')}
    if fault in direct:
        field, wrong = direct[fault]
        value[field] = wrong
    elif fault == 'seed':
        value['parameters']['seed'] = 20
    elif fault == 'model-before':
        value['inputs_before']['native/libomnivoice.dll']['sha256'] = '0' * 64
        value['inputs_after'] = deepcopy(value['inputs_before'])
    elif fault == 'model-after':
        value['inputs_after']['native/libomnivoice.dll']['sha256'] = '0' * 64
    elif fault == 'cpu-after':
        value['cpu_after']['selected_mask'] = 7
    elif fault == 'guard':
        value['capability']['processors'][1]['xcr0'] = 0
    else:
        field = {'output-bytes': 'bytes', 'output-hash': 'sha256', 'output-frames': 'frames',
                 'output-rate': 'sample_rate', 'output-channels': 'channels'}[fault]
        value['output'][field] = '0' * 64 if field == 'sha256' else 0
    with pytest.raises(ValueError):
        inspect(result)


@pytest.mark.parametrize('raw', [
    b'', b'OMNIVOICE_AVX2_RESULT {}\nOMNIVOICE_AVX2_RESULT {}\n',
    b'OMNIVOICE_AVX2_RESULT {"schema":1,"schema":1}',
    b'OMNIVOICE_AVX2_RESULT {"value":NaN}',
    b'OMNIVOICE_AVX2_RESULT ' + b'x' * 65537,
], ids=('missing', 'repeated-record', 'duplicate-field', 'nonfinite', 'oversized'))
def test_missing_duplicate_nonfinite_or_oversized_result_never_counts_as_success(result, raw):
    with pytest.raises(ValueError):
        inspect(result, raw)


@pytest.mark.parametrize('memory', [1, 1024, 32 * 1024**2, 64 * 1024**2 - 1])
def test_genuine_tiny_or_partial_memory_lease_cannot_admit_omnivoice(admitted, memory):
    store, broker = admitted
    with reserve(broker, memory_bytes=memory) as lease:
        assert broker.snapshot()['leases'] == [lease.record]
        lease.checkpoint()
        with pytest.raises(ResourceUnavailable, match='whole declared memory pool'):
            adapter.borrowed_lease(store, lease, lambda: False)
        assert broker.snapshot()['leases'] == [lease.record]
    assert broker.snapshot()['leases'] == []


def test_checkpoint_refuses_actual_policy_expansion_while_original_lease_stays_held(admitted):
    from dataclasses import replace
    store, broker = admitted
    with reserve(broker) as lease:
        checkpoint = adapter.borrowed_lease(store, lease, lambda: False)
        assert checkpoint() is False
        original_request = lease.request
        broker.configure(replace(broker.limits, memory_bytes=2 * original_request.memory_bytes))
        # The existing slot is genuinely live and valid under the larger
        # policy, but it no longer reserves the complete declared memory pool.
        lease.checkpoint()
        assert broker.snapshot()['leases'] == [lease.record]
        with pytest.raises(ResourceUnavailable, match='memory pool changed'):
            checkpoint()
        assert lease.request == original_request
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('fault', ['missing', 'count', 'count-float', 'ids', 'rows', 'source', 'extra'])
def test_native_result_requires_the_exact_complete_language_inventory_receipt(result, fault):
    value, _, _ = result
    if fault == 'missing':
        del value['native_language_catalog']
    elif fault == 'count':
        value['native_language_catalog']['count'] = 645
    elif fault == 'count-float':
        value['native_language_catalog']['count'] = 646.0
    elif fault == 'extra':
        value['native_language_catalog']['qualified_languages'] = ['uk', 'en']
    else:
        field = {'ids': 'ids_sha256', 'rows': 'rows_sha256', 'source': 'upstream_table_sha256'}[fault]
        value['native_language_catalog'][field] = '0' * 64
    with pytest.raises(ValueError, match='native result differs'):
        inspect(result)

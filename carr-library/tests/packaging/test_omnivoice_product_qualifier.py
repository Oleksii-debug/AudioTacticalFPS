"""Inert controller contracts; no native/product execution is claimed by these tests."""
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import threading
from types import SimpleNamespace
import wave

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/qualify_omnivoice_avx2_product.py'
SPEC = importlib.util.spec_from_file_location('reviewed_omnivoice_product_controller', SCRIPT)
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


@pytest.mark.parametrize('relative', ['', 'nested', '../'])
def test_input_source_and_output_alias_scopes_are_refused(tmp_path, relative):
    root = tmp_path / 'protected'
    root.mkdir()
    candidate = (root / relative).resolve()
    with pytest.raises(AssertionError, match='separate'):
        controller.independent_path(candidate, (root,))


def test_disjoint_fixed_locations_are_admitted_without_creating_paths(tmp_path):
    left, right = tmp_path / 'left', tmp_path / 'right'
    controller.independent_path(left, (right,))
    assert not left.exists() and not right.exists()


def test_bounded_public_input_rejects_real_hard_link(tmp_path):
    source = tmp_path / 'public.wav'
    source.write_bytes(b'fixed public input')
    alias = tmp_path / 'alias.wav'
    alias.hardlink_to(source)
    with pytest.raises(AssertionError, match='regular'):
        controller.bounded_bytes(source, 1024)
    assert source.read_bytes() == alias.read_bytes() == b'fixed public input'


def write_wave(path, *, channels=1, silent=False, truncate=False):
    samples = bytes(16 * channels) if silent else struct.pack('<h', 1000) * 8 * channels
    raw = io.BytesIO()
    with wave.open(raw, 'wb') as audio:
        audio.setparams((channels, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(samples)
    result = raw.getvalue()
    if truncate:
        result = result[:-2]
    path.write_bytes(result)
    return result


@pytest.mark.parametrize('channels', [1, 2])
def test_pcm_geometry_and_hash_come_from_the_same_real_bytes(tmp_path, channels):
    path = tmp_path / 'actual.wav'
    expected = write_wave(path, channels=channels)
    raw, facts = controller.pcm_snapshot(path, channels=channels)
    assert raw == expected
    assert facts == dict(bytes=len(expected), sha256=sha256(expected).hexdigest(),
                         frames=8, sample_rate=24000, channels=channels, sample_width=2)


@pytest.mark.parametrize('change', ['silent', 'truncated', 'wrong_channels'])
def test_silent_partial_or_wrong_geometry_pcm_cannot_pass(tmp_path, change):
    path = tmp_path / 'bad.wav'
    write_wave(path, silent=change == 'silent', truncate=change == 'truncated',
               channels=2 if change == 'wrong_channels' else 1)
    with pytest.raises(AssertionError):
        controller.pcm_snapshot(path)


def inert_observer():
    observer = controller.NativeObservation.__new__(controller.NativeObservation)
    observer.profile = lambda *args: None
    return observer


def test_evidence_failure_retains_exact_first_cancellation_and_restores_hooks(tmp_path):
    observer = inert_observer()
    first = InterruptedError('exact product cancellation')
    secondary = OSError('original output sink failed')
    def operation():
        raise first
    def retain(*args):
        raise secondary
    observer.retain = retain
    assert sys.getprofile() is None and threading.getprofile() is None
    with pytest.raises(InterruptedError) as raised:
        observer.invoke('cancelled', operation, tmp_path)
    assert raised.value is first
    assert any('original output sink failed' in note for note in first.__notes__)
    assert observer.retention_failure == repr(secondary)
    assert sys.getprofile() is None and threading.getprofile() is None
    with pytest.raises(AssertionError, match='evidence'):
        controller.require_observed_refusal(observer)


def test_successful_product_result_cannot_hide_missing_original_evidence(tmp_path):
    observer = inert_observer()
    first = OSError('native original stream write failed')
    def retain(*args):
        raise first
    observer.retain = retain
    with pytest.raises(OSError) as raised:
        observer.invoke('successful-api', lambda: 'product returned normally', tmp_path)
    assert raised.value is first
    assert sys.getprofile() is None and threading.getprofile() is None


def test_existing_profile_hook_is_preserved_when_observer_refuses(tmp_path):
    observer = inert_observer()
    sentinel = lambda *args: None
    sys.setprofile(sentinel)
    try:
        with pytest.raises(AssertionError, match='unused'):
            observer.invoke('refused', lambda: pytest.fail('Operation ran under an ambient hook.'), tmp_path)
        assert sys.getprofile() is sentinel
    finally:
        sys.setprofile(None)


@pytest.mark.parametrize('failure', [None, 'retained owner unsettled'])
def test_expected_product_refusal_does_not_make_observation_errors_a_pass(failure):
    observer = SimpleNamespace(retention_failure=failure, errors=[])
    if failure is None:
        controller.require_observed_refusal(observer)
        observer.errors.append({'type': 'ValueError', 'message': 'request observation failed'})
    with pytest.raises(AssertionError):
        controller.require_observed_refusal(observer)


def test_unsettled_native_owner_preserves_exact_binary_streams_and_refuses(tmp_path):
    class InertOwner:
        returncode = 9
        _job = object()
        _process = SimpleNamespace(hProcess=object(), hThread=object())
    observer = inert_observer()
    observer.job_type, observer.errors, observer.closed = InertOwner, [], {}
    observer.stop_observed = None
    stdout, stderr, request = b'\xff\x00original stdout\n', b'\x80original stderr\r\n', b'{"public":true}\n'
    observer.rows = [{
        'command': ['fixed-only'], 'budget': {'timeout': 600, 'threads': 2},
        'owned_tree': True, 'cwd': str(tmp_path), 'lease': {'id': 'real-lease-expected'},
        'limits': {'cpu_slots': 2}, 'request_raw': request,
        'buffers': {'stdout': bytearray(stdout), 'stderr': bytearray(stderr)},
        'process': InertOwner(), 'threads': (), 'result': None,
    }]
    with pytest.raises(AssertionError, match='positive'):
        observer.retain(tmp_path, 'failed-native')
    assert (tmp_path / 'failed-native-1-stdout.bin').read_bytes() == stdout
    assert (tmp_path / 'failed-native-1-stderr.bin').read_bytes() == stderr
    assert (tmp_path / 'failed-native-1-request.json').read_bytes() == request
    report = json.loads((tmp_path / 'failed-native-native.json').read_text(encoding='utf-8'))
    assert report['calls'][0]['settlement'] is None
    assert report['calls'][0]['process_exit'] == 9
    assert report['calls'][0]['stdout']['sha256'] == sha256(stdout).hexdigest()


@pytest.mark.parametrize('change', ['duplicate', 'exit', 'missing', 'status'])
def test_native_original_result_must_be_complete_and_successful(change):
    row = {'original_result_count': 1, 'process_exit': 0, 'native_result': {'status': 'GENERATED'}}
    if change == 'duplicate':
        row['original_result_count'] = 2
    elif change == 'exit':
        row['process_exit'] = 9
    elif change == 'missing':
        row.pop('native_result')
    else:
        row['native_result']['status'] = 'NOT_RUN'
    with pytest.raises(AssertionError, match='incomplete'):
        controller.require_calls({'calls': [row]}, 1)


def test_original_error_survives_final_evidence_inventory_failure(tmp_path):
    first = RuntimeError('exact native API failure')
    (tmp_path / 'unexpected-directory').mkdir()
    report = {'status': 'CURRENT_SOURCE_APPLICATION_PATH_PASS'}
    with pytest.raises(RuntimeError) as raised:
        controller.finish_report(tmp_path, report, first)
    assert raised.value is first
    result = json.loads((tmp_path / 'product-qualification.json').read_text(encoding='utf-8'))
    assert result['status'] == 'FAIL'
    assert result['error']['message'] == str(first)
    assert any('Evidence inventory also failed' in note for note in result['error']['notes'])


def test_git_identity_uses_actual_selected_worktree_despite_inherited_overrides(tmp_path, monkeypatch):
    import os
    import subprocess
    clean = {key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_')}
    clean.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                 GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    empty_hooks = tmp_path / 'empty-hooks'
    empty_hooks.mkdir()

    def command(root, *arguments):
        return subprocess.check_output(
            ['git', '-c', 'user.name=Inert qualifier fixture',
             '-c', 'user.email=qualifier@example.invalid', '-c', 'commit.gpgsign=false',
             '-c', 'core.hooksPath=' + str(empty_hooks), '-C', str(root), *arguments],
            text=True, encoding='utf-8', env=clean, timeout=15).strip()

    selected, foreign = tmp_path / 'selected', tmp_path / 'foreign'
    relative = 'carr-library/src/probe.py'
    for root, raw in ((selected, b'selected committed source\n'), (foreign, b'foreign committed source\n')):
        root.mkdir()
        command(root, 'init', '--quiet')
        path = root / relative
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
        command(root, 'add', '--', relative)
        command(root, 'commit', '--quiet', '--message=inert source identity fixture')
    expected = command(selected, 'rev-parse', 'HEAD')
    assert expected != command(foreign, 'rev-parse', 'HEAD')
    (selected / relative).write_bytes(b'actual selected dirty source\n')
    command(selected, 'config', '--local', 'core.worktree', str(foreign))
    overrides = {'GIT_DIR': str(foreign / '.git'), 'GIT_WORK_TREE': str(foreign),
                 'GIT_INDEX_FILE': str(foreign / '.git/index'), 'GIT_CONFIG_COUNT': '1',
                 'GIT_CONFIG_KEY_0': 'core.worktree', 'GIT_CONFIG_VALUE_0': str(foreign)}
    for name, value in overrides.items():
        monkeypatch.setenv(name, value)
    assert controller.git(selected, 'rev-parse', 'HEAD') == expected
    assert relative in controller.git(selected, 'status', '--porcelain=v1', '--untracked-files=all',
                                      '--ignored', '--', 'carr-library/src')
    assert {name: os.environ[name] for name in overrides} == overrides


@pytest.mark.parametrize('with_original_failure', [False, True])
def test_final_inventory_checks_stat_and_remaining_allowance_before_opening(tmp_path, monkeypatch,
                                                                          with_original_failure):
    from contextlib import contextmanager
    from carr_library.audio import jobs
    monkeypatch.setattr(controller, 'MAX_EVIDENCE_BYTES', 8)
    first_path, over_path = tmp_path / 'a.bin', tmp_path / 'b.bin'
    first_path.write_bytes(b'12345')
    over_path.write_bytes(b'6789')
    original_reader, opened, read_sizes = jobs.verified_reader, [], []

    @contextmanager
    def observed_reader(path, **arguments):
        opened.append(Path(path).name)
        assert Path(path) != over_path, 'Over-budget evidence was opened before its stat refusal.'
        with original_reader(path, **arguments) as stream:
            class BoundedRead:
                def read(self, size):
                    read_sizes.append(size)
                    return stream.read(size)
            yield BoundedRead()

    monkeypatch.setattr(jobs, 'verified_reader', observed_reader)
    first = RuntimeError('exact earlier native failure') if with_original_failure else None
    report = {'status': 'CURRENT_SOURCE_APPLICATION_PATH_PASS'}
    with pytest.raises(RuntimeError if first is not None else AssertionError) as raised:
        controller.finish_report(tmp_path, report, first)
    assert opened == ['a.bin'] and read_sizes == [6]
    if first is not None:
        assert raised.value is first
        assert any('Evidence inventory also failed' in note for note in first.__notes__)
    final = json.loads((tmp_path / 'product-qualification.json').read_text(encoding='utf-8'))
    assert final['status'] == 'FAIL'
    assert 'files' not in final
    assert first_path.read_bytes() == b'12345' and over_path.read_bytes() == b'6789'


def test_final_inventory_accepts_empty_original_streams_with_verified_exact_bytes(tmp_path):
    (tmp_path / 'empty-stderr.bin').write_bytes(b'')
    (tmp_path / 'original-stdout.bin').write_bytes(b'\xff\x00exact\r\n')
    report = {'status': 'CURRENT_SOURCE_APPLICATION_PATH_PASS'}
    controller.finish_report(tmp_path, report, None)
    final = json.loads((tmp_path / 'product-qualification.json').read_text(encoding='utf-8'))
    assert final['files'] == {
        'empty-stderr.bin': {'bytes': 0, 'sha256': sha256(b'').hexdigest()},
        'original-stdout.bin': {'bytes': 9, 'sha256': sha256(b'\xff\x00exact\r\n').hexdigest()},
    }


def test_final_inventory_file_count_is_bounded_before_any_payload_read(tmp_path, monkeypatch):
    from carr_library.audio import jobs
    for number in range(controller.MAX_EVIDENCE_FILES + 1):
        (tmp_path / ('original-' + str(number) + '.bin')).write_bytes(b'')

    def forbidden_reader(*args, **kwargs):
        pytest.fail('An over-count evidence inventory attempted a payload read.')

    monkeypatch.setattr(jobs, 'verified_reader', forbidden_reader)
    with pytest.raises(AssertionError, match='file allowance'):
        controller.finish_report(tmp_path, {'status': 'CURRENT_SOURCE_APPLICATION_PATH_PASS'}, None)
    final = json.loads((tmp_path / 'product-qualification.json').read_text(encoding='utf-8'))
    assert final['status'] == 'FAIL' and 'files' not in final


@pytest.mark.parametrize('stop', [False, True])
def test_actual_profile_events_observe_real_borrowed_lease_close_and_stop(tmp_path, monkeypatch, stop):
    """Only the OS process constructor is inert; real product/check/profile code runs."""
    import os
    import time
    from carr_library.audio import capture_process, omnivoice_avx2, windows_job
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
    from carr_library.runtime_settings import EngineProfileStore

    root = tmp_path / 'application'
    root.mkdir()
    limits = ResourceLimits(cpu_slots=2, memory_bytes=1024**2, disk_bytes=1024**2,
                            min_free_disk_bytes=0)
    broker = ResourceBroker.for_app(root, limits=limits)
    store = EngineProfileStore(root)
    worker = tmp_path / 'inert-worker.py'
    worker.write_bytes(b'# Inert profile-event boundary; never executed.\n')
    request_file = tmp_path / 'request.json'
    request_raw = b'{"inert_profile_fixture":true}\n'
    request_file.write_bytes(request_raw)
    output = tmp_path / 'evidence'
    output.mkdir()
    stop_event, clock, owners, leases = threading.Event(), [0.0], [], []
    stopped_before_wait = []
    original_stdout = b'' if stop else b'OMNIVOICE_AVX2_RESULT {"status":"GENERATED"}\n'
    original_stderr = b'inert original diagnostic\r\n'
    first = InterruptedError('exact selected-worker Stop fixture')

    class InertNativeOwner:
        def __init__(self, arguments, **kwargs):
            self.args = list(arguments)
            self.pid = 43117
            self.returncode = None
            self.stdin = None
            self.stdout = io.BytesIO(original_stdout)
            self.stderr = io.BytesIO(original_stderr)
            self._job = object()
            self._process = SimpleNamespace(hProcess=object(), hThread=object())
            owners.append(self)

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            if stop:
                stopped_before_wait.append(stop_event.is_set())
                clock[0] += 1
                assert len(stopped_before_wait) <= 3, 'The finite Stop callback did not run.'
                raise controller.subprocess.TimeoutExpired(self.args, timeout)
            self.returncode = 0
            return 0

        def close(self):
            self.returncode = 99 if self.returncode is None else self.returncode
            self._job = None
            self._process.hProcess = self._process.hThread = None
            return True

    # Replace only the native constructor/OS selection and this capture clock,
    # never the product run_process, nested check, borrowed_lease or profile code.
    native_os = SimpleNamespace(**{name: getattr(os, name) for name in dir(os)})
    native_os.name = 'nt'
    monkeypatch.setattr(capture_process, 'os', native_os)
    monkeypatch.setattr(capture_process, 'time',
                        SimpleNamespace(monotonic=lambda: clock[0], sleep=time.sleep))
    monkeypatch.setattr(windows_job, 'JobProcess', InertNativeOwner)
    monkeypatch.setattr(controller, 'monotonic', lambda: clock[0])
    observer = controller.NativeObservation(omnivoice_avx2, capture_process,
                                           InertNativeOwner, broker, worker)
    command = [str(Path(sys.executable).resolve(strict=True)), '-I', '-B', '-X', 'utf8',
               str(worker.resolve(strict=True)), str(tmp_path), str(request_file),
               sha256(request_raw).hexdigest(), str(tmp_path / 'never-published.wav')]
    budget = AudioBudget(timeout=600, threads=2, max_output_bytes=8 * 1024**2,
                         max_log_bytes=2 * 1024**2)

    def cancelled():
        if stop_event.is_set():
            raise first
        return False

    def operation():
        request = ResourceRequest(cpu_slots=2, memory_bytes=limits.memory_bytes)
        with broker.reserve(request, operation_id='qualifier-profile-fixture') as lease:
            leases.append(lease)
            checked = omnivoice_avx2.borrowed_lease(store, lease, cancelled)
            return capture_process.run_process(command, budget=budget, cancelled=checked,
                                               cwd=tmp_path, owned_tree=True)

    if stop:
        with pytest.raises(InterruptedError) as raised:
            observer.invoke('actual-profile-stop', operation, output, stop_event=stop_event)
        assert raised.value is first
        controller.require_observed_refusal(observer)
        observed = json.loads((output / 'actual-profile-stop-native.json').read_text(encoding='utf-8'))
        assert stopped_before_wait == [False, False, False]
        assert observer.stop_observed == {'pid': 43117, 'elapsed_seconds': 3.0,
                                         'owned_worker_alive': True, 'inference_phase': 'NOT_OBSERVED'}
        assert stop_event.is_set() and observed['calls'][0]['process_exit'] == 99
        label = 'actual-profile-stop'
    else:
        result, observed = observer.invoke('actual-profile-success', operation, output)
        controller.require_calls(observed, 1)
        assert result.returncode == 0 and not stop_event.is_set()
        assert observer.stop_observed is None
        label = 'actual-profile-success'
    assert len(owners) == len(leases) == len(observer.rows) == 1
    assert observed['observer_errors'] == []
    call = observed['calls'][0]
    assert call['lease']['id'] == leases[0].id
    assert call['settlement']['positive_close_return'] is True
    assert call['settlement']['lease_held_at_close']['id'] == leases[0].id
    assert call['reader_threads_stopped'] is True
    assert owners[0]._job is None
    assert owners[0]._process.hProcess is owners[0]._process.hThread is None
    assert broker.snapshot()['leases'] == []
    assert sys.getprofile() is None and threading.getprofile() is None
    assert (output / (label + '-1-request.json')).read_bytes() == request_raw
    assert (output / (label + '-1-stdout.bin')).read_bytes() == original_stdout
    assert (output / (label + '-1-stderr.bin')).read_bytes() == original_stderr


# The original complete 28 controller cases above remain unchanged.
# These ordinary-child fixtures never import a model or execute a native voice.
PHASE_START = (
    b'[MaskGIT] Start: T=48 K=8 S=239 num_step=8 guidance=2.00 '
    b't_shift=0.100 layer_pen=5.00 cls_t=0.00 pos_t=5.00\n'
)
PHASE_STEPS = (
    b'[MaskGIT-Step] 1/8 demask=6 remaining=378\n',
    b'[MaskGIT-Step] 2/8 demask=7 remaining=371\n',
    b'[MaskGIT-Step] 3/8 demask=10 remaining=361\n',
    b'[MaskGIT-Step] 4/8 demask=14 remaining=347\n',
    b'[MaskGIT-Step] 5/8 demask=20 remaining=327\n',
    b'[MaskGIT-Step] 6/8 demask=34 remaining=293\n',
    b'[MaskGIT-Step] 7/8 demask=70 remaining=223\n',
    b'[MaskGIT-Step] 8/8 demask=223 remaining=0\n',
)
LOADER = b'[HuBERT-EncInit] Loaded finite inert fixture\n'
PHASE_FIRST = LOADER + PHASE_START + PHASE_STEPS[0]


def trigger_for(raw):
    return {'raw': raw, 'witness': controller.inference_witness(raw)}


def test_inference_witness_binds_exact_lf_and_crlf_offsets_and_original_hashes():
    for raw in (PHASE_FIRST, PHASE_FIRST.replace(b'\n', b'\r\n')):
        witness = controller.inference_witness(raw)
        assert witness['snapshot_bytes'] == witness['complete_bytes'] == len(raw)
        assert witness['snapshot_sha256'] == sha256(raw).hexdigest()
        first = witness['first_complete_step']
        assert first == witness['last_complete_step'] == witness['steps'][0]
        assert first['number'] == 1 and first['total'] == 8 and first['remaining'] == 378
        assert raw[first['offset']:first['end']].rstrip(b'\r\n') == PHASE_STEPS[0].rstrip(b'\n')
        assert first['sha256'] == sha256(raw[first['offset']:first['end']]).hexdigest()
        assert witness['start']['target_tokens'] == 48
        assert controller.INFERENCE_PHASE_SCOPE.startswith('A complete ordered non-final')


def test_every_partial_first_native_step_waits_for_the_real_line_terminator():
    before = LOADER + PHASE_START
    for length in range(len(PHASE_STEPS[0])):
        assert controller.inference_witness(before + PHASE_STEPS[0][:length]) is None
    assert controller.inference_witness(PHASE_FIRST)['last_complete_step']['number'] == 1
    split_second = PHASE_FIRST + PHASE_STEPS[1][:-1]
    witness = controller.inference_witness(split_second)
    assert witness['last_complete_step']['number'] == 1
    assert witness['complete_bytes'] == len(PHASE_FIRST)
    assert witness['snapshot_bytes'] == len(split_second)


def test_loader_only_and_start_only_cannot_become_an_inference_stop():
    for raw in (b'', LOADER, LOADER + PHASE_START, LOADER + PHASE_START[:-1]):
        assert controller.inference_witness(raw) is None
        with pytest.raises(AssertionError):
            controller.readmit_inference_stop(trigger_for(raw), raw, b'')


def test_malformed_duplicate_or_out_of_order_native_phase_records_are_refused():
    variants = (
        PHASE_STEPS[0],
        PHASE_START + PHASE_STEPS[1],
        PHASE_FIRST + PHASE_STEPS[0],
        PHASE_FIRST + PHASE_START,
        PHASE_FIRST.replace(b'guidance=2.00', b'guidance=3.00'),
        PHASE_FIRST.replace(b'K=8', b'K=9'),
        PHASE_FIRST.replace(b'S=239', b'S=47'),
        PHASE_FIRST.replace(b'remaining=378', b'remaining=379'),
        PHASE_FIRST.replace(b'demask=6', b'demask=0'),
        PHASE_FIRST.replace(b'1/8', b'1/9'),
        PHASE_FIRST + b'[MaskGIT-Step] malformed\n',
        b'foreign prefix ' + PHASE_START + PHASE_STEPS[0],
        PHASE_FIRST + b'unexpected phase diagnostic\n',
    )
    for raw in variants:
        with pytest.raises(AssertionError):
            controller.inference_witness(raw)


def test_completed_or_zero_remaining_native_phase_is_never_a_stop_witness():
    variants = (
        LOADER + PHASE_START + b''.join(PHASE_STEPS),
        PHASE_FIRST + b'[MaskGIT] Total LM forward: 42 ms across 8 steps\n',
        PHASE_FIRST.replace(b'demask=6 remaining=378', b'demask=384 remaining=0'),
    )
    for raw in variants:
        with pytest.raises(AssertionError, match='Terminal|terminal'):
            controller.inference_witness(raw)


def test_inference_parser_keeps_the_existing_finite_byte_and_line_allowances():
    for raw in (bytearray(PHASE_FIRST), 'not raw bytes', b'x' * (controller.MAX_NATIVE_LOG_BYTES + 1)):
        with pytest.raises(AssertionError, match='allowance'):
            controller.inference_witness(raw)
    with pytest.raises(AssertionError, match='too many lines'):
        controller.inference_witness(b'\n' * 4097 + PHASE_FIRST)
    assert controller.MAX_NATIVE_LOG_BYTES == 2 * 1024**2
    with pytest.raises(AssertionError, match='allowance'):
        controller.inference_witness(PHASE_FIRST, settled=1)


def test_retained_nonfinal_extension_readmits_the_same_first_trigger_bytes():
    prefix = PHASE_FIRST + PHASE_STEPS[1][:13]
    final = PHASE_FIRST + PHASE_STEPS[1] + PHASE_STEPS[2]
    admitted = controller.readmit_inference_stop(trigger_for(prefix), final, b'')
    assert admitted['status'] == 'LOG_OBSERVED_INFERENCE_STOP_SETTLED'
    assert admitted['trigger']['last_complete_step']['number'] == 1
    assert admitted['settled']['last_complete_step']['number'] == 3
    assert admitted['trigger']['first_complete_step'] == admitted['settled']['first_complete_step']
    assert admitted['limitation'] == controller.INFERENCE_PHASE_SCOPE


def test_post_trigger_terminal_race_changed_prefix_and_incomplete_originals_refuse():
    variants = (
        (LOADER + PHASE_START + b''.join(PHASE_STEPS), b''),
        (PHASE_FIRST + b'[MaskGIT] Total LM forward: 42 ms across 8 steps\n', b''),
        (PHASE_FIRST + b'[MaskGIT-Step] 2/', b''),
        (PHASE_FIRST.replace(b'fixture', b'changed'), b''),
        (PHASE_FIRST, b'OMNIVOICE_AVX2_RESULT {"status":"GENERATED"}\n'),
        (PHASE_FIRST + b'[MaskGIT-Step] 3/8 demask=7 remaining=371\n', b''),
    )
    for stderr, stdout in variants:
        with pytest.raises(AssertionError):
            controller.readmit_inference_stop(trigger_for(PHASE_FIRST), stderr, stdout)
    trigger = trigger_for(PHASE_FIRST)
    trigger['witness']['first_complete_step']['remaining'] = 1
    with pytest.raises(AssertionError, match='changed'):
        controller.readmit_inference_stop(trigger, PHASE_FIRST, b'')


def test_inference_mode_requires_an_explicit_event_before_entering_any_operation(tmp_path):
    observer = inert_observer()
    for mode, event in (('inference', None), ('guessed-elapsed-phase', threading.Event())):
        with pytest.raises(AssertionError, match='explicit'):
            observer.invoke('not-entered', lambda: pytest.fail('Entered an invalid Stop mode.'),
                            tmp_path, stop_event=event, stop_mode=mode)
    assert sys.getprofile() is None and threading.getprofile() is None


def ordinary_inference_scene(tmp_path, monkeypatch, *, mode='nonfinal'):
    """Real finite Python child, pipes, product callback, broker and OS family.

    The wrapper exposes the Windows qualifier shape on POSIX only after an
    actual process-group shutdown check. On Windows its owner is real JobProcess.
    No voice engine, model, DLL or fabricated positive family receipt is used.
    """
    import os
    import signal
    import subprocess
    import time
    from carr_library.audio import capture_process, omnivoice_avx2, windows_job
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest
    from carr_library.runtime_settings import EngineProfileStore

    root = tmp_path.resolve(strict=True) / 'ordinary-inference'
    root.mkdir()
    app = root / 'application'
    app.mkdir()
    output = root / 'evidence'
    output.mkdir()
    limits = ResourceLimits(cpu_slots=2, memory_bytes=1024**2, disk_bytes=1024**2,
                            min_free_disk_bytes=0)
    broker = ResourceBroker.for_app(app, limits=limits)
    profiles = EngineProfileStore(app)
    complete, release = root / 'complete', root / 'release'
    if mode in ('loader', 'terminal'):
        complete.write_bytes(b'complete finite child')
    first_bytes = LOADER if mode == 'loader' else (
        LOADER + PHASE_START + b''.join(PHASE_STEPS) if mode == 'terminal' else PHASE_FIRST)
    extra = b''.join(PHASE_STEPS[1:]) if mode == 'terminal-race' else b'[MaskGIT-Step] malformed\n'
    worker = root / 'ordinary-worker.py'
    worker.write_text(
        "import pathlib, sys, time\n"
        "raw = " + repr(first_bytes) + "\n"
        "sys.stderr.buffer.write(raw[:-1]); sys.stderr.buffer.flush()\n"
        "time.sleep(0.02)\n"
        "sys.stderr.buffer.write(raw[-1:]); sys.stderr.buffer.flush()\n"
        "complete = pathlib.Path(" + repr(str(complete)) + ")\n"
        "release = pathlib.Path(" + repr(str(release)) + ")\n"
        "deadline = time.monotonic() + 5\n"
        "while not complete.exists() and not release.exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.01)\n"
        "if release.exists():\n"
        "    sys.stderr.buffer.write(" + repr(extra) + "); sys.stderr.buffer.flush()\n"
        "    raise SystemExit(7)\n"
        "if not complete.exists():\n"
        "    raise SystemExit(19)\n"
        "sys.stdout.buffer.write(b'OMNIVOICE_AVX2_RESULT {\"status\":\"GENERATED\"}\\n')\n"
        "sys.stdout.buffer.flush()\n",
        encoding='utf-8')
    request = root / 'request.json'
    request_raw = b'{"ordinary_child_only":true}\n'
    request.write_bytes(request_raw)
    original_job = windows_job.JobProcess
    host_name = os.name
    owners, leases, close_snapshots = [], [], []

    class OrdinaryOwner:
        def __init__(self, arguments, **kwargs):
            self.args = list(arguments)
            self._owned = True
            self._shape = SimpleNamespace(hProcess=object(), hThread=object())
            if host_name == 'nt':
                self.child = original_job(arguments, **kwargs)
            else:
                self.child = subprocess.Popen(
                    arguments, cwd=kwargs['cwd'], env=kwargs['env'], shell=False,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    start_new_session=True)
            self.pid = self.child.pid
            self.stdin, self.stdout, self.stderr = self.child.stdin, self.child.stdout, self.child.stderr
            owners.append(self)

        @property
        def returncode(self):
            return self.child.returncode

        @property
        def _job(self):
            return self.child._job if host_name == 'nt' else self._owned

        @property
        def _process(self):
            return self.child._process if host_name == 'nt' else self._shape

        def poll(self):
            return self.child.poll()

        def wait(self, timeout=None):
            return self.child.wait(timeout=timeout)

        def close(self):
            if mode in ('terminal-race', 'malformed-race') and self.child.poll() is None:
                release.write_bytes(b'allow a finite real post-trigger stream race')
                self.child.wait(timeout=5)
            if host_name == 'nt':
                assert self.child.close() is True
            else:
                try:
                    os.killpg(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.child.wait(timeout=5)
                assert capture_process._posix_group_quiescent(self.pid)
                self._owned = False
                self._shape.hProcess = self._shape.hThread = None
            close_snapshots.append(broker.snapshot())
            return True

    selected_os = SimpleNamespace(**{name: getattr(os, name) for name in dir(os)})
    selected_os.name = 'nt'
    monkeypatch.setattr(capture_process, 'os', selected_os)
    monkeypatch.setattr(windows_job, 'JobProcess', OrdinaryOwner)
    observer = controller.NativeObservation(omnivoice_avx2, capture_process, OrdinaryOwner, broker, worker)
    stop_event = threading.Event()
    first = InterruptedError('exact ordinary-child inference Stop')
    command = [str(Path(sys.executable).resolve(strict=True)), '-I', '-B', '-X', 'utf8',
               str(worker), str(root), str(request), sha256(request_raw).hexdigest(),
               str(root / 'never-published.wav')]
    budget = AudioBudget(timeout=600, threads=2, max_output_bytes=8 * 1024**2,
                         max_log_bytes=2 * 1024**2)

    def cancelled():
        if stop_event.is_set():
            raise first
        return False

    def operation():
        with broker.reserve(ResourceRequest(cpu_slots=2, memory_bytes=limits.memory_bytes),
                            operation_id='ordinary-inference-stop') as lease:
            leases.append(lease)
            check = omnivoice_avx2.borrowed_lease(profiles, lease, cancelled)
            return capture_process.run_process(command, budget=budget, cancelled=check,
                                               cwd=root, owned_tree=True)

    def execute(label='ordinary-inference'):
        return observer.invoke(label, operation, output, stop_event=stop_event, stop_mode='inference')

    return SimpleNamespace(root=root, output=output, observer=observer, event=stop_event,
                           first=first, execute=execute, operation=operation, broker=broker,
                           owners=owners, leases=leases, close_snapshots=close_snapshots,
                           complete=complete, first_bytes=first_bytes, request_raw=request_raw)


def assert_ordinary_closed(scene):
    assert scene.owners and all(owner.poll() is not None for owner in scene.owners)
    assert all(not owner._job and not owner._process.hProcess and not owner._process.hThread
               for owner in scene.owners)
    assert scene.broker.snapshot()['leases'] == []
    assert all(snapshot['leases'] for snapshot in scene.close_snapshots)
    assert sys.getprofile() is None and threading.getprofile() is None


def test_real_ordinary_child_callback_stops_nonfinal_inference_and_reuses_the_same_broker(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch)
    with pytest.raises(InterruptedError) as caught:
        scene.execute()
    assert caught.value is scene.first
    admitted = controller.require_inference_stop(scene.observer)
    assert admitted['pid'] == scene.owners[0].pid
    assert admitted['lease']['id'] == scene.leases[0].id
    assert admitted['request_sha256'] == sha256(scene.request_raw).hexdigest()
    assert admitted['trigger']['first_complete_step']['number'] == 1
    assert admitted['settled']['last_complete_step']['number'] == 1
    assert admitted['reader_threads_stopped'] is True
    assert admitted['process_exit'] != 0 and scene.event.is_set()
    assert scene.close_snapshots[0]['leases'] == [scene.leases[0].record]
    assert (scene.output / admitted['trigger_original']['file']).read_bytes() == PHASE_FIRST
    assert (scene.output / admitted['stderr_original']['file']).read_bytes() == PHASE_FIRST
    assert (scene.output / admitted['stdout_original']['file']).read_bytes() == b''
    assert_ordinary_closed(scene)
    # The existing default observer mode must still admit a fresh ordinary child.
    scene.complete.write_bytes(b'allow the next finite child to complete')
    scene.event.clear()
    result, observed = scene.observer.invoke('ordinary-reuse', scene.operation, scene.output)
    controller.require_calls(observed, 1)
    assert result.returncode == 0 and len(scene.owners) == len(scene.leases) == 2
    assert scene.leases[0].id != scene.leases[1].id
    assert scene.observer.inference_stop_accepted is None
    assert_ordinary_closed(scene)


def test_real_loader_only_child_cannot_pass_the_inference_stop_contract(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch, mode='loader')
    with pytest.raises(AssertionError):
        scene.execute()
    assert not scene.event.is_set() and scene.observer.stop_observed is None
    with pytest.raises(AssertionError):
        controller.require_inference_stop(scene.observer)
    assert (scene.output / 'ordinary-inference-1-stderr.bin').read_bytes() == LOADER
    assert scene.observer.inference_stop_accepted is None
    assert_ordinary_closed(scene)


def test_real_already_terminal_child_cannot_pass_the_inference_stop_contract(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch, mode='terminal')
    with pytest.raises(AssertionError):
        scene.execute()
    assert not scene.event.is_set() and scene.observer.stop_observed is None
    assert (scene.output / 'ordinary-inference-1-stderr.bin').read_bytes() == scene.first_bytes
    with pytest.raises(AssertionError):
        controller.require_inference_stop(scene.observer)
    assert_ordinary_closed(scene)


def test_real_terminal_stream_race_after_stop_preserves_first_error_and_is_refused(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch, mode='terminal-race')
    with pytest.raises(InterruptedError) as caught:
        scene.execute()
    assert caught.value is scene.first and scene.event.is_set()
    assert scene.observer.stop_observed['inference_phase'] == 'LOG_OBSERVED_NONFINAL_STEP'
    assert scene.observer.inference_stop_accepted is None
    assert 'Terminal' in scene.observer.retention_failure
    assert any('evidence/settlement also failed' in note for note in scene.first.__notes__)
    assert (scene.output / 'ordinary-inference-trigger-stderr.bin').read_bytes() == PHASE_FIRST
    assert (scene.output / 'ordinary-inference-1-stderr.bin').read_bytes() == (
        LOADER + PHASE_START + b''.join(PHASE_STEPS))
    with pytest.raises(AssertionError):
        controller.require_inference_stop(scene.observer)
    assert_ordinary_closed(scene)


def test_real_malformed_post_trigger_stream_cannot_overwrite_the_actual_stop_error(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch, mode='malformed-race')
    with pytest.raises(InterruptedError) as caught:
        scene.execute()
    assert caught.value is scene.first and scene.event.is_set()
    assert scene.observer.inference_stop_accepted is None
    assert 'Malformed native inference step' in scene.observer.retention_failure
    assert (scene.output / 'ordinary-inference-1-stderr.bin').read_bytes() == (
        PHASE_FIRST + b'[MaskGIT-Step] malformed\n')
    with pytest.raises(AssertionError):
        controller.require_inference_stop(scene.observer)
    assert_ordinary_closed(scene)


def test_real_stop_preserves_first_error_if_the_final_observation_receipt_cannot_be_written(tmp_path, monkeypatch):
    scene = ordinary_inference_scene(tmp_path, monkeypatch)
    secondary = OSError('exact final inference receipt write failure')
    def fail_receipt(path, value):
        raise secondary
    monkeypatch.setattr(controller, 'save', fail_receipt)
    with pytest.raises(InterruptedError) as caught:
        scene.execute()
    assert caught.value is scene.first
    assert scene.observer.retention_failure == repr(secondary)
    assert any('exact final inference receipt write failure' in note for note in scene.first.__notes__)
    assert (scene.output / 'ordinary-inference-trigger-stderr.bin').read_bytes() == PHASE_FIRST
    with pytest.raises(AssertionError):
        controller.require_inference_stop(scene.observer)
    assert_ordinary_closed(scene)


def test_actual_closed_child_trigger_cannot_be_rebound_to_another_lease_request_or_owner(tmp_path, monkeypatch):
    from copy import deepcopy
    scene = ordinary_inference_scene(tmp_path, monkeypatch)
    with pytest.raises(InterruptedError):
        scene.execute()
    controller.require_inference_stop(scene.observer)
    observer = scene.observer
    original_row = observer.rows[0]
    original_stop = deepcopy(observer.stop_observed)
    original_closed = deepcopy(observer.closed)
    mutations = (
        lambda row, stop, closed: row['inference_trigger'].__setitem__('pid', row['process'].pid + 1),
        lambda row, stop, closed: row['inference_trigger']['lease'].__setitem__('id', 'foreign-lease'),
        lambda row, stop, closed: row['inference_trigger'].__setitem__('request_sha256', '0' * 64),
        lambda row, stop, closed: row['inference_trigger']['command'].__setitem__(9, 'foreign-output.wav'),
        lambda row, stop, closed: stop.__setitem__('call_index', 2),
        lambda row, stop, closed: row.__setitem__('overflow', True),
        lambda row, stop, closed: row.__setitem__('stream_failed', True),
        lambda row, stop, closed: closed.clear(),
        lambda row, stop, closed: closed[id(row['process'])]['lease_held_at_close'].__setitem__('id', 'foreign'),
    )
    for number, mutate in enumerate(mutations):
        row = dict(original_row)
        row['inference_trigger'] = deepcopy(original_row['inference_trigger'])
        observer.rows = [row]
        observer.stop_observed = deepcopy(original_stop)
        observer.closed = deepcopy(original_closed)
        observer.inference_stop_accepted = None
        mutate(row, observer.stop_observed, observer.closed)
        output = scene.root / ('changed-binding-' + str(number))
        output.mkdir()
        with pytest.raises(AssertionError):
            observer.retain(output, 'bound')
        assert observer.inference_stop_accepted is None
        assert (output / 'bound-1-stderr.bin').read_bytes() == PHASE_FIRST
    assert_ordinary_closed(scene)

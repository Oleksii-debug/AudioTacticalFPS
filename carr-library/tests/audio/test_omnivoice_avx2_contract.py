"""Inert ctypes contract tests; never an actual DLL, model or listening result."""
from array import array
from copy import deepcopy
import ctypes as C
from types import SimpleNamespace

import pytest

from carr_library.audio import omnivoice_avx2_contract as native
from carr_library.audio import omnivoice_avx2_worker as worker


class Function:
    def __init__(self, call):
        self.call = call

    def __call__(self, *args):
        return self.call(*args)


def capability(mask=3):
    return dict(schema=1, kind='windows-avx2-os-state', pid=123, processor_group=0,
        process_mask=mask, process_mask_after=mask, system_mask=255, system_mask_after=255,
        thread_mask_before=mask, thread_mask_after=mask,
        processors=[dict(bit=bit, maximum_leaf=7, leaf1_ecx=native.REQUIRED_LEAF1,
                        leaf7_ebx=native.REQUIRED_LEAF7, xgetbv_called=True, xcr0=6)
                    for bit in range(8) if mask & (1 << bit)])


def test_fixed_family_retains_original_build_models_abi_and_generation_bounds():
    assert native.FAMILY == 'resonance-omnivoice-avx2-fma-v1'
    assert native.PRODUCER_ARTIFACT['id'] == 15782596861
    assert native.PRODUCER_ARTIFACT['sha256'] == '6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691'
    assert native.ASSETS['native/libomnivoice.dll'] == {
        'bytes': 2716672, 'sha256': '6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65'}
    assert native.ASSETS['native/capability.exe'] == {
        'bytes': 23040, 'sha256': '653ffbfbf3b43dbb613a7483a149707642fd10c335333ddf6d2b2da95773849e'}
    assert [native.ASSETS[name]['bytes'] for name in (
        'models/omnivoice-base-Q4_K_M.gguf', 'models/omnivoice-tokenizer-Q4_K_M.gguf')] == [407485216, 252474112]
    assert native.runtime_identity()['generation'] == {
        'steps': 8, 'guidance': 2.0, 'seed': 19, 'cpu_slots': 2, 'timeout_seconds': 600}
    native.verify_compiled_layout()
    assert native.expected_layout() == native.COMPILED_LAYOUT
    assert (C.sizeof(native.Request), native.Request.cancel.offset, native.Request.postproc.offset) == (168, 128, 160)


def test_complete_capability_covers_each_selected_processor_in_order():
    receipt = capability(12)
    assert native.validate_capabilities(receipt, expected_process_mask=12) is receipt


@pytest.mark.parametrize('fault', [
    'schema-bool', 'pid-bool', 'group-bool', 'missing-cpu', 'duplicate-cpu', 'wrong-order',
    'missing-fma', 'missing-osxsave', 'missing-avx2', 'missing-xmm', 'missing-ymm',
    'unexecuted-xgetbv', 'changed-mask', 'outside-system', 'wrong-parent-mask', 'extra-field',
])
def test_incomplete_or_incompatible_per_cpu_guard_is_refused(fault):
    value = capability()
    expected = 3
    if fault == 'schema-bool':
        value['schema'] = True
    elif fault == 'pid-bool':
        value['pid'] = True
    elif fault == 'group-bool':
        value['processor_group'] = True
    elif fault == 'missing-cpu':
        value['processors'].pop()
    elif fault == 'duplicate-cpu':
        value['processors'][1] = deepcopy(value['processors'][0])
    elif fault == 'wrong-order':
        value['processors'].reverse()
    elif fault == 'missing-fma':
        value['processors'][1]['leaf1_ecx'] &= ~(1 << 12)
    elif fault == 'missing-osxsave':
        value['processors'][1]['leaf1_ecx'] &= ~(1 << 27)
    elif fault == 'missing-avx2':
        value['processors'][1]['leaf7_ebx'] = 0
    elif fault == 'missing-xmm':
        value['processors'][1]['xcr0'] = 4
    elif fault == 'missing-ymm':
        value['processors'][1]['xcr0'] = 2
    elif fault == 'unexecuted-xgetbv':
        value['processors'][1]['xgetbv_called'] = False
    elif fault == 'changed-mask':
        value['process_mask_after'] = 7
    elif fault == 'outside-system':
        value['system_mask'] = value['system_mask_after'] = 1
    elif fault == 'wrong-parent-mask':
        expected = 12
    else:
        value['vendor_claim'] = 'compatible'
    with pytest.raises(ValueError):
        native.validate_capabilities(value, expected_process_mask=expected)


def test_baseline_affinity_restricts_to_two_actual_permitted_processors(monkeypatch):
    state = {'logical_processors': 8, 'process_mask': 0b101100, 'system_mask': 255}
    sets = []
    def restrict(handle, mask):
        sets.append(mask)
        state['process_mask'] = mask
        return True
    kernel = SimpleNamespace(SetProcessAffinityMask=restrict)
    monkeypatch.setattr(native, '_two_cpu_kernel', lambda: (kernel, 1, dict(state)))
    for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        monkeypatch.setenv(name, '2')
    budget = native.two_cpu_slot()
    assert sets == [0b001100]
    assert budget['allowed_mask'] == 0b101100 and budget['selected_mask'] == 0b001100
    assert budget['expected_native_threads'] == budget['slots'] == 2
    assert native.recheck_two_cpu_slot(budget) == budget
    state['process_mask'] |= 1
    with pytest.raises(ValueError, match='allowance changed'):
        native.recheck_two_cpu_slot(budget)


@pytest.mark.parametrize('logical,mask', [(8, 1), (3, 3), (1, 255)])
def test_insufficient_cpu_allowance_is_never_broadened(monkeypatch, logical, mask):
    kernel = SimpleNamespace(SetProcessAffinityMask=lambda *a: pytest.fail('Affinity was broadened.'))
    monkeypatch.setattr(native, '_two_cpu_kernel', lambda: (kernel, 1,
        {'logical_processors': logical, 'process_mask': mask, 'system_mask': 255}))
    with pytest.raises(ValueError, match='two permitted CPUs'):
        native.two_cpu_slot()


@pytest.mark.parametrize('field,value', [
    ('n_samples', 0), ('n_samples', native.MAX_SAMPLES + 1),
    ('sample_rate', 16000), ('channels', 2),
])
def test_invalid_native_dimensions_refused_before_pointer_read(monkeypatch, field, value):
    audio = native.Audio(C.cast(1, C.POINTER(C.c_float)), 1, native.RATE, 1)
    setattr(audio, field, value)
    monkeypatch.setattr(native.C, 'string_at', lambda *a: pytest.fail('Invalid native memory was read.'))
    with pytest.raises(ValueError, match='dimensions or pointer'):
        native.pcm16_bytes(audio)


@pytest.mark.parametrize('values', [(0.0, 0.0), (float('nan'), .5), (float('inf'), .5), (1e-12, 0.0)])
def test_silence_nonfinite_and_quantized_silence_never_publish(values):
    storage = (C.c_float * len(values))(*values)
    with pytest.raises(ValueError):
        native.pcm16_bytes(native.Audio(storage, len(values), native.RATE, 1))


def test_pcm_clamps_to_representable_signed_samples():
    storage = (C.c_float * 5)(-2., -1., 0., 1., 2.)
    result = array('h')
    result.frombytes(native.pcm16_bytes(native.Audio(storage, 5, native.RATE, 1)))
    assert list(result) == [-32768, -32768, 0, 32767, 32767]


class NativeFixture:
    def __init__(self, *, fail=None, cleanup_fail=False, on_synthesis=None):
        self.calls, self.fail, self.cleanup_fail = [], fail, cleanup_fail
        self.on_synthesis = on_synthesis
        self.codes = (C.c_int32 * 8)(*range(8))
        self.samples = (C.c_float * 4)(.25, -.25, .5, -.5)
        for name in ('ov_init_default_params', 'ov_tts_default_params', 'ov_init', 'ov_free',
                     'ov_last_error', 'ov_num_codebooks', 'ov_extract_voice_ref',
                     'ov_voice_ref_free', 'ov_audio_free', 'ov_synthesize'):
            setattr(self, name, Function(getattr(self, '_' + name)))

    def _ov_init_default_params(self, pointer):
        C.cast(pointer, C.POINTER(native.Init)).contents.abi_version = 4

    def _ov_tts_default_params(self, pointer):
        C.cast(pointer, C.POINTER(native.Request)).contents.abi_version = 4

    def _ov_init(self, pointer):
        request = C.cast(pointer, C.POINTER(native.Init)).contents
        assert request.device == b'CPU'
        self.calls.append('init')
        return None if self.fail == 'init' else 42

    def _ov_num_codebooks(self, context):
        return 4

    def _ov_last_error(self):
        return b'first native failure'

    def _ov_extract_voice_ref(self, context, pcm, count, pointer):
        self.calls.append('reference')
        assert count == 3 * native.RATE and pcm[0] == .125
        ref = C.cast(pointer, C.POINTER(native.Reference)).contents
        ref.ref_codes, ref.ref_T, ref.num_codebooks = self.codes, 2, 4
        return -1 if self.fail == 'reference' else 0

    def _ov_synthesize(self, context, pointer, output):
        self.calls.append('synthesis')
        request = C.cast(pointer, C.POINTER(native.Request)).contents
        assert (request.mg_num_step, request.mg_guidance_scale, request.mg_seed) == (8, 2., 19)
        assert request.lang == b'uk' and request.text == 'Тест.'.encode('utf-8')
        assert C.addressof(request.ref_audio_tokens.contents) == C.addressof(self.codes)
        assert request.ref_T == 2 and request.ref_text == b'reference text'
        assert not request.ref_audio_24k and not request.on_chunk
        if self.on_synthesis is not None:
            self.on_synthesis(request)
        audio = C.cast(output, C.POINTER(native.Audio)).contents
        audio.samples, audio.n_samples, audio.sample_rate, audio.channels = self.samples, 4, native.RATE, 1
        return -1 if self.fail == 'synthesis' else 0

    def _ov_audio_free(self, pointer):
        self.calls.append('free-audio')
        if self.cleanup_fail:
            raise OSError('secondary audio free failure')

    def _ov_voice_ref_free(self, pointer):
        self.calls.append('free-reference')

    def _ov_free(self, context):
        self.calls.append('free-context')


def render(library, **options):
    return native.render(library, {'base': 'base.gguf', 'tokenizer': 'tokenizer.gguf'},
        b'\x00\x10' * (3 * native.RATE), 'reference text', 'Тест.', 'uk',
        deadline=10, clock=options.pop('clock', lambda: 0), **options)


def test_native_reference_allocation_is_borrowed_until_synthesis_then_freed_once():
    library = NativeFixture()
    output, observation = render(library)
    assert len(output) == 8
    assert observation['reference'] == {'frames': 2, 'codebooks': 4, 'codes': 8}
    assert library.calls == ['init', 'reference', 'synthesis', 'free-audio', 'free-reference', 'free-context']


@pytest.mark.parametrize('phase', ['init', 'reference', 'synthesis'])
def test_first_native_error_survives_cleanup_and_all_releases_are_attempted(phase):
    library = NativeFixture(fail=phase, cleanup_fail=True)
    with pytest.raises(RuntimeError, match='first native failure') as raised:
        render(library)
    assert library.calls.count('free-audio') == library.calls.count('free-reference') == 1
    assert library.calls.count('free-context') == (phase != 'init')
    assert any('secondary audio free failure' in note for note in raised.value.__notes__)


def test_c_callback_clock_error_is_retained_until_native_return_and_cleanup():
    first = RuntimeError('first callback observation')
    stopped = [False]
    def clock():
        if stopped[0]:
            raise first
        return 0
    def fail_callback(request):
        stopped[0] = True
        assert C.cast(request.cancel, native.CANCEL)(None) is True
    library = NativeFixture(on_synthesis=fail_callback)
    with pytest.raises(RuntimeError) as raised:
        render(library, clock=clock)
    assert raised.value is first
    assert library.calls[-3:] == ['free-audio', 'free-reference', 'free-context']


def test_default_abi_canary_rejects_native_write_beyond_structure():
    def corrupt(pointer):
        C.cast(pointer, C.POINTER(native.Init)).contents.abi_version = 4
        C.cast(pointer, C.POINTER(C.c_ubyte))[C.sizeof(native.Init)] = 0
    with pytest.raises(ValueError, match='ABI4'):
        native.guarded_default(native.Init, corrupt)


@pytest.mark.parametrize('messages', [[], [1], [4], [2, 2]])
def test_native_log_requires_one_actual_two_thread_configuration(messages):
    library = SimpleNamespace(ov_log_set=Function(lambda *a: None))
    with pytest.raises(ValueError, match='exactly two CPU threads'):
        with worker.NativeMessages(library) as log:
            for count in messages:
                log.callback(1, ('[Load] LM backend: CPU (CPU threads: ' + str(count) + ')').encode(), None)


def test_native_log_disarm_failure_retains_callback_and_primary_error(monkeypatch):
    retained = []
    monkeypatch.setattr(worker, '_RETAINED_LOG_CALLBACKS', retained)
    def set_log(callback, unused):
        if callback is None:
            raise OSError('secondary disarm failure')
    library = SimpleNamespace(ov_log_set=Function(set_log))
    first = RuntimeError('first worker failure')
    with pytest.raises(RuntimeError) as raised:
        with worker.NativeMessages(library) as log:
            log.callback(1, b'[Load] LM backend: CPU (CPU threads: 2)', None)
            raise first
    assert raised.value is first
    assert len(retained) == 1 and retained[0][1] is log.callback
    assert any('secondary disarm failure' in note for note in first.__notes__)

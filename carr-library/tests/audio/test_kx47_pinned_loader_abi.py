"""Exercise the exact reviewed KX-47 loader against a controlled ctypes peer.

No DLL, GGUF, voice recordings or actual inference are used. NumPy is supplied
by the existing semantic/test environment, not by a new runtime dependency.
"""
from contextlib import nullcontext
import ctypes
from hashlib import sha256
from pathlib import Path
import types
import wave

import pytest


LOADER = Path(__file__).resolve().parents[2] / 'docs/reference/kx47/unified_model.py'
LOADER_SHA = 'cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc'
TRANSCRIPT = 'Це синтетичний контрольний запис.'


def test_exact_loader_bytes():
    assert sha256(LOADER.read_bytes()).hexdigest() == LOADER_SHA


class Function:
    """Python peer accepting the loader's actual ctypes signature assignments."""
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


@pytest.fixture
def abi(tmp_path):
    np = pytest.importorskip('numpy', reason='Requires the existing semantic test extra')
    namespace = {'__name__': '_pinned_kx47_test', '__file__': str(LOADER)}
    source = LOADER.read_bytes()
    assert sha256(source).hexdigest() == LOADER_SHA
    exec(compile(source, str(LOADER), 'exec'), namespace)
    calls = types.SimpleNamespace(init=[], extracts=[], requests=[], refs_freed=0,
                                  audio_freed=0, contexts_freed=[], duration=[],
                                  failure=None, load=[])
    ref_codes = (ctypes.c_int32 * 6)(1, 2, 3, 4, 5, 6)
    samples = (ctypes.c_float * 4)(-.5, .25, 0, .75)

    def init(params):
        calls.init.append((params.model, params.codec, params.device))
        return 123

    def extract(context, pcm, count, ref):
        assert context == 123
        calls.extracts.append((count, pcm[0], pcm[count - 1]))
        ref.codes = ctypes.cast(ref_codes, namespace['CODES'])
        ref.frames, ref.codebooks = 3, 2
        return int(calls.failure == 'reference')

    def free_ref(ref):
        calls.refs_freed += 1
        # Native memory may be invalid after free; the loader must own a copy.
        for i in range(len(ref_codes)):
            ref_codes[i] = -1

    def synth(context, request, audio):
        assert context == 123
        callback = namespace['CANCEL'](request.cancel)
        calls.requests.append(dict(text=request.text, language=request.lang,
            transcript=request.ref_text, codes=tuple(request.ref_codes[i] for i in range(6)),
            frames=request.ref_frames, steps=request.steps, seed=request.seed,
            guidance=request.guidance, target=request.target, cancelled=callback(None)))
        for i, value in enumerate((-.5, .25, 0, .75)):
            samples[i] = value
        audio.samples = ctypes.cast(samples, namespace['FLOAT'])
        audio.count, audio.rate, audio.channels = 4, 24000, 1
        return int(calls.failure == 'synthesis' or calls.requests[-1]['cancelled'])

    def free_audio(audio):
        calls.audio_freed += 1
        for i in range(len(samples)):
            samples[i] = -1

    def duration(context, seconds):
        calls.duration.append((context, seconds))
        return 42

    functions = dict(ov_init_default_params=lambda p: None, ov_init=init,
        ov_free=calls.contexts_freed.append, ov_last_error=lambda: b'controlled ABI error',
        ov_tts_default_params=lambda r: None, ov_extract_voice_ref=extract,
        ov_voice_ref_free=free_ref, ov_audio_free=free_audio, ov_synthesize=synth,
        ov_duration_sec_to_tokens=duration)
    lib = types.SimpleNamespace(**{key: Function(value) for key, value in functions.items()})

    def cdll(path):
        calls.load.append(Path(path))
        return lib

    # Replace only the imported DLL/directory boundary in this private module.
    namespace['CDLL'] = cdll
    namespace['os'] = types.SimpleNamespace(add_dll_directory=lambda path: nullcontext())
    models, native, refs = [tmp_path / name for name in ('models', 'native', 'refs')]
    for directory in (models, native, refs):
        directory.mkdir()
    with wave.open(str(refs / 'sample.wav'), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x40' * 72000)
    (refs / 'sample.txt').write_text(TRANSCRIPT, encoding='utf-8')
    model = namespace['UnifiedVoiceModel'](models, refs, native, device='Vulkan0')
    try:
        yield model, calls, lib, np, namespace, models, native, refs
    finally:
        model.close()


def test_loader_pinned_model_paths_and_signatures(abi):
    _, calls, lib, _, ns, models, native, _ = abi
    assert calls.load == [native / 'libomnivoice.dll']
    assert calls.init == [(str(models / 'omnivoice-base-Q4_K_M.gguf').encode(),
                           str(models / 'omnivoice-tokenizer-Q4_K_M.gguf').encode(), b'Vulkan0')]
    assert lib.ov_init.argtypes == [ctypes.POINTER(ns['Init'])]
    assert lib.ov_init.restype is ctypes.c_void_p
    assert lib.ov_extract_voice_ref.argtypes == [ctypes.c_void_p, ns['FLOAT'], ctypes.c_int,
                                                  ctypes.POINTER(ns['Reference'])]
    assert lib.ov_synthesize.argtypes == [ctypes.c_void_p, ctypes.POINTER(ns['Request']),
                                          ctypes.POINTER(ns['Audio'])]
    assert lib.ov_synthesize.restype is ctypes.c_int


@pytest.mark.parametrize('languages,texts', [
    (('ja', 'pl'), ('今日は。', 'Dzień dobry.')),
    (('uk', 'en'), ('Добрий день.', 'Good morning.')),
    (('sk', 'de'), ('Dobrý deň.', 'Guten Morgen.')),
    (('ar', 'hi'), ('مرحبا', 'नमस्ते')),
])
def test_one_reference_exact_multilingual_request_and_owned_pcm(abi, languages, texts):
    model, calls, _, np, *_ = abi
    for lang, line in zip(languages, texts):
        output, rate = model.synthesize('sample', lang, line)
        assert rate == 24000
        np.testing.assert_array_equal(output, [-.5, .25, 0, .75])
    assert calls.extracts == [(72000, .5, .5)]
    assert calls.refs_freed == 1
    assert calls.audio_freed == 2
    for request, lang, line in zip(calls.requests, languages, texts):
        assert request == dict(text=line.encode(), language=lang.encode('ascii'),
            transcript=TRANSCRIPT.encode(), codes=(1, 2, 3, 4, 5, 6), frames=3,
            steps=8, seed=19, guidance=2., target=0, cancelled=False)


@pytest.mark.parametrize('duration', [1., 3., 12.5])
def test_explicit_duration_and_delivery_request(abi, duration):
    model, calls, *_ = abi
    model.synthesize('sample', 'en', 'Test.', duration=duration, guidance=1.5, steps=12)
    assert calls.duration == [(123, duration)]
    assert calls.requests[0]['target'] == 42
    assert calls.requests[0]['guidance'] == 1.5
    assert calls.requests[0]['steps'] == 12


def test_native_callback_and_cancelled_audio_cleanup(abi):
    model, calls, _, np, *_ = abi
    output, rate = model.synthesize('sample', 'en', 'Test.', cancelled=lambda: True)
    assert output.dtype == np.float32 and output.size == 0 and rate == 24000
    assert calls.requests[0]['cancelled'] is True
    assert calls.refs_freed == calls.audio_freed == 1


@pytest.mark.parametrize('failure', ['reference', 'synthesis'])
def test_native_error_frees_allocated_output(abi, failure):
    model, calls, *_ = abi
    calls.failure = failure
    with pytest.raises(RuntimeError, match='controlled ABI error'):
        model.synthesize('sample', 'en', 'Test.')
    assert calls.refs_freed == 1
    assert calls.audio_freed == int(failure == 'synthesis')
    assert bool(calls.requests) == (failure == 'synthesis')
    assert ('sample' in model.cached_references) == (failure == 'synthesis')


@pytest.mark.parametrize('channels,rate,width', [(2, 24000, 2), (1, 16000, 2), (1, 24000, 1)])
def test_loader_rejects_incompatible_reference_before_native_extract(abi, channels, rate, width):
    model, calls, *_, refs = abi
    with wave.open(str(refs / 'sample.wav'), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01' * channels * width * rate * 3)
    with pytest.raises(ValueError, match='Reference must be'):
        model.synthesize('sample', 'en', 'Test.')
    assert calls.extracts == calls.requests == []
    assert calls.refs_freed == calls.audio_freed == 0


def test_close_is_idempotent(abi):
    model, calls, *_ = abi
    model.close()
    model.close()
    assert calls.contexts_freed == [123]

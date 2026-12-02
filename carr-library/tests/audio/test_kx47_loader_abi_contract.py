"""Exercise the exact pinned Python loader with a simulated native ABI, not a model."""
from contextlib import nullcontext
import ctypes
import hashlib
import importlib.util
from pathlib import Path
import struct
import wave

import pytest

LOADER = Path(__file__).resolve().parents[2] / 'docs/reference/kx47/unified_model.py'
LOADER_SHA256 = 'cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc'


def test_source_loader_pin():
    assert hashlib.sha256(LOADER.read_bytes()).hexdigest() == LOADER_SHA256


class Function:
    def __init__(self, impl):
        self.impl = impl

    def __call__(self, *args):
        return self.impl(*args)


class FakeNative:
    def __init__(self, module):
        self.module = module
        self.initialized = []
        self.extractions = []
        self.requests = []
        self.ref_frees = self.audio_frees = self.context_frees = 0
        self.error = None
        self.codes = (ctypes.c_int32 * 4)(11, 12, 21, 22)
        self.samples = (ctypes.c_float * 3)(-.5, 0, .5)
        for name, impl in {
            'ov_init_default_params': lambda p: None,
            'ov_init': self.init,
            'ov_free': self.free_context,
            'ov_last_error': lambda: b'synthetic native error',
            'ov_tts_default_params': lambda p: None,
            'ov_extract_voice_ref': self.extract,
            'ov_voice_ref_free': self.free_ref,
            'ov_audio_free': self.free_audio,
            'ov_synthesize': self.synth,
            'ov_duration_sec_to_tokens': lambda context, duration: int(duration * 10),
        }.items():
            setattr(self, name, Function(impl))

    def init(self, p):
        self.initialized.append((p.model.decode(), p.codec.decode(), p.device.decode()))
        return 0 if self.error == 'init' else 17

    def free_context(self, context):
        assert context == 17
        self.context_frees += 1

    def extract(self, context, pcm, count, ref):
        assert context == 17
        self.extractions.append((count, pcm[0], pcm[count-1]))
        if self.error == 'extract':
            return 1
        self.codes[:] = [11, 12, 21, 22]
        ref.codes = self.codes
        ref.frames, ref.codebooks = 2, 2
        return 0

    def free_ref(self, ref):
        self.ref_frees += 1
        # Destroy native-owned data to verify the loader copied it.
        self.codes[:] = [-1] * 4

    def synth(self, context, request, audio):
        assert context == 17
        cancel = self.module.CANCEL(request.cancel)
        self.requests.append(dict(language=request.lang.decode(), text=request.text.decode(),
            reference=request.ref_text.decode(), codes=list(request.ref_codes[:4]),
            frames=request.ref_frames, steps=request.steps, guidance=request.guidance,
            seed=request.seed, target=request.target, cancelled=bool(cancel(None))))
        if self.requests[-1]['cancelled'] or self.error == 'synth':
            return 1
        self.samples[:] = [-.5, 0, .5]
        audio.samples = self.samples
        audio.count, audio.rate, audio.channels = 3, 24000, 1
        return 0

    def free_audio(self, audio):
        self.audio_frees += 1
        self.samples[:] = [-1] * 3


def write_wav(path, rate=24000, channels=1, width=2):
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(struct.pack('<hh', -16384, 8192) if width == 2 and channels == 1
                        else bytes(4 * channels * width))


@pytest.fixture
def rig(tmp_path, monkeypatch):
    np = pytest.importorskip('numpy')
    spec = importlib.util.spec_from_file_location('res01_pinned_loader', LOADER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake = FakeNative(module)
    opened = []
    monkeypatch.setattr(module.os, 'add_dll_directory', lambda p: nullcontext(), raising=False)

    def load(path):
        opened.append(path)
        return fake

    monkeypatch.setattr(module, 'CDLL', load)
    refs = tmp_path / 'референси'
    refs.mkdir()
    write_wav(refs / 'reference.wav')
    (refs / 'reference.txt').write_text(' Український зразок.\n', encoding='utf8')
    models = tmp_path / 'моделі'
    native = tmp_path / 'бібліотеки'
    return np, module, fake, refs, models, native, opened


def model(rig, device='CPU'):
    _, module, _, refs, models, native, _ = rig
    return module.UnifiedVoiceModel(models, refs, native, device=device)


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0'])
def test_loader_passes_pinned_paths_and_explicit_device(rig, device):
    _, _, fake, _, models, native, opened = rig
    instance = model(rig, device)
    try:
        assert fake.initialized == [(str(models.resolve() / 'omnivoice-base-Q4_K_M.gguf'),
            str(models.resolve() / 'omnivoice-tokenizer-Q4_K_M.gguf'), device)]
        assert opened == [str(native.resolve() / 'libomnivoice.dll')]
        assert len(fake.ov_synthesize.argtypes) == 3
        assert len(fake.ov_extract_voice_ref.argtypes) == 4
    finally:
        instance.close()
    instance.close()
    assert fake.context_frees == 1


def test_one_ukrainian_reference_two_other_languages_and_owned_copies(rig):
    np, _, fake, *_ = rig
    instance = model(rig)
    try:
        ja, rate_ja = instance.synthesize('reference', 'ja', '試験', steps=12, guidance=1.5)
        pl, rate_pl = instance.synthesize('reference', 'pl', 'Próba', duration=2.5)
        assert rate_ja == rate_pl == 24000
        np.testing.assert_array_equal(ja, [-.5, 0, .5])
        np.testing.assert_array_equal(pl, ja)
        assert fake.extractions == [(2, -.5, .25)]
        assert fake.ref_frees == 1 and fake.audio_frees == 2
        assert [r['language'] for r in fake.requests] == ['ja', 'pl']
        assert [r['text'] for r in fake.requests] == ['試験', 'Próba']
        for request in fake.requests:
            assert request['reference'] == 'Український зразок.'
            assert request['codes'] == [11, 12, 21, 22] and request['frames'] == 2
            assert request['seed'] == 19 and not request['cancelled']
        assert fake.requests[0]['steps'] == 12 and fake.requests[0]['guidance'] == 1.5
        assert fake.requests[1]['target'] == 25
    finally:
        instance.close()


@pytest.mark.parametrize('rate,channels,width', [(16000,1,2), (24000,2,2), (24000,1,1)])
def test_reference_geometry_rejected_before_native_extraction(rig, rate, channels, width):
    _, _, fake, refs, *_ = rig
    write_wav(refs / 'reference.wav', rate, channels, width)
    instance = model(rig)
    try:
        with pytest.raises(ValueError, match='24 kHz'):
            instance.synthesize('reference', 'pl', 'Próba')
        assert not fake.extractions and not fake.requests
    finally:
        instance.close()


def test_missing_transcript_before_native_extraction(rig):
    _, _, fake, refs, *_ = rig
    (refs / 'reference.txt').unlink()
    instance = model(rig)
    try:
        with pytest.raises(FileNotFoundError):
            instance.synthesize('reference', 'pl', 'Próba')
        assert not fake.extractions and not fake.requests
    finally:
        instance.close()


def test_reference_failure_freed_and_not_cached(rig):
    _, _, fake, *_ = rig
    instance = model(rig)
    try:
        fake.error = 'extract'
        with pytest.raises(RuntimeError, match='synthetic native error'):
            instance.synthesize('reference', 'pl', 'Próba')
        assert fake.ref_frees == 1 and not instance.cached_references
        fake.error = None
        instance.synthesize('reference', 'ja', '試験')
        assert fake.ref_frees == 2 and len(fake.extractions) == 2
    finally:
        instance.close()


def test_callback_cancellation_and_audio_release(rig):
    _, _, fake, *_ = rig
    instance = model(rig)
    try:
        samples, rate = instance.synthesize('reference', 'ja', '試験', cancelled=lambda: True)
        assert samples.size == 0 and rate == 24000
        assert fake.requests[-1]['cancelled'] and fake.audio_frees == 1
    finally:
        instance.close()


def test_native_synthesis_failure_releases_audio(rig):
    _, _, fake, *_ = rig
    instance = model(rig)
    try:
        fake.error = 'synth'
        with pytest.raises(RuntimeError, match='synthetic native error'):
            instance.synthesize('reference', 'pl', 'Próba')
        assert fake.audio_frees == 1
    finally:
        instance.close()


def test_native_initialization_failure(rig):
    _, _, fake, *_ = rig
    fake.error = 'init'
    with pytest.raises(RuntimeError, match='synthetic native error'):
        model(rig)
    assert fake.context_frees == 0 and not fake.extractions

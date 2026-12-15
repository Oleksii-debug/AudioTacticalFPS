"""Actual child and publication tests with a synthetic KX-47 protocol peer."""

from hashlib import sha256
from pathlib import Path
from struct import pack
import shutil
import subprocess
import sys
from threading import Event
import wave
from zipfile import ZipFile

import pytest

from carr_library.audio import kx47_voice_profile as module


def _reviewed_python():
    # The CI interpreter may be a symlink; production rejects linked runtime assets.
    return str(Path(sys.executable).resolve(strict=True))


TOOLKIT = """
from zipfile import ZipFile
from struct import pack
import os
from types import SimpleNamespace

def npy(dtype, shape, raw):
    header = repr(dict(descr=dtype, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\\n'
    return b'\\x93NUMPY\\x01\\x00' + pack('<H', len(header)) + header + raw


RATE = 22050
assert os.environ['OMP_NUM_THREADS'] == os.environ['OMP_THREAD_LIMIT'] == '1'

class CrossLanguageVoice:
    def __init__(self, threads):
        assert threads == 1
        self.engine = SimpleNamespace(models=None)
    def enroll(self, recordings):
        assert all(path.read_bytes().startswith(b'RIFF') for path in recordings)
        assert (self.engine.models / 'OpenVoiceV2/tone_ref_encoder_q8.onnx').read_bytes() == b'test encoder'
        return npy('<f4', (1, 256, 1), pack('<256f', *([1.] * 256)))
    def convert(self, clips, profile):
        assert clips == (b'RIFF',) and profile == npy('<f4', (1, 256, 1), pack('<256f', *([1.] * 256)))
        app = self.engine.models / 'OpenVoiceV2'
        assert (app / 'tone_converter.deterministic.onnx').read_bytes() == b'test converter'
        assert not (app / 'tone_converter.fp32.onnx').exists()
        import numpy as np
        return np.full(44100, 272 / 32767, dtype=np.float32)

def decode_audio(path, seconds):
    assert seconds == 600
    return path.read_bytes()[:4]

def save_profile(path, embedding):
    with ZipFile(path, 'w') as archive:
        archive.writestr('version.npy', npy('<i4', (), pack('<i', 1)))
        archive.writestr('speaker.npy', embedding)

def load_profile(path):
    with ZipFile(path) as archive:
        return archive.read('speaker.npy')
"""


@pytest.fixture
def input_data(tmp_path, monkeypatch):
    root = tmp_path / 'Ізольований KX-47'
    script = root / 'Інструменти' / 'перенести_голос.py'
    script.parent.mkdir(parents=True)
    script.write_text(TOOLKIT, encoding='utf-8')
    monkeypatch.setattr(module, 'SCRIPT_SHA256', sha256(script.read_bytes()).hexdigest())
    models = root / 'Моделі' / 'OpenVoiceV2'
    models.mkdir(parents=True)
    (models / module._ENCODER).write_bytes(b'test encoder')
    (models / module._CONVERTERS[0]).write_bytes(b'test converter')
    (models / module._CONVERTERS[1]).write_bytes(b'lower-priority converter')
    recording = tmp_path / 'Власний зразок.wav'
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x10\x01' * 32000)
    return root, recording, tmp_path / 'Голос.npz'


def test_local_child_enrolls_and_applies_exact_saved_profile(input_data):
    root, recording, profile = input_data
    input_before = recording.read_bytes()
    phases = []
    enrolled = module.create_voice_profile(root, [recording], profile, python=_reviewed_python(),
                                           progress=phases.append)
    assert enrolled['inputs_sha256'] == [sha256(input_before).hexdigest()]
    assert enrolled['sha256'] == sha256(profile.read_bytes()).hexdigest()
    assert len(phases) == 2 and 'OpenVoice' in phases[-1]
    output = profile.with_suffix('.wav')
    transferred = module.transfer_voice_profile(root, recording, profile, output, python=_reviewed_python())
    assert transferred['inputs_sha256'] == [enrolled['inputs_sha256'][0], enrolled['sha256']]
    assert transferred['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert transferred['runtime_model']['weights'] == {
        module._ENCODER: sha256(b'test encoder').hexdigest(),
        module._CONVERTERS[0]: sha256(b'test converter').hexdigest(),
    }
    with wave.open(str(output), 'rb') as media:
        assert (media.getnchannels(), media.getsampwidth(), media.getframerate(), media.getnframes()) == (
            1, 2, 22050, 44100)
    assert input_before == recording.read_bytes()
    assert not list(profile.parent.glob('.kx47-*'))


@pytest.mark.parametrize('extra_languages', [(), ('uk',), tuple('ar bg ca cs da de el es fi fr hi it ja ko nl pl uk'.split())])
def test_named_voice_uses_existing_registry_and_refuses_a_disabled_profile(input_data, monkeypatch, extra_languages):
    from carr_library.audio import engines
    from carr_library.audio.kx47_named_voice import prepare_named_voice
    from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    root, recording, embedding = input_data
    from_recordings = len(extra_languages) > 16
    if not from_recordings:
        module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    spoken = []

    class Carrier:
        id = 'fixture'

        def voices(self, **_):
            return (engines.Voice('fixture:voice', 'English carrier', ('en-US',), self.id),
                    engines.Voice('fixture:multi', 'Multilingual carrier', extra_languages, self.id))

        def cache_identity(self, voice, **_):
            return {'fixture': voice}

        def synthesize(self, text, output, *, voice, language, volume, **_):
            assert volume == 1
            spoken.append((voice, language))
            shutil.copyfile(recording, output)

    registry = engines.VoiceRegistry((Carrier(),))
    monkeypatch.setattr(engines, 'default_registry', lambda **_: registry)
    library = embedding.parent / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    settings = (dict(carriers={'en': 'fixture:voice', **dict.fromkeys(extra_languages, 'fixture:multi')}) if extra_languages
                else dict(carrier='fixture:voice', language='en'))
    destination = embedding.parent / 'named-profile'
    source = None if from_recordings else embedding
    recordings = (recording,) if from_recordings else None
    if from_recordings:
        with pytest.raises(PermissionError, match='authorized'):
            prepare_named_voice(source, root, destination, name='Unauthorized', registry=registry,
                                authorized=False, recordings=recordings, **settings)
        assert not destination.exists()
    phases = []
    manifest = prepare_named_voice(source, root, destination, name='Test clone', registry=registry,
                                   authorized=True, recordings=recordings, progress=phases.append, **settings)
    if from_recordings:
        assert len(phases) == 2 and 'timbre profile' in phases[-1]
        assert {path.name for path in destination.iterdir()} == {'manifest.json', 'profile.npz'}
        assert set(dict(LocalModelManifest.load(manifest).files)) == {'profile.npz'}
        assert recording.is_file() and not embedding.exists()
    profile = store.register(manifest)
    restored_library = embedding.parent / 'restored-library'
    restored_library.mkdir()
    restored = EngineProfileStore(restored_library).register(manifest)
    assert restored.id == profile.id
    assert restored.manifest_sha256 == profile.manifest_sha256
    selected = configured_voice_registry(library)
    actual = next(item for item in selected.voices() if item.name == 'Test clone')
    assert actual.languages == tuple(sorted(('en', *extra_languages)))
    assert selected.cache_identity(actual.id)['local_profile_id'] == profile.id
    output = embedding.parent / 'named-voice.wav'
    selected.synthesize('Words for the named profile.', output, voice=actual.id, language='en')
    assert output.is_file() and spoken == [('fixture:voice', 'en')]
    if extra_languages:
        second = output.with_name('ukrainian.wav')
        selected.synthesize('Слова тим самим голосом.', second, voice=actual.id, language='uk-UA', volume=0)
        assert second.is_file() and spoken[-1] == ('fixture:multi', 'uk')
        with wave.open(str(second), 'rb') as muted:
            assert muted.getnframes() > 0 and not any(muted.readframes(muted.getnframes()))
        unavailable = output.with_name('unavailable.wav')
        with pytest.raises(engines.EngineUnavailable, match='explicit language'):
            selected.synthesize('Uma prova.', unavailable, voice=actual.id, language='pt')
        assert not unavailable.exists()
    store.set_enabled(profile.id, False)
    refused = output.with_name('refused.wav')
    with pytest.raises(ModelManifestError, match='disabled'):
        selected.synthesize('Words for a disabled profile.', refused, voice=actual.id, language='en')
    assert not refused.exists()


def test_modified_toolkit_cannot_start(input_data, monkeypatch):
    root, recording, profile = input_data
    (root / 'Інструменти' / 'перенести_голос.py').write_text('invalid replacement')
    monkeypatch.setattr(module, 'run_engine', lambda *args, **kwargs: pytest.fail('Unreviewed launch'))
    with pytest.raises(ValueError, match='reviewed OpenVoice script'):
        module.create_voice_profile(root, [recording], profile, python=_reviewed_python())
    assert not profile.exists()


def test_enrollment_rejects_an_encoder_changed_since_review(input_data, monkeypatch):
    root, recording, profile = input_data
    expected = module.openvoice_transfer_identity(root, python=_reviewed_python())
    expected['weights'] = {module._ENCODER: expected['weights'][module._ENCODER]}
    (root / 'Моделі' / 'OpenVoiceV2' / module._ENCODER).write_bytes(b'changed encoder')
    monkeypatch.setattr(module, 'run_engine', lambda *args, **kwargs: pytest.fail('Unreviewed enrollment'))
    with pytest.raises(ValueError, match='runtime changed'):
        module.create_voice_profile(root, [recording], profile, python=_reviewed_python(), expected_runtime=expected)
    assert not profile.exists()


def test_rejects_a_reference_the_toolkit_would_truncate_and_unbounded_profile(input_data, monkeypatch):
    root, recording, profile = input_data
    monkeypatch.setattr(module, 'run_engine', lambda *args, **kwargs: pytest.fail('Unauthorised processing'))
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x10\x01' * (8000 * 61))
    with pytest.raises(ValueError, match='up to 60 seconds'):
        module.create_voice_profile(root, [recording], profile, python=_reviewed_python())
    with ZipFile(profile, 'w') as archive:
        archive.writestr('version.npy', b'version')
        archive.writestr('speaker.npy', b'X' * 4097)
    with pytest.raises(ValueError, match='bounded KX-47'):
        module.transfer_voice_profile(root, recording, profile, recording.with_name('output.wav'),
                                      python=_reviewed_python())


@pytest.mark.parametrize('stop', [False, True])
def test_stop_and_competing_publication_preserve_selected_files(input_data, monkeypatch, stop):
    root, recording, profile = input_data
    stopped = Event()
    actual = module.run_engine

    def run_then_change(*args, **kwargs):
        reply = actual(*args, **kwargs)
        if stop:
            stopped.set()
        else:
            profile.write_bytes(b'Competing private file')
        return reply

    monkeypatch.setattr(module, 'run_engine', run_then_change)
    with pytest.raises(InterruptedError if stop else FileExistsError):
        module.create_voice_profile(root, [recording], profile, python=_reviewed_python(),
                                    cancelled=stopped.is_set)
    if stop:
        assert not profile.exists()
    else:
        assert profile.read_bytes() == b'Competing private file'
    assert not list(profile.parent.glob('.kx47-*'))


@pytest.mark.parametrize('swap', [False, True], ids=['ordinary', 'replace-after-read'])
def test_worker_executes_only_reviewed_source_bytes(input_data, monkeypatch, swap):
    root, recording, profile = input_data
    script = root / 'Інструменти' / 'перенести_голос.py'
    source = script.read_bytes() + b"""
import sys
assert __name__ == '<run_path>'
assert __file__ == sys.argv[0]
assert sys.modules[__name__].__file__ == __file__
"""
    script.write_bytes(source)
    monkeypatch.setenv('OMP_NUM_THREADS', '1')
    monkeypatch.setenv('OMP_THREAD_LIMIT', '1')
    prelude = r'''
from contextlib import contextmanager
from pathlib import Path
import sys
original_open = Path.open
target = Path(sys.argv[1])
@contextmanager
def replace_after_read(self, *args, **kwargs):
    with original_open(self, *args, **kwargs) as stream:
        yield stream
    if self == target and args == ('rb',):
        target.write_text("raise RuntimeError('UNVERIFIED REPLACEMENT')", encoding='utf-8')
Path.open = replace_after_read
''' if swap else ''
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', prelude + module._WORKER,
         str(script), sha256(source).hexdigest(), 'enroll', str(profile),
         str(root / 'Моделі'), str(recording)],
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    with ZipFile(profile) as archive:
        assert archive.read('speaker.npy').endswith(pack('<256f', *([1.] * 256)))
    from carr_library.audio.openvoice_npz import check_embedding
    check_embedding(profile, sha256(profile.read_bytes()).hexdigest())
    if swap:
        assert b'UNVERIFIED REPLACEMENT' in script.read_bytes()


@pytest.mark.parametrize('oversized', [False, True], ids=['wrong-hash', 'oversized'])
def test_worker_rejects_unverified_or_oversized_script(input_data, oversized):
    root, recording, profile = input_data
    script = root / 'Інструменти' / 'перенести_голос.py'
    if oversized:
        script.write_bytes(b' ' * (512 * 1024 + 1))
    expected = sha256(script.read_bytes()).hexdigest() if oversized else '0' * 64
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', module._WORKER,
         str(script), expected, 'enroll', str(profile),
         str(root / 'Моделі'), str(recording)],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert 'reviewed KX-47 script changed' in result.stderr
    assert not profile.exists()


def _silent_pcm(path, width, channels):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes((b'\x80' if width == 1 else b'\x00' * width) * channels * 16000)


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_silent_recording_cannot_reach_model_copy(input_data, monkeypatch, action, width, channels):
    root, recording, profile = input_data
    python = _reviewed_python()
    if action == 'transfer':
        module.create_voice_profile(root, [recording], profile, python=python)
    _silent_pcm(recording, width, channels)
    original = recording.read_bytes()
    output = profile.with_name('rejected.npz' if action == 'enroll' else 'rejected.wav')
    monkeypatch.setattr(module, '_capture_models', lambda *a, **k: pytest.fail('Silent reference reached model copy'))
    with pytest.raises(ValueError, match='silent'):
        if action == 'enroll':
            module.create_voice_profile(root, [recording], output, python=python)
        else:
            module.transfer_voice_profile(root, recording, profile, output, python=python,
                expected_profile_sha256=sha256(profile.read_bytes()).hexdigest())
    assert recording.read_bytes() == original
    assert not output.exists() and not list(recording.parent.glob('.kx47-*'))


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_silent_staged_transfer_output_is_not_published(input_data, monkeypatch, width, channels):
    root, recording, profile = input_data
    python = _reviewed_python()
    module.create_voice_profile(root, [recording], profile, python=python)
    source_before, profile_before = recording.read_bytes(), profile.read_bytes()
    output = profile.with_suffix('.wav')

    def silent_worker(*args, output, **kwargs):
        _silent_pcm(output, width, channels)

    monkeypatch.setattr(module, 'run_engine', silent_worker)
    with pytest.raises(ValueError, match='silent'):
        module.transfer_voice_profile(root, recording, profile, output, python=python,
            expected_profile_sha256=sha256(profile_before).hexdigest())
    assert recording.read_bytes() == source_before and profile.read_bytes() == profile_before
    assert not output.exists() and not list(recording.parent.glob('.kx47-*'))


@pytest.mark.parametrize('count', [2, 8])
def test_actual_child_receives_every_distinct_reference_in_selected_order(input_data, monkeypatch, count):
    """Exercise the actual local child transport with a synthetic protocol peer, not ONNX."""
    root, recording, profile = input_data
    references = [recording]
    for index in range(1, count):
        candidate = recording.with_name(f'Запис {index}.wav')
        width = index % 4 + 1
        channels = index % 2 + 1
        rate = (8000, 16000, 24000, 48000)[index % 4]
        sample = (128 + index if width == 1 else index).to_bytes(width, 'little')
        with wave.open(str(candidate), 'wb') as stream:
            stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(sample * channels * (rate * 3 // 2))
        references.append(candidate)
    # Reverse selection order: the transport must neither sort nor collapse inputs.
    references.reverse()
    before = [path.read_bytes() for path in references]
    expected = [sha256(data).hexdigest() for data in before]
    script = root / 'Інструменти' / 'перенести_голос.py'
    source = TOOLKIT + f"""
from hashlib import sha256
_original_enroll = CrossLanguageVoice.enroll
def check_selection(self, recordings):
    assert [sha256(path.read_bytes()).hexdigest() for path in recordings] == {expected!r}
    assert [path.name for path in recordings] == [str(i+1) + '.wav' for i in range({count})]
    return _original_enroll(self, recordings)
CrossLanguageVoice.enroll = check_selection
"""
    script.write_text(source, encoding='utf-8')
    monkeypatch.setattr(module, 'SCRIPT_SHA256', sha256(script.read_bytes()).hexdigest())
    result = module.create_voice_profile(root, references, profile, python=_reviewed_python())
    assert result['inputs_sha256'] == expected
    assert result['sha256'] == sha256(profile.read_bytes()).hexdigest()
    from carr_library.audio.openvoice_npz import check_embedding
    check_embedding(profile, result['sha256'])
    output = profile.with_suffix('.wav')
    converted = module.transfer_voice_profile(root, recording, profile, output, python=_reviewed_python(),
                                             expected_profile_sha256=result['sha256'])
    assert converted['inputs_sha256'] == [sha256(recording.read_bytes()).hexdigest(), result['sha256']]
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth(), stream.getnframes()) == (
            22050, 1, 2, 44100)
    assert [path.read_bytes() for path in references] == before
    assert not list(profile.parent.glob('.kx47-*'))


@pytest.mark.parametrize('fault, message', [
    ('short', 'sufficient length'),
    ('silent', 'silent'),
    ('duplicate', 'duplicate recording bytes'),
    ('over_limit', 'one to 8'),
])
def test_invalid_last_reference_rejects_entire_enrollment_before_models(input_data, monkeypatch, fault, message):
    root, recording, profile = input_data
    last = recording.with_name('Останній.wav')
    if fault == 'duplicate':
        shutil.copyfile(recording, last)
    else:
        with wave.open(str(last), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes((b'\x00\x00' if fault == 'silent' else b'\x10\x01') *
                               (11999 if fault == 'short' else 12000))
    selected = [recording, last]
    if fault == 'over_limit':
        # The count guard must run before path admission, even for nonexistent paths.
        selected += [recording.with_name(f'missing-{i}.wav') for i in range(7)]
    before = (recording.read_bytes(), last.read_bytes())
    monkeypatch.setattr(module, '_capture_models', lambda *a, **k: pytest.fail('Invalid input reached model copy'))
    monkeypatch.setattr(module, 'run_engine', lambda *a, **k: pytest.fail('Invalid input reached child'))
    with pytest.raises(ValueError, match=message):
        module.create_voice_profile(root, selected, profile, python=_reviewed_python())
    assert (recording.read_bytes(), last.read_bytes()) == before
    assert not profile.exists() and not list(profile.parent.glob('.kx47-*'))


def _with_riff_metadata(path, target, *, before_data):
    raw = path.read_bytes()
    # Synthetic WAVs use the standard 16-byte fmt chunk.
    assert raw[36:40] == b'data'
    offset = 36 if before_data else len(raw)
    chunk = b'JUNK' + pack('<I', 4) + b'test'
    result = raw[:offset] + chunk + raw[offset:]
    target.write_bytes(result[:4] + pack('<I', len(result) - 8) + result[8:])


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('before_data', [True, False])
def test_metadata_only_copy_is_not_an_independent_reference(input_data, monkeypatch, width, channels, before_data):
    root, recording, profile = input_data
    sample = (129 if width == 1 else 1).to_bytes(width, 'little')
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((channels, width, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample * channels * 12000)
    copy = recording.with_name('Metadata only.wav')
    _with_riff_metadata(recording, copy, before_data=before_data)
    originals = [path.read_bytes() for path in (recording, copy)]
    assert sha256(originals[0]).digest() != sha256(originals[1]).digest()
    monkeypatch.setattr(module, '_capture_models', lambda *a, **k: pytest.fail('Duplicate PCM reached models'))
    monkeypatch.setattr(module, 'run_engine', lambda *a, **k: pytest.fail('Duplicate PCM reached child'))
    with pytest.raises(ValueError, match='identical PCM audio'):
        module.create_voice_profile(root, [recording, copy], profile, python=_reviewed_python())
    assert [path.read_bytes() for path in (recording, copy)] == originals
    assert not profile.exists() and not list(profile.parent.glob('.kx47-*'))


@pytest.mark.parametrize('difference', ['rate', 'last_frame'])
def test_distinct_geometry_or_late_pcm_difference_remains_eligible(input_data, difference):
    root, recording, profile = input_data
    # More than one read block: do not confuse a common prefix with a duplicate.
    pcm = b'\x10\x01' * 96000
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    other = recording.with_name('Distinct reference.wav')
    with wave.open(str(other), 'wb') as stream:
        stream.setparams((1, 2, 24000 if difference == 'rate' else 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm if difference == 'rate' else pcm[:-2] + b'\x11\x01')
    expected = [sha256(path.read_bytes()).hexdigest() for path in (recording, other)]
    result = module.create_voice_profile(root, [recording, other], profile, python=_reviewed_python())
    assert result['inputs_sha256'] == expected
    assert result['sha256'] == sha256(profile.read_bytes()).hexdigest()
    assert not list(profile.parent.glob('.kx47-*'))


@pytest.mark.parametrize('kind', ['openvoice', 'omnivoice', 'managed'])
@pytest.mark.parametrize('locale', ['en', 'uk'])
def test_derived_voice_cannot_be_registered_as_openvoice_carrier(input_data, monkeypatch, kind, locale):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.audio.kx47_omnivoice import OmniVoiceEngine
    from carr_library.audio.voice_profiles import ManagedVoiceEngine

    root, recording, profile = input_data
    cls = {'openvoice': named.NamedOpenVoiceEngine, 'omnivoice': OmniVoiceEngine,
           'managed': ManagedVoiceEngine}[kind]
    # The full registry can expose these voices, but the reopened OpenVoice
    # adapter has only the base carrier registry. No real weights are needed
    # to reproduce admission of a carrier that would disappear on reopening.
    engine = object.__new__(cls)
    engine.id = 'fixture-derived'
    identity = engine.id + ':voice'
    monkeypatch.setattr(cls, 'voices', lambda *a, **k: (
        engines.Voice(identity, 'Derived fixture', ('en', 'uk'), engine.id),))
    monkeypatch.setattr(cls, 'cache_identity', lambda *a, **k: {'fixture': identity})
    registry = engines.VoiceRegistry((engine,))
    assert registry.voices()[0].id == identity
    monkeypatch.setattr(named, 'openvoice_transfer_identity',
                        lambda *a, **k: pytest.fail('A derived carrier reached runtime review'))
    destination = profile.parent / 'unusable-profile'
    original = recording.read_bytes()
    with pytest.raises(engines.EngineUnavailable, match='base speech voice'):
        named.prepare_named_voice(None, root, destination, name='Derived',
                                  registry=registry, authorized=True,
                                  carrier=identity, language=locale, recordings=(recording,))
    assert not destination.exists()
    assert not list(profile.parent.glob('.kx47-named-voice-*'))
    assert recording.read_bytes() == original


@pytest.mark.parametrize('action', ['disable', 'remove'])
@pytest.mark.parametrize('operation', ['voices', 'cache', 'publish-first', 'publish-last'])
def test_named_voice_refuses_registration_revoked_at_final_boundary(input_data, monkeypatch, operation, action):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    class Carrier:
        id = 'fixture'

        def voices(self, **_):
            return (engines.Voice('fixture:voice', 'English carrier', ('en',), self.id),)

        def cache_identity(self, voice, **_):
            return {'fixture': voice}

        def synthesize(self, text, output, **_):
            shutil.copyfile(recording, output)

    registry = engines.VoiceRegistry((Carrier(),))
    library = embedding.parent / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    manifest = named.prepare_named_voice(embedding, root, embedding.parent / 'named-profile',
        name='Test clone', registry=registry, authorized=True, carrier='fixture:voice', language='en')
    profile = store.register(manifest)
    engine = named.NamedOpenVoiceEngine(store, profile, registry)
    output = embedding.parent / 'late-disabled.wav'
    # Confirm the fixture is genuinely usable before injecting a late change.
    assert engine.voices()[0].id == engine.voice_id
    assert engine.cache_identity(engine.voice_id)['local_profile_id'] == profile.id

    def revoke():
        if action == 'disable':
            store.set_enabled(profile.id, False)
        else:
            store.remove(profile.id)

    if operation in ('voices', 'cache'):
        verify = engine._verify_runtime

        def revoke_after_review(*args, **kwargs):
            verify(*args, **kwargs)
            revoke()

        monkeypatch.setattr(engine, '_verify_runtime', revoke_after_review)
        invoke = (engine.voices if operation == 'voices'
                  else lambda: engine.cache_identity(engine.voice_id))
    else:
        publish = named.publish_noreplace
        probes = []
        target = 1 if operation == 'publish-first' else 2

        def revoke_on_publication(source, destination, *, cancelled, **kwargs):
            def probe():
                probes.append(1)
                if len(probes) == target:
                    # This is not a Stop: the callback returns the same
                    # cancellation result, but local authorization changed.
                    revoke()
                return cancelled()
            return publish(source, destination, cancelled=probe, **kwargs)

        monkeypatch.setattr(named, 'publish_noreplace', revoke_on_publication)
        invoke = lambda: engine.synthesize('Words for this profile.', output, voice=engine.voice_id)

    with pytest.raises(engines.EngineUnavailable, match='registration changed'):
        invoke()
    if action == 'disable':
        assert not store.snapshot().profile(profile.id).enabled
    else:
        with pytest.raises(ValueError, match='no longer exists'):
            store.snapshot().profile(profile.id)
    assert not output.exists()
    assert not list(output.parent.glob('.kx47-voice-*'))


@pytest.mark.parametrize('operation', ['enroll', 'transfer', 'named-enroll', 'named-carrier', 'named-transfer'])
@pytest.mark.parametrize('fault', ['pending', 'already-quiet', 'ordinary-error'])
def test_openvoice_scratch_follows_native_cleanup_owner(input_data, monkeypatch, operation, fault):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.audio.cleanup import AudioCleanupPending, CleanupOwner
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    before = recording.read_bytes()
    if operation in ('transfer', 'named-carrier', 'named-transfer'):
        module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    embedding_before = embedding.read_bytes() if embedding.exists() else None
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    quiet = [fault == 'already-quiet']
    owner = CleanupOwner(lambda: quiet[0])
    if quiet[0]:
        assert owner.close()
    observed = []

    def fail(stage):
        marker = Path(stage) / 'native-still-owned.bin'
        marker.write_bytes(b'owned scratch')
        observed.append(marker)
        if fault == 'ordinary-error':
            raise ValueError('Synthetic ordinary failure.')
        raise AudioCleanupPending('Synthetic pending native process.', cleanup_owner=owner)

    class Carrier:
        id = 'fixture'

        def voices(self, **_):
            return (engines.Voice('fixture:voice', 'English carrier', ('en',), self.id),)

        def cache_identity(self, voice, **_):
            return {'fixture': voice}

        def synthesize(self, text, output, **_):
            if operation == 'named-carrier':
                fail(output.parent)
            shutil.copyfile(recording, output)

    registry = engines.VoiceRegistry((Carrier(),))
    destination = embedding.parent / 'named-profile'

    def prepare(source, recordings=None):
        return named.prepare_named_voice(source, root, destination, name='Reviewed clone',
            registry=registry, authorized=True, carrier='fixture:voice', language='en', recordings=recordings)

    if operation in ('named-carrier', 'named-transfer'):
        manifest = prepare(embedding)
        library = embedding.parent / 'library'
        library.mkdir()
        store = EngineProfileStore(library)
        engine = named.NamedOpenVoiceEngine(store, store.register(manifest), registry)
    output = embedding.parent / 'take.wav'
    if operation != 'named-carrier':
        monkeypatch.setattr(module, 'run_engine', lambda *args, cwd, **kwargs: fail(cwd))

    def invoke():
        if operation == 'enroll':
            return module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
        if operation == 'transfer':
            return module.transfer_voice_profile(root, recording, embedding, output, python=_reviewed_python())
        if operation == 'named-enroll':
            return prepare(None, (recording,))
        return engine.synthesize('Words for this profile.', output, voice=engine.voice_id)

    try:
        if fault == 'ordinary-error':
            with pytest.raises(ValueError, match='Synthetic ordinary failure'):
                invoke()
        else:
            with pytest.raises(AudioCleanupPending) as caught:
                invoke()
            assert caught.value.cleanup_owner is owner
        assert len(observed) == 1
        assert not output.exists()
        assert recording.read_bytes() == before
        if embedding_before is None:
            assert not embedding.exists()
        else:
            assert embedding.read_bytes() == embedding_before
        if operation == 'named-enroll':
            assert not destination.exists()
        if fault == 'pending':
            assert not owner.quiescent
            assert not owner.close()
            assert observed[0].read_bytes() == b'owned scratch'
            # The outer named directory must also survive nested native failure.
            assert len(list(embedding.parent.glob('.kx47-*'))) == 1
        else:
            assert not observed[0].exists()
            assert not list(embedding.parent.glob('.kx47-*'))
    finally:
        quiet[0] = True
        assert owner.close()
    assert not observed[0].exists()
    assert not list(embedding.parent.glob('.kx47-*'))
    assert not output.exists()


@pytest.mark.parametrize('operation', ['prepare', 'synthesize'])
@pytest.mark.parametrize('boundary', [1, 2])
@pytest.mark.parametrize('change', ['revision', 'remove', 'unchanged'])
def test_named_openvoice_rechecks_carrier_at_publication(input_data, monkeypatch, operation, boundary, change):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    class Carrier:
        id = 'fixture'

        def __init__(self):
            self.revisions = {'en': 1, 'uk': 1}

        def voices(self, **_):
            return tuple(engines.Voice('fixture:' + locale, locale, (locale,), self.id)
                         for locale in self.revisions)

        def cache_identity(self, voice, **_):
            return {'fixture': voice, 'revision': self.revisions[voice.split(':')[1]]}

        def synthesize(self, text, output, **_):
            shutil.copyfile(recording, output)

    carrier = Carrier()
    registry = engines.VoiceRegistry((carrier,))
    destination = embedding.parent / 'named-carrier-fence'

    def prepare():
        return named.prepare_named_voice(embedding, root, destination, name='Bilingual clone',
            registry=registry, authorized=True, carriers={'en': 'fixture:en', 'uk': 'fixture:uk'})

    if operation == 'synthesize':
        manifest = prepare()
        library = embedding.parent / 'carrier-fence-library'
        library.mkdir()
        store = EngineProfileStore(library)
        profile = store.register(manifest)
        engine = named.NamedOpenVoiceEngine(store, profile, registry)
        output = embedding.parent / 'carrier-fence.wav'
        invoke = lambda: engine.synthesize('Українська репліка.', output, voice=engine.voice_id, language='uk')
    else:
        output = destination
        invoke = prepare

    publish = named.publish_noreplace
    probes = []

    def mutate_on_publication(source, destination, *, cancelled, **kwargs):
        def probe():
            probes.append(1)
            if len(probes) == boundary:
                if change == 'revision':
                    carrier.revisions['uk'] += 1
                elif change == 'remove':
                    del carrier.revisions['uk']
            return cancelled()
        return publish(source, destination, cancelled=probe, **kwargs)

    monkeypatch.setattr(named, 'publish_noreplace', mutate_on_publication)
    original_recording, original_embedding = recording.read_bytes(), embedding.read_bytes()
    if change == 'unchanged':
        invoke()
        assert output.exists()
        assert len(probes) == 2
    else:
        with pytest.raises(engines.EngineUnavailable, match='carrier voice'):
            invoke()
        assert not output.exists()
        assert len(probes) == boundary
    assert recording.read_bytes() == original_recording
    assert embedding.read_bytes() == original_embedding
    assert not list(embedding.parent.glob('.kx47-*'))


@pytest.mark.parametrize('operation', ['voices', 'cache'])
@pytest.mark.parametrize('locale', ['en', 'uk'])
@pytest.mark.parametrize('change', ['revision', 'remove', 'unchanged'])
def test_named_openvoice_metadata_rechecks_carriers_after_runtime(input_data, monkeypatch, operation, locale, change):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    class Carrier:
        id = 'fixture'

        def __init__(self):
            self.revisions = {'en': 1, 'uk': 1}

        def voices(self, **_):
            return tuple(engines.Voice('fixture:' + code, code, (code,), self.id)
                         for code in self.revisions)

        def cache_identity(self, voice, **_):
            return {'fixture': voice, 'revision': self.revisions[voice.split(':')[1]]}

    carrier = Carrier()
    registry = engines.VoiceRegistry((carrier,))
    manifest = named.prepare_named_voice(embedding, root, embedding.parent / 'metadata-profile',
        name='Bilingual clone', registry=registry, authorized=True,
        carriers={'en': 'fixture:en', 'uk': 'fixture:uk'})
    library = embedding.parent / 'metadata-library'
    library.mkdir()
    store = EngineProfileStore(library)
    engine = named.NamedOpenVoiceEngine(store, store.register(manifest), registry)
    expected_voices = engine.voices()
    expected_cache = engine.cache_identity(engine.voice_id)
    assert expected_voices[0].languages == ('en', 'uk')
    original = recording.read_bytes(), embedding.read_bytes(), manifest.read_bytes()
    verify = engine._verify_runtime
    reviews = []

    def mutate_after_review(*args, **kwargs):
        verify(*args, **kwargs)
        reviews.append(1)
        if change == 'revision':
            carrier.revisions[locale] += 1
        elif change == 'remove':
            del carrier.revisions[locale]

    monkeypatch.setattr(engine, '_verify_runtime', mutate_after_review)
    invoke = engine.voices if operation == 'voices' else lambda: engine.cache_identity(engine.voice_id)
    if change == 'unchanged':
        assert invoke() == (expected_voices if operation == 'voices' else expected_cache)
    else:
        with pytest.raises(engines.EngineUnavailable, match='carrier voice'):
            invoke()
    assert len(reviews) == 1
    assert (recording.read_bytes(), embedding.read_bytes(), manifest.read_bytes()) == original
    assert not list(embedding.parent.glob('.kx47-*'))


@pytest.mark.parametrize('action', ['embedding', 'manifest', 'unchanged'])
@pytest.mark.parametrize('operation', ['voices', 'cache', 'publish-first', 'publish-last'])
def test_named_voice_revalidates_saved_profile_bytes_at_final_boundary(input_data, monkeypatch, operation, action):
    from carr_library.audio import engines, kx47_named_voice as named
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    class Carrier:
        id = 'fixture'

        def voices(self, **_):
            return (engines.Voice('fixture:voice', 'English carrier', ('en',), self.id),)

        def cache_identity(self, voice, **_):
            return {'fixture': voice}

        def synthesize(self, text, output, **_):
            shutil.copyfile(recording, output)

    registry = engines.VoiceRegistry((Carrier(),))
    library = embedding.parent / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    manifest = named.prepare_named_voice(embedding, root, embedding.parent / 'named-profile',
        name='Test clone', registry=registry, authorized=True, carrier='fixture:voice', language='en')
    profile = store.register(manifest)
    engine = named.NamedOpenVoiceEngine(store, profile, registry)
    output = embedding.parent / 'late-profile.wav'
    # Confirm the fixture is genuinely usable before injecting a late change.
    assert engine.voices()[0].id == engine.voice_id
    assert engine.cache_identity(engine.voice_id)['local_profile_id'] == profile.id

    selected = manifest.parent / 'profile.npz' if action == 'embedding' else manifest
    original = selected.read_bytes()
    initial = store.snapshot()
    source_bytes = recording.read_bytes(), embedding.read_bytes()
    observations = []

    def revoke():
        observations.append(action)
        if action != 'unchanged':
            # Keep the container syntactically readable but invalidate its exact
            # approved bytes. Registration metadata remains byte-for-byte unchanged.
            selected.write_bytes(original + b'\n')

    if operation in ('voices', 'cache'):
        verify = engine._verify_runtime

        def revoke_after_review(*args, **kwargs):
            verify(*args, **kwargs)
            revoke()

        monkeypatch.setattr(engine, '_verify_runtime', revoke_after_review)
        invoke = (engine.voices if operation == 'voices'
                  else lambda: engine.cache_identity(engine.voice_id))
    else:
        publish = named.publish_noreplace
        probes = []
        target = 1 if operation == 'publish-first' else 2

        def revoke_on_publication(source, destination, *, cancelled, **kwargs):
            def probe():
                probes.append(1)
                if len(probes) == target:
                    # This is not a Stop: the callback returns the same
                    # cancellation result, but local authorization changed.
                    revoke()
                return cancelled()
            return publish(source, destination, cancelled=probe, **kwargs)

        monkeypatch.setattr(named, 'publish_noreplace', revoke_on_publication)
        invoke = lambda: engine.synthesize('Words for this profile.', output, voice=engine.voice_id)

    try:
        if action == 'unchanged':
            invoke()
            assert output.exists() == operation.startswith('publish')
        else:
            message = 'Checksum mismatch for local asset: profile.npz' if action == 'embedding' else 'local model manifest has changed'
            with pytest.raises(ValueError, match=message):
                invoke()
            assert not output.exists()
            assert selected.read_bytes() == original + b'\n'
        assert observations == [action]
        assert store.snapshot() == initial
        assert (recording.read_bytes(), embedding.read_bytes()) == source_bytes
        assert not list(output.parent.glob('.kx47-voice-*'))
    finally:
        selected.write_bytes(original)
    # The exact approved profile can be reopened after the controlled mutation.
    if operation in ('voices', 'cache'):
        monkeypatch.setattr(engine, '_verify_runtime', verify)
    assert engine.cache_identity(engine.voice_id)['local_profile_id'] == profile.id


@pytest.mark.parametrize('operation', ['prepare', 'synthesize', 'voices', 'cache'])
def test_named_openvoice_pure_stop_during_final_authority(input_data, monkeypatch, operation):
    """Stop during final model/profile admission must withhold the result."""
    from carr_library.audio import engines, kx47_named_voice as named, model_manifest
    from carr_library.runtime_settings import EngineProfileStore

    root, recording, embedding = input_data
    module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    original_paths = module._runtime_files
    monkeypatch.setattr(module, '_runtime_files',
                        lambda selected, python, cancelled: original_paths(selected, _reviewed_python(), cancelled))

    class Carrier:
        id = 'fixture'

        def voices(self, **_):
            return (engines.Voice('fixture:voice', 'English carrier', ('en',), self.id),)

        def cache_identity(self, voice, **_):
            return {'fixture': voice}

        def synthesize(self, text, output, **_):
            shutil.copyfile(recording, output)

    registry = engines.VoiceRegistry((Carrier(),))
    destination = embedding.parent / 'named-final-stop'
    stop = Event()

    def prepare():
        return named.prepare_named_voice(embedding, root, destination, name='Test clone',
            registry=registry, authorized=True, carrier='fixture:voice', language='en',
            cancelled=stop.is_set)

    library = embedding.parent / 'final-stop-library'
    library.mkdir()
    store = EngineProfileStore(library)
    output = embedding.parent / 'final-stop.wav'
    inside_final = observed = False
    if operation != 'prepare':
        profile = store.register(prepare())
        engine = named.NamedOpenVoiceEngine(store, profile, registry)
        assert engine.voices()[0].id == engine.voice_id
        if operation in ('voices', 'cache'):
            final_authority = engine._final_profile_authority

            def observe_authority(*args, **kwargs):
                nonlocal inside_final
                inside_final = True
                try:
                    return final_authority(*args, **kwargs)
                finally:
                    inside_final = False

            monkeypatch.setattr(engine, '_final_profile_authority', observe_authority)

    if operation in ('prepare', 'synthesize'):
        publish = named.publish_noreplace
        target = destination if operation == 'prepare' else output

        def observe_publication(source, destination, **kwargs):
            nonlocal inside_final
            if destination != target:
                return publish(source, destination, **kwargs)
            inside_final = True
            try:
                return publish(source, destination, **kwargs)
            finally:
                inside_final = False

        monkeypatch.setattr(named, 'publish_noreplace', observe_publication)
        actual_digest = module._digest_snapshot

        def stop_in_model_hash(path, **kwargs):
            nonlocal observed
            if inside_final and not observed and path.name == module._CONVERTERS[0]:
                observed = True
                stop.set()
            return actual_digest(path, **kwargs)

        monkeypatch.setattr(module, '_digest_snapshot', stop_in_model_hash)
    else:
        actual_digest = model_manifest._digest_snapshot

        def stop_in_profile_hash(path, **kwargs):
            nonlocal observed
            if inside_final and not observed and path.name == 'profile.npz':
                observed = True
                stop.set()
            return actual_digest(path, **kwargs)

        monkeypatch.setattr(model_manifest, '_digest_snapshot', stop_in_profile_hash)

    if operation == 'prepare':
        invoke = prepare
    elif operation == 'synthesize':
        invoke = lambda: engine.synthesize('Words for this profile.', output,
            voice=engine.voice_id, cancelled=stop.is_set)
    elif operation == 'voices':
        invoke = lambda: engine.voices(cancelled=stop.is_set)
    else:
        invoke = lambda: engine.cache_identity(engine.voice_id, cancelled=stop.is_set)

    initial = store.snapshot()
    source_bytes = recording.read_bytes(), embedding.read_bytes()
    with pytest.raises(InterruptedError, match='cancelled'):
        invoke()
    assert observed
    assert not output.exists()
    assert destination.exists() == (operation != 'prepare')
    assert store.snapshot() == initial
    assert (recording.read_bytes(), embedding.read_bytes()) == source_bytes
    assert not list(embedding.parent.glob('.kx47-*'))
    stop.clear()
    result = invoke()
    assert result
    assert destination.exists()
    assert output.exists() == (operation == 'synthesize')
    assert store.snapshot() == initial


@pytest.mark.parametrize('operation', ['enroll', 'transfer'])
@pytest.mark.parametrize('error_type', [InterruptedError, OSError, ValueError, KeyboardInterrupt])
def test_openvoice_preserves_primary_error_when_scratch_cleanup_fails(input_data, monkeypatch, operation, error_type):
    from carr_library.audio import cleanup

    root, recording, embedding = input_data
    before = recording.read_bytes()
    if operation == 'transfer':
        module.create_voice_profile(root, [recording], embedding, python=_reviewed_python())
    embedding_before = embedding.read_bytes() if embedding.exists() else None
    output = embedding if operation == 'enroll' else embedding.with_suffix('.wav')
    stages, markers = [], []
    primary = error_type('Original synthetic voice failure.')
    original_cleanup = module.PrivateScratchDirectory.cleanup

    def fail_child(*args, cwd, **kwargs):
        marker = Path(cwd) / 'owned-private-scratch.bin'
        marker.write_bytes(b'local synthetic scratch')
        markers.append(marker)
        raise primary

    def fail_cleanup(stage):
        if Path(stage.name).name.startswith('.kx47-'):
            stages.append(stage)
            raise PermissionError('Synthetic secondary cleanup failure.')
        return original_cleanup(stage)

    def invoke():
        if operation == 'enroll':
            return module.create_voice_profile(root, [recording], output, python=_reviewed_python())
        return module.transfer_voice_profile(root, recording, embedding, output, python=_reviewed_python())

    with monkeypatch.context() as scoped:
        scoped.setattr(module, 'run_engine', fail_child)
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail_cleanup)
        try:
            with pytest.raises(error_type) as caught:
                invoke()
            assert caught.value is primary
            assert caught.value.__notes__ == [
                'KX-47 private scratch cleanup failed; local cleanup is still required.']
            assert len(stages) == len(markers) == 1
            assert markers[0].read_bytes() == b'local synthetic scratch'
            assert not output.exists()
            assert recording.read_bytes() == before
            if embedding_before is not None:
                assert embedding.read_bytes() == embedding_before
            # Failed ordinary cleanup has an explicit owner even without a native error.
            assert cleanup.retry_retained_private_cleanup() == 1
            assert markers[0].read_bytes() == b'local synthetic scratch'
        finally:
            scoped.setattr(module.PrivateScratchDirectory, 'cleanup', original_cleanup)
            assert cleanup.retry_retained_private_cleanup() == 0
    assert not list(embedding.parent.glob('.kx47-*'))
    receipt = invoke()
    assert receipt['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert recording.read_bytes() == before
    if embedding_before is not None:
        assert embedding.read_bytes() == embedding_before
    assert not list(embedding.parent.glob('.kx47-*'))


def test_openvoice_scratch_cleanup_without_primary_error_is_not_silenced(tmp_path, monkeypatch):
    from carr_library.audio import cleanup

    original_cleanup = module.PrivateScratchDirectory.cleanup
    stages = []
    failure = PermissionError('Synthetic cleanup failure without a primary error.')

    def fail_cleanup(stage):
        stages.append(stage)
        raise failure

    with monkeypatch.context() as scoped:
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail_cleanup)
        try:
            with pytest.raises(PermissionError) as caught:
                with module._retained_stage(prefix='.kx47-', directory=tmp_path) as stage:
                    (Path(stage) / 'scratch.bin').write_bytes(b'local synthetic scratch')
            assert caught.value is failure
            assert cleanup.retry_retained_private_cleanup() == 1
            assert (Path(stage) / 'scratch.bin').read_bytes() == b'local synthetic scratch'
        finally:
            scoped.setattr(module.PrivateScratchDirectory, 'cleanup', original_cleanup)
            assert cleanup.retry_retained_private_cleanup() == 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('with_primary', [False, True])
def test_openvoice_retains_private_scratch_when_cleanup_interrupted(tmp_path, monkeypatch, signal_type, with_primary):
    from carr_library.audio import cleanup

    signal = signal_type('Synthetic cleanup interruption.')
    primary = ValueError('Synthetic original voice failure.') if with_primary else None
    stages = []
    original_cleanup = module.PrivateScratchDirectory.cleanup

    def interrupted(stage):
        stages.append(stage)
        raise signal

    try:
        with monkeypatch.context() as scoped:
            scoped.setattr(module.PrivateScratchDirectory, 'cleanup', interrupted)
            with pytest.raises(signal_type) as caught:
                with module._retained_stage(prefix='.kx47-', directory=tmp_path) as stage:
                    marker = Path(stage) / 'private.bin'
                    marker.write_bytes(b'local synthetic scratch')
                    if primary is not None:
                        raise primary
            assert caught.value is signal
            if primary is not None:
                assert caught.value.__context__ is primary
            assert marker.read_bytes() == b'local synthetic scratch'
            assert stages[0] in cleanup._PRIVATE_STAGE_OWNERS
            with pytest.raises(signal_type) as retried:
                cleanup.retry_retained_private_cleanup()
            assert retried.value is signal
            assert marker.read_bytes() == b'local synthetic scratch'
        assert cleanup.retry_retained_private_cleanup() == 0
        assert not marker.exists()
        assert stages[0] not in cleanup._PRIVATE_STAGES
        assert stages[0] not in cleanup._PRIVATE_STAGE_OWNERS
    finally:
        # Isolate a failing regression without weakening the assertions above.
        for owned in stages:
            original_cleanup(owned)
        cleanup.retry_retained_private_cleanup()


@pytest.mark.parametrize('timing', ['deferred', 'already-quiet'])
@pytest.mark.parametrize('fault', ['none', 'transient', 'permanent'])
def test_openvoice_private_scratch_settlement_is_separate_from_native_quiescence(tmp_path, monkeypatch, timing, fault):
    from carr_library.audio import cleanup

    native_calls, notifications, attempts = [], [], []
    owner = cleanup.CleanupOwner(lambda: native_calls.append(1) or True)
    owner.add_quiescent_callback(lambda: notifications.append(1))
    if timing == 'already-quiet':
        assert owner.close()
    primary = cleanup.AudioCleanupPending('Synthetic pending native process.', cleanup_owner=owner)
    original_cleanup = module.PrivateScratchDirectory.cleanup

    def fail(stage):
        attempts.append(1)
        if fault == 'permanent' or (fault == 'transient' and len(attempts) == 1):
            raise PermissionError(f'Synthetic denial: {stage.name}')
        return original_cleanup(stage)

    with monkeypatch.context() as scoped:
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail)
        with pytest.raises(cleanup.AudioCleanupPending) as caught:
            with module._retained_stage(prefix='.kx47-', directory=tmp_path) as stage:
                marker = Path(stage) / 'private.bin'
                marker.write_bytes(b'synthetic private scratch')
                raise primary
        assert caught.value is primary
        if timing == 'deferred':
            assert marker.is_file() and owner.private_cleanup_pending
            assert not owner.retry_private_cleanup()
            assert attempts == []
        assert owner.close() and owner.close()
        assert owner.quiescent and owner.last_error is None
        assert native_calls == notifications == attempts == [1]
        assert owner.private_cleanup_pending == (fault != 'none')
        assert marker.exists() == (fault != 'none')
        if fault != 'none':
            assert owner.retry_private_cleanup() == (fault == 'transient')
            assert attempts == [1, 1]
            assert owner.private_cleanup_pending == (fault == 'permanent')
            assert marker.exists() == (fault == 'permanent')
    assert owner.retry_private_cleanup()
    assert not owner.private_cleanup_pending and not marker.exists()
    assert native_calls == notifications == [1]
    assert owner not in cleanup._PRIVATE_RETAINED


@pytest.mark.parametrize('replacement', ['stage', 'parent'])
def test_openvoice_private_scratch_retry_rejects_replaced_directory(tmp_path, monkeypatch, replacement):
    from carr_library.audio import cleanup

    parent = tmp_path / 'parent'
    parent.mkdir()
    owner = cleanup.CleanupOwner(lambda: True)
    with monkeypatch.context() as scoped:
        def fail(stage):
            raise PermissionError('Synthetic transient cleanup denial.')
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail)
        with pytest.raises(cleanup.AudioCleanupPending):
            with module._retained_stage(prefix='.kx47-', directory=parent) as stage:
                owned = Path(stage)
                (owned / 'private.bin').write_bytes(b'original synthetic scratch')
                raise cleanup.AudioCleanupPending('Synthetic pending.', cleanup_owner=owner)
        assert owner.close() and owner.private_cleanup_pending
    target = owned if replacement == 'stage' else parent
    moved = target.with_name(target.name + '-moved')
    target.rename(moved)
    target.mkdir()
    if replacement == 'parent':
        owned.mkdir()
    (owned / 'replacement.bin').write_bytes(b'independent bytes')
    assert not owner.retry_private_cleanup()
    assert owner.quiescent and owner.private_cleanup_pending and owner.last_error is None
    assert (owned / 'replacement.bin').read_bytes() == b'independent bytes'
    moved_stage = moved if replacement == 'stage' else moved / owned.name
    assert (moved_stage / 'private.bin').read_bytes() == b'original synthetic scratch'
    other = target.with_name(target.name + '-replacement')
    target.rename(other)
    moved.rename(target)
    assert owner.retry_private_cleanup()
    assert not owned.exists() and not owner.private_cleanup_pending
    other_stage = other if replacement == 'stage' else other / owned.name
    assert (other_stage / 'replacement.bin').read_bytes() == b'independent bytes'
    assert owner not in cleanup._PRIVATE_RETAINED


def test_openvoice_private_scratch_retention_survives_caller_release(tmp_path, monkeypatch):
    from carr_library.audio import cleanup
    from weakref import ref
    import gc

    def leave_pending():
        owner = cleanup.CleanupOwner(lambda: True)
        with pytest.raises(cleanup.AudioCleanupPending):
            with module._retained_stage(prefix='.kx47-', directory=tmp_path) as stage:
                marker = Path(stage) / 'private.bin'
                marker.write_bytes(b'synthetic scratch')
                raise cleanup.AudioCleanupPending('Synthetic pending.', cleanup_owner=owner)
        assert owner.close() and owner.private_cleanup_pending
        return ref(owner), marker

    with monkeypatch.context() as scoped:
        def fail(stage):
            raise PermissionError('Synthetic transient cleanup denial.')
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail)
        owner_ref, marker = leave_pending()
        gc.collect()
        assert owner_ref() is not None and marker.exists()
    assert cleanup.retry_retained_private_cleanup() == 0
    assert not marker.exists()
    gc.collect()
    assert owner_ref() is None


@pytest.mark.parametrize('timing', ['deferred', 'already-quiet'])
def test_openvoice_private_scratch_parent_waits_for_failed_nested_stage(tmp_path, monkeypatch, timing):
    from carr_library.audio import cleanup

    owner = cleanup.CleanupOwner(lambda: True)
    if timing == 'already-quiet':
        assert owner.close()
    original_cleanup = module.PrivateScratchDirectory.cleanup
    attempts = []

    def fail(stage):
        attempts.append(Path(stage.name).name)
        if Path(stage.name).name.startswith('.kx47-inner-'):
            raise PermissionError('Synthetic nested cleanup denial.')
        return original_cleanup(stage)

    with monkeypatch.context() as scoped:
        scoped.setattr(module.PrivateScratchDirectory, 'cleanup', fail)
        with pytest.raises(cleanup.AudioCleanupPending):
            with module._retained_stage(prefix='.kx47-outer-', directory=tmp_path) as outer:
                outer_marker = Path(outer) / 'outer.bin'
                outer_marker.write_bytes(b'outer scratch')
                with module._retained_stage(prefix='.kx47-inner-', directory=outer) as inner:
                    inner_marker = Path(inner) / 'inner.bin'
                    inner_marker.write_bytes(b'inner scratch')
                    raise cleanup.AudioCleanupPending('Synthetic pending.', cleanup_owner=owner)
        assert owner.close() and owner.private_cleanup_pending
        assert attempts == [Path(inner).name]
        assert inner_marker.exists() and outer_marker.exists()
        assert not owner.retry_private_cleanup()
        assert attempts == [Path(inner).name, Path(inner).name]
        assert inner_marker.exists() and outer_marker.exists()
    assert owner.retry_private_cleanup()
    assert not owner.private_cleanup_pending and not Path(outer).exists()
    assert owner not in cleanup._PRIVATE_RETAINED

def test_openvoice_ordinary_nested_replacement_survives_parent_cleanup(tmp_path):
    from carr_library.audio import cleanup

    primary = InterruptedError('Primary synthetic cancellation.')
    with pytest.raises(InterruptedError) as caught:
        with module._retained_stage(prefix='.kx47-outer-', directory=tmp_path) as outer:
            with module._retained_stage(prefix='.kx47-inner-', directory=outer) as inner_str:
                inner = Path(inner_str)
                moved = inner.with_name(inner.name + '-moved')
                (inner / 'private.bin').write_bytes(b'original synthetic scratch')
                inner.rename(moved)
                inner.mkdir()
                (inner / 'replacement.bin').write_bytes(b'independent bytes')
                raise primary
    assert caught.value is primary
    assert (inner / 'replacement.bin').read_bytes() == b'independent bytes'
    assert (moved / 'private.bin').read_bytes() == b'original synthetic scratch'
    assert cleanup.retry_retained_private_cleanup() == 2
    replacement = tmp_path / 'replacement'
    inner.rename(replacement)
    moved.rename(inner)
    assert cleanup.retry_retained_private_cleanup() == 0
    assert not Path(outer).exists()
    assert (replacement / 'replacement.bin').read_bytes() == b'independent bytes'


def test_openvoice_parent_owner_waits_for_active_unowned_nested_stage(tmp_path):
    from carr_library.audio import cleanup

    outer = cleanup.PrivateScratchDirectory(prefix='.kx47-outer-', dir=tmp_path)
    owner = cleanup.CleanupOwner(lambda: True)
    owner.retain_private_stage(outer, settle_on_quiescence=False)
    inner = cleanup.PrivateScratchDirectory(prefix='.kx47-inner-', dir=outer.name)
    marker = Path(inner.name) / 'private.bin'
    marker.write_bytes(b'active nested private scratch')
    assert owner.close()

    # The inner stage is live but has not failed or transferred to an owner.
    # A parent retry must not recursively remove bytes still owned by that
    # active nested operation.
    assert cleanup.retry_retained_private_cleanup() == 1
    assert marker.read_bytes() == b'active nested private scratch'
    assert Path(outer.name).is_dir()
    assert owner.private_cleanup_pending

    inner.cleanup()
    assert cleanup.retry_retained_private_cleanup() == 0
    assert not Path(outer.name).exists()
    assert not owner.private_cleanup_pending
    assert owner not in cleanup._PRIVATE_RETAINED
    assert outer not in cleanup._PRIVATE_STAGES
    assert inner not in cleanup._PRIVATE_STAGES

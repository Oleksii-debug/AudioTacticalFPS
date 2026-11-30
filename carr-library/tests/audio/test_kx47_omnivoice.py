"""Synthetic protocol/registry checks; no native models or private voice data."""
import hashlib
import json
from pathlib import Path
import subprocess
import struct
import sys
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _wav(path, frames=24000, rate=24000, channels=1, peak=256):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', peak) * frames * channels)


@pytest.fixture
def local_runtime(tmp_path, monkeypatch):
    root = tmp_path / 'runtime'
    root.mkdir()
    files = {}
    for name in [*omni.PINS, 'python.exe']:
        data = name.encode()
        if name == 'omnivoice_languages.tsv':
            data = (b'language_id\tlanguage_name\tiso_639_3_id\ttrain_data_duration\n'
                    b'uk\tUkrainian\tukr\t1\nja\tJapanese\tjpn\t1\npl\tPolish\tpol\t1\n')
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        files[name] = _sha(data)
    monkeypatch.setattr(omni, 'PINS', {name: files[name] for name in omni.PINS})
    manifest = root / 'manifest.json'
    value = dict(schema_version=1, engine=omni.ENGINE, model_id='Synthetic runtime',
                 revision='a' * 64, license='Synthetic test only', license_accepted=True,
                 trusted_weights=True, files=files,
                 settings=dict(protocol=omni.PROTOCOL, python='python.exe',
                               device='CPU', languages=['uk', 'ja', 'pl']))
    manifest.write_text(json.dumps(value), encoding='utf-8')
    library = tmp_path / 'library'
    library.mkdir()
    ref, transcript = tmp_path / 'sample.wav', tmp_path / 'sample.txt'
    _wav(ref)
    transcript.write_text('Український тест.', encoding='utf-8')
    return manifest, value, library, ref, transcript


def _prepare(tmp_path, fixture, **kwargs):
    manifest, _, library, ref, transcript = fixture
    options = dict(library_root=library, name='Synthetic profile', authorized=True,
                   accepted_warnings=('quiet_reference', 'short_reference'))
    options.update(kwargs)
    return omni.prepare_omnivoice_profile(manifest, ref, transcript,
                                          tmp_path / 'profile', **options)


def test_one_profile_two_languages_reopen_and_gain(tmp_path, local_runtime, monkeypatch):
    manifest = _prepare(tmp_path, local_runtime)
    library = local_runtime[2]
    profile = EngineProfileStore(library).register(manifest)
    identity = 'local-' + profile.id + ':voice'
    assert set(p.name for p in manifest.parent.iterdir()) == {'manifest.json', 'reference.wav', 'reference.txt'}
    calls = []

    def worker(command, *, data, output, **kwargs):
        request = json.loads(data)
        reference = Path(command[-3]) / 'reference.wav'
        calls.append((request['language'], _sha(reference.read_bytes())))
        _wav(output, frames=2400)

    monkeypatch.setattr(omni, '_run', worker)
    for lang in ('ja', 'pl'):
        registry = configured_voice_registry(library)
        engine = registry._engine(identity)
        assert engine.voices()[0].languages == ('uk', 'ja', 'pl')
        assert engine.voices()[0].controls == ('volume',)
        registry.synthesize('Synthetic text', tmp_path / (lang + '.wav'),
                            voice=identity, language=lang, volume=.5)
        assert registry.cache_identity(identity)['runtime_sha256']
        with wave.open(str(tmp_path / (lang + '.wav')), 'rb') as stream:
            assert stream.readframes(1) == b'\x80\x00'
    assert [lang for lang, _ in calls] == ['ja', 'pl']
    assert calls[0][1] == calls[1][1] == _sha(local_runtime[3].read_bytes())


def test_no_consent_no_profile(tmp_path, local_runtime):
    with pytest.raises(PermissionError):
        _prepare(tmp_path, local_runtime, authorized=False)
    assert not (tmp_path / 'profile').exists()


@pytest.mark.parametrize('frames,rate,channels', [(23999, 24000, 1), (24000, 16000, 1),
                                                 (24000, 24000, 2), (720001, 24000, 1)])
def test_reference_geometry(tmp_path, local_runtime, frames, rate, channels):
    _wav(local_runtime[3], frames, rate, channels)
    with pytest.raises(ModelManifestError):
        _prepare(tmp_path, local_runtime)
    assert not (tmp_path / 'profile').exists()


@pytest.mark.parametrize('transcript', ['', ' \n ', 'test\x00bad'])
def test_reference_transcript(tmp_path, local_runtime, transcript):
    local_runtime[4].write_text(transcript, encoding='utf-8')
    with pytest.raises(ValueError):
        _prepare(tmp_path, local_runtime)


def test_reject_language_not_in_catalogue(tmp_path, local_runtime):
    manifest, value, *_ = local_runtime
    value['settings']['languages'].append('zz')
    manifest.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(ModelManifestError, match='catalogue'):
        _prepare(tmp_path, local_runtime)


def test_changed_weights_and_no_fallback(tmp_path, local_runtime, monkeypatch):
    manifest = _prepare(tmp_path, local_runtime)
    library = local_runtime[2]
    row = EngineProfileStore(library).register(manifest)
    identity = 'local-' + row.id + ':voice'
    registry = configured_voice_registry(library)

    def forbidden(*args, **kwargs):
        pytest.fail('Worker must not run')

    monkeypatch.setattr(omni, '_run', forbidden)
    with pytest.raises(EngineUnavailable):
        registry.synthesize('Test', tmp_path / 'bad.wav', voice=identity, language='en')
    with pytest.raises(EngineUnavailable):
        registry.synthesize('Test', tmp_path / 'bad.wav', voice=identity, language='ja', pitch=1)
    (local_runtime[0].parent / 'models/omnivoice-base-Q4_K_M.gguf').write_bytes(b'changed')
    with pytest.raises(ModelManifestError):
        registry.synthesize('Test', tmp_path / 'bad.wav', voice=identity, language='ja')
    assert not (tmp_path / 'bad.wav').exists()


def test_cancelled_worker_no_publication(tmp_path, local_runtime, monkeypatch):
    manifest = _prepare(tmp_path, local_runtime)
    library = local_runtime[2]
    row = EngineProfileStore(library).register(manifest)
    registry = configured_voice_registry(library)

    def cancelled(*args, output, **kwargs):
        _wav(output)
        raise InterruptedError('Synthetic cancellation')

    monkeypatch.setattr(omni, '_run', cancelled)
    with pytest.raises(InterruptedError):
        registry.synthesize('Test', tmp_path / 'cancel.wav', voice='local-' + row.id + ':voice',
                            language='ja')
    assert not (tmp_path / 'cancel.wav').exists()
    assert not list(tmp_path.glob('.kx47-omnivoice-*'))


@pytest.mark.parametrize('mode', ['valid', 'hash', 'nan', 'shape', 'rate', 'empty'])
def test_worker_pcm_and_verified_loader(tmp_path, mode):
    pytest.importorskip('numpy')
    loader = tmp_path / 'loader.py'
    expression = {'nan': 'np.array([float("nan")])', 'shape': 'np.zeros((2, 2))',
                  'empty': 'np.zeros(0)'}.get(mode, 'np.array([-2., -.5, 0., .5, 2.])')
    rate = 16000 if mode == 'rate' else 24000
    source = f"""import numpy as np
class UnifiedVoiceModel:
    def __init__(self, *args, **kwargs): pass
    def synthesize(self, profile, language, text):
        assert profile == 'reference' and language == 'ja' and text == '試験'
        return {expression}, {rate}
    def close(self): pass
"""
    loader.write_text(source, encoding='utf-8')
    checksum = '0' * 64 if mode == 'hash' else _sha(loader.read_bytes())
    output = tmp_path / 'out.wav'
    result = subprocess.run([sys.executable, '-I', '-B', '-u', '-c', omni._WORKER,
                             str(loader), checksum, str(tmp_path), str(tmp_path),
                             str(tmp_path), 'CPU', str(output)],
                            input=json.dumps({'language': 'ja', 'text': '試験'}).encode(),
                            capture_output=True, timeout=30)
    if mode == 'valid':
        assert result.returncode == 0, result.stderr
        with wave.open(str(output), 'rb') as stream:
            assert (stream.getnchannels(), stream.getframerate(), stream.getnframes()) == (1, 24000, 5)
            assert stream.readframes(5) == b'\x00\x80\x00\xc0\x00\x00\x00\x40\xff\x7f'
    else:
        assert result.returncode != 0
        assert not output.exists()


@pytest.mark.parametrize('kind', ['silence', 'riff_size', 'duplicate_data', 'duplicate_fmt',
                                 'odd_frame', 'byte_rate', 'align', 'trailing_bytes'])
def test_invalid_reference_container(tmp_path, local_runtime, kind):
    wav = local_runtime[3]
    _wav(wav, frames=72000, peak=8192)
    if kind == 'silence':
        _wav(wav, frames=72000, peak=0)
    else:
        data = bytearray(wav.read_bytes())
        if kind == 'riff_size':
            struct.pack_into('<I', data, 4, len(data) - 9)
        elif kind == 'duplicate_data':
            data.extend(b'data' + struct.pack('<Ih', 2, 1))
        elif kind == 'duplicate_fmt':
            data.extend(data[12:36])
        elif kind == 'odd_frame':
            struct.pack_into('<I', data, 40, len(data) - 44 + 1)
            data.extend(b'\0\0')
        elif kind == 'byte_rate':
            struct.pack_into('<I', data, 28, 1)
        elif kind == 'align':
            struct.pack_into('<H', data, 32, 1)
        elif kind == 'trailing_bytes':
            data.extend(b'garbage')
        if kind in ('duplicate_data', 'duplicate_fmt', 'odd_frame', 'trailing_bytes'):
            struct.pack_into('<I', data, 4, len(data) - 8)
        wav.write_bytes(data)
    with pytest.raises(ValueError):
        _prepare(tmp_path, local_runtime, accepted_warnings=())
    assert not (tmp_path / 'profile').exists()


@pytest.mark.parametrize('frames,peak,warnings', [
    (72000, 8192, ()), (24000, 8192, ('short_reference',)),
    (72000, 1, ('quiet_reference',)), (24000, 1, ('quiet_reference', 'short_reference')),
    (72000, 32767, ('clipped_reference',)), (72000, -32768, ('clipped_reference',)),
    (24000, -32768, ('clipped_reference', 'short_reference')), (720000, 8192, ()),
])
def test_reviewed_reference_warnings(tmp_path, local_runtime, frames, peak, warnings):
    wav, transcript = local_runtime[3:]
    _wav(wav, frames=frames, peak=peak)
    original = _sha(wav.read_bytes())
    info = omni.reference_parameters(wav, transcript)
    assert (info['frames'], info['peak'], info['warnings']) == (frames, abs(peak) / 32768, warnings)
    if warnings:
        with pytest.raises(ModelManifestError, match='warnings'):
            _prepare(tmp_path, local_runtime, accepted_warnings=())
        assert not (tmp_path / 'profile').exists()
    manifest = _prepare(tmp_path, local_runtime, accepted_warnings=warnings)
    assert json.loads(manifest.read_text(encoding='utf-8'))['settings']['accepted_warnings'] == list(warnings)
    store = EngineProfileStore(local_runtime[2])
    row = store.register(manifest)
    assert EngineProfileStore(local_runtime[2]).admit(row.id).manifest.path == manifest
    assert _sha(wav.read_bytes()) == original


@pytest.mark.parametrize('kind', ['revision', 'missing_review', 'false_review', 'wrong_type'])
def test_modified_reference_review_cannot_be_admitted(tmp_path, local_runtime, kind):
    manifest = _prepare(tmp_path, local_runtime)
    value = json.loads(manifest.read_text(encoding='utf-8'))
    if kind == 'revision':
        value['revision'] = '0' * 64
    else:
        if kind == 'missing_review':
            del value['settings']['accepted_warnings']
        elif kind == 'false_review':
            value['settings']['accepted_warnings'] = []
        else:
            value['settings']['accepted_warnings'] = True
        value['revision'] = omni.digest({'files': value['files'], 'settings': value['settings']})
    manifest.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(ModelManifestError):
        EngineProfileStore(local_runtime[2]).register(manifest)


def test_cancel_during_reference_peak_measurement(tmp_path, local_runtime, monkeypatch):
    from carr_library.audio.jobs import RenderCancelled

    def stop(*args, **kwargs):
        raise RenderCancelled('Synthetic cancellation during peak scan')

    monkeypatch.setattr(omni, 'measure_peak', stop)
    with pytest.raises(InterruptedError):
        _prepare(tmp_path, local_runtime)
    assert not (tmp_path / 'profile').exists()


def test_runtime_asset_changed_during_reference_preparation(tmp_path, local_runtime, monkeypatch):
    original = omni.atomic_json
    weights = local_runtime[0].parent / 'models/omnivoice-base-Q4_K_M.gguf'

    def mutate(path, value):
        original(path, value)
        weights.write_bytes(b'changed after private stage preparation')

    monkeypatch.setattr(omni, 'atomic_json', mutate)
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        _prepare(tmp_path, local_runtime)
    assert not (tmp_path / 'profile').exists()
    assert not list(tmp_path.glob('.kx47-omnivoice-profile-*'))


def test_cancel_at_private_profile_publication(tmp_path, local_runtime, monkeypatch):
    original = omni.publish_noreplace

    def stop(source, destination, *, cancelled):
        return original(source, destination, cancelled=lambda: True)

    monkeypatch.setattr(omni, 'publish_noreplace', stop)
    with pytest.raises(InterruptedError):
        _prepare(tmp_path, local_runtime)
    assert not (tmp_path / 'profile').exists()
    assert not list(tmp_path.glob('.kx47-omnivoice-profile-*'))


def _replace_output_parent(parent):
    import shutil
    moved = parent.with_name(parent.name + '-old')
    parent.rename(moved)
    shutil.copytree(moved, parent)


def test_profile_destination_directory_replaced(tmp_path, local_runtime, monkeypatch):
    manifest, _, library, reference, transcript = local_runtime
    parent = tmp_path / 'output'
    parent.mkdir()
    original = omni.atomic_json

    def mutate(path, value):
        original(path, value)
        _replace_output_parent(parent)

    monkeypatch.setattr(omni, 'atomic_json', mutate)
    with pytest.raises(ModelManifestError, match='profile directory changed'):
        omni.prepare_omnivoice_profile(manifest, reference, transcript, parent / 'profile',
            library_root=library, name='Synthetic profile', authorized=True,
            accepted_warnings=('quiet_reference', 'short_reference'))
    assert not (parent / 'profile').exists()
    assert not (tmp_path / 'output-old' / 'profile').exists()


def test_synthesis_destination_directory_replaced(tmp_path, local_runtime, monkeypatch):
    manifest = _prepare(tmp_path, local_runtime)
    library = local_runtime[2]
    row = EngineProfileStore(library).register(manifest)
    identity = 'local-' + row.id + ':voice'
    engine = configured_voice_registry(library)._engine(identity)
    parent = tmp_path / 'output'
    parent.mkdir()

    def worker(command, *, output, **kwargs):
        _wav(output, frames=2400)
        _replace_output_parent(parent)

    monkeypatch.setattr(omni, '_run', worker)
    with pytest.raises(ModelManifestError, match='output directory changed'):
        engine.synthesize('Test', parent / 'out.wav', voice=identity, language='ja')
    assert not (parent / 'out.wav').exists()
    assert not (tmp_path / 'output-old' / 'out.wav').exists()


@pytest.mark.parametrize('fault', ['wav', 'transcript', 'manifest', 'extra', 'hardlink', 'cancel'])
def test_private_profile_revalidated_after_runtime_hashes(tmp_path, local_runtime, monkeypatch, fault):
    import os
    from carr_library.audio.model_manifest import LocalModelManifest

    runtime, _, library, wav, transcript = local_runtime
    originals = wav.read_bytes(), transcript.read_bytes()
    original_verify = LocalModelManifest.verify
    stopped = False

    def verify_then_mutate(self, **kwargs):
        nonlocal stopped
        result = original_verify(self, **kwargs)
        if self.path == runtime:
            pending = next(tmp_path.glob('.kx47-omnivoice-profile-*/profile'))
            if fault == 'wav':
                _wav(pending / 'reference.wav', peak=512)
            elif fault == 'transcript':
                (pending / 'reference.txt').write_text('Changed.', encoding='utf-8')
            elif fault == 'manifest':
                path = pending / 'manifest.json'
                value = json.loads(path.read_text(encoding='utf-8'))
                value['model_id'] = 'Changed'
                path.write_text(json.dumps(value), encoding='utf-8')
            elif fault == 'extra':
                (pending / 'unreviewed.txt').write_text('Synthetic extra', encoding='utf-8')
            elif fault == 'hardlink':
                os.link(pending / 'reference.wav', tmp_path / 'alias.wav')
            else:
                stopped = True
        return result

    monkeypatch.setattr(LocalModelManifest, 'verify', verify_then_mutate)
    with pytest.raises((ModelManifestError, InterruptedError)):
        _prepare(tmp_path, local_runtime, cancelled=lambda: stopped)
    assert not (tmp_path / 'profile').exists()
    assert (wav.read_bytes(), transcript.read_bytes()) == originals
    assert not list(tmp_path.glob('.kx47-omnivoice-profile-*'))


@pytest.mark.parametrize('fault', ['wav', 'transcript', 'runtime', 'invalid', 'empty', 'valid'])
def test_reference_review_receipt(tmp_path, local_runtime, fault):
    runtime, _, library, wav, transcript = local_runtime
    runtime_sha = _sha(runtime.read_bytes())
    files = {'reference.wav': _sha(wav.read_bytes()), 'reference.txt': _sha(transcript.read_bytes())}
    if fault == 'wav':
        _wav(wav, peak=512)
    elif fault == 'transcript':
        transcript.write_text('Changed.', encoding='utf-8')
    elif fault == 'runtime':
        runtime.write_bytes(runtime.read_bytes() + b'\n')
    elif fault == 'invalid':
        files['reference.txt'] = 'not a digest'
    elif fault == 'empty':
        files = {}
    kwargs = dict(expected_runtime_sha256=runtime_sha, expected_reference_sha256=files)
    if fault == 'valid':
        path = _prepare(tmp_path, local_runtime, **kwargs)
        assert _sha((path.parent / 'reference.wav').read_bytes()) == files['reference.wav']
        assert _sha((path.parent / 'reference.txt').read_bytes()) == files['reference.txt']
    else:
        with pytest.raises(ModelManifestError):
            _prepare(tmp_path, local_runtime, **kwargs)
        assert not (tmp_path / 'profile').exists()

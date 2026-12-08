"""ACE-Step right-outpainting source contracts, not actual model inference."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import music
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError


@pytest.mark.parametrize('count', [1, 1919, 1920, 1921, 240000, 240001, 241920,
                                  480000, 1200000, 1440000, 2880000, 5520000])
def test_aligned_outpaint_window(count):
    end = music._acestep_outpaint_end(count)
    cells = max(250, (240000 + count + 1919) // 1920)
    assert 10 <= end <= 120
    assert int((end - 5) * 48000) == cells * 1920 - 240000
    assert int(end * 48000 // 1920) == cells


def test_all_latent_boundaries():
    for cells in range(250, 3001):
        end = music._acestep_outpaint_end(cells * 1920 - 240000)
        assert int((end - 5) * 48000) == cells * 1920 - 240000
        assert int(end * 48000 // 1920) == cells


@pytest.mark.parametrize('count', [0, -1, 5520001, True, 1.5])
def test_invalid_outpaint_window(count):
    with pytest.raises(ValueError):
        music._acestep_outpaint_end(count)


@pytest.mark.parametrize('seconds', [9, 116, 120, 10.0, True, '30', None])
def test_reject_invalid_continuation_chunk(seconds):
    with pytest.raises(ModelManifestError):
        music._acestep_outpaint_mode({'continuation_mode': 'right-outpaint-v1', 'chunk_seconds': seconds})


def test_default_and_explicit_profiles():
    assert not music._acestep_outpaint_mode({})
    assert not music._acestep_outpaint_mode({'continuation_mode': 'independent', 'chunk_seconds': 120})
    assert music._acestep_outpaint_mode({'continuation_mode': 'right-outpaint-v1'})
    assert music._acestep_outpaint_mode({'continuation_mode': 'right-outpaint-v1', 'chunk_seconds': 115})
    with pytest.raises(ModelManifestError):
        music._acestep_outpaint_mode({'continuation_mode': 'unexpected'})


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pcm(path, frames, rate=48000, sample=b'\x11\x00'):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(sample * frames)


def float_pcm(path, frames, rate):
    data = struct.pack('<f', .125) * frames
    Path(path).write_bytes(struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + len(data),
        b'WAVE', b'fmt ', 16, 3, 1, rate, rate * 4, 4, 32, b'data', len(data)) + data)


@pytest.mark.parametrize('case', ['initial', 'valid', 'wrong-hash', 'short-parent',
                                  'wrong-parent-rate', 'short-result', 'wrong-result-rate',
                                  'cancelled', 'wrong-mode', 'missing-hash', 'missing-attestation'])
def test_outpaint_worker_boundary(tmp_path, monkeypatch, case):
    parent = tmp_path / 'parent.wav'
    pcm(parent, 239999 if case == 'short-parent' else 480000,
        24000 if case == 'wrong-parent-rate' else 48000)
    original = parent.read_bytes()
    target = tmp_path / 'new.wav'
    mode = 'independent' if case == 'wrong-mode' else 'right-outpaint-v1'
    manifest = SimpleNamespace(root=tmp_path, settings={
        'python': 'python', 'package_dir': 'package',
        'model_name': 'acestep-v15-turbo', 'continuation_mode': mode},
        asset=lambda name: tmp_path / name, directory=lambda name: tmp_path / name)
    observed = []
    converted = []
    staged = []

    def worker(*args, **kwargs):
        request = json.loads(kwargs['data'])
        observed.append(request)
        if case == 'initial':
            assert 'continuation' not in request
        else:
            c = request['continuation']
            assert c['task_type'] == 'repaint'
            assert c['chunk_mask_mode'] == 'explicit'
            assert c['repainting_start'] == 5.0
            assert c['repainting_end'] == request['duration']
            context = Path(c['src_audio'])
            staged.append(context)
            assert context != parent
            with wave.open(str(context), 'rb') as audio:
                assert audio.getnframes() == 240000
                assert audio.getframerate() == 48000
                assert audio.readframes(240000) == b'\x11\x00' * 240000
        frames = round(request['duration'] * 48000) - (1 if case == 'short-result' else 0)
        rate = 24000 if case == 'wrong-result-rate' else 48000
        float_pcm(request['output'], frames, rate)
        receipt = {'engine': 'ace-step', 'frames': frames, 'sample_rate': rate, 'channels': 1}
        if case not in ('initial', 'missing-attestation'):
            receipt['continuation'] = 'right-outpaint-v1'
        return json.dumps(receipt).encode()

    def convert(raw, output, **kwargs):
        converted.append(kwargs)
        pcm(output, kwargs['frame_count'])

    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_run', worker)
    monkeypatch.setattr(music, '_convert_music_chunk', convert)
    options = dict(frame_count=241920, sample_rate=48000, tempo=90, mood='calm',
                   seed=3, gain=.5, ffmpeg='unused', manifest=manifest,
                   cancelled=lambda: case == 'cancelled',
                   previous=None if case == 'initial' else parent,
                   previous_sha256=None if case in ('initial', 'missing-hash') else
                   '0' * 64 if case == 'wrong-hash' else digest(parent))
    if case in ('valid', 'initial'):
        music._render_acestep_chunk(target, **options)
        assert converted[0].get('skip_frames', 0) == (240000 if case == 'valid' else 0)
        assert target.is_file()
    else:
        with pytest.raises(InterruptedError if case == 'cancelled' else ValueError):
            music._render_acestep_chunk(target, **options)
        assert not converted and not target.exists()
        if case not in ('short-result', 'wrong-result-rate', 'missing-attestation'):
            assert not observed
    assert parent.read_bytes() == original
    assert all(not path.exists() for path in staged)
    assert not list(tmp_path.glob('.ace-step-*'))


@pytest.mark.parametrize('tamper', [False, True])
def test_outpaint_resume_parent_chain(tmp_path, monkeypatch, tamper):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Native FFmpeg unavailable')
    root = tmp_path / 'model'
    root.mkdir()
    asset = root / 'asset.bin'
    asset.write_bytes(b'synthetic asset, not model weights')
    manifest_path = root / 'manifest.json'
    manifest_path.write_text(json.dumps(dict(schema_version=1, engine='ace-step',
        model_id='synthetic-outpaint', revision='a'*40, license='synthetic-only',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files={'asset.bin': digest(asset)}, settings={'chunk_seconds': 10, 'device': 'cpu',
        'continuation_mode': 'right-outpaint-v1', 'output_rights_notice': 'synthetic fixture only'})),
        encoding='utf-8')
    manifest = LocalModelManifest.load(manifest_path, engine='ace-step')
    monkeypatch.setattr(music, '_music_profile', lambda *_: None)
    calls = []

    def render(path, *, frame_count, sample_rate, previous=None, previous_sha256=None, **kwargs):
        calls.append((previous, previous_sha256))
        if previous is not None:
            assert digest(previous) == previous_sha256
        pcm(path, frame_count, sample_rate, sample=struct.pack('<h', len(calls)))
    monkeypatch.setattr(music, '_render_acestep_chunk', render)
    target = tmp_path / 'cue.wav'
    options = dict(duration=21, sample_rate=48000, engine='ace-step', manifest=manifest,
                   ffmpeg=binary, mood='calm', tempo=90, seed=3, gain=.5)

    def stop(message):
        if message.startswith('Music chunk 2 '):
            raise InterruptedError('Stop after accepted second chunk')
    with pytest.raises(InterruptedError):
        music._render_music(target, on_status=stop, **options)
    work = tmp_path / 'cue.music-work'
    state = json.loads((work / 'state.json').read_text(encoding='utf-8'))
    first, second = work / 'part-00000000.wav', work / 'part-00000001.wav'
    assert state['settings']['acestep_outpaint_revision'] == 1
    assert state['chunks']['1']['parent_sha256'] == digest(first)
    assert len(calls) == 2 and calls[0] == (None, None)
    assert calls[1] == (first, digest(first))
    assert not target.exists()
    if tamper:
        pcm(first, 480000, sample=b'\x77\x00')
    credit, chunks = music.neural_resume_admission(target, engine='ace-step', manifest=manifest,
        duration=21, mood='calm', tempo=90, seed=3, gain=.5)
    assert credit == (0 if tamper else 1920000)
    assert len(chunks) == (0 if tamper else 2)
    result = music._render_music(target, resume_chunks=chunks, **options)
    assert len(calls) == (5 if tamper else 3)
    assert result['provenance']['reused_chunks'] == (0 if tamper else 2)
    assert 'right-outpainting' in result['provenance']['assembly']
    with wave.open(str(target), 'rb') as audio:
        assert audio.getnframes() == 21 * 48000

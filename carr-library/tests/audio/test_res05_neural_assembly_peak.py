"""Real FFmpeg, synthetic PCM: protect joins without rewriting accepted chunks."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.loudness_measurement import parse_loudnorm_input
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.audio.model_manifest import LocalModelManifest


@pytest.fixture
def ffmpeg():
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Actual local FFmpeg required.')
    return Path(binary).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_pcm(path, samples, rate):
    values = array('h', samples)
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(values.tobytes())


def read_pcm(path):
    # FFmpeg uses WAVE_FORMAT_EXTENSIBLE at 96 kHz; Python 3.11's
    # wave module rejects that valid PCM header. Reuse production admission
    # and inspect the exact payload without transcoding or normalizing.
    info = wav_info(path)
    assert info.channels == 1 and info.data_size == info.frames * 2
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        payload = stream.read(info.data_size)
    assert len(payload) == info.data_size
    values = array('h', payload)
    if sys.byteorder != 'little':
        values.byteswap()
    return values


def peak(path, ffmpeg):
    p = subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-i', str(path),
        '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, check=True, timeout=60)
    return parse_loudnorm_input(p.stderr.decode('utf-8', errors='replace'))['true_peak_dbfs']


def pair(root, rate, frequency=0, amplitude=27000, opposite=True):
    n = rate
    ramp = rate // 20
    parts = [root / f'part-{i:08d}.wav' for i in range(2)]
    a = [round(amplitude * min(1, i / ramp) * math.cos(
        2 * math.pi * frequency * (i - n + 1) / rate)) for i in range(n)]
    b = [round((-1 if opposite else 1) * amplitude * min(1, (n - 1 - i) / ramp)
        * math.cos(2 * math.pi * frequency * i / rate)) for i in range(n)]
    write_pcm(parts[0], a, rate)
    write_pcm(parts[1], b, rate)
    return parts


def assemble(root, ffmpeg, rate, **kwargs):
    parts = pair(root, rate, **kwargs)
    target = root / 'assembled.partial.wav'
    music._assemble_music_chunks(ffmpeg, root, 2, target, rate * 2, rate, lambda: False)
    return target, parts


@pytest.mark.parametrize('rate', [24000, 44100, 48000, 96000])
@pytest.mark.parametrize('frequency', [0, 100, 1000])
def test_two_individually_safe_chunks_can_overload_at_join(tmp_path, ffmpeg, rate, frequency):
    target, parts = assemble(tmp_path, ffmpeg, rate, frequency=frequency)
    before = [digest(p) for p in parts]
    assert all(peak(p, ffmpeg) <= -1.2 for p in parts)
    assert peak(target, ffmpeg) > 0
    original = read_pcm(target)
    result = music._guard_neural_assembly(target, frames=rate * 2, sample_rate=rate,
        ffmpeg=ffmpeg, cancelled=lambda: False)
    assert result['revision'] == 1
    assert result['input_dbtp'] > 0 and result['output_dbtp'] <= -1.0
    assert 0 < result['gain_factor'] < 1
    assert peak(target, ffmpeg) <= -1.0
    corrected = read_pcm(target)
    assert len(corrected) == len(original) == rate * 2
    assert all(x not in (-32768, 32767) for x in corrected)
    assert max(abs(x - y * result['gain_factor']) for x, y in zip(corrected, original)) <= 1
    assert [digest(p) for p in parts] == before
    assert not (tmp_path / 'guarded.partial.wav').exists()


@pytest.mark.parametrize('amplitude,opposite', [(0, True), (1000, True), (27000, False)])
def test_safe_assembly_stays_byte_identical(tmp_path, ffmpeg, amplitude, opposite):
    rate = 48000
    target, parts = assemble(tmp_path, ffmpeg, rate, amplitude=amplitude, opposite=opposite)
    before = [digest(p) for p in [target, *parts]]
    assert music._guard_neural_assembly(target, frames=rate * 2, sample_rate=rate,
        ffmpeg=ffmpeg, cancelled=lambda: False) is None
    assert [digest(p) for p in [target, *parts]] == before
    assert not (tmp_path / 'guarded.partial.wav').exists()


def test_disk_refusal_preserves_pcm(tmp_path, ffmpeg, monkeypatch):
    rate = 48000
    target, parts = assemble(tmp_path, ffmpeg, rate)
    before = [digest(p) for p in [target, *parts]]
    monkeypatch.setattr(music.shutil, 'disk_usage', lambda _: type('Disk', (), {'free': 0})())
    with pytest.raises(OSError, match='Insufficient free disk'):
        music._guard_neural_assembly(target, frames=rate * 2, sample_rate=rate,
            ffmpeg=ffmpeg, cancelled=lambda: False)
    assert [digest(p) for p in [target, *parts]] == before
    assert not (tmp_path / 'guarded.partial.wav').exists()


def test_cancel_after_conversion_preserves_pcm(tmp_path, ffmpeg, monkeypatch):
    rate = 48000
    target, parts = assemble(tmp_path, ffmpeg, rate)
    before = [digest(p) for p in [target, *parts]]
    run = music._run
    stop = False
    def intercept(command, **kwargs):
        nonlocal stop
        result = run(command, **kwargs)
        if str(command[-1]).endswith('guarded.partial.wav'):
            stop = True
        return result
    monkeypatch.setattr(music, '_run', intercept)
    with pytest.raises(InterruptedError):
        music._guard_neural_assembly(target, frames=rate * 2, sample_rate=rate,
            ffmpeg=ffmpeg, cancelled=lambda: stop)
    assert [digest(p) for p in [target, *parts]] == before
    assert not (tmp_path / 'guarded.partial.wav').exists()


@pytest.mark.parametrize('pure_stop', [False, True])
def test_metered_correction_final_content_fence(tmp_path, ffmpeg, monkeypatch, pure_stop):
    """Actual FFmpeg PCM: a late observer cannot rewrite the metered correction."""
    from threading import Event
    from carr_library.audio import jobs

    rate = 48000
    target, parts = assemble(tmp_path, ffmpeg, rate)
    staged = tmp_path / 'guarded.partial.wav'
    before = [digest(p) for p in [target, *parts]]
    stop = Event()
    original_hash = jobs.sha256_file
    stage_hashes = 0
    mutated = False

    def checked_hash(path, **kwargs):
        nonlocal stage_hashes
        value = original_hash(path, **kwargs)
        if Path(path) == staged:
            stage_hashes += 1
            if stage_hashes == 2 and pure_stop:
                stop.set()
        return value

    def observer():
        nonlocal mutated
        if stage_hashes >= 2 and staged.exists():
            mutated = True
            raw = staged.read_bytes()
            staged.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        return False

    monkeypatch.setattr(jobs, 'sha256_file', checked_hash)
    options = dict(frames=rate * 2, sample_rate=rate, ffmpeg=ffmpeg,
                   cancelled=observer, content_cancelled=stop.is_set)
    if pure_stop:
        with pytest.raises(InterruptedError):
            music._guard_neural_assembly(target, **options)
        assert [digest(p) for p in [target, *parts]] == before
    else:
        result = music._guard_neural_assembly(target, **options)
        assert result['output_dbtp'] <= -1.0 and peak(target, ffmpeg) <= -1.0
        assert [digest(p) for p in parts] == before[1:]
        assert digest(target) != before[0]
    assert stage_hashes == 2 and not mutated and not staged.exists()


@pytest.mark.parametrize('engine,seconds', [('ace-step', 10), ('musicgen', 25)])
@pytest.mark.parametrize('tamper_after_meter', [False, True])
def test_render_and_resume_guards_assembly_not_parent_chunks(tmp_path, ffmpeg, monkeypatch, engine, seconds, tamper_after_meter):
    rate = 24000
    root = tmp_path / 'model'
    root.mkdir()
    names = ['state_dict.bin', 'compression_state_dict.bin'] if engine == 'musicgen' else ['asset.bin']
    for name in names:
        (root / name).write_bytes(b'synthetic asset, not model weights')
    manifest_path = root / 'manifest.json'
    manifest_path.write_text(json.dumps(dict(schema_version=1, engine=engine,
        model_id='synthetic-join-fixture', revision='a'*40,
        license='CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-only',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files={name: digest(root / name) for name in names},
        settings={'chunk_seconds': 10, 'device': 'cpu',
                  'output_rights_notice': 'synthetic fixture only'})), encoding='utf-8')
    manifest = LocalModelManifest.load(manifest_path, engine=engine)
    monkeypatch.setattr(music, '_music_profile', lambda *_: None)
    calls = []
    def worker(path, *, frame_count, sample_rate, **kwargs):
        calls.append(frame_count)
        sign = 1 if len(calls) == 1 else -1
        ramp = min(sample_rate // 20, frame_count)
        values = array('h', [sign * 27000]) * frame_count
        for i in range(ramp):
            index = i if sign == 1 else frame_count - 1 - i
            values[index] = round(sign * 27000 * i / ramp)
        write_pcm(path, values, sample_rate)
    monkeypatch.setattr(music, '_render_' + ('acestep' if engine == 'ace-step' else engine) + '_chunk', worker)
    target = tmp_path / 'music.wav'
    options = dict(duration=seconds + 1, engine=engine, manifest=manifest,
        seed=23, sample_rate=rate, ffmpeg=ffmpeg)
    def stop(message):
        if message.startswith('Music chunk 1 '):
            raise InterruptedError('Stop after accepted first chunk')
    with pytest.raises(InterruptedError):
        music.render_music(target, on_status=stop, **options)
    work = tmp_path / 'music.music-work'
    first = work / 'part-00000000.wav'
    before = digest(first)
    if tamper_after_meter:
        guard = music._guard_neural_assembly
        metered = False
        mutated = False

        def observe_guard(*args, **kwargs):
            nonlocal metered
            result = guard(*args, **kwargs)
            metered = True
            return result

        def observer():
            nonlocal mutated
            assembled = work / 'assembled.partial.wav'
            if metered and not mutated and assembled.exists():
                raw = assembled.read_bytes()
                assembled.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                mutated = True
            return False

        monkeypatch.setattr(music, '_guard_neural_assembly', observe_guard)
        with pytest.raises(ValueError, match='Assembled music changed before publication'):
            music.render_music(target, cancelled=observer, **options)
        assert mutated and not target.exists() and not target.with_suffix('.music.json').exists()
        assert digest(first) == before
        return
    result = music.render_music(target, **options)
    assert calls == [seconds * rate, rate]
    assert result['provenance']['reused_chunks'] == 1
    assert result['provenance']['assembly_peak_guard']['output_dbtp'] <= -1.0
    assert result['provenance']['sha256'] == digest(target)
    assert digest(first) == before
    assert wav_info(target).frames == (seconds + 1) * rate
    assert peak(target, ffmpeg) <= -1.0
    second = work / 'part-00000001.wav'
    state = json.loads((work / 'state.json').read_text(encoding='utf-8'))
    assert state['chunks']['1']['sha256'] == digest(second)
    if engine == 'musicgen':
        assert state['chunks']['1']['parent_sha256'] == before
    assert not (work / 'guarded.partial.wav').exists()


@pytest.mark.parametrize('rate,amplitude', [(24000, 21406), (44100, 21554),
                                             (48000, 21779), (96000, 22132)])
@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
@pytest.mark.parametrize('with_fade', [False, True])
def test_single_neural_chunk_transition_is_peak_safe(tmp_path, ffmpeg, monkeypatch,
                                                   rate, amplitude, engine, with_fade):
    # A three-sample fade changes interpolation at the onset. The actual
    # FFmpeg meter measures the input at -1.25 dBTP and the faded output
    # above -1 dBTP on all four tested rates. No actual model is required.
    from carr_library.audio.models import MusicDirection
    root = tmp_path / 'model'
    root.mkdir()
    names = ['state_dict.bin', 'compression_state_dict.bin'] if engine == 'musicgen' else ['asset.bin']
    for name in names:
        (root / name).write_bytes(b'synthetic asset, not model weights')
    manifest_path = root / 'manifest.json'
    manifest_path.write_text(json.dumps(dict(schema_version=1, engine=engine,
        model_id='synthetic-fade-fixture', revision='a'*40,
        license='CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-only',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files={name: digest(root / name) for name in names},
        settings={'chunk_seconds': 10, 'device': 'cpu',
                  'output_rights_notice': 'synthetic fixture only'})), encoding='utf-8')
    manifest = LocalModelManifest.load(manifest_path, engine=engine)
    monkeypatch.setattr(music, '_music_profile', lambda *_: None)
    calls = []
    pattern = [-1, 1, -1, -1, -1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1]
    samples = [v * amplitude for v in pattern] + [0] * (rate - len(pattern))

    def worker(path, *, frame_count, sample_rate, **kwargs):
        assert frame_count == sample_rate == rate
        calls.append(frame_count)
        write_pcm(path, samples, rate)

    monkeypatch.setattr(music, '_render_' + ('acestep' if engine == 'ace-step' else engine) + '_chunk', worker)
    target = tmp_path / 'music.wav'
    options = dict(duration=1, engine=engine, manifest=manifest, seed=23,
        sample_rate=rate, ffmpeg=ffmpeg, direction=MusicDirection(fade_in=3/rate if with_fade else 0))
    def stop(message):
        if message.startswith('Music chunk 1 '):
            raise InterruptedError('Stop after accepted single chunk')
    with pytest.raises(InterruptedError):
        music.render_music(target, on_status=stop, **options)
    work = tmp_path / 'music.music-work'
    part = work / 'part-00000000.wav'
    original = digest(part)
    assert peak(part, ffmpeg) <= -1.2
    result = music.render_music(target, **options)
    assert calls == [rate] and result['provenance']['reused_chunks'] == 1
    assert digest(part) == original and wav_info(target).frames == rate
    assert result['provenance']['sha256'] == digest(target)
    assert peak(target, ffmpeg) <= -1.0
    assert all(v not in (-32768, 32767) for v in read_pcm(target))
    assert not (work / 'guarded.partial.wav').exists()
    if with_fade:
        correction = result['provenance']['assembly_peak_guard']
        assert correction['input_dbtp'] > -1.0
        assert correction['output_dbtp'] <= -1.0
        assert 0 < correction['gain_factor'] < 1
    else:
        assert 'assembly_peak_guard' not in result['provenance']
        assert list(read_pcm(target)) == samples

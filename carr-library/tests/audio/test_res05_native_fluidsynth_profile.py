"""Opt-in real FluidSynth source qualification; no model downloads or final build."""
from array import array
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import wave

import pytest

from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info, measure_loudness, measure_peak
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.runtime import resolve_ffmpeg

pytestmark = pytest.mark.skipif(os.environ.get('RES05_NATIVE_FIXTURES') != '1',
                                reason='Explicit native Linux fixture opt-in required')


@pytest.fixture
def native_assets(tmp_path):
    cli = Path(shutil.which('fluidsynth') or '/missing').resolve()
    library = Path('/usr/lib/x86_64-linux-gnu/libfluidsynth.so.3').resolve()
    sf = Path('/usr/share/sounds/sf2/TimGM6mb.sf2').resolve()
    license_path = Path('/usr/share/doc/timgm6mb-soundfont/copyright')
    runtime_license = Path('/usr/share/doc/libfluidsynth3/copyright')
    assert all(p.is_file() for p in (cli, library, sf, license_path, runtime_license))
    assert hashlib.sha256(sf.read_bytes()).hexdigest() == 'c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854'
    version = subprocess.check_output([str(cli), '--version'], text=True, timeout=15)
    versions = re.findall(r'(?<![\d.])2\.\d+\.\d+(?![\d.])', version)
    assert versions and len(set(versions)) == 1, version
    music._validate_fluidsynth_cli_config_version(versions[0])
    music._validate_fluidsynth_cli_version(version, versions[0])
    binary = resolve_ffmpeg()
    assert binary, 'FFmpeg fixture required'
    return cli, library, sf, license_path, runtime_license, versions[0], binary


def profile(folder, assets, backend):
    cli, library, sf, license_path, runtime_license, version, _ = assets
    folder.mkdir(parents=True)
    names = {'instrument.sf2': sf, 'soundfont-license.txt': license_path,
             'runtime-license.txt': runtime_license}
    settings = dict(api_source_revision=music.FLUIDSYNTH_API_SOURCE, backend=backend,
        runtime_version=version, runtime_license='LGPL-2.1-or-later',
        soundfont='instrument.sf2', timeout_seconds=60,
        output_rights_notice='GPL-2.0-only SoundFont, private synthetic qualification; no redistribution.')
    if backend == 'cli':
        names['fluidsynth'] = cli
        settings['executable'] = 'fluidsynth'
    else:
        names['libfluidsynth.so'] = library
        settings['library'] = 'libfluidsynth.so'
    for name, source in names.items():
        shutil.copy2(source, folder / name)
    files = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in names}
    payload = dict(schema_version=1, engine='fluidsynth', model_id='native-test-fixture',
        revision=files['instrument.sf2'], license='GPL-2.0-only', license_accepted=True,
        files=files, settings=settings)
    path = folder / 'manifest.json'
    path.write_text(json.dumps(payload), encoding='utf-8')
    return path


def pcm(path):
    info = wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        samples = array('h', stream.read(info.data_size))
    if sys.byteorder != 'little':
        samples.byteswap()
    assert info.channels == 1 and len(samples) == info.frames
    return info, samples


@pytest.mark.parametrize('rate', [8000, 44100, 96000])
def test_real_cli_private_config_and_geometry(tmp_path, monkeypatch, native_assets, rate):
    manifest = profile(tmp_path / 'model', native_assets, 'cli')
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(home))
    settings = dict(duration=1.125, sample_rate=rate, tempo=123.51, seed=19,
                    engine='fluidsynth', manifest=manifest, ffmpeg=native_assets[-1])
    start = time.perf_counter()
    first = music.render_music(tmp_path / 'normal.wav', **settings)
    for name in ('.fluidsynth', 'fluidsynth.conf'):
        (home / name).write_text('set synth.gain 0\n', encoding='utf-8')
    second = music.render_music(tmp_path / 'hostile-config.wav', **settings)
    info, samples = pcm(first['path'])
    other_info, other = pcm(second['path'])
    assert info.rate == other_info.rate == rate
    assert info.frames == other_info.frames == round(rate * 1.125)
    assert 0 < max(map(abs, samples)) < 32768
    assert samples == other
    assert first['midi'].read_bytes() == second['midi'].read_bytes()
    print(json.dumps(dict(backend='cli', rate=rate, frames=info.frames,
        seconds=time.perf_counter()-start, pcm_peak=max(map(abs, samples)),
        pcm_sha256=hashlib.sha256(samples.tobytes()).hexdigest())))


@pytest.mark.parametrize('backend', ['cli', 'library'])
def test_real_backend_resumes_and_rejects_tampered_soundfont(tmp_path, native_assets, backend):
    manifest = profile(tmp_path / 'model', native_assets, backend)
    target = tmp_path / 'resumed.wav'
    settings = dict(duration=16.125, sample_rate=8000, tempo=120, seed=73,
        engine='fluidsynth', manifest=manifest, ffmpeg=native_assets[-1])
    def stop(message):
        raise InterruptedError('Stop after first real accepted chunk.')
    with pytest.raises(InterruptedError, match='first real'):
        music.render_music(target, **settings, on_status=stop)
    chunk = tmp_path / 'resumed.music-work/part-00000000.wav'
    initial = chunk.read_bytes()
    assert not target.exists()
    result = music.render_music(target, **settings)
    assert result['provenance']['reused_chunks'] == 1
    assert result['provenance']['chunks'] == 3 and chunk.read_bytes() == initial
    reference = music.render_music(tmp_path / 'uninterrupted.wav', **settings)
    info, samples = pcm(target)
    assert info.frames == 129000 and 0 < max(map(abs, samples)) < 32768
    assert samples == pcm(reference['path'])[1]
    assert result['midi'].read_bytes() == reference['midi'].read_bytes()
    # Completed outputs deliberately reject overwrite before model admission.
    # Exercise the actual resume path instead, preserving the completed output.
    previous = target.read_bytes()
    pending = tmp_path / 'pending.wav'
    with pytest.raises(InterruptedError, match='first real'):
        music.render_music(pending, **settings, on_status=stop)
    retained = tmp_path / 'pending.music-work/part-00000000.wav'
    retained_hash = hashlib.sha256(retained.read_bytes()).hexdigest()
    with (manifest.parent / 'instrument.sf2').open('r+b') as stream:
        stream.write(b'changed')
    with pytest.raises(ModelManifestError, match='Checksum'):
        music.render_music(pending, **settings)
    assert not pending.exists() and target.read_bytes() == previous
    assert hashlib.sha256(retained.read_bytes()).hexdigest() == retained_hash


@pytest.mark.parametrize('backend', ['cli', 'library'])
def test_real_production_scene_and_asset_cache_identity(tmp_path, native_assets, backend):
    from carr_library.audio.production import parse_script, render_project
    project = tmp_path / 'project'
    manifest = profile(project / 'models/fluid', native_assets, backend)
    plan = parse_script('[output sample_rate=8000 stems=false]\n'
        '[music engine=fluidsynth model_manifest=fluid/manifest.json gain=0.2]\n[pause 1.25]')
    class NoSpeech:
        def cache_identity(self, voice): return {'fixture':'no-speech'}
        def synthesize(self, *args, **kwargs): pytest.fail('Instrumental scene contains no speech.')
    result = render_project(plan, project, engine=NoSpeech(), ffmpeg=native_assets[-1])
    output = Path(result['output'])
    info = wav_info(output)
    assert result['status'] == 'complete' and info.frames == 10000
    measured = measure_peak(output)
    measured.update(measure_loudness(output, ffmpeg=Path(native_assets[-1])))
    assert not measured['clipped']
    print(json.dumps(dict(scene_backend=backend, frames=info.frames, measurements=measured)))
    previous = hashlib.sha256(output.read_bytes()).hexdigest()
    with (manifest.parent / 'instrument.sf2').open('r+b') as stream:
        stream.write(b'changed')
    with pytest.raises(ModelManifestError, match='Checksum'):
        render_project(plan, project, engine=NoSpeech(), ffmpeg=native_assets[-1])
    assert hashlib.sha256(output.read_bytes()).hexdigest() == previous


def test_real_three_minute_disk_backed_instrumental(tmp_path, native_assets):
    import resource
    manifest = profile(tmp_path / 'model', native_assets, 'library')
    output = tmp_path / 'long.wav'
    start = time.perf_counter()
    result = music.render_music(output, duration=180.125, sample_rate=8000, tempo=137.3,
        seed=17, engine='fluidsynth', manifest=manifest, ffmpeg=native_assets[-1])
    elapsed = time.perf_counter()-start
    info = wav_info(output)
    assert info.frames == 1441000 and info.rate == 8000 and info.channels == 1
    assert result['provenance']['chunks'] > 20
    measured = measure_peak(output)
    measured.update(measure_loudness(output, ffmpeg=Path(native_assets[-1])))
    assert not measured['clipped']
    print(json.dumps(dict(backend='library', long_seconds=info.seconds,
        frames=info.frames, chunks=result['provenance']['chunks'], render_seconds=elapsed,
        max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        measurements=measured, pcm_sha256=hashlib.sha256(output.read_bytes()).hexdigest())))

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
                                reason='Explicit native fixture opt-in required')


@pytest.fixture
def native_assets(tmp_path):
    if sys.platform == 'win32':
        root = Path(os.environ['RES05_WINDOWS_ASSETS']).resolve()
        candidates = [p for p in root.glob('*.dll')
                      if re.fullmatch(r'(?:lib)?fluidsynth(?:-\d+)?\.dll', p.name, re.I)]
        assert len(candidates) == 1, candidates
        library = candidates[0]
        sf = root / 'TimGM6mb.sf2'
        license_path = root / 'soundfont-license.txt'
        runtime_license = root / 'runtime-license.txt'
        assert all(p.is_file() for p in (library, sf, license_path, runtime_license))
        assert hashlib.sha256(sf.read_bytes()).hexdigest() == 'c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854'
        assert hashlib.sha256(license_path.read_bytes()).hexdigest() == '6ef01652619cf29b289a9403cd2ab59550fa3e2c30844c67292eea5421f993e9'
        binary = resolve_ffmpeg()
        assert binary, 'Pinned FFmpeg fixture required'
        # The production CLI guard intentionally excludes this post-2.4 runtime.
        # Windows qualification invokes only explicit shared-library node IDs.
        return None, library, sf, license_path, runtime_license, '2.6.3', binary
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
    elif sys.platform == 'win32':
        # Preserve the reviewed private dependency set beside the selected DLL.
        for dll in library.parent.glob('*.dll'):
            names[dll.name] = dll
        settings['library'] = library.name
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
    folder = output.parent
    midi = folder / 'music-000001.mid'
    provenance = folder / 'music-000001.music.json'
    assert midi.read_bytes().startswith(b'MThd')
    assert json.loads(provenance.read_text(encoding='utf-8'))['engine'] == 'fluidsynth'
    assert {row['name']: row['sha256'] for row in result['files']}[midi.name] == hashlib.sha256(midi.read_bytes()).hexdigest()
    jobs = list((project / 'music-jobs').glob('*/cue.mid'))
    assert len(jobs) == 1 and midi.read_bytes() == jobs[0].read_bytes()
    midi_bytes = midi.read_bytes()
    previous = hashlib.sha256(output.read_bytes()).hexdigest()
    # Removing both a file and its inventory entry must not make an incomplete
    # export look complete. The original verified cache can repair publication.
    marker = folder / 'complete.json'
    receipt = json.loads(marker.read_text(encoding='utf-8'))
    receipt['files'] = [row for row in receipt['files'] if row['name'] != midi.name]
    marker.write_text(json.dumps(receipt), encoding='utf-8')
    midi.unlink()
    repaired = render_project(plan, project, engine=NoSpeech(), ffmpeg=native_assets[-1])
    assert repaired['run_key'] == result['run_key']
    assert midi.read_bytes() == midi_bytes
    assert hashlib.sha256(output.read_bytes()).hexdigest() == previous
    assert list((project / 'quarantine').glob(result['run_key'] + '.*'))
    assert len(list((project / 'music-jobs').glob('*/cue.mid'))) == 1
    with (manifest.parent / 'instrument.sf2').open('r+b') as stream:
        stream.write(b'changed')
    with pytest.raises(ModelManifestError, match='Checksum'):
        render_project(plan, project, engine=NoSpeech(), ffmpeg=native_assets[-1])
    assert hashlib.sha256(output.read_bytes()).hexdigest() == previous


def test_real_three_minute_disk_backed_instrumental(tmp_path, native_assets):
    if sys.platform != 'win32':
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
        max_child_rss_kib=(None if sys.platform == 'win32' else
                           resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),
        measurements=measured, pcm_sha256=hashlib.sha256(output.read_bytes()).hexdigest())))


@pytest.mark.parametrize('backend,format,rate', [
    ('cli', 'wav', 24000),
    ('library', 'mp3', 48000),
    ('library', 'wav', 44100),
    ('cli', 'mp3', 48000),
])
def test_real_mixed_scene_with_retained_clips_and_master(tmp_path, native_assets, backend, format, rate):
    """Real DSP and instruments; the selected dialogue recording is synthetic."""
    import math
    from carr_library.audio.clips import retain_pcm_asset
    from carr_library.audio.production import parse_script, render_project
    from carr_library.audio.peak_guard import peak_guard_matches
    from carr_library.audio.export_measurement import measure_encoded_output
    project = tmp_path / 'project'
    profile(project / 'models/fluid', native_assets, backend)
    binary = native_assets[-1]
    fixtures = tmp_path / 'fixtures'
    fixtures.mkdir()
    original = fixtures / 'synthetic-dialogue.wav'
    values = array('h', (round(7000 * math.sin(2 * math.pi * 220 * i / 8000))
                         for i in range(8000)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(original), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    dialogue, _ = retain_pcm_asset(original, project)
    retained = {}
    cue_reports = {}
    for cue in music.SOUND_CUES:
        first = music.render_sound_cue(fixtures / (cue + '.wav'), cue=cue,
            duration=.5, seed=41, ffmpeg=binary)
        second = music.render_sound_cue(fixtures / (cue + '-repeat.wav'), cue=cue,
            duration=.5, seed=41, ffmpeg=binary)
        info, samples = pcm(first['path'])
        assert (info.frames, info.rate) == (12000, 24000)
        assert 0 < max(map(abs, samples)) < 32768
        assert samples == pcm(second['path'])[1]
        assert first['provenance']['sha256'] == hashlib.sha256(first['path'].read_bytes()).hexdigest()
        retained[cue], _ = retain_pcm_asset(first['path'], project)
        cue_reports[cue] = dict(frames=info.frames, sha256=first['provenance']['sha256'])
    for cue in ('noise', 'door'):
        changed = music.render_sound_cue(fixtures / (cue + '-changed.wav'), cue=cue,
            duration=.5, seed=42, ffmpeg=binary)
        assert pcm(changed['path'])[1] != pcm(fixtures / (cue + '.wav'))[1]
    plan = parse_script(
        f'[output format={format} sample_rate={rate} stems=true]\n'
        '[master-effect loudness target_lufs=-18 peak_db=-1]\n'
        '[role Narrator voice=unavailable:clone]\n'
        '[music engine=fluidsynth model_manifest=fluid/manifest.json mood=calm '
        'tempo=137 seed=29 gain=0.2 instrumentation=strings meter=6/8]\n'
        f'[take {dialogue}]\nNarrator: Synthetic dialogue qualification.\n'
        f'[sound {retained["door"]} gain=0.4 pan=left]\n'
        f'[clip {retained["click"]} start=0.25 track=sfx gain_db=-6]\n'
        f'[clip {retained["chime"]} start=1.5 track=music gain_db=-6]\n'
        f'[clip {retained["noise"]} start=3 track=ambience duration=0.375 fade_out=0.05 gain_db=-12]\n'
        '[duration 6.125]')
    started = time.perf_counter()
    first = render_project(plan, project, engine=None, ffmpeg=binary)
    elapsed = time.perf_counter() - started
    folder = Path(first['output']).parent
    master = folder / 'master.wav'
    info = wav_info(master)
    frames = round(rate * 6.125)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
    assert first['status'] == 'complete' and first['frames'] == frames
    assert len(first['stems']) == 6 and len(set(first['stem_labels'].values())) == 6
    for stem in first['stems']:
        stem_info = wav_info(stem)
        assert (stem_info.frames, stem_info.rate, stem_info.channels) == (frames, rate, 2)
    assert (folder / 'music-000001.mid').read_bytes().startswith(b'MThd')
    assert not first['measurements']['clipped']
    measured = measure_loudness(master, ffmpeg=binary)
    assert measured['integrated_lufs'] is not None
    assert measured['integrated_lufs'] == first['measurements']['integrated_lufs']
    assert measured['true_peak_dbfs'] == first['measurements']['true_peak_dbfs']
    decision = first['master_processing']['loudness_target']
    assert decision['status'] in ('within_target', 'outside_target')
    if decision['status'] == 'within_target':
        assert abs(measured['integrated_lufs'] + 18) <= .1
        assert measured['true_peak_dbfs'] <= -1
    assert 'Synthetic dialogue qualification.' in (folder / 'subtitles.srt').read_text(encoding='utf-8')
    timeline = json.loads((folder / 'timeline.json').read_text(encoding='utf-8'))
    scene = timeline['scenes'][0]
    assert len(scene['clips']) == 3
    assert sorted(row['start_frame'] for row in scene['clips']) == [
        round(rate * .25), round(rate * 1.5), 3 * rate]
    assert hashlib.sha256(original.read_bytes()).hexdigest() == original_hash
    for name in retained.values():
        assert hashlib.sha256((project / 'assets' / name).read_bytes()).hexdigest() == name[:-4]
    if format != 'wav':
        actual = measure_encoded_output(Path(first['output']), format=format, ffmpeg=binary)
        assert first['encoded_measurements'] == actual
        assert peak_guard_matches(first['encoded_peak_guard'], actual)
    before = {row['name']: row['sha256'] for row in first['files']}
    second = render_project(plan, project, engine=None, ffmpeg=binary)
    assert second['run_key'] == first['run_key']
    assert before == {row['name']: row['sha256'] for row in second['files']}
    for name, digest in before.items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    print(json.dumps(dict(scene='mixed synthetic dialogue + four cues + instrumental',
        backend=backend, format=format, rate=rate, frames=frames, elapsed=elapsed,
        cues=cue_reports, measured=measured, master_target=decision,
        encoded=first.get('encoded_measurements'))))


# All twelve keys in both modes. Keep these wire expectations independent of
# the implementation's key-signature and program lookup tables.
_DIRECTION_KEYS = [
    ('C', 0, -3), ('C#', 7, 4), ('D', 2, -1), ('Eb', -3, -6),
    ('E', 4, 1), ('F', -1, -4), ('F#', 6, 3), ('G', 1, -2),
    ('Ab', -4, -7), ('A', 3, 0), ('Bb', -2, -5), ('B', 5, 2),
]
_DIRECTION_PROGRAMS = [
    ('piano', 0, 0), ('strings', 48, 48), ('organ', 19, 16),
    ('brass', 61, 60), ('woodwind', 73, 71), ('mallet', 11, 8),
    ('synth', 80, 89),
]


@pytest.mark.parametrize('index,key,mode,signature', [
    (2 * i + j, key, mode, (major, minor)[j])
    for i, (key, major, minor) in enumerate(_DIRECTION_KEYS)
    for j, mode in enumerate(('major', 'minor'))
])
def test_real_music_direction_matrix(tmp_path, native_assets, index, key, mode, signature):
    """Render the same original score through the tone and real SoundFont paths."""
    import struct
    from carr_library.audio.models import MusicDirection

    rate = (8000, 16000, 22050, 24000, 44100, 48000, 96000)[index % 7]
    tempo = (30, 90, 120, 137.3, 173.4567, 239.99, 240)[index % 7]
    instrument, program_a, program_b = _DIRECTION_PROGRAMS[index % 7]
    meter = ('3/4', '4/4', '6/8')[index % 3]
    direction = MusicDirection(
        genre=('ambient', 'cinematic', 'classical', 'electronic')[index % 4],
        instrumentation=instrument, key=key, mode=mode, meter=meter,
        intensity=.5 + .1 * (index % 5))
    manifest = profile(tmp_path / 'model', native_assets, 'library')
    settings = dict(duration=2.125, sample_rate=rate, tempo=tempo, mood='bright',
                    seed=17 + index, gain=.18, ffmpeg=native_assets[-1],
                    direction=direction)
    records = []
    for engine in ('procedural', 'fluidsynth'):
        started = time.perf_counter()
        result = music.render_music(
            tmp_path / (engine + '-музика.wav'), engine=engine,
            manifest=manifest if engine == 'fluidsynth' else None, **settings)
        elapsed = time.perf_counter() - started
        info, samples = pcm(result['path'])
        assert (info.frames, info.rate, info.channels) == (round(2.125 * rate), rate, 1)
        assert 0 < max(map(abs, samples)) < 32768
        midi = result['midi'].read_bytes()
        assert midi[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
        assert midi[14:18] == b'MTrk' and int.from_bytes(midi[18:22], 'big') == len(midi) - 22
        expected = (b'\x00\xff\x51\x03' + round(60_000_000 / tempo).to_bytes(3, 'big')
                    + b'\x00\xff\x58\x04' + bytes((int(meter[0]), 2 if meter[-1] == '4' else 3, 24, 8))
                    + b'\x00\xff\x59\x02' + bytes((signature & 255, int(mode == 'minor')))
                    + bytes((0, 0xc0, program_a, 0, 0xc1, program_b)))
        assert midi[22:22 + len(expected)] == expected
        receipt = json.loads(result['manifest'].read_text(encoding='utf-8'))
        assert receipt['direction']['key'] == key and receipt['direction']['mode'] == mode
        assert receipt['direction']['instrumentation'] == instrument
        assert receipt['direction']['meter'] == meter
        assert receipt['listening_acceptance'] == 'NOT_RUN'
        measured = measure_peak(result['path'])
        measured.update(measure_loudness(result['path'], ffmpeg=Path(native_assets[-1])))
        assert not measured['clipped']
        print(json.dumps(dict(case=index, key=key, mode=mode, instrument=instrument,
              engine=engine, tempo=tempo, meter=meter, frames=info.frames,
              render_seconds=elapsed, measurements=measured,
              midi_sha256=hashlib.sha256(midi).hexdigest(),
              pcm_sha256=hashlib.sha256(samples.tobytes()).hexdigest())))
        records.append(midi)
    assert records[0] == records[1]


def test_real_music_direction_seed_and_instrument_scope(tmp_path, native_assets):
    """A program changes real SoundFont timbre, not the procedural tone preview."""
    from carr_library.audio.models import MusicDirection

    manifest = profile(tmp_path / 'model', native_assets, 'library')
    common = dict(duration=2.125, sample_rate=24000, tempo=137.3,
                  mood='bright', gain=.18, ffmpeg=native_assets[-1])
    direction = dict(genre='electronic', key='A', mode='minor', meter='6/8', intensity=.8)
    for engine in ('procedural', 'fluidsynth'):
        values = {}
        for label, instrument, seed in (
                ('base', 'piano', 17), ('repeat', 'piano', 17),
                ('instrument', 'strings', 17), ('seed', 'piano', 2147483647)):
            result = music.render_music(
                tmp_path / f'{engine}-{label}.wav', engine=engine,
                manifest=manifest if engine == 'fluidsynth' else None,
                direction=MusicDirection(instrumentation=instrument, **direction),
                seed=seed, **common)
            info, samples = pcm(result['path'])
            assert (info.frames, info.rate) == (51000, 24000)
            assert 0 < max(map(abs, samples)) < 32768
            values[label] = (result['midi'].read_bytes(), samples.tobytes())
        assert values['base'] == values['repeat']
        assert values['base'][0] != values['instrument'][0]
        assert values['base'][0] != values['seed'][0]
        assert values['base'][1] != values['seed'][1]
        assert (values['base'][1] == values['instrument'][1]) == (engine == 'procedural')



@pytest.mark.parametrize('backend', ['cli', 'library'])
def test_res05_real_fluidsynth_manual_resume_credit(tmp_path, native_assets, backend):
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceUnavailable
    from carr_library.operations.admission import generation_request

    manifest = profile(tmp_path / 'model', native_assets, backend)
    target = tmp_path / 'credit.wav'
    options = dict(duration=9, tempo=240, seed=19)
    render_options = dict(**options, engine='fluidsynth', manifest=manifest, ffmpeg=native_assets[-1])
    assert music.fluidsynth_resume_admission(target, manifest=manifest, **options) == (0, ())
    def stop(message):
        raise InterruptedError('Stop after accepted FluidSynth chunk.')
    with pytest.raises(InterruptedError, match='accepted FluidSynth'):
        music.render_music(target, on_status=stop, **render_options)
    chunk = target.with_name('credit.music-work') / 'part-00000000.wav'
    retained = chunk.read_bytes()
    credit, chunks = music.fluidsynth_resume_admission(target, manifest=manifest, **options)
    assert credit == 4 * 48000 * 2
    assert chunks == ((0, hashlib.sha256(retained).hexdigest()),)
    assert music.procedural_resume_admission(target, **options) == (0, ())
    assert music.fluidsynth_resume_admission(target, manifest=manifest, **{**options, 'seed': 20}) == (0, ())
    # A different valid manifest identity cannot borrow this profile's credit.
    payload = json.loads(manifest.read_text())
    payload['model_id'] = 'another-profile'
    other = manifest.with_name('other.json')
    other.write_text(json.dumps(payload), encoding='utf-8')
    assert music.fluidsynth_resume_admission(target, manifest=other, **options) == (0, ())
    other.unlink()  # Complete manifest inventory must remain unchanged for the renderer.
    old = generation_request(9, tmp_path, ResourceLimits())
    limits = ResourceLimits(disk_bytes=old.disk_bytes-credit, min_free_disk_bytes=0)
    broker = ResourceBroker.for_app(tmp_path, limits=limits)
    with pytest.raises(ResourceUnavailable, match='disk_bytes'):
        with broker.reserve(old, operation_id='res05-fluid-full'):
            pytest.fail('Old full budget should be refused.')
    request = generation_request(9, tmp_path, limits, resume_pcm_bytes=credit)
    with broker.reserve(request, operation_id='res05-fluid-credit') as lease:
        result = music.render_music(target, resume_chunks=chunks, cancelled=lease.cancelled, **render_options)
    reference = music.render_music(tmp_path / 'reference.wav', **render_options)
    assert result['provenance']['reused_chunks'] == 1
    assert target.read_bytes() == reference['path'].read_bytes()
    assert result['midi'].read_bytes() == reference['midi'].read_bytes()
    assert chunk.read_bytes() == retained and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('backend', ['cli', 'library'])
def test_res05_real_fluidsynth_credited_chunk_and_asset_refusal(tmp_path, native_assets, backend):
    manifest = profile(tmp_path / 'model', native_assets, backend)
    target = tmp_path / 'credit.wav'
    options = dict(duration=9, tempo=240, seed=19)
    render_options = dict(**options, engine='fluidsynth', manifest=manifest, ffmpeg=native_assets[-1])
    def stop(message):
        raise InterruptedError('Stop after accepted FluidSynth chunk.')
    with pytest.raises(InterruptedError, match='accepted FluidSynth'):
        music.render_music(target, on_status=stop, **render_options)
    work = target.with_name('credit.music-work')
    chunk = work / 'part-00000000.wav'
    original = chunk.read_bytes()
    credit, chunks = music.fluidsynth_resume_admission(target, manifest=manifest, **options)
    assert credit > 0
    font = manifest.parent / 'instrument.sf2'
    with font.open('r+b') as stream:
        first = stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0] ^ 255]))
    with pytest.raises(ModelManifestError, match='Checksum'):
        music.render_music(target, resume_chunks=chunks, **render_options)
    assert not target.exists() and chunk.read_bytes() == original
    with font.open('r+b') as stream:
        stream.write(first)
    chunk.write_bytes(b'changed')
    assert music.fluidsynth_resume_admission(target, manifest=manifest, **options) == (0, ())
    with pytest.raises(ValueError, match='Credited music checkpoints changed'):
        music.render_music(target, resume_chunks=chunks, **render_options)
    assert not target.exists() and chunk.read_bytes() == b'changed'


@pytest.mark.skipif(os.environ.get('RES05_LONG_NATIVE') != '1',
                    reason='Explicit two-hour native qualification opt-in required')
def test_real_two_hour_fluidsynth_resume_and_pcm_identity(tmp_path, native_assets):
    """Actual original two-hour SoundFont synthesis, not prebuilt PCM assembly."""
    from carr_library.audio.models import MusicDirection

    manifest = profile(tmp_path / 'model', native_assets, 'library')
    rate, seconds = int(os.environ.get('RES05_LONG_RATE', '8000')), 7200
    assert rate in (8000, 48000), 'Only the reviewed native long profiles are supported'
    gain = .2 if rate == 8000 else .8
    frames = rate * seconds
    target = tmp_path / 'two-hour.wav'
    options = dict(duration=seconds, sample_rate=rate, tempo=30, seed=37,
                   mood='calm', gain=gain, engine='fluidsynth', manifest=manifest,
                   ffmpeg=native_assets[-1],
                   direction=MusicDirection(genre='cinematic', instrumentation='strings'))
    work = tmp_path / 'two-hour.music-work'
    completed = []
    def stop_after_four(message):
        completed.append(message)
        if len(completed) == 4:
            raise InterruptedError('Stop after four accepted native chunks.')

    started = time.perf_counter()
    with pytest.raises(InterruptedError, match='four accepted native chunks'):
        music.render_music(target, on_status=stop_after_four, **options)
    assert not target.exists() and not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    prefix = json.loads((work / 'state.json').read_text(encoding='utf-8'))['chunks']
    assert set(prefix) == {'0', '1', '2', '3'}
    result = music.render_music(target, **options)
    elapsed = time.perf_counter() - started
    provenance = result['provenance']
    info = wav_info(target)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 1)
    assert provenance['chunks'] == 225 and provenance['reused_chunks'] == 4
    state = json.loads((work / 'state.json').read_text(encoding='utf-8'))['chunks']
    assert len(state) == 225 and all(state[k] == v for k, v in prefix.items())
    assert sum(row['frames'] for row in state.values()) == frames
    assert len({row['sha256'] for row in state.values()}) > 1

    def digest(path):
        with path.open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').hexdigest()

    # Verify original checkpoints and final PCM in sequence, bounded memory.
    expected, actual = hashlib.sha256(), hashlib.sha256()
    for number in range(225):
        chunk = work / f'part-{number:08d}.wav'
        assert digest(chunk) == state[str(number)]['sha256']
        with wave.open(str(chunk), 'rb') as audio:
            assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(),
                    audio.getsampwidth()) == (32 * rate, rate, 1, 2)
            while block := audio.readframes(32768):
                expected.update(block)
    with wave.open(str(target), 'rb') as audio:
        while block := audio.readframes(32768):
            actual.update(block)
    assert actual.digest() == expected.digest()
    assert digest(target) == provenance['sha256']
    assert result['midi'].read_bytes().startswith(b'MThd')
    assert provenance['listening_acceptance'] == 'NOT_RUN'
    measured = measure_peak(target)
    measured.update(measure_loudness(target, ffmpeg=Path(native_assets[-1])))
    assert 0 < measured['peak'] < 1 and not measured['clipped']
    assert measured['integrated_lufs'] is not None
    assert measured['true_peak_dbfs'] is not None
    if sys.platform != 'win32':
        import resource
        child_rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        self_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    else:
        child_rss = self_rss = None
    print(json.dumps(dict(profile='two-hour-real-native-resume', frames=frames,
        rate=rate, gain=gain, runtime=native_assets[-2], platform=sys.platform,
        chunks=225, reused=4, render_seconds=elapsed, bytes=target.stat().st_size,
        max_child_rss_kib=child_rss, self_rss_kib=self_rss,
        pcm_sha256=actual.hexdigest(), wav_sha256=provenance['sha256'],
        measurements=measured, listening='NOT_RUN')))

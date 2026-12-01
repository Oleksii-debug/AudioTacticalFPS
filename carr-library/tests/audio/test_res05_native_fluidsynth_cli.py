"""Real opt-in FluidSynth CLI qualification, with private distribution fixtures only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import pytest

from carr_library.audio import music
from carr_library.audio.ffmpeg import wav_info, measure_peak, measure_loudness


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(scope='module')
def native_cli(tmp_path_factory):
    executable = shutil.which('fluidsynth')
    ffmpeg = shutil.which('ffmpeg')
    soundfont = Path('/usr/share/sounds/sf2/TimGM6mb.sf2')
    notice = Path('/usr/share/doc/timgm6mb-soundfont/copyright')
    runtime_notice = Path('/usr/share/doc/fluidsynth/copyright')
    required = os.environ.get('RES05_REQUIRE_CLI') == '1'
    if not (executable and ffmpeg and soundfont.is_file() and notice.is_file() and runtime_notice.is_file()):
        if required:
            pytest.fail('Required native CLI, FFmpeg or reviewed SoundFont/license fixture is absent.')
        pytest.skip('Native Debian CLI and reviewed local asset fixture are not available.')
    report = subprocess.run([executable, '--version'], check=True, capture_output=True, text=True)
    assert '2.4.4' in report.stdout + report.stderr
    assert sha(soundfont) == 'c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854'
    root = tmp_path_factory.mktemp('fluid-cli-profile')
    assets = {'fluidsynth': Path(executable), 'instrument.sf2':soundfont,
              'soundfont-license.txt':notice, 'runtime-license.txt':runtime_notice}
    for name, path in assets.items():
        shutil.copy2(path, root / name)
    manifest = root / 'manifest.json'
    manifest.write_text(json.dumps({
        'schema_version':1, 'engine':'fluidsynth', 'model_id':'debian-native-cli-fixture',
        'revision':sha(soundfont), 'license':'GPL-2.0-only', 'license_accepted':True,
        'files':{name:sha(root/name) for name in assets},
        'settings':{'api_source_revision':music.FLUIDSYNTH_API_SOURCE, 'backend':'cli',
                    'executable':'fluidsynth', 'soundfont':'instrument.sf2', 'runtime_version':'2.4.4',
                    'runtime_license':'LGPL-2.1-or-later', 'timeout_seconds':60,
                    'output_rights_notice':'TimGM6mb GPL-2.0-only; private test asset, not distributed.'}
    }), encoding='utf-8')
    print('NATIVE_CLI_IDENTITY ' + json.dumps({'version':report.stdout + report.stderr,
          'binary_sha256':sha(executable), 'soundfont_sha256':sha(soundfont),
          'ffmpeg_sha256':sha(ffmpeg)}))
    return manifest, ffmpeg


@pytest.mark.parametrize('rate', (8000,16000,22050,24000,44100,48000,96000))
def test_actual_cli_at_explicit_rate(tmp_path, native_cli, rate):
    manifest, ffmpeg = native_cli
    settings = dict(duration=1.125,sample_rate=rate,tempo=120,seed=211,mood='bright',
                    engine='fluidsynth',manifest=manifest,ffmpeg=ffmpeg)
    target = tmp_path/'native.wav'
    start = time.perf_counter()
    result = music.render_music(target, **settings)
    elapsed = time.perf_counter()-start
    info = wav_info(target)
    assert (info.rate,info.channels,info.frames) == (rate,1,round(1.125*rate))
    peak = measure_peak(target)
    assert 0 < peak['peak'] < 1 and not peak['clipped']
    loudness = measure_loudness(target,ffmpeg=ffmpeg)
    assert loudness['integrated_lufs'] is not None
    other = music.render_music(tmp_path/'procedural.wav', **{**settings,'engine':'procedural','manifest':None})
    assert result['midi'].read_bytes()==other['midi'].read_bytes()
    assert sha(target)!=sha(other['path'])
    print('NATIVE_CLI_PCM '+json.dumps({'rate':rate,'frames':info.frames,'elapsed_seconds':elapsed,
          'sha256':sha(target),**peak,**loudness}))


def test_actual_cli_resume_and_scene(tmp_path, native_cli):
    from carr_library.audio.production import parse_script, render_project
    manifest, ffmpeg = native_cli
    settings = dict(duration=16.125,sample_rate=8000,tempo=120,seed=212,mood='calm',
                    engine='fluidsynth',manifest=manifest,ffmpeg=ffmpeg)
    target=tmp_path/'resume.wav'
    def interrupt(message):
        raise InterruptedError('Stop after accepted CLI chunk.')
    with pytest.raises(InterruptedError):
        music.render_music(target,**settings,on_status=interrupt)
    part=tmp_path/'resume.music-work/part-00000000.wav'
    first=sha(part)
    assert not target.exists()
    started=time.perf_counter()
    result=music.render_music(target,**settings)
    elapsed=time.perf_counter()-started
    assert sha(part)==first and result['provenance']['reused_chunks']==1
    assert result['provenance']['chunks']==3 and wav_info(target).frames==129000
    reference=music.render_music(tmp_path/'reference.wav',**settings)
    assert sha(target)==sha(reference['path']) and result['midi'].read_bytes()==reference['midi'].read_bytes()
    project=tmp_path/'project'
    (project/'models').mkdir(parents=True)
    shutil.copytree(manifest.parent,project/'models/fluid')
    plan=parse_script('[output sample_rate=8000 stems=false]\n'
        '[music engine=fluidsynth model_manifest=fluid/manifest.json gain=0.2]\n[pause 1.25]')
    class NoSpeech:
        def cache_identity(self,voice): return {'fixture':'no-speech'}
        def synthesize(self,*args,**kwargs): pytest.fail('Instrumental scene must not synthesize speech.')
    scene=render_project(plan,project,engine=NoSpeech(),ffmpeg=ffmpeg)
    assert scene['status']=='complete' and wav_info(scene['output']).frames==10000
    print('NATIVE_CLI_RESUME '+json.dumps({'elapsed_seconds':elapsed,'reused_chunks':1,
        'frames':129000,'sha256':sha(target),'scene_sha256':sha(scene['output']),
        **measure_peak(target),**measure_loudness(target,ffmpeg=ffmpeg)}))


def test_actual_cli_ignores_ambient_gain_and_preserves_user_config(tmp_path, native_cli, monkeypatch):
    manifest, ffmpeg = native_cli
    clean = tmp_path / 'clean-home'
    poison = tmp_path / 'synthetic-home'
    clean.mkdir()
    poison.mkdir()
    # A legitimate FluidSynth shell setting that would silence this fixture.
    payload = b'set synth.gain 0\n'
    user_config = poison / '.fluidsynth'
    user_config.write_bytes(payload)
    windows_config = poison / 'fluidsynth.cfg'
    windows_config.write_bytes(payload)
    settings = dict(duration=1.125, sample_rate=16000, tempo=120, seed=2601,
                    mood='bright', engine='fluidsynth', manifest=manifest, ffmpeg=ffmpeg)
    for home, name in ((clean, 'clean.wav'), (poison, 'ambient.wav')):
        monkeypatch.setenv('HOME', str(home))
        monkeypatch.setenv('USERPROFILE', str(home))
        result = music.render_music(tmp_path/name, **settings)
        assert wav_info(result['path']).frames == 18000
        assert measure_peak(result['path'])['peak'] > 0
    assert sha(tmp_path/'clean.wav') == sha(tmp_path/'ambient.wav')
    assert user_config.read_bytes() == windows_config.read_bytes() == payload
    print('NATIVE_CONFIG_ISOLATION_MATCH ' + sha(tmp_path/'clean.wav'), flush=True)

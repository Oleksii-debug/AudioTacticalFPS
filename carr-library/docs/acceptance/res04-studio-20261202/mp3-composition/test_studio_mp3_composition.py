"""One actual render across the composed DSP, chapters and MP3 cache boundary.

Revision zero is a historical cache-key fixture using current DSP/encoding;
this test does not reconstruct the earlier encoder's output.
"""
from array import array
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

from carr_library.audio import ffmpeg as audio, mastering, mp3_gapless, production


def test_composed_dsp_mp3_reexport_retains_verified_pcm_and_chapters(tmp_path, monkeypatch):
    binary = Path(os.environ['CARR_FFMPEG']).resolve(strict=True)
    calls = {'speech': [], 'voice': 0, 'master': 0, 'encode': 0}

    class Speech:
        def cache_identity(self, voice):
            return {'fixture': 'studio-mp3-composition-v1', 'voice': voice}

        def synthesize(self, text, output, **kwargs):
            calls['speech'].append(text)
            frames = 17 if text == 'Short.' else 1600
            data = array('h', (3000 if i % 8 < 4 else -3000 for i in range(frames)))
            if sys.byteorder != 'little':
                data.byteswap()
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, 8000, frames, 'NONE', 'PCM'))
                stream.writeframes(data.tobytes())
            return output

    for module, name, counter in ((audio, 'process_voice', 'voice'),
                                  (mastering, 'process_master', 'master'),
                                  (audio, 'transcode', 'encode')):
        actual = getattr(module, name)

        def observed(*args, _actual=actual, _counter=counter, **kwargs):
            calls[_counter] += 1
            return _actual(*args, **kwargs)

        monkeypatch.setattr(module, name, observed)

    plan = production.parse_script(
        '[output format=mp3 sample_rate=16000 stems=false]\n'
        '[role A voice=local:fixture]\n[role B voice=local:fixture]\n'
        '[effect A denoise reduction_db=.01 floor_db=-80]\n'
        '[effect B limiter attack_ms=.1 ceiling_db=-3]\n'
        '[master mix=.5]\n[master-effect denoise reduction_db=.01 floor_db=-80]\n'
        '# Короткий розділ\nA: Short.\n# Second chapter\nB: Longer.')
    engine = Speech()
    revision = mp3_gapless.MP3_GAPLESS_REVISION
    assert revision == 1 and mastering.MASTER_REVISION == 4
    monkeypatch.setattr(mp3_gapless, 'MP3_GAPLESS_REVISION', 0)
    first = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert calls == {'speech': ['Short.', 'Longer.'], 'voice': 2, 'master': 1, 'encode': 1}
    original = {p.name: sha256(p.read_bytes()).hexdigest()
                for p in Path(first['output']).parent.iterdir() if p.is_file()}

    monkeypatch.setattr(mp3_gapless, 'MP3_GAPLESS_REVISION', revision)
    second = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert calls == {'speech': ['Short.', 'Longer.'], 'voice': 2, 'master': 1, 'encode': 2}
    assert first['run_key'] != second['run_key']
    assert first['frames'] == second['frames'] == 3234
    assert first['chapters'] == second['chapters']
    assert second['master_processing']['revision'] == 4
    assert [(row['start_frame'], row['end_frame']) for row in second['chapters']] == [(0, 34), (34, 3234)]
    assert original == {p.name: sha256(p.read_bytes()).hexdigest()
                        for p in Path(first['output']).parent.iterdir() if p.is_file()}
    for name in ('master.wav', 'chapter-000001.wav', 'chapter-000002.wav'):
        old = Path(first['output']).with_name(name)
        new = Path(second['output']).with_name(name)
        assert old.read_bytes() == new.read_bytes()

    decoded = subprocess.run([str(binary), '-v', 'error', '-nostdin', '-i', second['output'],
                              '-f', 'wav', '-c:a', 'pcm_s16le', '-'],
                             check=True, capture_output=True, timeout=30)
    with wave.open(io.BytesIO(decoded.stdout), 'rb') as stream:
        rate, channels = stream.getframerate(), stream.getnchannels()
        frames = len(stream.readframes(1 << 30)) // (2 * channels)
    assert (rate, channels, frames) == (16000, 2, 3234)
    probe = binary.with_name('ffprobe.exe' if binary.suffix == '.exe' else 'ffprobe')
    chapters = json.loads(subprocess.run(
        [str(probe), '-v', 'error', '-show_chapters', '-of', 'json', second['output']],
        check=True, capture_output=True, timeout=30).stdout)['chapters']
    assert [row['tags']['title'] for row in chapters] == ['Короткий розділ', 'Second chapter']
    assert abs(float(chapters[-1]['end_time']) - 3234 / 16000) <= .000501

    third = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert third['run_key'] == second['run_key']
    assert calls == {'speech': ['Short.', 'Longer.'], 'voice': 2, 'master': 1, 'encode': 2}
    Path(__file__).with_name('composition-result.json').write_text(json.dumps({
        'status': 'PASS', 'calls': calls, 'frames': frames, 'sample_rate': rate,
        'channels': channels, 'chapters': second['chapters'],
        'historical_key_run': first['run_key'], 'current_run': second['run_key'],
        'mp3_gapless_revision': revision, 'master_revision': mastering.MASTER_REVISION,
        'pcm_sha256': sha256(Path(second['output']).with_name('master.wav').read_bytes()).hexdigest(),
        'mp3_sha256': sha256(Path(second['output']).read_bytes()).hexdigest(),
        'runtime': str(binary), 'runtime_sha256': sha256(binary.read_bytes()).hexdigest(),
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

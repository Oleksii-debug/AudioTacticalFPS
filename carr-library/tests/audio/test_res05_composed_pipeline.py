"""Cross-component RES-05 native PCM -> listening copy -> retained report checks."""
from array import array
from copy import deepcopy
import hashlib
import inspect
import json
import math
from pathlib import Path
import random
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.export_measurement import measure_encoded_output
from carr_library.audio.master_loudness import master_loudness_report
from carr_library.audio.mastering import process_master
from carr_library.audio.models import Effect, Pause, ProductionPlan, Role, Scene
from carr_library.audio.peak_guard import encode_peak_guard, peak_guard_matches
from carr_library.audio.production import _verified_output
from carr_library.ui.studio_render_summary import render_completion_text


def _hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _source(path, material):
    rate = 48000
    seconds = .2 if material == 'short' else 2.125
    rng = random.Random(37)
    samples = array('h')
    for i in range(round(rate * seconds)):
        if material == 'silence':
            left = right = 0
        elif material == 'transient':
            amp = 13000 if i % (rate // 8) < rate // 100 else 280
            left = round(amp * (1 if rng.random() > .5 else -1))
            right = round(amp * math.sin(2 * math.pi * 3001 * i / rate))
        else:
            amp = 1000 if i < rate // 2 or rate <= i < rate * 3 // 2 else 7000
            left = round(amp * math.sin(2 * math.pi * 220 * i / rate))
            right = round(amp * math.sin(2 * math.pi * 331 * i / rate))
        samples.extend((left, right))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(samples.tobytes())
    return round(rate * seconds), rate


def _accept(directory, key, format, rate, frames):
    if 'plan' in inspect.signature(_verified_output).parameters:
        # This is a legacy unmarked completion, not an untyped stand-in for a plan.
        plan = ProductionPlan(
            title='Qualification', original_script='', roles=(Role('Narrator'),),
            scenes=(Scene('qualification', 'Qualification',
                          (Pause('qualification-pause', frames / rate),)),),
            output_format=format, sample_rate=rate, export_stems=False,
            schema_version=1)
        return _verified_output(directory, key, lambda: False, plan=plan)
    return _verified_output(directory, key, lambda: False)


@pytest.mark.parametrize('format', ['mp3', 'm4a', 'flac'])
@pytest.mark.parametrize('material', ['dynamic', 'transient', 'silence', 'short'])
def test_native_composed_pipeline(tmp_path, format, material):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed FFmpeg')
    source = tmp_path / 'source.wav'
    frames, rate = _source(source, material)
    source_hash = _hash(source)
    output = tmp_path / 'render'
    output.mkdir()
    master = output / 'master.wav'
    effects = () if material == 'transient' else (Effect('loudness', (('target_lufs', -18), ('peak_db', -1))),)
    process_master(source, master, ffmpeg=Path(binary), effects=effects)
    master_hash = _hash(master)
    info = audio.wav_info(master)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 2)
    measurements = audio.measure_peak(master)
    measurements.update(audio.measure_loudness(master, ffmpeg=Path(binary)))
    assert not measurements['clipped']
    if material == 'silence':
        with wave.open(str(master), 'rb') as stream:
            assert not any(stream.readframes(frames))
    target_report = master_loudness_report(effects, 1, measurements)
    if material == 'dynamic':
        assert target_report['status'] == 'within_target'
    if material in ('silence', 'short'):
        assert target_report['status'] == 'unmeasurable'
    target = output / ('master.' + format)
    metadata = output / 'chapters.ffmeta'
    metadata.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART=0\nEND={frames}\ntitle=Qualification\n', encoding='utf-8')
    metadata_hash = _hash(metadata)
    report, decision = encode_peak_guard(master, target, ffmpeg=Path(binary), format=format, metadata=metadata)
    assert peak_guard_matches(decision, report)
    assert report == measure_encoded_output(target, format=format, ffmpeg=Path(binary))
    assert _hash(master) == master_hash and _hash(source) == source_hash and _hash(metadata) == metadata_hash
    assert report['sha256'] == _hash(target)
    assert not list(output.glob('.peak-guard-*')) and not list(output.glob('.master-*'))
    (output / 'subtitles.srt').write_text('', encoding='utf-8')
    (output / 'timeline.json').write_text('{}', encoding='utf-8')
    shutil.copyfile(master, output / 'chapter-000001.wav')
    files = [{'name': p.name, 'size': p.stat().st_size, 'sha256': _hash(p)} for p in sorted(output.iterdir())]
    result = {'schema_version': 1, 'status': 'complete', 'run_key': 'res05-composed-test',
              'output_name': target.name, 'stem_names': [], 'files': files,
              'frames': frames, 'sample_rate': rate, 'duration_seconds': frames / rate,
              'measurements': measurements, 'measurement_artifact': 'master.wav',
              'encoded_measurements': report, 'encoded_peak_guard': decision,
              'master_processing': {'loudness_target': target_report} if target_report else {}}
    marker = output / 'complete.json'
    marker.write_text(json.dumps(result), encoding='utf-8')
    assert _accept(output, result['run_key'], format, rate, frames) == result
    saved = deepcopy(result)
    for language, pcm, decoded in [('en', 'PCM master', 'Decoded listening copy'),
                                    ('uk', 'PCM-майстер', 'Декодована копія')]:
        text = render_completion_text(result, language=language)
        assert pcm in text and decoded in text and text.index(pcm) < text.index(decoded)
        if decision['status'] == 'corrected':
            assert f"{decision['gain_db']:.2f} dB" in text
        if report['integrated_lufs'] is None:
            assert ('not measured' if language == 'en' else 'не виміряно') in text
    assert result == saved
    # A missing immutable PCM programme must not be accepted just because its
    # listening copy and its independent measurement still have valid hashes.
    result['files'] = [item for item in files if item['name'] != 'master.wav']
    marker.write_text(json.dumps(result), encoding='utf-8')
    assert _accept(output, result['run_key'], format, rate, frames) is None
    master.unlink()
    assert _accept(output, result['run_key'], format, rate, frames) is None
    print('COMPOSED ' + json.dumps({'material': material, 'format': format, 'frames': frames,
        'pcm': measurements, 'target': target_report, 'encoded': report, 'decision': decision}, ensure_ascii=False))

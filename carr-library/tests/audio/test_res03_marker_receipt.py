"""Scene markers use measured PCM, not mutable completion metadata."""
from copy import deepcopy
from dataclasses import replace
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line, Marker, ProductionPlan, Role, Scene, SAMPLE_RATES
from carr_library.audio import production_markers as markers


def _project(rate=8000, lengths=(3, 5, 7), *, with_markers=True):
    scenes = tuple(Scene(f'scene-{n}', f'Глава {n}', (Line(f'line-{n}', 'A', 'Привіт.'),))
                   for n in range(len(lengths)))
    saved = []
    chapters = []
    position = 0
    for n, (scene, frames) in enumerate(zip(scenes, lengths, strict=True)):
        chapters.append(dict(id=scene.id, title=scene.title, sample_rate=rate,
                             start_frame=position, end_frame=position + frames))
        # Intentionally out of order, coincident, and beyond the measured chapter.
        for k, offset in enumerate((frames - 1, 0, frames, 0, frames + 1)):
            saved.append(Marker(f'm-{n}-{k}', scene.id, offset / rate, f'Мітка {n}/{k}'))
        position += frames
    plan = ProductionPlan('Контроль', 'A: Привіт.', (Role('A'),), scenes, sample_rate=rate,
                          schema_version=4, audio_schema_version=1,
                          markers=tuple(saved) if with_markers else ())
    expected = [dict(frame=row['start_frame'] + offset, label=f'Мітка {n}/{k}')
                for n, (row, length) in enumerate(zip(chapters, lengths, strict=True))
                for k, offset in ((0, length-1), (1, 0), (3, 0))] if with_markers else []
    return plan, chapters, position, expected


def _wav(path, frames, rate, channels=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b'\x01\x00' * frames * channels)


def _receipt(root, rate=8000, lengths=(3, 5, 7), *, with_markers=True):
    plan, chapters, frames, expected = _project(rate, lengths, with_markers=with_markers)
    files = ['master.wav'] + [f'chapter-{n:06d}.wav' for n in range(1, len(chapters)+1)]
    _wav(root / files[0], frames, rate)
    for name, length in zip(files[1:], lengths, strict=True):
        _wav(root / name, length, rate)
    return plan, dict(chapters=chapters, frames=frames, sample_rate=rate,
                      duration_seconds=frames/rate, playback_markers=expected,
                      files=[{'name': name} for name in files])


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('lengths', [(1,), (2, 1), (3, 5, 7), (15, 16, 17),
                                     (63, 64, 65), (101, 2, 1)])
@pytest.mark.parametrize('with_markers', [True, False])
def test_exact_projection_and_receipt(tmp_path, rate, lengths, with_markers):
    plan, receipt = _receipt(tmp_path, rate, lengths, with_markers=with_markers)
    assert markers.playback_markers(plan, receipt['chapters'], receipt['frames'], lambda: False) == receipt['playback_markers']
    assert markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)
    # Projection preserves the typed saved markers, including out-of-range ones.
    assert len(plan.markers) == (len(lengths) * 5 if with_markers else 0)
    assert ProductionPlan.from_dict(plan.to_dict()) == plan


@pytest.mark.parametrize('mutation', ['missing','extra','label','frame','bool-frame','float-frame',
                                      'duplicate','order','dict','null','empty','extra-field'])
def test_reject_marker_mutations(tmp_path, mutation):
    plan, receipt = _receipt(tmp_path)
    rows = receipt['playback_markers']
    if mutation == 'missing': del receipt['playback_markers']
    elif mutation == 'extra': rows.append({'frame': receipt['frames'], 'label': 'Outside'})
    elif mutation == 'label': rows[0]['label'] = 'Changed'
    elif mutation == 'frame': rows[0]['frame'] += 1
    elif mutation == 'bool-frame': rows[1]['frame'] = False
    elif mutation == 'float-frame': rows[1]['frame'] = 0.0
    elif mutation == 'duplicate': rows.append(deepcopy(rows[0]))
    elif mutation == 'order': rows.reverse()
    elif mutation == 'dict': receipt['playback_markers'] = {'frame': 0}
    elif mutation == 'null': receipt['playback_markers'] = None
    elif mutation == 'empty': receipt['playback_markers'] = []
    else: rows[0]['id'] = 'forged'
    assert not markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('mutation', ['missing','extra','reverse','id','title','rate','rate-float',
                                      'gap','overlap','zero','negative','bool-start','float-end',
                                      'total','total-bool','total-float','sample-rate','duration'])
@pytest.mark.parametrize('with_markers', [True, False])
def test_reject_chapter_mutations(tmp_path, mutation, with_markers):
    plan, receipt = _receipt(tmp_path, with_markers=with_markers)
    chapters = receipt['chapters']
    if mutation == 'missing': chapters.pop()
    elif mutation == 'extra': chapters.append(deepcopy(chapters[0]))
    elif mutation == 'reverse': chapters.reverse()
    elif mutation == 'id': chapters[0]['id'] = 'bad'
    elif mutation == 'title': chapters[0]['title'] = 'Changed'
    elif mutation == 'rate': chapters[0]['sample_rate'] *= 2
    elif mutation == 'rate-float': chapters[0]['sample_rate'] = float(plan.sample_rate)
    elif mutation == 'gap': chapters[1]['start_frame'] += 1
    elif mutation == 'overlap': chapters[1]['start_frame'] -= 1
    elif mutation == 'zero': chapters[0]['end_frame'] = 0
    elif mutation == 'negative': chapters[0]['start_frame'] = -1
    elif mutation == 'bool-start': chapters[0]['start_frame'] = False
    elif mutation == 'float-end': chapters[0]['end_frame'] = 3.0
    elif mutation == 'total': receipt['frames'] += 1
    elif mutation == 'total-bool': receipt['frames'] = True
    elif mutation == 'total-float': receipt['frames'] = float(receipt['frames'])
    elif mutation == 'sample-rate': receipt['sample_rate'] *= 2
    else: receipt['duration_seconds'] += 1
    assert not markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('target', ['master.wav', 'chapter-000001.wav', 'chapter-000002.wav'])
@pytest.mark.parametrize('mutation', ['frames','rate','mono','truncated','missing-file','missing-record'])
@pytest.mark.parametrize('with_markers', [True, False])
def test_reject_actual_pcm_mismatch(tmp_path, rate, target, mutation, with_markers):
    plan, receipt = _receipt(tmp_path, rate, with_markers=with_markers)
    path = tmp_path / target
    info = markers.audio.wav_info(path)
    if mutation == 'frames': _wav(path, info.frames+1, rate)
    elif mutation == 'rate': _wav(path, info.frames, 16000 if rate == 8000 else 8000)
    elif mutation == 'mono': _wav(path, info.frames, rate, channels=1)
    elif mutation == 'truncated': path.write_bytes(path.read_bytes()[:-1])
    elif mutation == 'missing-file': path.unlink()
    else: receipt['files'] = [r for r in receipt['files'] if r['name'] != target]
    assert not markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('with_markers', [True, False])
def test_compensating_chapter_error(tmp_path, rate, with_markers):
    plan, receipt = _receipt(tmp_path, rate, with_markers=with_markers)
    # Fabricate a self-consistent receipt with unchanged total duration and
    # recomputed markers. Physical chapter PCM still disagrees.
    chapters = receipt['chapters']
    chapters[0]['end_frame'] += 1
    chapters[1]['start_frame'] += 1
    receipt['playback_markers'] = markers.playback_markers(plan, chapters, receipt['frames'], lambda: False)
    assert not markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('value', [None, {}, False, 0, '', [{'frame': 0, 'label': 'Unexpected'}]])
def test_unmarked_plan_rejects_fabricated_markers(tmp_path, value):
    plan, *_ = _project(with_markers=False)
    assert not markers.retained_markers_match(tmp_path, plan, {'playback_markers': value}, lambda: False)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('fault', ['valid', 'short', 'long', 'mono', 'wrong-rate', 'missing', 'unlisted', 'truncated'])
def test_unmarked_legacy_still_binds_pcm(tmp_path, rate, fault):
    plan, receipt = _receipt(tmp_path, rate, with_markers=False)
    del receipt['chapters']
    path = tmp_path / 'chapter-000002.wav'
    if fault == 'short': _wav(path, 4, rate)
    elif fault == 'long': _wav(path, 6, rate)
    elif fault == 'mono': _wav(path, 5, rate, channels=1)
    elif fault == 'wrong-rate': _wav(path, 5, 16000 if rate == 8000 else 8000)
    elif fault == 'missing': path.unlink()
    elif fault == 'unlisted': receipt['files'] = [row for row in receipt['files'] if row['name'] != path.name]
    elif fault == 'truncated': path.write_bytes(path.read_bytes()[:-1])
    assert markers.retained_markers_match(tmp_path, plan, receipt, lambda: False) == (fault == 'valid')


def test_unmarked_legacy_missing_geometry_is_not_a_completion(tmp_path):
    plan, *_ = _project(with_markers=False)
    assert not markers.retained_markers_match(tmp_path, plan, {}, lambda: False)
    assert not markers.retained_markers_match(tmp_path, plan, {'playback_markers': []}, lambda: False)


def test_marked_plan_with_no_playable_markers(tmp_path):
    plan, receipt = _receipt(tmp_path)
    plan = replace(plan, markers=(Marker('late', plan.scenes[0].id, 1, 'Outside'),))
    receipt['playback_markers'] = []
    assert markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)
    del receipt['playback_markers']
    assert not markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('stop_at', range(1, 35))
def test_cancel_each_retained_boundary(tmp_path, stop_at):
    plan, receipt = _receipt(tmp_path)
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(RenderCancelled):
        markers.retained_markers_match(tmp_path, plan, receipt, stop)
    assert calls == stop_at


def test_native_read_interruption_propagates(tmp_path, monkeypatch):
    plan, receipt = _receipt(tmp_path)
    def interrupted(path):
        raise InterruptedError('Stop')
    monkeypatch.setattr(markers.audio, 'wav_info', interrupted)
    with pytest.raises(InterruptedError):
        markers.retained_markers_match(tmp_path, plan, receipt, lambda: False)


@pytest.mark.parametrize('mutation', ['null', 'dict', 'empty', 'valid'])
def test_unmarked_declared_chapters_without_marker_field(tmp_path, mutation):
    plan, receipt = _receipt(tmp_path, with_markers=False)
    del receipt['playback_markers']
    if mutation != 'valid':
        receipt['chapters'] = {'null': None, 'dict': {}, 'empty': []}[mutation]
    assert markers.retained_markers_match(tmp_path, plan, receipt, lambda: False) == (mutation == 'valid')


@pytest.mark.parametrize('stop_at', range(2, 20))
def test_cancel_each_unmarked_chapter_boundary(tmp_path, stop_at):
    plan, receipt = _receipt(tmp_path, with_markers=False)
    del receipt['playback_markers']
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= stop_at

    with pytest.raises(RenderCancelled):
        markers.retained_markers_match(tmp_path, plan, receipt, stop)
    assert calls == stop_at

"""Exercise the complete receipt boundary, not just independent geometry helpers."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line, Marker, ProductionPlan, Role, Scene, SAMPLE_RATES

LENGTHS = ((1,), (2, 1), (3, 5, 7), tuple(range(1, 25)))


def _wav(path, frames, rate, channels=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * frames * channels)


def _record(path):
    raw = path.read_bytes()
    return {'name': path.name, 'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def _save(directory, receipt, *, rehash=False):
    if rehash:
        receipt['files'] = [_record(directory / item['name']) for item in receipt['files']]
    (directory / 'complete.json').write_text(json.dumps(receipt, ensure_ascii=False), encoding='utf-8')


def _fixture(directory, rate, lengths=(3, 5, 7), *, marked=True, stems=True):
    scenes, chapters, markers, projected = [], [], [], []
    position = 0
    for n, length in enumerate(lengths, 1):
        scene = Scene(f'scene-{n}', f'Глава {n}', (Line(f'line-{n}', 'A', 'Привіт.'),))
        scenes.append(scene)
        chapters.append(dict(id=scene.id, title=scene.title, sample_rate=rate,
                             start_frame=position, end_frame=position+length))
        for k, offset in enumerate((length-1, 0, length, 0, length+1)):
            label = f'Мітка {n}/{k}'
            markers.append(Marker(f'm-{n}-{k}', scene.id, offset/rate, label))
            if offset < length:
                projected.append({'frame': position+offset, 'label': label})
        _wav(directory / f'chapter-{n:06d}.wav', length, rate)
        position += length
    plan = ProductionPlan('Контроль', 'A: Привіт.', (Role('A'),), tuple(scenes),
                          sample_rate=rate, export_stems=stems,
                          schema_version=4 if marked else 3,
                          audio_schema_version=3 if marked else None,
                          markers=tuple(markers) if marked else ())
    _wav(directory / 'master.wav', position, rate)
    stem_names = ['stem-001.wav', 'stem-002.wav'] if stems else []
    for name in stem_names:
        _wav(directory / name, position, rate)
    for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta'):
        (directory / name).write_text('Synthetic production metadata\n', encoding='utf-8')
    receipt = dict(schema_version=1, status='complete', run_key='fixture-run',
                   output_name='master.wav', sample_rate=rate, frames=position,
                   duration_seconds=position/rate, chapters=chapters,
                   stem_names=stem_names, files=[_record(p) for p in sorted(directory.iterdir())])
    if marked:
        receipt['playback_markers'] = projected
    _save(directory, receipt)
    return plan, receipt


def _verify(directory, plan, cancelled=lambda: False):
    return production._verified_output(directory, 'fixture-run', cancelled, plan=plan)


def _inventory(directory):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('lengths', LENGTHS)
@pytest.mark.parametrize('marked', (False, True))
@pytest.mark.parametrize('stems', (False, True))
def test_complete_valid_receipt_reopens_without_mutation(tmp_path, rate, lengths, marked, stems):
    plan, receipt = _fixture(tmp_path, rate, lengths, marked=marked, stems=stems)
    before = _inventory(tmp_path)
    assert _verify(tmp_path, plan) == receipt
    assert _verify(tmp_path, ProductionPlan.from_dict(plan.to_dict())) == receipt
    assert _inventory(tmp_path) == before


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('marked', (False, True))
@pytest.mark.parametrize('name', ('master.wav', 'stem-001.wav', 'stem-002.wav'))
@pytest.mark.parametrize('mutation', ('frames', 'rate', 'mono', 'truncated'))
def test_rehashed_wrong_master_or_stem_is_rejected(tmp_path, rate, marked, name, mutation):
    plan, receipt = _fixture(tmp_path, rate, marked=marked)
    target = tmp_path / name
    frames = receipt['frames']
    if mutation == 'frames':
        _wav(target, frames+1, rate)
    elif mutation == 'rate':
        _wav(target, frames, 16000 if rate == 8000 else 8000)
    elif mutation == 'mono':
        _wav(target, frames, rate, channels=1)
    else:
        target.write_bytes(target.read_bytes()[:-1])
    _save(tmp_path, receipt, rehash=True)
    assert _verify(tmp_path, plan) is None


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('mutation', ('missing', 'extra', 'label', 'position', 'bool', 'float',
                                      'duplicate', 'order', 'missing-chapter', 'wrong-title',
                                      'gap', 'compensating', 'wrong-chapter-rate', 'wrong-chapter-channels'))
def test_retained_markers_and_measured_chapters_bind_receipt(tmp_path, rate, mutation):
    plan, receipt = _fixture(tmp_path, rate)
    markers = receipt['playback_markers']
    chapters = receipt['chapters']
    if mutation == 'missing': del receipt['playback_markers']
    elif mutation == 'extra': markers.append({'frame': receipt['frames'], 'label': 'Outside'})
    elif mutation == 'label': markers[0]['label'] = 'Forged'
    elif mutation == 'position': markers[0]['frame'] += 1
    elif mutation == 'bool': markers[1]['frame'] = False
    elif mutation == 'float': markers[1]['frame'] = 0.0
    elif mutation == 'duplicate': markers.append(deepcopy(markers[0]))
    elif mutation == 'order': markers.reverse()
    elif mutation == 'missing-chapter': chapters.pop()
    elif mutation == 'wrong-title': chapters[0]['title'] = 'Forged'
    elif mutation == 'gap': chapters[1]['start_frame'] += 1
    elif mutation == 'compensating':
        chapters[0]['end_frame'] += 1
        chapters[1]['start_frame'] += 1
        # Reconstruct a completely self-consistent forged marker projection,
        # independently of the production function. Only PCM can refute it.
        lookup = {row['id']: row for row in chapters}
        receipt['playback_markers'] = []
        for marker in plan.markers:
            row = lookup[marker.scene_id]
            frame = row['start_frame'] + round(marker.position * rate)
            if frame < row['end_frame']:
                receipt['playback_markers'].append({'frame': frame, 'label': marker.label})
    elif mutation == 'wrong-chapter-rate':
        _wav(tmp_path/'chapter-000001.wav', 3, 16000 if rate == 8000 else 8000)
    else:
        _wav(tmp_path/'chapter-000001.wav', 3, rate, channels=1)
    _save(tmp_path, receipt, rehash=True)
    assert _verify(tmp_path, plan) is None


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('value', (None, {}, False, [{'frame': 0, 'label': 'Forged'}]))
def test_unmarked_receipt_rejects_marker_injection(tmp_path, rate, value):
    plan, receipt = _fixture(tmp_path, rate, marked=False)
    receipt['playback_markers'] = value
    _save(tmp_path, receipt)
    assert _verify(tmp_path, plan) is None


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('target', ('complete.json','timeline.json','subtitles.srt','master.wav','chapter-000001.wav'))
@pytest.mark.parametrize('mode', ('overwrite','replace'))
def test_geometry_read_cannot_hide_mutation_after_hash(tmp_path, monkeypatch, rate, target, mode):
    plan, _ = _fixture(tmp_path, rate)
    original = production.audio.wav_info
    changed = False
    def read_then_mutate(path, **kwargs):
        nonlocal changed
        measured = original(path, **kwargs)
        if not changed and path.name == 'chapter-000002.wav':
            victim = tmp_path / target
            stat = victim.stat()
            raw = victim.read_bytes()
            payload = raw[:-1]+bytes([raw[-1]^1])
            if mode == 'replace':
                replacement = tmp_path/'replacement.tmp'
                replacement.write_bytes(payload)
                os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                os.replace(replacement, victim)
            else:
                victim.write_bytes(payload)
                os.utime(victim, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            assert victim.stat().st_size == stat.st_size
            assert victim.stat().st_mtime_ns == stat.st_mtime_ns
            changed = True
        return measured
    monkeypatch.setattr(production.audio, 'wav_info', read_then_mutate)
    try:
        result = _verify(tmp_path, plan)
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed and result is None


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('boundary', (1, 3, 8))
def test_stop_during_final_snapshot_recheck(tmp_path, monkeypatch, rate, boundary):
    plan, _ = _fixture(tmp_path, rate)
    original = production.verified_reader
    count = 0
    stopped = False
    @contextmanager
    def counted(path, **kwargs):
        nonlocal count, stopped
        with original(path, **kwargs) as stream:
            yield stream
        if kwargs.get('expected_identity') is not None:
            count += 1
            if count == boundary:
                stopped = True
    monkeypatch.setattr(production, 'verified_reader', counted)
    before = _inventory(tmp_path)
    with pytest.raises(RenderCancelled):
        _verify(tmp_path, plan, lambda: stopped)
    assert stopped and count == boundary
    assert _inventory(tmp_path) == before


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('boundary', ('hash', 'master', 'chapter'))
def test_interruption_is_not_classified_as_corruption(tmp_path, monkeypatch, rate, boundary):
    plan, _ = _fixture(tmp_path, rate)
    before = _inventory(tmp_path)
    if boundary == 'hash':
        def stop(*args, **kwargs):
            raise InterruptedError('Stop')
        monkeypatch.setattr(production, 'sha256_file', stop)
    else:
        original = production.audio.wav_info
        def stop(path, **kwargs):
            if path.name == ('master.wav' if boundary == 'master' else 'chapter-000001.wav'):
                raise InterruptedError('Stop')
            return original(path, **kwargs)
        monkeypatch.setattr(production.audio, 'wav_info', stop)
    with pytest.raises(InterruptedError, match='Stop'):
        _verify(tmp_path, plan)
    assert _inventory(tmp_path) == before


def test_already_cancelled_before_receipt_exists(tmp_path):
    plan, _ = _fixture(tmp_path, 8000)
    (tmp_path/'complete.json').unlink()
    with pytest.raises(RenderCancelled):
        _verify(tmp_path, plan, lambda: True)

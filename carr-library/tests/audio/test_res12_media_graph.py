"""Typed media component roundtrip with exact receipts and retained PCM."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import wave

import pytest

from carr_library.audio import media_backup as backup
from carr_library.audio import media_conversion as conversion
from carr_library.audio.media_types import (
    AudioStream, ConversionAllowance, ConversionPreset, digest, output_name,
)
from carr_library.backup_files import publish_tree

JOB = 'a' * 32
RUN = 'b' * 32
STAMP = '2026-01-01T00:00:00+00:00'


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def write_pcm(path, number, *, frames=80):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(number.to_bytes(2, 'little', signed=True) * frames)
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}


def fixture(root, *, committed=2, acknowledged=1, status='running'):
    root.mkdir()
    directory = root / backup.DIRECTORY
    job = directory / JOB
    preset = ConversionPreset(sample_rate=8000, channels=1, title='Синтетичний тест').to_dict()
    definition = dict(schema='carr-media-conversion/1', id=JOB, title='Три джерела',
        created=STAMP, processor={'ffmpeg_sha256': '1'*64, 'ffprobe_sha256': '2'*64},
        allowance=ConversionAllowance(disk_bytes=1024**2).to_dict(), inputs=[])
    for index in range(1, 4):
        retained = f'inputs/{index:06d}.media'
        info = write_pcm(job / retained, index)
        definition['inputs'].append(dict(index=index, name='Одна назва.wav',
            origin=str(root / 'absent-originals' / str(index) / 'Одна назва.wav'),
            retained=retained, **info, container='wav', has_video=False,
            streams=[AudioStream(0, 'pcm_s16le', 8000, 1, .01, pcm_bits=16).to_dict()],
            stream_index=0, preset=preset))
    write_json(job / 'definition.json', definition)
    state = dict(schema='carr-media-job/1', id=JOB, definition_sha256=digest(definition),
        status=status, completed=acknowledged, total=3, updated=STAMP, run_id=RUN, message='Тест')
    write_json(job / 'job.json', state)
    write_json(job / 'control.json', dict(schema='carr-media-control/1', id=JOB, run_id=RUN, action='pause'))
    write_json(directory / 'presets.json', dict(schema='carr-media-presets/1', presets={'Українська':preset}))
    for row in definition['inputs'][:committed]:
        output = output_name(row)
        result = job / 'results' / f"{row['index']:06d}"
        info = write_pcm(result / output, -row['index'])
        write_json(result / 'receipt.json', dict(schema='carr-media-output/1', job=JOB,
            definition_sha256=digest(definition), index=row['index'],
            source={key: row[key] for key in ('name', 'bytes', 'sha256')}, stream_index=0,
            preset=preset, processor=definition['processor'], output=dict(path=output, **info,
                codec='pcm_s16le', sample_rate=8000, channels=1, pcm_bits=16, decoded_frames=80)))
    (job / '.work-abcdefgh').mkdir()
    (job / '.work-abcdefgh' / 'partial.wav').write_bytes(b'incomplete')
    return job, definition


def copy_component(source, stage):
    stage.mkdir()
    with backup.snapshot_guard(source):
        backup.validate_state_tree(None, source)
        inventory = backup.state_paths(source)
        for path in inventory:
            target = stage / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return {path.relative_to(source).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in inventory}


@pytest.mark.parametrize('committed,acknowledged,status', [(0,0,'prepared'),(2,1,'running'),(3,3,'complete')])
def test_media_component_restored_in_separate_tree(tmp_path, committed, acknowledged, status):
    source = tmp_path / 'джерело'
    job, definition = fixture(source, committed=committed, acknowledged=acknowledged, status=status)
    stage, restored = tmp_path / 'private-stage', tmp_path / 'відновлено'
    original = copy_component(source, stage)
    publish_tree(stage, restored)
    backup.validate_state_tree(None, restored)
    assert {path.relative_to(restored).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in backup.state_paths(restored)} == original
    assert {path.relative_to(source).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in backup.state_paths(source)} == original
    restored_job = restored / backup.DIRECTORY / JOB
    assert not (restored_job / '.work-abcdefgh').exists()
    assert not (source / 'absent-originals').exists()
    assert conversion.read_definition(restored_job) == definition
    results = conversion.verified_results(restored_job, definition)
    assert [r['index'] for r in results] == list(range(1, committed + 1))
    assert len({r['output']['path'] for r in results}) == committed
    for receipt in results:
        audio = restored_job / 'results' / f"{receipt['index']:06d}" / receipt['output']['path']
        with wave.open(str(audio), 'rb') as wav:
            assert wav.getnframes() == receipt['output']['decoded_frames']
    assert json.loads((restored_job / 'job.json').read_text(encoding='utf-8'))['completed'] == acknowledged
    assert json.loads((restored_job / 'control.json').read_text(encoding='utf-8'))['run_id'] == RUN


@pytest.mark.parametrize('damage,match', [
    ('source-hash', 'checksum'), ('result-hash', 'checksum'), ('gap', 'gap'),
    ('missing-receipt', 'missing'), ('wrong-definition', 'immutable preparation'),
    ('wrong-control', 'control'), ('unacknowledged-loss', 'missing acknowledged'),
    ('unknown-file', 'unsupported or oversized'),
])
def test_media_graph_rejects_tampered_component(tmp_path, damage, match):
    source = tmp_path / 'source'
    job, definition = fixture(source)
    result = job / 'results' / '000001'
    if damage in ('source-hash', 'result-hash'):
        path = (job / 'inputs' / '000001.media' if damage == 'source-hash'
                else result / output_name(definition['inputs'][0]))
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    elif damage == 'gap':
        shutil.rmtree(result)
    elif damage == 'missing-receipt':
        (result / 'receipt.json').unlink()
    elif damage == 'wrong-definition':
        definition['title'] = 'Changed'
        write_json(job / 'definition.json', definition)
    elif damage == 'wrong-control':
        write_json(job / 'control.json', dict(schema='carr-media-control/1', id='c'*32, run_id=RUN, action='pause'))
    elif damage == 'unacknowledged-loss':
        shutil.rmtree(job / 'results')
    else:
        (job / 'foreign.txt').write_bytes(b'foreign')
    with pytest.raises(ValueError, match=match):
        backup.validate_state_tree(None, source)

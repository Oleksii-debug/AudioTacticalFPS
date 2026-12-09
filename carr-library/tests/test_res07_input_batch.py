"""Large, valid synthetic PCM inventory; no model or inference is used."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import wave

import pytest
from carr_library import transcription_service as service, transcription_state as state
from carr_library.transcription_receipt import DEFAULT_SETTINGS


def _wav(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', value) * 160)


@pytest.fixture
def batch(tmp_path):
    roots = [tmp_path / 'джерела', tmp_path / 'Study']
    for i in range(1000):
        _wav(roots[i // 500] / f'група-{i % 5}' / f'clip-{i:04d}.wav', i)
    return roots


def test_maximum_pcm_inventory_and_one_extra(batch):
    rows = service.selected_inputs(batch)
    assert len(rows) == state.MAX_INPUTS == 1000
    assert len({str(row[0]) for row in rows}) == 1000
    assert {root: sum(row[1] == root for row in rows) for root in batch} == dict.fromkeys(batch, 500)
    assert sum(row[3] for row in rows) == 364000
    for path, _, _, _, _ in rows:
        with wave.open(str(path), 'rb') as stream:
            assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 16000, 160)
    _wav(batch[1] / 'extra.wav', 1000)
    with pytest.raises(ValueError, match='budget'):
        service.selected_inputs(batch)


def test_relocated_pcm_inventory_rejects_same_size_change_and_recovers(batch, tmp_path):
    rows = service.selected_inputs(batch)
    identity = 'd' * 32
    job = tmp_path / 'first-library' / identity
    inputs, origins, roots = [], [], {}
    for path, root, relative, size, _ in rows:
        owned_root = roots.setdefault(str(root), 'inputs/root-' + str(len(roots)))
        owned = owned_root + '/' + relative
        destination = job / owned
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Fixture creation only. Production preparation/publishing has separate tests.
        shutil.copyfile(path, destination)
        checksum = sha256(path.read_bytes()).hexdigest()
        inputs.append(dict(path=owned, root=owned_root, relative=relative, bytes=size, sha256=checksum))
        origins.append(dict(path=str(path), root=str(root), relative=relative, bytes=size, sha256=checksum))
    value = dict(schema=state.SCHEMA, id=identity, title='Синтетичний PCM',
                 created='2026-11-30T00:00:00+00:00', settings=dict(DEFAULT_SETTINGS),
                 runtime_manifest_sha256='b'*64, model_sha256='c'*64,
                 inputs=inputs, source_provenance=origins)
    (job / 'job.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    assert state.read_definition(job) == value
    assert all(sha256(Path(row['path']).read_bytes()).hexdigest() == row['sha256'] for row in origins)
    for root in batch:
        root.rename(root.with_name(root.name + '-offline'))
    moved = tmp_path / 'друга-бібліотека' / identity
    moved.parent.mkdir()
    job.rename(moved)
    assert not Path(origins[0]['path']).exists()
    assert state.read_definition(moved) == value
    target = moved / inputs[500]['path']
    original = target.read_bytes()
    target.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match='content check'):
        state.read_definition(moved)
    target.write_bytes(original)
    assert state.read_definition(moved) == value
    assert len(list((moved / 'inputs').rglob('*.wav'))) == 1000

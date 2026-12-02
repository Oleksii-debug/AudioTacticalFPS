"""Check retained input accounting and cancellation using real local files."""
import hashlib
import json
from pathlib import Path

import pytest
from carr_library.audio import media_conversion as store


def record(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'X' * size)
    return dict(bytes=size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def fixture(tmp_path, count=3):
    job = tmp_path / ('a' * 32)
    job.mkdir()
    inputs = []
    for index in range(1, count + 1):
        retained = f'inputs/{index:06d}.media'
        row = dict(index=index, name=f'Україна {index}.wav', retained=retained,
                   preset=dict(format='wav', sample_rate=48000, channels=1,
                               pcm_bits=16, bitrate_kbps=192, title='', artist='', album=''),
                   stream_index=0, **record(job / retained, 300000))
        inputs.append(row)
    definition = dict(id=job.name, inputs=inputs, allowance=dict(disk_bytes=2 * 1024**2),
                      processor=dict(ffmpeg_sha256='b' * 64, ffprobe_sha256='c' * 64))
    return job, definition


def completed(job, definition, index, size):
    row = definition['inputs'][index - 1]
    directory = job / 'results' / f'{index:06d}'
    path = store.output_name(row)
    output = dict(path=path, codec='pcm_s16le', sample_rate=48000, channels=1, pcm_bits=16,
                  decoded_frames=1, **record(directory / path, size))
    receipt = dict(schema='carr-media-output/1', job=job.name,
                   definition_sha256=store.digest(definition), index=index,
                   source={key: row[key] for key in ('name', 'bytes', 'sha256')},
                   stream_index=0, preset=row['preset'], processor=definition['processor'], output=output)
    (directory / 'receipt.json').write_text(json.dumps(receipt), encoding='utf-8')
    return receipt


@pytest.mark.parametrize('verify_inputs', [True, False])
@pytest.mark.parametrize('delta', [-1, 0, 1, 100000])
def test_pending_inputs_count_towards_disk_budget(tmp_path, verify_inputs, delta):
    job, definition = fixture(tmp_path)
    free = definition['allowance']['disk_bytes'] - store.metadata_reserve(definition) - sum(
        row['bytes'] for row in definition['inputs'])
    receipt = completed(job, definition, 1, free + delta)
    if delta < 0:
        assert store.verified_results(job, definition, verify_inputs=verify_inputs) == (receipt,)
    else:
        with pytest.raises(ValueError, match='disk allowance'):
            store.verified_results(job, definition, verify_inputs=verify_inputs)


@pytest.mark.parametrize('verify_inputs', [True, False])
@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_multiple_completed_items_share_budget(tmp_path, verify_inputs, delta):
    job, definition = fixture(tmp_path, 4)
    free = definition['allowance']['disk_bytes'] - store.metadata_reserve(definition) - sum(
        row['bytes'] for row in definition['inputs'])
    first = completed(job, definition, 1, 100000)
    second = completed(job, definition, 2, free - 100000 + delta)
    if delta < 0:
        assert store.verified_results(job, definition, verify_inputs=verify_inputs) == (first, second)
    else:
        with pytest.raises(ValueError, match='disk allowance'):
            store.verified_results(job, definition, verify_inputs=verify_inputs)


def test_cancelled_before_any_file_access(tmp_path, monkeypatch):
    job, definition = fixture(tmp_path)
    def unexpected(*args, **kwargs):
        pytest.fail('A cancelled operation accessed the job path.')
    monkeypatch.setattr(store, 'local_path', unexpected)
    with pytest.raises(InterruptedError):
        store.verified_results(job, definition, cancelled=lambda: True)


def test_cancel_after_final_receipt_hash(tmp_path, monkeypatch):
    job, definition = fixture(tmp_path, 1)
    completed(job, definition, 1, 10000)
    stopped = False
    original = store._hash
    def wrapped(path, expected, cancelled):
        nonlocal stopped
        result = original(path, expected, cancelled)
        if 'results' in path.parts:
            stopped = True
        return result
    monkeypatch.setattr(store, '_hash', wrapped)
    with pytest.raises(InterruptedError):
        store.verified_results(job, definition, cancelled=lambda: stopped)
    assert len(store.verified_results(job, definition)) == 1


def test_cancel_during_result_file_listing(tmp_path, monkeypatch):
    job, definition = fixture(tmp_path, 1)
    completed(job, definition, 1, 10000)
    stopped = False
    original = store.regular
    def wrapped(path, *args, **kwargs):
        nonlocal stopped
        result = original(path, *args, **kwargs)
        if Path(path).name == 'receipt.json':
            stopped = True
        return result
    monkeypatch.setattr(store, 'regular', wrapped)
    def no_read(*args, **kwargs):
        pytest.fail('Receipt was read after cancellation.')
    monkeypatch.setattr(store, 'read_json', no_read)
    with pytest.raises(InterruptedError):
        store.verified_results(job, definition, cancelled=lambda: stopped)


def test_gap_is_still_refused(tmp_path):
    job, definition = fixture(tmp_path)
    completed(job, definition, 2, 10000)
    with pytest.raises(ValueError, match='gap'):
        store.verified_results(job, definition)


def test_changed_output_is_still_refused(tmp_path):
    job, definition = fixture(tmp_path)
    receipt = completed(job, definition, 1, 10000)
    (job / 'results/000001' / receipt['output']['path']).write_bytes(b'Y' * 10000)
    with pytest.raises(ValueError, match='checksum'):
        store.verified_results(job, definition)

"""A completed production receipt must not acknowledge stale artifact snapshots."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled

RATES = (8000, 44100, 96000)
ARTIFACTS = ('master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta',
             'chapter-000001.wav', 'stem-001.wav', 'stem-002.wav')
TARGETS = ('complete.json', *ARTIFACTS[:-1])


def make_output(directory, rate, chapters=1):
    script = f'[output format=wav sample_rate={rate} stems=true]\n'
    script += '\n'.join(f'# Chapter {i}\nAlice: One.\nBob: Two.'
                        for i in range(1, chapters + 1))
    plan = production.parse_script(script)
    assert len(plan.scenes) == chapters
    names = [*ARTIFACTS[:-2], *(f'chapter-{i:06d}.wav' for i in range(2, chapters+1)),
             *ARTIFACTS[-2:]]
    # Legacy receipts still require the chapter PCM to cover the master.
    chapter_frames = 17
    total_frames = chapter_frames * chapters
    records = []
    for name in names:
        path = directory / name
        if path.suffix == '.wav':
            with wave.open(str(path), 'wb') as stream:
                frames = chapter_frames if name.startswith('chapter-') else total_frames
                stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
                stream.writeframes(b'\x11\x00\x22\x00' * frames)
        else:
            path.write_bytes(b'synthetic production metadata\n')
        data = path.read_bytes()
        records.append(dict(name=name, size=len(data), sha256=sha256(data).hexdigest()))
    receipt = dict(schema_version=1, run_key='test-run', status='complete', output_name='master.wav',
                   sample_rate=rate, frames=total_frames, duration_seconds=total_frames/rate,
                   stem_names=list(ARTIFACTS[-2:]), files=records)
    (directory/'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    return plan, receipt


def change(path, mode):
    initial = path.stat()
    data = path.read_bytes()
    changed = data[:-1] + bytes([data[-1] ^ 1])
    if mode == 'replace':
        temp = path.with_name('replacement.tmp')
        temp.write_bytes(changed)
        os.utime(temp, ns=(initial.st_atime_ns, initial.st_mtime_ns))
        os.replace(temp, path)
    else:
        path.write_bytes(changed)
        os.utime(path, ns=(initial.st_atime_ns, initial.st_mtime_ns))
    assert path.stat().st_size == initial.st_size
    assert path.stat().st_mtime_ns == initial.st_mtime_ns


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('mode', ['replace', 'overwrite'])
def test_earlier_output_changed_during_later_hash(tmp_path, monkeypatch, rate, target, mode):
    plan, _ = make_output(tmp_path, rate)
    original = production.sha256_file
    changed = []
    def hash_then_change(path, **kwargs):
        if path.name == ARTIFACTS[-1]:
            change(tmp_path/target, mode)
            changed.append(target)
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', hash_then_change)
    try:
        result = production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan)
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed == [target]
    assert result is None, 'A stale completion receipt was accepted'


@pytest.mark.parametrize('rate', RATES)
def test_cancel_after_final_hash(tmp_path, monkeypatch, rate):
    plan, _ = make_output(tmp_path, rate)
    original = production.sha256_file
    stopped = False
    def hash_then_cancel(path, **kwargs):
        nonlocal stopped
        checksum = original(path, **kwargs)
        if path.name == ARTIFACTS[-1]:
            stopped = True
        return checksum
    monkeypatch.setattr(production, 'sha256_file', hash_then_cancel)
    with pytest.raises(RenderCancelled):
        production._verified_output(tmp_path, 'test-run', lambda: stopped, plan=plan)
    assert stopped


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('target', ARTIFACTS)
def test_corrupt_output_remains_rejected(tmp_path, rate, target):
    plan, _ = make_output(tmp_path, rate)
    change(tmp_path/target, 'overwrite')
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) is None


@pytest.mark.parametrize('rate', RATES)
def test_unchanged_output_remains_reusable(tmp_path, rate):
    plan, receipt = make_output(tmp_path, rate)
    before = {p.name: sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) == receipt
    assert {p.name: sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()} == before


def test_large_chapter_inventory_does_not_keep_one_reader_per_chapter(tmp_path, monkeypatch):
    plan, receipt = make_output(tmp_path, 48000, chapters=257)
    original = production.verified_reader
    active = maximum = count = 0
    @contextmanager
    def counted(*args, **kwargs):
        nonlocal active, maximum, count
        active += 1
        count += 1
        maximum = max(maximum, active)
        try:
            with original(*args, **kwargs) as stream:
                yield stream
        finally:
            active -= 1
    monkeypatch.setattr(production, 'verified_reader', counted)
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) == receipt
    assert active == 0
    assert maximum == 1
    assert count == 2*(len(receipt['files'])+1)


# Receive the cancellation boundaries from donor #830 through the current
# typed-plan verifier and the existing valid PCM receipt fixture.
@pytest.mark.parametrize('present', [False, True])
def test_pre_cancelled_receipt_is_not_inspected(tmp_path, monkeypatch, present):
    plan, _ = make_output(tmp_path, 48000)
    if not present:
        (tmp_path / 'complete.json').unlink()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setattr(production, '_inspect_verified_output',
                        lambda *a, **k: pytest.fail('Cancelled receipt was inspected'))
    with pytest.raises(RenderCancelled):
        production._verified_output(tmp_path, 'test-run', lambda: True, plan=plan)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize('mode', ['valid', 'wrong-key', 'read-error', 'native-interrupt'])
def test_stop_during_receipt_read_is_not_corruption(tmp_path, monkeypatch, mode):
    plan, _ = make_output(tmp_path, 48000)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    original = production._read_json
    stopped = False

    def read(path, *args, **kwargs):
        nonlocal stopped
        result = original(path, *args, **kwargs)
        assert path.name == 'complete.json'
        stopped = True
        if mode == 'read-error':
            raise OSError('synthetic receipt read failure')
        if mode == 'native-interrupt':
            raise InterruptedError('synthetic native interruption')
        return {**result, 'run_key': 'wrong'} if mode == 'wrong-key' else result

    monkeypatch.setattr(production, '_read_json', read)
    monkeypatch.setattr(production, 'sha256_file',
                        lambda *a, **k: pytest.fail('Hash started after Stop'))
    expected = InterruptedError if mode == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        production._verified_output(tmp_path, 'test-run', lambda: stopped, plan=plan)
    assert stopped
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize('target', ['master.wav', 'subtitles.srt', 'stem-001.wav'])
@pytest.mark.parametrize('mode', ['valid', 'mismatch', 'read-error', 'native-interrupt'])
def test_stop_during_retained_artifact_hash_is_not_corruption(
        tmp_path, monkeypatch, target, mode):
    plan, _ = make_output(tmp_path, 48000)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    original = production.sha256_file
    stopped = False
    seen = []

    def hash_then_stop(path, **kwargs):
        nonlocal stopped
        assert not stopped, 'Another artifact hash started after Stop'
        seen.append(path.name)
        value = original(path, **kwargs)
        if path.name == target:
            stopped = True
            if mode == 'read-error':
                raise OSError('synthetic artifact read failure')
            if mode == 'native-interrupt':
                raise InterruptedError('synthetic native interruption')
            if mode == 'mismatch':
                return '0' * 64
        return value

    monkeypatch.setattr(production, 'sha256_file', hash_then_stop)
    expected = InterruptedError if mode == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        production._verified_output(tmp_path, 'test-run', lambda: stopped, plan=plan)
    assert stopped and seen[-1] == target
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('chapters', [1, 3, 257])
def test_legacy_fixture_covers_measured_master(tmp_path, rate, chapters):
    plan, receipt = make_output(tmp_path, rate, chapters=chapters)
    with wave.open(str(tmp_path / 'master.wav'), 'rb') as master:
        master_frames = master.getnframes()
    measured = 0
    for index in range(1, chapters + 1):
        with wave.open(str(tmp_path / f'chapter-{index:06d}.wav'), 'rb') as chapter:
            measured += chapter.getnframes()
    assert master_frames == measured == receipt['frames'] == 17 * chapters
    for name in receipt['stem_names']:
        with wave.open(str(tmp_path / name), 'rb') as stem:
            assert stem.getnframes() == master_frames
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) == receipt


@pytest.mark.parametrize('rate', RATES)
def test_legacy_receipt_rejects_rehashed_short_master_and_stems(tmp_path, rate):
    plan, receipt = make_output(tmp_path, rate, chapters=3)
    # Recreate the historical invalid fixture: hashes and the master/stem
    # geometry agree, but three 17-frame chapters cannot fit a 17-frame master.
    for name in ('master.wav', *receipt['stem_names']):
        path = tmp_path / name
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((2, 2, rate, 17, 'NONE', 'not compressed'))
            stream.writeframes(b'\x11\x00\x22\x00' * 17)
        with wave.open(str(path), 'rb') as stream:
            assert stream.getnframes() == 17
        data = path.read_bytes()
        record = next(record for record in receipt['files'] if record['name'] == name)
        record.update(size=len(data), sha256=sha256(data).hexdigest())
    receipt.update(frames=17, duration_seconds=17/rate)
    (tmp_path / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) is None

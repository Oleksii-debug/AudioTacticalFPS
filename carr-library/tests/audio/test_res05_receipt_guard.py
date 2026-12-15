"""Retained music companions must remain accurate and rollback must not delete preexisting aliases."""
import hashlib
import json
import os
from pathlib import Path

import pytest
from carr_library.audio import jobs, music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def output(tmp_path):
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        pytest.skip('Requires installed local FFmpeg.')
    target = tmp_path / 'Музика.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=3,
                   ffmpeg=Path(ffmpeg).resolve())
    result = music.render_music(target, **options)
    target.unlink()
    return target, options, result


def test_valid_receipt_reformat_and_reused_count_preserved(output):
    target, options, result = output
    receipt = result['manifest']
    previous = json.loads(receipt.read_text())
    previous['reused_chunks'] = previous['chunks']
    receipt.write_text(json.dumps(previous, indent=2, ensure_ascii=False))
    old = receipt.read_bytes()
    old_midi = result['midi'].read_bytes()
    resumed = music.render_music(target, **options)
    assert resumed['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert receipt.read_bytes() == old
    assert result['midi'].read_bytes() == old_midi


@pytest.mark.parametrize('field,value', [
    ('schema_version', True), ('schema_version', 1.0), ('channels', True),
    ('frames', 1600.0), ('seed', 3.0), ('tempo', 120), ('chunks', True),
    ('reused_chunks', True), ('reused_chunks', 0.0), ('reused_chunks', -1),
    ('reused_chunks', 2), ('reused_chunks', None),
])
def test_retained_receipt_rejects_wrong_types_and_counts(output, field, value):
    target, options, result = output
    receipt = result['manifest']
    previous = json.loads(receipt.read_text())
    previous[field] = value
    receipt.write_text(json.dumps(previous))
    changed = receipt.read_bytes()
    with pytest.raises(FileExistsError):
        music.render_music(target, **options)
    assert not target.exists() and receipt.read_bytes() == changed


def test_missing_reused_count_rejected(output):
    target, options, result = output
    receipt = result['manifest']
    previous = json.loads(receipt.read_text())
    del previous['reused_chunks']
    receipt.write_text(json.dumps(previous))
    with pytest.raises(FileExistsError):
        music.render_music(target, **options)
    assert not target.exists()


def test_cancelled_receipt_read_is_not_reported_as_collision(output, monkeypatch):
    target, options, result = output
    original = music.read_json
    def read(path, **kw):
        if Path(path) == result['manifest']:
            raise InterruptedError('Injected receipt read cancellation')
        return original(path, **kw)
    monkeypatch.setattr(music, 'read_json', read)
    with pytest.raises(InterruptedError, match='receipt read cancellation'):
        music.render_music(target, **options)
    assert not target.exists()


@pytest.mark.parametrize('companion', ['midi', 'manifest'])
def test_retained_companion_changed_after_receipt_read(output, monkeypatch, companion):
    target, options, result = output
    original = music.read_json
    path = result[companion]
    called = False
    def read(p, **kw):
        nonlocal called
        value = original(p, **kw)
        if Path(p) == result['manifest'] and not called:
            called = True
            if companion == 'midi':
                raw = path.read_bytes()
                path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            else:
                value2 = dict(value, seed=99)
                path.write_text(json.dumps(value2))
        return value
    monkeypatch.setattr(music, 'read_json', read)
    with pytest.raises(FileExistsError):
        music.render_music(target, **options)
    assert called and not target.exists()


def test_midi_hash_observes_cancellation_before_receipt_read(output, monkeypatch):
    target, options, result = output
    original = music.digest_file
    read = music.read_json
    stopped = False
    reads = []
    def digest(p, **kw):
        nonlocal stopped
        if Path(p) == result['midi']:
            stopped = True
        return original(p, **kw)
    def observe(p, **kw):
        if Path(p) == result['manifest']:
            reads.append(p)
        return read(p, **kw)
    monkeypatch.setattr(music, 'digest_file', digest)
    monkeypatch.setattr(music, 'read_json', observe)
    with pytest.raises(InterruptedError):
        music.render_music(target, **options, cancelled=lambda: stopped)
    assert stopped and not reads and not target.exists()


def _stages(root):
    work = root / 'stage'
    work.mkdir()
    pairs = [(work/'a.mid', root/'a.mid'), (work/'a.json', root/'a.json')]
    source, target = work/'a.wav', root/'a.wav'
    for i, stage in enumerate([source, *(s for s, d in pairs)]):
        stage.write_bytes(bytes([i])*64)
    return source, target, pairs


@pytest.mark.parametrize('collision', ['first', 'second', 'final', 'unattempted'])
def test_preexisting_hardlink_is_not_owned_by_failed_publish(tmp_path, collision):
    source, target, pairs = _stages(tmp_path)
    if collision == 'final':
        alias_source, alias = source, target
    else:
        alias_source, alias = pairs[0 if collision == 'first' else 1]
    try:
        os.link(alias_source, alias)
    except OSError:
        pytest.skip('Hardlinks unavailable on test volume.')
    original = alias.read_bytes()
    if collision == 'unattempted':
        pairs[0][1].write_bytes(b'foreign collision')
    with pytest.raises(FileExistsError):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False)
    assert alias.exists() and alias.read_bytes() == original
    if collision == 'final':
        assert all(not d.exists() for s, d in pairs)
    elif collision == 'second':
        assert not pairs[0][1].exists()
    elif collision == 'unattempted':
        assert pairs[0][1].read_bytes() == b'foreign collision'


@pytest.mark.parametrize('which', ['first', 'second', 'final'])
def test_post_rename_sync_failure_retains_only_committed_wave_set(tmp_path, monkeypatch, which):
    source, target, pairs = _stages(tmp_path)
    selected = {'first': pairs[0][1], 'second': pairs[1][1], 'final': target}[which]
    original = jobs._sync_directory
    def sync(path):
        if selected.exists():
            raise OSError('Injected post-rename sync failure')
        return original(path)
    monkeypatch.setattr(jobs, '_sync_directory', sync)
    with pytest.raises(OSError, match='post-rename sync failure'):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False)
    if which == 'final':
        assert target.exists() and all(d.exists() for s, d in pairs)
    else:
        assert not target.exists() and all(not d.exists() for s, d in pairs)


def test_new_companions_publish_without_overwrite(tmp_path):
    source, target, pairs = _stages(tmp_path)
    expected = [s.read_bytes() for s,d in pairs] + [source.read_bytes()]
    music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False)
    assert [d.read_bytes() for s,d in pairs] + [target.read_bytes()] == expected


def test_wav_last_observer_cannot_rewrite_already_reviewed_companion(tmp_path, monkeypatch):
    source, target, pairs = _stages(tmp_path)
    expected = [s.read_bytes() for s, d in pairs]
    original_hash = jobs.sha256_file
    original_fsync = jobs.os.fsync
    flushed_wave = False
    reviewed = False
    mutated = False

    def fsync(fd):
        nonlocal flushed_wave
        result = original_fsync(fd)
        if source.exists() and os.path.samestat(os.fstat(fd), source.stat()):
            flushed_wave = True
        return result

    def digest(path, **kw):
        nonlocal reviewed
        result = original_hash(path, **kw)
        if flushed_wave and Path(path) == pairs[0][1]:
            reviewed = True
        return result

    def observer():
        nonlocal mutated
        if reviewed:
            pairs[0][1].write_bytes(b'changed after its review')
            mutated = True
        return False

    monkeypatch.setattr(jobs.os, 'fsync', fsync)
    monkeypatch.setattr(jobs, 'sha256_file', digest)
    music._publish_wave_and_receipts(source, target, pairs, cancelled=observer)
    assert reviewed and not mutated
    assert target.exists() and [d.read_bytes() for s, d in pairs] == expected


def test_wav_last_pure_event_stop_remains_live_during_content_pass(tmp_path, monkeypatch):
    from threading import Event

    source, target, pairs = _stages(tmp_path)
    stop = Event()
    original_hash = jobs.sha256_file

    def digest(path, **kw):
        if Path(path) == pairs[0][1]:
            stop.set()
        return original_hash(path, **kw)

    monkeypatch.setattr(jobs, 'sha256_file', digest)
    with pytest.raises(InterruptedError):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=stop.is_set)
    assert stop.is_set() and not target.exists()
    assert all(not d.exists() for s, d in pairs)


@pytest.mark.parametrize('sound', [False, True])
def test_public_generation_pure_stop_during_final_companion_hash(tmp_path, monkeypatch, sound):
    from threading import Event

    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Requires installed local FFmpeg.')
    target = tmp_path / 'final.wav'
    companion = target.with_suffix('.sfx.json' if sound else '.mid')
    stop = Event()
    original_hash = jobs.sha256_file
    entered = []

    def digest(path, **kw):
        if Path(path) == companion:
            entered.append(path)
            stop.set()
        return original_hash(path, **kw)

    monkeypatch.setattr(jobs, 'sha256_file', digest)
    renderer = music.render_sound_cue if sound else music.render_music
    settings = {'cue': 'click'} if sound else {'sample_rate': 8000, 'tempo': 120}
    with pytest.raises(InterruptedError):
        renderer(target, ffmpeg=Path(binary).resolve(), duration=.2, seed=3,
                 cancelled=lambda: False, content_cancelled=stop.is_set, **settings)
    assert entered and stop.is_set() and not target.exists()
    assert not companion.exists()
    assert not target.with_suffix('.music.json').exists()

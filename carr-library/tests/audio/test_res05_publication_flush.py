"""Final PCM and receipts must remain valid through durable publication."""
import hashlib
import os
import wave
from pathlib import Path

import pytest
from carr_library.audio import jobs, music


def _stages(root):
    stage = root / 'stage'
    stage.mkdir()
    source, target = stage / 'a.wav', root / 'a.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\x11\x22' * 800)
    pairs = [(stage / 'a.mid', root / 'a.mid'), (stage / 'a.json', root / 'a.json')]
    pairs[0][0].write_bytes(b'MThd' + bytes(60))
    pairs[1][0].write_bytes(b'{"frames":800}')
    return source, target, pairs


def _mutate(path, mode):
    info = path.stat()
    data = path.read_bytes()
    changed = data[:-1] + bytes([data[-1] ^ 1])
    try:
        if mode == 'replace':
            temp = path.with_suffix('.replacement')
            temp.write_bytes(changed)
            os.replace(temp, path)
        else:
            path.write_bytes(changed)
            if mode == 'restore-mtime':
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    except PermissionError:
        if os.name == 'nt':
            pytest.skip('Windows denied the injected modification while the stage was open.')
        raise


def _during_flush(monkeypatch, stage, action):
    original = os.fsync
    fired = []

    def fsync(fd):
        result = original(fd)
        if not fired and stage.exists() and os.path.samestat(os.fstat(fd), stage.stat()):
            fired.append(True)
            action()
        return result

    monkeypatch.setattr(os, 'fsync', fsync)
    return fired


@pytest.mark.parametrize('which', ['midi-stage', 'json-stage', 'wave-stage', 'midi-moved', 'json-moved'])
@pytest.mark.parametrize('mode', ['rewrite', 'restore-mtime', 'replace'])
def test_mutated_publication_rejected(tmp_path, monkeypatch, which, mode):
    source, target, pairs = _stages(tmp_path)
    victim, flush = {'midi-stage': (pairs[0][0], pairs[0][0]),
                     'json-stage': (pairs[1][0], pairs[1][0]),
                     'wave-stage': (source, source),
                     'midi-moved': (pairs[0][1], source),
                     'json-moved': (pairs[1][1], source)}[which]
    fired = _during_flush(monkeypatch, flush, lambda: _mutate(victim, mode))
    with pytest.raises((ValueError, RuntimeError)):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False)
    assert fired and not target.exists()
    for _, destination in pairs:
        if mode == 'replace' and victim == destination:
            # Never delete a replacement inode not created by this run.
            assert destination.exists()
        else:
            assert not destination.exists()


@pytest.mark.parametrize('index', [0, 1, 2])
def test_stop_during_flush_retains_no_new_outputs(tmp_path, monkeypatch, index):
    source, target, pairs = _stages(tmp_path)
    fired = _during_flush(monkeypatch, [pairs[0][0], pairs[1][0], source][index], lambda: None)
    with pytest.raises((InterruptedError, jobs.RenderCancelled)):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: bool(fired))
    assert fired and not target.exists() and all(not d.exists() for _, d in pairs)


def test_success_preserves_exact_bytes(tmp_path):
    source, target, pairs = _stages(tmp_path)
    expected = [s.read_bytes() for s, _ in pairs] + [source.read_bytes()]
    music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False)
    assert [d.read_bytes() for _, d in pairs] + [target.read_bytes()] == expected


def test_expected_wave_digest_rejects_earlier_change(tmp_path):
    source, target, pairs = _stages(tmp_path)
    expected = hashlib.sha256(source.read_bytes()).hexdigest()
    _mutate(source, 'restore-mtime')
    with pytest.raises(ValueError, match='changed before publication'):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False,
                                        expected_sha256=expected)
    assert not target.exists() and all(not d.exists() for _, d in pairs)


@pytest.mark.parametrize('mode', ['rewrite', 'restore-mtime', 'replace'])
def test_retained_companion_rechecked_after_wave_flush(tmp_path, monkeypatch, mode):
    source, target, pairs = _stages(tmp_path)
    retained = tmp_path / 'retained.json'
    retained.write_bytes(b'{"seed":0}')
    before = retained.read_bytes()
    fired = _during_flush(monkeypatch, source, lambda: _mutate(retained, mode))

    def verify_retained():
        if retained.read_bytes() != before:
            raise ValueError('Retained companion changed')

    with pytest.raises(ValueError, match='Retained companion changed'):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False,
                                        verify_retained=verify_retained)
    assert fired and not target.exists() and retained.read_bytes() != before
    assert all(not d.exists() for _, d in pairs)


def _ffmpeg():
    from carr_library.audio.runtime import resolve_ffmpeg
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Requires installed local FFmpeg.')
    return Path(binary).resolve()


@pytest.mark.parametrize('which', ['midi', 'manifest'])
@pytest.mark.parametrize('mode', ['rewrite', 'restore-mtime', 'replace'])
def test_music_resume_rechecks_retained_receipt(tmp_path, monkeypatch, which, mode):
    target = tmp_path / 'music.wav'
    options = dict(duration=.2, sample_rate=8000, tempo=120, seed=3, ffmpeg=_ffmpeg())
    result = music.render_music(target, **options)
    expected = hashlib.sha256(target.read_bytes()).hexdigest()
    retained = result[which]
    original = retained.read_bytes()
    target.unlink()
    assembled = tmp_path / 'music.music-work' / 'assembled.partial.wav'
    with monkeypatch.context() as patch:
        fired = _during_flush(patch, assembled, lambda: _mutate(retained, mode))
        with pytest.raises((ValueError, RuntimeError, FileExistsError)):
            music.render_music(target, **options)
        assert fired and not target.exists()
        assert retained.read_bytes() != original
    retained.write_bytes(original)
    resumed = music.render_music(target, **options)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == expected
    assert resumed['provenance']['reused_chunks'] == resumed['provenance']['chunks']


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
@pytest.mark.parametrize('which', ['wave', 'receipt'])
def test_cue_flush_rejects_modified_output(tmp_path, monkeypatch, cue, which):
    target = tmp_path / 'cue.wav'
    original = os.fsync
    fired = []

    def fsync(fd):
        result = original(fd)
        candidates = list(tmp_path.glob('.carr-sound-cue-*/' + ('cue.wav' if which == 'wave' else 'provenance.json')))
        for path in candidates:
            if not fired and os.path.samestat(os.fstat(fd), path.stat()):
                fired.append(True)
                _mutate(path, 'restore-mtime')
        return result

    monkeypatch.setattr(os, 'fsync', fsync)
    with pytest.raises((ValueError, RuntimeError)):
        music.render_sound_cue(target, cue=cue, duration=.125, seed=71, ffmpeg=_ffmpeg())
    assert fired and not target.exists() and not target.with_suffix('.sfx.json').exists()


@pytest.mark.parametrize('kind', ['wave', 'midi', 'receipt'])
def test_expected_stage_digest_rejects_prior_change(tmp_path, kind):
    source, target, pairs = _stages(tmp_path)
    expected = hashlib.sha256(source.read_bytes()).hexdigest()
    companions = {s: hashlib.sha256(s.read_bytes()).hexdigest() for s, _ in pairs}
    _mutate({'wave': source, 'midi': pairs[0][0], 'receipt': pairs[1][0]}[kind], 'restore-mtime')
    with pytest.raises(ValueError, match='changed before publication'):
        music._publish_wave_and_receipts(source, target, pairs, cancelled=lambda: False,
                                        expected_sha256=expected, expected_companions=companions)
    assert not target.exists() and all(not d.exists() for _, d in pairs)

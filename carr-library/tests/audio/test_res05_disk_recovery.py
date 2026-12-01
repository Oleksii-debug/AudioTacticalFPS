"""ENOSPC injection at local music/cue boundaries; no physical disk fill."""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest
from carr_library.audio import music, jobs


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Local FFmpeg is required')
    return Path(value).resolve()


def full():
    return OSError(errno.ENOSPC, 'injected no space left on device')


def fail_flush(monkeypatch, predicate):
    original = os.fsync
    hits = []

    def fsync(fd):
        if not hits and predicate(os.fstat(fd)):
            hits.append(True)
            raise full()
        return original(fd)

    monkeypatch.setattr(os, 'fsync', fsync)
    return hits


def same_file(info, path):
    try:
        return os.path.samestat(info, path.stat())
    except FileNotFoundError:
        return False


def state_chunks(work):
    path = work / 'state.json'
    return json.loads(path.read_text(encoding='utf-8'))['chunks'] if path.exists() else {}


@pytest.mark.parametrize('rate', [8000, 16000, 48000])
@pytest.mark.parametrize('phase', ['preflight', 'second-chunk', 'second-state', 'assembly', 'midi', 'receipt', 'wave'])
def test_music_disk_failure_then_resume(tmp_path, monkeypatch, binary, rate, phase):
    target = tmp_path / 'музика.wav'
    work = target.with_name(target.stem + '.music-work')
    midi = target.with_suffix('.mid')
    receipt = target.with_suffix('.music.json')
    opts = dict(duration=5.125, tempo=240, seed=842, sample_rate=rate, ffmpeg=binary)
    first = work / 'part-00000000.wav'
    hits = []
    with monkeypatch.context() as m:
        if phase == 'preflight':
            m.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
        elif phase == 'second-state':
            original = music._atomic_json

            def write(path, data):
                if path == work / 'state.json' and set(data['chunks']) == {'0', '1'}:
                    hits.append(True)
                    raise full()
                return original(path, data)

            m.setattr(music, '_atomic_json', write)
        elif phase == 'assembly':
            original = music._assemble_music_chunks

            def assemble(*args, **kwargs):
                original(*args, **kwargs)
                hits.append(True)
                raise full()

            m.setattr(music, '_assemble_music_chunks', assemble)
        else:
            victim = {'second-chunk': 'part-00000001.partial.wav', 'midi': 'score.partial.mid',
                      'receipt': 'provenance.partial.json', 'wave': 'assembled.partial.wav'}[phase]
            hits = fail_flush(m, lambda info: same_file(info, work / victim))
        with pytest.raises(OSError) as exc:
            music.render_music(target, **opts)
        if phase == 'preflight':
            assert 'Insufficient free disk' in str(exc.value)
        else:
            assert hits and exc.value.errno == errno.ENOSPC
    assert not target.exists() and not midi.exists() and not receipt.exists()
    accepted = state_chunks(work)
    assert len(accepted) == (0 if phase == 'preflight' else 1 if phase in ('second-chunk', 'second-state') else 2)
    snapshots = {i: (digest(work / f'part-{int(i):08d}.wav'), jobs.file_identity((work / f'part-{int(i):08d}.wav').stat())) for i in accepted}
    assert all(value[0] == accepted[i]['sha256'] for i, value in snapshots.items())
    assert not (work / 'assembled.partial.wav').exists()
    assert not list(work.glob('part-*.partial.wav'))
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == len(accepted)
    for i, value in snapshots.items():
        path = work / f'part-{int(i):08d}.wav'
        assert (digest(path), jobs.file_identity(path.stat())) == value
    reference = tmp_path / 'reference.wav'
    music.render_music(reference, **opts)
    assert digest(reference) == digest(target) == json.loads(receipt.read_text())['sha256']
    assert reference.with_suffix('.mid').read_bytes() == midi.read_bytes()


@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
@pytest.mark.parametrize('duration', [0.125, 1.375])
@pytest.mark.parametrize('phase', ['preflight', 'receipt', 'wave'])
def test_cue_disk_failure_then_retry(tmp_path, monkeypatch, binary, cue, duration, phase):
    target = tmp_path / 'ефект.wav'
    receipt = target.with_suffix('.sfx.json')
    opts = dict(cue=cue, duration=duration, seed=843, ffmpeg=binary)
    with monkeypatch.context() as m:
        if phase == 'preflight':
            m.setattr(music.shutil, 'disk_usage', lambda path: SimpleNamespace(free=0))
        else:
            victim = 'provenance.json' if phase == 'receipt' else 'cue.wav'
            hits = fail_flush(m, lambda info: any(same_file(info, p / victim) for p in tmp_path.glob('.carr-sound-cue-*')))
        with pytest.raises(OSError) as exc:
            music.render_sound_cue(target, **opts)
        if phase == 'preflight':
            assert 'Insufficient free disk' in str(exc.value)
        else:
            assert hits and exc.value.errno == errno.ENOSPC
    assert not target.exists() and not receipt.exists()
    assert not list(tmp_path.glob('.carr-sound-cue-*'))
    music.render_sound_cue(target, **opts)
    reference = tmp_path / 'reference.wav'
    music.render_sound_cue(reference, **opts)
    assert digest(reference) == digest(target) == json.loads(receipt.read_text())['sha256']
    assert reference.with_suffix('.sfx.json').read_bytes() == receipt.read_bytes()

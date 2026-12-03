"""A WAV-last publication retry must preserve and verify a retained receipt."""
import hashlib
import json
import os
from pathlib import Path

import pytest
from carr_library.audio import music, jobs
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture(scope='module')
def binary():
    value = resolve_ffmpeg()
    if not value:
        pytest.skip('Installed FFmpeg required')
    return Path(value).resolve()


CUES = ['door', 'click', 'chime', 'noise']


def opts(binary, cue, duration=.125, seed=71):
    return dict(cue=cue, duration=duration, seed=seed, ffmpeg=binary)


def prior(root, options):
    target = root / 'ефект.wav'
    result = music.render_sound_cue(target, **options)
    metadata = result['manifest']
    wav = target.read_bytes()
    receipt = metadata.read_bytes()
    target.unlink()
    return target, metadata, wav, receipt


@pytest.mark.parametrize('cue', CUES)
@pytest.mark.parametrize('duration', [.01, .125, 1.03125])
@pytest.mark.parametrize('seed', [0, 71, 2147483647])
def test_exact_receipt_resume(tmp_path, binary, cue, duration, seed):
    options = opts(binary, cue, duration, seed)
    target, metadata, wav, receipt = prior(tmp_path, options)
    before = metadata.stat()
    result = music.render_sound_cue(target, **options)
    assert target.read_bytes() == wav
    assert metadata.read_bytes() == receipt
    assert jobs.file_identity(metadata.stat()) == jobs.file_identity(before)
    assert result['provenance']['sha256'] == hashlib.sha256(wav).hexdigest()
    assert result['provenance']['frames'] == round(duration * 24000)


@pytest.mark.parametrize('cue', CUES)
@pytest.mark.parametrize('fault', ['seed', 'duration', 'cue', 'digest', 'extra-field', 'bool', 'duplicate', 'truncated', 'oversized', 'foreign'])
def test_mismatched_receipt_preserved(tmp_path, binary, cue, fault):
    options = opts(binary, cue)
    target, metadata, _, original = prior(tmp_path, options)
    value = json.loads(original)
    if fault == 'seed':
        options['seed'] += 1
    elif fault == 'duration':
        options['duration'] += .125
    elif fault == 'cue':
        options['cue'] = CUES[(CUES.index(cue) + 1) % len(CUES)]
    elif fault == 'digest':
        value['sha256'] = '0' * 64
    elif fault == 'extra-field':
        value['unreviewed'] = True
    elif fault == 'bool':
        value['schema_version'] = True
    if fault in ('digest', 'extra-field', 'bool'):
        metadata.write_bytes(jobs._json_bytes(value))
    elif fault == 'duplicate':
        metadata.write_bytes(b'{"schema_version":1,' + original[1:])
    elif fault == 'truncated':
        metadata.write_bytes(original[:12])
    elif fault == 'oversized':
        metadata.write_bytes(b'x' * 65537)
    elif fault == 'foreign':
        metadata.write_bytes(b'local user notes')
    before = metadata.read_bytes()
    identity = jobs.file_identity(metadata.stat())
    with pytest.raises((FileExistsError, RuntimeError, ValueError)):
        music.render_sound_cue(target, **options)
    assert not target.exists()
    assert metadata.read_bytes() == before
    assert jobs.file_identity(metadata.stat()) == identity


@pytest.mark.parametrize('cue', CUES)
@pytest.mark.parametrize('fault', ['cancel', 'rewrite', 'restore-mtime', 'replace'])
def test_retained_receipt_change_during_wav_flush(tmp_path, monkeypatch, binary, cue, fault):
    options = opts(binary, cue)
    target, metadata, wav, receipt = prior(tmp_path, options)
    original_fsync = os.fsync
    fired = []
    stopped = []
    def fsync(fd):
        original_fsync(fd)
        for path in tmp_path.glob('.carr-sound-cue-*/cue.wav'):
            if fired or not os.path.samestat(os.fstat(fd), path.stat()):
                continue
            fired.append(True)
            if fault == 'cancel':
                stopped.append(True)
            elif fault == 'replace':
                replacement = metadata.with_suffix('.other')
                replacement.write_bytes(receipt)  # even byte-identical foreign inode
                os.replace(replacement, metadata)
            else:
                info = metadata.stat()
                metadata.write_bytes(receipt[:-1] + b'!')
                if fault == 'restore-mtime':
                    os.utime(metadata, ns=(info.st_atime_ns, info.st_mtime_ns))
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', fsync)
        with pytest.raises((InterruptedError, jobs.RenderCancelled, FileExistsError, RuntimeError, ValueError)):
            music.render_sound_cue(target, cancelled=lambda: bool(stopped), **options)
    assert fired and not target.exists()
    assert metadata.exists()
    if fault in ('rewrite', 'restore-mtime'):
        assert metadata.read_bytes() != receipt
        metadata.write_bytes(receipt)
    else:
        assert metadata.read_bytes() == receipt
    music.render_sound_cue(target, **options)
    assert target.read_bytes() == wav


@pytest.mark.parametrize('cue', CUES)
def test_completed_wav_not_overwritten(tmp_path, binary, cue):
    target = tmp_path / 'cue.wav'
    options = opts(binary, cue)
    result = music.render_sound_cue(target, **options)
    before = target.read_bytes(), result['manifest'].read_bytes()
    with pytest.raises(FileExistsError):
        music.render_sound_cue(target, **options)
    assert (target.read_bytes(), result['manifest'].read_bytes()) == before

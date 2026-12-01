"""A durable music commit must not accept changed local runtime identity."""
import os
import shutil
from pathlib import Path

import pytest
from carr_library.audio import music, jobs
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('retained', [False, True])
@pytest.mark.parametrize('fault', ['replace-changed', 'replace-same-bytes', 'replace-restored-mtime'])
def test_music_runtime_changed_during_final_wave_flush(tmp_path, monkeypatch, retained, fault):
    runtime = resolve_ffmpeg()
    if not runtime:
        pytest.skip('Installed local FFmpeg required')
    # Never modify the installed executable. The private copy executes normally
    # with the already installed shared libraries on POSIX. Windows deployment
    # dependencies and share leases require separate native qualification.
    if os.name == 'nt':
        pytest.skip('Standalone runtime-copy probe is POSIX only')
    runtime = Path(runtime).resolve()
    binary = tmp_path / runtime.name
    shutil.copy2(runtime, binary)
    original = binary.read_bytes()
    original_identity = jobs.file_identity(binary.stat())
    target = tmp_path / 'score.wav'
    metadata = target.with_suffix('.music.json')
    midi = target.with_suffix('.mid')
    options = dict(duration=.125, sample_rate=8000, seed=71, ffmpeg=binary)
    prior = None
    if retained:
        music.render_music(target, **options)
        prior = (target.read_bytes(), metadata.read_bytes(), jobs.file_identity(metadata.stat()),
                 midi.read_bytes(), jobs.file_identity(midi.stat()))
        target.unlink()
    real_fsync = os.fsync
    fired = []

    def fsync(fd):
        result = real_fsync(fd)
        for path in tmp_path.glob('score.music-work/assembled.partial.wav'):
            if fired or not os.path.samestat(os.fstat(fd), path.stat()):
                continue
            fired.append(True)
            before = binary.stat()
            # Replace the name rather than writing to the executing inode;
            # POSIX may reject in-place writes to a mapped executable.
            replacement = binary.with_name('replacement-runtime')
            changed = original if fault == 'replace-same-bytes' else original[:-1] + bytes([original[-1] ^ 1])
            replacement.write_bytes(changed)
            replacement.chmod(before.st_mode)
            if fault == 'replace-restored-mtime':
                os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(replacement, binary)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', fsync)
        with pytest.raises((ValueError, RuntimeError, OSError)):
            music.render_music(target, **options)
    assert fired and jobs.file_identity(binary.stat()) != original_identity and not target.exists()
    assert (binary.read_bytes() == original) == (fault == 'replace-same-bytes')
    if prior is None:
        assert not metadata.exists() and not midi.exists()
    else:
        assert metadata.read_bytes() == prior[1]
        assert jobs.file_identity(metadata.stat()) == prior[2]
        assert midi.read_bytes() == prior[3] and jobs.file_identity(midi.stat()) == prior[4]
    # Repair only the disposable runtime and retry. The retained receipt must
    # still reproduce the exact original wave without changing its inode.
    repaired = binary.with_name('repaired-runtime')
    shutil.copy2(runtime, repaired)
    os.replace(repaired, binary)
    music.render_music(target, **options)
    assert target.exists()
    if prior is not None:
        assert target.read_bytes() == prior[0]
        assert metadata.read_bytes() == prior[1]
        assert jobs.file_identity(metadata.stat()) == prior[2]
        assert midi.read_bytes() == prior[3] and jobs.file_identity(midi.stat()) == prior[4]


@pytest.mark.parametrize('chunk_index', [0, 1])
@pytest.mark.parametrize('fault', ['replace-changed', 'replace-same-bytes', 'replace-restored-mtime'])
def test_music_runtime_changed_during_checkpoint_flush(tmp_path, monkeypatch, chunk_index, fault):
    import hashlib
    import json
    runtime = resolve_ffmpeg()
    if not runtime or os.name == 'nt':
        pytest.skip('Requires standalone POSIX FFmpeg runtime copy')
    runtime = Path(runtime).resolve()
    binary = tmp_path / runtime.name
    shutil.copy2(runtime, binary)
    original = binary.read_bytes()
    target = tmp_path / 'score.wav'
    work = tmp_path / 'score.music-work'
    watched = work / f'part-{chunk_index:08d}.partial.wav'
    options = dict(duration=5, tempo=240, sample_rate=8000, seed=71, ffmpeg=binary)
    real_fsync = os.fsync
    fired = []

    def fsync(fd):
        result = real_fsync(fd)
        if not fired and watched.is_file() and os.path.samestat(os.fstat(fd), watched.stat()):
            fired.append(True)
            before = binary.stat()
            replacement = binary.with_name('replacement-runtime')
            data = original if fault == 'replace-same-bytes' else original[:-1] + bytes([original[-1] ^ 1])
            replacement.write_bytes(data)
            replacement.chmod(before.st_mode)
            if fault == 'replace-restored-mtime':
                os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(replacement, binary)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(os, 'fsync', fsync)
        with pytest.raises((ValueError, RuntimeError, OSError)):
            music.render_music(target, **options)
    assert fired and not target.exists() and not watched.exists()
    assert not target.with_suffix('.music.json').exists() and not target.with_suffix('.mid').exists()
    state = json.loads((work / 'state.json').read_text())
    assert set(state['chunks']) == {str(i) for i in range(chunk_index)}
    saved = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in work.glob('part-*.wav')}
    assert len(saved) == chunk_index
    repaired = binary.with_name('repaired-runtime')
    shutil.copy2(runtime, repaired)
    os.replace(repaired, binary)
    result = music.render_music(target, **options)
    assert result['provenance']['reused_chunks'] == chunk_index
    assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert all(hashlib.sha256((work / name).read_bytes()).hexdigest() == digest for name, digest in saved.items())

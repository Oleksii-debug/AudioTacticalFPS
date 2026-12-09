"""Cache admission must observe Stop and PCM changes during the final flush."""
import hashlib
import json
import os
from pathlib import Path

import pytest
from carr_library.audio import jobs, music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('chunk_index', [0, 1])
@pytest.mark.parametrize('fault', ['cancel', 'mutate', 'mutate_restore_mtime'])
def test_flush_boundary_rejects_unaccepted_chunk(tmp_path, monkeypatch, chunk_index, fault):
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Installed FFmpeg required')
    target = tmp_path / 'музика.wav'
    work = target.with_name(target.stem + '.music-work')
    partial = work / f'part-{chunk_index:08d}.partial.wav'
    original_fsync = jobs.os.fsync
    triggered = []
    stopped = []

    def flush(fd):
        original_fsync(fd)
        if triggered or not partial.is_file() or not os.path.samestat(os.fstat(fd), partial.stat()):
            return
        triggered.append(True)
        if fault == 'cancel':
            stopped.append(True)
        else:
            info = partial.stat()
            with partial.open('r+b') as stream:
                stream.seek(-2, 2)
                data = stream.read(2)
                stream.seek(-2, 2)
                stream.write(bytes([data[0] ^ 1, data[1]]))
                stream.flush()
                original_fsync(stream.fileno())
            if fault == 'mutate_restore_mtime':
                os.utime(partial, ns=(info.st_atime_ns, info.st_mtime_ns))

    monkeypatch.setattr(jobs.os, 'fsync', flush)
    opts = dict(duration=5, sample_rate=8000, tempo=240, seed=841,
                ffmpeg=Path(binary).resolve())
    with pytest.raises((InterruptedError, RuntimeError, ValueError), match='[Cc]ancel|[Cc]hang'):
        music.render_music(target, cancelled=lambda: bool(stopped), **opts)
    assert triggered
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()
    assert not partial.exists()
    assert not (work / f'part-{chunk_index:08d}.wav').exists()
    state = json.loads((work / 'state.json').read_text())
    assert set(state['chunks']) == {str(i) for i in range(chunk_index)}
    previous = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in work.glob('part-*.wav')}
    monkeypatch.setattr(jobs.os, 'fsync', original_fsync)
    result = music.render_music(target, **opts)
    assert result['provenance']['reused_chunks'] == chunk_index
    assert result['provenance']['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert all(hashlib.sha256((work / name).read_bytes()).hexdigest() == digest
               for name, digest in previous.items())

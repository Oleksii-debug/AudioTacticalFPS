"""Opt-in real ENOSPC on a dedicated, bounded Linux tmpfs; no shared disk filling."""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

from carr_library.audio import jobs, music
from carr_library.audio.runtime import resolve_ffmpeg


def _fixture_root():
    root = os.environ.get('RES05_ENOSPC_ROOT')
    if not root:
        pytest.skip('Requires the explicit isolated 16 MiB tmpfs fixture')
    assert sys.platform == 'linux'
    path = Path(root).resolve(strict=True)
    # Never fill a host volume or a regular directory, even when misconfigured.
    assert os.path.ismount(path)
    assert path.stat().st_dev != path.parent.stat().st_dev
    entries = [line.split(' - ', 1) for line in
               Path('/proc/self/mountinfo').read_text().splitlines()]
    assert any(left.split()[4] == str(path) and right.split()[0] == 'tmpfs'
               for left, right in entries)
    assert shutil.disk_usage(path).total == 16 * 1024**2
    assert not list(path.iterdir()), 'Dedicated mount must start empty'
    return path


def _fill(path):
    # No sparse writes: prove the kernel actually rejects a write with ENOSPC.
    block = bytes(64 * 1024)
    written = 0
    with path.open('xb', buffering=0) as stream:
        while written < 16 * 1024**2:
            try:
                written += stream.write(block)
            except OSError as exc:
                assert exc.errno == errno.ENOSPC
                assert shutil.disk_usage(path.parent).free < 4096
                return written
    pytest.fail('Bounded filesystem never returned ENOSPC')


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('boundary', ['next-chunk', 'assembly', 'fade'])
def test_res05_real_enospc_preserves_music_checkpoint(boundary, monkeypatch, tmp_path):
    root = _fixture_root()
    binary = resolve_ffmpeg()
    assert binary, 'The explicit physical profile requires actual FFmpeg'
    with tempfile.TemporaryDirectory(prefix='res05-', dir=root) as directory:
        directory = Path(directory)
        target = directory / 'музика.wav'
        work = target.with_name(target.stem + '.music-work')
        filler = directory / 'physical-enospc.bin'
        accepted = {}
        full = []
        seen = 0

        def exhaust():
            state = json.loads((work / 'state.json').read_text(encoding='utf-8'))
            for key, record in state['chunks'].items():
                part = work / f'part-{int(key):08d}.wav'
                assert _digest(part) == record['sha256']
                accepted[part] = (_digest(part), jobs.file_identity(part.stat()))
            full.append(_fill(filler))

        def progress(message):
            nonlocal seen
            seen += 1
            if (boundary == 'next-chunk' and seen == 1
                    or boundary == 'assembly' and seen == 3):
                exhaust()

        options = dict(duration=9.125, sample_rate=8000, tempo=240, seed=841,
                       ffmpeg=binary)
        if boundary == 'fade':
            from carr_library.audio.models import MusicDirection
            options['direction'] = MusicDirection(fade_in=.25, fade_out=.25)
            original = music._assemble_music_chunks

            def after_assembly(*args, **kwargs):
                original(*args, **kwargs)
                exhaust()

            monkeypatch.setattr(music, '_assemble_music_chunks', after_assembly)
        try:
            with pytest.raises(OSError, match='Insufficient free disk'):
                music.render_music(target, on_status=progress, **options)
            assert len(full) == 1 and full[0] > 0
            assert len(accepted) == (1 if boundary == 'next-chunk' else 3)
            assert not target.exists()
            assert not target.with_suffix('.mid').exists()
            assert not target.with_suffix('.music.json').exists()
            assert not list(work.glob('*.partial.wav'))
            for part, identity in accepted.items():
                assert (_digest(part), jobs.file_identity(part.stat())) == identity
        finally:
            filler.unlink(missing_ok=True)
            if boundary == 'fade':
                monkeypatch.setattr(music, '_assemble_music_chunks', original)

        resumed = music.render_music(target, **options)
        reference = music.render_music(tmp_path / 'reference.wav', **options)
        assert resumed['provenance']['reused_chunks'] == len(accepted)
        assert resumed['frames'] == reference['frames'] == 73000
        assert _digest(target) == _digest(reference['path']) == resumed['provenance']['sha256']
        assert resumed['midi'].read_bytes() == reference['midi'].read_bytes()
        for part, identity in accepted.items():
            assert (_digest(part), jobs.file_identity(part.stat())) == identity
        print(f'RES05 kernel ENOSPC boundary={boundary}; filled={full[0]}; '
              f'reused={len(accepted)}; frames=73000; fresh PCM and MIDI match')

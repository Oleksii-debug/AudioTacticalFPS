"""Kill an actual music producer after a durable checkpoint; resume the public API."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from carr_library.audio import jobs, music
from carr_library.audio.runtime import resolve_ffmpeg


_CHILD = r'''
from pathlib import Path
import sys
import time
from carr_library.audio.music import render_music

target, binary, marker = map(Path, sys.argv[1:4])
stop_after = int(sys.argv[4])
seen = 0

def progress(message):
    global seen
    seen += 1
    if seen == stop_after:
        marker.write_text('checkpoint verified', encoding='ascii')
        # No FFmpeg process remains active here. Wait for the parent to kill
        # this process; never run graceful cancellation or publication cleanup.
        while True:
            time.sleep(.05)

render_music(target, duration=9.125, sample_rate=8000, tempo=240, seed=841,
             ffmpeg=binary, on_status=progress)
raise SystemExit('checkpoint handshake was not reached')
'''


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('stop_after,corrupt', [(1, False), (2, False), (2, True)])
def test_physical_kill_then_resume_exact_score(tmp_path, stop_after, corrupt):
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Actual FFmpeg required for process-death qualification')
    binary = Path(executable).resolve()
    target = tmp_path / 'музика.wav'
    marker = tmp_path / 'checkpoint-ready'
    child = subprocess.Popen([sys.executable, '-B', '-c', _CHILD,
                              str(target), str(binary), str(marker), str(stop_after)],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 60
        while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.025)
        assert marker.exists() and child.poll() is None, 'Producer did not reach the durable checkpoint'
        child.kill()
    finally:
        if child.poll() is None:
            child.kill()
        output, _ = child.communicate(timeout=10)
    assert child.returncode != 0, output.decode('utf-8', errors='replace')
    assert not target.exists()
    assert not target.with_suffix('.mid').exists()
    assert not target.with_suffix('.music.json').exists()

    work = target.with_name(target.stem + '.music-work')
    state = json.loads((work / 'state.json').read_text(encoding='utf-8'))
    assert set(state['chunks']) == {str(i) for i in range(stop_after)}
    retained = {}
    for i in range(stop_after):
        part = work / f'part-{i:08d}.wav'
        assert _digest(part) == state['chunks'][str(i)]['sha256']
        retained[i] = (_digest(part), jobs.file_identity(part.stat()))
    assert not list(work.glob('part-*.partial.wav'))
    if corrupt:
        damaged = work / 'part-00000000.wav'
        data = bytearray(damaged.read_bytes())
        data[-2] ^= 1
        damaged.write_bytes(data)
        assert _digest(damaged) != retained[0][0]

    options = dict(duration=9.125, sample_rate=8000, tempo=240, seed=841, ffmpeg=binary)
    resumed = music.render_music(target, **options)
    reference = music.render_music(tmp_path / 'reference.wav', **options)
    assert resumed['provenance']['reused_chunks'] == stop_after - int(corrupt)
    assert resumed['provenance']['chunks'] == 3
    assert resumed['frames'] == reference['frames'] == 73000
    assert _digest(target) == _digest(reference['path']) == resumed['provenance']['sha256']
    assert resumed['midi'].read_bytes() == reference['midi'].read_bytes()
    for i, (digest, identity) in retained.items():
        part = work / f'part-{i:08d}.wav'
        assert _digest(part) == digest
        if not (corrupt and i == 0):
            assert jobs.file_identity(part.stat()) == identity
    assert not list(work.glob('part-*.partial.wav'))

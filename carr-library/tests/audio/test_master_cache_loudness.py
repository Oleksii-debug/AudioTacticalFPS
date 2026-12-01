"""Corrected master cache identity, real storage admission and restart."""
from array import array
import math
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.jobs import ChunkCache, sha256_file
from carr_library.audio.mastering import MASTER_REVISION, process_master
from carr_library.audio.master_loudness import master_loudness_report
from carr_library.audio.models import Effect, digest


@pytest.fixture
def programme(tmp_path):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed FFmpeg')
    rate = 24000
    path = tmp_path / 'assembled.wav'
    values = array('h')
    for i in range(4 * rate):
        amp = (1000, 7000, 1000, 8000)[i // rate]
        values.extend((round(amp * math.sin(2 * math.pi * 220 * i / rate)),
                       round(amp * math.sin(2 * math.pi * 331 * i / rate))))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    return path, Path(binary)


def test_corrected_cache_is_distinct_and_survives_restart(tmp_path, programme):
    source, binary = programme
    original = sha256_file(source)
    cache = ChunkCache(tmp_path / 'cache', budget_root=tmp_path)
    # Model the master-processing cache identity (the native render uses the
    # same callback and budget owner as production.cached).
    settings = {'kind': 'master_processing', 'input_sha256': original}
    old = digest({**settings, 'master_revision': 2})
    current = digest({**settings, 'master_revision': MASTER_REVISION})
    assert MASTER_REVISION >= 3 and old != current
    old_path, old_meta = cache.seal(old, source)
    assert cache.get(current) is None
    stage = tmp_path / 'stage.wav'
    effects = (Effect('loudness', (('target_lufs', -18),)),)
    process_master(source, stage, ffmpeg=binary, effects=effects, reserve=cache.reserve)
    path, meta = cache.seal(current, stage)
    stage.unlink()
    restarted = ChunkCache(tmp_path / 'cache', budget_root=tmp_path)
    assert restarted.get(current) == (path, meta)
    assert restarted.get(old) == (old_path, old_meta)
    assert sha256_file(source) == original == sha256_file(old_path)
    assert meta['sha256'] == sha256_file(path) != original
    assert master_loudness_report(effects, 1, audio.measure_loudness(path,
        ffmpeg=binary))['status'] == 'within_target'
    assert meta['frames'] == 96000 and meta['channels'] == 2


def test_real_cache_budget_rejects_trial_and_cleans_stage(tmp_path, programme):
    source, binary = programme
    original = sha256_file(source)
    cache = ChunkCache(tmp_path / 'cache', budget_root=tmp_path,
                       disk_budget_bytes=source.stat().st_size * 2 + 8192)
    # The uncorrected private stage fits; its concurrent gain trial does not.
    output = tmp_path / 'master.wav'
    with pytest.raises(RuntimeError, match='disk budget'):
        process_master(source, output, ffmpeg=binary,
            effects=(Effect('loudness'),), reserve=cache.reserve)
    assert not output.exists()
    assert not list(tmp_path.glob('.master-*'))
    assert not list(cache.root.glob('*.wav'))
    assert sha256_file(source) == original

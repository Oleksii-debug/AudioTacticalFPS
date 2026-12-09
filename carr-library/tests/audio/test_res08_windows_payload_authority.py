"""Real Windows file-sharing authority for the existing PCM player.

The device is synthetic; Windows opens, writes and deletes are real.
The complementary POSIX mutation suite must run separately on Linux.
"""
import os

import pytest

from carr_library.audio import playback
from tests.audio.test_res08_playback_source import Device, make_pcm, mutate, wait_state


@pytest.mark.skipif(os.name != 'nt', reason='Requires the real Windows file-sharing API')
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('kind', ['rewrite', 'truncate', 'replace', 'disappear'])
def test_windows_payload_denies_mutation_until_stop(tmp_path, rf64, kind):
    path = make_pcm(tmp_path / 'Захищене аудіо.wav', 48000, 2, rf64)
    original = path.read_bytes()
    device = Device()
    with playback.PCMPlayer(buffer_ms=10, buffer_count=2,
                            _backend_factory=lambda *_: device) as player:
        player.play(path, start_seconds=.125, end_seconds=.75)
        status = wait_state(player, 'playing', timeout=3)
        assert status.position_frames == 6000
        assert device.active
        with pytest.raises(OSError):
            mutate(path, kind)
        assert path.read_bytes() == original
        assert wait_state(player, 'playing', timeout=3).buffered_bytes > 0
        player.stop()
        assert player.status().state == 'stopped'
        assert device.closed and not device.active
        # The exact same mutation is now allowed. A stale native reader or
        # device owner must not prevent the user from managing their files.
        mutate(path, kind)
        if kind == 'disappear':
            assert not path.exists()
        elif kind == 'replace':
            assert path.read_bytes() == original
        else:
            assert path.read_bytes() != original

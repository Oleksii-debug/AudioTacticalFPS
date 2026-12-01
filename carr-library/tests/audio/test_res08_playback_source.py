"""Real PCM files, synthetic device boundary; not Windows listening acceptance."""
import os
import struct
import time
import wave

import pytest

from carr_library.audio import playback


class Device:
    def __init__(self):
        self.device = playback.OutputDevice(0, 'Synthetic output', 2, True)
        self.active = []
        self.closed = False
        self.resume_count = 0

    def submit(self, data):
        self.active.append(data)
        return data

    def completed(self, token):
        return False

    def pause(self):
        pass

    def resume(self):
        self.resume_count += 1

    def reset(self):
        self.active.clear()

    def position(self):
        return 0

    def close(self):
        self.active.clear()
        self.closed = True


def make_pcm(path, rate, channels, rf64):
    frames = rate
    pcm = b'\x01\x00' * (frames * channels)
    if rf64:
        fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
        path.write_bytes(b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, len(pcm) + 72, len(pcm), frames, 0)
                         + b'fmt ' + struct.pack('<I', 16) + fmt + b'data\xff\xff\xff\xff' + pcm)
    else:
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
            stream.writeframes(pcm)
    return path


def wait_state(player, wanted, *, timeout=1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = player.status()
        if result.state == wanted:
            return result
        if result.state in ('error', 'unavailable', 'closed', 'completed'):
            break
        time.sleep(.002)
    pytest.fail(f'Expected {wanted}, got {player.status()}')


def mutate(path, kind):
    original = path.stat()
    if kind == 'rewrite':
        with path.open('r+b') as stream:
            stream.seek(-2, os.SEEK_END)
            stream.write(b'\x02\x00')
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        assert path.stat().st_size == original.st_size
        assert path.stat().st_mtime_ns == original.st_mtime_ns
    elif kind == 'replace':
        replacement = path.with_suffix('.other')
        replacement.write_bytes(path.read_bytes())
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        replacement.replace(path)
    elif kind == 'truncate':
        with path.open('r+b') as stream:
            stream.truncate(64)
    else:
        path.unlink()


@pytest.mark.skipif(os.name == 'nt', reason='Windows write/delete exclusion has a separate test')
@pytest.mark.parametrize('rate', [8000, 44100, 48000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('phase', ['before-worker', 'during-device-open', 'playing'])
@pytest.mark.parametrize('kind', ['rewrite', 'replace', 'truncate', 'disappear'])
def test_source_change_stops_exact_worker(tmp_path, rate, channels, rf64, phase, kind):
    path = make_pcm(tmp_path / 'Аудіо.wav', rate, channels, rf64)
    devices, changed = [], []

    def change():
        mutate(path, kind)
        changed.append(True)

    def observer(status):
        if phase == 'before-worker' and status.state == 'starting' and not changed:
            change()

    def factory(info, device_id):
        device = Device()
        devices.append(device)
        if phase == 'during-device-open':
            change()
        return device

    player = playback.PCMPlayer(buffer_ms=10, buffer_count=2, on_status=observer, _backend_factory=factory)
    try:
        player.play(path)
        if phase == 'playing':
            wait_state(player, 'playing')
            change()
        result = wait_state(player, 'error')
        assert changed and result.error
        assert result.buffered_bytes == 0
        assert all(device.closed and not device.active for device in devices)
        if phase == 'before-worker':
            assert not devices
    finally:
        player.close()


@pytest.mark.parametrize('rate', [8000, 44100, 48000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
def test_unchanged_source_keeps_bounded_playback(tmp_path, rate, channels, rf64):
    path = make_pcm(tmp_path / 'Незмінне.wav', rate, channels, rf64)
    original = path.read_bytes()
    device = Device()
    with playback.PCMPlayer(buffer_ms=10, buffer_count=2, _backend_factory=lambda *_: device) as player:
        player.play(path, start_seconds=.125, end_seconds=.75)
        result = wait_state(player, 'playing')
        assert result.position_frames == rate // 8
        assert result.total_frames == rate
        assert 0 < result.buffered_bytes <= 2 * (rate // 100) * channels * 2
        assert device.active
    assert device.closed and not device.active
    assert path.read_bytes() == original


@pytest.mark.skipif(os.name != 'nt', reason='Requires the real Windows file-sharing API')
@pytest.mark.parametrize('rf64', [False, True])
def test_windows_payload_handle_excludes_writers_until_stop(tmp_path, rf64):
    path = make_pcm(tmp_path / 'Захищене.wav', 48000, 2, rf64)
    device = Device()
    with playback.PCMPlayer(_backend_factory=lambda *_: device) as player:
        player.play(path)
        wait_state(player, 'playing')
        with pytest.raises(OSError):
            with path.open('r+b'):
                pass
        player.stop()
        with path.open('r+b'):
            pass
    assert device.closed


class GatedPCM(playback.PCMPlayer):
    """Force the worker's first status before the caller can issue a later pause."""
    def play(self, *args, **kwargs):
        super().play(*args, **kwargs)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.status().state not in ('starting', 'stopped'):
                return
            time.sleep(.002)
        pytest.fail('The replacement PCM worker did not report its initial state')


@pytest.mark.parametrize('rate', [8000, 44100, 48000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('action', ['seek', 'set-loop', 'clear-loop', 'seek-loop-end'])
def test_paused_facade_restarts_never_resume_output(tmp_path, rate, channels, rf64, action):
    from carr_library.audio.player import WavePlayer
    path = make_pcm(tmp_path / 'Пауза.wav', rate, channels, rf64)
    devices = []

    def factory(*_):
        devices.append(Device())
        return devices[-1]

    player = WavePlayer()
    player.native = GatedPCM(buffer_ms=10, buffer_count=2, _backend_factory=factory)
    try:
        player.play(path, start_seconds=.125)
        if action in ('clear-loop', 'seek-loop-end'):
            player.set_ab_loop(.2, .6)
        assert player.pause()
        wait_state(player.native, 'paused')
        previous = devices[-1]
        if action == 'seek':
            player.seek(.25)
            expected = round(rate * .25)
        elif action == 'set-loop':
            player.set_ab_loop(.2, .6)
            expected = round(rate * .2)
        elif action == 'clear-loop':
            player.clear_ab_loop()
            expected = round(rate * .2)
        else:
            player.seek(.6)
            expected = round(rate * .6)
        replacement = devices[-1]
        assert replacement is not previous and previous.closed
        assert replacement.resume_count == 0, 'Replacement worker resumed before explicit user resume'
        result = wait_state(player.native, 'paused')
        assert result.position_frames == expected
        if action == 'seek-loop-end':
            assert result.buffered_bytes == 0 and not replacement.active
            assert player.resume()
            wait_state(player.native, 'completed')
            assert replacement.resume_count == 0
        else:
            assert player.resume()
            wait_state(player.native, 'playing')
            assert replacement.resume_count == 1
    finally:
        player.close()
    assert all(device.closed for device in devices)


@pytest.mark.parametrize('rf64', [False, True])
def test_direct_paused_seek_to_endpoint_waits_for_explicit_resume(tmp_path, rf64):
    path = make_pcm(tmp_path / 'Межа.wav', 48000, 2, rf64)
    device = Device()
    with playback.PCMPlayer(_backend_factory=lambda *_: device) as player:
        player.play(path, end_seconds=.6)
        wait_state(player, 'playing')
        player.pause()
        wait_state(player, 'paused')
        player.seek(.6)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and player.status().position_frames != 28800:
            time.sleep(.002)
        result = player.status()
        assert result.state == 'paused' and result.position_frames == 28800
        assert result.buffered_bytes == 0 and not device.active
        player.resume()
        wait_state(player, 'completed')
    assert device.resume_count == 1 and device.closed

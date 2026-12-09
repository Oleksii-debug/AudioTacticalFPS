"""Real PCM worker thread and byte ranges, deterministic nonphysical output device."""
import struct
import threading
import time
import wave
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self, device_id):
        self.device = SimpleNamespace(id=device_id, name='Synthetic output')
        self.epochs = [[]]
        self.running = False
        self.closes = 0
        self.lock = threading.Lock()

    def submit(self, data):
        with self.lock:
            self.epochs[-1].append(bytes(data))
        return object()

    def completed(self, token):
        return self.running

    def release(self, token):
        pass

    def pause(self):
        self.running = False

    def resume(self):
        self.running = True

    def reset(self):
        with self.lock:
            self.epochs.append([])
        self.running = False

    def position(self):
        return None

    def close(self):
        self.running = False
        self.closes += 1

    def last_bytes(self):
        with self.lock:
            return b''.join(self.epochs[-1])


def wait_for(player, state, *, position=None, timeout=3):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        status = player.status()
        if status.state == 'error':
            pytest.fail(status.error)
        if status.state == state and (position is None or status.position_frames == position):
            return status
        time.sleep(.002)
    pytest.fail(f'Expected {state}, frame={position}; got {player.status()}')


@pytest.mark.parametrize('rate', [8000, 11025, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('buffers', [(10, 2), (23, 4)])
@pytest.mark.parametrize('span', ['short', 'cross_buffer'])
@pytest.mark.parametrize('action', ['play', 'paused_seek', 'stop', 'missing', 'invalid_seek'])
def test_worker_frames(tmp_path, rate, channels, buffers, span, action):
    ms, count = buffers
    block = max(1, rate * ms // 1000)
    start = 17
    end = start + (max(4, block // 3) if span == 'short' else 3 * block + 7)
    total = end + 19
    pcm = b''.join(struct.pack('<h', (i * 97) % 65536 - 32768)
                   for i in range(total * channels))
    source = tmp_path / 'сегмент.wav'
    with wave.open(str(source), 'wb') as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    sink = Sink(7)
    opened = []
    def factory(info, device_id):
        opened.append((info.rate, info.channels, device_id))
        return sink
    player = playback.PCMPlayer(buffer_ms=ms, buffer_count=count, _backend_factory=factory)
    align = channels * 2
    try:
        player.play(source, start_seconds=start/rate, end_seconds=end/rate,
                    device_id=7, start_paused=action != 'play')
        if action != 'play':
            status = wait_for(player, 'paused', position=start)
            assert status.device_id == 7
            assert status.buffered_bytes <= block * count * align
            assert sink.last_bytes() == pcm[start*align:min(end, start+block*count)*align]
            assert not sink.running
            if action == 'paused_seek':
                seek = start + (end-start)//2
                player.seek(seek/rate)
                wait_for(player, 'paused', position=seek)
                assert len(sink.epochs) == 2
                assert not sink.running
                player.resume()
                start = seek
            elif action == 'stop':
                player.stop()
                assert player.status().state == 'stopped'
                assert sink.closes == 1
                return
            elif action == 'missing':
                with pytest.raises((OSError, ValueError)):
                    player.play(tmp_path / 'відсутній.wav')
                assert player.status().state == 'paused'
                player.resume()
            else:
                with pytest.raises(ValueError):
                    player.seek((end+1)/rate)
                assert player.status().position_frames == start
                player.resume()
        status = wait_for(player, 'completed', position=end)
        player._thread.join(3)
        assert not player._thread.is_alive()
        assert opened == [(rate, channels, 7)]
        assert sink.closes == 1
        assert status.buffered_bytes == 0
        assert sink.last_bytes() == pcm[start*align:end*align]
        assert source.read_bytes().endswith(pcm)
    finally:
        player.close()

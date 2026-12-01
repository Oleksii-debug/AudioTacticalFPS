"""Synthetic RIFF/RF64 admission and native counter contracts; no physical device."""
import struct
import threading
from types import SimpleNamespace

import pytest
from carr_library.audio import playback


class Sink:
    def __init__(self):
        self.device = SimpleNamespace(id=1, name='Synthetic output')
    def submit(self, data):
        return object()
    def completed(self, token):
        return False
    def release(self, token):
        pass
    def pause(self):
        pass
    def resume(self):
        pass
    def position(self):
        return None
    def close(self):
        pass


def container(rate, channels, rf64, damage):
    frames = rate // 8
    align = channels * 2
    data = bytes(frames * align)
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, channels, rate, rate * align, align, 16)
    if damage == 'bad-align':
        fmt = fmt[:20] + struct.pack('<H', align + 1) + fmt[22:]
    if damage == 'bad-byte-rate':
        fmt = fmt[:16] + struct.pack('<I', rate * align + 1) + fmt[20:]
    if damage == 'duplicate-fmt':
        fmt += fmt
    if damage == 'partial-frame':
        data = data[:-1]
    if damage == 'empty-data':
        data = b''
    metadata = b'JUNK' + struct.pack('<I', 3) + b'abc\0'
    data_chunk = b'data' + struct.pack('<I', 0xffffffff if rf64 else len(data)) + data
    if len(data) % 2:
        data_chunk += b'\0'
    chunks = fmt + metadata + data_chunk
    if damage == 'duplicate-data':
        chunks += data_chunk
    if rf64:
        ds64 = b'ds64' + struct.pack('<IQQQI', 28, len(chunks) + 40, len(data), len(data) // align, 0)
        result = b'RF64\xff\xff\xff\xffWAVE' + ds64 + chunks
    else:
        result = b'RIFF' + struct.pack('<I', len(chunks) + 4) + b'WAVE' + chunks
    if damage == 'truncated':
        result = result[:-2]
    if damage == 'trailing-bytes':
        result += b'\x00'
    return result, frames


@pytest.mark.parametrize('rate', [8000, 11025, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('damage', ['truncated', 'trailing-bytes', 'duplicate-fmt', 'duplicate-data',
                                    'bad-align', 'bad-byte-rate', 'partial-frame', 'empty-data'])
def test_invalid_source_does_not_interrupt_active_player(tmp_path, rate, channels, rf64, damage):
    good = tmp_path / 'коректний.wav'
    bad = tmp_path / 'пошкоджений.wav'
    good_bytes, frames = container(rate, channels, rf64, None)
    bad_bytes, _ = container(rate, channels, rf64, damage)
    good.write_bytes(good_bytes)
    bad.write_bytes(bad_bytes)
    paused = threading.Event()
    opens = []
    def factory(*args):
        opens.append(args)
        return Sink()
    def observe(status):
        if status.state == 'paused':
            paused.set()
    player = playback.PCMPlayer(_backend_factory=factory, on_status=observe)
    try:
        player.play(good, start_paused=True)
        assert paused.wait(3)
        prior = player.status()
        assert (prior.sample_rate, prior.channels, prior.total_frames) == (rate, channels, frames)
        with pytest.raises(ValueError):
            player.play(bad)
        assert player.status() == prior
        assert len(opens) == 1 and player._thread.is_alive()
        assert good.read_bytes() == good_bytes and bad.read_bytes() == bad_bytes
    finally:
        player.close()


@pytest.mark.parametrize('rate', [8000, 11025, 44100, 48000])
@pytest.mark.parametrize('align', [2, 4])
@pytest.mark.parametrize('kind', [1, 2, 4])
@pytest.mark.parametrize('scenario', ['wrap', 'stale-before-wrap', 'two-wraps'])
def test_native_dword_epochs(rate, align, kind, scenario):
    counter = playback._PositionCounter(rate, align)
    mod = 2**32
    def frames(value):
        return value * rate // 1000 if kind == 1 else value if kind == 2 else value // align
    if scenario == 'wrap':
        totals = [mod - 101, mod - 1, mod + 51, mod + 1001]
    elif scenario == 'stale-before-wrap':
        totals = [mod - 101, mod + 50, mod - 10, mod + 100]
    else:
        # Every forward sample is less than half a DWORD period away.
        totals = [mod - 101, mod + 50, mod + mod//3, mod + 2*(mod//3),
                  2*mod + 100, 2*mod + 201]
    highest = 0
    for total in totals:
        highest = max(highest, total)
        assert counter.update(kind, total % mod) == frames(highest)
        assert counter.update(8, 0) is None
        assert counter.frames == frames(highest)

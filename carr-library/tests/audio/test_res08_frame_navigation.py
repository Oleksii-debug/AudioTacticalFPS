"""Frame-accurate navigation across PCM WAV/RF64 and borrowed configurations."""
from hashlib import sha256
import struct
import wave

import pytest
from tests.audio.test_res08_repeat_arming import facade


def make_pcm(path, rate, channels, rf64):
    frames = rate
    payload = b'\x11\x00' * (frames * channels)
    if rf64:
        path.write_bytes(b'RF64' + struct.pack('<I', 0xffffffff) + b'WAVE' +
            b'ds64' + struct.pack('<IQQQI', 28, len(payload) + 72, len(payload), frames, 0) +
            b'fmt ' + struct.pack('<IHHIIHH', 16, 1, channels, rate, rate * channels * 2, channels * 2, 16) +
            b'data' + struct.pack('<I', 0xffffffff) + payload)
    else:
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(payload)
    return path


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('paused', [False, True])
def test_exact_adjacent_frames_and_restore(tmp_path, facade, rate, channels, rf64, paused):
    player, native, clock = facade
    source = make_pcm(tmp_path / 'Розділ Ω.wav', rate, channels, rf64)
    digest = sha256(source.read_bytes()).digest()
    player.play(source, device_id=5)
    frames = [0, 1, 2, rate // 2, rate // 2 + 1, rate - 1]
    titles = [f'Глава {i}' for i in frames]
    player.set_segments([(i / rate, title) for i, title in zip(frames, titles)])
    if paused:
        assert player.pause()
    expected_state = 'paused' if paused else 'playing'
    for i, title in zip(frames[1:], titles[1:]):
        assert player.next_segment() == title
        assert player.status().position_frames == i
        assert player.status().device_id == 5
        assert player.state == expected_state
    assert player.next_segment() is None
    for i, title in reversed(list(zip(frames[:-1], titles[:-1]))):
        assert player.previous_segment() == title
        assert player.status().position_frames == i
        assert player.state == expected_state
    assert player.previous_segment() is None
    player.set_ab_loop(.2, .8)
    player.set_sleep_timer(60)
    saved = player.capture_configuration()
    assert player.state == 'stopped'
    player.play(make_pcm(tmp_path / 'Інша.wav', rate, channels, rf64), device_id=1)
    clock[0] += 17
    player.restore_configuration(saved)
    calls = list(native.calls)
    assert player.state == 'stopped' and player.sleep_remaining_seconds == 43
    assert player.segments == saved.segments
    assert player.ab_loop == (.2, .8) and player.playlist == (source,)
    native.complete(.8)  # Stale completion after returning from borrowed controls.
    assert player.poll() is None and native.calls == calls
    player.play_index(0)
    assert player.status().device_id == 5
    assert player.status().position_frames == round(.2 * rate)
    assert sha256(source.read_bytes()).digest() == digest

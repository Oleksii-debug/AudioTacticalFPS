"""Real local ffplay with SDL dummy output, not physical playback acceptance."""
import io
import os
import shutil
import struct
import subprocess
import sys
import time
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio import player as module
from carr_library.audio.playback import PlaybackStatus


def make_pcm(path, channels, rf64):
    rate, frames = 8000, 8000
    data = b'\x01\x00' * (frames * channels)
    if rf64:
        fmt = struct.pack('<HHIIHH', 1, channels, rate, rate * channels * 2, channels * 2, 16)
        path.write_bytes(b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, len(data) + 72, len(data), frames, 0)
                         + b'fmt ' + struct.pack('<I', 16) + fmt + b'data\xff\xff\xff\xff' + data)
    else:
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
            stream.writeframes(data)
    return path


def wait_final(player):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        result = player.status()
        if result.state in ('completed', 'error'):
            return result
        time.sleep(.005)
    pytest.fail(f'No terminal ffplay status: {player.status()}')


@pytest.mark.skipif(os.name == 'nt' or shutil.which('ffplay') is None, reason='Requires the POSIX ffplay fallback')
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('rf64', [False, True])
@pytest.mark.parametrize('mode', ['clean', 'missing', 'corrupt'])
def test_real_ffplay_exit_zero_does_not_hide_decode_error(tmp_path, monkeypatch, channels, rf64, mode):
    path = make_pcm(tmp_path / 'Аудіо.wav', channels, rf64)
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    actual = subprocess.Popen

    def launch(args, **kwargs):
        if mode == 'missing':
            path.unlink()
        elif mode == 'corrupt':
            path.write_bytes(b'invalid audio bytes')
        return actual(args, **kwargs)

    monkeypatch.setattr(module.subprocess, 'Popen', launch)
    player = module.WavePlayer()
    try:
        player.play(path, end_seconds=.125)
        result = wait_final(player)
        if mode == 'clean':
            assert player.process.returncode == 0
        else:
            assert player.process.returncode is not None
        assert result.state == ('completed' if mode == 'clean' else 'error')
        assert bool(result.error) == (mode != 'clean')
        assert result.position_accuracy == 'external_player'
        assert result.position_frames == 0
    finally:
        player.close()
    assert player.process is None


@pytest.mark.parametrize('exit_code,diagnostics,expected', [(0, '', 'completed'), (0, 'decode error', 'error'), (1, '', 'error'), (1, 'device error', 'error')])
def test_terminal_status_waits_for_diagnostics_eof(exit_code, diagnostics, expected):
    player = module.WavePlayer()
    player.native = None
    player.process = SimpleNamespace(poll=lambda: exit_code, returncode=exit_code)
    player._external_status = PlaybackStatus(state='playing', position_accuracy='external_player')
    outcome = [None]
    player._external_diagnostics = SimpleNamespace(outcome=lambda: outcome[0])
    assert player.status().state == 'playing'
    outcome[0] = diagnostics
    assert player.status().state == expected
    assert bool(player.status().error) == (expected == 'error')


def test_diagnostic_reader_drains_more_than_pipe_capacity_without_retaining_it():
    proc = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stderr.buffer.write(b"A" * 2097152)'], stderr=subprocess.PIPE)
    try:
        diagnostics = module._ExternalPlaybackDiagnostics(proc.stderr)
        assert proc.wait(timeout=5) == 0
        diagnostics.join()
        assert diagnostics.outcome() == 'A' * diagnostics.MAX_BYTES
        assert proc.stderr.closed
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
        if not proc.stderr.closed:
            proc.stderr.close()


def test_diagnostic_reader_fails_closed_when_read_fails():
    class Broken(io.BytesIO):
        def read(self, *args):
            raise OSError('synthetic read failure')
    stream = Broken()
    diagnostics = module._ExternalPlaybackDiagnostics(stream)
    diagnostics.join()
    assert stream.closed
    assert 'could not be read' in diagnostics.outcome()


def test_diagnostic_reader_reports_nonempty_control_only_error():
    stream = io.BytesIO(b'\x00\x1b\n')
    diagnostics = module._ExternalPlaybackDiagnostics(stream)
    diagnostics.join()
    assert stream.closed
    assert diagnostics.outcome() == 'The local player reported an audio error.'


@pytest.mark.skipif(os.name == 'nt' or shutil.which('ffplay') is None, reason='Requires the POSIX ffplay fallback')
@pytest.mark.parametrize('rf64', [False, True])
def test_live_stop_joins_diagnostic_reader_and_process(tmp_path, monkeypatch, rf64):
    path = make_pcm(tmp_path / 'Зупинка.wav', 2, rf64)
    monkeypatch.setenv('SDL_AUDIODRIVER', 'dummy')
    monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
    player = module.WavePlayer()
    try:
        player.play(path)
        proc, diagnostics = player.process, player._external_diagnostics
        player.stop()
        assert proc.poll() is not None
        assert proc.stderr.closed and not diagnostics._thread.is_alive()
        assert player.status().state == 'stopped' and player.process is None
    finally:
        player.close()

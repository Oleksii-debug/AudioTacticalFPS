"""Playback admission regressions, with a synthetic device boundary."""
import threading
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio.playback import PCMPlayer, PlaybackError


def _wav(path):
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\0\0" * 800)
    return path


class _Device:
    device = SimpleNamespace(id=0, name="synthetic")

    def __init__(self):
        self.buffers = []
        self.closed = False

    def submit(self, data):
        self.buffers.append(data)
        return data

    def completed(self, _):
        return True

    def release(self, _):
        pass

    def resume(self):
        pass

    def position(self):
        return None

    def close(self):
        self.closed = True


def _join(player):
    worker = player._thread
    if worker is not None:
        worker.join(3)
        assert not worker.is_alive()


@pytest.mark.parametrize("action,expected", [("stop", "stopped"), ("close", "closed")])
def test_starting_observer_can_cancel_before_device_open(tmp_path, action, expected):
    path = _wav(tmp_path / "голос.wav")
    devices = []
    events = []

    def factory(*_):
        device = _Device()
        devices.append(device)
        return device

    def observe(status):
        events.append(status.state)
        if status.state == "starting" and events.count("starting") == 1:
            getattr(player, action)()

    player = PCMPlayer(_backend_factory=factory, on_status=observe)
    try:
        player.play(path)
        _join(player)
        assert player._thread is None
        assert devices == []
        assert player.status().state == expected
        assert player.status().buffered_bytes == 0
        if action == "close":
            with pytest.raises(PlaybackError, match="closed"):
                player.play(path)
        else:
            # Cancellation did not poison the next explicit request.
            player.play(path)
            _join(player)
            assert player.status().state == "completed"
            assert len(devices) == 1 and devices[0].closed
            assert sum(map(len, devices[0].buffers)) == 1600
    finally:
        player.close()


def test_observer_close_during_prior_stop_prevents_new_playback(tmp_path):
    path = _wav(tmp_path / "пауза.wav")
    calls = []
    requested = False

    def factory(*_):
        calls.append(True)
        return _Device()

    def observe(status):
        nonlocal requested
        if status.state == "stopped" and not requested:
            requested = True
            player.close()

    player = PCMPlayer(_backend_factory=factory, on_status=observe)
    try:
        # Closing during the previous Stop now rejects the pending Play explicitly.
        with pytest.raises(PlaybackError, match="closed"):
            player.play(path)
        _join(player)
        assert requested
        assert calls == []
        assert player.status().state == "closed"
    finally:
        player.close()


@pytest.mark.parametrize("trigger", ["stopped", "starting"])
def test_reentrant_play_during_admission_is_rejected(tmp_path, trigger):
    path = _wav(tmp_path / "first.wav")
    other = _wav(tmp_path / "second.wav")
    attempted = False
    errors = []
    devices = []

    def factory(*_):
        device = _Device()
        devices.append(device)
        return device

    def observe(status):
        nonlocal attempted
        if status.state == trigger and not attempted:
            attempted = True
            try:
                player.play(other)
            except PlaybackError as exc:
                errors.append(str(exc))

    player = PCMPlayer(_backend_factory=factory, on_status=observe)
    try:
        player.play(path)
        _join(player)
        assert attempted and len(errors) == 1
        assert player.status().state == "completed"
        assert player.status().path == str(path)
        assert len(devices) == 1 and devices[0].closed
    finally:
        player.close()


def test_admission_guard_releases_after_validation_error(tmp_path):
    path = _wav(tmp_path / "retry.wav")
    device = _Device()
    player = PCMPlayer(_backend_factory=lambda *_: device)
    try:
        with pytest.raises(ValueError):
            player.play(path, device_id=-1)
        player.play(path)
        _join(player)
        assert player.status().state == "completed"
        assert device.closed
    finally:
        player.close()


def test_concurrent_play_does_not_replace_admitted_request(tmp_path):
    path = _wav(tmp_path / "first.wav")
    other = _wav(tmp_path / "second.wav")
    entered, release = threading.Event(), threading.Event()
    errors = []
    device = _Device()

    def observe(status):
        if status.state == "starting" and status.path == str(path):
            entered.set()
            release.wait(3)

    player = PCMPlayer(_backend_factory=lambda *_: device, on_status=observe)

    def start():
        try:
            player.play(path)
        except Exception as exc:
            errors.append(exc)

    caller = threading.Thread(target=start)
    caller.start()
    try:
        assert entered.wait(3)
        with pytest.raises(PlaybackError, match="playback start"):
            player.play(other)
    finally:
        release.set()
        caller.join(3)
        assert not caller.is_alive()
        _join(player)
        player.close()
    assert not errors

"""Controlled ordinary recording dialog consumer with real persisted PCM/receipt service."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import recording
from carr_library.audio.capture_types import AudioCancelled
from carr_library.audio.player import WavePlayer
from tests.audio.test_playback import player_fixture, wait
from tests.audio.test_res04_recording_reopen import fixture, IDENTITY
from tests.ui.test_recording_dialog import handlers, view

@pytest.mark.parametrize('version', [1, 2, 3])
@pytest.mark.parametrize('target', ['receipt', 'pcm'])
@pytest.mark.parametrize('action', ['preview', 'use'])
@pytest.mark.parametrize('channels', [1, 2])
def test_retained_recording_handoff(view, tmp_path, monkeypatch, version, target, action, channels):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    service, marker, output, receipt = fixture(root, version, 24000, channels)
    before = marker.read_bytes(), output.read_bytes()
    selected = marker if target == 'receipt' else output
    with wave.open(str(output), 'rb') as stream:
        samples = stream.readframes(stream.getnframes())
    original = recording.verified_reader
    requests = []
    player = WavePlayer()
    player.native, devices = player_fixture()
    def media_action(callback, *, alive, failed):
        request = SimpleNamespace(action=callback, alive=alive, failed=failed, closed=False)
        request.close = lambda: setattr(request, 'closed', True)
        requests.append(request)
        return request
    view.values['service'] = service
    view.values['player'] = player
    view.progress.media_action = media_action
    view.handlers = handlers(view.values)
    view.handlers.show_records(service.list(), IDENTITY)
    depth = 0
    exits = []
    @contextmanager
    def reader(path, **kwargs):
        nonlocal depth
        chosen = Path(path) == selected
        if chosen:
            depth += 1
        try:
            with original(path, **kwargs) as stream:
                yield stream
        finally:
            if chosen:
                depth -= 1
        if chosen and depth == 0:
            exits.append(str(path))
            view.handlers.cancel_recording()
    try:
        monkeypatch.setattr(recording, 'verified_reader', reader)
        getattr(view.handlers, action)()
        assert len(view.executor.pending) == 1
        future = view.executor.pending[0][1]
        view.executor.finish()
        assert isinstance(future.exception(), AudioCancelled)
        assert exits == [str(selected)] and depth == 0
        assert view.progress.events[-1] == 'cancelled'
        assert requests == [] and devices == []
        view.values['on_selected'].assert_not_called()
        view.values['dialog'].EndModal.assert_not_called()
        assert view.values['saved'].GetSelection() == 0
        assert view.values['buttons'][action].enabled
        assert (marker.read_bytes(), output.read_bytes()) == before
        monkeypatch.setattr(recording, 'verified_reader', original)
        getattr(view.handlers, action)()
        assert len(view.executor.pending) == 1
        future = view.executor.pending[0][1]
        view.executor.finish()
        assert future.result() == {**receipt, 'path': str(output)}
        assert view.progress.events[-1] == 'completed'
        if action == 'preview':
            assert len(requests) == 1 and requests[0].alive()
            requests[0].action()
            state = wait(player.native, lambda state: state.state == 'playing')
            assert state.path == str(output) and state.sample_rate == 24000
            device = devices[-1]
            assert device.read_bytes > 0
            assert b''.join(token.data for token in device.active) == samples[:device.read_bytes]
            view.values['on_selected'].assert_not_called()
        else:
            assert not requests and not devices
            view.values['on_selected'].assert_called_once_with({**receipt, 'path': str(output)})
            view.values['dialog'].EndModal.assert_called_once_with(1)
        assert service.list() == ({**receipt, 'path': str(output)},)
        assert (marker.read_bytes(), output.read_bytes()) == before
    finally:
        view.handlers.cancel_content_request()
        player.close()
    assert all(device.closed and not device.active for device in devices)
    assert all(request.closed for request in requests)

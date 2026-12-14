"""Recording callbacks keep the real PCM player reusable; no hardware claim."""
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import recording
from carr_library.audio.capture_types import AudioCancelled
from carr_library.audio.player import WavePlayer
from tests.audio.test_playback import player_fixture, wait
from tests.audio.test_res04_recording_reopen import CHANNELS, IDENTITY, RATES, VERSIONS, fixture
from tests.ui.test_recording_dialog import discovered, handlers, view


@pytest.mark.parametrize('previous_preview', [False, True])
def test_saved_take_remains_playable_after_repeated_capture(view, tmp_path, previous_preview):
    takes = []
    for index, sample in enumerate((b'\x11\x00', b'\x22\x00')):
        recorded, samples = tmp_path / f'recorded-{index}.wav', sample * 24000
        with wave.open(str(recorded), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
            stream.writeframes(samples)
        takes.append((recorded, samples, recorded.read_bytes()))
    player = WavePlayer()
    player.native, devices = player_fixture()
    retained, verified, requests = {}, [], []
    capture = view.service.capture

    def capture_take(device_id, **options):
        value = capture(device_id, **options)
        index = len(view.captures) - 1
        value = {**value, 'id': f'retained-{index}', 'path': str(takes[index][0])}
        retained[value['id']] = value
        return value

    def saved_record(identity, *, cancelled):
        assert not cancelled()
        verified.append(identity)
        return retained[identity]

    def media_action(action, *, alive, failed):
        assert alive()
        assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
        request = SimpleNamespace(action=action, alive=alive, failed=failed, closed=False)
        request.close = lambda: setattr(request, 'closed', True)
        requests.append(request)
        return request

    view.service.capture, view.service.get = capture_take, saved_record
    view.progress.media_action = media_action
    view.values['player'] = player
    view.handlers = handlers(view.values)
    discovered(view)
    view.progress.ready = view.parent.ready = True
    try:
        if previous_preview:
            player.play(takes[0][0])
            wait(player.native, lambda status: status.state == 'playing')
        for index, (recorded, samples, before) in enumerate(takes):
            view.handlers.start()
            assert all(device.closed and not device.active for device in devices)
            assert all(request.closed for request in requests)
            view.executor.finish()
            assert view.values['status'].value.startswith('Saved and verified.')
            assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
            assert view.values['saved'].GetSelection() == index
            previous_devices = len(devices)
            view.handlers.preview()
            assert len(view.executor.pending) == 1 and len(requests) == index
            view.executor.finish()
            assert verified == [f'retained-{i}' for i in range(index + 1)]
            assert view.progress.events[-1] == 'completed', view.values['status'].value
            assert len(requests) == index + 1 and len(devices) == previous_devices
            # Execute the actual selected-record callback only after its
            # asynchronous verification and controlled quiet-output handoff.
            request = requests[-1]
            assert request.alive() and not request.closed
            try:
                request.action()
            except Exception as exc:
                request.failed(exc)
                raise
            snapshot = wait(player.native, lambda status: status.state == 'playing')
            assert snapshot.path == str(recorded) and snapshot.sample_rate == 24000
            device = devices[-1]
            assert device.read_bytes > 0 and not device.closed
            assert b''.join(token.data for token in device.active) == samples[:device.read_bytes]
            assert recorded.read_bytes() == before
    finally:
        view.handlers.cancel_content_request()
        player.close()
    assert all(device.closed and not device.active for device in devices)
    assert all(request.closed for request in requests)
    assert all(path.read_bytes() == original for path, _, original in takes)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('target', ['receipt', 'pcm'])
@pytest.mark.parametrize('action', ['stop', 'clean'])
def test_reopen_settles_stop_after_outer_reader_exit(tmp_path, monkeypatch, rate, version, channels, target, action):
    from contextlib import contextmanager
    library = tmp_path / 'Бібліотека'
    library.mkdir()
    service, marker, output, receipt = fixture(library, version, rate, channels)
    before = (marker.read_bytes(), output.read_bytes())
    selected = marker if target == 'receipt' else output
    original = recording.verified_reader
    depth = 0
    stopped = False
    exits = []

    @contextmanager
    def reader(path, **kwargs):
        nonlocal depth, stopped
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
            stopped = action == 'stop'

    monkeypatch.setattr(recording, 'verified_reader', reader)
    if action == 'stop':
        with pytest.raises(AudioCancelled, match='Recording verification cancelled'):
            service.get(IDENTITY, cancelled=lambda: stopped)
    else:
        assert service.get(IDENTITY, cancelled=lambda: stopped) == {**receipt, 'path': str(output)}
    assert exits == [str(selected)] and depth == 0
    assert (marker.read_bytes(), output.read_bytes()) == before
    monkeypatch.setattr(recording, 'verified_reader', original)
    assert service.get(IDENTITY) == {**receipt, 'path': str(output)}
    assert service.list() == ({**receipt, 'path': str(output)},)
    assert (marker.read_bytes(), output.read_bytes()) == before

"""Recording callbacks keep the real PCM player reusable; no hardware claim."""
import wave

import pytest

from carr_library.audio.player import WavePlayer
from tests.audio.test_playback import player_fixture, wait
from tests.ui.test_recording_dialog import discovered, handlers, view


@pytest.mark.parametrize('previous_preview', [False, True])
def test_saved_take_remains_playable_after_repeated_capture(view, tmp_path, previous_preview):
    recorded = tmp_path / 'recorded.wav'
    samples = b'\x11\x00' * 24000
    with wave.open(str(recorded), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        stream.writeframes(samples)
    before = recorded.read_bytes()
    player = WavePlayer()
    player.native, devices = player_fixture()
    view.result['path'] = str(recorded)
    view.values['player'] = player
    view.handlers = handlers(view.values)
    discovered(view)
    view.progress.ready = view.parent.ready = True
    try:
        if previous_preview:
            player.play(recorded)
            wait(player.native, lambda status: status.state == 'playing')
        for _ in range(2):
            view.handlers.start()
            assert all(device.closed and not device.active for device in devices)
            view.executor.finish()
            assert view.values['status'].value.startswith('Saved and verified.')
            assert all(hold.closed for hold in view.progress.holds + view.parent.holds)
            # Listen to saved recording uses this same WavePlayer instance.
            # Its real PCMPlayer must admit another request after capture.
            player.play(view.result['path'])
            snapshot = wait(player.native, lambda status: status.state == 'playing')
            assert snapshot.path == str(recorded) and snapshot.sample_rate == 24000
            device = devices[-1]
            assert device.read_bytes > 0 and not device.closed
            assert b''.join(token.data for token in device.active) == samples[:device.read_bytes]
            assert recorded.read_bytes() == before
    finally:
        player.close()
    assert all(device.closed and not device.active for device in devices)

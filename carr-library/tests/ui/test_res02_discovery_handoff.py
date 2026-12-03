"""Actual reader worker/Stop/callback composition, without native device access."""
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.ui import live_reading


class Choice:
    def __init__(self):
        self.items = ['retained choice']
        self.selection = 0
        self.updates = []

    def SetItems(self, items):
        self.items = list(items)
        self.updates.append(self.items)

    def SetSelection(self, selection):
        self.selection = selection

    def GetSelection(self):
        return self.selection


@pytest.mark.parametrize('boundary', ['voices', 'devices', 'queued'])
def test_stop_discovery_discards_late_catalog(monkeypatch, tmp_path, boundary):
    entered, release = Event(), Event()
    callbacks = Queue()
    previous = Voice('fixture:old', 'Retained voice', ('en',), 'fixture')
    replacement = Voice('fixture:new', 'New voice', ('en',), 'fixture')

    def boundary_wait(at):
        if at == boundary:
            entered.set()
            assert release.wait(5), 'The real worker was not released.'

    class Engine:
        id = 'fixture'

        def voices(self, *, cancelled):
            boundary_wait('voices')
            return (replacement,)

    def devices():
        boundary_wait('devices')
        return (SimpleNamespace(id='fixture-output', name='Output'),)

    monkeypatch.setattr(live_reading, 'output_devices', devices)
    reader = object.__new__(live_reading.LiveReadingDialog)
    reader.root = tmp_path
    reader.guard = lambda: None
    reader.registry = VoiceRegistry((Engine(),))
    reader.registry._voices = (previous,)
    reader.cancelled = Event()
    reader.closed = reader.close_pending = reader.cleanup_pending = False
    reader.playing = reader.through_book = reader.auto_advance = reader.pause_requested = False
    reader.future = reader.session = reader.media_request = None
    reader.player = SimpleNamespace(native=object(), stop=lambda: None)
    reader.voice, reader.device = Choice(), Choice()
    reader.language = SimpleNamespace(GetValue=lambda: 'en')
    reader.language_voices = ()
    reader.voice_rows, reader.device_ids = [previous], [None]
    reader.wx = SimpleNamespace(CallAfter=callbacks.put, NOT_FOUND=-1)
    messages = []
    reader._say, reader._enable = messages.append, lambda: None
    reader.executor = ThreadPoolExecutor(max_workers=1)
    queued = None
    try:
        reader.reload()
        if boundary == 'queued':
            queued = callbacks.get(timeout=5)
        else:
            assert entered.wait(5), 'Discovery did not reach the requested boundary.'
        reader.stop()
        assert reader.cancelled.is_set() and reader.cleanup_pending
        release.set()
        (queued or callbacks.get(timeout=5))()
        assert reader.future is None and not reader.cleanup_pending
        assert reader.voice_rows == [previous]
        assert reader.voice.updates == [] and reader.device.updates == []
        assert messages[-1] == 'Reading stopped; the current source text is unchanged.'
        if boundary == 'voices':
            assert reader.registry._voices == (previous,)
    finally:
        release.set()
        reader.executor.shutdown(wait=True, cancel_futures=True)

"""Synthetic modal and deferred-worker regressions; no native wx or model inference."""
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_generation as generation


FULL = ['mode', 'engine', 'mood', 'manifest', 'fields', 'direction', 'target']
SOUND = ['mode', 'cue', 'fields', 'target']


class Harness:
    def __init__(self, monkeypatch, *, sound=False, engine=3, hook=None):
        self.sound, self.engine, self.hook = sound, engine, hook
        self.calls, self.jobs, self.messages, self.errors, self.renders = [], [], [], [], []
        self.broker_calls = []
        self.parent = SimpleNamespace(IsBeingDeleted=lambda: False)
        self.controller = SimpleNamespace(ffmpeg='original-ffmpeg', _resource_broker=self.broker)
        self.studio = SimpleNamespace(busy=False, closed=False, controller=self.controller,
            dialog=self.parent, cancelled=Event(), _run=self.run,
            _message=lambda *args, **kwargs: self.messages.append(args), _error=self.errors.append)
        self.studio.wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
                                         FileDialog=self.file_dialog)
        monkeypatch.setattr(generation, 'NativeDialogs', lambda: self)
        monkeypatch.setattr(generation, 'resolve_ffmpeg', lambda path: path)
        monkeypatch.setattr(generation, 'LocalModelManifest', SimpleNamespace(load=lambda *args, **kwargs:
                            SimpleNamespace(settings={'device': 'cpu'})))
        monkeypatch.setattr(generation, 'generation_request', lambda *args, **kwargs: object())
        monkeypatch.setattr(generation, 'render_music', self.render)
        monkeypatch.setattr(generation, 'render_sound_cue', self.render)

    def step(self, key):
        self.calls.append(key)
        if self.hook:
            self.hook(self, key)

    def choose(self, parent, title, label, choices):
        key, value = {'Generate local audio': ('mode', 1 if self.sound else 2),
            'Local music engine': ('engine', self.engine), 'Music mood': ('mood', 0),
            'Procedural sound cue': ('cue', 0)}[title]
        self.step(key)
        return value

    def fields(self, parent, title, fields):
        self.step('direction' if title == 'Music composition directions' else 'fields')
        return {key: value for key, label, value, multiline in fields}

    def file_dialog(self, parent, title, **kwargs):
        key = 'target' if title.startswith('Save') else 'manifest'
        def show():
            self.step(key)
            return 1
        return SimpleNamespace(ShowModal=show, Destroy=lambda: None,
                               GetPath=lambda: 'output.wav' if key == 'target' else 'manifest.json')

    def run(self, label, work, finished):
        self.jobs.append((work, finished))
        self.studio._job_token = object()
        return True

    def broker(self, *, cancelled):
        self.broker_calls.append(cancelled)
        @contextmanager
        def reserve(*args, **kwargs):
            yield SimpleNamespace(cancelled=cancelled)
        return SimpleNamespace(limits=object(), reserve=reserve)

    def render(self, target, **settings):
        self.renders.append((target, settings))
        return {'path': target, 'manifest': Path('recipe.json')}


@pytest.mark.parametrize('boundary', FULL)
@pytest.mark.parametrize('change', ['closed', 'busy', 'job', 'controller', 'parent', 'deleted', 'ffmpeg'])
def test_abandoned_music_modal_never_advances(monkeypatch, boundary, change):
    def hook(h, key):
        if key != boundary:
            return
        if change == 'closed': h.studio.closed = True
        elif change == 'busy': h.studio.busy = True
        elif change == 'job': h.studio._job_token = object()
        elif change == 'controller': h.studio.controller = SimpleNamespace(ffmpeg='different')
        elif change == 'parent': h.studio.dialog = object()
        elif change == 'deleted': h.parent.IsBeingDeleted = lambda: True
        else: h.controller.ffmpeg = 'different'
    h = Harness(monkeypatch, hook=hook)
    generation.show_generation(h.studio)
    assert h.calls == FULL[:FULL.index(boundary) + 1]
    assert not h.jobs and not h.errors and not h.renders
    assert getattr(h.studio, '_generation_intent', None) is None


@pytest.mark.parametrize('boundary', SOUND)
def test_sound_modal_does_not_outlive_original_job(monkeypatch, boundary):
    def hook(h, key):
        if key == boundary:
            h.studio._job_token = object()
    h = Harness(monkeypatch, sound=True, hook=hook)
    generation.show_generation(h.studio)
    assert h.calls == SOUND[:SOUND.index(boundary) + 1]
    assert not h.jobs


def test_nested_generation_is_not_admitted(monkeypatch):
    entered = False
    def hook(h, key):
        nonlocal entered
        if not entered:
            entered = True
            generation.show_generation(h.studio)
    h = Harness(monkeypatch, hook=hook)
    generation.show_generation(h.studio)
    assert h.calls == FULL
    assert len(h.jobs) == 1
    assert getattr(h.studio, '_generation_intent', None) is None


def test_stale_modal_error_does_not_overwrite_new_job(monkeypatch):
    def hook(h, key):
        h.studio._job_token = object()
        raise ValueError('old modal failure')
    h = Harness(monkeypatch, hook=hook)
    generation.show_generation(h.studio)
    assert not h.errors and not h.jobs


def test_current_error_releases_intent_and_allows_retry(monkeypatch):
    def hook(h, key):
        raise ValueError('current modal failure')
    h = Harness(monkeypatch, hook=hook)
    generation.show_generation(h.studio)
    assert str(h.errors[0]) == 'current modal failure'
    h.hook = None
    generation.show_generation(h.studio)
    assert len(h.jobs) == 1


@pytest.mark.parametrize('sound,engine', [(True,0), (False,0), (False,1), (False,2), (False,3)])
def test_live_request_dispatches_through_original_owner(monkeypatch, sound, engine):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    generation.show_generation(h.studio)
    assert len(h.jobs) == 1
    work, finished = h.jobs[0]
    original_event = h.studio.cancelled
    h.studio.cancelled = Event()
    h.studio.controller = SimpleNamespace(ffmpeg='foreign', _resource_broker=lambda **kwargs: pytest.fail('foreign broker'))
    result = work()
    assert h.broker_calls[0].__self__ is original_event
    assert h.renders[0][1]['ffmpeg'] == 'original-ffmpeg'
    finished(result)
    assert not h.messages


@pytest.mark.parametrize('sound,engine', [(True,0), (False,0), (False,1), (False,2), (False,3)])
def test_normal_routes_keep_completion_and_settings(monkeypatch, sound, engine):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    generation.show_generation(h.studio)
    work, finished = h.jobs[0]
    finished(work())
    assert len(h.messages) == 1 and not h.errors
    target, settings = h.renders[0]
    assert target == Path('output.wav') and settings['seed'] == 0
    if sound:
        assert settings['cue'] == generation.SOUND_CUES[0]
    else:
        assert settings['engine'] == generation.ENGINES[engine] and settings['tempo'] == 90


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('sound,engine,has_midi', [
    (True, 0, False), (False, 0, True), (False, 1, True),
    (False, 2, False), (False, 3, False),
])
def test_completion_announces_actual_midi_companion(monkeypatch, sound, engine, has_midi, language):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    h.studio.parent = SimpleNamespace(ui_language=language)
    # The existing synthetic harness dispatches on the English title; reverse
    # only these known captions, leaving all file paths and result text intact.
    captions = ('Generate local audio', 'Local music engine', 'Music mood',
                'Procedural sound cue', 'Music composition directions',
                'Choose an already reviewed local music asset manifest',
                'Save generated audio to a new WAV')
    reverse = {generation.studio_text(language, title): title for title in captions}
    choose, fields, file_dialog = h.choose, h.fields, h.file_dialog
    h.choose = lambda parent, title, label, choices: choose(parent, reverse.get(title, title), label, choices)
    h.fields = lambda parent, title, specs: fields(parent, reverse.get(title, title), specs)
    h.studio.wx.FileDialog = lambda parent, title, **kwargs: file_dialog(parent, reverse.get(title, title), **kwargs)
    generation.show_generation(h.studio)
    work, finished = h.jobs[0]
    result = work()
    midi = Path('партитура #1.mid')
    if not sound:
        result['midi'] = midi if has_midi else None
    finished(result)
    assert len(h.messages) == 1 and not h.errors
    message = h.messages[0][0]
    assert str(result['path']) in message and str(result['manifest']) in message
    label = 'Оригінальна партитура MIDI: ' if language == 'uk' else 'Original MIDI score: '
    assert (label + str(midi) in message) is has_midi
    assert (('Відкрийте WAV' if language == 'uk' else 'Open the WAV in Playback') in message)


@pytest.mark.parametrize('boundary,raw', [
    ('target', 'output.wav/.'), ('target', 'output.wav/'),
    ('target', 'output.wav/..'), ('target', 'output.wav\\.'),
    ('target', 'output.wav\\'), ('target', 'CON.wav'),
    ('target', 'out.wav:stream'),
    ('manifest', 'manifest.json/.'), ('manifest', 'manifest.json/'),
    ('manifest', 'manifest.json/..'), ('manifest', 'manifest.json\\.'),
    ('manifest', 'manifest.json\\'),
    ('target', 'PRN.wav'), ('manifest', 'aux.json'),
    ('target', 'NUL.wav'), ('manifest', 'CONIN$.json'),
    ('target', 'CONOUT$.wav'), ('target', 'COM1.wav'),
    ('manifest', 'lpt9.json'), ('target', 'COM¹.wav'),
    ('manifest', 'LPT².json'), ('target', 'LPT³.wav'),
    ('target', 'out.wav.'), ('target', 'out.wav '),
    ('manifest', 'manifest.json\t'), ('target', 'out?.wav'),
    ('target', 'out*.wav'), ('target', 'out|.wav'),
    ('target', 'out".wav'), ('target', 'out<.wav'),
    ('target', 'out>.wav'), ('target', 'out\x00.wav'),
    ('target', 'out\ud800.wav'),
])
def test_raw_generation_picker_refuses_ambiguous_terminal_name(monkeypatch, boundary, raw):
    h = Harness(monkeypatch)
    original = h.studio.wx.FileDialog
    destroyed = []
    def picker(parent, title, **kwargs):
        dialog = original(parent, title, **kwargs)
        key = 'target' if title.startswith('Save') else 'manifest'
        if key == boundary:
            dialog.GetPath = lambda: raw
            dialog.Destroy = lambda: destroyed.append(key)
        return dialog
    h.studio.wx.FileDialog = picker
    generation.show_generation(h.studio)
    assert h.calls == FULL[:FULL.index(boundary) + 1]
    assert not h.jobs and not h.renders and not h.broker_calls
    assert len(h.errors) == 1 and isinstance(h.errors[0], ValueError)
    assert destroyed == [boundary]
    assert getattr(h.studio, '_generation_intent', None) is None
    h.studio.wx.FileDialog = original
    h.calls.clear()
    generation.show_generation(h.studio)
    assert h.calls == FULL and len(h.jobs) == 1


@pytest.mark.parametrize('sound,engine', [(True,0), (False,0), (False,1), (False,2), (False,3)])
def test_generation_picker_preserves_valid_unicode_destination(monkeypatch, sound, engine):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    original = h.studio.wx.FileDialog
    raw = 'партитура #1.wav'
    def picker(parent, title, **kwargs):
        dialog = original(parent, title, **kwargs)
        if title.startswith('Save'):
            dialog.GetPath = lambda: raw
        return dialog
    h.studio.wx.FileDialog = picker
    generation.show_generation(h.studio)
    assert not h.errors and len(h.jobs) == 1
    work, finished = h.jobs[0]
    finished(work())
    assert h.renders[0][0] == Path(raw)
    assert len(h.messages) == 1


# Deferred workers must observe the original cancellation token before loading
# a reviewed manifest or entering another resource boundary. A revoked lease
# can also cancel independently of the original Event.
DEFERRED_ROUTES = [(True, 0), (False, 0), (False, 1), (False, 2), (False, 3)]
DEFERRED_CANCEL_CASES = [(sound, engine, boundary)
                         for sound, engine in DEFERRED_ROUTES
                         for boundary in ('pre', 'broker', 'admission', 'lease')]
DEFERRED_CANCEL_CASES += [(False, engine, 'manifest') for engine in (1, 2, 3)]


@pytest.mark.parametrize('sound,engine,boundary', DEFERRED_CANCEL_CASES)
def test_deferred_generation_observes_cancellation_at_admission(monkeypatch, sound, engine, boundary):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    stopped = h.studio.cancelled
    calls = []

    def hit(label):
        calls.append(label)
        if label == boundary and label != 'lease':
            stopped.set()

    def load(*args, **kwargs):
        hit('manifest')
        return SimpleNamespace(settings={'device': 'cpu'})

    def request(*args, **kwargs):
        hit('admission')
        return object()

    @contextmanager
    def reserve(*args, **kwargs):
        hit('lease')
        try:
            yield SimpleNamespace(cancelled=lambda: stopped.is_set() or boundary == 'lease')
        finally:
            calls.append('release')

    def broker(**kwargs):
        hit('broker')
        return SimpleNamespace(limits=object(), reserve=reserve)

    monkeypatch.setattr(generation, 'LocalModelManifest', SimpleNamespace(load=load))
    monkeypatch.setattr(generation, 'generation_request', request)
    h.controller._resource_broker = broker
    generation.show_generation(h.studio)
    assert len(h.jobs) == 1
    work, _ = h.jobs[0]
    if boundary == 'pre':
        stopped.set()
    with pytest.raises(InterruptedError, match='Local audio generation cancelled'):
        work()
    assert not h.renders
    if boundary == 'pre':
        assert calls == []
    else:
        expected = (['manifest'] if not sound and engine else []) + ['broker', 'admission', 'lease']
        expected = expected[:expected.index(boundary) + 1]
        if boundary == 'lease':
            expected.append('release')
            assert not stopped.is_set()
        assert calls == expected

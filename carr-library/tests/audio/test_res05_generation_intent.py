"""Synthetic modal and deferred-worker regressions; no native wx or model inference."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_generation as generation
from carr_library.runtime_settings import EngineProfile, ProfileSnapshot


FULL = ['mode', 'engine', 'mood', 'manifest', 'fields', 'direction', 'target']
SOUND = ['mode', 'cue', 'fields', 'target']


class Harness:
    def __init__(self, monkeypatch, *, sound=False, engine=3, hook=None):
        self.sound, self.engine, self.hook = sound, engine, hook
        self.calls, self.jobs, self.messages, self.errors, self.renders = [], [], [], [], []
        self.broker_calls = []
        self.parent = SimpleNamespace(IsBeingDeleted=lambda: False)
        self.controller = SimpleNamespace(ffmpeg='original-ffmpeg', private_root=Path('original-library'),
                                          _resource_broker=self.broker)
        self.profile_store = SimpleNamespace(snapshot=lambda: ProfileSnapshot((), None))
        self.studio = SimpleNamespace(busy=False, closed=False, controller=self.controller,
            dialog=self.parent, cancelled=Event(), _run=self.run,
            _message=lambda *args, **kwargs: self.messages.append(args), _error=self.errors.append)
        self.studio.wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
                                         FileDialog=self.file_dialog)
        monkeypatch.setattr(generation, 'NativeDialogs', lambda: self)
        monkeypatch.setattr(generation, 'EngineProfileStore', lambda root: self.profile_store)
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
@pytest.mark.parametrize('change', ['closed', 'busy', 'job', 'controller', 'parent', 'deleted', 'ffmpeg', 'library'])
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
        elif change == 'ffmpeg': h.controller.ffmpeg = 'different'
        else: h.controller.private_root = Path('different-library')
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


class SavedProfiles:
    """A registry boundary double; it performs no model or native execution."""
    def __init__(self, profiles):
        self.profiles = tuple(profiles)
        self.admissions = []
        self.before_admit = None
        self.manifest = SimpleNamespace(settings={'device': 'cpu'}, manifest_sha256='a' * 64)

    def snapshot(self):
        return ProfileSnapshot(tuple(self.profiles), 'b' * 64)

    def admit(self, identity, *, engine, cancelled):
        self.admissions.append((identity, engine, cancelled))
        if self.before_admit is not None:
            self.before_admit()
        if cancelled():
            raise InterruptedError('cancelled admission')
        return SimpleNamespace(manifest=self.manifest)


def saved_profile(h, monkeypatch, *, selection=0):
    profile = EngineProfile('1' * 32, 'Музика {оригінальна}', 'musicgen',
                            str(Path('saved-model.json').absolute()), 'a' * 64, True)
    store = SavedProfiles((profile,))
    h.profile_store = store
    h.profile_choices, h.profile_loads = [], []
    previous = h.choose

    def choose(parent, title, label, choices):
        if title == 'Local music profile':
            h.profile_choices.append((title, label, tuple(choices)))
            h.step('profile')
            return selection
        return previous(parent, title, label, choices)

    def load(path, *, engine, expected_sha256=None):
        h.profile_loads.append((path, engine, expected_sha256))
        return SimpleNamespace(settings={'device': 'cpu'}, manifest_sha256='a' * 64)

    h.choose = choose
    monkeypatch.setattr(generation, 'LocalModelManifest', SimpleNamespace(load=load))
    return profile, store


def test_saved_music_profile_uses_name_and_admits_only_inside_reservation(monkeypatch):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    assert not h.errors and len(h.jobs) == 1
    assert h.calls == ['mode', 'engine', 'mood', 'profile', 'fields', 'direction', 'target']
    assert h.profile_choices[0][2] == (profile.name, 'Choose another reviewed installation...')
    assert not h.profile_loads and not store.admissions and not h.broker_calls
    reserved = {'active': False}
    original_broker = h.controller._resource_broker
    original_admit = store.admit

    def broker(*, cancelled):
        original = original_broker(cancelled=cancelled)
        @contextmanager
        def reserve(*args, **kwargs):
            with original.reserve(*args, **kwargs) as lease:
                reserved['active'] = True
                try:
                    yield lease
                finally:
                    reserved['active'] = False
        return SimpleNamespace(limits=original.limits, reserve=reserve)

    def admit(*args, **kwargs):
        assert reserved['active']
        return original_admit(*args, **kwargs)

    h.controller._resource_broker = broker
    store.admit = admit
    h.jobs[0][0]()
    assert h.profile_loads == [(Path(profile.manifest_path), 'musicgen', profile.manifest_sha256)]
    assert h.renders[0][1]['manifest'] is store.manifest
    assert store.admissions[0][0:2] == (profile.id, 'musicgen')
    assert store.admissions[0][2].__self__ is h.studio.cancelled


@pytest.mark.parametrize('change', ['disabled', 'different_engine'])
def test_only_enabled_matching_profiles_are_offered(monkeypatch, change):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    store.profiles = (replace(profile, enabled=False) if change == 'disabled'
                      else replace(profile, engine='ace-step'),)
    generation.show_generation(h.studio)
    assert h.calls == FULL and not h.profile_choices
    h.jobs[0][0]()
    assert not store.admissions
    assert h.profile_loads == [(Path('manifest.json'), 'musicgen', None)]


def test_manual_reviewed_installation_remains_an_explicit_choice(monkeypatch):
    h = Harness(monkeypatch, engine=2)
    _, store = saved_profile(h, monkeypatch, selection=1)
    generation.show_generation(h.studio)
    assert h.calls == ['mode', 'engine', 'mood', 'profile', 'manifest', 'fields', 'direction', 'target']
    h.jobs[0][0]()
    assert not store.admissions
    assert h.profile_loads == [(Path('manifest.json'), 'musicgen', None)]


def test_cancel_saved_profile_does_not_open_further_dialogs_or_dispatch(monkeypatch):
    h = Harness(monkeypatch, engine=2)
    _, store = saved_profile(h, monkeypatch, selection=None)
    generation.show_generation(h.studio)
    assert h.calls == ['mode', 'engine', 'mood', 'profile']
    assert not h.jobs and not h.errors and not store.admissions


@pytest.mark.parametrize('selected', [-1, 2, True])
def test_invalid_profile_selection_does_not_dispatch(monkeypatch, selected):
    h = Harness(monkeypatch, engine=2)
    _, store = saved_profile(h, monkeypatch, selection=selected)
    generation.show_generation(h.studio)
    assert len(h.errors) == 1 and not h.jobs and not store.admissions


@pytest.mark.parametrize('change', ['removed', 'disabled', 'renamed', 'manifest', 'digest'])
def test_saved_profile_change_before_worker_is_rejected(monkeypatch, change):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    if change == 'removed':
        store.profiles = ()
    else:
        updates = {'disabled': {'enabled': False}, 'renamed': {'name': 'Another name'},
                   'manifest': {'manifest_path': str(Path('other.json').absolute())},
                   'digest': {'manifest_sha256': 'c' * 64}}
        store.profiles = (replace(profile, **updates[change]),)
    with pytest.raises(ValueError, match='changed'):
        h.jobs[0][0]()
    assert not h.renders and not store.admissions and not h.broker_calls


@pytest.mark.parametrize('change', ['library', 'profile'])
def test_selection_change_while_waiting_for_resources_is_rejected(monkeypatch, change):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    @contextmanager
    def reserve(*args, **kwargs):
        if change == 'library':
            h.controller.private_root = Path('different-library')
        else:
            store.profiles = (replace(profile, enabled=False),)
        yield SimpleNamespace(cancelled=h.studio.cancelled.is_set)
    h.controller._resource_broker = lambda **kwargs: SimpleNamespace(limits=object(), reserve=reserve)
    with pytest.raises(ValueError, match='changed'):
        h.jobs[0][0]()
    assert not store.admissions and not h.renders


@pytest.mark.parametrize('change', ['library', 'profile', 'admitted_digest'])
def test_selection_is_rechecked_after_full_profile_admission(monkeypatch, change):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    def change_during_admission():
        if change == 'library':
            h.controller.private_root = Path('different-library')
        elif change == 'profile':
            store.profiles = (replace(profile, enabled=False),)
        else:
            store.manifest.manifest_sha256 = 'c' * 64
    store.before_admit = change_during_admission
    with pytest.raises(ValueError, match='changed'):
        h.jobs[0][0]()
    assert len(store.admissions) == 1 and not h.renders


def test_saved_profile_admission_uses_the_captured_cancellation(monkeypatch):
    h = Harness(monkeypatch, engine=2)
    _, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    original = h.studio.cancelled
    h.studio.cancelled = Event()
    original.set()
    with pytest.raises(InterruptedError, match='cancelled'):
        h.jobs[0][0]()
    assert store.admissions[0][2].__self__ is original
    assert not h.renders


def test_library_change_before_deferred_worker_is_rejected(monkeypatch):
    h = Harness(monkeypatch, engine=2)
    _, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    h.controller.private_root = Path('different-library')
    with pytest.raises(ValueError, match='changed'):
        h.jobs[0][0]()
    assert not store.admissions and not h.renders and not h.broker_calls


@pytest.mark.parametrize('change', ['closed', 'busy', 'job', 'controller', 'parent', 'deleted', 'ffmpeg', 'library'])
def test_saved_profile_picker_cannot_outlive_its_original_intent(monkeypatch, change):
    def hook(h, key):
        if key != 'profile':
            return
        if change == 'closed': h.studio.closed = True
        elif change == 'busy': h.studio.busy = True
        elif change == 'job': h.studio._job_token = object()
        elif change == 'controller': h.studio.controller = SimpleNamespace(ffmpeg='different')
        elif change == 'parent': h.studio.dialog = object()
        elif change == 'deleted': h.parent.IsBeingDeleted = lambda: True
        elif change == 'ffmpeg': h.controller.ffmpeg = 'different'
        else: h.controller.private_root = Path('different-library')
    h = Harness(monkeypatch, engine=2, hook=hook)
    _, store = saved_profile(h, monkeypatch)
    generation.show_generation(h.studio)
    assert h.calls == ['mode', 'engine', 'mood', 'profile']
    assert not h.jobs and not h.errors and not store.admissions


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_saved_profile_caption_is_localized_but_its_name_is_literal(monkeypatch, language):
    h = Harness(monkeypatch, engine=2)
    profile, store = saved_profile(h, monkeypatch)
    h.studio.parent = SimpleNamespace(ui_language=language)
    captions = ('Generate local audio', 'Local music engine', 'Music mood',
                'Music composition directions', 'Local music profile',
                'Save generated audio to a new WAV')
    reverse = {generation.studio_text(language, value): value for value in captions}
    choose, fields, picker = h.choose, h.fields, h.studio.wx.FileDialog
    observed = []
    def translated_choose(parent, title, label, choices):
        observed.append((title, label, tuple(choices)))
        return choose(parent, reverse.get(title, title), label, choices)
    h.choose = translated_choose
    h.fields = lambda parent, title, specs: fields(parent, reverse.get(title, title), specs)
    h.studio.wx.FileDialog = lambda parent, title, **kwargs: picker(
        parent, reverse.get(title, title), **kwargs)
    generation.show_generation(h.studio)
    assert not h.errors and len(h.jobs) == 1
    title, label, choices = observed[-1]
    assert title == ('Профіль локальної музики' if language == 'uk' else 'Local music profile')
    assert label == ('Виберіть збережений профіль локальної музики.' if language == 'uk'
                     else 'Choose a saved local music profile.')
    assert choices == (profile.name, 'Вибрати інше перевірене встановлення...' if language == 'uk'
                       else 'Choose another reviewed installation...')
    h.jobs[0][0]()
    assert h.renders[0][1]['manifest'] is store.manifest

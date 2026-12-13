"""Synthetic modal and deferred-worker regressions; no native wx or model inference."""
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_generation as generation
from carr_library.operations import ResourceLimits


FULL = ['mode', 'engine', 'mood', 'manifest', 'fields', 'direction', 'target']
SOUND = ['mode', 'cue', 'fields', 'target']


class Harness:
    def __init__(self, monkeypatch, *, sound=False, engine=3, hook=None):
        self.sound, self.engine, self.hook = sound, engine, hook
        self.calls, self.jobs, self.messages, self.errors, self.renders = [], [], [], [], []
        self.broker_calls = []
        self.limits = ResourceLimits()
        self.parent = SimpleNamespace(IsBeingDeleted=lambda: False)
        self.controller = SimpleNamespace(ffmpeg='original-ffmpeg', _resource_broker=self.broker)
        self.studio = SimpleNamespace(busy=False, closed=False, controller=self.controller,
            dialog=self.parent, cancelled=Event(), _run=self.run,
            _message=lambda *args, **kwargs: self.messages.append(args), _error=self.errors.append)
        self.studio.wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
                                         FileDialog=self.file_dialog)
        monkeypatch.setattr(generation, 'NativeDialogs', lambda: self)
        monkeypatch.setattr(generation, 'resolve_ffmpeg', lambda path: path)
        monkeypatch.setattr(generation, 'digest_file', lambda *args, **kwargs: 'a' * 64, raising=False)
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
        return SimpleNamespace(limits=self.limits, reserve=reserve)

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
        return SimpleNamespace(limits=ResourceLimits(), reserve=reserve)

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


# The manual route must reserve the real cue format, not a four-copy music
# estimate, and must preserve the shared broker's memory/device policy.
@pytest.mark.parametrize('cue', generation.SOUND_CUES)
@pytest.mark.parametrize('seconds', [.01, 1.234567, 600])
def test_res05_sound_admission_matches_renderer_geometry(tmp_path, cue, seconds):
    from carr_library.operations.admission import generation_request
    from carr_library.operations.models import ResourceLimits
    from carr_library.audio.music import _sound_cue_frames
    limits = ResourceLimits()
    request = generation_request(seconds, tmp_path, limits, sound_cue=(cue, 0))
    assert request.disk_bytes == 2 * _sound_cue_frames(cue, seconds, 0) + 32 * 1024**2
    assert request.disk_path == tmp_path
    assert request.cpu_slots == 1 and request.memory_bytes == limits.memory_bytes
    assert request.gpu_device is None and request.gpu_memory_bytes == 0


@pytest.mark.parametrize('seconds,cue,seed', [
    (.009, 'door', 0), (600.001, 'door', 0), (1, 'unknown', 0),
    (1, 'door', -1), (1, 'door', 2**31), (1, 'door', True),
])
def test_res05_sound_admission_rejects_invalid_renderer_inputs(tmp_path, seconds, cue, seed):
    from carr_library.operations.admission import generation_request
    from carr_library.operations.models import ResourceLimits
    with pytest.raises(ValueError):
        generation_request(seconds, tmp_path, ResourceLimits(), sound_cue=(cue, seed))


@pytest.mark.parametrize('sound,engine', DEFERRED_ROUTES)
def test_res05_manual_route_preserves_cue_admission_identity(monkeypatch, sound, engine):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    observed = []
    def request(seconds, root, limits, **kwargs):
        observed.append((seconds, root, kwargs))
        return object()
    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    work, _ = h.jobs[0]
    work()
    assert len(observed) == 1
    seconds, root, options = observed[0]
    assert root == Path('.')
    assert seconds == (1 if sound else 15)
    assert options['sound_cue'] == (('door', 0) if sound else None)
    assert options['music_device'] == ('cpu' if not sound and engine in (2, 3) else None)
    assert len(h.renders) == 1


def test_res05_music_admission_retains_existing_budget_and_gpu_policy(tmp_path, monkeypatch):
    from carr_library.operations.admission import generation_request, GPU_REMAPPING
    from carr_library.operations.models import ResourceLimits
    for name in GPU_REMAPPING:
        monkeypatch.delenv(name, raising=False)
    limits = ResourceLimits(gpu_devices=(('cuda:0', 1024),))
    request = generation_request(600, tmp_path, limits, music_device='cuda')
    assert request.disk_bytes == 600 * 48000 * 2 * 4 + 32 * 1024**2
    assert request.gpu_device == 'cuda:0' and request.gpu_memory_bytes == 1024
    with pytest.raises(ValueError, match='without a music device'):
        generation_request(1, tmp_path, limits, music_device='cuda', sound_cue=('door', 0))


def test_res05_maximum_cue_fits_a_declared_budget_that_rejects_music(tmp_path):
    from carr_library.operations.models import ResourceLimits
    from carr_library.operations.admission import generation_request
    # A 600-second cue needs 28.8 MB PCM plus 32 MiB headroom.
    # Preserve the broker's own minimum free disk check; only the declared
    # allowance differs from its default policy.
    limits = ResourceLimits(disk_bytes=70 * 1024**2)
    # Request geometry is compared directly to the configured capacity;
    # no actual free-space claim or native render is implied by this test.
    sound = generation_request(600, tmp_path, limits, sound_cue=('noise', 0))
    music = generation_request(600, tmp_path, limits)
    assert sound.disk_bytes <= limits.disk_bytes < music.disk_bytes


def test_res05_maximum_cue_real_broker_and_ffmpeg(tmp_path):
    import wave
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceUnavailable
    from carr_library.operations.admission import generation_request
    from carr_library.audio.music import render_sound_cue
    from carr_library.audio.runtime import resolve_ffmpeg
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Actual local sound cue qualification requires FFmpeg.')
    limits = ResourceLimits(disk_bytes=70 * 1024**2)
    broker = ResourceBroker.for_app(tmp_path, limits=limits)
    old = generation_request(600, tmp_path, limits)
    with pytest.raises(ResourceUnavailable, match='disk_bytes'):
        with broker.reserve(old, operation_id='res05-old-music-estimate'):
            pytest.fail('A music-sized reservation exceeded the saved policy.')
    assert broker.snapshot()['leases'] == []
    request = generation_request(600, tmp_path, limits, sound_cue=('noise', 0))
    target = tmp_path / '600-second-cue.wav'
    with broker.reserve(request, operation_id='res05-actual-cue') as lease:
        assert broker.snapshot()['usage']['disk_bytes'] == request.disk_bytes
        result = render_sound_cue(target, cue='noise', duration=600, seed=0,
                                  ffmpeg=Path(binary).resolve(), cancelled=lease.cancelled)
        assert not lease.cancelled()
        assert result['path'] == target
        assert target.stat().st_size <= request.disk_bytes
        with wave.open(str(target), 'rb') as audio:
            assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(),
                    audio.getsampwidth()) == (14_400_000, 24000, 1, 2)
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('credit', [-2, 1, True, 96002, '2'])
def test_res05_invalid_procedural_resume_credit_refused(tmp_path, credit):
    from carr_library.operations.admission import generation_request
    from carr_library.operations.models import ResourceLimits
    with pytest.raises(ValueError, match='resume disk credit'):
        generation_request(1, tmp_path, ResourceLimits(), resume_pcm_bytes=credit)


@pytest.mark.parametrize('options', [{'sound_cue': ('door', 0)}, {'music_device': 'cpu'}])
def test_res05_other_engines_cannot_receive_procedural_credit(tmp_path, options):
    from carr_library.operations.admission import generation_request
    from carr_library.operations.models import ResourceLimits
    with pytest.raises(ValueError, match='resume disk credit'):
        generation_request(1, tmp_path, ResourceLimits(), resume_pcm_bytes=2, **options)


def test_res05_huge_integer_duration_rejected_as_value_error(tmp_path):
    from carr_library.operations.admission import generation_request
    from carr_library.operations.models import ResourceLimits
    with pytest.raises(ValueError, match='positive finite'):
        generation_request(10**400, tmp_path, ResourceLimits())


def test_res05_manual_resume_credit_reaches_broker_and_renderer(monkeypatch):
    h = Harness(monkeypatch, engine=0)
    chunks = ((0, 'a' * 64),)
    seen = []
    def inspect(target, **kwargs):
        assert target == Path('output.wav')
        assert kwargs['duration'] == 15
        seen.append('preflight')
        return 96000, chunks
    def request(seconds, root, limits, **kwargs):
        assert kwargs['resume_pcm_bytes'] == 96000
        assert kwargs['sound_cue'] is None and kwargs['music_device'] is None
        seen.append('admission')
        return object()
    monkeypatch.setattr(generation, 'procedural_resume_admission', inspect)
    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    work, _ = h.jobs[0]
    work()
    assert seen == ['preflight', 'admission']
    assert h.renders[0][1]['resume_chunks'] == chunks



def test_res05_manual_fluidsynth_resume_credit_reaches_broker_and_renderer(monkeypatch):
    h = Harness(monkeypatch, engine=1)
    chunks = ((0, 'a' * 64),)
    seen = []
    def inspect(target, **kwargs):
        assert target == Path('output.wav')
        assert kwargs['duration'] == 15
        assert kwargs['manifest'].settings == {'device': 'cpu'}
        seen.append('preflight')
        return 96000, chunks
    def request(seconds, root, limits, **kwargs):
        assert kwargs['resume_pcm_bytes'] == 96000
        assert kwargs['sound_cue'] is None and kwargs['music_device'] is None
        seen.append('admission')
        return object()
    monkeypatch.setattr(generation, 'fluidsynth_resume_admission', inspect)
    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    work, _ = h.jobs[0]
    work()
    assert seen == ['preflight', 'admission']
    assert h.renders[0][1]['resume_chunks'] == chunks


@pytest.mark.parametrize('engine', ['musicgen', 'ace-step'])
@pytest.mark.parametrize('device', ['cpu', 'cuda'])
def test_res05_neural_resume_credit_preserves_resource_device(tmp_path, monkeypatch, engine, device):
    from carr_library.operations.admission import generation_request, GPU_REMAPPING
    from carr_library.operations.models import ResourceLimits
    for name in GPU_REMAPPING:
        monkeypatch.delenv(name, raising=False)
    limits = ResourceLimits(gpu_devices=(('cuda:0', 1024),))
    full = generation_request(30, tmp_path, limits, music_device=device)
    reduced = generation_request(30, tmp_path, limits, music_device=device,
                                 resume_pcm_bytes=96000, resume_engine=engine)
    assert reduced.disk_bytes == full.disk_bytes - 96000
    assert (reduced.gpu_device, reduced.gpu_memory_bytes, reduced.memory_bytes, reduced.cpu_slots) == (
        full.gpu_device, full.gpu_memory_bytes, full.memory_bytes, full.cpu_slots)


@pytest.mark.parametrize('engine', [2, 3])
def test_res05_neural_manual_resume_credit_reaches_broker_and_renderer(monkeypatch, engine):
    h = Harness(monkeypatch, engine=engine)
    chunks = ((0, 'a' * 64),)
    seen = []
    def inspect(target, **kwargs):
        assert target == Path('output.wav')
        assert kwargs['duration'] == 15
        assert kwargs['engine'] == generation.ENGINES[engine]
        assert kwargs['description'] == ''
        assert kwargs['manifest'].settings == {'device': 'cpu'}
        seen.append('preflight')
        return 96000, chunks
    def request(seconds, root, limits, **kwargs):
        assert kwargs['resume_pcm_bytes'] == 96000
        assert kwargs['resume_engine'] == generation.ENGINES[engine]
        assert kwargs['music_device'] == 'cpu'
        assert kwargs['sound_cue'] is None
        seen.append('admission')
        return object()
    monkeypatch.setattr(generation, 'neural_resume_admission', inspect)
    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    work, _ = h.jobs[0]
    work()
    assert seen == ['preflight', 'admission']
    assert h.renders[0][1]['resume_chunks'] == chunks


@pytest.mark.parametrize('sound,engine,boundary', [
    (True, 0, 'target'), (False, 0, 'target'),
    (False, 1, 'manifest'), (False, 1, 'target'),
    (False, 2, 'manifest'), (False, 2, 'target'),
    (False, 3, 'manifest'), (False, 3, 'target'),
])
@pytest.mark.parametrize('phase', ['construct', 'read'])
@pytest.mark.parametrize('change', ['job', 'parent', 'busy', 'closed', 'ffmpeg'])
def test_picker_revoked_during_construction_or_path_read(monkeypatch, sound, engine, boundary, phase, change):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    original = h.studio.wx.FileDialog
    observed = []

    def revoke():
        if change == 'job':
            h.studio._job_token = object()
        elif change == 'parent':
            h.studio.dialog = object()
        elif change == 'busy':
            h.studio.busy = True
        elif change == 'closed':
            h.studio.closed = True
        else:
            h.controller.ffmpeg = 'different'

    def picker(parent, title, **kwargs):
        dialog = original(parent, title, **kwargs)
        key = 'target' if title.startswith('Save') else 'manifest'
        if key != boundary:
            return dialog
        show, read = dialog.ShowModal, dialog.GetPath
        def observed_show():
            observed.append('show')
            return show()
        def observed_read():
            observed.append('read')
            if phase == 'read':
                revoke()
            return read()
        dialog.ShowModal = observed_show
        dialog.GetPath = observed_read
        dialog.Destroy = lambda: observed.append('destroy')
        if phase == 'construct':
            revoke()
        return dialog

    validate = generation.filename_component
    def validate_path(value):
        if (phase == 'read' and value == ('output.wav' if boundary == 'target' else 'manifest.json')):
            observed.append('validate-stale')
        return validate(value)
    monkeypatch.setattr(generation, 'filename_component', validate_path)
    h.studio.wx.FileDialog = picker
    generation.show_generation(h.studio)
    assert observed == (['destroy'] if phase == 'construct' else ['show', 'read', 'destroy'])
    assert not h.jobs and not h.errors and not h.renders and not h.broker_calls
    assert getattr(h.studio, '_generation_intent', None) is None


@pytest.mark.parametrize('language,expected', [
    ('en', ('Procedural score and MIDI', 'FluidSynth and SoundFont',
            'MusicGen (audio-context continuation)',
            'ACE-Step 1.5 (independent or audio-context sections, per manifest)')),
    ('uk', ('Процедурна партитура й MIDI', 'FluidSynth і SoundFont',
            'MusicGen (продовження з аудіоконтекстом)',
            'ACE-Step 1.5 (незалежні частини або продовження з аудіоконтекстом, за маніфестом)')),
])
def test_manual_engine_choices_distinguish_neural_continuity(monkeypatch, language, expected):
    h = Harness(monkeypatch)
    h.studio.parent = SimpleNamespace(ui_language=language)
    observed = []
    def choose(parent, title, label, choices):
        if title == generation.studio_text(language, 'Generate local audio'):
            return 0
        assert title == generation.studio_text(language, 'Local music engine')
        observed.append(tuple(choices))
        return None  # The user may cancel before choosing any manifest or destination.
    h.choose = choose
    generation.show_generation(h.studio)
    assert observed == [expected]
    assert generation.ENGINES == ('procedural', 'fluidsynth', 'musicgen', 'ace-step')
    assert not h.jobs and not h.renders and not h.errors
    assert getattr(h.studio, '_generation_intent', None) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('sound,engine', [(True,0), (False,0), (False,1), (False,2), (False,3)])
def test_seed_label_matches_selected_engine(monkeypatch, language, sound, engine):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    h.studio.parent = SimpleNamespace(ui_language=language)
    captions = ('Generate local audio', 'Local music engine', 'Music mood',
                'Procedural sound cue', 'Choose an already reviewed local music asset manifest')
    reverse = {generation.studio_text(language, title): title for title in captions}
    choose, file_dialog = h.choose, h.file_dialog
    h.choose = lambda parent, title, label, choices: choose(parent, reverse.get(title, title), label, choices)
    h.studio.wx.FileDialog = lambda parent, title, **kwargs: file_dialog(parent, reverse.get(title, title), **kwargs)
    observed = []
    def fields(parent, title, specs):
        observed.extend(label for key, label, default, multiline in specs if key == 'seed')
        return None
    h.fields = fields
    generation.show_generation(h.studio)
    if not sound and engine in (2, 3):
        expected = ('Початкове число нейромоделі (31-бітове перетворення; повторюваність залежить від середовища)'
                    if language == 'uk' else 'Neural seed (31-bit worker mapping; repeatability varies)')
    else:
        expected = ('Початкове число для відтворюваної генерації (seed)'
                    if language == 'uk' else 'Seed for reproducible generation')
    assert observed == [expected]
    assert not h.jobs and not h.errors and not h.renders


@pytest.mark.parametrize('engine', [1, 2, 3])
@pytest.mark.parametrize('boundary', ['fields', 'direction', 'target', 'queued', 'unchanged'])
def test_res05_reviewed_manifest_bytes_survive_manual_dialogs_and_queue(monkeypatch, tmp_path, engine, boundary):
    import hashlib
    import json
    import os
    from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError, digest_file

    monkeypatch.chdir(tmp_path)
    manifest_path = tmp_path / 'manifest.json'
    data = {
        'schema_version': 1, 'engine': generation.ENGINES[engine],
        'model_id': 'original', 'revision': 'a' * 40, 'license': 'test-only',
        'files': {'fixture.bin': 'b' * 64}, 'settings': {'device': 'cpu'},
        'license_accepted': True, 'trusted_weights': True,
    }
    original = json.dumps(data, sort_keys=True).encode()
    replacement = json.dumps({**data, 'model_id': 'replaced'}, sort_keys=True).encode()
    assert len(original) == len(replacement) and original != replacement
    manifest_path.write_bytes(original)

    def replace_bytes():
        before = manifest_path.stat()
        manifest_path.write_bytes(replacement)
        os.utime(manifest_path, ns=(before.st_atime_ns, before.st_mtime_ns))

    def hook(h, key):
        if key == boundary:
            replace_bytes()

    h = Harness(monkeypatch, engine=engine, hook=hook)
    monkeypatch.setattr(generation, 'LocalModelManifest', LocalModelManifest)
    monkeypatch.setattr(generation, 'digest_file', digest_file, raising=False)
    monkeypatch.setattr(generation, 'fluidsynth_resume_admission', lambda *a, **kw: (0, ()))
    monkeypatch.setattr(generation, 'neural_resume_admission', lambda *a, **kw: (0, ()))
    generation.show_generation(h.studio)
    assert not h.errors and len(h.jobs) == 1
    work, _ = h.jobs[0]
    if boundary == 'queued':
        replace_bytes()
    if boundary != 'unchanged':
        with pytest.raises(ModelManifestError, match='manifest has changed'):
            work()
        assert not h.broker_calls and not h.renders
    else:
        work()
        selected = h.renders[0][1]['manifest']
        assert selected.model_id == 'original'
        assert selected.path == manifest_path
        assert selected.manifest_sha256 == hashlib.sha256(original).hexdigest()


# V3-14: direct local generation has the same whole-attempt time budget as
# scene production. A controlled clock tests all engine admission paths;
# a separate measured test uses real procedural PCM, FFmpeg and broker.
DEADLINE_CASES = [(sound, engine, boundary)
                  for sound, engine in DEFERRED_ROUTES
                  for boundary in ('broker', 'request', 'lease')]
DEADLINE_CASES += [(False, engine, 'resume') for engine in range(4)]
DEADLINE_CASES += [(False, engine, 'manifest') for engine in (1, 2, 3)]


@pytest.mark.parametrize('sound,engine,boundary', DEADLINE_CASES)
def test_direct_generation_whole_attempt_budget_before_render(monkeypatch, sound, engine, boundary):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    h.limits = ResourceLimits(production_seconds=5)
    clock = [100.]
    monkeypatch.setattr(generation, '_generation_clock', lambda: clock[0])
    calls = []

    def hit(label):
        calls.append(label)
        if label == boundary:
            clock[0] = 105.

    def load(*args, **kwargs):
        hit('manifest')
        return SimpleNamespace(settings={'device': 'cpu'})

    def inspect(*args, **kwargs):
        assert not kwargs['cancelled']()
        hit('resume')
        if boundary == 'resume':
            assert kwargs['cancelled']()
        return 0, ()

    def request(*args, **kwargs):
        hit('request')
        return object()

    @contextmanager
    def reserve(*args, **kwargs):
        cancelled = kwargs['cancelled']
        assert not cancelled()
        hit('lease')
        assert cancelled() == (boundary == 'lease')
        try:
            yield SimpleNamespace(cancelled=cancelled)
        finally:
            calls.append('release')

    def broker(**kwargs):
        assert kwargs['cancelled'].__self__ is h.studio.cancelled
        hit('broker')
        return SimpleNamespace(limits=h.limits, reserve=reserve)

    h.controller._resource_broker = broker
    monkeypatch.setattr(generation, 'LocalModelManifest', SimpleNamespace(load=load))
    for name in ('procedural_resume_admission', 'fluidsynth_resume_admission', 'neural_resume_admission'):
        monkeypatch.setattr(generation, name, inspect)
    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    with pytest.raises(InterruptedError, match='Local audio generation cancelled'):
        h.jobs[0][0]()
    assert not h.renders and not h.studio.cancelled.is_set()
    # Expired resume verification must not reach heavy work; the request
    # geometry is harmless, but no resource lease or renderer may start.
    assert ('lease' in calls) == (boundary == 'lease')
    assert ('release' in calls) == (boundary == 'lease')


def test_direct_generation_enabled_budget_preserves_explicit_stop(monkeypatch):
    h = Harness(monkeypatch, sound=True)
    h.limits = ResourceLimits(production_seconds=60)
    monkeypatch.setattr(generation, '_generation_clock', lambda: 100.)

    def request(*args, **kwargs):
        h.studio.cancelled.set()
        return object()

    monkeypatch.setattr(generation, 'generation_request', request)
    generation.show_generation(h.studio)
    with pytest.raises(InterruptedError, match='Local audio generation cancelled'):
        h.jobs[0][0]()
    assert not h.renders


def test_direct_generation_measured_deadline_retains_pcm_and_resumes(tmp_path, monkeypatch):
    import hashlib
    import json
    import time
    import wave
    from dataclasses import replace
    from carr_library.audio.music import render_music
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations import ResourceBroker
    from carr_library.operations.admission import generation_request

    binary = resolve_ffmpeg()
    assert binary, 'Actual local FFmpeg is required for the measured generation gate.'
    h = Harness(monkeypatch, engine=0)
    h.controller.ffmpeg = str(binary)
    limits = ResourceLimits(cpu_slots=1, production_seconds=20)
    broker_root = tmp_path / 'broker'
    broker = ResourceBroker(broker_root, limits=limits)
    h.controller._resource_broker = lambda **kwargs: broker
    monkeypatch.setattr(generation, 'render_music', render_music)
    monkeypatch.setattr(generation, 'generation_request', generation_request)
    target = tmp_path / 'measured.wav'
    checkpoint = tmp_path / 'measured.music-work' / 'state.json'
    part = checkpoint.parent / 'part-00000000.wav'
    original_picker = h.studio.wx.FileDialog

    def picker(parent, title, **kwargs):
        dialog = original_picker(parent, title, **kwargs)
        if title.startswith('Save'):
            dialog.GetPath = lambda: str(target)
        return dialog

    h.studio.wx.FileDialog = picker
    accepted = []
    started = time.monotonic()

    def status(*, phase):
        if not accepted and 'Music chunk 1 of' in phase:
            state = json.loads(checkpoint.read_text(encoding='utf-8'))
            assert set(state['chunks']) == {'0'}
            assert len(broker.snapshot()['leases']) == 1
            accepted.append(hashlib.sha256(part.read_bytes()).hexdigest())
            assert accepted[0] == state['chunks']['0']['sha256']
            # Deliberately hold only after real chunk publication. No Stop
            # event is set and no production clock is mocked in this test.
            time.sleep(max(0., 20.25 - (time.monotonic() - started)))

    monkeypatch.setattr(generation, 'report_progress', status)
    generation.show_generation(h.studio)
    started = time.monotonic()
    with pytest.raises(InterruptedError, match='Music generation cancelled'):
        h.jobs[-1][0]()
    elapsed = time.monotonic() - started
    assert 20 <= elapsed < 45, elapsed
    assert len(accepted) == 1
    assert not target.exists() and not target.with_suffix('.music.json').exists()
    assert not h.studio.cancelled.is_set()
    assert broker.snapshot()['leases'] == []
    assert set(json.loads(checkpoint.read_text(encoding='utf-8'))['chunks']) == {'0'}

    # Explicit second attempt against the durable local checkpoint and a
    # freshly opened broker. The first chunk must not be re-rendered.
    broker.configure(replace(limits, production_seconds=120))
    broker = ResourceBroker(broker_root)
    assert broker.limits.production_seconds == 120
    generation.show_generation(h.studio)
    result = h.jobs[-1][0]()
    assert result['path'] == target and result['provenance']['reused_chunks'] == 1
    assert result['provenance']['chunks'] == 2
    assert hashlib.sha256(part.read_bytes()).hexdigest() == accepted[0]
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getnframes(), audio.getframerate(), audio.getnchannels(),
                audio.getsampwidth()) == (720000, 48000, 1, 2)
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('sound,engine', DEFERRED_ROUTES)
@pytest.mark.parametrize('reason', ['event', 'deadline'])
def test_final_music_query_preserves_original_stop_and_deadline(monkeypatch, sound, engine, reason):
    h = Harness(monkeypatch, sound=sound, engine=engine)
    h.limits = ResourceLimits(production_seconds=5)
    clock = [100.]
    monkeypatch.setattr(generation, '_generation_clock', lambda: clock[0])
    generation.show_generation(h.studio)
    original_event = h.studio.cancelled
    h.jobs[0][0]()
    query = h.renders[0][1]['content_cancelled']
    assert not query()
    h.studio.cancelled = Event()
    if reason == 'event':
        original_event.set()
    else:
        clock[0] = 106.
    assert query()
    assert not h.studio.cancelled.is_set()

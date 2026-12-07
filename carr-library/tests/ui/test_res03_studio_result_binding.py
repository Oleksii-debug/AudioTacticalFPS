"""A completed render is usable only with the current Studio configuration."""
import json
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_studio as studio


@pytest.fixture
def controller(tmp_path):
    c = studio.StudioController.__new__(studio.StudioController)
    c.private_root = tmp_path / 'private'
    c.private_root.mkdir()
    c.project_path = None
    c.project_id = 'a' * 32
    c.source_reference = None
    c.title, c.voice, c.language, c.input_kind = 'Book', 'test:one', 'uk', 'script'
    c.output_settings = {'output_format': 'wav'}
    c.output_dir = tmp_path / 'out'
    c.output_dir.mkdir()
    c.ffmpeg = tmp_path / 'ffmpeg-one'
    c.ffmpeg.write_bytes(b'placeholder one')
    c.registry = object()
    c._owns_registry = True
    c.loading_budget = 1024 * 1024
    c._file_hash = None
    c._saved_value = None
    c.result = {'status': 'complete', 'output': str(c.output_dir / 'master.wav')}
    (c.output_dir / 'master.wav').write_bytes(b'previous material')
    return c


@pytest.mark.parametrize('field,value', [
    ('title', 'Нова назва'), ('voice', 'test:two'), ('language', 'en'),
    ('input_kind', 'narration'), ('output_options', {'output_format': 'mp3'}),
    ('output_options', {'export_stems': True}), ('output_options', {'sample_rate': 48000}),
    ('output_options', {'disk_budget_bytes': 2**20}),
    ('output_dir', 'directory'), ('ffmpeg', 'executable'),
])
@pytest.mark.parametrize('owned', [True, False])
def test_changed_config_invalidates_only_current_receipt(controller, tmp_path, field, value, owned):
    c = controller
    c._owns_registry = owned
    registry = c.registry
    old_path = c.output_dir / 'master.wav'
    if field == 'output_dir':
        value = tmp_path / 'new-out'
        value.mkdir()
    if field == 'ffmpeg':
        value = tmp_path / 'ffmpeg-two'
        value.write_bytes(b'placeholder two')
    c.configure(**{field: value})
    assert c.result is None
    assert getattr(c, 'output_settings' if field == 'output_options' else field) == value
    assert c.registry is (None if owned and field == 'ffmpeg' else registry)
    assert old_path.read_bytes() == b'previous material'


@pytest.mark.parametrize('field', ['title', 'voice', 'language', 'input_kind', 'output_options', 'output_dir', 'ffmpeg'])
def test_identical_config_retains_receipt(controller, field):
    c = controller
    receipt, registry = c.result, c.registry
    value = getattr(c, 'output_settings' if field == 'output_options' else field)
    c.configure(**{field: value})
    assert c.result is receipt and c.registry is registry


@pytest.mark.parametrize('invalid', [
    {'input_kind': 'remote'}, {'voice': ''}, {'language': '\n'},
    {'ffmpeg': 'https://example.invalid/ffmpeg'}, {'output_options': {'export_stems': 1}},
    {'output_options': {'sample_rate': True}}, {'output_options': {'output_format': 'unknown'}},
    {'output_options': {'disk_budget_bytes': 0}},
])
def test_invalid_combination_preserves_entire_prior_state(controller, invalid):
    c = controller
    before = vars(c).copy()
    with pytest.raises(ValueError):
        c.configure(title='Changed title', **invalid)
    assert vars(c) == before
    assert c.result is before['result']


def dialog(c, output):
    return SimpleNamespace(busy=False, controller=c, voice_rows=[],
        voice=SimpleNamespace(GetSelection=lambda: -1),
        title=SimpleNamespace(GetValue=lambda: c.title),
        language=SimpleNamespace(GetValue=lambda: c.language),
        input_kind=SimpleNamespace(GetSelection=lambda: 1),
        output=SimpleNamespace(GetValue=lambda: output), _script_dirty=False,
        differences=SimpleNamespace(ChangeValue=lambda text: None))


@pytest.mark.parametrize('blank', ['', ' ', '\t'])
def test_clear_output_control_invalidates_receipt(controller, blank):
    c = controller
    c.draft = SimpleNamespace(difference_text=lambda: '')
    old = c.output_dir / 'master.wav'
    studio.AudioStudioDialog._capture(dialog(c, blank))
    assert c.output_dir is None and c.result is None
    assert old.read_bytes() == b'previous material'


def test_capture_unchanged_output_retains_receipt(controller):
    c = controller
    c.draft = SimpleNamespace(difference_text=lambda: '')
    receipt = c.result
    studio.AudioStudioDialog._capture(dialog(c, str(c.output_dir)))
    assert c.result is receipt


def mock_managed(monkeypatch, c, *, fail=False):
    root = c.private_root / 'managed'
    root.mkdir()
    path, audio = root / 'project.json', root / 'audio'
    audio.mkdir()
    class Managed:
        def __init__(self, _):
            pass
        def paths(self, _):
            return root, path, audio
        def locate(self, selected, _):
            return root if selected == path else None
        def write(self, identity, selected, value, **kwargs):
            if fail:
                raise InterruptedError('cancelled')
            selected.write_text(value, encoding='utf-8')
    monkeypatch.setattr(studio, 'ManagedProjects', Managed)
    c.to_dict = lambda: {'output_dir': str(c.output_dir) if c.output_dir else None}
    c._protect_original = lambda selected: None
    def write(selected, value, expected, **kwargs):
        if fail:
            raise InterruptedError('cancelled')
        selected.write_text(value, encoding='utf-8')
    c._write_checked = write
    return path, audio


@pytest.mark.parametrize('fail', [False, True])
def test_save_as_detach_settles_receipt_only_after_success(controller, tmp_path, monkeypatch, fail):
    c = controller
    path, audio = mock_managed(monkeypatch, c, fail=fail)
    c.project_path, c.output_dir = path, audio
    retained = audio / 'master.wav'
    retained.write_bytes(b'managed material')
    receipt = c.result = {'status': 'complete', 'output': str(retained)}
    target = tmp_path / 'standalone.json'
    if fail:
        with pytest.raises(InterruptedError):
            c.save(target)
        assert c.result is receipt and c.output_dir == audio and c.project_path == path
        assert not target.exists()
    else:
        assert c.save(target) == target
        assert c.result is None and c.output_dir is None and c.project_path == target
        assert json.loads(target.read_text(encoding='utf-8'))['output_dir'] is None
    assert retained.read_bytes() == b'managed material'


@pytest.mark.parametrize('same,fail', [(False, False), (False, True), (True, False), (True, True)])
def test_managed_save_rebind_settles_receipt_only_after_success(controller, monkeypatch, same, fail):
    c = controller
    path, audio = mock_managed(monkeypatch, c, fail=fail)
    c.output_dir = audio if same else None
    prior, receipt = c.output_dir, c.result
    if fail:
        with pytest.raises(InterruptedError):
            c.save_in_library()
        assert c.output_dir == prior and c.result is receipt
        assert not path.exists()
    else:
        assert c.save_in_library() == path
        assert c.output_dir == audio
        assert c.result is (receipt if same else None)
        assert json.loads(path.read_text(encoding='utf-8'))['output_dir'] == str(audio)


# Cross-contract coverage: lifecycle invalidation must precede playback admission.
@pytest.mark.parametrize('action', ['title', 'voice', 'language', 'input_kind',
    'output_options', 'output_dir', 'ffmpeg', 'clear_output', 'same', 'invalid'])
@pytest.mark.parametrize('format', ['wav', 'mp3'])
@pytest.mark.parametrize('bad_metadata', [False, True])
def test_lifecycle_and_master_navigation(controller, tmp_path, action, format, bad_metadata):
    c = controller
    old = c.output_dir / 'master.wav'
    receipt = c.result
    receipt['output'] = str(old.with_suffix('.' + format))
    receipt['chapters'] = [{'start_frame': 0, 'title': 'Глава'}]
    receipt['playback_markers'] = [{'frame': True if bad_metadata else 0, 'label': 'Реакція'}]
    if action == 'clear_output':
        c.draft = SimpleNamespace(difference_text=lambda: '')
        studio.AudioStudioDialog._capture(dialog(c, ''))
    elif action == 'invalid':
        with pytest.raises(ValueError):
            c.configure(title='Changed', input_kind='invalid')
    else:
        other = tmp_path / 'other'
        other.mkdir()
        executable = tmp_path / 'ffmpeg-other'
        executable.write_bytes(b'placeholder')
        values = {'title': 'New', 'voice': 'test:two', 'language': 'en',
                  'input_kind': 'narration', 'output_options': {'output_format': 'mp3'},
                  'output_dir': other, 'ffmpeg': executable}
        if action == 'same':
            c.configure(title=c.title, output_dir=c.output_dir, ffmpeg=c.ffmpeg)
        else:
            c.configure(**{action: values[action]})
    calls, events = [], []
    d = SimpleNamespace(controller=c, editing_dirty=False,
        playback_device=SimpleNamespace(GetSelection=lambda: 0), playback_device_ids=[7],
        playback=SimpleNamespace(play=lambda path, **kw: calls.append((path, kw))),
        _last_playback_error='previous', _refresh_playback_choices=lambda: events.append('choices'),
        refresh_playback=lambda: events.append('status'),
        _message=lambda *a, **kw: events.append('message'), _error=events.append)
    studio.AudioStudioDialog._play_after_progress(d)
    if action in ('same', 'invalid') and not bad_metadata:
        assert c.result is receipt
        assert calls == [(old, {'device_id': 7, 'segment_frames': [(0, 'Глава — Marker: Реакція')]})]
        assert events == ['choices', 'status', 'message']
    else:
        assert not calls and len(events) == 1 and isinstance(events[0], ValueError)
        assert d._last_playback_error == 'previous'
        assert c.result is (receipt if action in ('same', 'invalid') else None)
    assert old.read_bytes() == b'previous material'


@pytest.mark.parametrize('action', ['undo', 'redo'])
@pytest.mark.parametrize('changed', [False, True])
@pytest.mark.parametrize('configuration_changed', [False, True])
@pytest.mark.parametrize('bad_metadata', [False, True])
@pytest.mark.parametrize('extension', ['wav', 'mp3'])
def test_history_capture_and_master_admission(controller, action, changed,
                                              configuration_changed, bad_metadata, extension):
    """Use actual capture and history callbacks before admitting master playback."""
    c = controller
    old = c.output_dir / 'master.wav'
    receipt = c.result
    receipt['output'] = str(old.with_suffix('.' + extension))
    receipt['chapters'] = [{'start_frame': 0, 'title': 'Глава'}]
    receipt['playback_markers'] = [{'frame': True if bad_metadata else 0, 'label': 'Реакція'}]
    history, errors, playback = [], [], []
    def move():
        history.append(action)
        return changed
    c.draft = SimpleNamespace(difference_text=lambda: '', **{action: move})
    d = dialog(c, str(c.output_dir))
    if configuration_changed:
        d.title.GetValue = lambda: 'Нова назва'
    d._capture = lambda: studio.AudioStudioDialog._capture(d)
    d._refresh_text = lambda: None
    d._message = lambda *a, **k: None
    d._error = errors.append
    d.editing_dirty = False
    d.playback_device = SimpleNamespace(GetSelection=lambda: 0)
    d.playback_device_ids = [7]
    d.playback = SimpleNamespace(play=lambda path, **kw: playback.append((path, kw)))
    d._refresh_playback_choices = lambda: None
    d.refresh_playback = lambda: None
    getattr(studio.AudioStudioDialog, action)(d)
    assert history == [action] and not errors
    assert c.result is (None if changed or configuration_changed else receipt)
    studio.AudioStudioDialog._play_after_progress(d)
    if changed or configuration_changed or bad_metadata:
        assert not playback and len(errors) == 1 and isinstance(errors[0], ValueError)
    else:
        assert not errors
        assert playback == [(old, {'device_id': 7, 'segment_frames': [(0, 'Глава — Marker: Реакція')]})]
    assert old.read_bytes() == b'previous material'


@pytest.mark.parametrize('action', [
    'cancel', 'unchanged', 'format', 'stems', 'reset', 'hidden_only', 'empty',
])
@pytest.mark.parametrize('input_kind', [None, 'narration', 'script'])
def test_output_dialog_preserves_unrelated_overrides(controller, action, input_kind, tmp_path):
    """Run the handler; real project roundtrips are distinct from native wx."""
    from carr_library.audio.models import FORMATS

    c = controller
    hidden = {'sample_rate': 48000, 'disk_budget_bytes': 2**20}
    previous = {**hidden, 'output_format': 'wav', 'export_stems': True}
    if action == 'hidden_only':
        previous = dict(hidden)
    if action == 'empty':
        previous = {}
    if input_kind is None:
        c.output_settings = dict(previous)
    else:
        source = '[output format=flac sample_rate=24000 stems=true]\nNarrator: Exact words.'
        c = studio.StudioController(private_root=controller.private_root)
        c.new(source, title='Book', input_kind=input_kind)
        c.configure(voice='test:one', language='uk', output_dir=controller.output_dir,
                    output_options=previous)
        saved = c.save(tmp_path / 'project.json')
        initial = c.plan()
        c.result = controller.result
        assert not c.dirty
    old_options = c.output_settings
    receipt = c.result
    material = c.output_dir / 'master.wav'
    changed, notices, choices, destroyed = [], [], [], []
    selections = {'format': (FORMATS.index('mp3') + 1, None),
                  'stems': (None, 2), 'reset': (0, 0)}.get(action, (None, None))

    class Choice:
        def __init__(self, parent, *, choices):
            self.override = selections[len(controls)]
            controls.append(self)
        def SetName(self, value):
            pass
        def SetSelection(self, value):
            self.selection = value
            choices.append(value)
        def GetSelection(self):
            return self.selection if self.override is None else self.override
        def SetFocus(self):
            pass

    controls = []
    box = SimpleNamespace(Add=lambda *a, **k: None)
    modal = SimpleNamespace(
        CreateStdDialogButtonSizer=lambda *a: None,
        SetSizerAndFit=lambda *a: None, SetEscapeId=lambda *a: None,
        ShowModal=lambda: 0 if action == 'cancel' else 1,
        Destroy=lambda: destroyed.append(True),
    )
    wx = SimpleNamespace(
        Dialog=lambda *a, **k: modal, BoxSizer=lambda *a: box,
        StaticText=lambda *a, **k: None, Choice=Choice,
        VERTICAL=1, ALL=2, LEFT=4, RIGHT=8, TOP=16, EXPAND=32,
        OK=64, CANCEL=128, ID_OK=1, ID_CANCEL=0,
    )
    d = SimpleNamespace(wx=wx, dialog=None, controller=c,
        _capture=lambda: None, _error=pytest.fail,
        plan_text=SimpleNamespace(ChangeValue=lambda text: changed.append(text)),
        _changed=lambda: changed.append('dirty'),
        _message=lambda *a, **kw: notices.append(a))

    studio.AudioStudioDialog.choose_audio_output(d)
    expected = dict(previous)
    if action == 'format':
        expected['output_format'] = 'mp3'
    elif action == 'stems':
        expected['export_stems'] = False
    elif action == 'reset':
        expected = hidden
    assert c.output_settings == expected
    assert old_options == previous
    assert choices == [(FORMATS.index(previous['output_format']) + 1)
                       if 'output_format' in previous else 0,
                       1 if previous.get('export_stems') is True else 0]
    assert destroyed == [True]
    if expected == previous:
        assert c.output_settings is old_options and c.result is receipt
        assert changed == notices == []
    else:
        assert c.result is None and changed == ['', 'dirty'] and len(notices) == 1
    assert material.read_bytes() == b'previous material'
    if input_kind is not None:
        assert c.dirty == (expected != previous)
        changed_plan = c.plan()
        assert changed_plan.original_script == initial.original_script == source
        assert changed_plan.roles == initial.roles and changed_plan.scenes == initial.scenes
        assert changed_plan.sample_rate == initial.sample_rate
        assert changed_plan.disk_budget_bytes == initial.disk_budget_bytes
        for key, value in expected.items():
            assert getattr(changed_plan, key) == value
        c.save()
        reopened = studio.StudioController(private_root=controller.private_root)
        reopened.open(saved)
        assert reopened.output_settings == expected
        assert reopened.draft.source_text == source
        assert reopened.plan() == changed_plan and not reopened.dirty
        assert reopened.result is None
        assert material.read_bytes() == b'previous material'

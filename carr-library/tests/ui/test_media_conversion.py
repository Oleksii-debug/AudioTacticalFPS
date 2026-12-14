"""Native handler decisions with the actual shared operation session."""
from collections import deque
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import os
import sys

import pytest

from carr_library.audio.media_types import (AudioStream, ConversionPreset, MediaInspection)
from carr_library.ui import media_conversion as ui


class Control:
    def __init__(self, value=''):
        self.value, self.selection, self.items, self.enabled = value, -1, [], True
        self.focus = SimpleNamespace(window=None)
    def GetValue(self):
        return self.value
    def SetValue(self, value):
        self.value = value
    ChangeValue = SetValue
    def GetSelection(self):
        return self.selection
    def SetSelection(self, value):
        self.selection = value
    def GetStringSelection(self):
        return self.items[self.selection] if 0 <= self.selection < len(self.items) else ''
    def SetItems(self, values):
        self.items, self.selection = list(values), -1
    def Enable(self, enabled=True):
        self.enabled = bool(enabled)
    def IsEnabled(self):
        return self.enabled
    def SetFocus(self):
        self.focus.window = self
    def HasFocus(self):
        return self.focus.window is self
    def SetInsertionPoint(self, position):
        pass


def fields():
    controls = {name: Control() for name in ConversionPreset.__dataclass_fields__}
    ui.apply_preset(controls, ConversionPreset())
    return controls


def inspected(root, *, tracks=1, name='Україна Ω.wav'):
    return MediaInspection(str(root / name), 100, 'a' * 64, (1, 2, 100, 3, 4),
        'matroska' if tracks > 1 else 'wav', tracks > 1,
        tuple(AudioStream(index + 1, 'pcm_s16le', 24000, 1, 1, 'uk', 'Доріжка ' + str(index), 16)
              for index in range(tracks)), ('b' * 64, 'c' * 64))


class Frame:
    def __init__(self, root):
        self.library = SimpleNamespace(root=root)
        self.cancel_event = Event()
        self.working = self._closing = False
        self.pending, self.calls = None, []
        self.operation_progress = SimpleNamespace(request_cancel=Mock(), update=Mock())
    def run_job(self, title, operation, *, done, failed, **options):
        self.working = True
        self.pending = operation, done, failed
        self.calls.append((title, options))
    def finish(self, *, deliver=True):
        operation, done, failed = self.pending
        try:
            result = operation()
        except Exception as error:
            self.working = False
            if deliver:
                failed(error)
        else:
            self.working = False
            if deliver:
                done(result)


class Service:
    def __init__(self, root):
        self.library_root, self.ffmpeg = root, None
        self.calls, self.saved_rows, self.named = [], (), {}
        self.prepared = None
    def inspect(self, paths, *, cancelled, progress):
        assert not cancelled()
        self.calls.append(('inspect', tuple(paths)))
        return tuple(inspected(Path(path).parent, name=Path(path).name) for path in paths)
    def prepare(self, choices, *, allowance, title, cancelled, progress, content_cancelled=None):
        assert not cancelled()
        self.calls.append(('prepare', tuple(choices), allowance))
        self.prepared = dict(id='a' * 32, title=title,
            processor=dict(ffmpeg_sha256='b' * 64, ffprobe_sha256='c' * 64),
            allowance=allowance.to_dict(), inputs=[dict(name=Path(row.source.path).name,
                stream_index=row.stream_index, preset=row.preset.to_dict(),
                streams=[stream.to_dict() for stream in row.source.streams]) for row in choices])
        return self.prepared['id']
    def definition(self, identity):
        assert identity == self.prepared['id']
        return self.prepared
    def run(self, identity, *, cancelled, content_cancelled, progress, pause_requested=lambda: False):
        self.calls.append(('run', identity))
        if cancelled() or content_cancelled() or pause_requested():
            raise InterruptedError('Synthetic acknowledged stop')
        return dict(id=identity, status='complete', completed=1, total=1)
    def verify(self, identity, *, cancelled, content_cancelled):
        self.calls.append(('verify', identity))
        assert not cancelled()
        assert not content_cancelled()
        return dict(id=identity, status='complete', completed=1, total=1,
                    outputs=[dict(path='000001-Україна.flac', bytes=100, decoded_frames=24000)])
    def jobs(self, *, cancelled):
        assert not cancelled()
        return self.saved_rows
    def presets(self):
        return dict(self.named)
    def save_preset(self, name, preset):
        self.named[name] = preset.to_dict()
    def control(self, identity, action):
        self.calls.append(('control', identity, action))


def view_fixture(tmp_path, language='en'):
    frame, queue = Frame(tmp_path), deque()
    frame.ui_language = language
    view = object.__new__(ui.MediaConversionDialog)
    view.frame, view.root, view.service = frame, tmp_path, Service(tmp_path)
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    view.setup, view.sources = ui.MediaSetup(), ()
    view.current_job = view.definition = view.summary = None
    view.rows, view.preset_names = (), ()
    view.fields = fields()
    for name in ('title', 'runtime', 'identity', 'frozen_allowance', 'source_list', 'stream',
                 'jobs_list', 'outputs', 'status', 'preset_list'):
        setattr(view, name, Control('Synthetic media title' if name == 'title' else ''))
    view.disk, view.timeout, view.threads = Control(32), Control(60), Control(2)
    names = ('files', 'folder', 'remove', 'runtime', 'inspect', 'apply', 'all_single',
             'preset_load', 'preset_save', 'new', 'refresh', 'load', 'prepare', 'start',
             'pause', 'stop', 'verify', 'export', 'close')
    view.buttons = {name: Control() for name in names}
    focus = SimpleNamespace(window=None)
    for control in (*view.buttons.values(), view.status, view.outputs):
        control.focus = focus
    view.dialog = SimpleNamespace(IsShown=lambda: True, IsModal=lambda: True,
                                  IsActive=lambda: True)
    view.session = view._make_session(Mock())
    def finish(*, deliver=True):
        frame.finish(deliver=deliver)
        while queue:
            callback, args = queue.popleft()
            callback(*args)
    return view, finish


def prepare_view(view, finish, path):
    view.add_paths((path,))
    view.inspect()
    finish()
    view.apply()
    view.prepare()
    finish()


def test_native_output_fields_reuse_typed_profile_and_preserve_unicode_tags():
    controls = fields()
    controls['format'].SetSelection(ui._CHOICES['format'].index('flac'))
    controls['pcm_bits'].SetSelection(1)
    controls['title'].SetValue('Текст Ω')
    controls['bitrate_kbps'].SetValue(256)
    result = ui.preset_from_controls(controls)
    assert result.format == 'flac' and result.pcm_bits == 24 and result.title == 'Текст Ω'
    assert type(result.channels) is int and result.bitrate_kbps == 256


@pytest.mark.parametrize('field,value', [('bitrate_kbps', True), ('title', 'unsafe\nfield')])
def test_native_invalid_values_are_rejected_by_same_profile_contract(field, value):
    controls = fields()
    controls[field].SetValue(value)
    with pytest.raises(ValueError):
        ui.preset_from_controls(controls)


def test_missing_native_selection_cannot_reuse_an_implicit_audio_format():
    controls = fields()
    controls['format'].SetSelection(-1)
    with pytest.raises(ValueError, match='Choose'):
        ui.preset_from_controls(controls)


def test_multitrack_inputs_require_explicit_audio_index_and_single_track_batch_is_separate(tmp_path):
    setup = ui.MediaSetup()
    one, two = inspected(tmp_path), inspected(tmp_path, tracks=2, name='video.mkv')
    setup.inspected((one, two))
    assert setup.choices == {}
    assert setup.single_streams(ConversionPreset()) == 1
    assert set(setup.choices) == {0}
    with pytest.raises(ValueError, match='every input'):
        setup.frozen_choices()
    with pytest.raises(ValueError, match='audio stream'):
        setup.choose(1, 0, ConversionPreset())
    setup.choose(1, two.streams[1].index, ConversionPreset(format='flac', pcm_bits=24))
    assert [row.stream_index for row in setup.frozen_choices()] == [1, 2]


def test_reinspection_drops_old_stream_choices_instead_of_reusing_changed_metadata(tmp_path):
    setup = ui.MediaSetup()
    setup.inspected((inspected(tmp_path),))
    setup.single_streams(ConversionPreset())
    setup.inspected((inspected(tmp_path, tracks=2),))
    assert setup.choices == {}
    with pytest.raises(ValueError):
        setup.frozen_choices()


def test_preparation_is_separate_from_start_and_freezes_source_and_output_settings(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.add_paths((tmp_path / 'Україна Ω.wav',))
    view.inspect()
    assert view.service.calls == []
    finish()
    view.fields['format'].SetSelection(ui._CHOICES['format'].index('flac'))
    view.fields['pcm_bits'].SetSelection(1)
    view.apply()
    view.prepare()
    assert [row[0] for row in view.service.calls] == ['inspect']
    finish()
    assert [row[0] for row in view.service.calls] == ['inspect', 'prepare']
    assert view.current_job == 'a' * 32 and view.definition['inputs'][0]['preset']['pcm_bits'] == 24
    assert all(not field.enabled for field in view.fields.values())
    assert not view.buttons['prepare'].enabled and view.buttons['start'].enabled
    assert '33554432 bytes' in view.frozen_allowance.value
    with pytest.raises(ValueError, match='New job'):
        view.add_paths((tmp_path / 'another.wav',))
    view.start()
    finish()
    assert [row[0] for row in view.service.calls] == ['inspect', 'prepare', 'run', 'verify']
    assert view.summary['completed'] == 1 and view.buttons['export'].enabled


def test_new_job_reenables_controls_without_mutating_frozen_preparation(tmp_path):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'selected.wav')
    saved = view.service.prepared['inputs'][0]['preset'].copy()
    view.new()
    assert view.current_job is None and view.sources == () and view.setup.choices == {}
    assert all(field.enabled for field in view.fields.values())
    assert view.service.prepared['inputs'][0]['preset'] == saved
    assert view.frozen_allowance.value == '' and ui.preset_from_controls(view.fields) == ConversionPreset()


def test_ambiguous_native_stream_choice_is_empty_until_explicit_selection(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.setup.inspected((inspected(tmp_path, tracks=2),))
    view._input_labels()
    view.source_list.SetSelection(0)
    view.show_input()
    assert view.stream.GetSelection() == -1
    view.apply()
    assert view.setup.choices == {} and 'Explicitly' in view.status.value
    view.stream.SetSelection(1)
    view.apply()
    assert view.setup.frozen_choices()[0].stream_index == 2


def test_pause_and_stop_target_only_current_running_media_job(tmp_path):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'selected.wav')
    view.service.calls.clear()
    view.pause()
    assert view.service.calls == []
    view.start()
    view.pause()
    view.session.stop()
    assert view.service.calls == []  # No durable control lookup on another run.
    assert view.session.cancel.is_set() and not view.buttons['stop'].enabled
    finish()
    assert view.service.calls == []


@pytest.mark.parametrize('point', ['admission', 'before-worker', 'reentered-start'])
def test_res08_early_pause_is_owned_and_resume_is_fresh(tmp_path, monkeypatch, point):
    from carr_library.audio import media_conversion as conversion
    from tests.audio.test_res12_media_graph import fixture
    from tests.audio.test_res12_media_recovery import Harness, synthetic_worker, committed_hashes, calls

    root = tmp_path / 'library'
    job, definition = fixture(root, committed=1, acknowledged=1, status='paused')
    view, finish = view_fixture(root)
    view.service = Harness(job)
    view.current_job, view.definition = job.name, definition
    log = tmp_path / 'calls.log'
    monkeypatch.setattr(conversion.media_worker, 'convert_item', synthetic_worker(log))
    before = committed_hashes(job)
    control = (job / 'control.json').read_bytes()
    if point == 'admission':
        changed = view.session.changed
        def during_admission():
            changed()
            if view.session.busy and view.session.kind == 'run':
                view.pause()
        view.session.changed = during_admission
    view.start()
    if point != 'admission':
        view.pause()
    if point == 'reentered-start':
        view.start()
    finish()
    assert view.service.verify(job.name)['status'] == 'paused'
    assert view.service.verify(job.name)['completed'] == 1
    assert not log.exists() and committed_hashes(job) == before
    assert (job / 'control.json').read_bytes() == control
    if point == 'admission':
        view.session.changed = changed
    view.start()
    finish()
    assert view.summary['completed'] == 3 and view.summary['status'] == 'complete'
    assert calls(log) == [2, 3]
    assert all(committed_hashes(job)[key] == value for key, value in before.items())


@pytest.mark.parametrize('signal', ['pause', 'stop'])
def test_res08_no_dialog_control_write_during_postcheck(tmp_path, monkeypatch, signal):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'selected.wav')
    original_verify = view.service.verify
    monkeypatch.setattr(view.service, 'control', Mock(side_effect=AssertionError('Foreign run control')))
    def verifying(*args, **kwargs):
        getattr(view, 'pause' if signal == 'pause' else '_request_stop')()
        return original_verify(*args, **kwargs)
    monkeypatch.setattr(view.service, 'verify', verifying)
    view.start()
    finish()
    view.service.control.assert_not_called()
    assert view.summary['completed'] == 1


def test_modal_close_waits_for_settled_operation_and_discards_late_callbacks(tmp_path):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'selected.wav')
    view.start()
    view.close()
    assert view.session.busy and view.session.close_requested and not view.session.closed
    view.session.close_dialog.assert_not_called()
    finish()
    assert view.session.closed
    view.session.close_dialog.assert_called_once()
    assert view.summary is None


def test_changed_library_settlement_closes_even_when_shared_frame_suppresses_callback(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.refresh()
    view.frame.library = SimpleNamespace(root=tmp_path / 'different')
    finish(deliver=False)
    assert view.session.closed
    view.session.close_dialog.assert_called_once()


def test_saved_job_refresh_preserves_exact_identity_or_clears_it_without_neighbor_control(tmp_path):
    view, finish = view_fixture(tmp_path)
    first = dict(id='a' * 32, title='First', status='prepared', inputs=1, completed=0)
    second = dict(id='b' * 32, title='Second', status='prepared', inputs=1, completed=0)
    view.service.saved_rows = (first, second)
    view.refresh(); finish()
    assert view.jobs_list.GetSelection() == -1
    view.jobs_list.SetSelection(1)
    view.service.saved_rows = (second, first)
    view.refresh(); finish()
    assert view.jobs_list.GetSelection() == 0
    view.service.saved_rows = (first,)
    view.refresh(); finish()
    assert view.jobs_list.GetSelection() == -1 and not view.buttons['load'].enabled


def test_readonly_output_verification_never_requires_runtime_selection(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.current_job = 'a' * 32
    view.verify()
    finish()
    assert view.service.ffmpeg is None and view.service.calls == [('verify', 'a' * 32)]
    assert view.summary['outputs'][0]['path'] == '000001-Україна.flac'


@pytest.mark.parametrize('operation', ['verify', 'run', 'export'])
@pytest.mark.parametrize('signal', ['session-stop', 'frame-stop', 'library-change'])
def test_native_handlers_keep_final_content_checks_cancellable(
        tmp_path, monkeypatch, operation, signal):
    from carr_library.audio import media_conversion as conversion
    from tests.audio.test_res12_media_graph import fixture
    from tests.audio.test_res12_media_recovery import Harness

    root = tmp_path / 'library'
    count = 2 if operation == 'run' else 3
    job, definition = fixture(root, committed=count, acknowledged=count,
                              status='paused' if operation == 'run' else 'complete')
    view, finish = view_fixture(root)
    view.service = Harness(job) if operation == 'run' else conversion.MediaConversionService(root)
    view.current_job, view.definition = job.name, definition
    destination = tmp_path / 'exported-audio'
    if operation == 'export':
        view.summary = dict(completed=3, total=3)

        class Choice:
            def __init__(self, value):
                self.value = value
            def ShowModal(self):
                return 1
            def GetPath(self):
                return self.value
            def GetValue(self):
                return self.value
            def Destroy(self):
                pass

        view.wx.ID_OK = 1
        view.wx.DD_DEFAULT_STYLE, view.wx.DD_DIR_MUST_EXIST = 0, 1
        view.wx.DirDialog = lambda *a, **k: Choice(str(tmp_path))
        view.wx.TextEntryDialog = lambda *a, **k: Choice(destination.name)

    recheck, content_hash = conversion._recheck_results, conversion._content_hash
    active, reached = Event(), []

    def final_check(*args, **options):
        active.set()
        try:
            return recheck(*args, **options)
        finally:
            active.clear()

    def interrupted_content(*args, **options):
        if active.is_set() and not reached:
            reached.append(signal)
            if signal == 'session-stop':
                view.session.stop()
            elif signal == 'frame-stop':
                view.frame.cancel_event.set()
            else:
                view.frame.library = SimpleNamespace(root=tmp_path / 'different')
        return content_hash(*args, **options)

    monkeypatch.setattr(conversion, '_recheck_results', final_check)
    monkeypatch.setattr(conversion, '_content_hash', interrupted_content)
    monkeypatch.setattr(conversion.media_worker, 'convert_item',
                        lambda *a, **k: pytest.fail('A stopped final check started conversion.'))
    (view.start if operation == 'run' else getattr(view, operation))()
    finish()
    assert reached == [signal]
    assert not destination.exists()
    if operation != 'export':
        assert view.summary is None
    if signal == 'library-change':
        assert view.session.closed
    else:
        assert 'Stopped' in view.status.value
    assert not view.session.busy


@pytest.mark.parametrize('signal', ['late-stop', 'library-change'])
def test_finished_conversion_keeps_completion_but_still_guards_postcheck_session(
        tmp_path, monkeypatch, signal):
    from carr_library.audio import media_conversion as conversion
    from tests.audio.test_res12_media_graph import fixture
    from tests.audio.test_res12_media_recovery import Harness

    root = tmp_path / 'library'
    job, definition = fixture(root, committed=3, acknowledged=3, status='complete')
    view, finish = view_fixture(root)
    view.service = Harness(job)
    view.current_job, view.definition = job.name, definition
    native_recheck, native_hash = conversion._recheck_results, conversion._content_hash
    native_verify = view.service.verify
    postcheck, active, reached = Event(), Event(), []

    def postcheck_verify(*args, **options):
        postcheck.set()
        try:
            return native_verify(*args, **options)
        finally:
            postcheck.clear()

    def recheck(*args, **options):
        active.set()
        try:
            return native_recheck(*args, **options)
        finally:
            active.clear()

    def content_hash(*args, **options):
        if active.is_set() and postcheck.is_set() and not reached:
            reached.append(signal)
            if signal == 'late-stop':
                view.session.stop()
            else:
                view.frame.library = SimpleNamespace(root=tmp_path / 'different')
        return native_hash(*args, **options)

    monkeypatch.setattr(view.service, 'verify', postcheck_verify)
    monkeypatch.setattr(conversion, '_recheck_results', recheck)
    monkeypatch.setattr(conversion, '_content_hash', content_hash)
    view.start()
    finish()
    assert reached == [signal]
    if signal == 'late-stop':
        assert view.summary['status'] == 'complete' and view.summary['completed'] == 3
        assert 'Verified 3/3' in view.status.value
    else:
        assert view.summary is None and view.session.closed
    assert conversion.validate_job(conversion.read_json(job / 'job.json'), definition)['status'] == 'complete'


def test_stale_progress_cannot_touch_settled_or_replaced_operation(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.status.value = 'Current'
    view._progress(0, 1, 1, 'old')
    assert view.status.value == 'Current'
    view.session.busy, view.session.generation = True, 2
    view._progress(1, 1, 1, 'previous')
    assert view.status.value == 'Current'


def test_folder_selection_is_direct_bounded_and_does_not_follow_playlist_references(tmp_path):
    folder = tmp_path / 'media'
    folder.mkdir()
    source = folder / 'Україна.wav'
    source.write_bytes(b'selection-only; decoder admission happens later')
    (folder / 'playlist.m3u').write_text('../external.wav', encoding='utf-8')
    child = folder / 'subfolder'
    child.mkdir()
    (child / 'not-selected.wav').write_bytes(b'not selected')
    assert ui.folder_inputs(folder) == (str(source),)
    with pytest.raises(InterruptedError):
        ui.folder_inputs(folder, cancelled=lambda: True)


def test_folder_selection_refuses_hardlinked_original(tmp_path):
    source = tmp_path / 'source.wav'
    source.write_bytes(b'selection')
    os.link(source, tmp_path / 'alias.wav')
    with pytest.raises(ValueError):
        ui.folder_inputs(tmp_path)


@pytest.mark.parametrize('installed', [False, True], ids=['before-keyboard', 'after-keyboard'])
def test_installer_registers_one_shared_command_with_no_default_collision(monkeypatch, installed):
    from carr_library.ui.command_registry import CommandRegistry, CommandSpec
    registry = CommandRegistry((CommandSpec('library.existing', 'Existing', 'main', 'Ctrl+J'),))
    overrides = {'library.existing': 'Ctrl+Shift+J'}
    menu = SimpleNamespace(items=[])
    def append(identifier, caption):
        item = SimpleNamespace(identifier=100 + len(menu.items), caption=caption)
        menu.items.append(item)
        return item
    menu.Append = append
    frame = SimpleNamespace(menu_bar=SimpleNamespace(GetMenuCount=lambda: 1,
        GetMenuLabel=lambda index: '&Tools', GetMenu=lambda index: menu), Bind=Mock())
    registered = []
    if installed:
        def register(spec, item):
            registry.register(spec)
            registry.validate(overrides)
            registered.append((spec, item))
        frame.keyboard_commands = SimpleNamespace(register_menu_command=register)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    open_dialog = Mock()
    monkeypatch.setattr(ui, 'show_media_conversion', open_dialog)
    actions = ui.install_media_actions(frame)
    assert ui.install_media_actions(frame) is actions
    rows = registered if installed else frame._pending_keyboard_commands
    assert len(rows) == len(menu.items) == 1
    assert rows[0][0].command_id == 'conversion.audio' and rows[0][0].default_shortcut == ''
    assert overrides == {'library.existing': 'Ctrl+Shift+J'}
    open_dialog.assert_not_called()
    actions.open()
    open_dialog.assert_called_once_with(frame)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_media_dialog_native_caption_contract(monkeypatch, tmp_path, language):
    """Actual constructor/build with controlled wx peers; not native speech."""
    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                 'VSCROLL', 'ALL', 'EXPAND', 'TE_READONLY', 'TE_MULTILINE',
                 'ID_CLOSE', 'ID_ANY', 'LB_SINGLE', 'ALIGN_CENTER_VERTICAL')
    wx = SimpleNamespace(**{name: 1 << index for index, name in enumerate(constants)})
    for name in ('Dialog', 'ScrolledWindow', 'BoxSizer', 'FlexGridSizer', 'WrapSizer',
                 'StaticText', 'TextCtrl', 'Button', 'ListBox', 'Choice',
                 'SpinCtrl', 'SpinCtrlDouble'):
        setattr(wx, name, Mock(side_effect=lambda *args, **kwargs: Mock()))
    wx.CallAfter = Mock()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(ui.MediaConversionDialog, '_bind', lambda self: None)
    monkeypatch.setattr(ui.MediaConversionDialog, 'controls', lambda self: None)
    frame = Frame(tmp_path)
    frame.ui_language = language
    view = ui.MediaConversionDialog(frame, service=Service(tmp_path))
    try:
        if language == 'uk':
            assert wx.Dialog.call_args.kwargs['title'] == 'Перетворення аудіо й відео'
            view.dialog.SetName.assert_called_once_with(
                'Робоче середовище підготовленого перетворення медіа')
            view.fields['format'].SetName.assert_called_once_with('Вихідний аудіоформат')
            view.stream.SetName.assert_called_once_with(
                'Явно вибраний аудіопотік; відеопотоки вибирати не можна')
            view.buttons['files'].SetName.assert_called_once_with('Додати файли')
            view.buttons['export'].SetName.assert_called_once_with('Експортувати в нову папку')
            view.status.SetName.assert_called_once_with('Стан перетворення медіа й перебіг обробки файлів')
        else:
            assert wx.Dialog.call_args.kwargs['title'] == 'Audio and video conversion'
            view.fields['format'].SetName.assert_called_once_with('Output audio format')
            view.buttons['files'].SetName.assert_called_once_with('Add files')
            view.buttons['export'].SetName.assert_called_once_with('Export new folder')
        import re
        labels = [call.kwargs['label'] for call in wx.Button.call_args_list]
        keys = [key.upper() for label in labels for key in re.findall(r'&([A-Za-z])', label)]
        assert sorted(keys) == sorted('FIANJPSUTVEC')
        assert len(keys) == len(set(keys))
        assert all('&' not in control.SetName.call_args.args[0]
                   for control in view.buttons.values())
        view.dialog.SetEscapeId.assert_called_once_with(wx.ID_CLOSE)
        assert frame.ui_language == language
    finally:
        view.dialog.Destroy()


@pytest.mark.parametrize('language,job,notice', [
    ('en', 'Inspecting selected audio and video',
     'Select an audio track and apply a preset for every input. Video is not copied into audio outputs.'),
    ('uk', 'Перевірка вибраного аудіо й відео',
     'Виберіть аудіопотік і застосуйте профіль до кожного файла. Відео не копіюється у вихідне аудіо.'),
])
def test_media_inspection_status_and_job_title_follow_interface_locale(tmp_path, language, job, notice):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.add_paths((tmp_path / 'Україна {literal}.wav',))
    view.inspect()
    assert view.frame.calls[-1][0] == job
    finish()
    assert view.status.value == notice
    assert view.setup.inspections[0].path.endswith('Україна {literal}.wav')
    assert view.setup.choices == {}


@pytest.mark.parametrize('language,notice', [
    ('en', 'Explicitly choose one audio track.'),
    ('uk', 'Явно виберіть один аудіопотік.'),
])
def test_media_ambiguous_stream_locale_never_selects_on_behalf_of_user(tmp_path, language, notice):
    view, _ = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.setup.inspected((inspected(tmp_path, tracks=2),))
    view._input_labels()
    view.source_list.SetSelection(0)
    view.show_input()
    view.apply()
    assert view.status.value == notice
    assert view.setup.choices == {}
    assert view.stream.GetSelection() == -1


@pytest.mark.parametrize('language,prefix', [('en', 'Loaded '), ('uk', 'Завантажено ')])
def test_media_saved_preset_notice_preserves_literal_unicode_and_braces(tmp_path, language, prefix):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    name = 'Мій {preset} & Ω'
    view.service.named[name] = ConversionPreset().to_dict()
    view._presets(view.service.named)
    view.preset_list.SetSelection(0)
    view.load_preset()
    finish()
    assert view.status.value.startswith(prefix + name + '.')
    assert view.service.named[name] == ConversionPreset().to_dict()
    assert view.setup.choices == {}


def test_media_unknown_diagnostic_remains_literal(tmp_path):
    view, _ = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    view.setup.inspected((inspected(tmp_path),))
    view._input_labels()
    view.source_list.SetSelection(0)
    view.show_input()
    raw = 'External Ω {diagnostic} & data'
    view.setup.choose = Mock(side_effect=ValueError(raw))
    view.apply()
    assert view.status.value == raw


@pytest.mark.parametrize('language,source,stream,prepared,verified,output', [
    ('en', 'audio track(s)', 'Hz', '33554432 bytes', 'Verified 1/1', 'decoded frames'),
    ('uk', 'кількість аудіопотоків', 'Гц', '33554432 байтів', 'Перевірено 1/1', 'декодованих кадрів'),
])
def test_dynamic_media_lifecycle_locale_preserves_identity(tmp_path, language, source, stream, prepared, verified, output):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = language
    name = 'Україна {literal} & Ω.wav'
    view.add_paths((tmp_path / name,))
    view.inspect(); finish()
    assert name in view.source_list.items[0] and source in view.source_list.items[0]
    assert stream in view.stream.items[0] and 'pcm_s16le' in view.stream.items[0]
    assert 'Доріжка 0' in view.stream.items[0]
    view.apply(); view.prepare(); finish()
    assert prepared in view.frozen_allowance.value
    assert view.definition['inputs'][0]['name'] == name
    assert name in view.source_list.items[0]
    view.start(); finish()
    assert verified in view.status.value and output in view.outputs.items[0]
    assert '000001-Україна.flac' in view.outputs.items[0]
    assert view.summary['completed'] == 1 and view.buttons['export'].enabled


@pytest.mark.parametrize('state,caption', [
    ('prepared', 'підготовлено'), ('running', 'виконується'),
    ('paused', 'призупинено'), ('cancelled', 'скасовано'),
    ('failed', 'помилка'), ('complete', 'завершено'),
])
def test_saved_job_state_localization_does_not_change_raw_state(tmp_path, state, caption):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    row = dict(id='a' * 32, title='Назва {raw}', status=state, inputs=1, completed=0)
    view.service.saved_rows = (row,)
    view.refresh(); finish()
    assert view.jobs_list.items == ['Назва {raw} — ' + caption + ' — 0/1 — aaaaaaaa']
    assert view.rows[0]['status'] == state


@pytest.mark.parametrize('phase,caption', [
    ('Inspected local audio streams', 'Перевірено локальні аудіопотоки'),
    ('Retained the reviewed original', 'Збережено перевірений оригінал'),
    ('Converting the selected audio stream', 'Перетворення вибраного аудіопотоку'),
    ('Verified an audio result', 'Перевірено аудіорезультат'),
    ('external {raw} Ω', 'external {raw} Ω'),
])
def test_progress_caption_localizes_only_current_generation(tmp_path, phase, caption):
    view, _ = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    view.session.busy, view.session.generation = True, 2
    view._progress(2, 1, 3, phase)
    assert view.status.value == '1/3: ' + caption
    view._progress(1, 3, 3, 'stale')
    assert view.status.value == '1/3: ' + caption


def test_codec_duration_warning_keeps_limits_in_both_languages(tmp_path):
    view, _ = view_fixture(tmp_path)
    assert 'not qualified' in ui._duration_note(('wma', 'aac'), view._t)
    view.frame.ui_language = 'uk'
    note = ui._duration_note(('wma', 'aac'), view._t)
    assert 'не підтверджено' in note and 'не підтверджує тривалість' in note
    assert 'WAV' in note and 'FLAC' in note
    assert ui._duration_note(('flac',), view._t) == ''


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('diagnostic,uk', [
    ('Choose files explicitly from a folder with more than 4096 entries.',
     'Явно виберіть файли з папки, що містить понад 4096 елементів.'),
    ('Choose at most 1000 explicit media files per job.',
     'Явно виберіть не більше 1000 медіафайлів на завдання.'),
    ('The selected media folder changed; choose it again.',
     'Вибрана папка медіа змінилася; виберіть її повторно.'),
    ('No supported media filenames were found directly in that folder.',
     'У цій папці не знайдено підтримуваних медіафайлів.'),
    ("Choose one of the existing supported audio formats.",
     "Виберіть один із наявних підтримуваних аудіоформатів."),
    ("Choose a supported output sample rate.",
     "Виберіть підтримувану частоту дискретизації виходу."),
    ("Choose 16-bit or 24-bit integer PCM.",
     "Виберіть 16-бітний або 24-бітний цілочисловий PCM."),
    ("PCM bit depth applies only to WAV, AIFF or FLAC outputs.",
     "Розрядність PCM застосовується лише до вихідних форматів WAV, AIFF або FLAC."),
    ("The existing Opus and WMAv2 profiles require 48000 Hz; choose that rate explicitly.",
     "Наявні профілі Opus і WMAv2 потребують 48000 Гц; явно виберіть цю частоту."),
    ("Mono Opus supports at most 256 kbit/s; choose a lower bitrate or stereo.",
     "Моно Opus підтримує не більше 256 кбіт/с; виберіть нижчий бітрейт або стерео."),
    ("MP3 does not support 96000 Hz; choose a lower sample rate.",
     "MP3 не підтримує 96000 Гц; виберіть нижчу частоту дискретизації."),
    ("The selected media library has changed; reopen the tool.",
     "Вибрана медіабібліотека змінилася; відкрийте інструмент повторно."),
    ("Choose between one and 1000 explicit local media files.",
     "Явно виберіть від одного до 1000 локальних медіафайлів."),
    ("Inspect and explicitly select a stream for every media input.",
     "Перевірте й явно виберіть потік для кожного вхідного медіафайла."),
    ("Increase the job allowance to retain inputs and create verified outputs.",
     "Збільште ліміт завдання, щоб зберегти вхідні файли й створити перевірені результати."),
    ("Inspect all selected media with the same installed processor.",
     "Перевірте всі вибрані медіафайли тим самим установленим рушієм."),
    ("A retained media file has changed size.",
     "Розмір збереженого медіафайла змінився."),
    ("Retained media bytes differ from their verified checksum.",
     "Байти збереженого медіафайла не відповідають перевіреній контрольній сумі."),
    ("The copied media differs from the exact reviewed inspection.",
     "Скопійований медіафайл не відповідає точним даним попередньої перевірки."),
    ("A previously acknowledged media output is missing.",
     "Раніше підтверджений вихідний медіафайл відсутній."),
    ("The remaining job disk allowance cannot hold another verified result.",
     "Залишку дискового ліміту завдання недостатньо для ще одного перевіреного результату."),
    ("Choose a new output folder outside the private library.",
     "Виберіть нову вихідну папку за межами приватної бібліотеки."),
    ("Finish the media batch before exporting its complete results.",
     "Завершіть пакет медіафайлів перед експортом усіх його результатів."),
    ("The selected export parent changed; choose it again.",
     "Вибрана батьківська папка експорту змінилася; виберіть її повторно."),
    ('external {raw} Ω', 'external {raw} Ω'),
    ('', 'Не вдалося завершити локальну медіаоперацію.'),
])
def test_async_media_failure_uses_owning_dialog_without_losing_diagnostic(
        tmp_path, language, diagnostic, uk):
    view, finish = view_fixture(tmp_path, language)

    def fail():
        raise ValueError(diagnostic)

    complete = Mock()
    assert view.session.submit('Synthetic folder inspection', fail, complete, kind='folder')
    finish()
    en = diagnostic or 'The local media operation could not complete.'
    assert view.status.value == (uk if language == 'uk' else en)
    complete.assert_not_called()
    assert not view.session.busy and not view.session.closed
    assert view.buttons['files'].enabled


@pytest.mark.parametrize('language,expected', [
    ('en', 'The media item exceeded its selected time allowance.'),
    ('uk', 'Перевищено вибраний ліміт часу на обробку медіафайла.'),
])
def test_media_worker_deadline_is_not_reported_as_file_access_failure(tmp_path, language, expected):
    view, finish = view_fixture(tmp_path, language)
    prepare_view(view, finish, tmp_path / 'selected.wav')
    job = view.current_job
    view.service.run = Mock(side_effect=TimeoutError('The media item exceeded its selected time allowance.'))
    view.service.verify = Mock()
    view.start()
    finish()
    assert view.status.value == expected
    assert view.current_job == job and view.buttons['start'].enabled
    assert not view.session.busy and not view.buttons['export'].enabled
    view.service.verify.assert_not_called()


@pytest.mark.parametrize('language,expected', [
    ('en', 'Stopping; waiting for the current worker and file checks to finish.'),
    ('uk', 'Зупинення: очікування завершення поточного процесу та перевірок файлів.'),
])
def test_media_session_preserves_generic_stop_message_and_owned_settlement(
        tmp_path, language, expected):
    view, finish = view_fixture(tmp_path, language)
    complete = Mock()
    assert view.session.submit('Synthetic folder inspection', lambda: None, complete, kind='folder')
    view.session.stop()
    assert view.status.value == expected
    assert view.session.busy and view.session.cancel.is_set()
    finish()
    complete.assert_not_called()
    assert not view.session.busy and not view.session.closed
    assert view.status.value == ('Зупинено. Підготовлені файли й завершені результати залишаються доступними для перегляду.'
                                 if language == 'uk' else
                                 'Stopped. Prepared inputs and completed files remain available for review.')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('fmt,rate,channels,bits,bitrate,en,uk', [
    ('mp3', 48000, 2, 24, 192,
     'PCM bit depth applies only to WAV, AIFF or FLAC outputs.',
     'Розрядність PCM застосовується лише до вихідних форматів WAV, AIFF або FLAC.'),
    ('opus', 24000, 2, 16, 192,
     'The existing Opus and WMAv2 profiles require 48000 Hz; choose that rate explicitly.',
     'Наявні профілі Opus і WMAv2 потребують 48000 Гц; явно виберіть цю частоту.'),
    ('opus', 48000, 1, 16, 320,
     'Mono Opus supports at most 256 kbit/s; choose a lower bitrate or stereo.',
     'Моно Opus підтримує не більше 256 кбіт/с; виберіть нижчий бітрейт або стерео.'),
    ('mp3', 96000, 2, 16, 192,
     'MP3 does not support 96000 Hz; choose a lower sample rate.',
     'MP3 не підтримує 96000 Гц; виберіть нижчу частоту дискретизації.'),
])
def test_actual_encoder_rejection_is_localized_without_admitting_a_choice(
        tmp_path, language, fmt, rate, channels, bits, bitrate, en, uk):
    view, finish = view_fixture(tmp_path, language)
    view.add_paths((tmp_path / 'Україна Ω.wav',))
    view.inspect()
    finish()
    for field, value in (('format', fmt), ('sample_rate', rate),
                         ('channels', channels), ('pcm_bits', bits)):
        view.fields[field].SetSelection(ui._CHOICES[field].index(value))
    view.fields['bitrate_kbps'].SetValue(bitrate)
    view.apply_all_single()
    assert view.status.value == (uk if language == 'uk' else en)
    assert not view.setup.choices and not view.buttons['prepare'].enabled
    assert view.current_job is None and not view.session.busy
    assert [call[0] for call in view.service.calls] == ['inspect']


@pytest.mark.parametrize('action', ['start', 'verify'])
@pytest.mark.parametrize('refusal', ['busy', 'frame-working', 'declined', 'closed',
                                    'stale-library', 'dispatch-error'])
def test_res08_refused_output_operation_keeps_previous_verification(tmp_path, action, refusal):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'Україна Ω.wav')
    view.verify()
    finish()
    previous = view.summary
    labels = list(view.outputs.items)
    calls = list(view.service.calls)
    assert previous is not None and labels and view.buttons['export'].enabled

    if refusal == 'busy':
        view.session.busy = True
    elif refusal == 'frame-working':
        view.frame.working = True
    elif refusal == 'declined':
        view.frame.run_job = Mock(return_value=False)
    elif refusal == 'closed':
        view.session.closed = True
    elif refusal == 'stale-library':
        view.frame.library = SimpleNamespace(root=tmp_path / 'other')
    elif refusal == 'dispatch-error':
        view.frame.run_job = Mock(side_effect=RuntimeError('dispatch refused'))

    getattr(view, action)()
    assert view.summary is previous
    assert view.outputs.items == labels
    assert view.service.calls == calls


@pytest.mark.parametrize('action', ['start', 'verify'])
@pytest.mark.parametrize('failure', [False, True])
@pytest.mark.parametrize('synchronous', [False, True])
def test_res08_admitted_output_operation_replaces_or_invalidates_evidence(
        tmp_path, action, failure, synchronous):
    view, finish = view_fixture(tmp_path)
    prepare_view(view, finish, tmp_path / 'Україна Ω.wav')
    view.verify()
    finish()
    previous = view.summary
    assert previous is not None and view.buttons['export'].enabled
    if failure:
        view.service.verify = Mock(side_effect=ValueError('bad bytes'))
    if synchronous:
        original = view.frame.run_job

        def immediate(*args, **kwargs):
            original(*args, **kwargs)
            view.frame.finish()

        view.frame.run_job = immediate

    getattr(view, action)()
    if not synchronous:
        assert view.summary is None and not view.outputs.items
        assert not view.buttons['export'].enabled
        finish()
    if failure:
        assert view.summary is None and not view.outputs.items
        assert not view.buttons['export'].enabled
        assert 'bad bytes' in view.status.value
    else:
        assert view.summary is not previous and view.summary['completed'] == 1
        assert view.outputs.items and view.buttons['export'].enabled



def export_focus_fixture(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.current_job = 'a' * 32
    view.summary = dict(completed=1, total=1)
    view.controls()
    trace = []

    class Choice:
        def __init__(self, kind, value):
            self.kind, self.value = kind, value
        def ShowModal(self):
            trace.append(('show', self.kind))
            return 1
        def GetPath(self):
            return self.value
        def GetValue(self):
            return self.value
        def Destroy(self):
            trace.append(('destroy', self.kind))

    view.wx.ID_OK = 1
    view.wx.DD_DEFAULT_STYLE, view.wx.DD_DIR_MUST_EXIST = 0, 1
    view.wx.DirDialog = lambda *a, **k: Choice('parent', str(tmp_path))
    view.wx.TextEntryDialog = lambda *a, **k: Choice('name', 'Результат Ω')
    view.service.export = Mock(return_value=tmp_path / 'Результат Ω')
    original = view.frame.run_job

    def submit(*args, **kwargs):
        assert trace == [('show', 'parent'), ('destroy', 'parent'),
                         ('show', 'name'), ('destroy', 'name')]
        if view.dialog.IsShown() and view.dialog.IsModal() and view.dialog.IsActive():
            assert view.status.HasFocus()
        trace.append(('submit', 'export'))
        return original(*args, **kwargs)

    view.frame.run_job = submit
    view.buttons['export'].SetFocus()
    return view, finish, trace


@pytest.mark.parametrize('synchronous', [False, True])
def test_export_retires_both_modals_before_dispatch_and_returns_owned_focus(tmp_path, synchronous):
    view, finish, trace = export_focus_fixture(tmp_path)
    if synchronous:
        submit = view.frame.run_job
        def immediate(*args, **kwargs):
            submit(*args, **kwargs)
            view.frame.finish()
        view.frame.run_job = immediate
    view.export()
    if not synchronous:
        assert view.session.busy and view.status.HasFocus()
        assert not view.buttons['export'].IsEnabled()
        finish()
    assert not view.session.busy and view.buttons['export'].IsEnabled()
    assert view.buttons['export'].HasFocus()
    assert 'Verified audio and provenance exported' in view.status.value
    view.service.export.assert_called_once()
    assert trace[-1] == ('submit', 'export')


@pytest.mark.parametrize('interruption', ['user-control', 'other-application', 'hidden', 'nonmodal',
                                          'library-change', 'worker-error'])
def test_export_completion_respects_user_focus_and_current_owner(tmp_path, interruption):
    view, finish, trace = export_focus_fixture(tmp_path)
    view.export()
    if interruption == 'user-control':
        view.buttons['close'].SetFocus()
    elif interruption == 'other-application':
        view.dialog.IsActive = lambda: False
    elif interruption == 'hidden':
        view.dialog.IsShown = lambda: False
    elif interruption == 'nonmodal':
        view.dialog.IsModal = lambda: False
    elif interruption == 'library-change':
        view.frame.library = SimpleNamespace(root=tmp_path / 'different')
    elif interruption == 'worker-error':
        view.service.export.side_effect = ValueError('Synthetic export failure')
    finish()
    assert not view.buttons['export'].HasFocus()
    if interruption == 'user-control':
        assert view.buttons['close'].HasFocus()
    elif interruption == 'worker-error':
        assert view.status.HasFocus() and 'Synthetic export failure' in view.status.value
    elif interruption == 'library-change':
        assert view.session.closed


def test_stale_export_completion_cannot_replace_newer_status_or_focus(tmp_path):
    view, finish, trace = export_focus_fixture(tmp_path)
    view.export()
    finish()
    old_generation = view.session.generation
    view.session.generation += 1
    view.status.ChangeValue('Newer operation')
    view.status.SetFocus()
    view._exported(view.current_job, old_generation)
    assert view.status.value == 'Newer operation' and view.status.HasFocus()


@pytest.mark.parametrize('interruption', ['other-application', 'hidden', 'nonmodal', 'library-change'])
def test_export_modal_teardown_cannot_focus_an_inactive_or_retired_owner(tmp_path, interruption):
    view, finish, trace = export_focus_fixture(tmp_path)
    original = view.wx.TextEntryDialog

    def chooser(*args, **kwargs):
        dialog = original(*args, **kwargs)
        destroy = dialog.Destroy
        def dismissed():
            destroy()
            if interruption == 'other-application':
                view.dialog.IsActive = lambda: False
            elif interruption == 'hidden':
                view.dialog.IsShown = lambda: False
            elif interruption == 'nonmodal':
                view.dialog.IsModal = lambda: False
            else:
                view.frame.library = SimpleNamespace(root=tmp_path / 'different')
        dialog.Destroy = dismissed
        return dialog

    view.wx.TextEntryDialog = chooser
    view.export()
    assert not view.status.HasFocus()
    if interruption == 'library-change':
        assert not view.session.busy and view.frame.pending is None
        view.service.export.assert_not_called()
    else:
        finish()
        assert not view.status.HasFocus()



def export_view(tmp_path, *, hook=lambda view, phase: None, accepted=True):
    view, finish = view_fixture(tmp_path)
    view.dialog = Mock()
    view.current_job = 'a' * 32
    view.definition = {'id': view.current_job, 'inputs': [{}]}
    view.summary = {'id': view.current_job, 'completed': 1, 'total': 1, 'outputs': []}
    view.service.export = Mock(return_value=tmp_path / 'Аудіо Ω')
    dialogs = []

    class Picker:
        def __init__(self, phase):
            self.phase = phase
            self.destroyed = False
            dialogs.append(self)

        def ShowModal(self):
            hook(view, self.phase)
            return 1 if accepted else 0

        def GetPath(self):
            return str(tmp_path)

        def GetValue(self):
            return 'Аудіо Ω'

        def Destroy(self):
            self.destroyed = True
            hook(view, self.phase + '-destroy')

    view.wx.ID_OK = 1
    view.wx.DD_DEFAULT_STYLE = view.wx.DD_DIR_MUST_EXIST = 0
    view.wx.DirDialog = lambda *args, **kwargs: Picker('parent')
    view.wx.TextEntryDialog = lambda *args, **kwargs: Picker('name')
    return view, finish, dialogs


@pytest.mark.parametrize('phase', ['parent', 'parent-destroy', 'name', 'name-destroy'])
@pytest.mark.parametrize('change', ['job', 'review', 'operation'])
def test_media_export_never_adopts_another_review_during_modal_selection(tmp_path, phase, change):
    def replace(view, at):
        if at != phase:
            return
        if change == 'job':
            view.current_job = 'b' * 32
            view.definition = {'id': view.current_job, 'inputs': [{}]}
        elif change == 'review':
            view.summary = dict(view.summary)
        else:
            # A different operation may settle during a native modal loop.
            view.session.generation += 1
        view.status.ChangeValue('Newer review remains selected')

    view, _, dialogs = export_view(tmp_path, hook=replace)
    view.export()
    assert view.frame.calls == []
    view.service.export.assert_not_called()
    assert view.status.value == 'Newer review remains selected'
    assert all(picker.destroyed for picker in dialogs)


@pytest.mark.parametrize('state', ['busy', 'working', 'closed', 'closing', 'incomplete'])
def test_media_export_refuses_unavailable_or_incomplete_review_before_picker(tmp_path, state):
    view, _, dialogs = export_view(tmp_path)
    if state == 'busy':
        view.session.busy = True
    elif state == 'working':
        view.frame.working = True
    elif state == 'closed':
        view.session.closed = True
    elif state == 'closing':
        view.frame._closing = True
    else:
        view.summary['completed'] = 0
    view.export()
    assert dialogs == []
    assert view.frame.calls == []
    view.service.export.assert_not_called()


def test_media_export_modal_reentry_dispatches_only_one_reviewed_job(tmp_path):
    entered = False

    def reenter(view, phase):
        nonlocal entered
        if phase == 'parent' and not entered:
            entered = True
            view.export()

    view, finish, dialogs = export_view(tmp_path, hook=reenter)
    view.export()
    assert len(dialogs) == 2
    assert all(picker.destroyed for picker in dialogs)
    assert len(view.frame.calls) == 1
    finish()
    assert view.service.export.call_count == 1
    assert view.service.export.call_args.args == ('a' * 32, tmp_path / 'Аудіо Ω')


def test_media_export_cancellation_releases_modal_for_next_explicit_attempt(tmp_path):
    view, finish, dialogs = export_view(tmp_path, accepted=False)
    summary = view.summary
    view.export()
    assert len(dialogs) == 1 and dialogs[0].destroyed
    assert view.frame.calls == [] and view.summary is summary
    view.wx.DirDialog = lambda *args, **kwargs: SimpleNamespace(
        ShowModal=lambda: 1, GetPath=lambda: str(tmp_path), Destroy=lambda: None)
    view.wx.TextEntryDialog = lambda *args, **kwargs: SimpleNamespace(
        ShowModal=lambda: 1, GetValue=lambda: 'Аудіо Ω', Destroy=lambda: None)
    view.export()
    assert len(view.frame.calls) == 1
    finish()
    view.service.export.assert_called_once()


@pytest.mark.parametrize('change', ['library', 'job', 'definition', 'review',
                                    'generation', 'working', 'close-requested'])
def test_export_focus_callback_cannot_replace_the_review_before_dispatch(tmp_path, change):
    view, _, dialogs = export_view(tmp_path)
    focus = view.status.SetFocus

    def dispatched_focus():
        assert len(dialogs) == 2 and all(picker.destroyed for picker in dialogs)
        focus()
        if change == 'library':
            view.frame.library = SimpleNamespace(root=tmp_path / 'different')
        elif change == 'job':
            view.current_job = 'b' * 32
        elif change == 'definition':
            view.definition = dict(view.definition)
        elif change == 'review':
            view.summary = dict(view.summary)
        elif change == 'generation':
            view.session.generation += 1
        elif change == 'working':
            view.frame.working = True
        elif change == 'close-requested':
            view.session.close_requested = True
        view.status.ChangeValue('Newer review remains selected after native focus')

    view.status.SetFocus = dispatched_focus
    view.export()
    assert view.frame.calls == [] and view.frame.pending is None
    view.service.export.assert_not_called()
    assert view.status.value == 'Newer review remains selected after native focus'
    assert not view._export_modal


def test_export_focus_callback_reentry_cannot_open_another_pair_of_pickers(tmp_path):
    view, finish, dialogs = export_view(tmp_path)
    focus = view.status.SetFocus

    def dispatched_focus():
        focus()
        view.export()

    view.status.SetFocus = dispatched_focus
    view.export()
    assert len(dialogs) == 2 and all(picker.destroyed for picker in dialogs)
    assert len(view.frame.calls) == 1 and not view._export_modal
    finish()
    view.service.export.assert_called_once()
    assert view.buttons['export'].HasFocus()


def input_picker_fixture(tmp_path, action, callback=lambda: None, phase='destroy', accepted=True):
    view, finish = view_fixture(tmp_path)
    trace = []
    selected = str(tmp_path / ('ffmpeg.exe' if action == 'choose_runtime' else 'Україна Ω.wav'))
    if action == 'add_folder':
        selected = str(tmp_path)
        (tmp_path / 'Україна Ω.wav').write_bytes(b'local synthetic input')
    class Picker:
        def ShowModal(self):
            trace.append('show')
            if phase == 'show':
                callback(view)
            return 1 if accepted else 0
        def GetPath(self):
            trace.append('read')
            return selected
        def GetPaths(self):
            return [self.GetPath()]
        def Destroy(self):
            trace.append('destroy')
            if phase == 'destroy':
                callback(view)
    view.wx.ID_OK = 1
    view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST, view.wx.FD_MULTIPLE = 1, 2, 4
    view.wx.DD_DEFAULT_STYLE, view.wx.DD_DIR_MUST_EXIST = 1, 2
    view.wx.FileDialog = view.wx.DirDialog = lambda *a, **k: Picker()
    return view, finish, trace, selected


@pytest.mark.parametrize('action', ['add_files', 'add_folder', 'choose_runtime'])
@pytest.mark.parametrize('phase', ['show', 'destroy'])
def test_res08_input_picker_does_not_mutate_replaced_draft(tmp_path, action, phase):
    def replace(view):
        view.new()
        view.add_paths((tmp_path / 'replacement.wav',))
        view.report('replacement status')
    view, finish, trace, selected = input_picker_fixture(tmp_path, action, replace, phase)
    getattr(view, action)()
    assert trace[-1] == 'destroy'
    assert view.sources == (str(tmp_path / 'replacement.wav'),)
    assert view.service.ffmpeg is None
    assert view.status.value == 'replacement status'
    assert not view.frame.calls and not view.session.busy


@pytest.mark.parametrize('action', ['add_files', 'add_folder', 'choose_runtime'])
def test_res08_input_picker_retires_before_accepting_current_selection(tmp_path, action):
    def before_accept(view):
        assert not view.sources
        assert view.service.ffmpeg is None
        assert not view.frame.calls and not view.session.busy
    view, finish, trace, selected = input_picker_fixture(tmp_path, action, before_accept)
    getattr(view, action)()
    assert trace == ['show', 'read', 'destroy']
    if action == 'add_folder':
        assert view.session.busy and len(view.frame.calls) == 1
        finish()
        assert view.sources == (str(tmp_path / 'Україна Ω.wav'),)
    elif action == 'add_files':
        assert view.sources == (selected,)
    else:
        assert view.service.ffmpeg == selected
        assert view.runtime.value == selected


def test_res08_runtime_picker_cannot_replace_processor_after_worker_admission(tmp_path):
    def start(view):
        view.start()
        assert view.session.busy
    view, finish, trace, selected = input_picker_fixture(tmp_path, 'choose_runtime', start)
    prepare_view(view, finish, tmp_path / 'existing.wav')
    view.service.ffmpeg = 'reviewed-ffmpeg.exe'
    view.runtime.ChangeValue('reviewed-ffmpeg.exe')
    view.choose_runtime()
    assert trace == ['show', 'read', 'destroy']
    assert view.service.ffmpeg == view.runtime.value == 'reviewed-ffmpeg.exe'
    assert view.session.busy
    finish()
    assert view.summary['completed'] == 1


@pytest.mark.parametrize('action', ['add_files', 'add_folder', 'choose_runtime'])
def test_res08_input_picker_blocks_reentry_and_releases_after_cancel(tmp_path, action):
    def reenter(view):
        view.add_files()
        view.add_folder()
        view.choose_runtime()
    view, finish, trace, selected = input_picker_fixture(tmp_path, action, reenter, 'show', False)
    getattr(view, action)()
    getattr(view, action)()
    assert trace == ['show', 'destroy', 'show', 'destroy']
    assert not view.sources and view.service.ffmpeg is None
    assert not view.frame.calls and not view.session.busy


def preset_picker_fixture(tmp_path, hook=lambda view: None, phase='destroy', accepted=True):
    view, finish = view_fixture(tmp_path)
    trace = []
    name = 'Мій {preset} Ω'
    class Picker:
        def ShowModal(self):
            trace.append('show')
            if phase == 'show':
                hook(view)
            return 1 if accepted else 0
        def GetValue(self):
            trace.append('read')
            return name
        def Destroy(self):
            trace.append('destroy')
            if phase == 'destroy':
                hook(view)
    view.wx.ID_OK = 1
    view.wx.TextEntryDialog = lambda *a, **k: Picker()
    return view, finish, trace, name


@pytest.mark.parametrize('phase', ['show', 'destroy'])
@pytest.mark.parametrize('change', ['new_draft', 'different_preset', 'invalid_preset'])
def test_res08_preset_picker_rejects_stale_review(tmp_path, phase, change):
    def replace(view):
        if change == 'new_draft':
            view.new()
            view.add_paths((tmp_path / 'replacement.wav',))
        elif change == 'different_preset':
            view.fields['title'].SetValue('different title')
        else:
            view.fields['format'].SetSelection(-1)
        view.report('replacement status')
    view, finish, trace, name = preset_picker_fixture(tmp_path, replace, phase)
    view.save_preset()
    assert trace[-1] == 'destroy'
    assert not view.service.named and not view.frame.calls and not view.session.busy
    assert view.status.value == 'replacement status'


def test_res08_preset_picker_saves_review_only_after_retirement(tmp_path):
    def before_save(view):
        assert not view.frame.calls and not view.session.busy
        assert not view.service.named
    view, finish, trace, name = preset_picker_fixture(tmp_path, before_save)
    view.fields['title'].SetValue('Український заголовок Ω')
    reviewed = ui.preset_from_controls(view.fields)
    view.save_preset()
    assert trace == ['show', 'read', 'destroy']
    assert len(view.frame.calls) == 1 and view.session.busy
    finish()
    assert view.service.named == {name: reviewed.to_dict()}
    assert name in view.status.value


def test_res08_preset_picker_blocks_reentry_and_releases_after_cancel(tmp_path):
    def reenter(view):
        view.save_preset()
        view.choose_runtime()
        view.export()
    view, finish, trace, name = preset_picker_fixture(tmp_path, reenter, 'show', False)
    view.save_preset()
    view.save_preset()
    assert trace == ['show', 'destroy', 'show', 'destroy']
    assert not view.service.named and not view.frame.calls and not view.session.busy


def test_res08_preset_picker_cannot_save_after_worker_admission(tmp_path):
    def start(view):
        view.inspect()
        assert view.session.busy
    view, finish, trace, name = preset_picker_fixture(tmp_path, start)
    view.add_paths((tmp_path / 'input.wav',))
    view.save_preset()
    assert trace == ['show', 'read', 'destroy']
    assert len(view.frame.calls) == 1 and view.session.busy
    finish()
    assert not view.service.named
    assert view.service.calls == [('inspect', (str(tmp_path / 'input.wav'),))]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['arrival', 'outputs', 'controls', 'sync-failure', 'ordinary'])
def test_res08_verified_result_stays_with_owning_saved_job(tmp_path, monkeypatch, language, boundary):
    """An old verification cannot relabel a newly selected job or clear its evidence."""
    import hashlib
    import struct
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic media review Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    sources = [tmp_path / f'Оригінал Ω {index}.wav' for index in range(3)]
    for index, source in enumerate(sources):
        with wave.open(str(source), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000 + index * 1000) * 1200)

    def prepare(title, files):
        values = service.inspect(files)
        identity = service.prepare([MediaChoice(row, row.streams[0].index, ConversionPreset()) for row in values],
            title=title, allowance=ConversionAllowance(disk_bytes=32*1024**2))
        assert service.run(identity)['status'] == 'complete'
        return identity

    first = prepare('First Україна', sources[:2])
    second = prepare('Second Україна', sources[2:])
    # Reopen the ordinary persisted application and service before using handlers.
    app = LibraryApp(app.root)
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    verified = {identity: service.verify(identity) for identity in (first, second)}
    definitions = {identity: service.definition(identity) for identity in (first, second)}
    originals = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}
    retained = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                for identity in (first, second) for path in (service.root / identity).rglob('*')
                if path.is_file() and not path.name.endswith('.lock')}
    view, finish = view_fixture(app.root, language)
    view.frame.library = app
    view.service = service
    view.session = view._make_session(Mock())
    view._selected(first, definitions[first])
    calls = []
    expected_notice = []

    def select_second(*, verify_now):
        if calls:
            return
        calls.append(boundary)
        view._selected(second, definitions[second])
        if verify_now:
            view.verify()
            if view.session.busy:
                finish()
        expected_notice.append(view.status.value)

    if boundary == 'arrival':
        actual = view.session.changed
        def changed():
            actual()
            if not view.session.busy and view.current_job == first:
                select_second(verify_now=False)
        monkeypatch.setattr(view.session, 'changed', changed)
    elif boundary == 'outputs':
        actual = view.outputs.SetItems
        def set_items(values):
            actual(values)
            if values and view.current_job == first:
                select_second(verify_now=True)
        monkeypatch.setattr(view.outputs, 'SetItems', set_items)
    elif boundary == 'controls':
        actual = view.controls
        def controls():
            actual()
            if view.summary is not None and view.summary.get('id') == first:
                select_second(verify_now=True)
        monkeypatch.setattr(view, 'controls', controls)
    elif boundary == 'sync-failure':
        actual = service.verify
        def verify(identity, **kwargs):
            if identity == first:
                raise ValueError('Controlled first verification failure')
            return actual(identity, **kwargs)
        monkeypatch.setattr(service, 'verify', verify)
        run_job = view.frame.run_job
        def immediate(*args, **kwargs):
            run_job(*args, **kwargs)
            finish()
        monkeypatch.setattr(view.frame, 'run_job', immediate)
        report = view.report
        def reporting(message):
            report(message)
            if 'Controlled first verification failure' in message:
                select_second(verify_now=True)
        monkeypatch.setattr(view, 'report', reporting)

    view.verify()
    if view.session.busy:
        finish()
    assert not view.session.busy and not view.session.closed
    if boundary == 'ordinary':
        assert view.current_job == first and view.summary == verified[first]
        assert view.buttons['export'].enabled
    else:
        assert calls == [boundary] and view.current_job == second
        assert view.definition is definitions[second]
        assert view.status.value == expected_notice[0]
        if boundary == 'arrival':
            assert view.summary is None and not view.outputs.items and not view.buttons['export'].enabled
            view.verify()
            if view.session.busy:
                finish()
        assert view.summary == verified[second]
        assert len(view.outputs.items) == 1 and view.buttons['export'].enabled
        assert verified[second]['outputs'][0]['path'] in view.outputs.items[0]
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in retained.items())
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in originals.items())
    assert broker.snapshot()['leases'] == []


def _check_res08_saved_review_owner(app, service, broker, tmp_path, monkeypatch, language, boundary):
    """Use actual retained jobs and the ordinary saved-job review command."""
    import hashlib
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg

    jobs = service.jobs()
    first = next(row['id'] for row in jobs if row['inputs'] == 2)
    second = next(row['id'] for row in jobs if row['inputs'] == 1)
    first_summary = service.verify(first)
    second_summary = service.verify(second)
    retained = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                for identity in (first, second) for path in (service.root / identity).rglob('*')
                if path.is_file() and not path.name.endswith('.lock')}
    view, finish = view_fixture(app.root, language)
    view.frame.library = app
    view.service = service
    view.session = view._make_session(Mock())

    def drain():
        if view.session.busy:
            finish()
        assert not view.session.busy and not view.session.closed

    def select(identity):
        view.jobs_list.SetSelection(next(index for index, row in enumerate(view.rows) if row['id'] == identity))

    view.refresh()
    drain()
    select(first)
    view.load()
    drain()
    view.verify()
    drain()
    assert view.summary == first_summary and view.buttons['export'].enabled
    first_definition = view.definition
    select(second)
    reached, notices = [], []
    draft_path = tmp_path / 'Новий Ω.wav'
    draft_path.write_bytes(b'Not read before explicit inspection')
    old_definition = service.definition
    definition_calls = []

    def observed(identity):
        definition_calls.append(('original', identity))
        return old_definition(identity)

    monkeypatch.setattr(service, 'definition', observed)
    changed = view.session.changed

    def change():
        changed()
        if reached or boundary == 'ordinary':
            return
        if (view.session.busy != (boundary == 'admission-service')):
            return
        reached.append(boundary)
        if boundary == 'selection':
            select(first)
        elif boundary == 'new-draft':
            view.new()
            view.add_paths((draft_path,))
        else:
            replacement = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
            actual = replacement.definition
            def replacement_read(identity):
                definition_calls.append(('replacement', identity))
                return actual(identity)
            monkeypatch.setattr(replacement, 'definition', replacement_read)
            view.service = replacement
        notices.append(view.status.value)

    monkeypatch.setattr(view.session, 'changed', change)
    view.load()
    drain()
    monkeypatch.setattr(view.session, 'changed', changed)
    if boundary == 'ordinary':
        assert not reached and view.current_job == second and view.summary is None
    else:
        assert reached == [boundary]
        if boundary == 'new-draft':
            assert view.current_job is None and view.definition is None and view.summary is None
            assert view.sources == (str(draft_path.absolute()),) and view.source_list.items == list(view.sources)
            assert view.buttons['files'].enabled and not view.buttons['export'].enabled
        else:
            assert view.current_job == first and view.definition is first_definition
            assert view.summary == first_summary and view.buttons['export'].enabled
        if boundary != 'admission-service':
            assert view.status.value == notices[0]
        assert not any(owner == 'replacement' for owner, _ in definition_calls)
        if boundary == 'admission-service':
            assert not definition_calls
        # Fresh explicit review must still work on the currently selected service.
        select(second)
        view.load()
        drain()
    assert view.current_job == second and view.summary is None
    view.verify()
    drain()
    assert view.summary == second_summary and len(view.outputs.items) == 1 and view.buttons['export'].enabled
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in retained.items())
    assert service.verify(first) == first_summary and service.verify(second) == second_summary
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['ordinary', 'selection', 'new-draft', 'arrival-service', 'admission-service'])
def test_res08_saved_review_rejects_retired_selection_or_draft(tmp_path, monkeypatch, language, boundary):
    import struct
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic saved media Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    paths = [tmp_path / f'Оригінал Ω {index}.wav' for index in range(3)]
    for index, path in enumerate(paths):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000 + index * 1000) * 1200)
    for sources in (paths[:2], paths[2:]):
        identity = service.prepare([MediaChoice(row, row.streams[0].index, ConversionPreset())
            for row in service.inspect(sources)], allowance=ConversionAllowance(disk_bytes=32*1024**2))
        assert service.run(identity)['status'] == 'complete'
    original_bytes = {path: path.read_bytes() for path in paths}
    app = LibraryApp(app.root)
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    _check_res08_saved_review_owner(app, service, broker, tmp_path, monkeypatch, language, boundary)
    assert all(path.read_bytes() == value for path, value in original_bytes.items())


def _check_res08_worker_review_owner(app, service, broker, tmp_path, monkeypatch, language, operation, boundary):
    """A retired review must not enter the backend or mutate its saved batch."""
    import hashlib
    from carr_library.audio import media_worker
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg

    jobs = service.jobs()
    first = next(row['id'] for row in jobs if row['inputs'] == 2)
    second = next(row['id'] for row in jobs if row['inputs'] == 1)
    previous = service.verify(first)
    other = service.verify(second)
    assert previous['completed'] == 1 and other['completed'] == 1
    retained = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                for identity in (first, second) for path in (service.root / identity).rglob('*')
                if path.is_file() and not path.name.endswith('.lock')}
    view, finish = view_fixture(app.root, language)
    view.frame.library = app
    view.service = service
    view.session = view._make_session(Mock())
    view.refresh()
    finish()
    view.jobs_list.SetSelection(next(i for i, row in enumerate(view.rows) if row['id'] == first))
    view.load()
    finish()
    assert view.current_job == first
    view.verify()
    finish()
    assert view.summary == previous
    calls, retired = [], []
    real_run, real_verify = service.run, service.verify
    actual_convert, encoded = media_worker.convert_item, []

    def observed_convert(job_dir, definition, row, *args, **kwargs):
        encoded.append(row['index'])
        return actual_convert(job_dir, definition, row, *args, **kwargs)

    monkeypatch.setattr(media_worker, 'convert_item', observed_convert)

    def observed_run(identity, **kwargs):
        calls.append(('original-run', identity))
        return real_run(identity, **kwargs)

    def observed_verify(identity, **kwargs):
        calls.append(('original-verify', identity))
        return real_verify(identity, **kwargs)

    monkeypatch.setattr(service, 'run', observed_run)
    monkeypatch.setattr(service, 'verify', observed_verify)

    def retire():
        if retired:
            return
        retired.append(True)
        if boundary == 'service':
            replacement = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
            run, verify = replacement.run, replacement.verify
            def replacement_run(identity, **kwargs):
                calls.append(('replacement-run', identity))
                return run(identity, **kwargs)
            def replacement_verify(identity, **kwargs):
                calls.append(('replacement-verify', identity))
                return verify(identity, **kwargs)
            monkeypatch.setattr(replacement, 'run', replacement_run)
            monkeypatch.setattr(replacement, 'verify', replacement_verify)
            view.service = replacement
        elif boundary == 'definition':
            # Native admission can retire the reviewed definition before the
            # queued worker starts, even if the same job identifier is visible.
            view.definition = dict(view.definition)

    changed = view.session.changed
    def changed_owner():
        changed()
        if view.session.busy and boundary != 'ordinary':
            retire()
    monkeypatch.setattr(view.session, 'changed', changed_owner)
    (view.start if operation == 'run' else view.verify)()
    if view.session.busy:
        finish()
    monkeypatch.setattr(view.session, 'changed', changed)
    assert not view.session.busy and not view.session.closed
    if boundary != 'ordinary':
        assert retired == [True]
        assert calls == [] and encoded == []
        assert real_verify(first) == previous
        assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in retained.items())
        # The user can explicitly reselect the saved job on the current service
        # and retry without re-encoding the already committed first result.
        view.load()
        if view.session.busy:
            finish()
        assert view.current_job == first
        view.start()
        if view.session.busy:
            finish()
        assert view.summary['completed'] == 2 and view.buttons['export'].enabled
        assert encoded == [2]
    elif operation == 'run':
        assert calls == [('original-run', first), ('original-verify', first)]
        assert view.summary['completed'] == 2 and view.buttons['export'].enabled and encoded == [2]
    else:
        assert calls == [('original-verify', first)] and view.summary == previous and encoded == []
    assert real_verify(second) == other
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value
               for path, value in retained.items()
               if path.name != 'job.json')
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('operation', ['run', 'verify'])
@pytest.mark.parametrize('boundary', ['service', 'definition', 'ordinary'])
def test_res08_output_worker_does_not_enter_retired_review(tmp_path, monkeypatch, language, operation, boundary):
    import struct
    import wave
    from threading import Event
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic worker review Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    paths = [tmp_path / f'Оригінал Ω {index}.wav' for index in range(3)]
    for index, path in enumerate(paths):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000 + index * 1000) * 1200)
    first, second = [service.prepare([MediaChoice(row, row.streams[0].index, ConversionPreset())
        for row in service.inspect(sources)], allowance=ConversionAllowance(disk_bytes=32*1024**2))
        for sources in (paths[:2], paths[2:])]
    stop = Event()
    with pytest.raises(InterruptedError):
        service.run(first, cancelled=stop.is_set,
            progress=lambda done, total, state: stop.set() if done == 1 else None)
    assert service.run(second)['status'] == 'complete'
    original_bytes = {path: path.read_bytes() for path in paths}
    app = LibraryApp(app.root)
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    _check_res08_worker_review_owner(app, service, broker, tmp_path, monkeypatch, language, operation, boundary)
    assert all(path.read_bytes() == value for path, value in original_bytes.items())


def _check_res08_export_review_owner(app, service, broker, tmp_path, monkeypatch, language, boundary):
    """Export must stay with the reviewed service, generation and output proof."""
    import hashlib
    import json
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.runtime import resolve_ffmpeg

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    job = next(row['id'] for row in service.jobs() if row['inputs'] == 2)
    expected = service.verify(job)
    assert expected['completed'] == expected['total'] == 2
    retained = {path: sha(path) for path in service.root.rglob('*')
                if path.is_file() and not path.name.endswith('.lock')}
    view, finish = view_fixture(app.root, language)
    view.frame.library = app
    view.service = service
    view.session = view._make_session(Mock())

    def drain():
        if view.session.busy:
            finish()
        assert not view.session.busy and not view.session.closed

    view.refresh()
    drain()
    view.jobs_list.SetSelection(next(i for i, row in enumerate(view.rows) if row['id'] == job))
    view.load()
    drain()
    view.verify()
    drain()
    assert view.summary == expected and view.buttons['export'].enabled
    replacement = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    calls, retired, trace = [], [], []
    actual_export, other_export = service.export, replacement.export
    destination = tmp_path / 'Готовий Ω експорт'

    def original_export(identity, target, **kwargs):
        calls.append(('original', identity))
        return actual_export(identity, target, **kwargs)

    def replacement_export(identity, target, **kwargs):
        calls.append(('replacement', identity))
        return other_export(identity, target, **kwargs)

    monkeypatch.setattr(service, 'export', original_export)
    monkeypatch.setattr(replacement, 'export', replacement_export)
    newer_notice = 'Newer review Україна Ω'

    def retire():
        if retired:
            return
        retired.append(boundary)
        if boundary == 'admission-definition':
            view.definition = dict(view.definition)
        else:
            view.service = replacement
        view.status.ChangeValue(newer_notice)

    class Picker:
        def __init__(self, kind, value):
            self.kind, self.value = kind, value
        def ShowModal(self):
            trace.append(('show', self.kind))
            return 1
        def GetPath(self):
            return self.value
        def GetValue(self):
            return self.value
        def Destroy(self):
            trace.append(('destroy', self.kind))
            if boundary == 'modal-service' and self.kind == 'parent':
                retire()

    view.wx.ID_OK = 1
    view.wx.DD_DEFAULT_STYLE, view.wx.DD_DIR_MUST_EXIST = 0, 1
    view.wx.DirDialog = lambda *a, **k: Picker('parent', str(tmp_path))
    view.wx.TextEntryDialog = lambda *a, **k: Picker('name', destination.name)
    changed, focus, report = view.session.changed, view.status.SetFocus, view.report

    def changed_owner():
        changed()
        if view.session.busy and view.session.kind == 'export' and boundary in ('admission-service', 'admission-definition'):
            retire()
        elif not view.session.busy and destination.exists() and boundary == 'arrival-service':
            retire()

    def focused():
        focus()
        if boundary == 'focus-service':
            retire()

    def reported(message):
        report(message)
        if boundary == 'report-service' and destination.exists():
            retire()

    monkeypatch.setattr(view.session, 'changed', changed_owner)
    monkeypatch.setattr(view.status, 'SetFocus', focused)
    monkeypatch.setattr(view, 'report', reported)
    view.buttons['export'].SetFocus()
    view.export()
    drain()
    if boundary in ('modal-service', 'focus-service', 'admission-service', 'admission-definition'):
        assert retired == [boundary] and not calls and not destination.exists()
        # Explicit retry must still use the current service, after both pickers retire.
        monkeypatch.setattr(view.session, 'changed', changed)
        monkeypatch.setattr(view.status, 'SetFocus', focus)
        monkeypatch.setattr(view, 'report', report)
        view.verify()
        drain()
        calls.clear()
        view.export()
        drain()
        assert calls == [('replacement' if view.service is replacement else 'original', job)]
    elif boundary in ('arrival-service', 'report-service'):
        assert retired == [boundary] and calls == [('original', job)]
        assert view.status.value == newer_notice and not view.buttons['export'].HasFocus()
    else:
        assert not retired and calls == [('original', job)]
        assert view.buttons['export'].HasFocus()
    assert all(sha(destination / row['path']) == row['sha256'] for row in expected['outputs'])
    manifest = json.loads((destination / 'media-export.json').read_text(encoding='utf-8'))
    assert manifest['job'] == job and len(manifest['outputs']) == 2
    assert all(sha(path) == value for path, value in retained.items())
    assert service.verify(job) == expected and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['modal-service', 'focus-service', 'admission-service',
    'admission-definition', 'arrival-service', 'report-service', 'ordinary'])
def test_res08_export_worker_and_feedback_keep_review_owner(tmp_path, monkeypatch, language, boundary):
    import struct
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic export Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    paths = [tmp_path / f'Оригінал Ω {index}.wav' for index in range(2)]
    for index, path in enumerate(paths):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000 + index * 1000) * 1200)
    job = service.prepare([MediaChoice(row, row.streams[0].index, ConversionPreset())
        for row in service.inspect(paths)], allowance=ConversionAllowance(disk_bytes=32*1024**2))
    assert service.run(job)['status'] == 'complete'
    originals = {path: path.read_bytes() for path in paths}
    app = LibraryApp(app.root)
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    _check_res08_export_review_owner(app, service, broker, tmp_path, monkeypatch, language, boundary)
    assert all(path.read_bytes() == value for path, value in originals.items())


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['arrival-new', 'arrival-title', 'admission-service', 'ordinary'])
def test_res08_prepare_keeps_reviewed_draft_owner(tmp_path, monkeypatch, language, boundary):
    import hashlib
    import struct
    import wave
    from carr_library.application import LibraryApp
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import ConversionAllowance, MediaChoice
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library.operations.broker import ResourceBroker
    from carr_library.operations.models import ResourceLimits

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic prepared media Україна')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    paths = [tmp_path / f'Оригінал Ω {index}.wav' for index in range(3)]
    for index, path in enumerate(paths):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 1000 + index * 1000) * 1200)
    original_bytes = {path: path.read_bytes() for path in paths}
    old = service.prepare([MediaChoice(row, row.streams[0].index, ConversionPreset())
        for row in service.inspect(paths[:1])], allowance=ConversionAllowance(disk_bytes=32*1024**2))
    assert service.run(old)['status'] == 'complete'
    old_summary = service.verify(old)
    retained = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in (service.root / old).rglob('*')
                if path.is_file() and not path.name.endswith('.lock')}
    app = LibraryApp(app.root)
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    view, finish = view_fixture(app.root, language)
    view.frame.library = app
    view.service = service
    view.session = view._make_session(Mock())
    def drain():
        if view.session.busy:
            finish()
        assert not view.session.busy and not view.session.closed
    view.add_paths((paths[1],))
    view.inspect()
    drain()
    view.apply()
    view.title.ChangeValue('Перевірена Ω')
    reached, notices, calls = [], [], []
    changed = view.session.changed
    def change():
        changed()
        if reached or boundary == 'ordinary' or view.session.busy != (boundary == 'admission-service'):
            return
        reached.append(boundary)
        if boundary == 'arrival-new':
            view.new()
            view.add_paths((paths[2],))
        elif boundary == 'arrival-title':
            view.title.ChangeValue('Нова назва Ω')
        else:
            replacement = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
            actual = replacement.prepare
            def observed(*args, **kwargs):
                calls.append('replacement')
                return actual(*args, **kwargs)
            monkeypatch.setattr(replacement, 'prepare', observed)
            view.service = replacement
        notices.append(view.status.value)
    monkeypatch.setattr(view.session, 'changed', change)
    view.prepare()
    drain()
    monkeypatch.setattr(view.session, 'changed', changed)
    rows = service.jobs()
    if boundary == 'admission-service':
        assert reached == [boundary] and not calls
        assert [row['id'] for row in rows] == [old]
        assert view.current_job is None and view.definition is None
        view.prepare()  # fresh explicit authorization on the current service
        drain()
        rows = service.jobs()
    assert len(rows) == 2
    new = next(row['id'] for row in rows if row['id'] != old)
    if boundary in ('arrival-new', 'arrival-title'):
        assert reached == [boundary]
        assert view.current_job is None and view.definition is None and view.summary is None
        assert view.status.value == notices[0] and not view.buttons['export'].enabled
        if boundary == 'arrival-new':
            assert view.sources == (str(paths[2].absolute()),) and view.source_list.items == list(view.sources)
        else:
            assert view.title.GetValue() == 'Нова назва Ω' and view.sources == (str(paths[1].absolute()),)
        view.refresh()
        drain()
        view.jobs_list.SetSelection(next(index for index, row in enumerate(view.rows) if row['id'] == new))
        view.load()  # explicitly recover the committed preparation
        drain()
    assert view.current_job == new and view.definition['title'] == 'Перевірена Ω'
    assert view.definition['inputs'][0]['name'] == paths[1].name
    view.start()
    drain()
    assert view.summary['completed'] == 1 and view.buttons['export'].enabled
    assert service.verify(old) == old_summary
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == value for path, value in retained.items())
    assert all(path.read_bytes() == value for path, value in original_bytes.items())
    assert broker.snapshot()['leases'] == []

"""Speaker-detection interaction races and immutable editor handoff."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import transcription_diarization as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.test_transcription_subtitles import project
from tests.ui.test_transcription_dialog import Control, session_fixture
from tests.ui.test_transcription_subtitle_editor import dialog_fixture as editor_fixture


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('field,english,ukrainian', [
    ('details', 'Reviewed speaker model', 'Перевірена модель мовців'),
    ('status', 'Speaker detection status', 'Стан розрізнення мовців'),
])
def test_readonly_fields_have_immediately_preceding_native_labels(
        project, tmp_path, monkeypatch, language, field, english, ukrainian):
    """Run the real constructor; sizer order and wx SetName alone are insufficient."""
    created = []

    class RecordedControl(Mock):
        def __init__(self, parent=None, *, kind, **options):
            super().__init__()
            self.parent, self.kind, self.options = parent, kind, options
            self.GetValue.return_value = ''
            created.append(self)

        def _get_child_mock(self, **kwargs):
            return Mock(**kwargs)

    factories = {name: (lambda parent=None, _kind=name, **options:
                        RecordedControl(parent, kind=_kind, **options))
                 for name in ('Dialog', 'StaticText', 'TextCtrl', 'Button')}
    constants = ('DEFAULT_DIALOG_STYLE RESIZE_BORDER VERTICAL HORIZONTAL EXPAND ALL '
                 'LEFT RIGHT TOP TE_MULTILINE TE_READONLY ID_CLOSE ID_ANY '
                 'EVT_BUTTON EVT_TEXT EVT_CLOSE').split()
    wx = SimpleNamespace(**factories, **{name: 1 << i for i, name in enumerate(constants)},
                         BoxSizer=lambda orientation: Mock(),
                         WrapSizer=lambda orientation: Mock(), CallAfter=Mock())
    monkeypatch.setitem(sys.modules, 'wx', wx)
    _, frame, _, _, _ = session_fixture(tmp_path)
    frame.ui_language = language
    view = ui.DiarizationDialog(frame, project, frame=frame, private_root=tmp_path)
    children = [control for control in created if control.parent is view.dialog]
    control = getattr(view, field)
    index = next(i for i, child in enumerate(children) if child is control)
    label = children[index - 1]
    expected = ukrainian if language == 'uk' else english
    assert index > 0 and label.kind == 'StaticText'
    assert label.options['label'] == expected
    control.SetName.assert_called_once_with(expected)
    assert control.options['style'] & wx.TE_READONLY
    # Adding nonfocusable labels preserves the complete existing field/button order.
    assert [child for child in children if child.kind != 'StaticText'] == [
        view.fields['media'], view.buttons['media'],
        view.fields['ffmpeg'], view.buttons['ffmpeg'],
        view.fields['manifest'], view.buttons['manifest'],
        view.details, view.status, view.buttons['review'], view.buttons['start'],
        view.buttons['stop'], view.buttons['close'],
    ]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mutation', ['none', 'uia_name', 'msaa_name', 'provider_error', 'wrong_control'])
def test_native_smoke_requires_both_provider_names_and_retains_failures(monkeypatch, language, mutation):
    """Admission contract only; actual Windows provider execution remains separate."""
    probe_path = Path(__file__).resolve().parents[2] / 'scripts/windows_transcription_smoke.py'
    observe_names = run_path(str(probe_path))['_observe_speaker_native_names']
    captions = (('Перевірена модель мовців', 'Стан розрізнення мовців')
                if language == 'uk' else ('Reviewed speaker model', 'Speaker detection status'))
    view = SimpleNamespace(**{key: SimpleNamespace(GetHandle=lambda handle=handle: handle,
        GetName=Mock(side_effect=AssertionError('wx GetName is not native evidence')))
        for key, handle in (('details', 101), ('status', 102))})
    app, records, requests = object(), [], []

    def observe(actual_app, targets, *, timeout):
        assert actual_app is app and timeout == 10
        requests.extend(targets)
        rows = [{**target, 'uia': dict(result='OBSERVED', name=caption),
                 'msaa': dict(result='OBSERVED', name=caption)}
                for target, caption in zip(targets, captions)]
        if mutation == 'uia_name':
            rows[1]['uia']['name'] = 'Unrelated preceding label'
        elif mutation == 'msaa_name':
            rows[0]['msaa']['name'] = None
        elif mutation == 'provider_error':
            rows[0]['msaa'] = dict(result='ERROR', error='Synthetic COM provider failure')
        elif mutation == 'wrong_control':
            rows[1]['hwnd'] = 999
        return rows

    monkeypatch.setitem(observe_names.__globals__, '_read_native_provider_names', observe)
    if mutation == 'none':
        assert observe_names(app, view, language, records) == records
    else:
        with pytest.raises(AssertionError, match='native name|another control'):
            observe_names(app, view, language, records)
    assert len(records) == 2
    assert [(row['control'], row['hwnd'], row['expected_name']) for row in requests] == [
        ('details', 101, captions[0]), ('status', 102, captions[1])]


@pytest.mark.parametrize('stall', [False, True])
def test_native_name_client_uses_isolated_utf8_and_settles_owned_process(tmp_path, monkeypatch, stall):
    """Actual public protocol child; no Windows accessibility result is simulated."""
    probe_path = Path(__file__).resolve().parents[2] / 'scripts/windows_transcription_smoke.py'
    probe = run_path(str(probe_path))
    fixture = tmp_path / 'provider-protocol.py'
    fixture.write_text(
        'import json, os, sys, time\n'
        'assert sys.flags.isolated == 1 and sys.flags.utf8_mode == 1\n'
        f'time.sleep({5 if stall else 0})\n'
        'print(json.dumps({"client_pid":os.getpid(), "rows":json.loads(sys.argv[2])}, '
        'ensure_ascii=False), flush=True)\n', encoding='utf-8')
    popen, children = probe['subprocess'].Popen, []

    def start(argv, **options):
        assert argv[:5] == [sys.executable, '-I', '-X', 'utf8', '-B']
        assert argv[5:7] == ['-c', probe['_NATIVE_NAME_CLIENT']]
        assert Path(argv[7]) == probe_path.parents[1] / 'tests/ui/probe_catalog_quality_providers.py'
        assert Path(argv[8]).is_dir()
        child = popen([*argv[:5], str(fixture), '--client', argv[9]], **options)
        children.append(child)
        return child

    monkeypatch.setattr(probe['subprocess'], 'Popen', start)
    app = SimpleNamespace(Yield=Mock())
    targets = [{'name': 'Перевірена модель мовців'}]
    if stall:
        with pytest.raises(TimeoutError, match='deadline'):
            probe['_read_native_provider_names'](app, targets, timeout=.15)
        app.Yield.assert_called()
    else:
        assert probe['_read_native_provider_names'](app, targets, timeout=5) == targets
    assert len(children) == 1 and children[0].poll() is not None


def test_native_name_client_keeps_generated_com_wrappers_outside_install(tmp_path, monkeypatch):
    """The real bootstrap configures COM generation before calling the unchanged client."""
    probe_path = Path(__file__).resolve().parents[2] / 'scripts/windows_transcription_smoke.py'
    probe = run_path(str(probe_path))
    package = ModuleType('comtypes')
    package.__path__ = []
    client = ModuleType('comtypes.client')
    client.gen_dir = 'sealed-install/comtypes/gen'
    package.client = client
    for name, module in (('comtypes', package), ('comtypes.client', client)):
        monkeypatch.setitem(sys.modules, name, module)
    # The pinned wheel omits this package; require the bootstrap to create it.
    monkeypatch.setitem(sys.modules, 'comtypes.gen', None)
    helper = probe_path.parents[1] / 'tests/ui/probe_catalog_quality_providers.py'
    monkeypatch.setattr(sys, 'argv', ['-c', str(helper), str(tmp_path), '[]'])
    observed = []

    def load_client(path):
        assert path == str(helper)
        assert package.gen is sys.modules['comtypes.gen']
        assert package.gen.__path__ == [str(tmp_path)] and client.gen_dir is None
        return {'client': observed.append}

    import runpy
    monkeypatch.setattr(runpy, 'run_path', load_client)
    exec(compile(probe['_NATIVE_NAME_CLIENT'], '<native-name-client>', 'exec'), {})
    assert observed == [[]]


def dialog_fixture(project, tmp_path, *, language='en'):
    view = ui.DiarizationDialog.__new__(ui.DiarizationDialog)
    session, frame, pump, _, _ = session_fixture(tmp_path)
    frame.ui_language = language
    view.project = deepcopy(project)
    view.private_root, view.frame = tmp_path, frame
    view.guard = session.guard
    view.t = dialog_translator(frame, ui._UK)
    view.reviewed = view.reviewed_path = view.result = None
    view.fields = {'media': Control(str(tmp_path / 'recording.wav')),
                   'ffmpeg': Control(''),
                   'manifest': Control(str(tmp_path / 'speaker-model.json'))}
    view.buttons = {name: Control() for name in ('media', 'ffmpeg', 'manifest', 'review', 'start', 'stop', 'close')}
    view.details, view.status = Control(''), Control('')
    view.dialog, view.wx = SimpleNamespace(EndModal=Mock()), SimpleNamespace(ID_OK=1, ID_CLOSE=2)
    view.session = session
    session.changed, session.report = view.controls, view.report
    session.close_dialog = lambda: view.dialog.EndModal(view.wx.ID_CLOSE)
    session.t = ui._status_translator(session.t, view.t)
    view.controls()
    return view, frame, pump


def reviewed_runtime(tmp_path):
    return SimpleNamespace(manifest=SimpleNamespace(path=tmp_path / 'speaker-model.json',
        manifest_sha256='a' * 64, model_id='Close', revision='revision-1', license='OpenMDW-1.1'),
        max_duration_ms=7 * 86400 * 1000)


def admit(view, tmp_path):
    view.reviewed = reviewed_runtime(tmp_path)
    view.reviewed_path = view.fields['manifest'].GetValue()
    view.controls()


def test_start_requires_review_and_binds_captured_model_and_media(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    runner = Mock(return_value=deepcopy(project))
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    assert not view.buttons['start'].enabled
    view.start()
    assert not frame.calls and not runner.called
    assert 'Review the selected' in view.status.GetValue()
    admit(view, tmp_path)
    assert view.buttons['start'].enabled
    view.start()
    assert view.session.busy and all(not field.enabled for field in view.fields.values())
    # A late external edit cannot alter the operation's captured inputs.
    view.fields['media'].SetValue(str(tmp_path / 'different.wav'))
    frame.finish()
    pump()
    args, kwargs = runner.call_args
    assert args == (project, tmp_path / 'recording.wav', tmp_path / 'speaker-model.json')
    assert args[0] is not view.project
    assert kwargs['expected_manifest_sha256'] == 'a' * 64
    assert kwargs['private_root'] == tmp_path
    assert kwargs['ffmpeg'] is None
    assert view.result == project and view.result is not view.project
    view.dialog.EndModal.assert_called_once_with(view.wx.ID_OK)


def test_review_is_async_and_keeps_model_name_as_data(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    inspect = Mock(return_value=reviewed_runtime(tmp_path))
    monkeypatch.setattr(ui.diarization, 'inspect_runtime', inspect)
    view.review()
    assert not inspect.called and not view.buttons['start'].enabled
    frame.finish()
    pump()
    assert inspect.call_args.args == (tmp_path / 'speaker-model.json',)
    assert view.reviewed.manifest.manifest_sha256 == 'a' * 64
    assert 'Model: Close\nRevision: revision-1' in view.details.GetValue()
    assert view.buttons['start'].enabled and view.result is None


def test_changed_manifest_discards_old_review_and_late_review_result(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    monkeypatch.setattr(ui.diarization, 'inspect_runtime', Mock(return_value=reviewed_runtime(tmp_path)))
    admit(view, tmp_path)
    view.fields['manifest'].SetValue(str(tmp_path / 'other.json'))
    view.model_changed()
    assert view.reviewed is None and view.details.GetValue() == '' and not view.buttons['start'].enabled
    view.fields['manifest'].SetValue(str(tmp_path / 'speaker-model.json'))
    view.review()
    view.fields['manifest'].SetValue(str(tmp_path / 'changed-again.json'))
    frame.finish()
    pump()
    assert view.reviewed is None and not view.buttons['start'].enabled
    assert 'Model selection changed' in view.status.GetValue()


@pytest.mark.parametrize('changed', ['id', 'source'])
def test_result_for_another_project_is_not_applied(project, tmp_path, monkeypatch, changed):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    result = deepcopy(project)
    if changed == 'id':
        result['id'] = 'd' * 32
    else:
        result['source']['input_sha256'] = 'd' * 64
    monkeypatch.setattr(ui.diarization, 'diarize_project', Mock(return_value=result))
    view.start()
    frame.finish()
    pump()
    assert view.result is None and view.project == project
    view.dialog.EndModal.assert_not_called()
    assert 'different subtitle project' in view.status.GetValue()


@pytest.mark.parametrize('deliver_callback', [False, True])
def test_close_waits_for_running_operation_before_destroy_boundary(project, tmp_path, monkeypatch, deliver_callback):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    def running(*args, cancelled, **kwargs):
        view.close(event)
        assert cancelled() and view.session.busy and not view.session.closed
        view.dialog.EndModal.assert_not_called()
        raise InterruptedError('Owned child settled after stop.')
    monkeypatch.setattr(ui.diarization, 'diarize_project', running)
    view.start()
    frame.finish(deliver=deliver_callback)
    pump()
    event.Veto.assert_called_once()
    view.dialog.EndModal.assert_called_once_with(view.wx.ID_CLOSE)
    assert view.session.closed and view.result is None and view.project == project


def test_stop_during_final_result_delivery_does_not_apply_late_labels(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    result = deepcopy(project)
    result['cues'][0]['speakers'] = ['speaker_0']
    def running(*args, **kwargs):
        view.stop()
        return result
    monkeypatch.setattr(ui.diarization, 'diarize_project', running)
    view.start()
    frame.finish()
    pump()
    assert view.result is None and view.project == project
    assert not view.session.busy and not view.session.closed
    view.dialog.EndModal.assert_not_called()


@pytest.mark.parametrize('operation_kind', ['review', 'detect'])
def test_stop_between_settlement_and_arrival_rejects_queued_result(project, tmp_path, monkeypatch, operation_kind):
    view, frame, pump = dialog_fixture(project, tmp_path)
    if operation_kind == 'review':
        monkeypatch.setattr(ui.diarization, 'inspect_runtime', Mock(return_value=reviewed_runtime(tmp_path)))
        view.review()
    else:
        admit(view, tmp_path)
        monkeypatch.setattr(ui.diarization, 'diarize_project', Mock(return_value=deepcopy(project)))
        view.start()
    operation, done, _ = frame.pending
    result = operation()
    pump()
    assert view.session.operation_finished and view.session.busy
    view.controls()
    assert view.buttons['stop'].enabled
    view.stop()
    assert view.session.cancel.is_set() and not view.buttons['stop'].enabled
    frame.working = False
    done(result)
    assert view.result is None and view.project == project
    if operation_kind == 'review':
        assert view.reviewed is None
    assert view.status.GetValue() == 'Stopped. The subtitle project was not changed.'
    view.dialog.EndModal.assert_not_called()


@pytest.mark.parametrize('language,notice', [
    ('en', 'Stopped. The subtitle project was not changed.'),
    ('uk', 'Операцію зупинено. Проєкт субтитрів не змінено.')])
def test_owned_cancellation_uses_speaker_specific_notice(project, tmp_path, monkeypatch, language, notice):
    view, frame, pump = dialog_fixture(project, tmp_path, language=language)
    admit(view, tmp_path)
    monkeypatch.setattr(ui.diarization, 'diarize_project', Mock(side_effect=InterruptedError('Stopped')))
    view.start()
    frame.finish()
    pump()
    assert view.status.GetValue() == notice and view.result is None


def test_library_switch_drops_completion_and_closes_modal(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    def running(*args, **kwargs):
        frame.library = SimpleNamespace(root=tmp_path / 'another-library')
        return deepcopy(project)
    monkeypatch.setattr(ui.diarization, 'diarize_project', running)
    view.start()
    frame.finish()
    pump()
    assert view.result is None and view.project == project
    view.dialog.EndModal.assert_called_once_with(view.wx.ID_CLOSE)


def test_editor_handoff_is_undoable_and_cancel_keeps_existing_labels(project, tmp_path, monkeypatch):
    editor, _, _, _ = editor_fixture(project, tmp_path)
    detected = deepcopy(project)
    detected['cues'][0]['speakers'] = ['speaker_0', 'speaker_1']
    selected = Mock(side_effect=[None, detected])
    monkeypatch.setattr(ui, 'detect_speakers', selected)
    editor.detect_speakers()
    assert editor.controller.project == project and not editor.controller.undo_stack
    editor.detect_speakers()
    assert editor.controller.project == detected and editor.cues.focused
    assert selected.call_args.kwargs['private_root'] == tmp_path
    editor.undo()
    assert editor.controller.project == project


@pytest.mark.parametrize('changed', ['project', 'draft'])
def test_editor_keeps_changes_arriving_during_nested_speaker_modal(project, tmp_path, monkeypatch, changed):
    editor, _, _, _ = editor_fixture(project, tmp_path)
    detected = deepcopy(project)
    detected['cues'][0]['speakers'] = ['speaker_0']
    def nested(*args, **kwargs):
        if changed == 'project':
            editor.controller.revise(0, text='New current edit', start='00:00:00.100',
                end='00:00:01.500', speakers='Manual speaker')
            editor.refresh()
        else:
            editor.fields['text'].SetValue('New unapplied edit')
        return detected
    monkeypatch.setattr(ui, 'detect_speakers', nested)
    editor.detect_speakers()
    assert 'project changed while speaker detection was open' in editor.status.GetValue()
    if changed == 'project':
        assert editor.controller.project['cues'][0]['text'] == 'New current edit'
        assert editor.controller.project['cues'][0]['speakers'] == ['Manual speaker']
    else:
        assert editor.fields['text'].GetValue() == 'New unapplied edit'
        assert editor.controller.project == project


def test_empty_media_or_unreviewed_changed_model_never_runs(project, tmp_path, monkeypatch):
    view, frame, _ = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    runner = Mock()
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    view.fields['media'].SetValue('')
    view.start()
    assert 'original recording first' in view.status.GetValue()
    view.fields['media'].SetValue(str(tmp_path / 'recording.wav'))
    view.fields['manifest'].SetValue(str(tmp_path / 'changed.json'))
    view.start()
    assert 'Review the selected' in view.status.GetValue()
    assert not runner.called and not frame.calls


@pytest.mark.parametrize('selected', [False, True], ids=['default-discovery', 'explicit-executable'])
def test_ffmpeg_selection_is_captured_before_async_launch(project, tmp_path, monkeypatch, selected):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    chosen = tmp_path / 'Зовнішній FFmpeg' / 'ffmpeg.exe' if selected else None
    view.fields['ffmpeg'].SetValue(str(chosen) if chosen is not None else '')
    runner = Mock(return_value=deepcopy(project))
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    view.start()
    assert view.session.busy
    assert not view.fields['ffmpeg'].enabled and not view.buttons['ffmpeg'].enabled
    # Disabled native input cannot alter the captured path even if external code changes it.
    view.fields['ffmpeg'].SetValue(str(tmp_path / 'later.exe'))
    assert not runner.called
    frame.finish()
    pump()
    assert runner.call_args.kwargs['ffmpeg'] == chosen
    assert view.result == project and view.project == project


@pytest.mark.parametrize('language,field_label,button_name,picker_title', [
    ('en', 'FFmpeg executable (optional)', 'Choose FFmpeg...', 'Choose the FFmpeg executable'),
    ('uk', 'Виконуваний файл FFmpeg (необов’язково)', 'Вибрати FFmpeg...',
     'Виберіть виконуваний файл FFmpeg')])
def test_ffmpeg_picker_keeps_review_and_uses_localized_native_names(
        project, tmp_path, language, field_label, button_name, picker_title):
    view, frame, _ = dialog_fixture(project, tmp_path, language=language)
    admit(view, tmp_path)
    reviewed = view.reviewed
    chosen = str(tmp_path / 'Локальні моделі' / 'ffmpeg.exe')
    picker = SimpleNamespace(ShowModal=Mock(return_value=view.wx.ID_OK),
                             GetPath=Mock(return_value=chosen), Destroy=Mock())
    view.wx.FileDialog = Mock(return_value=picker)
    view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 4, 8
    view.choose('ffmpeg')
    assert view.fields['ffmpeg'].GetValue() == chosen
    assert view.reviewed is reviewed and view.buttons['start'].enabled
    assert view.wx.FileDialog.call_args.args == (view.dialog, picker_title)
    assert view.wx.FileDialog.call_args.kwargs['style'] == 12
    assert 'ffmpeg.exe;ffmpeg' in view.wx.FileDialog.call_args.kwargs['wildcard']
    assert view.t('FFmpeg executable (optional)') == field_label
    assert ui.accessible_caption(view.t('Choose &FFmpeg...')) == button_name
    assert not frame.calls
    picker.Destroy.assert_called_once()


def test_cancelled_ffmpeg_picker_keeps_default_and_model_review(project, tmp_path):
    view, frame, _ = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    reviewed = view.reviewed
    picker = SimpleNamespace(ShowModal=Mock(return_value=0), GetPath=Mock(), Destroy=Mock())
    view.wx.FileDialog = Mock(return_value=picker)
    view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 4, 8
    view.choose('ffmpeg')
    assert view.fields['ffmpeg'].GetValue() == ''
    assert view.reviewed is reviewed and view.buttons['start'].enabled
    assert not frame.calls
    picker.GetPath.assert_not_called()
    picker.Destroy.assert_called_once()


@pytest.mark.parametrize('operation_kind', ['review', 'detect'])
def test_ffmpeg_picker_cannot_change_selection_while_busy(
        project, tmp_path, monkeypatch, operation_kind):
    view, frame, pump = dialog_fixture(project, tmp_path)
    chosen = str(tmp_path / 'selected' / 'ffmpeg.exe')
    view.fields['ffmpeg'].SetValue(chosen)
    view.wx.FileDialog = Mock()
    if operation_kind == 'review':
        monkeypatch.setattr(ui.diarization, 'inspect_runtime',
                            Mock(return_value=reviewed_runtime(tmp_path)))
        view.review()
    else:
        admit(view, tmp_path)
        monkeypatch.setattr(ui.diarization, 'diarize_project',
                            Mock(side_effect=InterruptedError('Stopped')))
        view.start()
    assert view.session.busy
    assert not view.fields['ffmpeg'].enabled and not view.buttons['ffmpeg'].enabled
    view.choose('ffmpeg')
    view.wx.FileDialog.assert_not_called()
    assert view.fields['ffmpeg'].GetValue() == chosen
    frame.finish()
    pump()
    assert not view.session.busy and not view.session.closed
    assert view.fields['ffmpeg'].enabled and view.buttons['ffmpeg'].enabled

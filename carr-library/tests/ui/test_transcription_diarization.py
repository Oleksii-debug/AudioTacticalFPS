"""Speaker-detection interaction races and immutable editor handoff."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import transcription_diarization as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.test_transcription_subtitles import project
from tests.ui.test_transcription_dialog import Control, session_fixture
from tests.ui.test_transcription_subtitle_editor import dialog_fixture as editor_fixture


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
    view.mode_choices = ui._mode_choices(project['duration_ms'])
    view.mode = Control()
    view.mode.SetItems([view.t(caption) for _, caption in view.mode_choices])
    view.mode.SetSelection(0)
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


@pytest.mark.parametrize('duration,count', [(0, 1), (1, 2), (29999, 2), (30000, 2),
                                           (30001, 1), (True, 1), (30.0, 1)])
def test_mode_options_follow_exact_service_duration_boundary(duration, count):
    options = ui._mode_choices(duration)
    assert len(options) == count
    assert options[0][0] == 'streaming'
    if count == 2:
        assert options[1][0] == 'full-attention'


@pytest.mark.parametrize('language,caption,full', [
    ('en', 'Speaker detection mode', 'Full attention (experimental, up to 30 seconds)'),
    ('uk', 'Режим розрізнення мовців', 'Повна увага (експериментально, до 30 секунд)')])
def test_mode_labels_are_localized_without_translating_wire_keys(language, caption, full):
    translate = dialog_translator(SimpleNamespace(ui_language=language), ui._UK)
    assert translate('Speaker detection mode') == caption
    choices = ui._mode_choices(30000)
    assert translate(choices[1][1]) == full
    assert ui._selected_mode(choices, 1, translate) == 'full-attention'


@pytest.mark.parametrize('selected,expected', [(0, 'streaming'), (1, 'full-attention')])
def test_mode_is_frozen_before_async_launch(project, tmp_path, monkeypatch, selected, expected):
    view, frame, pump = dialog_fixture(project, tmp_path)
    assert len(view.mode_choices) == 2
    admit(view, tmp_path)
    view.mode.SetSelection(selected)
    runner = Mock(return_value=deepcopy(project))
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    view.start()
    assert view.session.busy and not view.mode.enabled
    view.mode.SetSelection(1 - selected)
    frame.finish()
    pump()
    assert runner.call_args.kwargs['inference_mode'] == expected
    assert view.result == project


@pytest.mark.parametrize('selection', [-1, 2, True, 1.0])
def test_invalid_mode_never_starts(project, tmp_path, monkeypatch, selection):
    view, frame, _ = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    runner = Mock()
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    view.mode.SetSelection(selection)
    view.start()
    assert not runner.called and not frame.calls and view.result is None
    assert 'supported speaker detection mode' in view.status.GetValue()


def test_long_project_cannot_request_full_attention(project, tmp_path, monkeypatch):
    longer = deepcopy(project)
    longer['duration_ms'] = 30001
    view, frame, _ = dialog_fixture(longer, tmp_path)
    admit(view, tmp_path)
    assert not view.mode.enabled and len(view.mode_choices) == 1
    runner = Mock()
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)
    view.mode.SetSelection(1)
    view.controls()
    assert not view.buttons['start'].enabled
    view.start()
    assert not runner.called and not frame.calls


@pytest.mark.parametrize('language,expected', [
    ('en', ['Verifying original recording and local speaker runtime',
            'Decoding the recording locally', 'Detecting speakers in the original recording',
            'Validating detected speaker intervals']),
    ('uk', ['Перевірка початкового запису та локального рушія мовців',
            'Локальне декодування запису', 'Розрізнення мовців у початковому записі',
            'Перевірка виявлених інтервалів мовців'])])
def test_speaker_progress_is_dispatched_and_localized(project, tmp_path, monkeypatch, language, expected):
    view, frame, pump = dialog_fixture(project, tmp_path, language=language)
    admit(view, tmp_path)

    def running(*args, progress, **kwargs):
        for phase, label in zip(('verifying', 'decoding', 'detecting_speakers', 'validating_speakers'), expected):
            before = view.status.GetValue()
            progress(phase)
            assert view.status.GetValue() == before  # worker must not mutate native controls
            pump()
            assert view.status.GetValue() == label
        return deepcopy(project)

    monkeypatch.setattr(ui.diarization, 'diarize_project', running)
    view.start()
    frame.finish()
    pump()
    assert view.result == project


@pytest.mark.parametrize('state', ['stale', 'cancelled', 'settled', 'closed', 'other-operation',
                                  'wrong-library', 'frame-cancelled', 'unknown-phase', 'invalid-phase', 'idle'])
def test_speaker_progress_cannot_overwrite_current_status(project, tmp_path, monkeypatch, state):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    monkeypatch.setattr(ui.diarization, 'diarize_project', Mock(return_value=deepcopy(project)))
    view.start()
    session = view.session
    generation, phase = session.generation, 'validating_speakers'
    if state == 'stale':
        generation -= 1
    elif state == 'cancelled':
        view.stop()
    elif state == 'settled':
        session.operation_finished = True
    elif state == 'closed':
        session.closed = True
    elif state == 'other-operation':
        session.kind = 'diarization_review'
    elif state == 'wrong-library':
        frame.library = SimpleNamespace(root=tmp_path / 'other-library')
    elif state == 'frame-cancelled':
        frame.cancel_event.set()
    elif state == 'unknown-phase':
        phase = 'unrecognized phase'
    elif state == 'invalid-phase':
        phase = ['verifying']
    else:
        session.busy = False
    view.status.ChangeValue('Keep current status')
    view._progress(generation, phase)
    assert view.status.GetValue() == 'Keep current status'


def test_late_queued_speaker_progress_preserves_worker_failure(project, tmp_path, monkeypatch):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)

    def running(*args, progress, **kwargs):
        progress('validating_speakers')
        raise ValueError('Synthetic speaker failure')

    monkeypatch.setattr(ui.diarization, 'diarize_project', running)
    view.start()
    frame.finish()
    assert 'Synthetic speaker failure' in view.status.GetValue()
    pump()
    assert 'Synthetic speaker failure' in view.status.GetValue()
    assert view.result is None and not view.session.busy


@pytest.mark.parametrize('key', ['media', 'ffmpeg', 'manifest'])
@pytest.mark.parametrize('retirement', ['close', 'library', 'operation', 'new-selection'])
def test_retired_speaker_picker_cannot_overwrite_current_owner(
        project, tmp_path, monkeypatch, key, retirement):
    view, frame, pump = dialog_fixture(project, tmp_path)
    admit(view, tmp_path)
    previous = view.fields[key].GetValue()
    reviewed = view.reviewed
    old_choice = str(tmp_path / 'obsolete-picker-result')
    newer_choice = str(tmp_path / 'newer-selection')
    runner = Mock(return_value=deepcopy(project))
    monkeypatch.setattr(ui.diarization, 'diarize_project', runner)

    def nested_modal():
        if retirement == 'close':
            view.close()
        elif retirement == 'library':
            frame.library = SimpleNamespace(root=tmp_path / 'new-library')
        elif retirement == 'operation':
            view.start()
            assert view.session.busy
        else:
            view.fields[key].SetValue(newer_choice)
            if key == 'manifest':
                view.model_changed()
        return view.wx.ID_OK

    picker = SimpleNamespace(ShowModal=nested_modal, GetPath=Mock(return_value=old_choice),
                             Destroy=Mock())
    view.wx.FileDialog = Mock(return_value=picker)
    view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 4, 8
    view.choose(key)
    picker.Destroy.assert_called_once()
    assert view.fields[key].GetValue() == (
        newer_choice if retirement == 'new-selection' else previous)
    if retirement == 'new-selection' and key == 'manifest':
        assert view.reviewed is None
    else:
        assert view.reviewed is reviewed
    assert not runner.called and view.result is None
    if retirement == 'operation':
        frame.finish()
        pump()
        assert runner.call_count == 1 and view.result == project


@pytest.mark.parametrize('language,notice', [
    ('en', 'The recording has multiple audio tracks. Extract the intended track and transcribe it before speaker detection.'),
    ('uk', 'Запис містить кілька звукових доріжок. Виділіть потрібну доріжку й транскрибуйте її перед розрізненням мовців.')])
def test_ambiguous_audio_track_error_is_localized_and_keeps_project(project, tmp_path, monkeypatch, language, notice):
    view, frame, pump = dialog_fixture(project, tmp_path, language=language)
    admit(view, tmp_path)
    monkeypatch.setattr(ui.diarization, 'diarize_project', Mock(side_effect=
        ui.diarization.AmbiguousDiarizationAudio(ui.diarization.AUDIO_STREAM_ERROR)))
    view.start()
    frame.finish()
    pump()
    assert view.status.GetValue() == notice
    assert view.result is None and view.project == project and not view.session.busy
    view.dialog.EndModal.assert_not_called()

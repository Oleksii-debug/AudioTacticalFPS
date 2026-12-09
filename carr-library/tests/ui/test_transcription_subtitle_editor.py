"""Independent editor state and handler contracts; native wx remains a separate gate."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import transcription_subtitles as edits
from carr_library.ui import transcription_subtitle_editor as ui
from tests.test_transcription_subtitles import project
from tests.ui.test_transcription_dialog import Control, session_fixture


class CueList(Control):
    def SetString(self, index, value):
        self.items[index] = value

    def SetFocus(self):
        self.focused = True


def dialog_fixture(project, tmp_path):
    dialog = ui.SubtitleDialog.__new__(ui.SubtitleDialog)
    session, frame, pump, reports, closed = session_fixture(tmp_path)
    dialog.controller = ui.SubtitleController(project, private_root=tmp_path)
    dialog.session, dialog.frame = session, frame
    dialog.guard = session.guard
    dialog.t = lambda message, **values: message.format(**values)
    dialog.index, dialog.page_start = -1, 0
    dialog.dialog = object()
    dialog.fields = {key: Control('') for key in ('start', 'end', 'speakers', 'text', 'find')}
    dialog.cues, dialog.status = CueList(), Control('')
    dialog.buttons = {key: Control() for key in ('apply', 'split', 'merge', 'undo', 'redo', 'find', 'find_previous', 'previous', 'next',
        'save', 'copy', 'open', 'import', 'detect', 'export', 'stop', 'close')}
    dialog.wx = SimpleNamespace(YES=1, NO=2, YES_NO=4, NO_DEFAULT=8, ICON_QUESTION=16,
                               MessageBox=Mock(return_value=1))
    session.changed = dialog.controls
    dialog.refresh()
    return dialog, frame, pump, closed


def saved_controller(project, tmp_path):
    raw = b'\xef\xbb\xbf' + json.dumps(project, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    path = tmp_path / 'external-format.json'
    path.write_bytes(raw)
    controller = ui.SubtitleController(project, private_root=tmp_path / 'library')
    controller.accept_open(path, edits.load_project(path))
    return controller, path, raw


def test_loaded_formatting_is_clean_while_overwrite_keeps_original_byte_pin(project, tmp_path):
    controller, path, original = saved_controller(project, tmp_path)
    assert not controller.dirty
    assert controller.saved_sha256 == sha256(original).hexdigest()
    assert controller.saved_project_sha256 != controller.saved_sha256
    controller.revise(0, text='Changed cue.', start='00:00:00.100', end='00:00:01.500', speakers='Олена')
    assert controller.dirty
    controller.undo()
    assert not controller.dirty and path.read_bytes() == original
    controller.redo()
    assert controller.dirty


def test_save_completion_baseline_belongs_to_the_saved_snapshot(project, tmp_path):
    controller = ui.SubtitleController(project, private_root=tmp_path)
    snapshot = deepcopy(controller.project)
    result = dict(path=str(tmp_path / 'saved.json'), sha256=sha256(edits._bytes(snapshot)).hexdigest())
    controller.revise(0, text='Changed after snapshot.', start='00:00:00.100', end='00:00:01.500', speakers='')
    controller.accept_save(result, project=snapshot)
    assert controller.dirty
    controller.undo()
    assert not controller.dirty


def test_opened_project_is_independent_of_the_completion_result_object(project, tmp_path):
    controller = ui.SubtitleController(project, private_root=tmp_path)
    controller.accept_open(tmp_path / 'project.json', (project, sha256(edits._bytes(project)).hexdigest()))
    project['cues'][0]['text'] = 'External mutable object changed.'
    assert controller.project['cues'][0]['text'] != project['cues'][0]['text']
    assert not controller.dirty


@pytest.mark.parametrize('discard', [False, True])
def test_invalid_unapplied_draft_can_be_kept_or_discarded_on_close(project, tmp_path, discard):
    dialog, _, _, closed = dialog_fixture(project, tmp_path)
    dialog.controller.accept_save(dict(path=str(tmp_path / 'saved.json'),
        sha256=sha256(edits._bytes(project)).hexdigest()))
    dialog.fields['start'].SetValue('invalid time')
    dialog.wx.MessageBox.return_value = dialog.wx.YES if discard else dialog.wx.NO
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    dialog.close(event)
    assert dialog.wx.MessageBox.call_count == 1
    assert closed == ([True] if discard else [])
    assert event.Veto.call_count == (0 if discard else 1)
    assert dialog.controller.project == project


def test_undo_escapes_invalid_draft_without_destroying_valid_history(project, tmp_path):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.fields['text'].SetValue('First valid edit.')
    dialog.apply()
    previous_history = list(dialog.controller.undo_stack)
    dialog.fields['start'].SetValue('invalid time')
    dialog.undo()
    assert dialog.fields['start'].GetValue() == '00:00:00.100'
    assert dialog.controller.project['cues'][0]['text'] == 'First valid edit.'
    assert dialog.controller.undo_stack == previous_history
    assert dialog.status.GetValue() == 'Unapplied cue edits discarded.'
    dialog.undo()
    assert dialog.controller.project == project


def test_invalid_draft_does_not_block_explicit_open_and_picker_cancel_keeps_it(project, tmp_path):
    dialog, _, _, closed = dialog_fixture(project, tmp_path)
    dialog.fields['end'].SetValue('invalid time')
    dialog._file = Mock(return_value=None)
    dialog.open()
    dialog._file.assert_called_once_with('Open subtitle project')
    assert dialog.fields['end'].GetValue() == 'invalid time'
    assert dialog.controller.project == project and not closed


def test_busy_close_requests_stop_and_waits_for_save_completion(project, tmp_path):
    dialog, frame, pump, closed = dialog_fixture(project, tmp_path)
    delivered = []
    assert dialog.session.submit('Synthetic save', lambda: 'already published', delivered.append, kind='save')
    # Model the publication having committed just before the close request.
    operation, done, failed = frame.pending
    result = operation()
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    dialog.close(event)
    assert not closed and dialog.session.cancel.is_set()
    assert event.Veto.call_count == 1
    frame.working = False
    done(result)
    pump()
    assert delivered == ['already published'] and not closed
    assert not dialog.session.busy


def test_unchanged_fields_do_not_revise_or_copy_entire_project(project, tmp_path, monkeypatch):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    monkeypatch.setattr(dialog.controller, 'revise', Mock(side_effect=AssertionError('Unchanged cue was copied')))
    dialog._apply()
    dialog.controller.revise.assert_not_called()


def test_applied_equivalent_time_and_speaker_text_becomes_canonical(project, tmp_path):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.fields['start'].SetValue('00:00:00,100')
    dialog.fields['speakers'].SetValue(' Олена ; Богдан ')
    dialog.apply()
    assert not dialog._pending_fields()
    assert dialog.fields['start'].GetValue() == '00:00:00.100'
    assert dialog.fields['speakers'].GetValue() == 'Олена; Богдан'


def test_large_cue_list_is_paged_and_selection_search_keep_global_identity(project, tmp_path):
    project['duration_ms'] = 3000
    project['cues'] = [dict(id=f'cue-{i + 1:06d}', start_ms=i * 2, end_ms=i * 2 + 1,
        text=f'Cue {i + 1}', speakers=[]) for i in range(1200)]
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    assert len(dialog.cues.items) == ui.PAGE_SIZE == 500
    assert dialog.index == 0 and not dialog.buttons['previous'].enabled
    dialog.page(1)
    assert dialog.page_start == dialog.index == 500
    assert dialog.cues.GetSelection() == 0
    dialog.cues.SetSelection(20)
    dialog.select()
    assert dialog.index == 520 and dialog.fields['text'].GetValue() == 'Cue 521'
    dialog.fields['text'].SetValue('Changed on second page.')
    dialog.apply()
    assert dialog.controller.project['cues'][520]['text'] == 'Changed on second page.'
    assert dialog.controller.project['cues'][20]['text'] == 'Cue 21'
    dialog.fields['find'].SetValue('Cue 1200')
    dialog.find()
    assert dialog.index == 1199 and dialog.page_start == 1000
    assert len(dialog.cues.items) == 200 and dialog.cues.GetSelection() == 199
    assert not dialog.buttons['next'].enabled


def test_split_combines_pending_draft_into_one_undoable_change(project, tmp_path):
    controller = ui.SubtitleController(project, private_root=tmp_path)
    fields = dict(text='Новий 😀 текст.', start='00:00:00.200', end='00:00:01.400', speakers='Олена')
    selected = controller.split(0, at='00:00:00.800', text_index=8, fields=fields)
    assert selected == 1 and len(controller.undo_stack) == 1
    assert controller.project['cues'][0]['text'] + controller.project['cues'][1]['text'] == fields['text']
    assert controller.project['cues'][1]['speakers'] == ['Олена']
    result = deepcopy(controller.project)
    controller.undo()
    assert controller.project == project
    controller.redo()
    assert controller.project == result


def test_failed_split_does_not_apply_pending_draft_or_change_history(project, tmp_path):
    controller = ui.SubtitleController(project, private_root=tmp_path)
    fields = dict(text='New pending text.', start='00:00:00.200', end='00:00:01.400', speakers='Олена')
    with pytest.raises(ValueError):
        controller.split(0, at='00:00:01.500', text_index=4, fields=fields)
    assert controller.project == project and not controller.undo_stack


def test_merge_combines_pending_draft_once_and_undo_restores_both_cues(project, tmp_path):
    controller = ui.SubtitleController(project, private_root=tmp_path)
    controller.merge(0, fields=dict(text='Виправлено.', start='00:00:00.100',
        end='00:00:01.500', speakers='Олена'))
    assert controller.project['cues'][0]['text'] == 'Виправлено.\nHello world.'
    assert len(controller.undo_stack) == 1
    controller.undo()
    assert controller.project == project


def test_split_prompt_cancel_preserves_draft_and_native_unicode_prefix(project, tmp_path, monkeypatch):
    from carr_library.ui.research_actions import NativeDialogs
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    field = dialog.fields['text']
    field.SetValue('Новий 😀 текст.')
    field.GetInsertionPoint = Mock(return_value=9)
    field.GetRange = Mock(return_value='Новий 😀 ')
    monkeypatch.setattr(NativeDialogs, 'text', Mock(return_value=None))
    dialog.split()
    field.GetRange.assert_called_once_with(0, 9)
    assert dialog.controller.project == project and not dialog.controller.undo_stack
    assert field.GetValue() == 'Новий 😀 текст.'


def test_merge_last_cue_is_disabled_and_selected_draft_is_preserved(project, tmp_path):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.index = len(project['cues']) - 1
    dialog.refresh()
    assert not dialog.buttons['merge'].enabled
    dialog.fields['text'].SetValue('Last draft.')
    dialog.merge()
    assert dialog.controller.project == project and not dialog.controller.undo_stack
    assert dialog.fields['text'].GetValue() == 'Last draft.'


def test_selection_refreshes_merge_availability_in_both_directions(project, tmp_path):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.cues.SetSelection(2)
    dialog.select()
    assert dialog.index == 2 and not dialog.buttons['merge'].enabled
    dialog.cues.SetSelection(0)
    dialog.select()
    assert dialog.index == 0 and dialog.buttons['merge'].enabled
    assert dialog.controller.project == project and not dialog.controller.undo_stack


def test_queued_selection_and_find_cannot_apply_draft_while_busy(project, tmp_path, monkeypatch):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    assert dialog.session.submit('Synthetic save', lambda: None, lambda result: None, kind='save')
    monkeypatch.setattr(dialog, '_apply', Mock(side_effect=AssertionError('Busy draft applied')))
    dialog.cues.SetSelection(2)
    dialog.select()
    dialog.find(backwards=True)
    dialog._apply.assert_not_called()
    assert dialog.index == dialog.cues.GetSelection() == 0
    assert dialog.controller.project == project and not dialog.controller.undo_stack


@pytest.mark.parametrize('shift,expected', [(False, 1), (True, 2)])
def test_f3_search_direction_selects_global_cue(project, tmp_path, shift, expected):
    for cue in project['cues']:
        cue['speakers'] = ['Спільний мовець']
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.fields['find'].SetValue('СПІЛЬНИЙ')
    dialog.wx.WXK_F3 = 342
    event = SimpleNamespace(ControlDown=lambda: False, GetKeyCode=lambda: 342,
                            ShiftDown=lambda: shift, Skip=Mock())
    dialog.keyboard(event)
    assert dialog.index == dialog.cues.GetSelection() == expected
    event.Skip.assert_not_called()
    assert dialog.controller.project == project and not dialog.controller.undo_stack


@pytest.mark.parametrize('action', ['apply', 'undo', 'redo'])
@pytest.mark.parametrize('kind', ['save', 'import'])
def test_queued_edit_commands_preserve_snapshot_until_worker_settles(
        project, tmp_path, action, kind):
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.fields['text'].SetValue('First retained edit.')
    dialog.apply()
    dialog.controller.undo()
    dialog.refresh()
    dialog.fields['text'].SetValue('Pending draft stays in the editor.')
    before = deepcopy(dialog.controller.project)
    history = (list(dialog.controller.undo_stack), list(dialog.controller.redo_stack))
    fields = {key: field.GetValue() for key, field in dialog.fields.items()}
    assert dialog.session.submit('Synthetic operation', lambda: None, lambda result: None, kind=kind)
    getattr(dialog, action)()
    assert dialog.controller.project == before
    assert (dialog.controller.undo_stack, dialog.controller.redo_stack) == history
    assert {key: field.GetValue() for key, field in dialog.fields.items()} == fields
    assert dialog.session.busy



@pytest.mark.parametrize('language', ['en', 'uk'])
def test_all_format_export_reports_zero_duration_before_picker(project, tmp_path, language):
    project['cues'][1]['end_ms'] = project['cues'][1]['start_ms']
    dialog, _, _, _ = dialog_fixture(project, tmp_path)
    dialog.wx.DirDialog = Mock(side_effect=AssertionError('Invalid WebVTT reached picker'))
    dialog.t = lambda message, **values: (ui._UK.get(message, message) if language == 'uk'
                                           else message).format(**values)
    dialog.export()
    dialog.wx.DirDialog.assert_not_called()
    assert not dialog.session.busy and dialog.controller.project == project
    assert 'cue-000002' in dialog.status.GetValue()
    assert ('нульову тривалість' if language == 'uk' else 'zero duration') in dialog.status.GetValue()

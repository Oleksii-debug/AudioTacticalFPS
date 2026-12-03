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
    dialog.buttons = {key: Control() for key in ('apply', 'undo', 'redo', 'find', 'previous', 'next',
        'save', 'copy', 'open', 'import', 'export', 'stop', 'close')}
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

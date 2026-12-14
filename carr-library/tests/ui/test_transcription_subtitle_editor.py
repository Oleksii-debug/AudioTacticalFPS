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


@pytest.fixture
def export_dialog(project, tmp_path, monkeypatch):
    """Real editor/session and six-file exporter; only native choices are controlled."""
    from carr_library.ui import research_actions
    private = tmp_path / 'private'
    private.mkdir()
    parent = tmp_path / 'exports'
    parent.mkdir()
    dialog, frame, pump, closed = dialog_fixture(project, private)
    controller, session = dialog.controller, dialog.session
    session.report = dialog.report
    events, hooks = [], {}
    destination = parent / 'approved-original'
    successor = deepcopy(project)
    successor['id'], successor['source']['job_id'] = 'd' * 32, 'e' * 32
    successor['cues'][0]['text'] = 'Different successor words.'
    successor_path = tmp_path / 'successor.json'
    edits.save_project(successor, successor_path, private_root=private)
    successor_loaded = edits.load_project(successor_path)

    def replace_project():
        controller.accept_open(successor_path, successor_loaded)
        dialog.refresh()

    def fire(phase):
        events.append(phase)
        hook = hooks.pop(phase, None)
        if hook is not None:
            hook()

    class Picker:
        def __init__(self, *args, **kwargs):
            fire('construct')
        def ShowModal(self):
            fire('show')
            return 1
        def GetPath(self):
            fire('read')
            return str(parent)
        def Destroy(self):
            fire('destroy')

    def name(*args, **kwargs):
        fire('name')
        return destination.name

    def native():
        fire('text-construct')
        return SimpleNamespace(text=name)

    dialog.wx.DirDialog = Picker
    dialog.wx.ID_OK, dialog.wx.DD_DEFAULT_STYLE, dialog.wx.DD_DIR_MUST_EXIST = 1, 2, 4
    monkeypatch.setattr(research_actions, 'NativeDialogs', native)
    return SimpleNamespace(**locals())


@pytest.mark.parametrize('phase', ['show', 'name'])
def test_export_never_publishes_a_saved_successor_selected_inside_native_choice(export_dialog, phase):
    h = export_dialog
    h.hooks[phase] = h.replace_project
    h.dialog.export()
    if h.frame.pending is not None:
        h.frame.finish()
        h.pump()
    actual = (json.loads((h.destination / 'subtitle-project.json').read_text(encoding='utf-8'))
              if h.destination.exists() else None)
    assert actual is None, actual
    assert not h.frame.calls
    assert h.controller.project == h.successor
    assert h.project['id'] == 'a' * 32 and h.project['source']['job_id'] == 'b' * 32


@pytest.mark.parametrize('phase', ['construct', 'show', 'read', 'destroy', 'text-construct', 'name'])
def test_export_rechecks_project_at_every_native_boundary(export_dialog, phase):
    h = export_dialog
    h.hooks[phase] = h.replace_project
    h.dialog.export()
    assert not h.frame.calls and not h.destination.exists()
    assert getattr(h.dialog, '_export_request', None) is None
    if phase == 'construct':
        assert 'show' not in h.events and 'read' not in h.events
    if phase == 'show':
        assert 'read' not in h.events
    if phase in ('construct', 'show', 'read', 'destroy', 'text-construct'):
        assert 'name' not in h.events
    assert h.events.count('destroy') == 1


def _revoke_export(h, change):
    if change == 'revision':
        h.controller.revise(0, text='Explicit new revision', start='00:00:00.100',
                            end='00:00:01.500', speakers='')
        h.dialog.refresh()
    elif change == 'same-bytes-new-object':
        h.controller.project = deepcopy(h.controller.project)
    elif change == 'in-place-cue':
        h.controller.project['cues'][0]['text'] = 'Changed mutable cue'
    elif change == 'pending-fields':
        h.dialog.fields['text'].SetValue('Unapplied new words')
    elif change == 'controller':
        h.dialog.controller = ui.SubtitleController(h.project, private_root=h.private)
    elif change == 'session':
        h.dialog.session = session_fixture(h.private)[0]
    elif change == 'generation':
        h.session.generation += 1
    elif change == 'private-root':
        h.controller.private_root = h.tmp_path / 'other-private'
    elif change == 'library':
        h.frame.library = SimpleNamespace(root=h.private)
    elif change == 'library-root':
        h.frame.library.root = h.tmp_path / 'other-library'
    elif change == 'window':
        h.dialog.dialog = object()
    elif change == 'closed':
        h.session.closed = True
    elif change == 'close-request':
        h.session.close_requested = True
    elif change == 'stop':
        h.session.cancel.set()
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', [
    'revision', 'same-bytes-new-object', 'in-place-cue', 'pending-fields', 'controller', 'session',
    'generation', 'private-root', 'library', 'library-root', 'window', 'closed', 'close-request', 'stop',
])
def test_export_never_adopts_changed_review_or_session(export_dialog, change):
    h = export_dialog
    h.hooks['name'] = lambda: _revoke_export(h, change)
    h.dialog.export()
    assert not h.frame.calls and not h.destination.exists()
    assert getattr(h.dialog, '_export_request', None) is None


@pytest.mark.parametrize('phase', ['construct', 'show', 'read', 'destroy', 'text-construct', 'name'])
def test_export_modal_reentry_keeps_one_actual_export(export_dialog, phase):
    h = export_dialog
    h.hooks[phase] = h.dialog.export
    h.dialog.export()
    assert len(h.frame.calls) == 1 and h.events.count('construct') == h.events.count('name') == 1
    h.frame.finish()
    h.pump()
    exported = json.loads((h.destination / 'subtitle-project.json').read_text(encoding='utf-8'))
    assert exported == h.project
    assert len(list(h.destination.iterdir())) == 6
    assert getattr(h.dialog, '_export_request', None) is None


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_current_export_applies_pending_edit_and_preserves_all_formats_and_receipts(export_dialog, language):
    h = export_dialog
    h.dialog.t = lambda message, **values: (ui._UK.get(message, message) if language == 'uk'
                                           else message).format(**values)
    h.dialog.fields['text'].SetValue('Reviewed current words. Привіт.')
    h.dialog.export()
    reviewed = deepcopy(h.controller.project)
    h.frame.finish()
    h.pump()
    exported = json.loads((h.destination / 'subtitle-project.json').read_text(encoding='utf-8'))
    assert exported == reviewed and exported['cues'][0]['text'] == 'Reviewed current words. Привіт.'
    receipt = json.loads((h.destination / 'edited-export.json').read_text(encoding='utf-8'))
    assert receipt['source'] == h.project['source'] and receipt['inference_performed'] is False
    assert {path.name for path in h.destination.iterdir()} == {
        'transcript.txt', 'transcript.srt', 'transcript.vtt', 'transcript.json',
        'subtitle-project.json', 'edited-export.json'}
    assert all(sha256((h.destination / row['path']).read_bytes()).hexdigest() == row['sha256']
               for row in receipt['outputs'])
    assert ('Експортовано 6' if language == 'uk' else 'Exported 6') in h.dialog.status.GetValue()


@pytest.mark.parametrize('change', ['revision', 'controller', 'session', 'private-root'])
def test_export_worker_refuses_source_or_root_changed_after_admission(export_dialog, change):
    h = export_dialog
    h.dialog.export()
    _revoke_export(h, change)
    before = h.dialog.status.GetValue()
    h.frame.finish()
    h.pump()
    assert not h.destination.exists() and h.dialog.status.GetValue() == before
    assert not h.session.busy


@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_export_late_result_or_error_cannot_replace_successor_status(export_dialog, outcome):
    h = export_dialog
    if outcome == 'failure':
        h.destination.mkdir()
    h.dialog.export()
    operation, done, failed = h.frame.pending
    try:
        value = operation()
    except Exception as exc:
        value, complete = exc, failed
    else:
        complete = done
    h.replace_project()
    h.dialog.status.ChangeValue('New project owns this status')
    h.frame.working = False
    complete(value)
    h.pump()
    assert h.dialog.status.GetValue() == 'New project owns this status'
    assert not h.session.busy and h.controller.project == h.successor


def test_export_current_failure_remains_visible_and_new_attempt_can_start(export_dialog):
    h = export_dialog
    h.destination.mkdir()
    h.dialog.export()
    h.frame.finish()
    h.pump()
    assert 'A local file could not be accessed' in h.dialog.status.GetValue()
    assert not h.session.busy and getattr(h.dialog, '_export_request', None) is None
    h.destination.rmdir()
    h.dialog.export()
    h.frame.finish()
    h.pump()
    assert (h.destination / 'transcript.vtt').is_file()


@pytest.mark.parametrize('phase', ['construct', 'show', 'read', 'destroy', 'text-construct', 'name'])
def test_stale_native_export_error_never_overwrites_current_status(export_dialog, phase):
    h = export_dialog
    def change_then_fail():
        h.replace_project()
        h.dialog.status.ChangeValue('New current source status')
        raise RuntimeError('Old native export failure')
    h.hooks[phase] = change_then_fail
    h.dialog.export()
    assert h.dialog.status.GetValue() == 'New current source status'
    assert not h.frame.calls and getattr(h.dialog, '_export_request', None) is None


@pytest.mark.parametrize('change', ['frame-busy', 'stop', 'pending-fields'])
def test_export_native_error_after_busy_stop_or_new_draft_is_silent(export_dialog, change):
    h = export_dialog
    def newer_owner_then_fail():
        if change == 'frame-busy':
            h.frame.working = True
        elif change == 'stop':
            h.session.cancel.set()
        else:
            h.dialog.fields['text'].SetValue('New unapplied review text')
        h.dialog.status.ChangeValue('New owner status')
        raise RuntimeError('Old native export failure')
    h.hooks['name'] = newer_owner_then_fail
    h.dialog.export()
    assert h.dialog.status.GetValue() == 'New owner status'
    assert not h.frame.calls and not h.destination.exists()
    assert getattr(h.dialog, '_export_request', None) is None


def test_export_worker_error_preserves_later_unapplied_draft_status(export_dialog):
    h = export_dialog
    h.destination.mkdir()
    h.dialog.export()
    operation, done, failed = h.frame.pending
    with pytest.raises(FileExistsError) as failure:
        operation()
    h.dialog.fields['text'].SetValue('New unapplied review text')
    h.dialog.status.ChangeValue('New draft status')
    h.frame.working = False
    failed(failure.value)
    h.pump()
    assert h.dialog.status.GetValue() == 'New draft status'
    assert h.dialog.fields['text'].GetValue() == 'New unapplied review text'
    assert not h.session.busy and not list(h.destination.iterdir())


def test_export_initial_apply_error_remains_visible_for_current_input(export_dialog):
    h = export_dialog
    h.dialog.fields['start'].SetValue('not-a-time')
    with pytest.raises(ValueError) as failure:
        edits.parse_timestamp('not-a-time')
    h.dialog.export()
    assert h.dialog.status.GetValue() == ui._error_text(failure.value)
    assert h.controller.project == h.project and not h.frame.calls and not h.destination.exists()


@pytest.fixture
def open_saved_projects(project, tmp_path):
    private = tmp_path / 'library'
    private.mkdir()
    dialog, frame, pump, closed = dialog_fixture(project, private)
    controller, session = dialog.controller, dialog.session
    session.report = dialog.report
    old = tmp_path / 'Старий проєкт.json'
    # Historical BOM/compact formatting is accepted but remains byte-pinned.
    old_raw = b'\xef\xbb\xbf' + json.dumps(project, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    old.write_bytes(old_raw)
    controller.accept_open(old, edits.load_project(old))
    dialog.refresh()
    target = tmp_path / 'Інший проєкт.json'
    replacement = deepcopy(project)
    replacement['id'] = 'd' * 32
    replacement['source']['job_id'] = 'e' * 32
    replacement['cues'][0]['text'] = 'Different retained project.'
    edits.save_project(replacement, target, private_root=private)
    target_raw = target.read_bytes()
    dialog.fields['text'].SetValue('Previously reviewed unsaved words.')
    dialog._file = Mock(return_value=target)
    return SimpleNamespace(**locals())


def _change_open_review(h, change):
    if change == 'draft':
        h.dialog.fields['text'].SetValue('New unreviewed words.')
    elif change == 'revision':
        h.controller.revise(0, text='New committed editor revision.', start='00:00:00.100',
                            end='00:00:01.500', speakers='Олена')
        h.dialog.refresh()
    elif change == 'successor':
        h.controller.accept_open(h.target, edits.load_project(h.target))
        h.dialog.refresh()
    else:
        raise AssertionError(change)


def _open_snapshot(h):
    c = h.dialog.controller
    return (c.project, deepcopy(c.project), c.path, c.saved_sha256, c.saved_project_sha256,
            list(c.undo_stack), list(c.redo_stack), h.dialog.index,
            {key: h.dialog.fields[key].GetValue() for key in ('start', 'end', 'speakers', 'text')})


def _assert_open_snapshot(h, snapshot):
    current = _open_snapshot(h)
    assert current[0] is snapshot[0] and current[1:] == snapshot[1:]
    assert h.old.read_bytes() == h.old_raw and h.target.read_bytes() == h.target_raw


@pytest.mark.parametrize('phase', ['discard', 'picker'])
@pytest.mark.parametrize('change', ['draft', 'revision', 'successor'])
def test_open_never_discards_new_review_during_modal_choice(open_saved_projects, phase, change):
    h = open_saved_projects
    snapshots = []
    def changed(*args, **kwargs):
        _change_open_review(h, change)
        snapshots.append(_open_snapshot(h))
        return h.dialog.wx.YES if phase == 'discard' else h.target
    if phase == 'discard':
        h.dialog.wx.MessageBox.side_effect = changed
    else:
        h.dialog._file.side_effect = changed
    h.dialog.open()
    if h.frame.pending is not None:
        h.frame.finish()
        h.pump()
    _assert_open_snapshot(h, snapshots[0])
    assert not h.frame.calls
    if phase == 'discard':
        h.dialog._file.assert_not_called()
    # A new explicit decision is allowed and opens the retained input exactly.
    h.dialog.wx.MessageBox.side_effect = None
    h.dialog._file.side_effect = None
    h.dialog.open()
    h.frame.finish(); h.pump()
    assert h.controller.project == h.replacement
    assert h.controller.saved_sha256 == sha256(h.target_raw).hexdigest()
    assert not h.controller.dirty
    assert h.old.read_bytes() == h.old_raw and h.target.read_bytes() == h.target_raw


@pytest.mark.parametrize('change', ['draft', 'revision', 'successor', 'stop'])
def test_open_late_delivery_cannot_discard_changed_review(open_saved_projects, change):
    h = open_saved_projects
    h.dialog.open()
    operation, done, failed = h.frame.pending
    result = operation()  # actual disk read; delivery has not occurred
    if change == 'stop':
        h.session.stop()
    else:
        _change_open_review(h, change)
    snapshot = _open_snapshot(h)
    h.frame.working = False
    done(result); h.pump()
    _assert_open_snapshot(h, snapshot)
    assert not h.session.busy and not h.closed
    h.dialog.open(); h.frame.finish(); h.pump()
    assert h.controller.project == h.replacement and not h.controller.dirty
    assert h.controller.saved_sha256 == sha256(h.target_raw).hexdigest()


@pytest.mark.parametrize('phase', ['discard', 'picker'])
def test_open_modal_reentry_is_not_a_second_request(open_saved_projects, phase):
    h = open_saved_projects
    called = []
    def reenter(*args, **kwargs):
        if not called:
            called.append(True)
            h.dialog.open()
        return h.dialog.wx.YES if phase == 'discard' else h.target
    if phase == 'discard':
        h.dialog.wx.MessageBox.side_effect = reenter
    else:
        h.dialog._file.side_effect = reenter
    h.dialog.open(); h.frame.finish(); h.pump()
    assert h.dialog._file.call_count == 1 and h.dialog.wx.MessageBox.call_count == 1
    assert len(h.frame.calls) == 1 and h.controller.project == h.replacement


@pytest.mark.parametrize('decision', ['accept', 'decline', 'cancel'])
def test_open_old_format_and_reviewed_draft_controls(open_saved_projects, decision):
    h = open_saved_projects
    h.dialog.fields['end'].SetValue('invalid time')
    snapshot = _open_snapshot(h)
    if decision == 'decline':
        h.dialog.wx.MessageBox.return_value = h.dialog.wx.NO
    if decision == 'cancel':
        h.dialog._file.return_value = None
    h.dialog.open()
    if decision == 'accept':
        h.frame.finish(); h.pump()
        assert h.controller.project == h.replacement and not h.controller.dirty
        assert h.controller.saved_sha256 == sha256(h.target_raw).hexdigest()
    else:
        _assert_open_snapshot(h, snapshot)
        assert not h.frame.calls
    assert h.old.read_bytes() == h.old_raw and h.target.read_bytes() == h.target_raw


@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_open_late_worker_status_does_not_replace_new_visible_draft(open_saved_projects, outcome):
    h = open_saved_projects
    if outcome == 'failure':
        invalid = h.tmp_path / 'malformed.json'
        invalid.write_bytes(b'not JSON')
        h.dialog._file.return_value = invalid
    h.dialog.open()
    operation, done, failed = h.frame.pending
    if outcome == 'failure':
        with pytest.raises(ValueError) as caught:
            operation()
        error = caught.value
    else:
        result = operation()
    _change_open_review(h, 'draft')
    h.dialog.report('New editor status.')
    snapshot = _open_snapshot(h)
    h.frame.working = False
    if outcome == 'failure':
        failed(error)
    else:
        done(result)
    h.pump()
    _assert_open_snapshot(h, snapshot)
    assert h.dialog.status.GetValue() == 'New editor status.'
    h.dialog._file.return_value = h.target
    h.dialog.open(); h.frame.finish(); h.pump()
    assert h.controller.project == h.replacement

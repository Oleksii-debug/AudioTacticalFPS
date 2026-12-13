"""Import Center event regressions with queued callbacks; no native/NVDA claim."""
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui.import_center import ImportCenterActions
from carr_library.extract.page_ocr import Config


class Control:
    def __init__(self, value='', selection=-1):
        self.value, self.selection = value, selection
        self.items, self.enabled, self.focused = [], True, False

    def GetSelection(self):
        return self.selection

    def SetSelection(self, value):
        self.selection = value

    def SetItems(self, values):
        self.items, self.selection = list(values), -1

    def SetValue(self, value):
        self.value = value

    def GetValue(self):
        return self.value

    def Enable(self):
        self.enabled = True

    def Disable(self):
        self.enabled = False

    def SetFocus(self):
        self.focused = True


def batch(identity='first', states=('queued',)):
    rows = [dict(row_id=f'{identity}-{number}', file=f'{identity}-{number}.txt',
                 state=state, message='', result=None, duplicate_of=None,
                 manifest={'size': 17}) for number, state in enumerate(states)]
    return dict(batch_id=identity, created='2026-11-26T17:00:00+00:00',
                rows=rows, counts=dict(Counter(states)), total=len(rows))


@pytest.fixture
def center(monkeypatch, tmp_path):
    pending = []
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        CallAfter=lambda callback: pending.append(callback), ID_CANCEL=5101))
    saved = {'first': batch()}

    def read(workspace):
        if workspace != 'library':
            raise ValueError('Unauthorized library.')
        return nullcontext(None)

    library = SimpleNamespace(root=tmp_path, read=Mock(side_effect=read),
        import_batches=Mock(side_effect=lambda workspace: tuple(deepcopy(list(saved.values())))),
        import_batch=Mock(side_effect=lambda workspace, identity: deepcopy(saved[identity])),
        plan_import_batch=Mock(), run_import_batch=Mock(), set_import_batch_row=Mock())
    jobs = []
    frame = SimpleNamespace(library=library, working=False, cancel_event=Event(), book=None)

    def run_job(title, operation, done, *, failed):
        frame.working = True
        frame.cancel_event.clear()
        jobs.append(SimpleNamespace(operation=operation, done=done, failed=failed))

    frame.run_job = Mock(side_effect=run_job)
    view = ImportCenterActions()
    view.frame, view.library, view.workspace = frame, library, 'library'
    view.busy = view.closed = False
    view.batch, view.summaries = deepcopy(saved['first']), ()
    view.collection_ids = [None, 'selected-collection']
    view.collection, view.languages = Control(selection=1), Control(selection=3)
    view.ocr_config = Config(languages='eng+ukr+slk')
    view.recursive = Control(value=True)
    view.batches, view.rows = Control(), Control(selection=0)
    view.details, view.status, view.cancel = Control(), Control(), Control()
    view.cancel.Disable()
    view.mutable = [view.collection, view.languages, view.recursive, view.batches, Control()]
    view.EndModal = Mock()
    view.jobs, view.pending, view.saved = jobs, pending, saved
    return view


def complete(center, job, value):
    center.frame.working = False
    job.done(value)


@pytest.mark.parametrize('existing', [False, True], ids=['new', 'confirmed-existing'])
def test_import_report_keeps_file_changed_during_report_render(center, monkeypatch, tmp_path, existing):
    from carr_library.ui import import_center as ui
    private = tmp_path / 'private'
    private.mkdir()
    center.library.root = private
    target = tmp_path / 'import-report.txt'
    if existing:
        target.write_bytes(b'Approved previous report')
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetPath.return_value = str(target)
    wx = sys.modules['wx']
    wx.ID_OK, wx.FD_SAVE, wx.FD_OVERWRITE_PROMPT = 1, 2, 4
    wx.FileDialog = Mock(return_value=chooser)
    monkeypatch.setattr('carr_library.ui.export_destination._confirm_replace', lambda *_: True)
    original = ui.batch_report

    def changed_during_render(value, **kwargs):
        report = original(value, **kwargs)
        target.write_bytes(b'Newer import report from another application')
        return report

    monkeypatch.setattr(ui, 'batch_report', changed_during_render)
    center.save_report()
    assert target.read_bytes() == b'Newer import report from another application'
    assert 'destination changed' in center.status.GetValue()
    chooser.Destroy.assert_called_once()


def test_plan_captures_choices_and_passes_live_cancellation_to_background_work(center):
    center.plan(('/selected/folder',))
    center.library.plan_import_batch.assert_not_called()
    assert center.busy and center.cancel.enabled
    assert all(not control.enabled for control in center.mutable)
    center.collection.SetSelection(0)
    center.ocr_config = Config(languages='eng')
    center.recursive.SetValue(False)
    center.cancel_operation()
    center.jobs[0].operation()
    args, kwargs = center.library.plan_import_batch.call_args
    assert args == ('library', ('/selected/folder',))
    assert kwargs['collections'] == ('selected-collection',)
    assert kwargs['config'].languages == 'eng+ukr+slk'
    assert kwargs['recursive'] is True and kwargs['cancelled']()


@pytest.mark.parametrize('control,selection', [('collection', -1), ('collection', 2)])
def test_invalid_plan_choices_never_start_a_job(center, control, selection):
    getattr(center, control).SetSelection(selection)
    with pytest.raises(ValueError, match='Choose a destination'):
        center.plan(('/selected/folder',))
    center.frame.run_job.assert_not_called()
    center.library.plan_import_batch.assert_not_called()


def test_missing_ocr_configuration_never_starts_a_plan(center):
    center.ocr_config = None
    with pytest.raises(ValueError, match='recognition languages'):
        center.plan(('/selected/folder',))
    center.frame.run_job.assert_not_called()


@pytest.mark.parametrize('profile', ['installed', 'fast', 'best'])
def test_model_choice_updates_new_plans_only_and_cancel_preserves_previous(center, monkeypatch, profile):
    from carr_library.ui import ocr_options
    selected = Config(languages='script/Latin+fra', dpi=200, orientation=True, model_profile=profile)
    chooser = Mock(return_value=selected)
    monkeypatch.setattr(ocr_options, 'choose_model_config', chooser)
    original = deepcopy(center.batch)
    center.choose_languages()
    chooser.assert_called_once_with(center, Config(languages='eng+ukr+slk'), preset_root=center.library.root)
    assert center.ocr_config == selected and center.batch == original
    assert 'script/Latin' in center.languages.value and 'previous settings' in center.status.value
    chooser.return_value = None
    center.choose_languages()
    assert center.ocr_config == selected and center.batch == original
    center.plan(('/selected/folder',))
    center.jobs[-1].operation()
    assert center.library.plan_import_batch.call_args.kwargs['config'] == selected


def test_busy_import_cannot_launch_model_configuration(center, monkeypatch):
    from carr_library.ui import ocr_options
    chooser = Mock()
    monkeypatch.setattr(ocr_options, 'choose_model_config', chooser)
    center.busy = True
    center.choose_languages()
    chooser.assert_not_called()
    assert 'Wait for the current operation' in center.status.value


def test_progress_is_marshaled_and_completion_preserves_quarantine_status(center):
    running = batch(states=('running',))
    reviewed = batch(states=('quarantined',))

    def run(workspace, identity, *, cancelled, retry_failed, progress):
        assert (workspace, identity, retry_failed) == ('library', 'first', True)
        assert not cancelled()
        progress(running)
        center.saved['first'] = reviewed
        return reviewed

    center.library.run_import_batch.side_effect = run
    center.run(retry=True)
    result = center.jobs[0].operation()
    assert center.batch['rows'][0]['state'] == 'queued'
    center.pending.pop(0)()
    assert center.batch['rows'][0]['state'] == 'running'
    complete(center, center.jobs[0], result)
    assert not center.busy and not center.cancel.enabled
    assert all(control.enabled for control in center.mutable)
    assert 'need page review' in center.status.value
    assert 'Review pending imported page' in center.details.value
    assert center.status.focused


def test_previous_job_progress_cannot_replace_a_new_batch(center):
    center.library.run_import_batch.side_effect = lambda workspace, identity, **kwargs: (
        kwargs['progress'](batch(identity, ('running',))), batch(identity, ('complete',)))[1]
    center.run()
    first = center.jobs[-1]
    first_result = first.operation()
    complete(center, first, first_result)
    center.batch = batch('second')
    center.run()
    center.pending.pop(0)()
    assert center.batch['batch_id'] == 'second'
    assert center.busy


def test_previous_job_completion_cannot_finish_the_next_job(center):
    center.run()
    first = center.jobs[-1]
    complete(center, first, batch('first', ('complete',)))
    center.batch = batch('second')
    center.run()
    first.done(batch('first', ('complete',)))
    assert center.busy and center.cancel.enabled
    assert center.batch['batch_id'] == 'second'
    assert all(not control.enabled for control in center.mutable)


def test_mismatched_progress_identity_is_ignored(center):
    center.library.run_import_batch.side_effect = lambda workspace, identity, **kwargs: (
        kwargs['progress'](batch('unrelated', ('running',))), batch(identity))[1]
    center.run()
    center.jobs[-1].operation()
    center.pending.pop(0)()
    assert center.batch['batch_id'] == 'first'


def test_planning_cancel_and_close_do_not_claim_unsaved_queue_is_saved(center):
    center.batch = None
    center.plan(('/selected/folder',))
    center.cancel_operation()
    assert center.frame.cancel_event.is_set()
    assert 'scan' in center.status.value.lower() and 'not saved' in center.status.value.lower()
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    center.close(event)
    event.Veto.assert_called_once()
    center.EndModal.assert_not_called()
    assert not center.closed
    assert 'your queue is saved' not in center.status.value.lower()


def test_failure_restores_controls_then_close_ends_the_modal(center):
    center.run()
    center.frame.working = False
    center.jobs[-1].failed(RuntimeError('Retained source changed.'))
    assert not center.busy and not center.cancel.enabled
    assert all(control.enabled for control in center.mutable)
    assert 'Retained source changed.' in center.status.value and center.status.focused
    center.close()
    assert center.closed
    center.EndModal.assert_called_once_with(5101)


def test_closed_view_drops_progress_and_completion(center):
    center.library.run_import_batch.side_effect = lambda workspace, identity, **kwargs: (
        kwargs['progress'](batch(identity, ('running',))), batch(identity))[1]
    center.run()
    job = center.jobs[-1]
    job.operation()
    center.closed = True
    before = (deepcopy(center.batch), center.status.value)
    center.pending.pop(0)()
    job.done(batch('different'))
    assert (center.batch, center.status.value) == before
    center.library.import_batches.assert_not_called()


def test_replaced_data_directory_cannot_receive_old_completion(center):
    center.run()
    center.frame.library = SimpleNamespace()
    complete(center, center.jobs[-1], batch('different'))
    center.library.import_batches.assert_not_called()
    assert center.batch['batch_id'] == 'first'
    assert 'library folder changed' in center.status.value


@pytest.mark.parametrize('index', [-1, 1])
def test_out_of_bounds_file_selection_cannot_mutate_a_row(center, index):
    center.rows.SetSelection(index)
    center.select_row()
    assert center.details.value == ''
    center.toggle_row()
    center.library.set_import_batch_row.assert_not_called()
    assert 'Select a file first' in center.status.value


@pytest.mark.parametrize('state,included', [('queued', False), ('excluded', True),
                                           ('duplicate', True)])
def test_explicit_file_selection_uses_stable_row_identity(center, state, included):
    center.batch = batch(states=(state,))
    center.library.set_import_batch_row.return_value = batch(
        states=('queued' if included else 'excluded',))
    center.toggle_row()
    center.library.set_import_batch_row.assert_called_once_with(
        'library', 'first', 'first-0', included=included)
    assert center.batch['rows'][0]['state'] == ('queued' if included else 'excluded')


def test_lost_authorization_clears_visible_batch_data(center):
    center._display(batch())
    center.library.read.side_effect = ValueError('Library unavailable.')
    center.refresh()
    assert center.batch is None and center.rows.items == [] and center.details.value == ''
    assert center.status.value == 'Library unavailable.'


def test_import_report_preserves_success_and_cleanup_notice(center, monkeypatch, tmp_path):
    from carr_library.research import export_file
    private = tmp_path / 'private'
    private.mkdir()
    center.library.root = private
    target = tmp_path / 'import-report.txt'
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetPath.return_value = str(target)
    wx = sys.modules['wx']
    wx.ID_OK, wx.FD_SAVE, wx.FD_OVERWRITE_PROMPT = 1, 2, 4
    wx.FileDialog = Mock(return_value=chooser)
    writer, calls = export_file.write_export, []
    def saved(*args, **kwargs):
        receipt = writer(*args, **kwargs)
        calls.append(receipt)
        return export_file.ExportReceipt(receipt.path, 'Saved; temporary cleanup needs attention.')
    monkeypatch.setattr(export_file, 'write_export', saved)
    center.save_report()
    assert len(calls) == 1 and target.is_file()
    assert 'Import report saved.' in center.status.GetValue()
    assert 'Saved; temporary cleanup needs attention.' in center.status.GetValue()
    chooser.Destroy.assert_called_once()


def test_terminal_callback_is_consumed_once_even_without_a_next_job(center):
    center.run()
    job = center.jobs[-1]
    complete(center, job, batch('first', ('complete',)))
    center.library.import_batches.reset_mock()
    before = (deepcopy(center.batch), center.status.value)
    job.failed(RuntimeError('stale failure'))
    job.done(batch('unexpected'))
    assert (center.batch, center.status.value) == before
    center.library.import_batches.assert_not_called()


def test_terminal_control_reentry_cannot_start_or_close_another_operation(center):
    center.run()
    first = center.jobs[-1]
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    original = center.mutable[0].Enable
    entered = False

    def enable():
        nonlocal entered
        original()
        if not entered:
            entered = True
            first.failed(RuntimeError('stale failure'))
            center.run()
            center.close(event)

    center.mutable[0].Enable = enable
    complete(center, first, batch('first', ('complete',)))
    assert len(center.jobs) == 1
    assert not center.busy and not center.cancel.enabled and not center.closed
    assert all(control.enabled for control in center.mutable)
    event.Veto.assert_called_once()
    center.EndModal.assert_not_called()
    center.mutable[0].Enable = original
    center.run()
    assert len(center.jobs) == 2 and center.busy and center.cancel.enabled


@pytest.mark.parametrize('change', ['library', 'working'])
def test_dispatch_rechecks_authority_after_native_focus(center, change):
    original = center.status.SetFocus
    changed = False

    def focus():
        nonlocal changed
        original()
        if not changed:
            changed = True
            if change == 'library':
                center.frame.library = SimpleNamespace()
            else:
                center.frame.working = True

    center.status.SetFocus = focus
    center.run()
    center.frame.run_job.assert_not_called()
    assert not center.busy and not center.cancel.enabled
    assert all(control.enabled for control in center.mutable)
    assert not center.frame.cancel_event.is_set()
    if change == 'library':
        assert 'library folder changed' in center.status.value
    else:
        assert center.frame.working
        assert 'operation is already running' in center.status.value.lower()


@pytest.mark.parametrize('locale,expected', [
    ('en', 'Operation cancelled before it started.'),
    ('uk', 'Операцію скасовано до її початку.'),
])
@pytest.mark.parametrize('boundary', ['disable', 'focus'])
@pytest.mark.parametrize('prior_cancel', [False, True])
def test_stop_before_frame_dispatch_is_not_cleared_or_borrowed(
        center, locale, expected, boundary, prior_cancel):
    center.frame.ui_language = locale
    if prior_cancel:
        center.frame.cancel_event.set()
    control = center.mutable[0] if boundary == 'disable' else center.status
    method = 'Disable' if boundary == 'disable' else 'SetFocus'
    original = getattr(control, method)
    entered = False

    def callback():
        nonlocal entered
        original()
        if not entered:
            entered = True
            center.cancel_operation()

    setattr(control, method, callback)
    center.run()
    center.frame.run_job.assert_not_called()
    center.library.run_import_batch.assert_not_called()
    assert center.frame.cancel_event.is_set() is prior_cancel
    assert not center.busy and not center.cancel.enabled
    assert all(item.enabled for item in center.mutable)
    assert expected in center.status.value
    assert center.status.focused
    setattr(control, method, original)
    center.run()
    center.frame.run_job.assert_called_once()
    assert center.busy and center.cancel.enabled
    assert not center.frame.cancel_event.is_set()
    center.cancel_operation()
    assert center.frame.cancel_event.is_set()


def test_admission_stop_never_cancels_another_frame_operation(center):
    original = center.status.SetFocus
    entered = False

    def focus():
        nonlocal entered
        original()
        if not entered:
            entered = True
            center.frame.working = True
            center.cancel_operation()

    center.status.SetFocus = focus
    center.run()
    center.frame.run_job.assert_not_called()
    center.library.run_import_batch.assert_not_called()
    assert center.frame.working
    assert not center.frame.cancel_event.is_set()
    assert not center.busy and not center.cancel.enabled
    assert 'Operation cancelled before it started.' in center.status.value

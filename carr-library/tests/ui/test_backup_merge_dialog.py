"""Real merge handlers with controlled widgets; native acceptance is separate."""
from pathlib import Path
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as N

import pytest

from carr_library.application import LibraryApp
from carr_library.ui import backup_merge_dialog as ui
from carr_library.ui import backup_capacity, incremental_backup_dialog
from tests.storage.test_backup_merge import forks, args, preview, tree_bytes


@pytest.fixture
def wx(monkeypatch):
    wx = ModuleType('wx')
    for index, name in enumerate(('VERTICAL', 'HORIZONTAL', 'ALL', 'EXPAND', 'HSCROLL',
            'TE_MULTILINE', 'TE_READONLY', 'ID_OK', 'ID_CANCEL', 'ID_YES', 'ID_NO', 'ID_ANY',
            'EVT_BUTTON', 'EVT_LISTBOX', 'EVT_CHOICE', 'EVT_MENU', 'YES_NO', 'NO_DEFAULT',
            'ICON_QUESTION', 'DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'ALIGN_RIGHT', 'DD_DIR_MUST_EXIST')):
        setattr(wx, name, 1 << index)
    wx.NOT_FOUND = -1
    wx.widgets, wx.questions = [], []
    wx.inspect = lambda dialog: wx.ID_CANCEL

    class Widget:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent, self.args, self.options = parent, args, kwargs
            self.value, self.name, self.selection = kwargs.get('value', ''), '', -1
            self.items = list(kwargs.get('choices', ()))
            self.enabled, self.default, self.destroyed = True, False, False
            self.callbacks = {}; self.modal_result = None
            wx.widgets.append(self)
        def SetName(self, value): self.name = value
        def SetSizer(self, value): self.sizer = value
        def Add(self, *args): pass
        def SetFocus(self): wx.focus = self
        def SetValue(self, value): self.value = value
        def GetValue(self): return self.value
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def Enable(self, value=True): self.enabled = bool(value)
        def SetDefault(self): self.default = True
        def SetEscapeId(self, value): self.escape = value
        def Bind(self, event, callback, *args, **kwargs): self.callbacks[event] = callback
        def Destroy(self): self.destroyed = True
        def EndModal(self, value): self.modal_result = value
        def ShowModal(self): return wx.inspect(self)
        def SetYesNoLabels(self, yes, no): self.yes_no = (yes, no)

    class Question(Widget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            wx.questions.append(self)
        def ShowModal(self): return wx.ID_NO
    for name in ('Dialog', 'BoxSizer', 'StaticText', 'TextCtrl', 'ListBox', 'Button', 'Choice'):
        setattr(wx, name, Widget)
    wx.MessageDialog = Question
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


def frame_for(forks, language, monkeypatch):
    frame = N(library=forks['original'], ui_language=language, _closing=False, working=False,
              cancel_event=Event(), jobs=[], reports=[], opened=[], outputs=[])
    frame.report = frame.reports.append
    frame.run_job = lambda title, operation, done: frame.jobs.append((title, operation, done))
    frame._open_data_root = frame.opened.append
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
        N(show_text=lambda frame, title, text: frame.outputs.append((title, text))))
    return frame


def choose_inputs(frame, forks, monkeypatch):
    directories, checksums = iter(forks['folders']), iter(forks['checksums'])
    monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', lambda frame: (True, None))
    monkeypatch.setattr(ui, '_directory', lambda frame, title: next(directories))
    monkeypatch.setattr(ui, '_checksum', lambda frame, title: next(checksums))
    monkeypatch.setattr(incremental_backup_dialog, '_new_folder', lambda *args: forks['destination'])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_review_dialog_uses_native_controls_unresolved_and_default_cancel(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    review = preview(forks)
    dialog = ui.make_review_dialog(frame, review)
    tr = ui.translator(frame)
    assert dialog.summary.name == tr('Merge summary')
    assert dialog.choice.name == tr('Version to retain in the merged library')
    assert dialog.status.name == tr('Merge decisions')
    assert dialog.status.options['style'] & wx.TE_READONLY
    assert dialog.status.options['style'] & wx.TE_MULTILINE
    assert dialog.status.GetValue() == tr('Selected {done} of {total} conflicts.',
                                        done=0, total=len(review['conflicts']))
    for name, caption in (('summary', 'Merge summary'), ('inventory', 'Conflicts and immutable blockers'),
                          ('details', 'Conflict details'), ('choice', 'Version to retain in the merged library'),
                          ('status', 'Merge decisions')):
        control, label = getattr(dialog, name), getattr(dialog, name + '_label')
        assert label.parent is dialog and label.options['label'] == tr(caption) == control.name
        assert wx.widgets[wx.widgets.index(control) - 1] is label
    assert dialog.inventory.items[0].startswith(tr('Research note') + ': Research')
    assert 'Original source' in dialog.inventory.items[0]
    assert 'Immutable source Ω' in dialog.inventory.items[0]
    assert dialog.choice.items == [tr('Unresolved'), tr('Use first backup'), tr('Use second backup')]
    assert dialog.choice.selection == 0 and not dialog.merge.enabled
    assert dialog.cancel.default and dialog.escape == wx.ID_CANCEL
    assert wx.focus is dialog.inventory
    dialog.merge.callbacks[wx.EVT_BUTTON](None)
    assert dialog.modal_result is None and wx.focus is dialog.status
    dialog.choice.SetSelection(2); dialog.choice.callbacks[wx.EVT_CHOICE](None)
    assert dialog.merge.enabled and set(dialog.decisions.values()) == {'second'}
    dialog.inventory.callbacks[wx.EVT_LISTBOX](None)
    assert dialog.choice.selection == 2
    dialog.choice.SetSelection(0); dialog.choice.callbacks[wx.EVT_CHOICE](None)
    assert not dialog.merge.enabled and dialog.decisions == {}
    assert not forks['destination'].exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_immutable_blocker_cannot_be_approved_through_actual_dialog_handler(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    review = preview(forks)
    blocker = dict(review['conflicts'][0], reason='The same job identity has different immutable definitions.')
    review['conflicts'], review['blockers'] = [], [blocker]
    dialog = ui.make_review_dialog(frame, review)
    assert not dialog.choice.enabled and not dialog.merge.enabled
    dialog.choice.SetSelection(1); dialog.changed()
    dialog.accept()
    assert dialog.decisions == {} and dialog.modal_result is None
    assert ui.translator(frame)('The same job identity has different immutable definitions.') in dialog.details.value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_full_handler_reviews_then_merges_real_backups_and_keeps_default_no(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    def select(dialog):
        assert not dialog.merge.enabled and dialog.cancel.default
        dialog.choice.SetSelection(2); dialog.choice.callbacks[wx.EVT_CHOICE](None)
        dialog.merge.callbacks[wx.EVT_BUTTON](None)
        return dialog.modal_result
    wx.inspect = select
    ui.show_merge_backups(frame)
    assert len(frame.jobs) == 1 and not forks['destination'].exists()
    _, operation, done = frame.jobs[0]
    reviewed = operation(); done(reviewed)
    assert len(frame.jobs) == 2 and not forks['destination'].exists()
    _, operation, done = frame.jobs[1]
    receipt = operation(); done(receipt)
    assert receipt['verified'] and frame.opened == []
    question, = wx.questions
    assert question.args[-1] & wx.NO_DEFAULT
    assert question.yes_no == (ui.translator(frame)('Open merged library'), ui.translator(frame)('Open later'))
    assert question.destroyed and receipt['history_sha256'] in frame.outputs[-1][1]
    assert LibraryApp(forks['destination']).evidence(forks['workspace'], forks['topic'])[0].note == 'second note Ω'


@pytest.mark.parametrize('point', ['capacity', 'first-folder', 'checksum', 'review'])
def test_cancel_before_merge_never_creates_output_or_queues_apply(forks, wx, monkeypatch, point):
    frame = frame_for(forks, 'en', monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    if point == 'capacity': monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', lambda frame: (False, None))
    elif point == 'first-folder': monkeypatch.setattr(ui, '_directory', lambda *args: None)
    elif point == 'checksum': monkeypatch.setattr(ui, '_checksum', lambda *args: None)
    ui.show_merge_backups(frame)
    if point == 'review':
        _, operation, done = frame.jobs[0]
        done(operation())
        assert len(frame.jobs) == 1
    else:
        assert frame.jobs == []
    assert not forks['destination'].exists()


@pytest.mark.parametrize('change', ['closing', 'library', 'cancel'])
def test_queued_worker_and_late_result_remain_bound_to_original_library(forks, wx, monkeypatch, change):
    frame = frame_for(forks, 'en', monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    ui.show_merge_backups(frame)
    _, operation, done = frame.jobs[0]
    review = operation()
    if change == 'closing': frame._closing = True
    elif change == 'library': frame.library = N(root=forks['destination'])
    else: frame.cancel_event.set()
    with pytest.raises(InterruptedError):
        operation()
    done(review)
    assert len(frame.jobs) == 1 and wx.questions == [] and not forks['destination'].exists()


def test_menu_registration_keeps_exact_stable_command(forks, wx, monkeypatch):
    frame = frame_for(forks, 'en', monkeypatch)
    registered, bound = [], []
    item = object()
    menu = N(Append=lambda identifier, title: (registered.append((identifier, title)), item)[1])
    frame.menu_bar = N(FindMenu=lambda title: 2, GetMenu=lambda index: menu)
    frame.Bind = lambda event, handler, native: bound.append((event, handler, native))
    monkeypatch.setitem(sys.modules, 'carr_library.ui.keyboard_settings',
        N(register_menu_command=lambda frame, spec, native: registered.append((spec, native))))
    assert ui.install_backup_merge(frame) is item
    assert registered[0][1] == 'Merge verified backups...'
    assert registered[1][0].command_id == 'library.merge_backups' and registered[1][1] is item
    assert bound[0][0] == wx.EVT_MENU and bound[0][2] is item



def _select_second(wx, dialog):
    dialog.choice.SetSelection(2)
    dialog.choice.callbacks[wx.EVT_CHOICE](None)
    dialog.merge.callbacks[wx.EVT_BUTTON](None)
    return dialog.modal_result


def _assert_reopened_merge(forks, before):
    # Reopen through the actual library service, not a mock receipt.
    result = LibraryApp(forks['destination'])
    assert result.evidence(forks['workspace'], forks['topic'])[0].note == 'second note Ω'
    assert len(result.topics(forks['workspace'])) == 3
    assert [tree_bytes(path) for path in forks['folders']] == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_review_and_completion_callbacks_are_single_owner_and_single_delivery(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    before = [tree_bytes(path) for path in forks['folders']]
    capacity_calls = []
    def capacity(_):
        capacity_calls.append(True)
        return (True, None) if len(capacity_calls) == 1 else (False, None)
    monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', capacity)
    def select(dialog):
        # A native modal event can reenter a menu handler. The existing
        # reviewed intent must not be superseded by this nested command.
        ui.show_merge_backups(frame)
        return _select_second(wx, dialog)
    wx.inspect = select
    ui.show_merge_backups(frame)
    _, operation, reviewed = frame.jobs[0]
    review = operation()
    reviewed(review)
    reviewed(review)
    assert capacity_calls == [True] and len(frame.jobs) == 2
    _, operation, completed = frame.jobs[1]
    receipt = operation()
    completed(receipt)
    completed(receipt)
    assert receipt['verified'] and len(wx.questions) == 1 and len(frame.outputs) == 1
    assert not frame._backup_merge_prompt_active
    _assert_reopened_merge(forks, before)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('point', ['modal-stop', 'destroy-stop', 'destroy-refusal'])
def test_review_stop_or_refused_dismissal_requires_fresh_retry(forks, wx, monkeypatch, language, point):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    before = [tree_bytes(path) for path in forks['folders']]
    def reject(dialog):
        answer = _select_second(wx, dialog)
        if point == 'modal-stop':
            frame.cancel_event.set()
        elif point == 'destroy-stop':
            original_destroy = dialog.Destroy
            def destroy():
                original_destroy()
                frame.cancel_event.set()
            dialog.Destroy = destroy
        else:
            dialog.Destroy = lambda: False
        return answer
    wx.inspect = reject
    ui.show_merge_backups(frame)
    _, operation, reviewed = frame.jobs[0]
    review = operation()
    reviewed(review)
    assert len(frame.jobs) == 1 and not forks['destination'].exists()
    assert not frame._backup_merge_prompt_active
    assert [tree_bytes(path) for path in forks['folders']] == before
    if point == 'destroy-refusal':
        expected = ('Закриття діалогу перегляду об’єднання не підтверджено.' if language == 'uk'
                    else 'The merge review dialog did not confirm closure.')
        assert frame.reports[-1] == expected
    else:
        assert frame.cancel_event.is_set()
    # A new command requires a fresh verified review and affirmative selection.
    frame.cancel_event.clear()
    choose_inputs(frame, forks, monkeypatch)
    wx.inspect = lambda dialog: _select_second(wx, dialog)
    ui.show_merge_backups(frame)
    _, operation, fresh_reviewed = frame.jobs[1]
    reviewed(review)  # retired callback cannot revive the old consent
    assert len(frame.jobs) == 2
    fresh_reviewed(operation())
    assert len(frame.jobs) == 3
    _, operation, completed = frame.jobs[2]
    receipt = operation()
    completed(receipt)
    assert receipt['verified']
    _assert_reopened_merge(forks, before)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_old_preview_cannot_publish_after_new_request_in_same_library(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    before = [tree_bytes(path) for path in forks['folders']]
    ui.show_merge_backups(frame)
    _, operation, old_reviewed = frame.jobs[0]
    old = operation()
    choose_inputs(frame, forks, monkeypatch)
    ui.show_merge_backups(frame)
    observations = []
    def select(dialog):
        observations.append(True)
        return _select_second(wx, dialog)
    wx.inspect = select
    old_reviewed(old)
    assert observations == [] and len(frame.jobs) == 2
    _, operation, fresh_reviewed = frame.jobs[1]
    fresh_reviewed(operation())
    assert observations == [True] and len(frame.jobs) == 3
    _, operation, completed = frame.jobs[2]
    receipt = operation()
    completed(receipt)
    assert receipt['verified']
    _assert_reopened_merge(forks, before)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('change', ['library', 'working', 'dismissal'])
def test_committed_merge_never_auto_opens_after_confirmation_owner_changes(forks, wx, monkeypatch, language, change):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    before = [tree_bytes(path) for path in forks['folders']]
    wx.inspect = lambda dialog: _select_second(wx, dialog)
    ui.show_merge_backups(frame)
    _, operation, reviewed = frame.jobs[0]
    reviewed(operation())
    _, operation, completed = frame.jobs[1]
    receipt = operation()
    question_factory = wx.MessageDialog
    def question(*args):
        dialog = question_factory(*args)
        def confirm():
            if change == 'library':
                frame.library = N(root=frame.library.root)
            elif change == 'working':
                frame.working = True
            return wx.ID_YES
        dialog.ShowModal = confirm
        if change == 'dismissal':
            dialog.Destroy = lambda: False
        return dialog
    wx.MessageDialog = question
    completed(receipt)
    assert receipt['verified'] and frame.opened == [] and frame.outputs == []
    assert not frame._backup_merge_prompt_active
    if change == 'dismissal':
        report = frame.reports[-1]
        assert receipt['root'] in report and receipt['history_sha256'] in report
        assert ui.translator(frame)('The merged library is saved; opening confirmation did not close.') in report
    _assert_reopened_merge(forks, before)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_late_stop_does_not_revoke_committed_result_and_fresh_open_consent(forks, wx, monkeypatch, language):
    frame = frame_for(forks, language, monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    before = [tree_bytes(path) for path in forks['folders']]
    wx.inspect = lambda dialog: _select_second(wx, dialog)
    ui.show_merge_backups(frame)
    _, operation, reviewed = frame.jobs[0]
    reviewed(operation())
    _, operation, completed = frame.jobs[1]
    receipt = operation()
    question_factory = wx.MessageDialog
    def question(*args):
        dialog = question_factory(*args)
        dialog.ShowModal = lambda: wx.ID_YES
        return dialog
    wx.MessageDialog = question
    frame.cancel_event.set()
    completed(receipt)
    assert receipt['verified'] and frame.opened == [forks['destination']]
    assert not frame._backup_merge_prompt_active
    _assert_reopened_merge(forks, before)

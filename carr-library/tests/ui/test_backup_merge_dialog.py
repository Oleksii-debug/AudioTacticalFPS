"""Real merge handlers with controlled widgets; native acceptance is separate."""
from pathlib import Path
import sys
from threading import Event
from types import ModuleType, SimpleNamespace as N

import pytest

from carr_library.application import LibraryApp
from carr_library.ui import backup_merge_dialog as ui
from carr_library.ui import backup_capacity, incremental_backup_dialog
from tests.storage.test_backup_merge import forks, args, preview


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

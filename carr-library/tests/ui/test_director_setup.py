"""Local director consent, native field ordering and supervised session contracts.

Portable boundary fixtures do not execute wx, downloads, a model or NVDA.
"""
import re
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.assistant import director_setup as setup
from carr_library.ui.director_setup import DirectorSetupDialog


@pytest.fixture
def window(tmp_path, monkeypatch):
    created = []
    # Patch only this module's host view; never fake the process-wide OS.
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(setup, 'platform', SimpleNamespace(machine=lambda: 'AMD64'))
    wx = SimpleNamespace(after_choose=lambda: None, after_consent=lambda: None,
                         decision=1, choose=1)
    for index, name in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'DEFAULT_DIALOG_STYLE',
            'RESIZE_BORDER', 'TE_MULTILINE', 'TE_READONLY', 'FD_OPEN', 'FD_FILE_MUST_EXIST',
            'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'EVT_BUTTON', 'EVT_CHOICE', 'EVT_CLOSE')):
        setattr(wx, name, 1 << index)
    wx.ID_OK = wx.YES = 1
    wx.ID_ANY = -1
    wx.NO, wx.ID_CLOSE = 2, 3
    wx.CallAfter = lambda function, *args: function(*args)
    class Widget:
        def __init__(self, kind, parent=None, **options):
            self.kind, self.parent, self.options = kind, parent, options
            self.name, self.selection, self.items = '', -1, []
            self.value = options.get('initial', '')
            self.destroyed, self.ended = False, None
            created.append(self)
        def SetName(self, value): self.name = value
        def GetName(self): return self.name
        def Wrap(self, value): pass
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
        def SetInsertionPoint(self, value): pass
        def Bind(self, *args): pass
        def Enable(self, value): self.enabled = value
        def SetItems(self, value): self.items = value
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def Destroy(self): self.destroyed = True
        def EndModal(self, value): self.ended = value
        def GetPath(self): return str(tmp_path)
        def ShowModal(self):
            wx.after_choose()
            return wx.choose
    def constructor(kind):
        return lambda parent=None, *args, **options: Widget(kind, parent, **options)
    for kind in ('Dialog', 'StaticText', 'Choice', 'SpinCtrl', 'TextCtrl', 'Button', 'DirDialog', 'FileDialog'):
        setattr(wx, kind, constructor(kind))
    wx.BoxSizer = wx.WrapSizer = lambda *_: SimpleNamespace(Add=lambda *a, **k: None)
    def ask(*args):
        wx.after_consent()
        return wx.decision
    wx.MessageBox = Mock(side_effect=ask)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), ui_language='en',
                            working=False, _closing=False, cancel_event=Event())
    profile = SimpleNamespace(id='a' * 32, name='Synthetic local profile', enabled=True)
    manager = SimpleNamespace(running=False, profiles=lambda: (profile,), setup=Mock(return_value=profile),
                              register=Mock(return_value=profile), close=Mock(), start=Mock(), stop=Mock(), health=Mock())
    def make(language='en'):
        frame.ui_language = language
        return DirectorSetupDialog(frame, None, manager)
    return SimpleNamespace(frame=frame, manager=manager, wx=wx, make=make, created=created)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_field_labels_precede_the_actual_native_widgets_and_mnemonics_are_distinct(window, language):
    dialog = window.make(language)
    fields = [item for item in window.created if item.kind in ('Choice', 'SpinCtrl', 'TextCtrl')]
    assert len(fields) == 3
    for field in fields:
        previous = window.created[window.created.index(field) - 1]
        assert previous.kind == 'StaticText'
        assert previous.options['label'].replace('&', '') == field.GetName()
    captions = [item.options['label'] for item in window.created if item.kind in ('StaticText', 'Button')]
    keys = [re.search(r'(?<!&)&([^&])', text)[1].casefold() for text in captions if re.search(r'(?<!&)&([^&])', text)]
    assert len(keys) == 9 and len(set(keys)) == len(keys)
    assert dialog.status.options['style'] & window.wx.TE_READONLY
    assert not window.wx.MessageBox.called and not window.manager.setup.called


@pytest.mark.parametrize('change', ['decline', 'picker-cancel', 'root-at-picker', 'root-at-consent', 'port-at-consent'])
def test_no_download_after_decline_or_changed_modal_intent(window, change):
    dialog = window.make()
    dialog.session.submit = Mock()
    if change == 'decline': window.wx.decision = window.wx.NO
    elif change == 'picker-cancel': window.wx.choose = window.wx.NO
    elif change == 'root-at-picker':
        window.wx.after_choose = lambda: setattr(window.frame, 'library', SimpleNamespace(root=window.frame.library.root))
    elif change == 'root-at-consent':
        window.wx.after_consent = lambda: setattr(window.frame, 'library', SimpleNamespace(root=window.frame.library.root))
    else:
        window.wx.after_consent = lambda: setattr(dialog.port, 'value', dialog.port.value + 1)
    dialog.download()
    assert window.wx.MessageBox.called is (change in ('decline', 'root-at-consent', 'port-at-consent'))
    assert not dialog.session.submit.called and not window.manager.setup.called


def test_download_is_delegated_only_after_explicit_default_no_consent(window):
    dialog = window.make()
    dialog.session.submit = Mock(return_value=True)
    dialog.download()
    assert window.wx.MessageBox.call_args.args[2] & window.wx.NO_DEFAULT
    assert dialog.session.submit.call_count == 1 and not window.manager.setup.called
    operation = dialog.session.submit.call_args.args[1]
    operation()
    assert window.manager.setup.call_count == 1
    _, reviewed_plan = window.manager.setup.call_args.args
    assert reviewed_plan['port'] == dialog.port.GetValue()
    assert reviewed_plan == setup.plan(dialog.port.GetValue())
    assert reviewed_plan['memory_allowance_bytes'] == 8 * 1024 ** 3
    assert window.manager.setup.call_args.kwargs['approved'] is True


@pytest.mark.parametrize('kind,stops_server', [('start', True), ('health', False), ('download', False)])
def test_close_waits_for_active_operation_and_only_cancels_its_pending_server_start(window, kind, stops_server):
    dialog = window.make()
    dialog.session.kind, dialog.session.busy = kind, True
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    dialog.close(event)
    assert event.Veto.called and dialog.session.cancel.is_set()
    assert window.manager.close.called is stops_server
    assert dialog.dialog.ended is None and not dialog.dialog.destroyed
    dialog.session._settled(dialog.session.generation)
    assert dialog.dialog.ended == window.wx.ID_CLOSE


def queue_frame_operation(window):
    pending = []
    def run_job(title, perform, *, done, failed, **options):
        window.frame.working = True
        pending.append(SimpleNamespace(title=title, perform=perform, done=done,
                                       failed=failed, options=options))
        return True
    window.frame.run_job = run_job
    return pending


def test_start_uses_supervised_worker_and_completes_with_the_selected_profile(window):
    dialog = window.make()
    pending = queue_frame_operation(window)
    window.manager.start.return_value = {'endpoint': 'http://127.0.0.1:18089/v1'}
    dialog.start()
    assert len(pending) == 1 and dialog.session.busy
    assert not window.manager.start.called
    assert not dialog.runtime.enabled and not dialog.buttons['resources'].enabled
    result = pending[0].perform()
    assert window.manager.start.call_args.args == ('a' * 32,)
    assert window.manager.start.call_args.kwargs['cancelled'] == dialog.session.stopped
    assert dialog.session.operation_finished and dialog.session.busy
    window.frame.working = False
    window.manager.running = True
    pending[0].done(result)
    assert not dialog.session.busy and dialog.selected_profile == 'a' * 32
    assert result['endpoint'] in dialog.status.value
    assert dialog.buttons['stop'].enabled and dialog.buttons['health'].enabled
    assert not dialog.port.enabled and not dialog.buttons['download'].enabled
    assert not dialog.buttons['register'].enabled


@pytest.mark.parametrize('invalid', ['disabled-profile', 'missing-selection'])
def test_start_rejects_disabled_or_missing_profile_without_work(window, invalid):
    dialog = window.make()
    pending = queue_frame_operation(window)
    if invalid == 'disabled-profile':
        dialog.profiles[0].enabled = False
    else:
        dialog.runtime.SetSelection(-1)
    dialog.start()
    assert not pending and not window.manager.start.called
    assert 'Choose an enabled saved local runtime.' in dialog.status.value


def test_close_before_pending_start_begins_cancels_without_entering_manager(window):
    dialog = window.make()
    pending = queue_frame_operation(window)
    dialog.start()
    event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
    dialog.close(event)
    assert event.Veto.called and window.manager.close.call_count == 1
    assert dialog.dialog.ended is None and dialog.session.cancel.is_set()
    with pytest.raises(InterruptedError):
        pending[0].perform()
    assert not window.manager.start.called
    assert dialog.dialog.ended == window.wx.ID_CLOSE and dialog.session.closed


def test_closing_idle_setup_retains_its_assistant_owned_running_model(window):
    window.manager.running = True
    dialog = window.make()
    dialog.close()
    assert dialog.dialog.ended == window.wx.ID_CLOSE and dialog.session.closed
    assert not window.manager.close.called and not window.manager.stop.called


@pytest.mark.parametrize('changed', [False, True])
def test_register_rechecks_picker_owner_and_delegates_verified_registration(window, changed):
    dialog = window.make()
    dialog.session.submit = Mock(return_value=True)
    if changed:
        window.wx.after_choose = lambda: setattr(window.frame, 'library',
            SimpleNamespace(root=window.frame.library.root))
    dialog.register()
    assert not window.manager.register.called
    if changed:
        assert not dialog.session.submit.called
    else:
        assert dialog.session.submit.call_count == 1
        operation = dialog.session.submit.call_args.args[1]
        operation()
        assert window.manager.register.call_args.args == (str(window.frame.library.root),)
        assert window.manager.register.call_args.kwargs['cancelled'] == dialog.session.stopped
    assert not window.wx.MessageBox.called and not window.manager.setup.called

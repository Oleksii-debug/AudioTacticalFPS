"""Current-window command ownership; actual Win32/wx controls have a native probe."""
from types import SimpleNamespace

import pytest

from carr_library.ui import live_desktop_controls as desktop


class Event:
    def __init__(self, kind=1, identity=0):
        self.identity, self.object = identity, None
    def GetId(self):
        return self.identity
    def SetEventObject(self, value):
        self.object = value


class Control:
    next_id = 100
    def __init__(self, parent=None, *, label=''):
        Control.next_id += 1
        self.identity, self.name = Control.next_id, ''
        self.enabled, self.value, self.bindings = True, False, {}
        self.label, self.parent = label, parent
        self.events = []
    def GetId(self):
        return self.identity
    def SetName(self, value):
        self.name = value
    def SetValue(self, value):
        self.value = value
    def GetValue(self):
        return self.value
    def Enable(self, value=True):
        self.enabled = value
    def Disable(self):
        self.enabled = False
    def IsEnabled(self):
        return self.enabled
    def Bind(self, event, action, **kwargs):
        self.bindings[(event, kwargs.get('id'))] = action
    def Unbind(self, event, *, handler, id):
        return self.bindings.pop((event, id), None) is not None
    def GetEventHandler(self):
        return self
    def ProcessEvent(self, event):
        self.events.append(event)
        return True


class Window(Control):
    def __init__(self):
        super().__init__()
        self.dying, self.conflict, self.release_failure = False, None, set()
        self.native, self.calls, self.visibility = {}, [], []
    def IsBeingDeleted(self):
        return self.dying
    def RegisterHotKey(self, identity, modifiers, key):
        self.calls.append(('register', identity, modifiers, key))
        if key == self.conflict:
            return False
        self.native[identity] = (modifiers, key)
        return True
    def UnregisterHotKey(self, identity):
        self.calls.append(('unregister', identity))
        if identity in self.release_failure:
            return False
        return self.native.pop(identity, None) is not None
    def Iconize(self, value):
        self.visibility.append(('iconize', value))
    def Raise(self):
        self.visibility.append(('raise',))


@pytest.fixture
def native(monkeypatch):
    monkeypatch.setattr(desktop, 'os', SimpleNamespace(name='nt'))
    wx = SimpleNamespace(MOD_CONTROL=2, MOD_ALT=1, WXK_F8=119, WXK_F9=120,
        WXK_F10=121, WXK_F11=122, EVT_HOTKEY='hotkey', EVT_CHECKBOX='checkbox',
        EVT_WINDOW_DESTROY='destroy', EVT_BUTTON=SimpleNamespace(typeId=7),
        CheckBox=Control, Button=Control, CommandEvent=Event, ALL=1)
    # Event constants must be hashable just like the real wx binders.
    class ButtonEvent:
        typeId = 7
    wx.EVT_BUTTON = ButtonEvent()
    return wx, Window()


def test_no_global_registration_exists_before_explicit_enable(native):
    wx, window = native
    calls = []
    owner = desktop.ReaderHotkeys(window, wx, calls.append)
    assert not owner.enabled and owner.owned == set() and window.calls == []
    owner.close()
    assert window.calls == [] and calls == []


def test_exact_nonreserved_keys_and_only_owned_callback_are_active(native):
    wx, window = native
    actions = []
    owner = desktop.ReaderHotkeys(window, wx, actions.append)
    owner.enable()
    assert {key for _, _, key in desktop.HOTKEYS} == {'WXK_F8', 'WXK_F9', 'WXK_F10', 'WXK_F11'}
    assert owner.owned == {identity for identity, _, _ in desktop.HOTKEYS}
    assert all(value[0] == wx.MOD_CONTROL | wx.MOD_ALT for value in window.native.values())
    for identity, action, _ in desktop.HOTKEYS:
        owner._event(Event(identity=identity))
        assert actions[-1] == action
    owner._event(Event(identity=42))
    assert len(actions) == 4
    owner.close()
    owner._event(Event(identity=desktop.HOTKEYS[0][0]))
    assert len(actions) == 4 and not window.native and not owner.owned


@pytest.mark.parametrize('conflict_index', range(4))
def test_conflict_rolls_back_only_successful_registrations_without_replacing_foreign_keys(native, conflict_index):
    wx, window = native
    window.native[42] = (9, 99)
    window.conflict = getattr(wx, desktop.HOTKEYS[conflict_index][2])
    owner = desktop.ReaderHotkeys(window, wx, lambda action: pytest.fail('No action was admitted.'))
    with pytest.raises(OSError, match='already in use'):
        owner.enable()
    assert not owner.enabled and owner.owned == set()
    assert window.native == {42: (9, 99)}
    assert [row[1] for row in window.calls if row[0] == 'unregister'] == [
        identity for identity, _, _ in desktop.HOTKEYS[:conflict_index]]


def test_failed_release_revokes_callbacks_and_retains_exact_ids_for_retry(native):
    wx, window = native
    actions = []
    owner = desktop.ReaderHotkeys(window, wx, actions.append)
    owner.enable()
    retained = desktop.HOTKEYS[1][0]
    window.release_failure.add(retained)
    with pytest.raises(OSError, match='acknowledged'):
        owner.close()
    assert owner.closed and not owner.enabled and owner.owned == {retained}
    owner._event(Event(identity=retained))
    assert actions == []
    window.release_failure.clear()
    owner.close()
    assert not owner.owned and not window.native
    assert ('unregister', 42) not in window.calls


def test_changed_native_owner_is_refused_before_registration(native):
    wx, window = native
    owner = desktop.ReaderHotkeys(window, wx, lambda action: None)
    window.identity += 1
    with pytest.raises(RuntimeError, match='no longer'):
        owner.enable()
    assert window.calls == []


def controller(native):
    wx, window = native
    errors, messages, focused, added = [], [], [], []
    reader = SimpleNamespace(wx=wx, dialog=window, closed=False, close_pending=False,
        guard=lambda: None, controls={name: Control() for name in ('read', 'pause', 'stop', 'close')},
        text=SimpleNamespace(SetFocus=lambda: focused.append(True)),
        _error=errors.append, _say=messages.append)
    owner = desktop.LiveDesktopControls(reader, SimpleNamespace(Add=lambda *args: added.append(args)))
    return owner, reader, errors, messages, focused, added


def test_desktop_controls_are_named_off_and_create_no_icon_or_global_keys(native):
    owner, reader, errors, messages, focused, added = controller(native)
    assert len(added) == 3 and all(row[0].name for row in added)
    assert not owner.global_keys.GetValue() and not owner.tray_choice.GetValue()
    assert owner.tray is None and not owner.minimize_button.IsEnabled()
    assert owner.window.calls == [] and not any(button.events for button in reader.controls.values())
    assert owner.close() == ''


@pytest.mark.parametrize('action', ['show', 'pause', 'stop', 'close'])
def test_visibility_and_existing_release_actions_survive_source_revocation(native, action):
    owner, reader, errors, messages, focused, _ = controller(native)
    def revoked():
        raise PermissionError('Source access changed.')
    reader.guard = revoked
    owner.invoke(action)
    assert errors == []
    if action == 'show':
        assert owner.window.visibility == [('iconize', False), ('raise',)] and focused == [True]
    else:
        event, = reader.controls[action].events
        assert event.object is reader.controls[action]
        assert event.GetId() == reader.controls[action].GetId()
    owner.close()


def test_read_remains_guarded_and_never_borrows_another_readers_button(native):
    owner, reader, errors, messages, focused, _ = controller(native)
    original = PermissionError('Source access changed.')
    reader.guard = lambda: (_ for _ in ()).throw(original)
    owner.invoke('read')
    assert errors == [original] and reader.controls['read'].events == []
    owner.close()
    owner.invoke('show')
    assert focused == []


def test_key_removal_does_not_require_new_source_authority(native):
    owner, reader, errors, messages, focused, _ = controller(native)
    owner.global_keys.SetValue(True)
    owner._keys()
    assert owner.hotkeys.enabled
    reader.guard = lambda: (_ for _ in ()).throw(PermissionError('Revoked'))
    owner.global_keys.SetValue(False)
    owner._keys()
    assert not owner.hotkeys.owned and not owner.window.native and errors == []


class Tray:
    def __init__(self):
        self.installed, self.calls = True, []
    def IsIconInstalled(self):
        return self.installed
    def RemoveIcon(self):
        self.calls.append('remove')
        self.installed = False
        return True
    def Destroy(self):
        self.calls.append('destroy-requested')


def test_tray_disable_restores_current_window_and_requests_its_own_icon_deletion(native):
    owner, reader, errors, messages, focused, _ = controller(native)
    tray = owner.tray = Tray()
    reader.guard = lambda: (_ for _ in ()).throw(PermissionError('Revoked'))
    owner.tray_choice.SetValue(False)
    owner._tray()
    assert tray.calls == ['remove', 'destroy-requested'] and owner.tray is None
    assert focused == [True] and errors == []
    assert not owner.minimize_button.IsEnabled()


@pytest.mark.parametrize('failure', ['revoked', 'removed'])
def test_minimize_refuses_without_current_authority_and_an_installed_icon(native, failure):
    owner, reader, errors, messages, focused, _ = controller(native)
    owner.tray = Tray()
    if failure == 'revoked':
        reader.guard = lambda: (_ for _ in ()).throw(PermissionError('Revoked'))
    else:
        owner.tray.installed = False
    owner.minimize()
    assert len(errors) == 1 and owner.window.visibility == []
    owner.close()


def test_only_exact_reader_destroy_event_revokes_its_owned_native_controls(native):
    owner, reader, errors, messages, focused, _ = controller(native)
    owner.hotkeys.enable()
    owner.tray = Tray()
    tray = owner.tray
    skipped = []
    owner._destroyed(SimpleNamespace(GetId=lambda: 42, Skip=lambda: skipped.append(42)))
    assert not owner.closed and owner.hotkeys.enabled
    owner._destroyed(SimpleNamespace(GetId=owner.window.GetId, Skip=lambda: skipped.append(owner.identity)))
    assert owner.closed and not owner.hotkeys.owned and not owner.window.native
    assert tray.calls == ['remove', 'destroy-requested']
    assert skipped == [42, owner.identity]

"""Session-only desktop controls for the current live reader.

These controls invoke the existing named reading actions. They create no
speech engine, player, worker pool, saved preference or remote connection.
"""
import os

from .audio_effects import _native_window_current

HOTKEYS = ((0x4c51, 'read', 'WXK_F9'), (0x4c52, 'pause', 'WXK_F10'),
           (0x4c53, 'stop', 'WXK_F11'), (0x4c54, 'show', 'WXK_F8'))


class ReaderHotkeys:
    """Own only registrations successfully made for this exact reader window."""
    def __init__(self, window, wx_module, invoke):
        self.window, self.wx, self.invoke = window, wx_module, invoke
        self.identity = window.GetId()
        self.owned, self.enabled, self.closed = set(), False, False
        self.actions = {identity: action for identity, action, _ in HOTKEYS}

    def _event(self, event):
        if (self.enabled and not self.closed
                and _native_window_current(self.window, self.identity)
                and event.GetId() in self.owned):
            self.invoke(self.actions[event.GetId()])

    def enable(self):
        if self.closed:
            raise RuntimeError('The reader hotkey owner is closed.')
        if self.enabled:
            return
        if os.name != 'nt':
            raise OSError('Global reading keys require Windows; ordinary reader keys remain available.')
        if not _native_window_current(self.window, self.identity):
            raise RuntimeError('The current reader window is no longer available.')
        if self.owned:
            self.disable()
        try:
            for identity, action, key in HOTKEYS:
                if not self.window.RegisterHotKey(identity,
                        self.wx.MOD_CONTROL | self.wx.MOD_ALT, getattr(self.wx, key)):
                    raise OSError('A requested global reading key is already in use. No key was replaced.')
                self.owned.add(identity)
                self.window.Bind(self.wx.EVT_HOTKEY, self._event, id=identity)
            self.enabled = True
        except BaseException:
            self.disable()
            raise

    def disable(self):
        self.enabled = False
        errors = []
        for identity in tuple(sorted(self.owned)):
            try:
                removed = self.window.UnregisterHotKey(identity)
                if removed:
                    self.owned.remove(identity)
                else:
                    errors.append(identity)
                self.window.Unbind(self.wx.EVT_HOTKEY, handler=self._event, id=identity)
            except (RuntimeError, ReferenceError):
                errors.append(identity)
        if errors:
            raise OSError('Windows has not acknowledged every owned global reading key release.')

    def close(self):
        self.closed = True
        self.disable()


class LiveDesktopControls:
    def __init__(self, reader, row):
        self.reader, self.wx = reader, reader.wx
        wx = self.wx
        self.window, self.identity = reader.dialog, reader.dialog.GetId()
        self.closed, self.tray = False, None
        self.hotkeys = ReaderHotkeys(self.window, wx, self.invoke)
        self.global_keys = wx.CheckBox(self.window,
            label='Global reading keys Ctrl+Alt+F8–F11, off by default')
        self.global_keys.SetName('Enable global reading keys for this session')
        self.global_keys.SetValue(False)
        self.tray_choice = wx.CheckBox(self.window,
            label='System-tray reading controls for this session')
        self.tray_choice.SetName('Enable system tray reading controls for this session')
        self.tray_choice.SetValue(False)
        self.minimize_button = wx.Button(self.window, label='Minimize reader with tray controls')
        self.minimize_button.SetName('Minimize reader with tray controls')
        self.minimize_button.Disable()
        for control in (self.global_keys, self.tray_choice, self.minimize_button):
            row.Add(control, 0, wx.ALL, 3)
        self.global_keys.Bind(wx.EVT_CHECKBOX, self._keys)
        self.tray_choice.Bind(wx.EVT_CHECKBOX, self._tray)
        self.minimize_button.Bind(wx.EVT_BUTTON, self.minimize)
        self.window.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        if os.name != 'nt':
            self.global_keys.Disable()

    def alive(self):
        return (not self.closed and not self.reader.closed and not self.reader.close_pending
                and _native_window_current(self.window, self.identity))

    def available(self, action):
        if not self.alive():
            return False
        if action == 'show':
            return True
        control = self.reader.controls.get(action)
        return control is not None and control.IsEnabled()

    def invoke(self, action):
        if not self.available(action):
            return
        try:
            if action == 'show':
                self.window.Iconize(False)
                self.window.Raise()
                self.reader.text.SetFocus()
                return
            if action not in ('pause', 'stop', 'close'):
                self.reader.guard()
            control = self.reader.controls[action]
            event = self.wx.CommandEvent(self.wx.EVT_BUTTON.typeId, control.GetId())
            event.SetEventObject(control)
            if not control.GetEventHandler().ProcessEvent(event):
                raise RuntimeError('The current reader action did not accept its native command.')
        except Exception as error:
            if self.alive():
                self.reader._error(error)

    def _keys(self, event=None):
        if not self.alive():
            return
        try:
            if self.global_keys.GetValue():
                self.reader.guard()
                self.hotkeys.enable()
                self.reader._say('Global keys enabled for this reader only: Ctrl+Alt+F9 Read, F10 Pause/resume, F11 Stop, F8 Show.')
            else:
                self.hotkeys.disable()
                self.reader._say('Global reading keys are disabled.')
        except Exception as error:
            self.global_keys.SetValue(False)
            self.reader._error(error)

    def _tray(self, event=None):
        if not self.alive():
            return
        try:
            if self.tray_choice.GetValue():
                self.reader.guard()
                self._install_tray()
            else:
                self.invoke('show')
                self._remove_tray()
            self.minimize_button.Enable(self.tray is not None)
        except Exception as error:
            self.tray_choice.SetValue(self.tray is not None)
            self.reader._error(error)

    def _install_tray(self):
        if self.tray is not None:
            return
        import wx.adv
        if not wx.adv.TaskBarIcon.IsAvailable():
            raise OSError('This Windows desktop does not provide a system tray.')
        controller = self
        class Tray(wx.adv.TaskBarIcon):
            def __init__(self):
                super().__init__()
                self.ids = [wx.NewIdRef() for _ in range(5)]
                self.entries = tuple(zip(self.ids, (
                    ('show', 'Show current reader'), ('read', 'Read current selection'),
                    ('pause', 'Pause or resume reading'), ('stop', 'Stop reading'),
                    ('close', 'Close current reader'))))
                for identity, (action, _) in self.entries:
                    self.Bind(wx.EVT_MENU, lambda event, selected=action: controller.invoke(selected),
                              id=int(identity))
                self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, lambda event: controller.invoke('show'))
            def CreatePopupMenu(self):
                menu = wx.Menu()
                for identity, (action, label) in self.entries:
                    item = menu.Append(int(identity), label)
                    item.Enable(controller.available(action))
                return menu
        tray = Tray()
        try:
            icon = wx.ArtProvider.GetIcon(wx.ART_INFORMATION, wx.ART_OTHER, (16, 16))
            if not icon.IsOk() or not tray.SetIcon(icon, 'Local reader controls'):
                raise OSError('Windows did not install the reader tray control.')
            if not tray.IsIconInstalled():
                raise OSError('The reader tray control did not retain its installed state.')
            self.tray = tray
        except BaseException:
            tray.Destroy()
            raise
        self.reader._say('System-tray controls refer only to this reader. They do not start speech automatically.')

    def _remove_tray(self):
        tray = self.tray
        if tray is None:
            return
        error = None
        try:
            if tray.IsIconInstalled() and (not tray.RemoveIcon() or tray.IsIconInstalled()):
                error = OSError('The native tray control did not complete its icon-removal call.')
        finally:
            tray.Destroy()
            self.tray = None
        if error is not None:
            raise error

    def minimize(self, event=None):
        if not self.alive() or self.tray is None:
            return
        try:
            self.reader.guard()
            if not self.tray.IsIconInstalled():
                raise OSError('Enable the current reader tray control before minimizing.')
            self.window.Iconize(True)
        except Exception as error:
            if self.alive():
                self.reader._error(error)

    def close(self):
        self.closed = True
        errors = []
        try:
            self.hotkeys.close()
        except (OSError, RuntimeError, ReferenceError) as error:
            errors.append(str(error))
        try:
            self._remove_tray()
        except (OSError, RuntimeError, ReferenceError) as error:
            errors.append(str(error))
        # Registration callbacks are already revoked even when a native release
        # is still unacknowledged. A Destroy event retries only our own handles.
        return ' '.join(errors)

    def _destroyed(self, event):
        if event.GetId() == self.identity:
            self.close()
        event.Skip()

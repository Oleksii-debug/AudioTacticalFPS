"""Contextual Reader commands sharing the application's validated keymap."""
from .keyboard_settings import (
    KeyboardManager, accelerator_tuple, show_command_launcher, show_keyboard_settings,
)
from .keyboard_labels import command_label, dialog_text, interface_language

from .keyboard_labels import command_label, dialog_text, interface_language


class ReaderKeyboardAdapter:
    def __init__(self, reader, manager=None):
        import wx
        self.reader = reader
        self.manager = manager or KeyboardManager()
        if self.manager.store is None:
            self.manager.private_root = reader.controller.desk.library.root
        self._ids = {}
        self._button_captions = {}
        self._disposed = False
        for command in self.manager.registry.commands('reader'):
            identifier = wx.NewIdRef()
            self._ids[command.command_id] = identifier
            reader.dialog.Bind(wx.EVT_MENU,
                               lambda event, identity=command.command_id: self.invoke(identity),
                               id=int(identifier))
        self.manager._adapters.add(self)
        self.refresh()

    def _available_pair(self, command_id):
        if self._disposed or self.reader.closed or self.reader.busy:
            return None
        pair = self.reader.command_buttons.get(command_id)
        if pair is None:
            return None
        try:
            enabled = pair[0].IsEnabled()
        except RuntimeError:
            return None
        # A native query may dispatch callbacks. Do not execute a different
        # handler or a closed/busy reader after that query returns.
        if (not enabled or self._disposed or self.reader.closed or self.reader.busy
                or self.reader.command_buttons.get(command_id) is not pair):
            return None
        return pair

    def available(self, command_id):
        return self._available_pair(command_id) is not None

    def invoke(self, command_id):
        pair = self._available_pair(command_id)
        if pair is None:
            return False
        pair[1](None)
        return True

    def refresh(self):
        if self._disposed or self.reader.closed:
            return
        import wx
        entries = []
        language = interface_language(self.manager)
        for command in self.manager.registry.commands('reader'):
            shortcut = self.manager.shortcut(command.command_id)
            if shortcut:
                entries.append(accelerator_tuple(shortcut, self._ids[command.command_id]))
            pair = self.reader.command_buttons.get(command.command_id)
            if pair is not None:
                button = pair[0]
                current_name = button.GetName()
                captured = self._button_captions.get(command.command_id)
                if captured is None or captured[0] is not button:
                    captured = (button, current_name)
                    self._button_captions[command.command_id] = captured
                original = captured[1]
                translated = command_label(language, command)
                name = original
                if language == 'uk' and translated != command.label:
                    suffix = '...' if original.endswith('...') else '…' if original.endswith('…') else ''
                    name = translated + suffix
                # The shortcut belongs only in the visible caption; keep the
                # accessible name stable across remaps and exact on EN return.
                if current_name != name:
                    button.SetName(name)
                button.SetLabel(name + (f' ({shortcut})' if shortcut else ''))
        self.reader.accelerators = entries
        self.reader.dialog.SetAcceleratorTable(wx.AcceleratorTable(entries))

    def apply_overrides(self, overrides):
        return self.manager.apply_overrides(overrides)

    def shortcut(self, command_id):
        return self.manager.shortcut(command_id)

    def guide(self):
        language = interface_language(self.manager)
        unassigned = dialog_text(language, 'Not assigned')
        return '\n'.join(
            f'{self.shortcut(command.command_id) or unassigned}: {command_label(language, command)}.'
            for command in self.manager.registry.commands('reader'))

    def commands(self, event=None):
        if self._disposed or self.reader.closed or self.reader.busy:
            return
        return show_command_launcher(self.reader.dialog, self.manager, context='reader',
                                     invoke=self.invoke, available=self.available)

    def settings(self, event=None):
        if self._disposed or self.reader.closed or self.reader.busy:
            return
        return show_keyboard_settings(self.reader.dialog, self.manager, context='reader')

    def close(self):
        if self._disposed:
            return
        self._disposed = True
        self.manager._adapters.discard(self)
        import wx
        for identifier in self._ids.values():
            try:
                self.reader.dialog.Unbind(wx.EVT_MENU, id=int(identifier))
            except RuntimeError:
                # Native window may already be gone. All queued callbacks are
                # disabled by _disposed; continue releasing the other bindings.
                continue

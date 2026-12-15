"""Native save, reading-copy and keyboard actions on the existing desktop."""
from dataclasses import dataclass
from pathlib import Path

from ..keybindings import (Command, KeybindingStore, normalize_shortcut,
                           validate_bindings, read_preferences, encode_preferences)
from ..research.export_file import write_binary_export
from .export_destination import approve_export_destination
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


def save_current(frame, event=None):
    """Commit the only modeless draft through its existing scoped transaction.

    Metadata and narration editors own their contextual Save commands. The
    main desktop never reports all-saved while a note write is still pending.
    """
    from .save_all import save_translator
    tr = save_translator(frame)
    if frame.working or getattr(frame, 'busy', False):
        frame.report(tr('An operation is running. Wait for completion or cancel it before saving.'))
        return False
    panel = getattr(frame, 'evidence', None)
    if panel is not None and panel._dirty():
        frame._restore_note_focus()
        panel.save_note()
        return True
    frame.report(tr('All changes in the main window are already saved. Open editors have their own Save command.'))
    return True


def install_save_coordinator(frame):
    """Bind existing draft stores to one completion-aware desktop coordinator."""
    from .save_all import SaveCoordinator, SaveResult
    coordinator = getattr(frame, '_save_coordinator', None)
    if coordinator is None:
        coordinator = frame._save_coordinator = SaveCoordinator()
    if 'research.note' not in coordinator.participants:
        def revision():
            panel = getattr(frame, 'evidence', None)
            if panel is None:
                return None
            row = panel.displayed
            return (id(panel), getattr(panel, '_evidence_epoch', 0),
                    getattr(panel, '_save_edit_generation', 0),
                    None if row is None else (row.evidence_id, row.note),
                    panel.note.GetValue())

        def dirty():
            panel = getattr(frame, 'evidence', None)
            return panel is not None and panel._dirty()

        def save_note(completed):
            panel = getattr(frame, 'evidence', None)
            if getattr(frame, '_closing', False):
                completed(SaveResult(False, 'The main window is closing.'))
            elif panel is None or not panel._dirty():
                completed(SaveResult(True))
            else:
                panel.save_note(completed=completed)

        coordinator.register('research.note', 'Research note', dirty=dirty, save=save_note,
                             focus=lambda: frame._restore_note_focus(), revision=revision)
    return coordinator


def save_all(frame, event=None):
    """Wait for every captured draft's existing durable save operation."""
    if getattr(frame, '_closing', False):
        return False
    from .save_all import save_translator
    coordinator = install_save_coordinator(frame)

    def completed(result):
        if not getattr(frame, '_closing', False):
            frame.report(result.message(translate=save_translator(frame)))

    started = coordinator.save_all(completed, cancelled=lambda: getattr(frame, '_closing', False))
    if not started:
        frame.report(save_translator(frame)('Save All is already waiting for a durable save result.'))
    return started


@dataclass
class MenuBinding:
    command: Command
    item: object
    label: str


def _plain(label):
    return label.split('\t', 1)[0].replace('&', '').rstrip('.').strip()


def collect_commands(menu_bar):
    """Snapshot default labels after all existing product menus are installed."""
    result = []

    def walk(menu, prefix):
        for item in menu.GetMenuItems():
            if item.IsSeparator():
                continue
            label = item.GetItemLabel()
            name = _plain(label)
            path = (*prefix, name)
            child = item.GetSubMenu()
            if child is not None:
                walk(child, path)
                continue
            shortcut = label.split('\t', 1)[1] if '\t' in label else ''
            configurable = shortcut.casefold() != 'alt+f4'
            command = Command('/'.join(path), ' — '.join(path), shortcut, configurable)
            result.append(MenuBinding(command, item, label.split('\t', 1)[0]))

    for index in range(menu_bar.GetMenuCount()):
        walk(menu_bar.GetMenu(index), (_plain(menu_bar.GetMenuLabel(index)),))
    validate_bindings([binding.command for binding in result], {})
    return tuple(result)


class KeyboardActions:
    def __init__(self, frame, bindings, dialogs=None):
        self.frame, self.bindings = frame, tuple(bindings)
        self.commands = tuple(binding.command for binding in self.bindings)
        self.dialogs = dialogs or NativeDialogs()
        self.overrides = {}
        self.notice = ''

    def _apply(self, overrides):
        values = validate_bindings(self.commands, overrides)
        old = [binding.item.GetItemLabel() for binding in self.bindings]
        try:
            for binding in self.bindings:
                shortcut = values[binding.command.identity]
                binding.item.SetItemLabel(binding.label + ('\t' + shortcut if shortcut else ''))
        except Exception:
            for binding, label in zip(self.bindings, old):
                binding.item.SetItemLabel(label)
            raise
        self.overrides = dict(overrides)
        return values

    def reload(self):
        self.notice = ''
        try:
            self._apply(KeybindingStore(self.frame.library.root).load())
        except (OSError, ValueError) as exc:
            self._apply({})
            self.notice = f'Default keyboard shortcuts are active because saved preferences could not be used: {exc}'
        return self.notice

    def save(self, overrides):
        validate_bindings(self.commands, overrides)
        previous = dict(self.overrides)
        self._apply(overrides)
        try:
            KeybindingStore(self.frame.library.root).save(self.commands, overrides)
        except Exception:
            self._apply(previous)
            raise

    def show_list(self, event=None):
        values = validate_bindings(self.commands, self.overrides)
        self.dialogs.show(self.frame, 'Current keyboard shortcuts', '\n'.join(
            f'{command.label}: {values[command.identity] or "No shortcut"}' for command in self.commands) +
            '\n\nThese are main-window commands. Modal readers and editors keep their contextual shortcuts. '
            'Ordinary text editing keys and Alt-menu letters remain reserved.')

    def change(self, event=None):
        try:
            commands = tuple(command for command in self.commands if command.configurable)
            values = validate_bindings(self.commands, self.overrides)
            labels = [f'{command.label}; {values[command.identity] or "No shortcut"}' for command in commands]
            index = self.dialogs.choose(self.frame, 'Keyboard shortcuts', 'Choose a command to change.', labels)
            if index is None:
                return
            if type(index) is not int or not 0 <= index < len(commands):
                raise ValueError('Choose one command.')
            command = commands[index]
            value = self.dialogs.text(self.frame, 'Change keyboard shortcut',
                command.label + '\nUse Ctrl+Shift+S, Alt+F8 or F6. Leave empty to remove the shortcut. '
                'Defaults can be restored from Options.', values[command.identity])
            if value is None:
                return
            candidate = {**self.overrides, command.identity: normalize_shortcut(value)}
            self.save(candidate)
            self.frame.report(f'Keyboard shortcut saved for {command.label}: {candidate[command.identity] or "none"}.')
        except Exception as exc:
            self.frame.report(f'Keyboard shortcut was not changed: {exc}')

    def reset(self, event=None):
        import wx
        if wx.MessageBox('Restore every main-window shortcut to its default?', 'Reset keyboard shortcuts',
                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.frame) != wx.YES:
            return
        try:
            self.save({})
            self.frame.report('Default main-window keyboard shortcuts restored and saved.')
        except Exception as exc:
            self.frame.report(f'Keyboard defaults could not be saved: {exc}')

    def transfer(self, *, save):
        import wx
        dialog = wx.FileDialog(self.frame, 'Export keyboard shortcuts' if save else 'Import keyboard shortcuts',
            defaultFile='research-keybindings.json' if save else '', wildcard='Keyboard preferences (*.json)|*.json',
            style=wx.FD_SAVE if save else (wx.FD_OPEN | wx.FD_FILE_MUST_EXIST))
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        try:
            if save:
                library = self.frame.library
                approval = approve_export_destination(self.frame, path, private_root=library.root)
                if approval is None:
                    return
                if self.frame.library is not library:
                    raise ValueError('The active library changed. Choose the export destination again.')
                write_binary_export(path, encode_preferences(self.overrides), private_root=library.root,
                                    approval=approval)
                self.frame.report('Keyboard shortcuts exported.')
            else:
                candidate = read_preferences(path)
                values = validate_bindings(self.commands, candidate)
                changed = [f'{command.label}: {values[command.identity] or "No shortcut"}'
                           for command in self.commands if values[command.identity] != command.shortcut]
                self.dialogs.show(self.frame, 'Keyboard import preview', '\n'.join(changed) or 'Default shortcuts.')
                if wx.MessageBox('Apply these keyboard shortcuts?', 'Import keyboard shortcuts',
                                 wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.frame) != wx.YES:
                    return
                self.save(candidate)
                self.frame.report('Keyboard shortcuts imported and saved.')
        except Exception as exc:
            self.frame.report(f'Keyboard preferences were not transferred: {exc}')


_NARRATION_UK = {
    'Wait for the current operation before opening a reading copy.':
        'Дочекайтеся завершення поточної операції, перш ніж відкривати копію для читання.',
    'The library changed. Open the reading copy again.':
        'Бібліотека змінилася. Відкрийте копію для читання знову.',
    'Reading copy was not opened: {error}': 'Не вдалося відкрити копію для читання: {error}',
    'Reading copies were not opened: {error}': 'Не вдалося відкрити копії для читання: {error}',
    'Text was not imported: {error}': 'Не вдалося імпортувати текст: {error}',
    'Clipboard reading copy was not opened: {error}': 'Не вдалося відкрити копію з буфера обміну: {error}',
    'Clipboard reading copy': 'Копія для читання з буфера обміну',
    'Choose a UTF-8 text file.': 'Виберіть текстовий файл у кодуванні UTF-8.',
    'The UTF-8 text file exceeds the reading-section budget.':
        'Текстовий файл UTF-8 перевищує допустимий обсяг розділу для читання.',
}


class NarrationActions:
    def __init__(self, frame):
        self.frame = frame

    def _scope(self, tr):
        if self.frame.working or getattr(self.frame, 'busy', False) or getattr(self.frame, '_closing', False):
            raise ValueError(tr('Wait for the current operation before opening a reading copy.'))
        return self.frame.library, self.frame.active

    def _guard(self, library, active, tr):
        if self.frame.library is not library or self.frame.active != active or getattr(self.frame, '_closing', False):
            raise ValueError(tr('The library changed. Open the reading copy again.'))
        if active is not None:
            from ..research.topic_tree import TopicTree
            with library.read(active[0]) as db:
                if active[1] is not None:
                    TopicTree(db, active[0])._visible(active[1])

    def new(self, event=None):
        tr = dialog_translator(self.frame, _NARRATION_UK)
        try:
            from ..reader.narration import NarrationStore, new_project
            from .narration_editor import open_narration_editor
            library, active = self._scope(tr)
            self._guard(library, active, tr)
            store = NarrationStore(library.root)
            project = new_project('', title='Untitled reading copy')
            open_narration_editor(self.frame, store, project, guard=lambda: self._guard(library, active, tr))
        except Exception as exc:
            self.frame.report(tr('Reading copy was not opened: {error}', error=str(exc)))

    def reopen(self, event=None):
        tr = dialog_translator(self.frame, _NARRATION_UK)
        try:
            from ..reader.narration import NarrationStore
            from .narration_editor import show_narration_projects
            library, active = self._scope(tr)
            self._guard(library, active, tr)
            show_narration_projects(self.frame, NarrationStore(library.root),
                                    workspace=active[0] if active is not None else None,
                                    guard=lambda: self._guard(library, active, tr))
        except Exception as exc:
            self.frame.report(tr('Reading copies were not opened: {error}', error=str(exc)))

    def import_text(self, event=None):
        tr = dialog_translator(self.frame, _NARRATION_UK)
        try:
            from ..reader.narration import NarrationStore
            from .narration_editor import import_reading_text
            library, active = self._scope(tr)
            self._guard(library, active, tr)
            import_reading_text(self.frame, NarrationStore(library.root),
                                guard=lambda: self._guard(library, active, tr))
        except Exception as exc:
            self.frame.report(tr('Text was not imported: {error}', error=tr(str(exc))))

    def clipboard(self, event=None):
        tr = dialog_translator(self.frame, _NARRATION_UK)
        from .reader_session_labels import session_translator
        clipboard_text = session_translator(self.frame)
        try:
            from ..reader.narration import NarrationStore, new_project
            from .clipboard_reading import read_clipboard_text
            from .narration_editor import open_narration_editor
            library, active = self._scope(tr)
            self._guard(library, active, tr)
            text = read_clipboard_text()
            self._guard(library, active, tr)
            project = new_project(text, title=tr('Clipboard reading copy'))
            open_narration_editor(self.frame, NarrationStore(library.root), project,
                                  guard=lambda: self._guard(library, active, tr))
        except Exception as exc:
            self.frame.report(tr('Clipboard reading copy was not opened: {error}',
                                 error=clipboard_text(str(exc))))


def install_productivity_actions(frame):
    """Install reading/save actions, then use the shared contextual registry.

    KeyboardActions above is retained only for validating older keymap exports.
    The running application has one settings store and one keyboard manager.
    """
    from .keyboard_settings import install_keyboard_settings, register_menu_command
    install_save_coordinator(frame)
    if getattr(frame, 'narration_actions', None) is not None:
        return install_keyboard_settings(frame)
    import wx

    def append(menu, label, handler):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, handler, item)
        return item

    narration = NarrationActions(frame)
    file_menu = wx.Menu()
    append(file_menu, '&Save current changes\tCtrl+S', lambda event: save_current(frame, event))
    append(file_menu, 'Save &all changes\tCtrl+Shift+S', lambda event: save_all(frame, event))
    file_menu.AppendSeparator()
    append(file_menu, '&New reading copy...', narration.new)
    append(file_menu, '&Import text as a reading copy...', narration.import_text)
    clipboard_item = append(file_menu, 'Read &clipboard as a reading copy...', narration.clipboard)
    append(file_menu, '&Open saved reading copy...', narration.reopen)
    frame.menu_bar.Insert(0, file_menu, '&File')
    reading = frame.menu_bar.FindMenu('Reading')
    if reading >= 0:
        menu = frame.menu_bar.GetMenu(reading)
        menu.AppendSeparator()
        append(menu, 'New editable reading copy...', narration.new)
        append(menu, 'Open saved reading copy...', narration.reopen)

    frame.narration_actions = narration
    from .command_registry import CommandSpec
    register_menu_command(frame, CommandSpec('reading.clipboard', 'Read clipboard as a reading copy',
                                            'main', ''), clipboard_item)
    return install_keyboard_settings(frame)

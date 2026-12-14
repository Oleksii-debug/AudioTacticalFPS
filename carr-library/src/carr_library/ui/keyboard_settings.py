"""Native keyboard settings and searchable commands for the existing desktop.

Only application-local commands are installed. Menu events keep their original
handlers, authorization checks and dirty-note protection. The persisted file
contains stable IDs and shortcut text, never Python callbacks or wx IDs.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import weakref

from ..keyboard_preferences import KeymapStore
from ..research.export_file import write_export
from .export_destination import approve_export_destination
from .builtin_keyboard_commands import (MAIN_COMMANDS, LEGACY_MAIN_COMMAND_PATHS,
                                        builtin_commands, plain_caption)
from .command_registry import (MAX_COMMANDS, CommandRegistry, ShortcutConflictError,
                               ShortcutError, normalize_shortcut)
from .keyboard_labels import (command_label, diagnostic_argument, dialog_text, interface_language,
                              matches_command, localize_load_notice, notice_with_detail)


CONTEXT_NAMES = {'main': 'Main window', 'reader': 'Reading Desk'}
_RENAMED_COMMAND_IDS = {'engines.audio_setup': 'engines.local_audio_setup'}


def _canonical_bindings(bindings):
    """Read shipped IDs in memory; explicit Save writes the canonical form."""
    if not isinstance(bindings, dict) or len(bindings) > MAX_COMMANDS:
        return bindings  # Keep the registry's bounded-map validation.
    canonical = {}
    for command_id, shortcut in bindings.items():
        identity = _RENAMED_COMMAND_IDS.get(command_id, command_id)
        normalized = normalize_shortcut(shortcut)
        if identity in canonical and canonical[identity] != normalized:
            raise ShortcutError(f'The keymap contains conflicting bindings for {identity}.')
        canonical[identity] = normalized
    return canonical


@dataclass
class _MenuBinding:
    item: object
    caption: str
    top_index: int


def _menu_items(menu):
    for item in menu.GetMenuItems():
        if item.IsSeparator():
            continue
        submenu = item.GetSubMenu()
        if submenu is not None:
            yield from _menu_items(submenu)
        else:
            yield item


def accelerator_tuple(shortcut, identifier):
    """Convert validated portable shortcut text through wx's own parser."""
    import wx
    entry = wx.AcceleratorEntry()
    if not entry.FromString(shortcut):
        raise ValueError('This keyboard combination is unavailable: ' + shortcut)
    return entry.GetFlags(), entry.GetKeyCode(), int(identifier)


class KeyboardManager:
    def __init__(self, frame=None, *, store=None, registry=None):
        self.frame = frame
        self.registry = registry or CommandRegistry(builtin_commands())
        self.store = store
        self.overrides = {}
        self.load_notice = ''
        self.bindings = {}
        self._adapters = weakref.WeakSet()
        self._unmanaged = {}
        self._pending_saved = None
        self._load()

    @property
    def load_notice(self):
        return localize_load_notice(interface_language(self), self._load_notice)

    @load_notice.setter
    def load_notice(self, notice):
        self._load_notice = notice

    def _load(self):
        self.overrides = {}
        self.load_notice = ''
        self._pending_saved = None
        if self.store is not None:
            try:
                loaded = _canonical_bindings(self.store.load())
                self._pending_saved = loaded
                self.overrides = self.registry.validate(loaded)
                self._pending_saved = None
            except (ValueError, OSError) as exc:
                self.load_notice = notice_with_detail(
                    'Keyboard settings could not be loaded. Default shortcuts are active. '
                    'The existing file was kept. Open Options, Keyboard shortcuts to repair it. ', exc)

    def change_root(self, root):
        self.store = KeymapStore(Path(root) / 'keyboard-shortcuts.json')
        self._load()
        self.activate_loaded()
        migrate_legacy_keymap(self, getattr(self, 'legacy_command_ids', {}))
        if self.load_notice and self.frame is not None:
            import wx
            wx.CallAfter(self.frame.report, self.load_notice)

    def register_menu_command(self, spec, item):
        """Register an explicit stable ID for a newly installed native module."""
        if spec.context != 'main':
            raise ValueError('A main-window menu command must use the main context.')
        top_index = self._top_index(item)
        known = {command.command_id: command for command in self.registry.commands()}
        proposed = CommandRegistry(self.registry.commands())
        if spec.command_id not in known:
            proposed.register(spec)
        elif known[spec.command_id] != spec:
            raise ValueError('The command is already registered with different metadata.')
        old_registry, old_bindings, old_unmanaged = self.registry, self.bindings, self._unmanaged
        old_overrides = self.overrides
        old_label = item.GetItemLabel()
        self.registry, self.bindings = proposed, dict(self.bindings)
        self.bindings[spec.command_id] = _MenuBinding(item, item.GetItemLabel().split('\t', 1)[0], top_index)
        try:
            self._discover()
            if self._pending_saved is not None:
                try:
                    recovered = self.validate(self._pending_saved)
                except ValueError:
                    pass  # Other modules may still be registering their IDs.
                else:
                    self.overrides = recovered
            self.validate(self.overrides)
            self._render()
        except Exception:
            self.registry, self.bindings, self._unmanaged = old_registry, old_bindings, old_unmanaged
            self.overrides = old_overrides
            item.SetItemLabel(old_label)
            self._render()
            raise
        if self._pending_saved is not None and self.overrides == self._pending_saved:
            self._pending_saved = None
            self.load_notice = ''

    def _top_index(self, wanted):
        try:
            menu_bar = self.frame.GetMenuBar()
            identifier = wanted.GetId()
            matches = [(index, item) for index in range(menu_bar.GetMenuCount())
                       for item in _menu_items(menu_bar.GetMenu(index))
                       if item.GetId() == identifier] if menu_bar is not None else []
            if len(matches) == 1 and matches[0][1] == wanted:
                return matches[0][0]
        except RuntimeError as exc:
            raise ValueError('The command is not attached to the current menu bar.') from exc
        raise ValueError('The command is not attached to the current menu bar.')

    def _discover(self):
        if self.frame is None:
            return
        bar = self.frame.GetMenuBar()
        if bar is None:
            self.bindings = {}
            self._unmanaged = {}
            return
        known = {(plain_caption(menu), plain_caption(label)): identity
                 for identity, menu, label, _ in MAIN_COMMANDS}
        current = {}
        present = {}
        for index in range(bar.GetMenuCount()):
            menu_caption = plain_caption(bar.GetMenuLabel(index))
            for item in _menu_items(bar.GetMenu(index)):
                present.setdefault(item.GetId(), []).append((index, item))
                label = item.GetItemLabel()
                identity = known.get((menu_caption, plain_caption(label)))
                if identity:
                    previous = current.get(identity)
                    if previous is not None and previous.item.GetId() != item.GetId():
                        raise ValueError('Duplicate native command: ' + label.split('\t', 1)[0])
                    current[identity] = _MenuBinding(item, label.split('\t', 1)[0], index)
        # Explicit registrations survive only while the same native item is live.
        # Numeric IDs may be reused, and a destroyed wx wrapper may raise on GetId.
        for identity, binding in self.bindings.items():
            if identity in current:
                continue
            try:
                matches = present.get(binding.item.GetId(), ())
                if len(matches) != 1:
                    continue
                index, item = matches[0]
                if not item == binding.item:
                    continue
            except RuntimeError:
                continue
            current[identity] = _MenuBinding(item, item.GetItemLabel().split('\t', 1)[0], index)
        self.bindings = current
        managed = {binding.item.GetId() for binding in current.values()}
        self._unmanaged = {}
        for index in range(bar.GetMenuCount()):
            for item in _menu_items(bar.GetMenu(index)):
                label = item.GetItemLabel()
                if item.GetId() in managed or '\t' not in label:
                    continue
                try:
                    shortcut = normalize_shortcut(label.split('\t', 1)[1])
                except ValueError:
                    # OS-owned Exit/Alt+F4 stays with the native window manager.
                    continue
                if shortcut:
                    self._unmanaged[shortcut] = label.split('\t', 1)[0].replace('&', '')

    def validate(self, overrides):
        normalized = self.registry.validate(_canonical_bindings(overrides))
        effective = self.registry.effective(normalized)
        for command in self.registry.commands('main'):
            shortcut = effective[command.command_id]
            if shortcut and shortcut in self._unmanaged:
                raise ShortcutConflictError(shortcut, self._unmanaged[shortcut])
        return normalized

    def refresh(self):
        self._discover()
        self.validate(self.overrides)
        self._render()

    def _render(self):
        effective = self.registry.effective(self.overrides)
        for identity, binding in self.bindings.items():
            shortcut = effective[identity]
            # Updating the native label removes the old implicit accelerator too.
            binding.item.SetItemLabel(binding.caption + ('\t' + shortcut if shortcut else ''))
        for adapter in tuple(self._adapters):
            adapter.refresh()

    def activate_loaded(self):
        """An incompatible saved map must not prevent opening the application."""
        try:
            self.refresh()
        except ValueError as exc:
            self.overrides = {}
            defaults = self.registry.effective({})
            for command in self.registry.commands('main'):
                if defaults[command.command_id] in self._unmanaged:
                    self.overrides[command.command_id] = ''
            self.refresh()
            self.load_notice = notice_with_detail(
                'Some keyboard settings conflict with newly installed commands. '
                'Safe defaults are active; conflicting defaults are unassigned. '
                'The saved file was kept. Review Options, Keyboard shortcuts. ', exc)

    def apply_overrides(self, overrides, *, source_guard=None):
        normalized = self.validate(overrides)
        # Validate native key conversion before writing or changing any window.
        for shortcut in self.registry.effective(normalized).values():
            if shortcut:
                accelerator_tuple(shortcut, 1)
        previous = dict(self.overrides)
        store = None
        generation = None
        self.overrides = normalized
        try:
            self.refresh()
            store = self.store
            if store is not None:
                generation = getattr(store, 'commit_generation', None)
                if source_guard is None:
                    store.save(normalized, self.registry)
                else:
                    store.save(normalized, self.registry, source_guard=source_guard)
        except BaseException as primary:
            # The disk replacement is the commit boundary. A later cleanup
            # error must not roll the live shortcuts back behind the saved map.
            if (store is not None and type(generation) is int
                    and store.commit_generation != generation):
                self.load_notice = ''
                self._pending_saved = None
                primary.keymap_committed = True
            else:
                self.overrides = previous
                try:
                    self._render()
                except BaseException as cleanup:
                    if isinstance(primary, Exception) and not isinstance(cleanup, Exception):
                        cleanup.add_note('Keyboard settings operation failed before rollback: '
                                         + type(primary).__name__)
                        raise
                    primary.add_note('Keyboard settings rollback also failed: '
                                     + type(cleanup).__name__)
            raise
        self.load_notice = ''
        self._pending_saved = None
        return dict(self.overrides)

    def shortcut(self, command_id):
        return self.registry.shortcut(command_id, self.overrides)

    def available(self, command_id):
        binding = self.bindings.get(command_id)
        if binding is None or self.frame is None or getattr(self.frame, '_closing', False):
            return False
        try:
            if not self.frame.IsEnabled() or not binding.item.IsEnabled():
                return False
            bar = self.frame.GetMenuBar()
            if bar is None:
                return False
            wanted = binding.item.GetId()

            def paths(menu, enabled):
                for item in menu.GetMenuItems():
                    if item.IsSeparator():
                        continue
                    submenu = item.GetSubMenu()
                    active = enabled and item.IsEnabled()
                    if submenu is not None:
                        yield from paths(submenu, active)
                    elif item.GetId() == wanted:
                        yield active and item == binding.item

            # A cached top index is not authoritative after native menu edits.
            # Reject detached commands, disabled ancestors and ambiguous IDs.
            matches = [active for index in range(bar.GetMenuCount())
                       for active in paths(bar.GetMenu(index), bar.IsEnabledTop(index))]
            return matches == [True]
        except RuntimeError:
            return False

    def invoke(self, command_id):
        binding = self.bindings.get(command_id)
        if (binding is None or not self.available(command_id)
                or self.bindings.get(command_id) is not binding):
            return False
        try:
            identifier = binding.item.GetId()
        except RuntimeError:
            return False
        import wx
        event = wx.CommandEvent(wx.EVT_MENU.typeId, identifier)
        event.SetEventObject(self.frame)
        return bool(self.frame.GetEventHandler().ProcessEvent(event))

    def help_text(self):
        language = interface_language(self)
        tr = lambda message: dialog_text(language, message)
        lines = [
            tr('Alt opens the native menus. Alt+O opens Options. Tab and Shift+Tab move between controls.'),
            tr('Use Options, Find a command to search commands by name and run the selected action.'),
            tr('Options, Keyboard shortcuts edits separate Main window and Reading Desk bindings.'),
            tr('These shortcuts work inside this application. Your usual text-editing and screen-reader keys remain available.'),
            '', tr('Current Main window shortcuts:'),
        ]
        for command in self.registry.commands('main'):
            if command.command_id in self.bindings:
                shortcut = self.shortcut(command.command_id) or tr('Not assigned')
                lines.append(f'{shortcut}: {command_label(language, command)}')
        lines.extend(('',
            tr('Within the Reading Desk, open Reader keyboard guide for its current contextual bindings.'),
            tr('Choose a library or research topic before running scoped actions. The original handlers still check access and selections.'),
            tr('Library, Import Center manages files, folders and resumable import queues.'),
            tr('Academic library manages references, reading progress, tags and notes. Bibliography exports references.'),
            tr('Research Search Center searches only the libraries you explicitly select.'),
            tr('Original source text stays read-only. Put your commentary in Evidence and Notes.'),
            tr('Reading or bookmarks do not approve quotations. Unknown printed pagination remains unknown.')))
        return '\n'.join(lines)


def _selection_index(control, count):
    """Native NOT_FOUND and unexpected indices never select a different row."""
    index = control.GetSelection()
    return index if type(index) is int and 0 <= index < count else None


def _live_keyboard_modal(dialog):
    # MSW hides an ended modal before ShowModal returns. Pending native events
    # must not save its abandoned draft, launch a command, or reclaim focus.
    try:
        return dialog.IsModal() and dialog.IsShown()
    except RuntimeError:
        return False


def _destroy_keyboard_dialog(dialog, primary=None):
    """Keep the initiating exception if native cleanup also fails."""
    try:
        dialog.Destroy()
    except Exception as cleanup:
        if primary is None:
            raise
        primary.add_note(f'Keyboard dialog cleanup also failed: {type(cleanup).__name__}')


class KeyboardSettingsDialog:
    """Edit a local draft; only Save applies and persists the entire valid map."""
    def __init__(self, parent, manager, *, context='main'):
        import wx
        self.wx, self.manager = wx, manager
        self.language = interface_language(manager)
        self.tr = lambda message: dialog_text(self.language, message)
        self.original_store = manager.store
        self.original_overrides = dict(manager.overrides)
        self.draft = dict(self.original_overrides)
        self._saving = False
        self._settled = False
        self._modal_started = False
        self._nested = False
        self.dialog = wx.Dialog(parent, title=self.tr('Keyboard shortcuts'), size=(760, 670))
        try:
            layout = wx.BoxSizer(wx.VERTICAL)
            explanation = wx.StaticText(self.dialog, label=self.tr(
                'Choose a context and command. Type a combination such as Ctrl+Shift+J; leave it empty to remove it. '
                'Changes take effect only when you choose Save.'))
            explanation.Wrap(710)
            layout.Add(explanation, 0, wx.ALL | wx.EXPAND, 8)
            self.contexts = list(dict.fromkeys(command.context for command in manager.registry.commands()))
            layout.Add(wx.StaticText(self.dialog, label=self.tr('Command context')), 0, wx.LEFT | wx.TOP, 8)
            self.context = wx.Choice(self.dialog, choices=[self.tr(CONTEXT_NAMES.get(value, value)) for value in self.contexts])
            self.context.SetName(self.tr('Command context'))
            self.context.SetSelection(self.contexts.index(context) if context in self.contexts else 0)
            layout.Add(self.context, 0, wx.ALL | wx.EXPAND, 8)
            layout.Add(wx.StaticText(self.dialog, label=self.tr('Filter commands')), 0, wx.LEFT, 8)
            self.search = wx.TextCtrl(self.dialog)
            self.search.SetName(self.tr('Filter keyboard commands'))
            layout.Add(self.search, 0, wx.ALL | wx.EXPAND, 8)
            self.commands = wx.ListBox(self.dialog)
            self.commands.SetName(self.tr('Commands and their current shortcuts'))
            layout.Add(self.commands, 1, wx.ALL | wx.EXPAND, 8)
            layout.Add(wx.StaticText(self.dialog, label=self.tr('Shortcut for selected command')), 0, wx.LEFT, 8)
            self.shortcut = wx.TextCtrl(self.dialog)
            self.shortcut.SetName(self.tr('Shortcut for selected command; leave empty to unassign'))
            layout.Add(self.shortcut, 0, wx.ALL | wx.EXPAND, 8)
            actions = wx.WrapSizer(wx.HORIZONTAL)
            for label, handler in (
                    ('&Assign shortcut', self.assign), ('Reset &selected', self.reset_selected),
                    ('Reset &all defaults', self.reset_all), ('&Import keymap...', self.import_map),
                    ('&Export keymap...', self.export_map)):
                button = wx.Button(self.dialog, label=self.tr(label))
                button.Bind(wx.EVT_BUTTON, handler)
                actions.Add(button, 0, wx.ALL, 4)
            layout.Add(actions, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
            self.status = wx.TextCtrl(self.dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
            self.status.SetName(self.tr('Keyboard settings status'))
            self.status.SetMinSize((-1, 75))
            layout.Add(self.status, 0, wx.ALL | wx.EXPAND, 8)
            footer = wx.BoxSizer(wx.HORIZONTAL)
            save = wx.Button(self.dialog, wx.ID_OK, self.tr('&Save'))
            save.Bind(wx.EVT_BUTTON, self.save)
            footer.Add(save, 0, wx.ALL, 4)
            footer.Add(wx.Button(self.dialog, wx.ID_CANCEL, self.tr('Cancel')), 0, wx.ALL, 4)
            layout.Add(footer, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
            self.dialog.SetSizer(layout)
            self.dialog.SetEscapeId(wx.ID_CANCEL)
            self.context.Bind(wx.EVT_CHOICE, self.rebuild)
            self.search.Bind(wx.EVT_TEXT, self.rebuild)
            self.commands.Bind(wx.EVT_LISTBOX, self.selected)
            self.rows = []
            self.rebuild()
            if manager.load_notice:
                self.status.ChangeValue(manager.load_notice)
            self.search.SetFocus()
        except BaseException as primary:
            self._settled = True
            _destroy_keyboard_dialog(self.dialog, primary)
            raise


    def _message(self, message):
        if getattr(self, '_settled', False) or not _live_keyboard_modal(self.dialog):
            return
        self.status.ChangeValue(self.tr(message))
        self.status.SetFocus()

    def rebuild(self, event=None, *, selected=None):
        if (getattr(self, '_settled', False) or (getattr(self, '_modal_started', False)
                and not _live_keyboard_modal(self.dialog))):
            return
        index = _selection_index(self.commands, len(self.rows))
        if selected is None and index is not None:
            selected = self.rows[index].command_id
        context_index = _selection_index(self.context, len(self.contexts))
        if context_index is None:
            self.rows = []
            self.commands.Set([])
            self.selected()
            return
        context = self.contexts[context_index]
        needle = self.search.GetValue().strip().casefold()
        self.rows = [command for command in self.manager.registry.commands(context)
                     if matches_command(self.language, command,
                                        self.manager.registry.shortcut(command.command_id, self.draft), needle)]
        self.commands.Set([f'{command_label(self.language, command)} — '
                           f'{self.manager.registry.shortcut(command.command_id, self.draft) or self.tr("Not assigned")}'
                           for command in self.rows])
        if self.rows:
            index = next((i for i, row in enumerate(self.rows) if row.command_id == selected), 0)
            self.commands.SetSelection(index)
        self.selected()

    def _selected(self):
        index = _selection_index(self.commands, len(self.rows))
        if index is None:
            raise ValueError(self.tr('Choose a command first.'))
        return self.rows[index]

    def selected(self, event=None):
        if (getattr(self, '_settled', False) or (getattr(self, '_modal_started', False)
                and not _live_keyboard_modal(self.dialog))):
            return
        try:
            command = self._selected()
        except ValueError:
            self.shortcut.ChangeValue('')
            self.shortcut.Disable()
            return
        self.shortcut.Enable()
        self.shortcut.ChangeValue(self.manager.registry.shortcut(command.command_id, self.draft))

    def assign(self, event=None):
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        try:
            command = self._selected()
            proposed = dict(self.draft)
            proposed[command.command_id] = self.shortcut.GetValue()
            self.draft = self.manager.validate(proposed)
            self.rebuild(selected=command.command_id)
            self._message('Shortcut assigned in this draft. Choose Save to apply the changes.')
        except (ValueError, OSError) as exc:
            self._message(self.tr('Keyboard settings error: ') + self.tr(diagnostic_argument(exc)))

    def reset_selected(self, event=None):
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        try:
            command = self._selected()
            proposed = dict(self.draft)
            proposed.pop(command.command_id, None)
            self.draft = self.manager.validate(proposed)
            self.rebuild(selected=command.command_id)
            self._message('Default restored for this command in the draft. Choose Save to apply.')
        except (ValueError, OSError) as exc:
            self._message(self.tr('Keyboard settings error: ') + self.tr(diagnostic_argument(exc)))

    def reset_all(self, event=None):
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        try:
            self.draft = self.manager.validate({})
            self.rebuild()
            self._message('All default shortcuts are selected in this draft. Choose Save to apply.')
        except ValueError as exc:
            self._message(self.tr('Keyboard settings error: ') + self.tr(diagnostic_argument(exc)))

    def _nested_current(self, draft):
        """Refuse a stale nested-dialog result before reading or publishing."""
        if getattr(self, '_settled', False) or not _live_keyboard_modal(self.dialog):
            return False
        if self.original_store is not self.manager.store:
            self._message('The active library folder changed. Close and reopen keyboard settings.')
            return False
        if self.manager.overrides != self.original_overrides or self.draft != draft:
            self._message('Keyboard shortcuts changed while this dialog was open. Close and reopen keyboard settings.')
            return False
        return True

    def _choose_keymap_path(self, *, importing):
        wx = self.wx
        if importing:
            chooser = wx.FileDialog(self.dialog, self.tr('Import keyboard shortcuts'),
                                    wildcard=self.tr('Keymap JSON (*.json)|*.json'),
                                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        else:
            chooser = wx.FileDialog(self.dialog, self.tr('Export keyboard shortcuts'),
                                    defaultFile='keyboard-shortcuts.json',
                                    wildcard=self.tr('Keymap JSON (*.json)|*.json'),
                                    style=wx.FD_SAVE)
        try:
            if (chooser.ShowModal() != wx.ID_OK or getattr(self, '_settled', False)
                    or not _live_keyboard_modal(self.dialog)):
                return None
            return Path(chooser.GetPath())
        finally:
            chooser.Destroy()

    def import_map(self, event=None):
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        self._nested = True
        try:
            draft = dict(self.draft)
            if not self._nested_current(draft):
                return
            path = self._choose_keymap_path(importing=True)
            if path is None or not self._nested_current(draft):
                return
            proposed = self.manager.validate(KeymapStore(path).load(require_existing=True))
            if not self._nested_current(draft):
                return
            self.draft = proposed
            self.rebuild()
            if not getattr(self, '_settled', False):
                self._message('Keymap imported into the draft. Review it and choose Save to apply.')
        except (ValueError, OSError, RuntimeError) as exc:
            if not getattr(self, '_settled', False):
                self._message(self.tr('Keymap not imported; the current draft was kept. ') + self.tr(diagnostic_argument(exc)))
        finally:
            self._nested = False

    def export_map(self, event=None):
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        self._nested = True
        try:
            draft = dict(self.draft)
            if not self._nested_current(draft):
                return
            path = self._choose_keymap_path(importing=False)
            if path is None or not self._nested_current(draft):
                return
            root = (self.manager.store.path.parent if self.manager.store is not None
                    else self.manager.private_root)
            # Retain the reviewed destination before preparing the payload;
            # validation must not authorize a file created or changed meanwhile.
            approval = approve_export_destination(self.dialog, path, private_root=root)
            if approval is None or not self._nested_current(draft):
                return
            normalized = self.manager.validate(draft)
            content = json.dumps({'version': 1, 'bindings': normalized}, ensure_ascii=False, indent=2) + '\n'
            if not self._nested_current(draft):
                return
            current_root = (self.manager.store.path.parent if self.manager.store is not None
                            else self.manager.private_root)
            if current_root != root:
                self._message('The active library folder changed. Close and reopen keyboard settings.')
                return
            write_export(path, content, private_root=root, approval=approval)
            if not getattr(self, '_settled', False):
                self._message('The draft keymap was exported. Application shortcuts change only after Save.')
        except (ValueError, OSError, RuntimeError, AttributeError) as exc:
            if not getattr(self, '_settled', False):
                self._message(self.tr('Keymap not exported. ') + self.tr(diagnostic_argument(exc)))
        finally:
            self._nested = False

    def save(self, event=None):
        # Native default-button and queued events must settle one draft once.
        if (getattr(self, '_settled', False) or getattr(self, '_saving', False)
                or getattr(self, '_nested', False) or not _live_keyboard_modal(self.dialog)):
            return
        self._saving = True
        try:
            if self.original_store is not self.manager.store:
                self._message('The active library folder changed. Close and reopen keyboard settings.')
                return
            # A second editor sharing this manager can advance the store's observed
            # identity. Its successful save must not authorize our older draft.
            if self.manager.overrides != self.original_overrides:
                self._message('Keyboard shortcuts changed while this dialog was open. Close and reopen keyboard settings.')
                return
            try:
                if _selection_index(self.context, len(self.contexts)) is None:
                    raise ValueError(self.tr('Choose a command context.'))
                if self.rows:
                    command = self._selected()
                    proposed = dict(self.draft)
                    proposed[command.command_id] = self.shortcut.GetValue()
                    self.draft = self.manager.validate(proposed)
                self.manager.apply_overrides(self.draft)
            except (ValueError, OSError) as exc:
                if getattr(exc, 'keymap_committed', False):
                    # Do not advertise a failed save when the atomic file
                    # replacement succeeded before cleanup failed.
                    self.original_overrides = dict(self.manager.overrides)
                    detail = exc.__cause__ if exc.__cause__ is not None else exc
                    self._message(self.tr('Shortcuts were saved, but cleanup failed. ')
                                  + self.tr(diagnostic_argument(detail)))
                else:
                    self._message(self.tr('Shortcuts were not saved. ') + self.tr(diagnostic_argument(exc)))
                return
            self._settled = True
            self.dialog.EndModal(self.wx.ID_OK)
        finally:
            self._saving = False

    def show(self):
        # Construction may populate hidden controls. After modal entry, only
        # a still-visible modal can own queued selection and filter events.
        self._modal_started = True
        primary = None
        try:
            return self.dialog.ShowModal() == self.wx.ID_OK
        except BaseException as exc:
            primary = exc
            raise
        finally:
            self._settled = True
            _destroy_keyboard_dialog(self.dialog, primary)


def show_keyboard_settings(parent, manager, *, context='main'):
    import wx
    focus = wx.Window.FindFocus()
    try:
        return KeyboardSettingsDialog(parent, manager, context=context).show()
    finally:
        if focus:
            try:
                focus.SetFocus()
            except RuntimeError:
                pass


def _launcher_selection_state(results, rows, enabled):
    if not rows:
        return False, 'No matching commands.'
    index = _selection_index(results, len(rows))
    if index is None:
        return False, 'Choose a command first.'
    can_run = bool(enabled.get(rows[index].command_id, False))
    return can_run, ('Ready to run.' if can_run else
                     'This command is unavailable in the current view.')


def show_command_launcher(parent, manager, *, context='main', invoke=None, available=None):
    import wx
    invoke = invoke or manager.invoke
    available = available or manager.available
    focus = wx.Window.FindFocus()
    language = interface_language(manager)
    tr = lambda message: dialog_text(language, message)
    dialog = None
    settled = False
    primary = None
    try:
        dialog = wx.Dialog(parent, title=tr('Find a command'), size=(720, 560))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=tr('Search commands. Use Tab to choose a result, then Run command.')),
                   0, wx.ALL | wx.EXPAND, 8)
        search = wx.TextCtrl(dialog)
        search.SetName(tr('Search commands by name'))
        layout.Add(search, 0, wx.ALL | wx.EXPAND, 8)
        results = wx.ListBox(dialog)
        results.SetName(tr('Matching commands and shortcuts'))
        layout.Add(results, 1, wx.ALL | wx.EXPAND, 8)
        status = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        status.SetName(tr('Command availability'))
        status.SetMinSize((-1, 55))
        layout.Add(status, 0, wx.ALL | wx.EXPAND, 8)
        footer = wx.BoxSizer(wx.HORIZONTAL)
        run = wx.Button(dialog, wx.ID_OK, tr('&Run command'))
        footer.Add(run, 0, wx.ALL, 4)
        footer.Add(wx.Button(dialog, wx.ID_CANCEL, tr('Cancel')), 0, wx.ALL, 4)
        layout.Add(footer, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        # Capture enablement before ShowModal disables the parent window.
        enabled = {command.command_id: available(command.command_id)
                   for command in manager.registry.commands(context)}
        rows = []
        choice = []

        def selected(event=None):
            if settled:
                return
            can_run, message = _launcher_selection_state(results, rows, enabled)
            run.Enable(can_run)
            status.ChangeValue(tr(message))

        def rebuild(event=None):
            if settled:
                return
            index = _selection_index(results, len(rows))
            previous = rows[index].command_id if index is not None else None
            needle = search.GetValue().strip().casefold()
            rows[:] = [command for command in manager.registry.commands(context)
                       if matches_command(language, command, manager.shortcut(command.command_id), needle)]
            results.Set([f'{command_label(language, command)} — {manager.shortcut(command.command_id) or tr("Not assigned")}'
                         + ('' if enabled.get(command.command_id) else ' — ' + tr('unavailable')) for command in rows])
            if rows:
                results.SetSelection(next((i for i, row in enumerate(rows)
                                           if row.command_id == previous), 0))
            selected()

        def accept(event=None):
            nonlocal settled
            if settled or not _live_keyboard_modal(dialog):
                return
            index = _selection_index(results, len(rows))
            if index is not None and enabled.get(rows[index].command_id, False):
                choice[:] = [rows[index].command_id]
                settled = True
                dialog.EndModal(wx.ID_OK)

        search.Bind(wx.EVT_TEXT, rebuild)
        results.Bind(wx.EVT_LISTBOX, selected)
        results.Bind(wx.EVT_LISTBOX_DCLICK, accept)
        run.Bind(wx.EVT_BUTTON, accept)
        rebuild()
        search.SetFocus()
        accepted = dialog.ShowModal() == wx.ID_OK
    except BaseException as exc:
        primary = exc
        raise
    finally:
        settled = True
        try:
            if dialog is not None:
                _destroy_keyboard_dialog(dialog, primary)
        finally:
            if focus:
                try:
                    focus.SetFocus()
                except RuntimeError:
                    pass
    if accepted and choice and available(choice[0]):
        return invoke(choice[0])  # The dispatcher still validates live state.
    return False


def register_menu_command(frame, spec, item):
    """Register before or after the shared menu manager has been installed."""
    manager = getattr(frame, 'keyboard_commands', None)
    if manager is not None:
        return manager.register_menu_command(spec, item)
    if spec.context != 'main':
        raise ValueError('Native main-window menus require the main context.')
    pending = getattr(frame, '_pending_keyboard_commands', [])
    if any(previous.command_id == spec.command_id for previous, _ in pending):
        raise ValueError('This command is already waiting for keyboard registration.')
    frame._pending_keyboard_commands = [*pending, (spec, item)]


def _complete_menu_registry(frame, registry, pending):
    """Adapt older menu installers to the same registry without losing commands.

    Built-in and explicitly registered semantic IDs take precedence. Remaining
    historical menu paths receive a stable digest ID, independent of wx IDs or
    menu positions. Their old identities are retained for keymap migration.
    New modules should use register_menu_command with an explicit semantic ID.
    """
    from .command_registry import CommandSpec
    from .productivity import collect_commands
    explicit = {item.GetId(): spec.command_id for spec, item in pending}
    known = {(plain_caption(menu), plain_caption(label)): identity
             for identity, menu, label, _ in MAIN_COMMANDS}
    discovered, legacy = [], {}
    for binding in collect_commands(frame.GetMenuBar()):
        command = binding.command
        if not command.configurable:
            continue
        parts = command.identity.split('/')
        identity = explicit.get(binding.item.GetId()) or known.get(
            (plain_caption(parts[0]), plain_caption(binding.label)))
        if identity is None:
            identity = 'menu.' + sha256(command.identity.encode('utf-8')).hexdigest()[:24]
            registry.register(CommandSpec(identity, command.label, 'main', command.shortcut))
        legacy[command.identity] = identity
        discovered.append((identity, binding.item))
    for old_path, identity in LEGACY_MAIN_COMMAND_PATHS:
        live = [item for registered, item in discovered if registered == identity]
        if not live:
            continue
        if len(live) != 1 or old_path in legacy and legacy[old_path] != identity:
            raise ValueError('A historical command path has no unique live command.')
        legacy[old_path] = identity
    return discovered, legacy


def migrate_legacy_keymap(manager, legacy_ids):
    """Preserve a valid old map when there is no newer map; never erase it."""
    from ..keybindings import FILENAME, KeybindingStore
    if manager.store is None or manager.store.path.exists():
        return False
    from ..legacy_ui_preferences import SHORTCUTS, migrate_shortcuts
    if os.path.lexists(manager.store.path.parent / SHORTCUTS):
        try:
            return migrate_shortcuts(manager)
        except (ValueError, OSError, RuntimeError) as exc:
            manager.load_notice = notice_with_detail(
                'The canonical keyboard preferences were kept unchanged. '
                'Review Options, Keyboard shortcuts before using them. ', exc)
            return False
    if not (manager.store.path.parent / FILENAME).exists():
        return False
    try:
        legacy_store = KeybindingStore(manager.store.path.parent)
        old = legacy_store.load()
        unavailable = set(old) - legacy_ids.keys()
        if unavailable:
            raise ValueError('An older shortcut refers to a command unavailable in this version.')
        translated = {legacy_ids[name]: value for name, value in old.items()}
        if len(translated) != len(old):
            raise ValueError('Several older shortcuts refer to the same command.')
        manager.apply_overrides(translated)
    except (ValueError, OSError) as exc:
        manager.load_notice = notice_with_detail(
            'The older keyboard preferences were kept unchanged. '
            'Review Options, Keyboard shortcuts before using them. ', exc)
        return False
    return True


def install_keyboard_settings(frame):
    import wx
    existing = getattr(frame, 'keyboard_commands', None)
    if existing is not None:
        existing.refresh()
        return existing
    menu = wx.Menu()
    commands = menu.Append(wx.ID_ANY, '&Find a command...\tCtrl+Shift+P')
    settings = menu.Append(wx.ID_ANY, '&Keyboard shortcuts...\tCtrl+Alt+K')
    language_action = getattr(frame, 'choose_interface_language', None)
    if callable(language_action):
        language_item = menu.Append(wx.ID_ANY, '&Interface language...')
        frame.Bind(wx.EVT_MENU, language_action, language_item)
    frame.GetMenuBar().Append(menu, '&Options')
    pending = getattr(frame, '_pending_keyboard_commands', [])
    registry = CommandRegistry((*builtin_commands(), *(spec for spec, _ in pending)))
    discovered, legacy_ids = _complete_menu_registry(frame, registry, pending)
    manager = KeyboardManager(frame, registry=registry,
                              store=KeymapStore(Path(frame.library.root) / 'keyboard-shortcuts.json'))
    manager.legacy_command_ids = legacy_ids
    for identity, item in discovered:
        manager.bindings[identity] = _MenuBinding(
            item, item.GetItemLabel().split('\t', 1)[0], manager._top_index(item))
    frame._pending_keyboard_commands = []
    frame.keyboard_commands = manager
    frame.Bind(wx.EVT_MENU, lambda event: show_command_launcher(frame, manager), commands)
    frame.Bind(wx.EVT_MENU, lambda event: show_keyboard_settings(frame, manager), settings)
    manager.activate_loaded()
    migrate_legacy_keymap(manager, legacy_ids)
    if manager.load_notice:
        wx.CallAfter(frame.report, manager.load_notice)
    return manager

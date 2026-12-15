"""Explicit native import of retained canonical reading histories."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..reader.legacy_reading import (
    LegacyReadingStore, authorize_snapshot, decode_snapshot, history_description,
    project_from_snapshot, read_snapshot, snapshot_import_files,
    snapshot_session_files, session_snapshot_guard,
)
from ..reader.narration import NarrationStore
from ..ingest.writer_guard import exclusive_writer
from ..research.topic_tree import TopicTree
from .narration_editor import open_narration_editor
from .research_actions import NativeDialogs
from .reading_history_labels import HISTORY_UK
from .studio_dialog_language import dialog_translator


_IMPORT_UK = {
    **HISTORY_UK,
    'The reading import dialog did not confirm closure.':
        'Закриття діалогу імпорту читання не підтверджено.',
    'Reading import dialog cleanup also failed: {error}':
        'Також не вдалося закрити діалог імпорту читання: {error}',
    "Import an earlier reading history or recovery session": "Імпортувати попередню історію читання або сеанс відновлення",
    "Reading history or recovery JSON (*.json)|*.json|All files (*.*)|*.*": "Історія читання або відновлення JSON (*.json)|*.json|Усі файли (*.*)|*.*",
    "Review historical reading revision": "Переглянути історичну редакцію тексту для читання",
    "The complete original history will be retained unchanged. Create a new editable copy only after reviewing this revision.": "Повна початкова історія залишиться незмінною. Створюйте нову редаговану копію лише після перегляду цієї редакції.",
    "New reading-copy title (up to 200 characters)": "Назва нової копії для читання (до 200 символів)",
    "New reading-copy title": "Назва нової копії для читання",
    "Retained source positions and historical revision": "Збережені позиції в джерелі й історична редакція",
    "Historical reading text preview": "Попередній перегляд історичного тексту для читання",
    "Create new editable reading copy": "Створити нову редаговану копію для читання",
    "Cancel": "Скасувати",
    "Historical reading choices": "Історичні варіанти читання",
    "Wait for the current operation or cancel it first.": "Дочекайтеся завершення поточної операції або спочатку скасуйте її.",
    "Open a library before importing a reading history.": "Перед імпортом історії читання відкрийте бібліотеку.",
    "The library or topic changed. Reopen the reading import.": "Бібліотека або тема змінилася. Відкрийте імпорт історії читання знову.",
    "Reading-copy import cancelled.": "Імпорт копії для читання скасовано.",
    "Reading earlier reading-copy history": "Читання попередньої історії копії для читання",
    "There are no retained reading histories in this library.": "У цій бібліотеці немає збережених історій читання.",
    "Open retained reading history": "Відкрити збережену історію читання",
    "Choose the original compact history.": "Виберіть початкову компактну історію.",
    "Choose one retained reading history.": "Виберіть одну збережену історію читання.",
    "Loading retained reading histories": "Завантаження збережених історій читання",
    "The imported reading copy belongs to another library.": "Імпортована копія для читання належить іншій бібліотеці.",
    "Choose historical reading revision": "Вибрати історичну редакцію тексту для читання",
    "Saved cursor: {revision}. All {count} edits, including redo history, remain available.": "Збережена позиція в історії: {revision}. Усі редагування ({count}), включно з історією повторного застосування, залишаються доступними.",
    "Choose an existing historical reading revision.": "Виберіть наявну історичну редакцію тексту для читання.",
    "Checking historical source positions": "Перевірка історичних позицій у джерелі",
    "Historical reading copy saved; complete original history retained.": "Історичну копію для читання збережено; повна початкова історія залишилася незмінною.",
    "Saving imported reading copy": "Збереження імпортованої копії для читання",
}


@contextmanager
def _owned_import_dialog(dialog, tr):
    def destroy():
        if dialog.Destroy() is False:
            raise RuntimeError(tr('The reading import dialog did not confirm closure.'))
    try:
        yield
    except BaseException as error:
        try:
            destroy()
        except BaseException as cleanup:
            error.add_note(tr('Reading import dialog cleanup also failed: {error}', error=cleanup))
        raise
    else:
        destroy()


class ReadingImportDialogs(NativeDialogs):
    def choose(self, parent, title, label, choices):
        tr = dialog_translator(parent, _IMPORT_UK)
        if title not in (tr('Open retained reading history'), tr('Choose historical reading revision')):
            # The imported project hands the same dialog adapter to its editor.
            # Other editor choices retain the existing generic presentation.
            return super().choose(parent, title, label, choices)
        import wx
        from .research_actions import localize_dialog_buttons
        dialog = wx.SingleChoiceDialog(parent, label, title, list(choices))
        with _owned_import_dialog(dialog, tr):
            dialog.SetName(title)
            localize_dialog_buttons(dialog, parent, wx)
            dialog.SetEscapeId(wx.ID_CANCEL)
            children = list(dialog.GetChildren())
            for child in children:
                children.extend(child.GetChildren())
                if isinstance(child, wx.ListBox):
                    child.SetName(tr('Historical reading choices'))
                    child.SetFocus()
            if dialog.ShowModal() != wx.ID_OK:
                return None
            selected = dialog.GetSelection()
            if type(selected) is not int or not 0 <= selected < len(choices):
                raise ValueError(tr('Choose an existing historical reading revision.'))
            return selected

    def path(self, parent):
        import wx
        tr = dialog_translator(parent, _IMPORT_UK)
        picker = wx.FileDialog(parent, tr('Import an earlier reading history or recovery session'),
            wildcard=tr('Reading history or recovery JSON (*.json)|*.json|All files (*.*)|*.*'),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        with _owned_import_dialog(picker, tr):
            return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None

    def preview(self, parent, snapshot):
        import wx
        tr = dialog_translator(parent, _IMPORT_UK)
        dialog = wx.Dialog(parent, title=tr('Review historical reading revision'), size=(900, 720),
                           style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        with _owned_import_dialog(dialog, tr):
            dialog.SetName(tr('Review historical reading revision'))
            layout = wx.BoxSizer(wx.VERTICAL)
            label = wx.StaticText(dialog, label=tr(
                'The complete original history will be retained unchanged. '
                'Create a new editable copy only after reviewing this revision.'))
            label.Wrap(850)
            layout.Add(label, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('New reading-copy title (up to 200 characters)')),
                       0, wx.LEFT | wx.RIGHT, 8)
            title = wx.TextCtrl(dialog, value=snapshot.title[:200])
            title.SetName(tr('New reading-copy title'))
            layout.Add(title, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Retained source positions and historical revision')),
                       0, wx.LEFT | wx.RIGHT, 8)
            history = wx.TextCtrl(dialog, value=history_description(snapshot, translate=tr),
                                  style=wx.TE_READONLY | wx.TE_MULTILINE)
            history.SetName(tr('Retained source positions and historical revision'))
            history.SetMinSize((-1, 150))
            layout.Add(history, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Historical reading text preview')),
                       0, wx.LEFT | wx.RIGHT, 8)
            text = wx.TextCtrl(dialog, value=snapshot.text,
                               style=wx.TE_READONLY | wx.TE_MULTILINE)
            text.SetName(tr('Historical reading text preview'))
            layout.Add(text, 2, wx.EXPAND | wx.ALL, 8)
            buttons = wx.StdDialogButtonSizer()
            create = wx.Button(dialog, wx.ID_OK, tr('Create new editable reading copy'))
            create.SetName(tr('Create new editable reading copy'))
            cancel = wx.Button(dialog, wx.ID_CANCEL, tr('Cancel'))
            cancel.SetName(tr('Cancel'))
            buttons.AddButton(create)
            buttons.AddButton(cancel)
            buttons.Realize()
            layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
            dialog.SetSizer(layout)
            dialog.SetEscapeId(wx.ID_CANCEL)
            text.SetInsertionPoint(0)
            text.SetFocus()
            return title.GetValue() if dialog.ShowModal() == wx.ID_OK else None


@dataclass(frozen=True)
class _Scope:
    library: object
    workspace: str
    topic: str | None

    @property
    def ids(self):
        return self.workspace, self.topic


class ReadingImportActions:
    def __init__(self, frame, *, dialogs=None, editor=open_narration_editor):
        self.frame = frame
        self.dialogs = dialogs or ReadingImportDialogs()
        self.editor = editor

    def _text(self, message, **values):
        return dialog_translator(self.frame, _IMPORT_UK)(message, **values)

    def _scope(self):
        if (self.frame.working or getattr(self.frame, 'busy', False)
                or getattr(self.frame, '_closing', False)):
            raise ValueError(self._text('Wait for the current operation or cancel it first.'))
        if self.frame.active is None:
            raise ValueError(self._text('Open a library before importing a reading history.'))
        scope = _Scope(self.frame.library, *self.frame.active)
        self._guard(scope, cancelled=False)
        return scope

    def _guard(self, scope, *, cancelled=True):
        if (self.frame.library is not scope.library or self.frame.active != scope.ids
                or getattr(self.frame, '_closing', False)):
            raise ValueError(self._text('The library or topic changed. Reopen the reading import.'))
        if cancelled and self.frame.cancel_event.is_set():
            raise InterruptedError(self._text('Reading-copy import cancelled.'))
        with scope.library.read(scope.workspace) as db:
            if scope.topic is not None:
                TopicTree(db, scope.workspace)._visible(scope.topic)

    def _job(self, scope, label, work, done):
        self._guard(scope, cancelled=False)
        def operation():
            self._guard(scope)
            result = work()
            self._guard(scope)
            return result
        def completed(result):
            try:
                self._guard(scope)
                done(result)
            except Exception as exc:
                self.frame.report(self._text(str(exc)))
        self.frame.run_job(self._text(label), operation, completed)

    def import_file(self, event=None):
        try:
            scope = self._scope()
            path = self.dialogs.path(self.frame)
            if path is None:
                return
            self._guard(scope, cancelled=False)
            self._job(scope, 'Reading earlier reading-copy history',
                lambda: read_snapshot(path, cancelled=self.frame.cancel_event.is_set),
                lambda snapshot: self._choose_revision(scope, snapshot, str(Path(path).absolute())))
        except Exception as exc:
            self.frame.report(self._text(str(exc)))

    def open_retained(self, event=None):
        try:
            scope = self._scope()
            originals = {}
            def load():
                with exclusive_writer(scope.library.root):
                    files = snapshot_import_files(scope.library.root,
                                                   cancelled=self.frame.cancel_event.is_set)
                    with session_snapshot_guard(scope.library.root, cancelled=self.frame.cancel_event.is_set):
                        sessions = snapshot_session_files(scope.library.root, cancelled=self.frame.cancel_event.is_set)
                    for name, raw in sessions.items():
                        originals[sha256(raw).hexdigest()] = str(scope.library.root / name)
                        files[name] = raw
                rows = []
                seen = set()
                for raw in files.values():
                    self._guard(scope)
                    snapshot = decode_snapshot(raw, cancelled=self.frame.cancel_event.is_set)
                    if (snapshot.archive_sha256 not in seen
                            and (snapshot.source_anchor is None or snapshot.source_anchor.workspace == scope.workspace)):
                        rows.append(snapshot)
                        seen.add(snapshot.archive_sha256)
                return tuple(sorted(rows, key=lambda row: (row.title.casefold(), row.archive_sha256)))
            def choose(rows):
                if not rows:
                    self.frame.report(self._text('There are no retained reading histories in this library.'))
                    return
                labels = [row.title + ' — ' + row.archive_sha256[:12] for row in rows]
                selected = self.dialogs.choose(self.frame, self._text('Open retained reading history'),
                                               self._text('Choose the original compact history.'), labels)
                if selected is None:
                    return
                if type(selected) is not int or not 0 <= selected < len(rows):
                    raise ValueError(self._text('Choose one retained reading history.'))
                self._guard(scope)
                self._choose_revision(scope, rows[selected], originals.get(rows[selected].archive_sha256))
            self._job(scope, 'Loading retained reading histories', load, choose)
        except Exception as exc:
            self.frame.report(self._text(str(exc)))

    def _choose_revision(self, scope, snapshot, original_path):
        self._guard(scope)
        if snapshot.source_anchor is not None and snapshot.source_anchor.workspace != scope.workspace:
            raise ValueError(self._text('The imported reading copy belongs to another library.'))
        selected = self.dialogs.choose(self.frame, self._text('Choose historical reading revision'),
            self._text('Saved cursor: {revision}. All {count} edits, including redo history, remain available.',
                       revision=snapshot.saved_revision, count=len(snapshot.edits)),
            (self._text('0 — Original snapshot'), *snapshot.revision_labels[1:]))
        if selected is None:
            return
        if type(selected) is not int or not 0 <= selected <= len(snapshot.edits):
            raise ValueError(self._text('Choose an existing historical reading revision.'))
        self._guard(scope)
        def prepare():
            chosen = snapshot.at(selected, cancelled=self.frame.cancel_event.is_set)
            authorize_snapshot(scope.library, scope.workspace, chosen,
                               cancelled=self.frame.cancel_event.is_set)
            return chosen
        self._job(scope, 'Checking historical source positions', prepare,
                  lambda chosen: self._preview(scope, chosen, original_path))

    def _preview(self, scope, snapshot, original_path):
        self._guard(scope)
        title = self.dialogs.preview(self.frame, snapshot)
        if title is None:
            return
        self._guard(scope)
        # Validate the proposed title/project before any retained state is written.
        project = project_from_snapshot(snapshot, title=title, original_path=original_path)
        def save():
            authorize_snapshot(scope.library, scope.workspace, snapshot,
                               cancelled=self.frame.cancel_event.is_set)
            self._guard(scope)
            LegacyReadingStore(scope.library.root).retain(
                snapshot.raw, cancelled=self.frame.cancel_event.is_set)
            self._guard(scope)
            store = NarrationStore(scope.library.root)
            digest = store.save(project)
            return store, project, digest
        def opened(result):
            store, saved, digest = result
            self._guard(scope)
            self.frame.report(self._text('Historical reading copy saved; complete original history retained.'))
            self.editor(self.frame, store, saved, expected_digest=digest,
                        guard=lambda: self._guard(scope, cancelled=False), dialogs=self.dialogs)
        self._job(scope, 'Saving imported reading copy', save, opened)


def install_reading_import_actions(frame):
    """Stable semantic commands, with no new default shortcut collision."""
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'reading_import_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools'), None)
    if menu is None:
        raise ValueError('Install the shared Tools menu before reading-history actions.')
    actions = ReadingImportActions(frame)
    for command, label, handler in (
        ('reading.import_legacy_copy', 'Import earlier reading-copy history...', actions.import_file),
        ('reading.open_legacy_history', 'Open retained reading-copy history...', actions.open_retained),
    ):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, handler, item)
        register_menu_command(frame, CommandSpec(command, label.rstrip('.'), 'main'), item)
    frame.reading_import_actions = actions
    return actions

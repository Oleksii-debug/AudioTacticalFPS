"""Native English-first interface preference and passive local pack review."""
from pathlib import Path

from ..interface_localization import (InterfaceLanguageChanged,
    InterfacePreferenceStore, MESSAGES, english_pack, read_pack, resolve_preference)


class InterfaceLanguageDialog:
    def __init__(self, parent, manager):
        import wx
        self.wx, self.parent, self.manager = wx, parent, manager
        self.original_store = manager.store
        self.library = getattr(parent, 'library', None)
        if self.original_store is None:
            raise ValueError('Open a library before changing its interface preference.')
        self.store = InterfacePreferenceStore(self.original_store.path.parent)
        self.saved = False
        self.closed = False
        self.current()
        try:
            preference = self.store.load()
            _, notice = resolve_preference(preference)
            initial = notice or MESSAGES.text('locale.active' if self.store.path.exists() else 'locale.default')
        except (ValueError, OSError, RuntimeError) as exc:
            initial = MESSAGES.text('locale.invalid', error=str(exc))
        self.dialog = None
        try:
            self.dialog = wx.Dialog(parent, title=MESSAGES.text('locale.title'), size=(760, 510))
            layout = wx.BoxSizer(wx.VERTICAL)
            for key in ('locale.explanation', 'locale.coverage'):
                label = wx.StaticText(self.dialog, label=MESSAGES.text(key))
                label.Wrap(710)
                layout.Add(label, 0, wx.ALL | wx.EXPAND, 8)
            layout.Add(wx.StaticText(self.dialog, label=MESSAGES.text('locale.selection')),
                       0, wx.LEFT | wx.TOP, 8)
            self.selection = wx.Choice(self.dialog, choices=[MESSAGES.text('locale.english')])
            self.selection.SetName(MESSAGES.text('locale.selection'))
            self.selection.SetSelection(0)
            layout.Add(self.selection, 0, wx.ALL | wx.EXPAND, 8)
            self.status = wx.TextCtrl(self.dialog, value=initial,
                                     style=wx.TE_READONLY | wx.TE_MULTILINE)
            self.status.SetName(MESSAGES.text('locale.status_name'))
            layout.Add(self.status, 1, wx.ALL | wx.EXPAND, 8)
            actions = wx.WrapSizer(wx.HORIZONTAL)
            for key, callback in (('locale.review', self.review),
                                  ('locale.reset', self.save), ('locale.save', self.save)):
                button = wx.Button(self.dialog, label=MESSAGES.text(key))
                button.Bind(wx.EVT_BUTTON, callback)
                actions.Add(button, 0, wx.ALL, 4)
            close = wx.Button(self.dialog, wx.ID_CANCEL, MESSAGES.text('locale.close'))
            close.SetDefault()
            actions.Add(close, 0, wx.ALL, 4)
            layout.Add(actions, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
            self.dialog.SetSizer(layout)
            self.dialog.SetEscapeId(wx.ID_CANCEL)
            self.selection.SetFocus()
            self.current()
        except BaseException as error:
            self.closed = True
            if self.dialog is not None:
                try:
                    self.dialog.Destroy()
                except RuntimeError:
                    pass
            raise

    def current(self):
        if (self.closed or getattr(self.parent, '_closing', False)
                or getattr(self.parent, 'working', False) or getattr(self.parent, 'busy', False)
                or self.manager.store is not self.original_store
                or getattr(self.parent, 'library', None) is not self.library):
            raise InterfaceLanguageChanged(MESSAGES.text('locale.changed'))
        self.store._current_root()
        return False

    def message(self, key, **values):
        try:
            if self.closed or getattr(self.parent, '_closing', False):
                return False
            self.status.ChangeValue(MESSAGES.text(key, **values))
            self.status.SetFocus()
            return True
        except RuntimeError:
            return False  # A destroyed native parent cannot receive a notice.

    def review(self, event=None):
        try:
            self.current()
            wx = self.wx
            chooser = wx.FileDialog(self.dialog, MESSAGES.text('locale.review_title'),
                wildcard=MESSAGES.text('locale.file_filter') + ' (*.json)|*.json',
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return False
                path = Path(chooser.GetPath())
            finally:
                try:
                    chooser.Destroy()
                except RuntimeError:
                    pass
            self.current()
            candidate = read_pack(path)
            self.current()
            return self.message('locale.reviewed', locale=candidate.locale,
                                messages=len(candidate.messages), sha256=candidate.sha256)
        except (ValueError, OSError, RuntimeError) as exc:
            self.message('locale.review_failed', error=str(exc))
            return False

    def save(self, event=None):
        try:
            self.current()
            if self.selection.GetSelection() != 0:
                raise ValueError('Choose the available English interface.')
            self.store.save(english_pack(), cancelled=self.current)
            self.saved = True
            self.current()
            self.manager._load_locale()
            return self.message('locale.saved')
        except (ValueError, OSError, RuntimeError) as exc:
            committed = getattr(exc, 'interface_preference_committed', False)
            if committed:
                self.saved = True
            self.message('locale.committed' if committed else 'locale.save_failed', error=str(exc))
            return False

    def show(self):
        try:
            self.dialog.ShowModal()
            return self.saved
        finally:
            self.closed = True
            try:
                self.dialog.Destroy()
            except RuntimeError:
                pass


def show_interface_language(parent, manager):
    import wx
    focus = wx.Window.FindFocus()
    try:
        return InterfaceLanguageDialog(parent, manager).show()
    except (ValueError, OSError, RuntimeError) as exc:
        if not getattr(parent, '_closing', False):
            try:
                parent.report(MESSAGES.text('locale.save_failed', error=str(exc)))
            except RuntimeError:
                pass
        return False
    finally:
        if focus:
            try:
                focus.SetFocus()
            except RuntimeError:
                pass

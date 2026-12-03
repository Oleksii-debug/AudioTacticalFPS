"""Accessible read-only view of the existing installed component notices."""
import wx

from ..component_notices import read_notices
from .command_registry import CommandSpec
from .keyboard_settings import register_menu_command
from .studio_dialog_language import dialog_translator


_UK = {
    'About and component licenses': 'Про програму та ліцензії компонентів',
    'Resonance {version}': 'Резонанс {version}',
    'Source commit: {commit}': 'Ревізія коду: {commit}',
    'Bundled component notices and inventory': 'Повідомлення та перелік компонентів комплекту',
    'Selected component notice': 'Вибране повідомлення компонента',
    'Select a document to read its original supplied text.': 'Виберіть документ, щоб прочитати наданий оригінальний текст.',
    'Bundled component notices are available in the Windows installation.': 'Повідомлення компонентів комплекту доступні у встановленій версії для Windows.',
    'Close': 'Закрити',
    'Read bundled component notices': 'Читання повідомлень компонентів комплекту',
    'The bundled component notices could not be read. Check this installation before retrying.': 'Не вдалося прочитати повідомлення компонентів комплекту. Перевірте встановлену програму й повторіть спробу.',
}


class AboutDialog(wx.Dialog):
    def __init__(self, parent, catalog):
        t = dialog_translator(parent, _UK)
        super().__init__(parent, title=t('About and component licenses'), size=(850, 650),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.SetName(t('About and component licenses'))
        self.catalog = catalog
        layout = wx.BoxSizer(wx.VERTICAL)
        title = t('Resonance {version}', version=catalog.version)
        if catalog.source_commit is not None:
            title += '\n' + t('Source commit: {commit}', commit=catalog.source_commit)
        layout.Add(wx.StaticText(self, label=title), 0, wx.ALL, 8)
        self.documents = wx.ListBox(self, choices=[row.path for row in catalog.documents])
        self.documents.SetName(t('Bundled component notices and inventory'))
        layout.Add(self.documents, 1, wx.EXPAND | wx.ALL, 8)
        self.text = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
        self.text.SetName(t('Selected component notice'))
        layout.Add(self.text, 3, wx.EXPAND | wx.ALL, 8)
        hint = ('Select a document to read its original supplied text.' if catalog.documents
                else 'Bundled component notices are available in the Windows installation.')
        layout.Add(wx.StaticText(self, label=t(hint)), 0, wx.ALL, 8)
        close = wx.Button(self, wx.ID_CANCEL, label=t('Close'))
        close.SetName(t('Close'))
        layout.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.SetSizer(layout)
        self.documents.Bind(wx.EVT_LISTBOX, self.select_document)
        if catalog.documents:
            self.documents.SetSelection(0)
            self.select_document()
            self.documents.SetFocus()
        else:
            self.documents.Disable()
            self.text.SetValue(t(hint))
            self.text.SetFocus()

    def select_document(self, event=None):
        index = self.documents.GetSelection()
        if 0 <= index < len(self.catalog.documents):
            self.text.SetValue(self.catalog.documents[index].text)
            self.text.SetInsertionPoint(0)


def show_about(frame):
    t = dialog_translator(frame, _UK)
    library = frame.library
    previous = wx.Window.FindFocus()

    def display(catalog):
        if getattr(frame, '_closing', False) or frame.library is not library:
            return
        try:
            with AboutDialog(frame, catalog) as dialog:
                dialog.ShowModal()
        finally:
            if previous is not None:
                try:
                    if previous.IsShown() and previous.IsEnabled():
                        previous.SetFocus()
                except RuntimeError:
                    pass

    frame.run_job(t('Read bundled component notices'),
        lambda: read_notices(cancelled=frame.cancel_event.is_set), done=display,
        failed=lambda error: frame.report(t('The bundled component notices could not be read. Check this installation before retrying.')))


def install_about_actions(frame):
    if getattr(frame, '_about_actions_installed', False):
        return
    bar = frame.GetMenuBar()
    help_index = next((index for index in range(bar.GetMenuCount())
                       if bar.GetMenuLabel(index).replace('&', '').casefold() == 'help'), None)
    if help_index is None:
        raise ValueError('The host Help menu is unavailable.')
    item = bar.GetMenu(help_index).Append(wx.ID_ANY, 'About and component licenses')
    frame.Bind(wx.EVT_MENU, lambda event: show_about(frame), item)
    register_menu_command(frame, CommandSpec('help.component_notices',
                          'About and component licenses', 'main', ''), item)
    frame._about_actions_installed = True

"""Native metadata entry for the existing Studio's synchronized book exporters."""
from .studio_dialog_language import dialog_translator, accessible_caption

_UK = {
    'Synchronized audiobook metadata': 'Метадані синхронізованої аудіокнижки',
    'Publication language code': 'Код мови видання',
    'Creator name (optional)': 'Ім’я автора (необов’язково)',
    'Publisher (required for DAISY)': 'Видавець (обов’язково для DAISY)',
    'Speech is synchronized at measured line boundaries, without word alignment. Audio between lines remains explicitly untranscribed. The exact source and provenance are retained. Choose a new output filename; existing books are never overwritten.': 'Мовлення синхронізується за виміряними межами реплік, без прив’язки окремих слів. Звук між репліками явно позначено як нетранскрибований. Точне джерело та походження зберігаються. Виберіть нову назву вихідного файла; наявні книжки не перезаписуються.',
    'Audiobook export scope and validation status': 'Обсяг експорту аудіокнижки та стан перевірки',
    '&OK': 'Підтвердити (&O)',
    '&Cancel': 'Скасувати (&C)',
    'Choose a language tag such as en, uk or und (undetermined).': 'Виберіть код мови, наприклад en, uk або und (невизначена).',
    'DAISY 2.02 requires a two/three-letter language, optionally followed by a country code.': 'DAISY 2.02 потребує дво- або трилітерного коду мови, за бажанням із кодом країни.',
    'Creator cannot be represented faithfully in XML.': 'Ім’я автора неможливо точно представити в XML.',
    'Enter a publisher for DAISY 2.02.': 'Вкажіть видавця для DAISY 2.02.',
    'Publisher cannot be represented faithfully in XML.': 'Назву видавця неможливо точно представити в XML.',
}

def show_publication_options(parent, book_format, *, language='und', on_ready=None):
    import wx
    from ..audio.publishing import language_tag, _text
    if book_format not in ('epub', 'daisy-2.02'):
        raise ValueError('Choose EPUB or DAISY publication.')
    tr = dialog_translator(parent, _UK)
    dialog = wx.Dialog(parent, title=tr('Synchronized audiobook metadata'),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER, size=(700, 460))
    settled = False
    reviewing = False

    def live_modal():
        # On MSW EndModal hides immediately, but IsModal can stay true
        # until ShowModal unwinds. A hidden form must not settle again.
        return not settled and dialog.IsModal() and dialog.IsShown()

    try:
        dialog.SetName(tr('Synchronized audiobook metadata'))
        layout, fields, result = wx.BoxSizer(wx.VERTICAL), {}, []
        for name, label, value in (
                ('language', 'Publication language code', language or 'und'),
                ('creator', 'Creator name (optional)', ''),
                ('publisher', 'Publisher (required for DAISY)', '')):
            if name == 'publisher' and book_format != 'daisy-2.02':
                continue
            label = tr(label)
            layout.Add(wx.StaticText(dialog, label=label), 0, wx.ALL, 5)
            control = wx.TextCtrl(dialog, value=value)
            control.SetName(label)
            fields[name] = control
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 5)
        layout.Add(wx.StaticText(dialog, label=tr('Audiobook export scope and validation status')), 0, wx.ALL, 5)
        status = wx.TextCtrl(dialog, value=tr(
            'Speech is synchronized at measured line boundaries, without word alignment. '
            'Audio between lines remains explicitly untranscribed. The exact source and provenance '
            'are retained. Choose a new output filename; existing books are never overwritten.'),
            style=wx.TE_MULTILINE | wx.TE_READONLY)
        status.SetName(tr('Audiobook export scope and validation status'))
        layout.Add(status, 1, wx.EXPAND | wx.ALL, 6)
        buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        for identifier, caption in ((wx.ID_OK, '&OK'), (wx.ID_CANCEL, '&Cancel')):
            button = dialog.FindWindow(identifier)
            if button is not None:
                label = tr(caption)
                button.SetLabel(label)
                button.SetName(accessible_caption(label))
        dialog.SetEscapeId(wx.ID_CANCEL)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 7)
        dialog.SetSizer(layout)

        def confirm(event):
            nonlocal settled, reviewing
            if reviewing or not live_modal():
                return
            reviewing = True
            try:
                try:
                    language_value = fields['language'].GetValue()
                    if not live_modal():
                        return
                    value = {'language': language_tag(language_value.strip())}
                    creator = fields['creator'].GetValue()
                    if not live_modal():
                        return
                    value['creator'] = _text(creator, 'Creator', maximum=512, empty=True)
                    if book_format == 'daisy-2.02':
                        from ..audio.daisy import language_tag as daisy_language
                        daisy_language(value['language'])
                        publisher = fields['publisher'].GetValue()
                        if not live_modal():
                            return
                        if not publisher.strip():
                            raise ValueError('Enter a publisher for DAISY 2.02.')
                        value['publisher'] = _text(publisher, 'Publisher', maximum=512)
                except ValueError as exc:
                    if not live_modal():
                        return
                    status.ChangeValue(tr(str(exc)))
                    if live_modal():
                        status.SetFocus()
                    return
                if not live_modal():
                    return
                settled = True
                result.append(value)
                dialog.EndModal(wx.ID_OK)
            finally:
                reviewing = False

        dialog.Bind(wx.EVT_BUTTON, confirm, id=wx.ID_OK)
        fields['language'].SetFocus()
        if on_ready is not None:
            def notify_ready():
                if live_modal():
                    on_ready(dialog, fields, status)
            wx.CallAfter(notify_ready)
        accepted = result[0] if dialog.ShowModal() == wx.ID_OK and result else None
    except BaseException as primary:
        settled = True
        try:
            dialog.Destroy()
        except BaseException:
            primary.add_note('Publication dialog cleanup also failed.')
        raise
    else:
        settled = True
        dialog.Destroy()
        return accepted

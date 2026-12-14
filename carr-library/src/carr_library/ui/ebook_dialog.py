"""Native, text-only EPUB chapter and contents reader.

The modal owns no source files, notes, clipboard approval or saved evidence.
Its callbacks must freshly authorize the captured library, topic and revision.
"""
from .ebook_model import EbookSession, NOTICE, native_position
from .ebook_locale import ebook_translator
from .studio_dialog_language import accessible_caption


def show_ebook(parent, load_contents, load_chapter, *, still_current=lambda: True,
               initial_ordinal=1, run_job=None, cancel_event=None):
    """Read extracted chapters; the caller restores its own focus on return."""
    import wx

    if run_job is not None and cancel_event is None:
        raise ValueError('Background chapter loading requires the existing cancellation event.')
    t = ebook_translator(parent)
    session = EbookSession(load_contents, load_chapter, still_current)
    dialog = wx.Dialog(parent, title=t('Electronic book — extracted text'), size=(900, 760),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    alive = True
    available = False
    pending = None
    try:
        layout = wx.BoxSizer(wx.VERTICAL)

        def labelled(label, factory, *, proportion=0, height=None, **kwargs):
            # Native mnemonic association follows child creation order.
            label = t(label)
            layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
            control = factory(dialog, **kwargs)
            control.SetName(accessible_caption(label))
            if height is not None:
                control.SetMinSize((-1, height))
            layout.Add(control, proportion, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
            return control

        readonly = wx.TE_READONLY | wx.TE_MULTILINE
        report = labelled('EPUB extraction report', wx.TextCtrl, style=readonly, height=90)
        chapters = labelled('&Chapter (unpaginated)', wx.Choice)
        contents = labelled('Book c&ontents (levels and chapter destinations)', wx.Choice)
        navigation = wx.BoxSizer(wx.HORIZONTAL)
        previous = wx.Button(dialog, label=t('&Previous chapter'))
        following = wx.Button(dialog, label=t('&Next chapter'))
        for button in (previous, following):
            button.SetName(accessible_caption(button.GetLabel()))
            navigation.Add(button, 0, wx.ALL, 6)
        layout.Add(navigation, 0, wx.EXPAND)
        query = labelled('&Find in this chapter (literal text, ignores case)',
                         wx.TextCtrl, style=wx.TE_PROCESS_ENTER)
        find_buttons = wx.BoxSizer(wx.HORIZONTAL)
        find_start = wx.Button(dialog, label=t('Find from &start'))
        find_next = wx.Button(dialog, label=t('Find ne&xt (F3)'))
        find_previous = wx.Button(dialog, label=t('Find pre&vious (Shift+F3)'))
        for button in (find_start, find_next, find_previous):
            button.SetName(accessible_caption(button.GetLabel()))
            find_buttons.Add(button, 0, wx.ALL, 6)
        layout.Add(find_buttons, 0, wx.EXPAND)
        status = labelled('Chapter and navigation status', wx.TextCtrl, style=readonly, height=90)
        reader = labelled(NOTICE, wx.TextCtrl, style=readonly | wx.TE_DONTWRAP, proportion=1)
        cancel = wx.Button(dialog, label=t('C&ancel loading'))
        cancel.SetName(accessible_caption(t('C&ancel loading')))
        cancel.Enable(False)
        layout.Add(cancel, 0, wx.ALL, 6)
        close = wx.Button(dialog, wx.ID_CANCEL, t('C&lose'))
        close.SetName(accessible_caption(close.GetLabel()))
        layout.Add(close, 0, wx.ALL | wx.ALIGN_RIGHT, 6)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)

        def say(message, *, focus=True):
            if not alive:
                return
            status.ChangeValue(message)
            status.SetInsertionPoint(0)
            if focus:
                status.SetFocus()

        def unavailable(error):
            nonlocal available
            if not alive:
                return
            available = False
            cancel.Enable(False)
            session.raw_text = None
            reader.ChangeValue('')
            report.ChangeValue('')
            chapters.Clear()
            contents.Clear()
            for control in (chapters, contents, previous, following, query, find_start, find_next, find_previous):
                control.Enable(False)
            say(t('Electronic-book text unavailable. {error}\nClose this reader and open the selected EPUB again.',
                  error=t(str(error))))

        def guard():
            if not alive or not available or pending is not None:
                return False
            session.check_current()
            return True

        def position(offset, end=None):
            session.check_current()
            start_position = native_position(reader, session.raw_text, offset)
            end_position = start_position if end is None else native_position(reader, session.raw_text, end)
            session.check_current()
            reader.SetSelection(start_position, end_position)
            reader.ShowPosition(start_position)

        def display(data, ordinal, *, offset=0, entry_label=None):
            try:
                if not guard():
                    return
                session.accept_chapter(data, ordinal, offset=offset)
                information = session.chapter_status(t)
                session.check_current()
                # ChangeValue does not emit text-edit events or touch a note.
                reader.ChangeValue(session.raw_text)
                if reader.GetValue() != session.raw_text:
                    raise ValueError('The native text control could not display the complete extracted '
                                     'chapter without changing it. Its text has been cleared.')
                chapters.Enable(True)
                contents.Enable(bool(session.toc))
                chapters.SetSelection(ordinal - 1)
                if entry_label is None:
                    contents.SetSelection(wx.NOT_FOUND)
                previous.Enable(ordinal > 1)
                following.Enable(ordinal < len(session.chapters))
                for control in (query, find_start, find_next, find_previous):
                    control.Enable(bool(session.raw_text))
                positioned = True
                try:
                    position(offset)
                except ValueError as exc:
                    # The complete chapter stays readable even if a native
                    # control cannot map a navigation offset exactly.
                    reader.SetInsertionPoint(0)
                    information += '\n' + t('Destination positioning unavailable: {error}', error=t(str(exc)))
                    positioned = False
                    session.check_current()
                if entry_label is not None:
                    information += '\n' + t('Contents destination: {label}. ', label=entry_label)
                    information += t('Tab to read at this destination.' if positioned else
                                     'The complete chapter is available from its beginning.')
                say(information)
            except Exception as exc:
                unavailable(exc)

        def request_cancel(event=None):
            if not alive or pending is None:
                return
            cancel_event.set()
            cancel.Enable(False)
            say(t('Cancellation requested. Wait for chapter loading to stop.'))

        def close_requested(event):
            if not alive:
                return
            if pending is None:
                event.Skip()
                return
            request_cancel()
            # Keep the modal alive until its callback settles; the host
            # restores focus only after the existing job controls are released.
            if hasattr(event, 'CanVeto'):
                if event.CanVeto():
                    event.Veto()
                else:
                    event.Skip()

        def render(ordinal, *, offset=0, entry_label=None):
            nonlocal pending
            try:
                if not guard():
                    return
                session.validate_visit(ordinal, offset=offset)
                if run_job is None:
                    display(load_chapter(ordinal), ordinal, offset=offset, entry_label=entry_label)
                    return
                ticket = object()
                pending = ticket
                for control in (chapters, contents, previous, following, query, find_start, find_next, find_previous):
                    control.Enable(False)
                reader.ChangeValue('')
                cancel.Enable(True)
                say(t('Loading chapter {ordinal}…', ordinal=ordinal))

                def work():
                    if not alive or pending is not ticket or cancel_event.is_set():
                        raise InterruptedError('Chapter loading was cancelled.')
                    return load_chapter(ordinal)

                def settle(data=None, error=None):
                    nonlocal pending
                    if not alive or pending is not ticket:
                        return
                    pending = None
                    cancel.Enable(False)
                    if cancel_event.is_set() or isinstance(error, InterruptedError):
                        unavailable('Chapter loading was cancelled.')
                    elif error is not None:
                        unavailable(error)
                    else:
                        display(data, ordinal, offset=offset, entry_label=entry_label)

                try:
                    future = run_job(t('Loading electronic-book chapter'), work,
                                     lambda value: settle(value), lambda error: settle(error=error))
                    if future is None and pending is ticket:
                        settle(error=ValueError('The chapter loading operation could not start.'))
                except Exception as exc:
                    settle(error=exc)
            except Exception as exc:
                pending = None
                unavailable(exc)

        def choose_chapter(event):
            try:
                if guard():
                    index = chapters.GetSelection()
                    render(index + 1 if type(index) is int and index >= 0 else None)
            except Exception as exc:
                unavailable(exc)

        def choose_contents(event):
            try:
                if not guard():
                    return
                entry = session.entry(contents.GetSelection())
                if entry.heading_only:
                    say(session.chapter_status(t) + '\n' + t('Contents section heading: {title}. '
                        'This heading has no destination; choose a linked entry below it.', title=entry.title))
                    return
                render(entry.ordinal, offset=entry.offset, entry_label=entry.title)
            except Exception as exc:
                unavailable(exc)

        def find(*, again=False, backwards=False):
            try:
                if not guard():
                    return
                value = query.GetValue()
                if not value:
                    say(session.chapter_status(t) + '\n' + t('Enter text to find in this chapter.'), focus=False)
                    query.SetFocus()
                    return
                match = session.find(value, next_match=again, previous_match=backwards)
                if match is None:
                    say(session.chapter_status(t) + '\n' + t('Text not found in this chapter. '
                        'Find searches literal text and ignores case.'))
                    return
                information = (session.chapter_status(t) + '\n' +
                    t('Found at extracted character {position}. '
                      'This is a text position, not a printed-page reference.', position=match.start + 1))
                if match.wrapped:
                    information += '\n' + t('Search wrapped to the end of this chapter.' if backwards else
                                            'Search wrapped to the beginning of this chapter.')
                try:
                    position(match.start, match.end)
                except ValueError as exc:
                    session.check_current()
                    say(information + '\n' + t('Selection positioning unavailable: {error}', error=t(str(exc))))
                    return
                say(information, focus=False)
                reader.SetFocus()
            except Exception as exc:
                unavailable(exc)

        def keyboard(event):
            if not alive:
                return
            key = event.GetKeyCode()
            if key == wx.WXK_F3:
                if event.ShiftDown():
                    find(backwards=True)
                else:
                    find(again=True)
            elif event.ControlDown() and key in (ord('F'), ord('f')):
                try:
                    if guard():
                        query.SetFocus()
                        query.SelectAll()
                except Exception as exc:
                    unavailable(exc)
            else:
                event.Skip()

        chapters.Bind(wx.EVT_CHOICE, choose_chapter)
        contents.Bind(wx.EVT_CHOICE, choose_contents)
        previous.Bind(wx.EVT_BUTTON, lambda event: render(session.ordinal - 1))
        following.Bind(wx.EVT_BUTTON, lambda event: render(session.ordinal + 1))
        find_start.Bind(wx.EVT_BUTTON, lambda event: find())
        find_next.Bind(wx.EVT_BUTTON, lambda event: find(again=True))
        find_previous.Bind(wx.EVT_BUTTON, lambda event: find(backwards=True))
        query.Bind(wx.EVT_TEXT_ENTER, lambda event: find())
        dialog.Bind(wx.EVT_CHAR_HOOK, keyboard)
        cancel.Bind(wx.EVT_BUTTON, request_cancel)
        if run_job is not None:
            close.Bind(wx.EVT_BUTTON, close_requested)
            dialog.Bind(wx.EVT_CLOSE, close_requested)
        try:
            session.open()
            extraction_report = session.report(t)
            session.check_current()
            report.ChangeValue(extraction_report)
            chapters.SetItems([chapter.label_for(t) for chapter in session.chapters])
            contents.SetItems([entry.label_for(t) for entry in session.toc])
            contents.Enable(bool(session.toc))
            available = True
            render(initial_ordinal)
        except Exception as exc:
            unavailable(exc)
        dialog.ShowModal()
    finally:
        alive = False
        was_pending = pending is not None
        pending = None
        try:
            if was_pending:
                cancel_event.set()
        finally:
            dialog.Destroy()

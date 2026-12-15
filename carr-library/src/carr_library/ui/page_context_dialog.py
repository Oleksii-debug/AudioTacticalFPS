"""Native More dialog adapter for the verified CARR-08 Context contract.

Host supplies a fresh authorized Context for the selected hit on each visit.
No text extraction, source resolution, citation formatting or clipboard logic here.
"""


from .studio_dialog_language import accessible_caption, dialog_translator


_TRANSLATIONS = {
    'Original source context': 'Контекст першоджерела',
    'Page information': 'Відомості про сторінку',
    'Original page text': 'Оригінальний текст сторінки',
    '&Previous page': 'Попередня сторінка (&P)',
    '&Next page': 'Наступна сторінка (&N)',
    '&Back': 'Назад (&B)',
    'Context unavailable or changed. Return to search and try again.':
        'Контекст недоступний або змінений. Поверніться до пошуку та повторіть спробу.',
    'Context page {number} of {count}': 'Сторінка контексту {number} з {count}',
    'Verifying original page…': 'Перевірка оригінальної сторінки…',
    'Verifying original page': 'Перевірка оригінальної сторінки',
    'Page verification did not start. Return to search and try again.':
        'Перевірка сторінки не розпочалася. Поверніться до пошуку та повторіть спробу.',
}
_UNLOADED = object()


class PageSession:
    def __init__(self, selection, current_selection, load_context):
        self.selection = selection
        self.current_selection = current_selection
        self.load_context = load_context
        self.position = 0
        self.anchors = None

    def visit(self, position):
        if self.current_selection() != self.selection:
            raise ValueError('Selection changed')
        workspace, ref, revision = self.selection
        context = self.load_context(workspace, ref, revision)
        return self.accept(context, position)

    def accept(self, context, position):
        """Validate a freshly loaded context on the UI thread before displaying it."""
        from ..reader.context import Context

        workspace, _, revision = self.selection
        if self.current_selection() != self.selection or not isinstance(context, Context):
            raise ValueError('Context unavailable or selection changed')
        anchors = tuple(p.anchor for p in context.pages)
        if not anchors or any(a.identity.workspace != workspace or a.identity.revision != revision
                              for a in anchors):
            raise ValueError('Context identity mismatch')
        if self.anchors is not None and anchors != self.anchors:
            raise ValueError('Context anchors changed')
        page = context.page(position)
        self.anchors = anchors
        self.position = position
        return page, len(anchors)


def show_page_context(parent, selection, current_selection, load_context, *,
                      initial_context=None, run_job=None):
    """Return after modal dismissal; host restores focus only if selection is unchanged."""
    import wx

    tr = dialog_translator(parent, _TRANSLATIONS)
    session = PageSession(selection, current_selection, load_context)
    dialog = wx.Dialog(parent, title=tr('Original source context'), size=(760, 550))
    alive = True
    preparing = True
    pending = None

    def active():
        if not alive:
            return False
        # Initial population (including a synchronous worker callback) is
        # intentionally allowed before ShowModal. Once entry starts, a hidden
        # MSW modal may still report IsModal until its nested loop unwinds.
        if preparing:
            return True
        try:
            return dialog.IsModal() and dialog.IsShown()
        except RuntimeError:
            return False

    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(dialog, label=tr('Page information'))
        layout.Add(label, 0, wx.ALL, 4)
        status = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        status.SetName(tr('Page information'))
        layout.Add(status, 0, wx.EXPAND | wx.ALL, 4)
        layout.Add(wx.StaticText(dialog, label=tr('Original page text')), 0, wx.ALL, 4)
        reader = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        reader.SetName(tr('Original page text'))
        layout.Add(reader, 1, wx.EXPAND | wx.ALL, 4)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        previous = wx.Button(dialog, label=tr('&Previous page'))
        following = wx.Button(dialog, label=tr('&Next page'))
        back = wx.Button(dialog, wx.ID_CANCEL, tr('&Back'))
        for button, label in ((previous, '&Previous page'), (following, '&Next page'),
                              (back, '&Back')):
            button.SetName(accessible_caption(tr(label)))
            buttons.Add(button, 0, wx.ALL, 4)
        layout.Add(buttons, 0, wx.EXPAND)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)

        def present(*steps):
            # Native presentation can reenter the modal loop. If one control
            # hides or destroys the dialog, no later control owns that update.
            for step in steps:
                if not active():
                    return False
                step()
            return active()

        def unavailable(message='Context unavailable or changed. Return to search and try again.'):
            present(lambda: reader.ChangeValue(''),
                    lambda: status.ChangeValue(tr(message)),
                    lambda: previous.Enable(False),
                    lambda: following.Enable(False),
                    lambda: status.SetInsertionPoint(0), status.SetFocus)

        def display(position, context=_UNLOADED):
            if not active():
                return
            try:
                page, count = (session.visit(position) if context is _UNLOADED
                               else session.accept(context, position))
            except Exception:
                unavailable()
                return
            # Move to the page information so keyboard users can read the new citation,
            # then Tab to original text. No native announcement is assumed.
            present(lambda: status.ChangeValue(tr('Context page {number} of {count}',
                    number=position + 1, count=count) + '\n' + page.citation),
                    lambda: reader.ChangeValue(page.raw_text),
                    lambda: reader.SetInsertionPoint(0),
                    lambda: previous.Enable(position > 0),
                    lambda: following.Enable(position + 1 < count),
                    lambda: status.SetInsertionPoint(0), status.SetFocus)

        def render(position):
            nonlocal pending
            if not active() or pending is not None:
                return
            if run_job is None:
                display(position)
                return
            try:
                if current_selection() != selection:
                    unavailable()
                    return
            except Exception:
                unavailable()
                return
            if not active():
                return
            ticket = object()
            pending = ticket
            if not present(lambda: previous.Enable(False),
                           lambda: following.Enable(False),
                           lambda: reader.ChangeValue(''),
                           lambda: status.ChangeValue(tr('Verifying original page…')),
                           lambda: status.SetInsertionPoint(0), status.SetFocus):
                return

            def settle():
                nonlocal pending
                if not active() or pending is not ticket:
                    return False
                pending = None
                return True

            def completed(context):
                if settle():
                    display(position, context)

            def failed(error):
                if settle():
                    unavailable()

            try:
                accepted = run_job(tr('Verifying original page'),
                                   lambda: load_context(*selection), completed, failed)
            except Exception as exc:
                failed(exc)
                return
            # DesktopFrame.run_job returns a Future, or None when it refuses
            # dispatch (or reports a synchronous failure). Do not leave an
            # orphaned progress state, or overwrite an already settled result.
            if accepted is None and settle():
                unavailable('Page verification did not start. Return to search and try again.')

        def navigate(button, offset):
            # Native events already in the queue can arrive after a control
            # was disabled, or after EndModal hid the dialog.
            if preparing or not active():
                return
            try:
                enabled = button.IsEnabled()
            except RuntimeError:
                return
            if enabled and active():
                render(session.position + offset)

        previous.Bind(wx.EVT_BUTTON, lambda event: navigate(previous, -1))
        following.Bind(wx.EVT_BUTTON, lambda event: navigate(following, 1))
        if initial_context is None:
            render(0)
        else:
            display(0, initial_context)
        preparing = False
        dialog.ShowModal()
    finally:
        alive = False
        dialog.Destroy()

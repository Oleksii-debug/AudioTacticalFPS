"""Native keyboard-first CSL workbench within the academic library window."""
from concurrent.futures import ThreadPoolExecutor
import threading

from ..research.export_file import capture_export_destination
from .citation_labels import UK
from .studio_dialog_language import accessible_caption, dialog_translator

from ..citations.bibliography_workbench import (
    BibliographyWorkbench, EXPORT_FORMATS, LOCALES, METADATA_NOTICE, NAME_MODES,
    load_style_file,
)


def create_citation_styles_dialog(parent, controller, *, selected_identity=None, executor=None):
    import wx
    from ..citations.csl import ATTRIBUTION, available_styles
    t = dialog_translator(parent, UK)

    class CitationStylesDialog(wx.Dialog):
        def __init__(self):
            super().__init__(parent, title=t('Citation styles and bibliography'), size=(860, 800),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self.pending = None
            self.alive = True
            self.cancelled = threading.Event()
            self._options_generation = 0
            self.owns_executor = executor is None
            self.executor = None
            self._disposed = False
            try:
                self.executor = executor if executor is not None else ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix='csl-preview')
                self._build()
            except BaseException:
                # The caller cannot destroy a dialog whose constructor failed.
                try:
                    self._dispose()
                except Exception:
                    pass
                try:
                    self.Destroy()
                except Exception:
                    pass
                raise

        def _build(self):
            self.SetName(t('Citation styles and bibliography'))
            self.workbench = BibliographyWorkbench(controller)
            self.selected_identity = selected_identity
            self.styles = available_styles()
            self.custom_style = None
            self.preview = None
            layout = wx.BoxSizer(wx.VERTICAL)
            explanation = wx.StaticText(self, label=t(METADATA_NOTICE))
            explanation.Wrap(790)
            layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
            grid = wx.FlexGridSizer(rows=0, cols=2, vgap=6, hgap=8)
            grid.AddGrowableCol(1)
            # Native MSW controls use the immediately preceding static sibling
            # as their accessible label. Keep creation order equal to tab order.
            def choice(label, choices, selection=0):
                caption = t(label)
                grid.Add(wx.StaticText(self, label=caption), 0, wx.ALIGN_CENTER_VERTICAL)
                control = wx.Choice(self, choices=choices)
                control.SetName(caption)
                control.SetSelection(selection)
                grid.Add(control, 1, wx.EXPAND)
                control.Bind(wx.EVT_CHOICE, self.on_options_changed)
                return control

            self.style_choice = choice('Citation style', [item.title for item in self.styles])
            scopes = [t('All active references in this library')]
            if selected_identity is not None:
                scopes.append(t('Selected reference only'))
            self.scope_choice = choice('References to format; independent of list filters',
                                       scopes, 1 if selected_identity is not None else 0)
            self.names_choice = choice('Author-name convention; organisations can be enclosed in braces',
                                       [t(label) for _, label in NAME_MODES])
            self.locale_choice = choice('Citation language', [t(label) for _, label in LOCALES])
            layout.Add(grid, 0, wx.EXPAND | wx.ALL, 8)
            self.custom_style_button = wx.Button(self, label=t('Load custom &style file...'))
            self.custom_style_button.SetName(accessible_caption(t('Load custom &style file...')))
            self.custom_style_button.Bind(wx.EVT_BUTTON, self.on_load_style)
            layout.Add(self.custom_style_button, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.generate = wx.Button(self, label=t('&Preview formatting'))
            self.generate.SetName(accessible_caption(t('&Preview formatting')))
            self.generate.Bind(wx.EVT_BUTTON, self.on_preview)
            layout.Add(self.generate, 0, wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=t('Formatted bibliography and citation examples')),
                       0, wx.LEFT | wx.RIGHT, 8)
            self.output = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.output.SetName(t('Formatted bibliography and citation examples'))
            layout.Add(self.output, 1, wx.EXPAND | wx.ALL, 8)
            actions = wx.BoxSizer(wx.HORIZONTAL)
            self.copy_bibliography = wx.Button(self, label=t('Copy &bibliography'))
            self.copy_bibliography.SetName(accessible_caption(t('Copy &bibliography')))
            self.copy_citations = wx.Button(self, label=t('Copy citation e&xamples'))
            self.copy_citations.SetName(accessible_caption(t('Copy citation e&xamples')))
            self.export_button = wx.Button(self, label=t('&Export bibliography'))
            self.export_button.SetName(accessible_caption(t('&Export bibliography')))
            self.word_button = wx.Button(self, label=t('Already-open &Word...'))
            self.word_button.SetName(t('Review citations in already-open Word'))
            self.word_button.Bind(wx.EVT_BUTTON, self.on_word)
            self.copy_bibliography.Bind(wx.EVT_BUTTON, lambda event: self.on_copy('bibliography'))
            self.copy_citations.Bind(wx.EVT_BUTTON, lambda event: self.on_copy('citations'))
            self.export_button.Bind(wx.EVT_BUTTON, self.on_export)
            for button in (self.copy_bibliography, self.copy_citations, self.export_button, self.word_button):
                button.Enable(False)
                actions.Add(button, 0, wx.ALL, 4)
            layout.Add(actions, 0, wx.ALL, 4)
            self.regenerate_button = wx.Button(self, label=t('Regenerate saved citation document...'))
            self.regenerate_button.SetName(t('Regenerate saved citation document...'))
            self.regenerate_button.Bind(wx.EVT_BUTTON, self.on_regenerate)
            layout.Add(self.regenerate_button, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            layout.Add(wx.StaticText(self, label=t('Citation formatting status')),
                       0, wx.LEFT | wx.RIGHT, 8)
            self.status = wx.TextCtrl(self, value=t('Choose a style and preview the selected references.'),
                                      style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName(t('Citation formatting status'))
            self.status.SetMinSize((-1, 55))
            layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
            attribution = wx.StaticText(self, label=ATTRIBUTION)
            attribution.SetName(t('Citation processor attribution'))
            attribution.Wrap(790)
            layout.Add(attribution, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.close_button = wx.Button(self, wx.ID_CANCEL, t('&Close'))
            self.close_button.SetName(accessible_caption(t('&Close')))
            self.close_button.Bind(wx.EVT_BUTTON, self.on_close)
            layout.Add(self.close_button, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
            self.SetSizer(layout)
            self.SetMinSize((720, 650))
            self.SetEscapeId(wx.ID_CANCEL)
            self.Bind(wx.EVT_CLOSE, self.on_close)
            self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
            self.options = (self.style_choice, self.scope_choice, self.names_choice,
                            self.locale_choice, self.custom_style_button)
            self.style_choice.SetFocus()

        def report(self, message, *, focus=True):
            self.status.SetValue(t(message))
            self.status.SetInsertionPoint(0)
            if focus:
                self.status.SetFocus()

        def controls(self, *, pending):
            for control in (*self.options, self.generate, self.regenerate_button):
                control.Enable(not pending)
            for control in (self.copy_bibliography, self.copy_citations, self.export_button, self.word_button):
                control.Enable(not pending and self.preview is not None)

        def on_options_changed(self, event=None):
            if not self.alive:
                return
            self._options_generation += 1
            self.cancelled.set()
            if self.pending is not None:
                self.pending.cancel()
                self.pending = None
            self.preview = None
            self.output.SetValue('')
            self.controls(pending=False)
            self.report('Options changed. Preview again before copying or exporting.', focus=False)

        def on_load_style(self, event=None):
            if not self.alive or self.pending is not None:
                return
            try:
                chooser = wx.FileDialog(self, t('Open a custom CSL style'),
                    wildcard=t('Citation Style Language (*.csl)|*.csl'),
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                try:
                    if chooser.ShowModal() != wx.ID_OK:
                        return
                    if not self.alive or self.pending is not None:
                        return
                    custom = load_style_file(chooser.GetPath())
                finally:
                    chooser.Destroy()
                if not self.alive or self.pending is not None:
                    return
                label = t('Custom: {title}', title=custom.info.title)
                if self.custom_style is None:
                    self.style_choice.Append(label)
                else:
                    self.style_choice.SetString(len(self.styles), label)
                self.custom_style = custom
                self.style_choice.SetSelection(len(self.styles))
                self.on_options_changed()
                self.report('Custom style loaded locally. Preview to review its formatting.', focus=False)
                self.style_choice.SetFocus()
            except (ImportError, OSError, ValueError, RuntimeError) as exc:
                self.report(t('Custom style not loaded: {error}', error=t(str(exc))))

        def on_preview(self, event=None):
            if not self.alive or self.pending is not None:
                return
            try:
                style_index = self.style_choice.GetSelection()
                scope_index = self.scope_choice.GetSelection()
                name_index = self.names_choice.GetSelection()
                locale_index = self.locale_choice.GetSelection()
                if style_index == len(self.styles) and self.custom_style is not None:
                    style = self.custom_style
                elif 0 <= style_index < len(self.styles):
                    style = self.styles[style_index].id
                else:
                    raise ValueError('Choose an installed style or explicitly load a custom CSL file.')
                if (scope_index not in (0, 1)
                        or (scope_index == 1 and self.selected_identity is None)
                        or not 0 <= name_index < len(NAME_MODES) or not 0 <= locale_index < len(LOCALES)):
                    raise ValueError('Choose a style, reference scope, name convention and language.')
                self.preview = None
                self.output.SetValue('')
                self.cancelled = threading.Event()
                self.controls(pending=True)
                self.report('Formatting locally. Close cancels delivery of this preview.', focus=False)
                future = self.executor.submit(self.workbench.preview,
                    identity=self.selected_identity if scope_index else None,
                    style=style, locale=LOCALES[locale_index][0],
                    name_mode=NAME_MODES[name_index][0])
                self.pending = future
                future.add_done_callback(lambda completed: wx.CallAfter(self.on_ready, completed))
            except Exception as exc:
                self.pending = None
                self.controls(pending=False)
                self.report(t('Formatting not completed: {error}', error=t(str(exc))))

        def on_ready(self, future):
            if not self.alive or self.cancelled.is_set() or self.pending is not future:
                return
            self.pending = None
            try:
                preview = future.result()
                self.workbench.check(preview)
                self.preview = preview
                self.output.SetValue(preview.explanation)
                self.output.SetInsertionPoint(0)
                self.report(t('Formatted {count} references. '
                            'Read the preview and review notes before using the bibliography.',
                            count=len(preview.result.entries)), focus=False)
                self.output.SetFocus()
            except Exception as exc:
                self.preview = None
                self.report(t('Formatting not completed: {error}', error=t(str(exc))))
            self.controls(pending=False)

        def on_copy(self, part):
            if not self.alive or self.pending is not None:
                return
            try:
                content = self.workbench.copy_text(self.preview, part=part)
                if not wx.TheClipboard.Open():
                    raise ValueError('The clipboard is busy. Try again.')
                try:
                    if not wx.TheClipboard.SetData(wx.TextDataObject(content)):
                        raise ValueError('The formatted text could not be copied.')
                finally:
                    wx.TheClipboard.Close()
                self.report('Bibliography copied.' if part == 'bibliography' else 'Citation examples copied.')
            except Exception as exc:
                self.report(t('Text not copied: {error}', error=t(str(exc))))

        def on_word(self, event=None):
            if not self.alive or self.pending is not None:
                return
            dialog = None
            try:
                selected = self.preview
                self.workbench.check(selected)
                library, workspace = controller.library, controller.workspace
                chain, node, host = [], self, None
                while node is not None and all(node is not item for item in chain):
                    chain.append(node)
                    if getattr(node, 'library', None) is library:
                        host = node
                        break
                    node = node.GetParent()
                if host is None:
                    raise ValueError('Open this workbench from the selected library desktop before using Word.')
                host_scope = host.active
                if not isinstance(host_scope, tuple) or not host_scope or host_scope[0] != workspace:
                    raise ValueError('The active desktop workspace differs from this bibliography.')

                def current():
                    if (not self.alive or self.preview is not selected
                            or controller.library is not library or controller.workspace != workspace
                            or host.library is not library or host.active != host_scope or getattr(host, '_closing', False)
                            or any(getattr(owner, 'alive', True) is False for owner in chain)):
                        raise ValueError('The library or bibliography review changed. Reopen Word review.')

                current()
                from .word_citations_dialog import create_word_citation_dialog
                dialog = create_word_citation_dialog(self, self.workbench, selected,
                    executor=self.executor, guard=current)
                dialog.ShowModal()
                current()
                self.report('Word review closed. Return to Word to inspect the document.')
            except Exception as exc:
                if self.alive:
                    self.report(t('Word review unavailable: {error}', error=t(str(exc))))
            finally:
                if dialog is not None:
                    dialog.Destroy()

        def on_regenerate(self, event=None):
            if not self.alive or self.pending is not None:
                return
            generation = self._options_generation
            style_index, custom = self.style_choice.GetSelection(), self.custom_style
            selected_style = custom if style_index == len(self.styles) else None
            library, workspace = controller.library, controller.workspace
            future = None

            def current():
                return (self.alive and self.pending is None
                        and self._options_generation == generation
                        and self.style_choice.GetSelection() == style_index
                        and self.custom_style is custom
                        and controller.library is library and controller.workspace == workspace)

            try:
                question = wx.MessageDialog(self,
                    t('Create a NEW Word document from its saved citation snapshot?\n'
                    'Visible edits made in Word are kept in the original file and are not imported. '
                    'The original style and processor must still match. This does not verify source quotations.'),
                    t('Regenerate citation document'), style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    if question.ShowModal() != wx.ID_YES:
                        return
                finally:
                    question.Destroy()
                if not current():
                    return
                picker = wx.FileDialog(self, t('Open a saved citation document'),
                    wildcard=t('Word document (*.docx)|*.docx'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                try:
                    if picker.ShowModal() != wx.ID_OK:
                        return
                    source = picker.GetPath()
                finally:
                    picker.Destroy()
                if not current():
                    return
                chooser = wx.FileDialog(self, t('Save regenerated document to a NEW file'),
                    defaultFile='regenerated-citations.docx',
                    wildcard=t('Word document (*.docx)|*.docx'), style=wx.FD_SAVE)
                try:
                    if chooser.ShowModal() != wx.ID_OK:
                        return
                    destination = chooser.GetPath()
                finally:
                    chooser.Destroy()
                if not current():
                    return
                approval = capture_export_destination(destination, private_root=library.root)
                if not current():
                    return
                if not approval.require_absent:
                    raise FileExistsError('Choose a new filename; regeneration never replaces an existing document.')
                self.cancelled = threading.Event()
                self.controls(pending=True)
                self.report('Regenerating the saved citation snapshot locally. The original document stays unchanged.',
                            focus=False)
                future = self.executor.submit(self.workbench.regenerate_document, source, destination,
                    custom_style=selected_style, cancelled=self.cancelled.is_set, approval=approval)
                self.pending = future
                future.add_done_callback(
                    lambda completed: wx.CallAfter(self.on_regenerate_ready, completed, destination))
            except Exception as exc:
                # A nested dialog may have been superseded by a new job.
                if (not self.alive or self._options_generation != generation
                        or (self.pending is not None and self.pending is not future)
                        or controller.library is not library or controller.workspace != workspace):
                    return
                self.pending = None
                self.controls(pending=False)
                self.report(t('Citation document not regenerated: {error}', error=t(str(exc))))

        def on_regenerate_ready(self, future, destination):
            if not self.alive or self.cancelled.is_set() or self.pending is not future:
                return
            self.pending = None
            try:
                future.result()
                self.report(t('Regenerated citation snapshot saved to {destination}. '
                            'Original document and its visible edits were kept.', destination=destination))
            except Exception as exc:
                self.report(t('Citation document not regenerated: {error}', error=t(str(exc))))
            self.controls(pending=False)

        def on_export(self, event=None):
            if not self.alive or self.pending is not None:
                return
            try:
                selected = self.preview
                self.workbench.check(selected)
                choice = wx.SingleChoiceDialog(self, t('Choose the bibliography file format.'),
                    t('Export bibliography'), [t(label) for _, label, _ in EXPORT_FORMATS])
                try:
                    if choice.ShowModal() != wx.ID_OK:
                        return
                    index = choice.GetSelection()
                    if not 0 <= index < len(EXPORT_FORMATS):
                        raise ValueError('Choose an export format.')
                    format, label, extension = EXPORT_FORMATS[index]
                finally:
                    choice.Destroy()
                if not self.alive or self.pending is not None or self.preview is not selected:
                    return
                chooser = wx.FileDialog(self, t('Save formatted bibliography'),
                    defaultFile='bibliography.' + extension,
                    wildcard=f'{t(label)} (*.{extension})|*.{extension}',
                    style=wx.FD_SAVE)
                try:
                    if chooser.ShowModal() != wx.ID_OK:
                        return
                    destination = chooser.GetPath()
                finally:
                    chooser.Destroy()
                if not self.alive or self.pending is not None or self.preview is not selected:
                    return
                # Bind the exact file before showing our overwrite question.
                # A picker prompt cannot carry its file identity into the
                # asynchronous render, and a new path needs no-clobber.
                approval = capture_export_destination(destination,
                    private_root=controller.library.root)
                if not approval.require_absent:
                    question = wx.MessageDialog(self,
                        t('Replace the existing bibliography file?\n{destination}', destination=destination),
                        t('Replace bibliography file'),
                        style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                    try:
                        if question.ShowModal() != wx.ID_YES:
                            return
                    finally:
                        question.Destroy()
                if not self.alive or self.pending is not None or self.preview is not selected:
                    return
                self.cancelled = threading.Event()
                self.controls(pending=True)
                self.report('Preparing the bibliography file locally. Close cancels an unfinished export.', focus=False)
                future = self.executor.submit(self.workbench.export, selected, destination,
                    format=format, cancelled=self.cancelled.is_set,
                    require_absent=approval.require_absent, approval=approval, return_receipt=True)
                self.pending = future
                future.add_done_callback(lambda completed: wx.CallAfter(self.on_export_ready, completed, destination))
            except Exception as exc:
                self.pending = None
                self.controls(pending=False)
                self.report(t('Bibliography not exported: {error}', error=t(str(exc))))

        def on_export_ready(self, future, destination):
            if not self.alive or self.cancelled.is_set() or self.pending is not future:
                return
            self.pending = None
            try:
                receipt = future.result()
                notice = t('Bibliography saved to {destination}.', destination=destination)
                if receipt.cleanup_warning:
                    notice += ' ' + receipt.cleanup_warning
                self.report(notice)
            except Exception as exc:
                self.report(t('Bibliography not exported: {error}', error=t(str(exc))))
            self.controls(pending=False)

        def _dispose(self):
            if self._disposed:
                return
            self._disposed = True
            self.alive = False
            self.cancelled.set()
            pending, self.pending = self.pending, None
            try:
                if pending is not None:
                    pending.cancel()
            finally:
                if self.owns_executor and self.executor is not None:
                    self.executor.shutdown(wait=False, cancel_futures=True)

        def on_close(self, event=None):
            if not self.alive:
                return
            try:
                self._dispose()
            finally:
                if self.IsModal() and self.IsShown():
                    self.EndModal(wx.ID_CANCEL)
                else:
                    self.SetReturnCode(wx.ID_CANCEL)
                    self.Hide()

        def on_destroy(self, event):
            try:
                if event.GetEventObject() is self:
                    self._dispose()
            finally:
                event.Skip()

    return CitationStylesDialog()

"""Explicit finite Word review on the CSL workbench's existing serial worker.

Native Word is optional. This window never creates its own executor or opens,
saves or closes an Office document.
"""
from __future__ import annotations

from hashlib import sha256
import threading
from pathlib import Path

from ..operations._state import local_path, regular
from ..citations.word_bridge import WordBridge, WordDecision, locator_review
from ..citations.word_records import canonical
from ..citations.bibliography_workbench import records_for_style
from .studio_dialog_language import dialog_translator
from .word_labels import WORD_UK


def _review_pinpoint_rows(wx, parent, review):
    """Show current reference bytes and require each occurrence to be checked."""
    tr = dialog_translator(parent, WORD_UK)
    dialog = wx.Dialog(parent, title=tr('Recheck changed Word pinpoints'), size=(900, 760),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    finished = False
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=tr('Current source scope and references for every changed pinpoint')), 0, wx.ALL, 4)
        dialog.details = wx.TextCtrl(dialog, value=review.explanation,
                                    style=wx.TE_MULTILINE | wx.TE_READONLY)
        dialog.details.SetName(tr('Current source scope and references for every changed pinpoint'))
        layout.Add(dialog.details, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(dialog, label=tr('Pinpoints individually rechecked against their current sources')), 0, wx.ALL, 4)
        dialog.pinpoints = wx.CheckListBox(dialog, choices=list(review.labels))
        dialog.pinpoints.SetName(tr('Pinpoints individually rechecked against their current sources'))
        dialog.pinpoints.SetMinSize((-1, 160))
        layout.Add(dialog.pinpoints, 1, wx.EXPAND | wx.ALL, 8)
        dialog.notice = wx.StaticText(dialog,
            label=tr('No items are prechecked. Check every pinpoint only after reviewing its source.'))
        dialog.notice.Wrap(840)
        layout.Add(dialog.notice, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        dialog.confirm = wx.Button(dialog, wx.ID_OK, tr('Con&tinue with checked pinpoints'))
        cancel = wx.Button(dialog, wx.ID_CANCEL, tr('&Cancel'))
        def finish(result):
            nonlocal finished
            if finished or not dialog.IsModal():
                return
            finished = True
            dialog.EndModal(result)

        def accept(event=None):
            if finished or not dialog.IsModal():
                return
            if tuple(dialog.pinpoints.GetCheckedItems()) != tuple(range(len(review.labels))):
                dialog.notice.SetLabel(tr('Every listed pinpoint needs an individual source check.'))
                dialog.pinpoints.SetFocus()
                return
            finish(wx.ID_OK)
        dialog.confirm.Bind(wx.EVT_BUTTON, accept)
        cancel.Bind(wx.EVT_BUTTON, lambda event: finish(wx.ID_CANCEL))
        dialog.Bind(wx.EVT_CLOSE, lambda event: finish(wx.ID_CANCEL))
        buttons.Add(dialog.confirm, 0, wx.ALL, 4)
        buttons.Add(cancel, 0, wx.ALL, 4)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        dialog.details.SetFocus()
        if dialog.ShowModal() != wx.ID_OK:
            return False
        return tuple(dialog.pinpoints.GetCheckedItems()) == tuple(range(len(review.labels)))
    finally:
        finished = True
        dialog.Destroy()


def create_word_citation_dialog(parent, workbench, preview, *, executor, guard):
    import wx

    tr = dialog_translator(parent, WORD_UK)
    library = workbench.controller.library
    workspace = workbench.controller.workspace
    root = local_path(library.root, exists=True)
    root_info = regular(root, directory=True)
    root_identity = root_info.st_dev, root_info.st_ino
    guard()
    snapshot = workbench.check(preview)
    references, _ = records_for_style(snapshot, name_mode=preview.name_mode)
    reference_ids = [row['id'] for row in references]
    labels = [str(row.get('title') or row['id'])[:180] + ' [' + row['id'] + ']' for row in references]

    class WordCitationDialog(wx.Dialog):
        def __init__(self):
            super().__init__(parent, title=tr('Already-open Word document'), size=(900, 830),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            try:
                self._build()
            except BaseException:
                # The worker is borrowed; only this partially built window is ours.
                self.alive = False
                cancelled = getattr(self, 'cancelled', None)
                if cancelled is not None:
                    cancelled.set()
                try:
                    self.Destroy()
                except Exception:
                    pass
                raise

        def _build(self):
            self._owner_window_id = self.GetId()
            self.alive = True
            self.pending = None
            self.decision = None
            self.view = None
            self.bridge = None
            self.generation = 0
            self.cancelled = threading.Event()
            self.target_ids = []
            self.capture = None
            self.locator_review_token = None
            self._review_epoch = 0
            self._confirmation_active = False
            layout = wx.BoxSizer(wx.VERTICAL)
            notice = wx.StaticText(self, label=tr("Keep the intended Word document active. Inspect is read-only. Preview holds one finite Word session for at most 60 seconds of approval. Apply needs your explicit confirmation. Only Resonance-managed citation ranges change; foreign fields and legacy metadata remain. The bridge never opens, saves or closes a Word document."))
            notice.Wrap(840)
            layout.Add(notice, 0, wx.EXPAND | wx.ALL, 8)
            self.inspect = wx.Button(self, label=tr('I&nspect active Word document'))
            self.inspect.SetName(tr('Inspect already-open Word document'))
            self.inspect.Bind(wx.EVT_BUTTON, self.on_inspect)
            layout.Add(self.inspect, 0, wx.ALL, 8)
            grid = wx.FlexGridSizer(rows=0, cols=2, vgap=6, hgap=8)
            grid.AddGrowableCol(1)
            def add_field(caption, factory, **kwargs):
                grid.Add(wx.StaticText(self, label=tr(caption)), 0, wx.ALIGN_CENTER_VERTICAL)
                control = factory(self, **kwargs)
                control.SetName(tr(caption))
                grid.Add(control, 1, wx.EXPAND)
                return control

            self.action = add_field('Word operation', wx.Choice, choices=[
                tr('Insert a citation at the current collapsed main-text position'),
                tr('Edit an existing Resonance citation'),
                tr('Insert or regenerate the Resonance bibliography')])
            self.action.SetSelection(0)
            self.targets = add_field('Existing managed citation', wx.Choice, choices=[])
            self.references = add_field('References to cite', wx.CheckListBox, choices=labels)
            self.references.SetMinSize((-1, 100))
            self.locator = add_field('Verified pinpoint; one reference only', wx.TextCtrl)
            self.locator_label = add_field('Pinpoint kind', wx.Choice,
                                           choices=[tr(kind) for kind in ('page', 'chapter', 'section', 'paragraph', 'volume')])
            self.locator_label.SetSelection(0)
            self.verified = add_field('Pinpoint evidence', wx.CheckBox,
                                      label=tr('I checked this pinpoint against the source'))
            self.prefix = add_field('Citation prefix; one reference only', wx.TextCtrl)
            self.suffix = add_field('Citation suffix; one reference only', wx.TextCtrl)
            self.suppress_author = add_field('Citation author presentation', wx.CheckBox,
                                             label=tr('Suppress author for the selected citation items'))
            layout.Add(grid, 0, wx.EXPAND | wx.ALL, 8)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            self.review_button = wx.Button(self, label=tr('&Recheck retained pinpoints'))
            self.review_button.SetName(tr('Individually review changed retained Word pinpoints'))
            self.review_button.Bind(wx.EVT_BUTTON, self.on_review_locators)
            self.preview_button = wx.Button(self, label=tr('&Preview Word change'))
            self.apply_button = wx.Button(self, label=tr('&Apply reviewed change'))
            self.stop_button = wx.Button(self, label=tr('&Stop'))
            for control in (self.review_button, self.preview_button, self.apply_button, self.stop_button):
                buttons.Add(control, 0, wx.ALL, 4)
            self.preview_button.SetName(tr('Preview finite Word citation change'))
            self.apply_button.SetName(tr('Apply current Word preview'))
            self.stop_button.SetName(tr('Stop owned Word operation'))
            self.preview_button.Bind(wx.EVT_BUTTON, self.on_preview)
            self.apply_button.Bind(wx.EVT_BUTTON, self.on_apply)
            self.stop_button.Bind(wx.EVT_BUTTON, self.on_stop)
            layout.Add(buttons, 0, wx.ALL, 4)
            layout.Add(wx.StaticText(self, label=tr('Read-only Word inspection and change preview')), 0, wx.ALL, 4)
            self.output = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.output.SetName(tr('Read-only Word inspection and change preview'))
            layout.Add(self.output, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=tr('Read-only managed Word document references')), 0, wx.ALL, 4)
            self.references_output = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.references_output.SetName(tr('Read-only managed Word document references'))
            self.references_output.SetMinSize((-1, 75))
            layout.Add(self.references_output, 0, wx.EXPAND | wx.ALL, 8)
            self.copy_button = wx.Button(self, label=tr('Copy &document references as CSL JSON'))
            self.copy_button.Bind(wx.EVT_BUTTON, self.on_copy_references)
            layout.Add(self.copy_button, 0, wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=tr('Word citation operation status')), 0, wx.ALL, 4)
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName(tr('Word citation operation status'))
            self.status.SetMinSize((-1, 65))
            layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
            self.close_button = wx.Button(self, wx.ID_CANCEL, tr('&Close'))
            self.close_button.Bind(wx.EVT_BUTTON, self.on_close)
            layout.Add(self.close_button, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
            self.SetSizer(layout)
            self.SetMinSize((740, 680))
            self.SetEscapeId(wx.ID_CANCEL)
            self.Bind(wx.EVT_CLOSE, self.on_close)
            self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
            self.options = (self.action, self.targets, self.references, self.locator, self.locator_label,
                            self.verified, self.prefix, self.suffix, self.suppress_author)
            for control in (self.action, self.targets, self.locator_label):
                control.Bind(wx.EVT_CHOICE, self.invalidate_locator_review)
            self.references.Bind(wx.EVT_CHECKLISTBOX, self.invalidate_locator_review)
            for control in (self.locator, self.prefix, self.suffix):
                control.Bind(wx.EVT_TEXT, self.invalidate_locator_review)
            for control in (self.verified, self.suppress_author):
                control.Bind(wx.EVT_CHECKBOX, self.invalidate_locator_review)
            self.controls(False)
            self.report(tr('Inspect the intended open Word document, or choose an explicit change to preview.'), focus=False)
            self.inspect.SetFocus()

        def check_current(self):
            if not self.alive:
                raise ValueError(tr('The Word review window is closed.'))
            guard()
            if (workbench.controller.library is not library or workbench.controller.workspace != workspace
                    or Path(library.root).absolute() != root):
                raise ValueError(tr('The source library changed; reopen the Word review.'))
            info = regular(local_path(root, exists=True), directory=True)
            if (info.st_dev, info.st_ino) != root_identity:
                raise ValueError(tr('The selected source directory was replaced; reopen the Word review.'))

        def usable(self):
            try:
                self.check_current()
                return True
            except Exception:
                if self.decision is not None:
                    self.decision.close()
                self.cancelled.set()
                return False

        def report(self, message, *, focus=True):
            if not self.alive:
                return
            self.status.SetValue(message)
            self.status.SetInsertionPoint(0)
            if focus:
                self.status.SetFocus()

        def controls(self, busy):
            for control in (*self.options, self.inspect, self.preview_button, self.review_button):
                control.Enable(not busy)
            self.apply_button.Enable(busy and self.view is not None and not self.cancelled.is_set())
            self.stop_button.Enable(busy)
            self.copy_button.Enable(not busy and bool(self.references_output.GetValue()))

        def intent(self):
            index = self.action.GetSelection()
            if index not in (0, 1, 2):
                raise ValueError(tr('Choose a supported Word operation.'))
            action = ('insert_citation', 'edit_citation', 'regenerate_bibliography')[index]
            target = None
            if index == 1:
                choice = self.targets.GetSelection()
                if not 0 <= choice < len(self.target_ids):
                    raise ValueError(tr('Inspect Word and select the managed citation to edit.'))
                target = self.target_ids[choice]
            items = []
            if index != 2:
                chosen = tuple(self.references.GetCheckedItems())
                if not chosen or any(type(i) is not int or not 0 <= i < len(reference_ids) for i in chosen):
                    raise ValueError(tr('Select at least one current reference.'))
                locator = self.locator.GetValue().strip() or None
                prefix, suffix = self.prefix.GetValue(), self.suffix.GetValue()
                if len(chosen) != 1 and (locator is not None or prefix or suffix):
                    raise ValueError(tr('Apply a pinpoint, prefix or suffix to one selected reference at a time.'))
                label_index = self.locator_label.GetSelection()
                labels_by_index = ('page', 'chapter', 'section', 'paragraph', 'volume')
                if label_index not in range(len(labels_by_index)):
                    raise ValueError(tr('Choose a pinpoint kind.'))
                for i in chosen:
                    items.append({'reference_id': reference_ids[i], 'locator': locator,
                        'label': labels_by_index[label_index], 'locator_verified': bool(self.verified.GetValue()),
                        'prefix': prefix, 'suffix': suffix, 'suppress_author': bool(self.suppress_author.GetValue())})
            return {'action': action, 'citation_id': target, 'items': items}

        def invalidate_locator_review(self, event=None):
            self._review_epoch += 1
            self.locator_review_token = None
            if event is not None:
                event.Skip()

        def current_locator_review(self, intent):
            self.check_current()
            if self.capture is None:
                raise ValueError(tr('Inspect the intended Word document before rechecking retained pinpoints.'))
            current_snapshot = workbench.check(preview)
            current_records, _ = records_for_style(current_snapshot, name_mode=preview.name_mode)
            scope = {'workspace': workspace,
                'snapshot_sha256': sha256(current_snapshot.encode('utf-8')).hexdigest(),
                'name_mode': preview.name_mode}
            return locator_review(self.capture, intent, records=current_records, source_scope=scope)

        def on_review_locators(self, event=None):
            if not self.alive or self._confirmation_active or self.pending is not None:
                return
            self.invalidate_locator_review()
            epoch = self._review_epoch
            self._confirmation_active = True
            try:
                intent = self.intent()
                review = self.current_locator_review(intent)
                if review is None:
                    self.report(tr('No retained pinpoints require a new source review for this operation.'))
                    return
                self.output.SetValue(review.explanation)
                self.output.SetInsertionPoint(0)
                if not _review_pinpoint_rows(wx, self, review):
                    self.report(tr('Pinpoint review was not confirmed. Word was not changed.'))
                    return
                self.check_current()
                current = self.current_locator_review(self.intent())
                if (self._review_epoch != epoch or self.pending is not None
                        or current is None or current.token != review.token):
                    raise ValueError(tr('The document, sources or requested change changed during pinpoint review.'))
                question = wx.MessageDialog(self,
                    tr("Confirm that you personally rechecked every selected pinpoint against its displayed current source? This approves only the next exact preview request; Word has not been changed."),
                    tr('Confirm fresh pinpoint review'), style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    answer = question.ShowModal()
                finally:
                    question.Destroy()
                self.check_current()
                current = self.current_locator_review(self.intent())
                if (self._review_epoch != epoch or self.pending is not None
                        or current is None or current.token != review.token):
                    raise ValueError(tr('The document, sources or requested change changed during confirmation.'))
                if answer != wx.ID_YES:
                    self.report(tr('Pinpoint review was not confirmed. Word was not changed.'))
                    return
                self.locator_review_token = review.token
                self.report(tr('Every affected pinpoint was explicitly rechecked. Preview will revalidate the exact document and sources.'))
            except Exception as error:
                self.invalidate_locator_review()
                if self.usable():
                    self.report(tr('Pinpoint review was not retained: ') + str(error))
            finally:
                self._confirmation_active = False

        def begin(self, intent):
            if not self.alive or self._confirmation_active or self.pending is not None:
                return
            try:
                self.check_current()
                reviewed_locators = self.locator_review_token if intent is not None else None
                if reviewed_locators is not None:
                    review = self.current_locator_review(intent)
                    if review is None or review.token != reviewed_locators:
                        raise ValueError(tr('The pinpoint review changed; inspect and recheck it again.'))
                self.invalidate_locator_review()  # One current request only, never a reusable document token.
                self.cancelled = threading.Event()
                self.decision = WordDecision() if intent is not None else None
                self.view = None
                self.generation += 1
                generation, decision, cancelled = self.generation, self.decision, self.cancelled
                bridge = WordBridge(workbench, preview, guard=self.check_current)
                self.bridge = bridge
                self.controls(True)
                self.report(tr('Inspecting the held active Word document on the existing worker.'), focus=False)

                def offer(view):
                    try:
                        wx.CallAfter(self.on_preview_ready, generation, decision, view)
                    except BaseException:
                        decision.close()
                        raise

                def run():
                    self.check_current()
                    return bridge.run(intent, decision=decision,
                        on_preview=offer if intent is not None else None, cancelled=cancelled.is_set,
                        reviewed_locators=reviewed_locators)

                future = executor.submit(run)
                self.pending = future
                future.add_done_callback(lambda done: wx.CallAfter(self.on_ready, generation, decision, done))
            except Exception as error:
                self.invalidate_locator_review()
                if self.decision is not None:
                    self.decision.close()
                self.pending = None
                if self.usable():
                    self.controls(False)
                    self.report(tr('Word operation did not start: ') + str(error))

        def on_inspect(self, event=None):
            if not self.alive or self._confirmation_active or self.pending is not None:
                return
            self.invalidate_locator_review()
            self.begin(None)

        def on_preview(self, event=None):
            if not self.alive or self._confirmation_active or self.pending is not None:
                return
            try:
                self.check_current()
                self.begin(self.intent())
            except Exception as error:
                self.invalidate_locator_review()
                if self.usable():
                    self.report(tr('Word change was not queued: ') + str(error))

        def on_preview_ready(self, generation, decision, view):
            if (not self.usable() or self.pending is None or generation != self.generation
                    or self.decision is not decision or decision.closed):
                decision.close()
                return
            self.view = view
            self.output.SetValue(view.explanation)
            self.output.SetInsertionPoint(0)
            self.references_output.SetValue(view.references_json)
            self.controls(True)
            self.report(tr('Review this exact preview. Apply expires after 60 seconds; there is no automatic approval.'), focus=False)
            self.output.SetFocus()

        def on_apply(self, event=None):
            decision, view, generation = self.decision, self.view, self.generation
            if (not self.alive or self._confirmation_active or self.pending is None
                    or decision is None or view is None or self.cancelled.is_set()
                    or decision.closed or decision.state(view.token)):
                return
            self._confirmation_active = True
            try:
                self.check_current()
                question = wx.MessageDialog(self,
                    tr("Apply the displayed change to the already-open Word document?\n{document}\nThe bridge does not request Save or Close; Word's own AutoSave may still apply. No automatic retry follows an uncertain outcome.", document=view.document_name),
                    tr('Apply reviewed Word change'), style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                try:
                    answer = question.ShowModal()
                finally:
                    question.Destroy()
                self.check_current()
                if (self.pending is None or self.decision is not decision or self.view is not view
                        or self.generation != generation or decision.closed or self.cancelled.is_set()):
                    raise ValueError(tr('The Word preview expired or changed; inspect again.'))
                if answer != wx.ID_YES:
                    return
                decision.approve(view.token)
                self.apply_button.Enable(False)
                self.report(tr('Approved. The worker will recheck source and Word before the first change.'), focus=False)
            except Exception as error:
                if self.usable():
                    self.report(tr('Word approval was not granted: ') + str(error))
            finally:
                self._confirmation_active = False

        def on_ready(self, generation, decision, future):
            if self.pending is not future or generation != self.generation:
                return
            self.pending = None
            if decision is not None:
                decision.close()
            self.view = None
            if not self.usable():
                return
            try:
                outcome = future.result()
                if outcome.status == 'INSPECTED':
                    self.capture = outcome.capture
                    metadata = outcome.capture['metadata']
                    clusters = metadata['interchange']['clusters'] if metadata is not None else []
                    rendered = metadata['interchange']['citations'] if metadata is not None else []
                    texts = {row['cluster_id']: row['text'] for row in rendered}
                    self.target_ids = [row['id'] for row in clusters]
                    self.targets.Clear()
                    for identifier in self.target_ids:
                        self.targets.Append(identifier + ': ' + texts[identifier][:120])
                    if self.target_ids:
                        self.targets.SetSelection(0)
                    refs = metadata['interchange']['references'] if metadata is not None else []
                    self.references_output.SetValue(canonical(refs).decode('ascii'))
                    self.output.SetValue(tr("Document: {document}\n{count} managed citations. {legacy} legacy metadata parts preserved.\nInspection grants no future edit authority. Each change needs a fresh held-session preview.",
                        document=outcome.document_name, count=len(clusters), legacy=len(outcome.capture['legacy_parts'])))
                if outcome.status in ('COMPLETED', 'UNCERTAIN'):
                    self.capture = None
                    self.target_ids = []
                    self.targets.Clear()
                self.report(outcome.message + ('\n' + '\n'.join(outcome.warnings) if outcome.warnings else ''))
            except Exception as error:
                self.report(tr('No confirmed Word change was returned: ') + str(error)
                    + tr('\nIf Word was interrupted externally, inspect its document before retrying.'))
            self.controls(False)

        def on_copy_references(self, event=None):
            if not self.alive or self._confirmation_active or self.pending is not None:
                return
            try:
                self.check_current()
                content = self.references_output.GetValue()
                if not content:
                    raise ValueError(tr('Inspect the managed Word references first.'))
                if not wx.TheClipboard.Open():
                    raise ValueError(tr('The clipboard is busy.'))
                try:
                    self.check_current()
                    if not wx.TheClipboard.SetData(wx.TextDataObject(content)):
                        raise ValueError(tr('The document references could not be copied.'))
                finally:
                    wx.TheClipboard.Close()
                self.report(tr('Managed document references copied as inert CSL JSON; no source or edit authority is transferred.'))
            except Exception as error:
                if self.usable():
                    self.report(tr('References were not copied: ') + str(error))

        def on_stop(self, event=None):
            self.invalidate_locator_review()
            if not self.alive:
                return
            self.cancelled.set()
            if self.decision is not None:
                self.decision.close()
            if self.pending is not None:
                self.pending.cancel()
            self.apply_button.Enable(False)
            self.report(tr('Stop requested. Waiting for owned-process cleanup and the actual Word outcome.'), focus=False)

        def on_close(self, event=None):
            self.invalidate_locator_review()
            if not self.alive:
                return
            if self.pending is not None:
                self.on_stop()
                return
            self.cancelled.set()
            if self.decision is not None:
                self.decision.close()
            self.alive = False
            if self.IsModal():
                self.EndModal(wx.ID_CANCEL)
            else:
                self.SetReturnCode(wx.ID_CANCEL)
                self.Hide()

        def on_destroy(self, event):
            if event.GetId() == self._owner_window_id:
                self.invalidate_locator_review()
                self.alive = False
                self.cancelled.set()
                if self.decision is not None:
                    self.decision.close()
                if self.pending is not None:
                    self.pending.cancel()
            event.Skip()

    return WordCitationDialog()

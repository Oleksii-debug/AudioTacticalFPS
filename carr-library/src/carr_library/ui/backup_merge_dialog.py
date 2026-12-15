"""Ordinary native keyboard route to reviewed, non-destructive backup merge."""
from datetime import datetime
import json
from pathlib import Path

from ..backup_merge import preview_merge, merge_backups
from .backup_merge_labels import UK
from .studio_dialog_language import dialog_translator, accessible_caption

COMMAND_ID = 'library.merge_backups'


def translator(frame):
    return dialog_translator(frame, UK)


def display_label(row, tr):
    if not row.get('display_type'):
        return row['label']
    value = tr(row['display_type']) + ': ' + row['display_name']
    if row.get('source_name'):
        value += ' — ' + row['source_name']
    if row.get('workspace_name'):
        value += ' [' + row['workspace_name'] + ']'
    return value


def _reason(text, tr):
    for prefix in ('Contradictory immutable fields: ', 'Contradictory immutable pending identity: '):
        if text.startswith(prefix):
            return tr(prefix + '{fields}', fields=text[len(prefix):])
    return tr(text)


def summary_text(review, tr):
    lines = [tr('First backup: {path}', path=review['inputs'][0]['path']),
        tr('SHA256: {value}', value=review['inputs'][0]['manifest_sha256']),
        tr('Second backup: {path}', path=review['inputs'][1]['path']),
        tr('SHA256: {value}', value=review['inputs'][1]['manifest_sha256']),
        tr('New library: {path}', path=review['destination']),
        tr('Conflicts: {conflicts}; immutable blockers: {blockers}.',
           conflicts=len(review['conflicts']), blockers=len(review['blockers'])),
        tr('Original sources and quotations keep their exact identities. Choose each conflicting editable version explicitly. Other versions remain in checked merge history. Missing records are retained.'),
        tr('Both input backups stay unchanged. The complete selected graph must validate before a new library is published. Credentials and permission to resume external work are not transferred.')]
    return '\n\n'.join(lines)


def make_review_dialog(frame, review):
    import wx
    tr = translator(frame)

    class ReviewDialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=tr('Review backup conflicts'), size=(820, 690),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self.SetName(tr('Review backup conflicts'))
            self.decisions = {}
            self.rows = list(review['conflicts']) + list(review['blockers'])
            self.conflicts = {row['id'] for row in review['conflicts']}
            # Native MSAA naming uses the preceding StaticText sibling. Create
            # each label before its control; sizer order and SetName alone do
            # not establish that relationship for Windows Choice/ListBox.
            self.summary_label = wx.StaticText(self, label=tr('Merge summary'))
            self.summary = wx.TextCtrl(self, value=summary_text(review, tr),
                style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
            self.summary.SetName(tr('Merge summary'))
            self.inventory_label = wx.StaticText(self, label=tr('Conflicts and immutable blockers'))
            self.inventory = wx.ListBox(self, choices=[
                display_label(row, tr) if row['id'] in self.conflicts else tr('Blocked: {label}', label=display_label(row, tr))
                for row in self.rows])
            self.inventory.SetName(tr('Conflicts and immutable blockers'))
            self.details_label = wx.StaticText(self, label=tr('Conflict details'))
            self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
            self.details.SetName(tr('Conflict details'))
            self.choice_label = wx.StaticText(self, label=tr('Version to retain in the merged library'))
            self.choice = wx.Choice(self, choices=[tr('Unresolved'), tr('Use first backup'), tr('Use second backup')])
            self.choice.SetName(tr('Version to retain in the merged library'))
            self.choice.SetSelection(0)
            self.status_label = wx.StaticText(self, label=tr('Merge decisions'))
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName(tr('Merge decisions'))
            self.merge = wx.Button(self, wx.ID_OK, tr('Merge into new library (&M)'))
            self.merge.SetName(accessible_caption(tr('Merge into new library (&M)')))
            self.cancel = wx.Button(self, wx.ID_CANCEL, tr('Cancel (&C)'))
            self.cancel.SetName(accessible_caption(tr('Cancel (&C)')))
            self.cancel.SetDefault()
            self.SetEscapeId(wx.ID_CANCEL)
            self.inventory.Bind(wx.EVT_LISTBOX, self.selected)
            self.choice.Bind(wx.EVT_CHOICE, self.changed)
            self.merge.Bind(wx.EVT_BUTTON, self.accept)
            layout = wx.BoxSizer(wx.VERTICAL)
            for label, control, proportion in (
                    (self.summary_label, self.summary, 2), (self.inventory_label, self.inventory, 1),
                    (self.details_label, self.details, 2), (self.choice_label, self.choice, 0),
                    (self.status_label, self.status, 0)):
                layout.Add(label, 0, wx.EXPAND | wx.ALL, 3)
                layout.Add(control, proportion, wx.EXPAND | wx.ALL, 8)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            buttons.Add(self.merge, 0, wx.ALL, 8)
            buttons.Add(self.cancel, 0, wx.ALL, 8)
            layout.Add(buttons, 0, wx.ALIGN_RIGHT)
            self.SetSizer(layout)
            if self.rows:
                self.inventory.SetSelection(0)
            self.selected()
            (self.inventory if self.rows else self.summary).SetFocus()

        def selected(self, event=None):
            position = self.inventory.GetSelection()
            row = self.rows[position] if type(position) is int and 0 <= position < len(self.rows) else None
            enabled = row is not None and row['id'] in self.conflicts
            self.choice.Enable(enabled)
            self.choice.SetSelection(0 if not enabled else
                {'first': 1, 'second': 2}.get(self.decisions.get(row['id']), 0))
            if row is None:
                self.details.SetValue(tr('No editable conflicts. Both verified inventories will be retained.'))
            else:
                lines = [display_label(row, tr), row['label']]
                if row.get('reason'):
                    lines.append(_reason(row['reason'], tr))
                for side, label in (('first', 'First version'), ('second', 'Second version')):
                    if row.get(side + '_sha256'):
                        lines += [tr(label), tr('SHA256: {value}', value=row[side + '_sha256'])]
                    if side + '_preview' in row:
                        lines.append(json.dumps(row[side + '_preview'], ensure_ascii=False, indent=2))
                self.details.SetValue('\n\n'.join(lines))
            self.refresh_status()

        def refresh_status(self):
            ready = not review['blockers'] and set(self.decisions) == self.conflicts
            self.merge.Enable(ready)
            self.status.SetValue(tr('Immutable source identities conflict. This merge cannot be published.')
                if review['blockers'] else tr('Selected {done} of {total} conflicts.',
                    done=len(self.decisions), total=len(self.conflicts)))

        def changed(self, event=None):
            position = self.inventory.GetSelection()
            if type(position) is not int or not 0 <= position < len(self.rows):
                return
            identity = self.rows[position]['id']
            if identity not in self.conflicts:
                return
            selected = self.choice.GetSelection()
            if selected in (1, 2):
                self.decisions[identity] = 'first' if selected == 1 else 'second'
            else:
                self.decisions.pop(identity, None)
            self.refresh_status()

        def accept(self, event=None):
            if review['blockers'] or set(self.decisions) != self.conflicts:
                self.status.SetValue(tr('Choose every conflicting version before merging.'))
                self.status.SetFocus()
                return
            self.EndModal(wx.ID_OK)

    return ReviewDialog()


def _directory(frame, message):
    import wx
    title = translator(frame)(message)
    dialog = wx.DirDialog(frame, title, style=wx.DD_DIR_MUST_EXIST)
    try:
        dialog.SetName(title)
        return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def _checksum(frame, title):
    import wx
    from .research_actions import localize_dialog_buttons
    tr = translator(frame)
    dialog = wx.TextEntryDialog(frame,
        tr('Paste the SHA256 saved separately when this backup was created.'), tr(title))
    try:
        dialog.SetName(tr(title))
        localize_dialog_buttons(dialog, frame, wx)
        return dialog.GetValue().strip() if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def _complete(frame, receipt, *, admitted=lambda: True):
    import wx
    from .desktop_app import show_text
    tr = translator(frame)
    details = (tr('New library: {path}', path=receipt['root']) + '\n\n'
        + tr('Merge history SHA256: {value}', value=receipt['history_sha256']) + '\n\n'
        + tr('Keep this history checksum separately. Original backups are unchanged. External tasks remain stopped until separately reviewed.'))
    if receipt.get('staging_cleanup_pending'):
        from .backup_dialog_labels import backup_translator
        backup_tr = backup_translator(frame)
        details += ('\n\n' + backup_tr('The operation completed, but its temporary verification copy could not be removed.')
                    + '\n' + backup_tr('Retained temporary folder: ') + receipt['retained_temporary_directory'])
    dialog = wx.MessageDialog(frame, tr('The verified merged library is ready. Open it now?') + '\n\n' + details,
        tr('Merge complete'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        dialog.SetName(tr('Merge complete'))
        dialog.SetYesNoLabels(tr('Open merged library'), tr('Open later'))
        open_now = dialog.ShowModal() == wx.ID_YES
    finally:
        dismissed = dialog.Destroy() is not False
    if not admitted():
        return
    if not dismissed:
        frame.report(details + '\n\n' + tr('The merged library is saved; opening confirmation did not close.'))
        return
    if open_now:
        frame._open_data_root(Path(receipt['root']))
    else:
        show_text(frame, tr('Merge complete'), details)


def show_merge_backups(frame, event=None):
    from .backup_capacity import choose_backup_capacity
    from .incremental_backup_dialog import _new_folder
    from .backup_dialog_labels import backup_translator
    tr = translator(frame)
    if getattr(frame, '_closing', False) or getattr(frame, '_backup_merge_prompt_active', False):
        return
    if getattr(frame, 'working', False):
        frame.report(backup_translator(frame)('An operation is already running. Wait or choose Cancel current operation.'))
        return
    library, root = frame.library, Path(frame.library.root)
    request = object()
    frame._backup_merge_request = request
    phase = 'selecting'
    def current():
        return (not getattr(frame, '_closing', False) and frame.library is library
                and Path(library.root) == root
                and getattr(frame, '_backup_merge_request', None) is request)
    def admitted():
        return current() and not getattr(frame, 'working', False)
    def stopped():
        return not current() or frame.cancel_event.is_set()
    frame._backup_merge_prompt_active = True
    try:
        accepted, profile = choose_backup_capacity(frame)
        if not accepted or not admitted():
            return
        values = []
        for folder_label, checksum_label in (('Select the first backup folder', 'First backup checksum'),
                                            ('Select the second backup folder', 'Second backup checksum')):
            folder = _directory(frame, folder_label)
            if folder is None or not admitted():
                return
            checksum = _checksum(frame, checksum_label)
            if checksum is None or not admitted():
                return
            values.extend((folder, checksum))
        destination = _new_folder(frame, 'Choose a parent folder for the new destination',
            'ResearchLibrary-merged-' + datetime.now().strftime('%Y%m%d-%H%M%S'), admitted)
        if destination is None or not admitted():
            return
        if destination.is_relative_to(root) or root.is_relative_to(destination):
            raise ValueError('destination must be outside the source directory')
        values.append(destination)

        def completed(receipt):
            nonlocal phase
            if phase != 'applying':
                return
            phase = 'finished'
            if not admitted():
                return
            previous = frame._backup_merge_prompt_active
            frame._backup_merge_prompt_active = True
            try:
                _complete(frame, receipt, admitted=admitted)
            finally:
                frame._backup_merge_prompt_active = previous

        def reviewed(review):
            nonlocal phase
            if phase != 'preview':
                return
            phase = 'reviewing'
            if stopped() or not admitted():
                phase = 'finished'
                return
            previous = frame._backup_merge_prompt_active
            frame._backup_merge_prompt_active = True
            try:
                review_sha256 = review['review_sha256']
                dialog = make_review_dialog(frame, review)
                try:
                    import wx
                    accepted = dialog.ShowModal() == wx.ID_OK
                    decisions = dict(dialog.decisions) if accepted else None
                finally:
                    dismissed = dialog.Destroy() is not False
                if stopped() or not admitted():
                    return
                if not dismissed:
                    frame.report(tr('The merge review dialog did not confirm closure.'))
                    return
                if not accepted:
                    return
                phase = 'applying'
                def work():
                    if stopped():
                        raise InterruptedError(tr('The selected library changed. Start the merge review again.'))
                    return merge_backups(*values, review_sha256=review_sha256, decisions=decisions,
                                         capacity_profile=profile, cancelled=stopped, content_cancelled=stopped)
                return frame.run_job(tr('Merging reviewed backups'), work, completed)
            finally:
                if phase == 'reviewing':
                    phase = 'finished'
                frame._backup_merge_prompt_active = previous

        phase = 'preview'
        return frame.run_job(tr('Reviewing backup conflicts'),
            lambda: preview_merge(*values, capacity_profile=profile, cancelled=stopped,
                                  content_cancelled=stopped), reviewed)
    except (OSError, ValueError, RuntimeError) as error:
        if current():
            frame.report(tr(str(error)))
    finally:
        frame._backup_merge_prompt_active = False


def install_backup_merge(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    index = frame.menu_bar.FindMenu('Library')
    if index == wx.NOT_FOUND:
        raise ValueError('The Library menu is required for backup merging.')
    menu = frame.menu_bar.GetMenu(index)
    item = menu.Append(wx.ID_ANY, 'Merge verified backups...')
    frame.Bind(wx.EVT_MENU, lambda event: show_merge_backups(frame, event), item)
    register_menu_command(frame, CommandSpec(COMMAND_ID, 'Merge verified backups', 'main', ''), item)
    return item

"""Native readable status and functional signed-file/repository review."""
from __future__ import annotations

import wx

from ..security.controller import TrustController, release_text
from ..security.refresh import IdleRenewalHost
from .command_registry import CommandSpec
from .keyboard_settings import register_menu_command


def _live(window):
    return bool(window) and not window.IsBeingDeleted() and not getattr(window, '_closing', False)


class GrantReviewDialog(wx.Dialog):
    def __init__(self, parent, review):
        super().__init__(parent, title='Review signed permission', size=(750, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.review = review
        layout = wx.BoxSizer(wx.VERTICAL)
        self.text = wx.TextCtrl(self, value=review.description, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetName('Signed permission and owner terms')
        layout.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        self.accepted = wx.CheckBox(self, label='I reviewed the permission and terms above')
        self.accepted.SetName('Accept reviewed permission and terms')
        layout.Add(self.accepted, 0, wx.ALL, 8)
        self.import_button = wx.Button(self, wx.ID_OK, label='Import this signed permission')
        self.import_button.SetName('Import this signed permission')
        self.import_button.Disable()
        self.accepted.Bind(wx.EVT_CHECKBOX, lambda event: self.import_button.Enable(self.accepted.GetValue()))
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.import_button, 0, wx.ALL, 6)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, label='Cancel'), 0, wx.ALL, 6)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.text.SetFocus()


class TrustStatusDialog(wx.Dialog):
    def __init__(self, frame, controller, *, status_text=None):
        super().__init__(frame, title='License and signed updates', size=(700, 450),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.frame, self.controller = frame, controller
        self._alive, self._native_id = True, self.GetId()
        self.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        layout = wx.BoxSizer(wx.VERTICAL)
        # A configured store may call the OS vault. Its snapshot is prepared
        # by the existing job executor before this native dialog is shown.
        if status_text is None:
            status_text = (controller.status_text() if controller.entitlement is None
                           else 'Choose Refresh license status to verify the saved permission.')
        self.text = wx.TextCtrl(self, value=status_text, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetName('License and update status')
        layout.Add(self.text, 1, wx.EXPAND | wx.ALL, 8)
        self.buttons = []
        actions = wx.BoxSizer(wx.HORIZONTAL)
        def add(label, callback):
            button = wx.Button(self, label=label)
            button.SetName(label)
            button.Bind(wx.EVT_BUTTON, callback)
            actions.Add(button, 0, wx.ALL, 5)
            self.buttons.append(button)
        if controller.entitlement is not None:
            add('Refresh license status', self.on_status)
            add('Import signed permission file', self.on_import)
        if controller.refresh is not None:
            add('Check renewal now', self.on_refresh)
        if controller.updates is not None:
            add('Check for signed updates', self.on_update)
        actions.Add(wx.Button(self, wx.ID_CANCEL, label='Close'), 0, wx.ALL, 5)
        layout.Add(actions, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.text.SetFocus()

    def on_status(self, event=None):
        if not self._alive or not _live(self.frame):
            return
        self.EndModal(wx.ID_OK)
        _read_status(self.frame, self.controller)

    def on_import(self, event=None):
        if not self._alive or not _live(self.frame):
            return
        chooser = wx.FileDialog(self, 'Choose the signed permission file', wildcard='JSON documents (*.json)|*.json',
                                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            result = chooser.ShowModal()
            if not self._alive or not _live(self.frame) or not _live(chooser) or result != wx.ID_OK:
                return
            path = chooser.GetPath()
        finally:
            if _live(chooser):
                chooser.Destroy()
        if not self._alive or not _live(self.frame):
            return
        self.EndModal(wx.ID_OK)
        self.frame.run_job('Verify signed permission file',
            lambda: self.controller.preview_file(path),
            done=lambda review: show_permission_review(self.frame, self.controller, review),
            failed=lambda error: self.frame.report('The signed permission could not be verified. Check its publisher, product, device, validity and matching terms.'))

    def on_refresh(self, event=None):
        if not self._alive or not _live(self.frame):
            return
        self.EndModal(wx.ID_OK)
        self.frame.run_job('Check signed renewal',
            lambda: self.controller.check_renewal(cancelled=self.frame.cancel_event.is_set),
            done=self.frame.report,
            failed=lambda error: self.frame.report('Renewal was cancelled or unavailable. The last verified permission and access to existing work are retained.'))

    def on_update(self, event=None):
        if not self._alive or not _live(self.frame):
            return
        frame, controller = self.frame, self.controller
        self.EndModal(wx.ID_OK)
        check_updates(frame, controller=controller)

    def Destroy(self):
        if getattr(self, '_destroy_requested', False) or not self:
            return False
        self._destroy_requested = True
        self._alive = False
        return super().Destroy()

    def _destroyed(self, event):
        if event.GetId() == self._native_id:
            self._destroy_requested = True
            self._alive = False
        event.Skip()


def show_permission_review(frame, controller, review):
    if not _live(frame):
        return
    dialog = GrantReviewDialog(frame, review)
    try:
        result = dialog.ShowModal()
        if not _live(frame) or not _live(dialog) or result != wx.ID_OK or not dialog.accepted.GetValue():
            return
    finally:
        if _live(dialog):
            dialog.Destroy()
    if not _live(frame):
        return
    frame.run_job('Import reviewed signed permission',
        lambda: controller.import_review(review, accepted=True, cancelled=frame.cancel_event.is_set),
        done=lambda grant: frame.report('The reviewed signed permission was imported. Use Help, License and signed updates to read its current status.'),
        failed=lambda error: frame.report('The permission could not be imported. The previous verified permission remains available for recovery.'))


def show_update_review(frame, controller, repository, release):
    if _live(frame):
        from .update_download import show_download
        show_download(frame, controller, repository, release)


def _check_source(frame, controller, repository):
    if not _live(frame):
        return
    frame.run_job('Check signed update source',
        lambda: controller.check_repository(repository, cancelled=frame.cancel_event.is_set),
        done=lambda release: show_update_review(frame, controller, repository, release),
        failed=lambda error: frame.report(
            'The update source could not be verified. Check its publisher root, product, '
            'channel, validity and connection. Existing work remains available.'))


def _review_configuration(frame, configuration):
    if not _live(frame):
        return
    library, root = frame.library, frame.library.root
    dialog = wx.Dialog(frame, title='Review owner update source', size=(780, 610),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    details = wx.TextCtrl(dialog, value=configuration.description,
                         style=wx.TE_MULTILINE | wx.TE_READONLY)
    details.SetName('Owner update source and independent publisher trust')
    layout.Add(details, 1, wx.EXPAND | wx.ALL, 8)
    buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
    dialog.FindWindow(wx.ID_OK).SetLabel('Use this source and check signed metadata')
    dialog.FindWindow(wx.ID_OK).SetName('Use this source and check signed metadata')
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    details.SetFocus()
    try:
        result = dialog.ShowModal()
        if (not _live(frame) or not _live(dialog) or result != wx.ID_OK
                or frame.library is not library or library.root != root):
            return
    finally:
        if _live(dialog):
            dialog.Destroy()
    if not _live(frame) or frame.library is not library or library.root != root:
        return

    def check():
        if frame.cancel_event.is_set():
            raise InterruptedError('Update source review cancelled before client creation.')
        controller = configuration.controller()
        release = controller.check_repository(configuration.repository,
                                                cancelled=frame.cancel_event.is_set)
        return controller, release

    def complete(value):
        if _live(frame) and frame.library is library and library.root == root:
            controller, release = value
            show_update_review(frame, controller, configuration.repository, release)
    frame.run_job('Check reviewed owner update source', check, done=complete,
        failed=lambda error: frame.report(
            'The reviewed update source could not be verified. No package was activated.'))


def check_updates(frame, *, controller=None):
    if not _live(frame):
        return
    if frame.working:
        frame.report('Finish or cancel the current operation before checking updates.')
        return
    controller = controller or getattr(frame, 'trust_controller', None)
    library, root = frame.library, frame.library.root
    if controller is None or controller.updates is None:
        chooser = wx.FileDialog(frame, 'Choose the owner-supplied update source configuration',
                                wildcard='JSON documents (*.json)|*.json',
                                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            result = chooser.ShowModal()
            if (not _live(frame) or not _live(chooser) or result != wx.ID_OK
                    or frame.library is not library or library.root != root):
                return
            path = chooser.GetPath()
        finally:
            if _live(chooser):
                chooser.Destroy()
        if not _live(frame) or frame.library is not library or library.root != root:
            return
        from ..security.update_configuration import read_configuration
        frame.run_job('Read owner update source', lambda: read_configuration(path),
            done=lambda value: (_review_configuration(frame, value)
                if _live(frame) and frame.library is library and library.root == root else None),
            failed=lambda error: frame.report(
                'The owner update configuration is invalid or unavailable. No endpoint was contacted.'))
        return
    from ..security.https import HTTPSRepositoryClient
    if type(controller.updates) is HTTPSRepositoryClient:
        repository = controller.updates.repository
    else:
        chooser = wx.DirDialog(frame, 'Choose the signed offline repository folder')
        try:
            result = chooser.ShowModal()
            if (not _live(frame) or not _live(chooser) or result != wx.ID_OK
                    or frame.library is not library or library.root != root):
                return
            repository = chooser.GetPath()
        finally:
            if _live(chooser):
                chooser.Destroy()
    if _live(frame) and frame.library is library and library.root == root:
        _check_source(frame, controller, repository)


def _display_status(frame, controller, value=None):
    if not _live(frame):
        return
    previous = wx.Window.FindFocus()
    dialog = TrustStatusDialog(frame, controller, status_text=value)
    try:
        dialog.ShowModal()
    finally:
        if _live(dialog):
            dialog.Destroy()
        if _live(frame) and previous is not None:
            try:
                if previous.IsShown() and previous.IsEnabled():
                    previous.SetFocus()
            except RuntimeError:
                pass


def _read_status(frame, controller):
    if not _live(frame):
        return
    frame.run_job('Read signed client status', controller.status_text,
        done=lambda value: _display_status(frame, controller, value),
        failed=lambda error: frame.report('Signed client status is unavailable. Reading, saving, export, backup and recovery remain available.'))


def show_trust_status(frame):
    if not _live(frame):
        return
    controller = getattr(frame, 'trust_controller', None) or TrustController()
    if controller.entitlement is None:
        _display_status(frame, controller)
    else:
        _read_status(frame, controller)


def install_trust_actions(frame):
    if getattr(frame, '_trust_actions_installed', False):
        return
    menu_bar = frame.GetMenuBar()
    help_index = next((index for index in range(menu_bar.GetMenuCount())
                       if menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'help'), None)
    if help_index is None:
        raise ValueError('The host Help menu is unavailable.')
    item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, 'License and signed updates')
    frame.Bind(wx.EVT_MENU, lambda event: show_trust_status(frame), item)
    register_menu_command(frame, CommandSpec('delivery.trust_status',
                          'License and signed updates', 'main', ''), item)
    update_item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, 'Check for updates / Update')
    frame.Bind(wx.EVT_MENU, lambda event: check_updates(frame), update_item)
    register_menu_command(frame, CommandSpec('delivery.check_updates',
                          'Check for updates / Update', 'main', ''), update_item)
    frame._trust_actions_installed = True
    controller = getattr(frame, 'trust_controller', None)
    if controller is None or controller.refresh is None:
        return
    host = IdleRenewalHost(controller.refresh, enabled=controller.automatic_refresh)
    frame.trust_renewal_host = host
    window_id = frame.GetId()
    timer = wx.Timer(frame)
    frame.trust_renewal_timer = timer
    def idle(event=None):
        host.set_idle(not getattr(frame, 'working', False) and not getattr(frame, '_closing', False))
    def close(event):
        if event.GetId() == window_id:
            timer.Stop()
            host.close()
        event.Skip()
    frame.Bind(wx.EVT_TIMER, idle, timer)
    frame.Bind(wx.EVT_WINDOW_DESTROY, close)
    if controller.automatic_refresh:
        idle()
        host.start()
        timer.Start(1000)

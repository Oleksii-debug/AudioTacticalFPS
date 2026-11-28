"""Native readable status and functional signed-file/repository review."""
from __future__ import annotations

import wx

from ..security._files import TrustError

from ..security.controller import TrustController, release_text
from ..security.refresh import IdleRenewalHost
from ..security.updates import UpdateCancelled
from .command_registry import CommandSpec
from .keyboard_settings import register_menu_command


def _scope_current(frame, controller):
    """Bind an explicit review to this live host and selected client."""
    library = getattr(frame, 'library', None)
    root = str(getattr(library, 'root', ''))
    configured = getattr(frame, 'trust_controller', None)

    def current():
        active = getattr(frame, 'library', None)
        return (not getattr(frame, '_closing', False)
                and active is library
                and str(getattr(active, 'root', '')) == root
                and getattr(frame, 'trust_controller', None) is configured
                and (configured is None or configured is controller))
    return current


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
        self._current = _scope_current(frame, controller)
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
            add('Check offline update repository', self.on_update)
            if getattr(controller.updates, 'endpoint', None) is not None:
                add('Check configured HTTPS repository', self.on_https_update)
        actions.Add(wx.Button(self, wx.ID_CANCEL, label='Close'), 0, wx.ALL, 5)
        layout.Add(actions, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.text.SetFocus()

    def on_status(self, event=None):
        self.EndModal(wx.ID_OK)
        _read_status(self.frame, self.controller)

    def on_import(self, event=None):
        with wx.FileDialog(self, 'Choose the signed permission file', wildcard='JSON documents (*.json)|*.json',
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return
            path = chooser.GetPath()
        self.EndModal(wx.ID_OK)
        self.frame.run_job('Verify signed permission file',
            lambda: self.controller.preview_file(path),
            done=lambda review: show_permission_review(self.frame, self.controller, review),
            failed=lambda error: self.frame.report('The signed permission could not be verified. Check its publisher, product, device, validity and matching terms.'))

    def on_refresh(self, event=None):
        self.EndModal(wx.ID_OK)
        self.frame.run_job('Check signed renewal',
            lambda: self.controller.check_renewal(cancelled=self.frame.cancel_event.is_set),
            done=self.frame.report,
            failed=lambda error: self.frame.report('Renewal was cancelled or unavailable. The last verified permission and access to existing work are retained.'))

    def on_update(self, event=None):
        with wx.DirDialog(self, 'Choose the signed offline repository folder') as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return
            repository = chooser.GetPath()
        self.EndModal(wx.ID_OK)
        _run_update_job(self.frame, self.controller, 'Check signed offline update',
            lambda cancelled, progress: self.controller.check_repository(repository, cancelled=cancelled),
            done=lambda release: show_update_review(self.frame, self.controller, repository, release))

    def on_https_update(self, event=None):
        endpoint = getattr(self.controller.updates, 'endpoint', None)
        if endpoint is None or not self._current():
            return
        answer = wx.MessageBox(
            'Contact this owner-configured HTTPS repository to check signed update metadata?\n\n'
            + endpoint + '\n\nNo update is applied by this check. No cookies, proxy settings '
              'or library documents are sent.',
            'Allow this signed update check?', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if answer != wx.YES or not self._current():
            return
        self.EndModal(wx.ID_OK)
        _run_update_job(self.frame, self.controller, 'Check configured signed HTTPS update',
            lambda cancelled, progress: self.controller.check_repository(
                endpoint, cancelled=cancelled, allow_network=True),
            done=lambda release: show_update_review(
                self.frame, self.controller, endpoint, release))


def show_permission_review(frame, controller, review):
    with GrantReviewDialog(frame, review) as dialog:
        if dialog.ShowModal() != wx.ID_OK or not dialog.accepted.GetValue():
            return
    frame.run_job('Import reviewed signed permission',
        lambda: controller.import_review(review, accepted=True, cancelled=frame.cancel_event.is_set),
        done=lambda grant: frame.report('The reviewed signed permission was imported. Use Help, License and signed updates to read its current status.'),
        failed=lambda error: frame.report('The permission could not be imported. The previous verified permission remains available for recovery.'))


def show_update_review(frame, controller, repository, release):
    current = _update_scope_current(frame, controller)
    if not current():
        return
    dialog = wx.Dialog(frame, title='Review signed update', size=(740, 540),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    network = (getattr(controller.updates, 'endpoint', None) is not None
               and repository == controller.updates.endpoint)
    description = release_text(release)
    if network:
        description += ('\n\nDownload will contact this exact configured HTTPS repository again '
                        'and verify current signed metadata before retaining the package:\n' + repository)
    text = wx.TextCtrl(dialog, value=description, style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName('Verified update details')
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
    dialog.FindWindow(wx.ID_OK).SetLabel('Download verified package')
    dialog.FindWindow(wx.ID_OK).SetName('Download verified package')
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    text.SetFocus()
    try:
        if dialog.ShowModal() != wx.ID_OK or not current():
            return
    finally:
        dialog.Destroy()
    _run_update_job(frame, controller, 'Prepare signed update package',
        lambda cancelled, progress: controller.download_review(
            repository, release, cancelled=cancelled, **({'allow_network': True} if network else {})),
        done=lambda package: show_prepared_update(frame, controller, repository, package),
        current=current)


def _display_status(frame, controller, value=None):
    previous = wx.Window.FindFocus()
    try:
        with TrustStatusDialog(frame, controller, status_text=value) as dialog:
            dialog.ShowModal()
    finally:
        if previous is not None:
            try:
                if previous.IsShown() and previous.IsEnabled():
                    previous.SetFocus()
            except RuntimeError:
                pass


def _read_status(frame, controller):
    frame.run_job('Read signed client status', controller.status_text,
        done=lambda value: _display_status(frame, controller, value),
        failed=lambda error: frame.report('Signed client status is unavailable. Reading, saving, export, backup and recovery remain available.'))


def show_trust_status(frame):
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
    for identity, label in (
            ('delivery.trust_status', 'License and signed updates'),
            ('delivery.check_updates', 'Check for updates')):
        item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, lambda event: show_trust_status(frame), item)
        register_menu_command(frame, CommandSpec(identity, label, 'main', ''), item)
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


def _update_scope_current(frame, controller):
    base = _scope_current(frame, controller)
    def current():
        if not base():
            return False
        if controller.update_library is not None and frame.library is not controller.update_library:
            return False
        try:
            controller._update_current()
        except (ValueError, OSError, RuntimeError):
            return False
        return True
    return current


def _run_update_job(frame, controller, title, operation, *, done, current=None):
    """Use only the current host worker and its cancellation/delivery boundary."""
    current = current or _update_scope_current(frame, controller)
    if not current():
        return None

    def stopped():
        return not current() or frame.cancel_event.is_set()

    def work():
        if stopped():
            raise TrustError('The update review is no longer current.')
        # Preparation reports no invented byte progress or network throughput.
        return operation(stopped, lambda *args: None)

    def failed(error):
        if not current():
            return
        frame.report(
            'Download stopped. Review the same release and choose Download again to resume and verify the retained local copy.'
            if isinstance(error, UpdateCancelled) else
            'The update could not be verified. Review the selected signed source and download cache; retained partial files are inactive.')
    return frame.run_job(title, work,
        done=lambda value: done(value) if current() else None, failed=failed)


def show_prepared_update(frame, controller, repository, package):
    current = _update_scope_current(frame, controller)
    if not current():
        return
    if controller.handoff is None:
        frame.report('Verified package retained: ' + str(package.path)
            + '\nApply needs an independently configured external update host. '
              'After closing Resonance, the configured foreground apply-managed-update and recover-managed-update commands remain available.')
        return
    dialog = wx.Dialog(frame, title='Apply reviewed update', size=(760, 560),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    message = (release_text(package.release) + '\n\nInstallation: ' + str(controller.handoff.configuration.root)
        + '\nResearch library: ' + str(controller.handoff.configuration.library)
        + '\n\nApply first prepares a verified offline handoff. '
        'When the separate host is ready, this application will ask its existing windows to close normally. '
        'Unsaved-work refusal keeps the application open and cancels the handoff. The host waits for '
        'the real installation lease, creates a verified backup, applies the standard setup and checks health. '
        'A failure keeps the exact prior version or records the existing recovery transaction.')
    network = (getattr(controller.updates, 'endpoint', None) is not None
               and repository == controller.updates.endpoint)
    if network:
        message += ('\n\nPreparing this Apply will contact the configured HTTPS repository once more '
                    'to recheck current signed metadata. The external maintenance host receives '
                    'only the verified offline snapshot and never contacts this address:\n' + repository)
    text = wx.TextCtrl(dialog, value=message, style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName('Reviewed update and backup handoff')
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    restart = wx.CheckBox(dialog, label='Restart this verified library after successful update')
    restart.SetValue(False)
    restart.SetName('Restart after verified update')
    layout.Add(restart, 0, wx.ALL, 8)
    buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
    dialog.FindWindow(wx.ID_OK).SetLabel('Close application and apply this update')
    dialog.FindWindow(wx.ID_OK).SetName('Close application and apply this update')
    dialog.FindWindow(wx.ID_CANCEL).SetDefault()
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    text.SetFocus()
    try:
        if dialog.ShowModal() != wx.ID_OK or not current():
            return
        should_restart = bool(restart.GetValue())
    finally:
        dialog.Destroy()
    prepare_update_apply(frame, controller, repository, package, restart=should_restart,
                         **({'allow_network': True} if network else {}))


def prepare_update_apply(frame, controller, repository, package, *, restart=False, allow_network=False):
    """Transfer after normal Close; retain suppressed callbacks for final drain."""
    from ..security.update_handoff import DesktopUpdateOwners
    current = _update_scope_current(frame, controller)
    if type(allow_network) is not bool:
        raise TrustError('Network consent must be an explicit boolean choice.')
    if not current() or getattr(frame, 'working', False):
        return None
    owners = getattr(frame, '_update_owners', None)
    if owners is None:
        owners = DesktopUpdateOwners(frame.executor)
        frame._update_owners = owners
    elif owners.executor is not frame.executor or owners.closed:
        raise TrustError('The prepared update belongs to another or closed desktop worker.')
    delivery = {'called': False}

    def stopped():
        return owners.closed or not current() or frame.cancel_event.is_set()

    def operation():
        if stopped():
            raise TrustError('The approved update review is no longer current.')
        owner = owners.remember(controller.prepare_apply(
            repository, package, restart=restart, cancelled=stopped,
            **({'allow_network': True} if allow_network is True else {})))
        if stopped():
            owner.abort()
            raise InterruptedError('Update preparation cancelled before desktop Close.')
        return owner

    def abort(owner, message):
        future = owners.abort_later(owner)
        if future is None:
            return
        def settled(value):
            try:
                value.result()
                notice = message
            except BaseException as error:
                notice = message + '\nOwned helper cleanup needs attention: ' + str(error)
            def report():
                if current():
                    frame.report(notice)
            wx.CallAfter(report)
        future.add_done_callback(settled)

    def done(owner):
        delivery['called'] = True
        if stopped() or getattr(frame, 'working', False):
            abort(owner, 'The update handoff was cancelled before application replacement.')
            return
        try:
            with owner.desktop_close_guard():
                accepted = frame.Close()
                if accepted is not True or not getattr(frame, '_closing', False):
                    abort(owner, 'Application Close was refused. The prepared update was cancelled.')
                    return
                frame.update_handoff_receipt = owner.commit_after_close(host_closed=True)
        except BaseException as error:
            receipt = getattr(error, 'update_handoff', None)
            if receipt is not None:
                frame.update_handoff_receipt = receipt
            elif not owner.transferred:
                abort(owner, 'The update was not handed to the maintenance host.')
            raise

    future = frame.run_job('Prepare reviewed update handoff', operation, done=done)
    if future is None:
        return None

    def settled(value):
        try:
            owner = value.result()
        except BaseException:
            return
        if stopped():
            owners.abort_later(owner)
            return
        def delivery_finished():
            # Current run_job suppresses a stale library/closed-host callback.
            # Its preceding CallAfter is authoritative; no stale owner may close
            # a replacement library when our observational callback follows.
            if not delivery['called'] or stopped():
                owners.abort_later(owner)
        # A Future becomes FINISHED before its existing run_job callbacks
        # have necessarily posted their native delivery. A newly registered
        # callback may run immediately on this thread. Queue the observer on
        # the same single-worker executor: that task cannot run until the
        # original finish callback has returned and posted its wx apply.
        try:
            owners.executor.submit(lambda: wx.CallAfter(delivery_finished))
        except RuntimeError:
            # Accepted/forced Close can already have shut down this executor.
            # The owner remains retained for the entrypoint's final drain.
            return
    future.add_done_callback(settled)
    return future


def run_update_aware_desktop(desktop, frame):
    """Run the original native loop, then settle its prepared update owners.

    The primary entrypoint still holds its actual application lease throughout
    this function. A normal committed handoff is retained by its external host;
    all uncommitted supervisors settle before that lease can be released.
    """
    import sys
    try:
        frame.Show()
        desktop.MainLoop()
    finally:
        owners = getattr(frame, '_update_owners', None)
        if owners is not None:
            original = sys.exc_info()[1]
            frame.cancel_event.set()
            try:
                owners.close()
            except BaseException as error:
                if original is None:
                    raise
                # Keep the original native-loop exception as the primary error.
                original.update_handoff_cleanup_error = error

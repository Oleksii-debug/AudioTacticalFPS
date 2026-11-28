"""Native readable status and functional signed-file/repository review."""
from __future__ import annotations

import wx

from ..security._files import TrustError

from ..security.controller import TrustController, release_text
from ..security.refresh import IdleRenewalHost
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
        if controller.update_endpoint is not None:
            self.background_checks = wx.CheckBox(self,
                label='Check the configured update source while idle; never download automatically')
            self.background_checks.SetName('Allow idle signed-update checks')
            self.background_checks.SetValue(controller.background_update_checks)
            self.background_checks.Bind(wx.EVT_CHECKBOX, self.on_background_checks)
            layout.Add(self.background_checks, 0, wx.ALL, 8)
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
            if controller.update_endpoint is not None:
                add('Check configured website for updates', self.on_online_update)
            if controller.provisioning is not None:
                add('Prepare update host', self.on_prepare_host)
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

    def on_background_checks(self, event=None):
        if not self._current():
            return
        enabled = bool(self.background_checks.GetValue())
        if enabled and wx.MessageBox(
                'Allow at most one signed metadata check each hour while this application is idle? '
                'Only the configured update site is contacted. No package is downloaded or installed, '
                'and the setting does not change license renewal.',
                'Allow idle update checks', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            self.background_checks.SetValue(False)
            return
        if not self._current():
            return
        self.EndModal(wx.ID_OK)
        def finished(value):
            install_update_check_timer(self.frame)
            self.frame.report('Idle update checks are enabled.' if value else 'Update checks remain manual.')
        _run_update_job(self.frame, self.controller, 'Save update-check consent',
            lambda cancelled, progress: self.controller.set_background_update_checks(
                enabled, accepted=enabled, cancelled=cancelled), done=finished)

    def on_online_update(self, event=None):
        if not self._current() or self.controller.update_endpoint is None:
            return
        repository = self.controller.update_endpoint
        self.EndModal(wx.ID_OK)
        _run_update_job(self.frame, self.controller, 'Check configured signed update',
            lambda cancelled, progress: self.controller.check_repository(repository, cancelled=cancelled),
            done=lambda release: show_update_review(self.frame, self.controller, repository, release))

    def on_prepare_host(self, event=None):
        if not self._current() or self.controller.provisioning is None:
            return
        recipe = self.controller.provisioning
        message = ('Prepare a separate maintenance runtime from the exact approved current installation?\n\n'
                   'Destination: ' + str(recipe.destination) + '\nSource bundle SHA256: '
                   + recipe.source['bundle_sha256']
                   + '\n\nThis uses the existing offline installer. The current program, private models '
                     'and research library are not copied or replaced. A failed attempt is retained for review.')
        if wx.MessageBox(message, 'Prepare update host',
                         wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        if not self._current():
            return
        self.EndModal(wx.ID_OK)
        _run_update_job(self.frame, self.controller, 'Prepare external update host',
            lambda cancelled, progress: self.controller.prepare_update_host(cancelled=cancelled),
            done=lambda value: self.frame.report('Update host prepared.\nConfiguration: '
                + value['configuration'] + '\nConfiguration SHA256: ' + value['configuration_sha256']))

    def on_update(self, event=None):
        with wx.DirDialog(self, 'Choose the signed offline repository folder') as chooser:
            if chooser.ShowModal() != wx.ID_OK:
                return
            repository = chooser.GetPath()
        self.EndModal(wx.ID_OK)
        self.frame.run_job('Check signed offline update',
            lambda: self.controller.check_repository(repository, cancelled=self.frame.cancel_event.is_set),
            done=lambda release: show_update_review(self.frame, self.controller, repository, release))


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
    text = wx.TextCtrl(dialog, value=release_text(release), style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName('Verified update details')
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
    dialog.FindWindow(wx.ID_OK).SetLabel('Download or resume verified package')
    dialog.FindWindow(wx.ID_OK).SetName('Download or resume verified package')
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    text.SetFocus()
    try:
        if dialog.ShowModal() != wx.ID_OK or not current():
            return
    finally:
        dialog.Destroy()
    def download(cancelled, progress):
        package = controller.download_review(repository, release,
            cancelled=cancelled, progress=progress)
        progress(package.release.length, package.release.length, 'Signed package verified and saved')
        # The current shared presenter distinguishes a committed verified result
        # from a cancellation requested after publication.
        return {'status': 'verified', 'package': package}

    _run_update_job(frame, controller, 'Download or resume signed update',
        download,
        done=lambda result: show_prepared_update(frame, controller, repository, result['package']),
        current=current, progress_unit='bytes')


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
    item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, 'License and signed updates')
    frame.Bind(wx.EVT_MENU, lambda event: show_trust_status(frame), item)
    register_menu_command(frame, CommandSpec('delivery.trust_status',
                          'License and signed updates', 'main', ''), item)
    update_item = menu_bar.GetMenu(help_index).Append(wx.ID_ANY, 'Check for updates / Update')
    frame.Bind(wx.EVT_MENU, lambda event: show_trust_status(frame), update_item)
    register_menu_command(frame, CommandSpec('delivery.update',
                          'Check for updates / Update', 'main', ''), update_item)
    frame._trust_actions_installed = True
    install_update_check_timer(frame)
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


def _run_update_job(frame, controller, title, operation, *, done, current=None, progress_unit='items'):
    """Use only the current host worker and its cancellation/delivery boundary."""
    current = current or _update_scope_current(frame, controller)
    if not current():
        return None

    def stopped():
        return not current() or frame.cancel_event.is_set()

    def work():
        if stopped():
            raise TrustError('The update review is no longer current.')
        from ..progress import report_progress
        from ..security.updates import UpdateCancelled
        observed = [None, 0]

        def received(completed, total, phase=None):
            # Bytes are observed before TUF verification: the shared presenter
            # caps them at99. Only the returned verified receipt can finish.
            try:
                if observed[0] == total and completed < observed[1]:
                    report_progress(completed=completed, total=None, phase=phase,
                        total_changed_reason='The site restarted the unverified download prefix.')
                report_progress(completed=completed, total=total, phase=phase)
                observed[:] = [total, completed]
            except Exception:
                # An unavailable progress observer cannot cancel a transfer or
                # hide a package that was already verified and published.
                pass

        try:
            return operation(stopped, received)
        except UpdateCancelled as error:
            raise InterruptedError(str(error)) from error

    def failed(error):
        if not current():
            return
        value = getattr(error, 'update_host_prepared', None)
        if value is not None:
            frame.report('The update host configuration was published. Final observation needs review.\n'
                         + value['configuration'] + '\nSHA256: ' + value['configuration_sha256'])
        else:
            frame.report('Update operation stopped: ' + str(error)
                         + '\nThe installed application and previously verified package are retained. '
                         'A paused download keeps only an unverified private prefix; Download or resume verifies the whole signed target.')
    return frame.run_job(title, work,
        done=lambda value: done(value) if current() else None, failed=failed,
        progress_unit=progress_unit)


def show_prepared_update(frame, controller, repository, package):
    current = _update_scope_current(frame, controller)
    if not current():
        return
    if controller.handoff is None:
        frame.report('Verified package retained: ' + str(package.path)
            + '\nApply needs the explicitly configured external update host. '
              'Use Help, License and signed updates, Prepare update host when an owner recipe is configured.')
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
    prepare_update_apply(frame, controller, repository, package, restart=should_restart)


def prepare_update_apply(frame, controller, repository, package, *, restart=False):
    """Transfer after normal Close; retain suppressed callbacks for final drain."""
    from ..security.update_handoff import DesktopUpdateOwners
    current = _update_scope_current(frame, controller)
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
            repository, package, restart=restart, cancelled=stopped))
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


def install_update_check_timer(frame):
    """Optional metadata checks on the one existing idle host worker."""
    if getattr(frame, '_update_check_timer_installed', False):
        return
    frame._update_check_timer_installed = True
    timer = wx.Timer(frame)
    frame.update_check_timer = timer
    window_id = frame.GetId()
    def tick(event=None):
        controller = getattr(frame, 'trust_controller', None)
        if (controller is None or getattr(frame, '_closing', False)
                or getattr(frame, 'working', False)
                or not controller.background_update_due()):
            return
        current = _update_scope_current(frame, controller)
        if not current():
            return
        try:
            if not controller.reserve_background_update_check():
                return
        except (TrustError, OSError):
            controller._notice = 'Idle update checks stopped because their current configuration could not be verified.'
            return
        def done(release):
            if current():
                # Retain a readable status; never open a modal, move focus,
                # download a target or ask running work to close in the timer.
                controller.record_background_update(release)
        def failed(error):
            if current():
                controller._notice = 'The idle update check was unavailable. The next check remains bounded; manual checking and local work stay available.'
        # Borrow the same serial executor without run_job's focus-changing
        # foreground status. A user job may queue behind this at most60-second
        # metadata check; its admission or root change cooperatively stops us.
        from time import monotonic
        deadline = monotonic() + 60
        def background():
            if not current() or getattr(frame, 'working', False):
                raise InterruptedError('The host is no longer idle.')
            return controller.check_background_repository(
                cancelled=lambda: (not current() or getattr(frame, 'working', False)
                    or frame.cancel_event.is_set() or monotonic() >= deadline))
        try:
            future = frame.executor.submit(background)
        except RuntimeError:
            return
        frame.update_check_future = future
        def settled(value):
            try:
                release = value.result()
            except BaseException as error:
                wx.CallAfter(failed, error)
            else:
                wx.CallAfter(done, release)
        future.add_done_callback(settled)
    def closed(event):
        if event.GetId() == window_id:
            timer.Stop()
        event.Skip()
    frame.Bind(wx.EVT_TIMER, tick, timer)
    frame.Bind(wx.EVT_WINDOW_DESTROY, closed)
    timer.Start(60000)

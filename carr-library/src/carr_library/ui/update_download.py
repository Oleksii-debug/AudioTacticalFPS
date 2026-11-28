"""Accessible signed-package transfer through the existing desktop job owner."""
import threading

from ..security._files import TrustError
from ..security.controller import TrustController, release_text
from ..security.download_state import PausedDownload
from ..security.updates import Release, UpdateCancelled, VerifiedPackage


class DownloadSession:
    """View state for one reviewed release; the TUF client owns all durable state."""

    def __init__(self, frame, controller, repository, release, *, changed):
        if type(controller) is not TrustController or type(release) is not Release:
            raise TypeError('Use the current trusted controller and its reviewed release.')
        controller._update_release(release)
        self.frame, self.controller = frame, controller
        self.library, self.root = frame.library, frame.library.root
        self.repository, self.release, self.changed = repository, release, changed
        self.cancelled, self.paused = threading.Event(), threading.Event()
        self.closed = self.busy = self.downloading = False
        self.epoch = 0
        self.observer_notice = False
        self.retained = self.package = None
        self.activation = None
        self.message = release_text(release)

    def current(self):
        return (not self.closed and not getattr(self.frame, '_closing', False)
                and getattr(self.frame, 'library', None) is self.library
                and self.library.root == self.root)

    def stopped(self):
        return (self.cancelled.is_set() or not self.current()
                or self.frame.cancel_event.is_set())

    def notify(self):
        if self.current():
            try:
                self.changed(self)
            except Exception:
                self.observer_notice = True

    def start(self, title, operation, completed, *, downloading=False):
        if not self.current() or self.busy:
            return False
        if self.frame.working:
            self.message = 'Finish or cancel the current desktop operation before update review.'
            self.notify()
            return False
        self.epoch += 1
        token = self.epoch
        self.busy, self.downloading = True, downloading
        self.cancelled.clear()
        self.paused.clear()
        self.message = title + '…'
        settled = False

        def work():
            if self.stopped():
                raise UpdateCancelled('Update review was cancelled before work.')
            return operation()

        def settle(value=None, error=None):
            nonlocal settled
            if settled:
                return
            settled = True
            if token != self.epoch:
                return
            self.busy, self.downloading = False, False
            if not self.current():
                return
            if error is not None:
                self.message = ('Update work was cancelled. Check retained download state before continuing.'
                                if isinstance(error, (UpdateCancelled, InterruptedError)) else
                                'The update operation was not confirmed. Check the signed source and retained download state. '
                                'A verified package and the installation were not replaced by this view.')
            else:
                try:
                    completed(value)
                except Exception:
                    self.message = 'The returned update result could not be displayed. Recheck its retained state.'
            self.notify()

        try:
            self.notify()
            if not self.current():
                settle(error=UpdateCancelled('The update view was withdrawn before admission.'))
                return False
            self.frame.run_job(title, work, done=lambda value: settle(value),
                               failed=lambda error: settle(error=error))
        except Exception as error:
            settle(error=error)
        except BaseException as error:
            # Interruption can escape before the desktop owns a future. Release
            # only this view's admission state, then preserve the interruption.
            self.cancelled.set()
            settle(error=error)
            raise
        # The native job owner can refuse admission if closure began in a
        # synchronous observer; it intentionally returns no task handle.
        if not settled and not self.frame.working:
            self.busy, self.downloading = False, False
            if self.current():
                self.message = 'The desktop did not admit this update operation. Try again when it is idle.'
                self.notify()
            return False
        return True

    def inspect(self, *, download_if_absent=False):
        def complete(value):
            if value is not None and (type(value) is not PausedDownload or value.release != self.release):
                raise TrustError('Retained bytes do not belong to this reviewed release.')
            self.retained = value
            self.package = None
            self.message = release_text(self.release)
            if value is not None:
                self.message += (f'\n\nRetained {value.state} download: {value.received} of '
                                 f'{value.release.length} bytes. Resume verifies the fragment and current signed metadata.')
            elif download_if_absent:
                self.download()
            else:
                self.message += '\n\nNo unfinished download is retained for this exact release.'
        return self.start('Check retained signed download',
                          lambda: self.controller.inspect_download(self.repository, self.release,
                                                                   cancelled=self.stopped), complete)

    def download(self, *, resume=False):
        if resume and self.retained is None:
            return False

        def operation():
            from ..progress import current_progress
            task = current_progress()

            def progress(received, total):
                if task is not None:
                    task.update(completed=received, total=total,
                                phase='Receiving reviewed update bytes',
                                message=f'{received} of {total} bytes received; signed verification is pending.')
            try:
                result = self.controller.download_review(
                    self.repository, self.release, cancelled=self.stopped,
                    paused=self.paused.is_set, resume=resume, progress=progress)
            except UpdateCancelled:
                self.controller.discard_download(self.repository, self.release)
                return {'status': 'cancelled'}
            if type(result) is PausedDownload:
                return {'status': result.state, 'download': result}
            return result

        def complete(result):
            if type(result) is dict and result.get('status') == 'cancelled':
                self.retained = None
                self.message = ('Download cancelled. Only this release’s unfinished fragment was discarded. '
                                'Any complete verified package remains available.')
                return
            value = result.get('download') if type(result) is dict else result
            if type(value) is PausedDownload and value.release == self.release:
                self.retained, self.package = value, None
                self.message = (f'Download {value.state}: {value.received} of {value.release.length} bytes retained. '
                                'The fragment cannot be installed. Resume rechecks current signed metadata and all final target hashes.')
            elif type(value) is VerifiedPackage and value.release == self.release:
                self.retained, self.package = None, value
                self.message = ('The exact signed package is prepared.\n\n' + release_text(value.release)
                                + '\n\nThe running application and open work remain available. '
                                'Activation uses the installation’s reviewed maintenance procedure.')
                notice = self.controller.updates.download_notice
                if notice:
                    self.message += '\n\n' + notice
            else:
                raise TrustError('The download returned another release or an invalid result.')

        return self.start('Resume reviewed signed package' if resume else 'Download reviewed signed package',
                          operation, complete, downloading=True)

    def pause(self):
        if not self.current() or not self.busy or not self.downloading:
            return False
        self.paused.set()
        self.message = 'Pause requested. Waiting for the owned transfer to stop and its bytes to be recorded.'
        self.notify()
        return True

    def cancel(self):
        if not self.current():
            return False
        if self.busy:
            self.cancelled.set()
            self.message = 'Cancellation requested. Waiting for the owned operation to settle.'
            self.notify()
            return True
        if self.retained is None:
            return False

        def complete(_value):
            self.retained = None
            self.message = 'This reviewed release’s unfinished fragment was discarded. Complete packages were kept.'
        return self.start('Discard this unfinished update download',
                          lambda: self.controller.discard_download(self.repository, self.release), complete)

    def close(self):
        self.closed = True
        self.epoch += 1
        self.cancelled.set()
        if self.activation is not None:
            self.activation.close()


def create_download_dialog(frame, controller, repository, release):
    import wx

    class DownloadDialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title='Review signed update download', size=(820, 620),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self._native_id = self.GetId()
            self._native_destroyed = threading.Event()
            self._destroy_requested = False
            self.session = DownloadSession(frame, controller, repository, release, changed=self.update_state)
            from .update_activation import ActivationAction
            self.session.activation = ActivationAction(self, self.session)
            layout = wx.BoxSizer(wx.VERTICAL)
            self.status = wx.TextCtrl(self, value=self.session.message,
                                      style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName('Verified update details and retained download status')
            layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 8)
            row = wx.WrapSizer(wx.HORIZONTAL)
            self.controls = {}
            for name, label, action in (
                    ('inspect', '&Check retained download', self.session.inspect),
                    ('download', '&Download reviewed package', self.session.download),
                    ('pause', '&Pause download', self.session.pause),
                    ('resume', '&Resume retained download', lambda: self.session.download(resume=True)),
                    ('cancel', 'Cancel or &discard unfinished download', self.session.cancel),
                    ('activate', 'Review &activation and close', self.session.activation.review)):
                button = wx.Button(self, label=label)
                button.SetName(label.replace('&', ''))
                button.Bind(wx.EVT_BUTTON, lambda event, callback=action: callback())
                self.controls[name] = button
                row.Add(button, 0, wx.ALL, 4)
            self.close_button = wx.Button(self, wx.ID_CANCEL, '&Close')
            self.close_button.SetName('Close signed download review')
            self.close_button.Bind(wx.EVT_BUTTON, self.on_close)
            row.Add(self.close_button, 0, wx.ALL, 4)
            layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
            self.SetSizer(layout)
            self.SetEscapeId(wx.ID_CANCEL)
            self.Bind(wx.EVT_CLOSE, self.on_close)
            self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
            self.update_state(self.session)
            self.status.SetFocus()

        def update_state(self, session):
            if not self or not session.current():
                return
            self.status.ChangeValue(session.message)
            idle = not session.busy
            enabled = dict(inspect=idle, download=idle and session.retained is None and session.package is None,
                           pause=session.downloading and not session.paused.is_set() and not session.cancelled.is_set(),
                           resume=idle and session.retained is not None,
                           cancel=session.busy or session.retained is not None,
                           activate=idle and session.package is not None)
            for name, button in self.controls.items():
                button.Enable(bool(enabled[name]))

        def on_close(self, event=None):
            self.session.close()
            if self and self.IsModal():
                self.EndModal(wx.ID_CANCEL)
            elif self:
                self.Destroy()

        def on_destroy(self, event):
            if event.GetId() == self._native_id:
                self._native_destroyed.set()
                self.session.close()
            event.Skip()

        def Destroy(self):
            if self._destroy_requested or not self:
                return False
            self._destroy_requested = True
            self.session.close()
            return super().Destroy()

    return DownloadDialog()


def show_download(frame, controller, repository, release, *, download_if_absent=False):
    import wx
    if getattr(frame, '_closing', False):
        return
    if frame.working:
        frame.report('Finish or cancel the current operation before opening update download review.')
        return
    library, root = frame.library, frame.library.root
    dialog = create_download_dialog(frame, controller, repository, release)
    handoff = None
    try:
        wx.CallAfter(lambda: dialog.session.inspect(download_if_absent=download_if_absent))
        answer = dialog.ShowModal()
        if answer == wx.ID_OK and dialog:
            handoff = dialog.session.activation.take()
    finally:
        try:
            dialog.session.close()
            if dialog:
                dialog.Destroy()
        except BaseException:
            if handoff is not None:
                handoff.abort()
            raise
    if handoff is not None:
        try:
            from .update_activation import after_download_closed
            after_download_closed(frame, library, root, handoff, dialog, dialog._native_destroyed)
        except BaseException:
            handoff.abort()
            raise

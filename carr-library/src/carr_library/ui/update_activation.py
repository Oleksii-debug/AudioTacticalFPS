"""Explicit Activate-and-close review on the existing signed-download dialog."""
import threading
import time

from ..security.activation import prepare_handoff, review_activation
from ..security._files import TrustError


class ActivationAction:
    def __init__(self, dialog, session):
        self.dialog, self.session = dialog, session
        self.cancelled = threading.Event()
        self._lock = threading.RLock()
        self._owner = None
        self._released = False

    def stopped(self):
        return self.cancelled.is_set() or self.session.stopped()

    def close(self):
        self.cancelled.set()
        with self._lock:
            owner = None if self._released else self._owner
        if owner is not None:
            owner.abort()

    def review(self):
        import wx
        session = self.session
        if not session.current() or session.busy or session.package is None:
            return False
        package = session.package
        chooser = wx.FileDialog(self.dialog, 'Choose the owner-supplied activation configuration',
                                wildcard='JSON documents (*.json)|*.json',
                                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            answer = chooser.ShowModal()
            if (not session.current() or not self.dialog or not chooser
                    or chooser.IsBeingDeleted() or answer != wx.ID_OK or session.package is not package):
                return False
            path = chooser.GetPath()
        finally:
            if chooser and not chooser.IsBeingDeleted():
                chooser.Destroy()
        if not session.current() or not self.dialog or session.package is not package:
            return False
        self.cancelled.clear()

        def completed(plan):
            if self.stopped() or session.package is not package:
                session.message = 'Activation review was withdrawn. The application remains open.'
                return
            self._review_plan(plan, package)

        return session.start('Review independent activation host',
            lambda: review_activation(path, controller=session.controller,
                repository=session.repository, package=package, data=session.root), completed)

    def _review_plan(self, plan, package):
        import wx
        session = self.session
        dialog = wx.Dialog(self.dialog, title='Review activation and close', size=(820, 660),
                           style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        layout = wx.BoxSizer(wx.VERTICAL)
        details = wx.TextCtrl(dialog, value=plan.description, style=wx.TE_MULTILINE | wx.TE_READONLY)
        details.SetName('Exact signed update and independent activation host')
        layout.Add(details, 1, wx.EXPAND | wx.ALL, 8)
        accepted = wx.CheckBox(dialog, label='I reviewed this host and package and want to activate after closing')
        accepted.SetName('Accept this activation and ordinary application close')
        layout.Add(accepted, 0, wx.ALL, 8)
        buttons = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        activate = dialog.FindWindow(wx.ID_OK)
        activate.SetLabel('Activate and close')
        activate.SetName('Activate this exact package and close')
        activate.Disable()
        accepted.Bind(wx.EVT_CHECKBOX, lambda event: activate.Enable(accepted.GetValue()))
        layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        dialog.SetSizer(layout)
        details.SetFocus()
        try:
            answer = dialog.ShowModal()
            if (self.stopped() or not self.dialog or not dialog or dialog.IsBeingDeleted()
                    or answer != wx.ID_OK or not accepted.GetValue() or session.package is not package):
                return
        finally:
            if dialog and not dialog.IsBeingDeleted():
                dialog.Destroy()
        if self.stopped() or not self.dialog or session.package is not package:
            return

        def operation():
            owner = prepare_handoff(plan, cancelled=self.stopped)
            with self._lock:
                self._owner = owner
                withdrawn = self.stopped()
            if withdrawn:
                owner.abort()
                raise InterruptedError('Activation host preparation was withdrawn.')
            return owner

        def completed(owner):
            if self.stopped() or session.package is not package or not self.dialog:
                owner.abort()
                return
            with self._lock:
                if owner is not self._owner or owner.closed:
                    raise TrustError('The activation handoff no longer belongs to this review.')
            session.message = 'The independent host is ready. Asking the application to close normally.'
            self.dialog.EndModal(wx.ID_OK)

        session.start('Prepare reviewed independent activation host', operation, completed)

    def take(self):
        with self._lock:
            if self.stopped() or self._owner is None or not self._owner.ready or self._owner.closed:
                return None
            self._released = True
            return self._owner


def activate_and_close(frame, library, root, owner):
    """The existing frame owns every Save/close veto; no early lease release."""
    if owner is None:
        return
    try:
        if (getattr(frame, '_closing', False) or getattr(frame, 'working', False)
                or getattr(frame, 'library', None) is not library or library.root != root
                or getattr(frame, '_pending_update_handoff', None) is not owner):
            raise TrustError('The application changed or is busy; activation was not started.')
        owner.arm()
        accepted = frame.Close()
        if not accepted or not getattr(frame, '_closing', False):
            owner.abort()
            if frame:
                frame.report('The application remains open. Activation was withdrawn; finish saving and review it again.')
            return
        # Explicit transfer after the host's READY receipt and the ordinary
        # close acceptance. The host still waits for both real native exits,
        # then the unchanged transaction must acquire all actual owners.
        frame._accepted_update_handoff = owner
    except BaseException:
        owner.abort()
        raise


def after_download_closed(frame, library, root, owner, dialog, destroyed):
    """Wait for real peer death and return from its native modal/event stack."""
    import wx
    deadline = time.monotonic() + 5
    frame_id = None
    closing = False
    settled = False
    scheduled = None

    def clear():
        nonlocal scheduled, settled
        if settled:
            return
        settled = True
        if scheduled is not None:
            scheduled.Stop()
            scheduled = None
        if frame:
            try:
                frame.Unbind(wx.EVT_WINDOW_DESTROY, handler=frame_destroyed)
            except RuntimeError:
                pass  # The matching native peer may already be deleting.
            if getattr(frame, '_pending_update_handoff', None) is owner:
                frame._pending_update_handoff = None

    def withdraw():
        owner.abort()
        clear()

    def current():
        return (bool(frame) and not frame.IsBeingDeleted()
                and not getattr(frame, '_closing', False)
                and getattr(frame, 'library', None) is library and library.root == root
                and getattr(frame, '_pending_update_handoff', None) is owner)

    def frame_destroyed(event):
        if event.GetId() == frame_id and not closing:
            withdraw()
        event.Skip()

    def close_later():
        nonlocal closing
        if settled:
            return
        try:
            if not current():
                withdraw()
                return
            # This callback is separately posted after the matching native destroy
            # event was observed; neither the dialog nor its event handler is active.
            closing = True
            activate_and_close(frame, library, root, owner)
        except BaseException:
            withdraw()
            raise
        finally:
            if owner.closed or getattr(frame, '_accepted_update_handoff', None) is owner:
                clear()

    def observed():
        nonlocal scheduled
        scheduled = None
        if settled:
            return
        try:
            if not current():
                withdraw()
                return
            if destroyed.is_set() and not dialog:
                wx.CallAfter(close_later)
                return
            if time.monotonic() >= deadline:
                withdraw()
                if frame:
                    frame.report('The update review is still closing. Activation was withdrawn; retry after it settles.')
                return
            scheduled = wx.CallLater(10, observed)
        except BaseException:
            withdraw()
            raise

    try:
        # Ownership has already left the dialog. Validate before any native call,
        # and retain exactly one pending owner across delayed destruction callbacks.
        if (not frame or frame.IsBeingDeleted() or getattr(frame, '_closing', False)
                or getattr(frame, 'library', None) is not library or library.root != root):
            raise TrustError('The application closed or changed during activation review.')
        pending = getattr(frame, '_pending_update_handoff', None)
        if pending is not None and pending is not owner:
            raise TrustError('Another activation handoff still belongs to this application.')
        frame._pending_update_handoff = owner
        frame_id = frame.GetId()
        frame.Bind(wx.EVT_WINDOW_DESTROY, frame_destroyed)
        wx.CallAfter(observed)
    except BaseException:
        withdraw()
        raise

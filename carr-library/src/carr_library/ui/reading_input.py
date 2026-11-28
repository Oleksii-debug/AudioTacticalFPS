"""Explicit in-memory text/clipboard entry for the existing live reader.

No text is saved or spoken by this entry. Clipboard watching is session-only,
off initially, and stages a candidate for a separate explicit selection.
"""
from dataclasses import dataclass, field
import os
import threading
from time import monotonic

from ..reader.live_speech import MAX_TEXT_CHARACTERS

MAX_CLIPBOARD_BYTES = 4 * MAX_TEXT_CHARACTERS + 2


def input_text(value):
    if (type(value) is not str or not value.strip() or len(value) > MAX_TEXT_CHARACTERS
            or '\x00' in value):
        raise ValueError('Enter nonempty text of at most two million characters.')
    try:
        value.encode('utf-8')
    except UnicodeError as error:
        raise ValueError('Use valid Unicode text.') from error
    return value


@dataclass(frozen=True)
class ClipboardText:
    text: str = field(repr=False)
    sequence: int

    def __post_init__(self):
        input_text(self.text)
        if type(self.sequence) is not int or not 0 <= self.sequence <= 0xffffffff:
            raise ValueError('The clipboard change identity is invalid.')


def _clipboard_api():
    if os.name != 'nt':
        raise OSError('The bounded clipboard command requires Windows. Manual text entry remains available.')
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.OpenClipboard.argtypes, user.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    user.CloseClipboard.argtypes, user.CloseClipboard.restype = [], wintypes.BOOL
    user.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    user.GetClipboardSequenceNumber.argtypes, user.GetClipboardSequenceNumber.restype = [], wintypes.DWORD
    kernel.GlobalSize.argtypes, kernel.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
    kernel.GlobalUnlock.argtypes, kernel.GlobalUnlock.restype = [wintypes.HGLOBAL], wintypes.BOOL
    return ctypes, user, kernel


def clipboard_sequence():
    _, user, _ = _clipboard_api()
    return int(user.GetClipboardSequenceNumber())


def read_clipboard_text(*, cancelled=lambda: False, guard=lambda: None, seconds=5):
    """Copy only an admitted Unicode block; always release the actual OS lock.

    Windows may finish a delayed-rendering clipboard call before cancellation
    can be observed. It runs on the current host executor; the GUI never waits
    inside this function. No result is delivered after cancellation/deadline.
    """
    if type(seconds) not in (int, float) or not 0 < seconds <= 30:
        raise ValueError('Use a bounded clipboard request budget.')
    end = monotonic() + seconds
    def check():
        if cancelled():
            raise InterruptedError('Clipboard capture cancelled.')
        if monotonic() >= end:
            raise TimeoutError('The Windows clipboard request exceeded its budget.')
        guard()
    check()
    ctypes, user, kernel = _clipboard_api()
    if not user.OpenClipboard(None):
        raise OSError('The clipboard is busy. Try the explicit Paste action again.')
    handle = pointer = None
    pending = None
    value = None
    try:
        check()
        if not user.IsClipboardFormatAvailable(13):  # CF_UNICODETEXT; never read a different payload.
            raise ValueError('The clipboard does not contain Unicode text.')
        handle = user.GetClipboardData(13)
        if not handle:
            raise OSError('Windows did not provide clipboard text.')
        size = int(kernel.GlobalSize(handle))
        if not 2 <= size <= MAX_CLIPBOARD_BYTES or size % 2:
            raise ValueError('The clipboard Unicode block exceeds the bounded text allowance or is malformed.')
        check()
        pointer = kernel.GlobalLock(handle)
        if not pointer:
            raise OSError('Windows could not lock the clipboard text.')
        check()
        raw = ctypes.string_at(pointer, size)
        check()
        stop = raw.find(b'\x00\x00')
        while stop >= 0 and stop % 2:
            stop = raw.find(b'\x00\x00', stop + 1)
        if stop < 0:
            raise ValueError('The clipboard Unicode block has no bounded terminator.')
        try:
            text = raw[:stop].decode('utf-16-le', errors='strict')
        except UnicodeError as error:
            raise ValueError('The clipboard text is not valid Unicode.') from error
        value = ClipboardText(input_text(text), int(user.GetClipboardSequenceNumber()))
        check()
    except BaseException as error:
        pending = error
    finally:
        cleanup = None
        try:
            if pointer:
                ctypes.set_last_error(0)
                if not kernel.GlobalUnlock(handle) and ctypes.get_last_error():
                    cleanup = OSError('Windows did not acknowledge releasing the clipboard text lock.')
        except BaseException as error:
            cleanup = error
        finally:
            try:
                if not user.CloseClipboard():
                    cleanup = cleanup or OSError('Windows did not acknowledge closing the clipboard.')
            except BaseException as error:
                cleanup = cleanup or error
        if cleanup is not None:
            raise cleanup from pending
    if pending is not None:
        raise pending
    check()
    return value


class ClipboardCapture:
    """One bounded request on the current desktop executor; never a new pool."""
    def __init__(self, executor, post, *, guard=lambda: None, received=lambda value: None,
                 failed=lambda error: None, reader=read_clipboard_text):
        self.executor, self.post, self.guard = executor, post, guard
        self.received, self.failed, self.reader = received, failed, reader
        self.closed, self.future, self.generation = False, None, 0
        self.cancelled = threading.Event()

    def request(self):
        if self.closed or self.future is not None:
            return False
        self.guard()
        self.cancelled.clear()
        self.generation += 1
        generation = self.generation
        future = self.executor.submit(self.reader, cancelled=self.cancelled.is_set, guard=self.guard)
        self.future = future
        def completed(done):
            def apply():
                if self.future is not done:
                    return
                self.future = None
                if self.closed or generation != self.generation:
                    return
                try:
                    self.guard()
                    value = done.result()
                    if type(value) is not ClipboardText:
                        raise ValueError('The clipboard result is not a bounded captured text.')
                    self.received(value)
                except Exception as error:
                    self.failed(error)
            try:
                self.post(apply)
            except (RuntimeError, ReferenceError):
                self.close()
        future.add_done_callback(completed)
        return True

    def cancel(self):
        self.generation += 1
        self.cancelled.set()
        if self.future is not None:
            self.future.cancel()

    def close(self):
        self.closed = True
        self.cancel()


def show_reading_input(parent, *, guard=lambda: None, on_ready=None):
    """Return explicitly accepted in-memory text; do not construct speech."""
    import wx
    from .audio_effects import _native_window_current
    guard()
    parent_id = parent.GetId()
    dialog = wx.Dialog(parent, title='Manual or clipboard text', size=(820, 700),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog_id = dialog.GetId()
    active, accepted, candidate = [True], [None], [None]
    sequence, request_target, revision = [None], [None], [0]
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=(
        'Enter text or explicitly paste Unicode clipboard text. Watching only stages a candidate. '
        'Nothing here is saved or spoken. Open the current reader, then choose its Read action.')),
        0, wx.EXPAND | wx.ALL, 8)
    text = wx.TextCtrl(dialog, style=wx.TE_MULTILINE)
    text.SetName('Manual text to open in the current reader')
    text.SetMaxLength(MAX_TEXT_CHARACTERS)
    layout.Add(text, 2, wx.EXPAND | wx.ALL, 6)
    preview = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
    preview.SetName('Clipboard candidate, not yet chosen for reading')
    layout.Add(preview, 1, wx.EXPAND | wx.ALL, 6)
    watch = wx.CheckBox(dialog, label='Watch clipboard changes for this session, off by default')
    watch.SetName('Watch clipboard changes for this session')
    watch.SetValue(False)
    layout.Add(watch, 0, wx.ALL, 6)
    status = wx.TextCtrl(dialog, value='No clipboard access has been requested.',
                         style=wx.TE_READONLY)
    status.SetName('Manual and clipboard input status')
    layout.Add(status, 0, wx.EXPAND | wx.ALL, 6)
    buttons, row = {}, wx.WrapSizer(wx.HORIZONTAL)
    for key, label in (('paste', 'Paste current clipboard into manual text'),
                       ('use', 'Use the staged clipboard candidate'),
                       ('open', 'Open text in the current reader'), ('cancel', 'Cancel text entry')):
        button = wx.Button(dialog, id=wx.ID_CANCEL if key == 'cancel' else wx.ID_ANY, label=label)
        button.SetName(label)
        buttons[key] = button
        row.Add(button, 0, wx.ALL, 4)
    buttons['use'].Disable()
    layout.Add(row, 0, wx.EXPAND | wx.ALL, 6)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CANCEL)
    timer = wx.Timer(dialog)

    def alive():
        return (active[0] and _native_window_current(dialog, dialog_id)
                and _native_window_current(parent, parent_id))

    def current():
        if not active[0]:
            raise InterruptedError('The manual text owner closed.')
        guard()

    def stop_timer():
        try:
            timer.Stop()
        except (RuntimeError, ReferenceError):
            if _native_window_current(dialog, dialog_id):
                raise

    def report(message):
        if alive():
            status.ChangeValue(str(message))

    def received(value):
        if not alive():
            return
        current()
        candidate[0] = value
        sequence[0] = value.sequence
        preview.ChangeValue(value.text)
        buttons['use'].Enable()
        if request_target[0] == revision[0]:
            text.ChangeValue(value.text)
            revision[0] += 1
            report('Clipboard text pasted. Opening the reader still requires an explicit action.')
        else:
            report('Clipboard candidate staged. Choose Use candidate explicitly; no speech or save occurred.')
        request_target[0] = None

    def failed(error):
        request_target[0] = None
        report(error)

    capture = ClipboardCapture(parent.executor, wx.CallAfter, guard=current,
                               received=received, failed=failed)

    def request(explicit):
        if not alive() or capture.future is not None:
            return
        try:
            current()
            request_target[0] = revision[0] if explicit else None
            if capture.request():
                report('Reading a bounded clipboard candidate on the current host worker…')
        except Exception as error:
            failed(error)

    def changed(event):
        revision[0] += 1
        event.Skip()

    def use(event=None):
        if not alive() or candidate[0] is None:
            return
        try:
            current()
            text.ChangeValue(candidate[0].text)
            revision[0] += 1
            report('The staged candidate is now manual text. It has not been spoken or saved.')
        except Exception as error:
            report(error)

    def tick(event=None):
        if not alive() or not watch.GetValue() or capture.future is not None:
            return
        try:
            current()
            fresh = clipboard_sequence()
            if fresh != sequence[0]:
                sequence[0] = fresh
                request(False)
        except Exception as error:
            watch.SetValue(False)
            stop_timer()
            report(error)

    def watching(event=None):
        if watch.GetValue():
            if os.name != 'nt':
                watch.SetValue(False)
                report('Clipboard watching requires Windows. Manual text entry remains available.')
                return
            sequence[0] = None
            timer.Start(1000)
            tick()
        else:
            stop_timer()
            if request_target[0] is None:
                capture.cancel()

    def finish(event=None, *, accept=False):
        if not alive():
            return
        if accept:
            try:
                current()
                accepted[0] = input_text(text.GetValue())
            except Exception as error:
                report(error)
                text.SetFocus()
                return
        active[0] = False
        stop_timer()
        capture.close()
        dialog.EndModal(wx.ID_OK if accept else wx.ID_CANCEL)

    def destroyed(event):
        if event.GetId() == dialog_id:
            active[0] = False
            stop_timer()
            capture.close()
            candidate[0] = None
        event.Skip()

    text.Bind(wx.EVT_TEXT, changed)
    buttons['paste'].Bind(wx.EVT_BUTTON, lambda event: request(True))
    buttons['use'].Bind(wx.EVT_BUTTON, use)
    buttons['open'].Bind(wx.EVT_BUTTON, lambda event: finish(event, accept=True))
    buttons['cancel'].Bind(wx.EVT_BUTTON, finish)
    watch.Bind(wx.EVT_CHECKBOX, watching)
    dialog.Bind(wx.EVT_TIMER, tick, timer)
    dialog.Bind(wx.EVT_CLOSE, finish)
    dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
    if os.name != 'nt':
        buttons['paste'].Disable()
        watch.Disable()
    try:
        if on_ready is not None:
            wx.CallAfter(on_ready, dialog, text, preview, watch, buttons, capture)
        result = dialog.ShowModal()
        if result == wx.ID_OK and _native_window_current(parent, parent_id):
            guard()
            return accepted[0]
        return None
    except (RuntimeError, ReferenceError):
        if not alive():
            return None
        raise
    finally:
        active[0] = False
        stop_timer()
        capture.close()
        candidate[0] = None
        if _native_window_current(dialog, dialog_id):
            dialog.Destroy()

"""Bounded clipboard ownership and existing-worker delivery; native UI is separate."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import ctypes
from dataclasses import FrozenInstanceError
from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from carr_library.ui import reading_input as entry


class ClipboardAPI:
    def __init__(self, raw):
        self.raw = raw
        self.buffer = ctypes.create_string_buffer(raw)
        self.calls = []
        self.error = 0
        self.size = len(raw)
        self.available = True
        self.unlock_error = 0
        self.close_ok = True
        self.copy_hook = lambda: None
        self.ctypes = SimpleNamespace(string_at=self.copy,
            set_last_error=self.set_error, get_last_error=lambda: self.error)
        self.user = SimpleNamespace(OpenClipboard=self.open, CloseClipboard=self.close,
            IsClipboardFormatAvailable=lambda kind: kind == 13 and self.available,
            GetClipboardData=self.data, GetClipboardSequenceNumber=lambda: 73)
        self.kernel = SimpleNamespace(GlobalSize=lambda handle: self.size,
            GlobalLock=self.lock, GlobalUnlock=self.unlock)

    def set_error(self, value):
        self.error = value

    def open(self, owner):
        self.calls.append(('open', owner))
        return True

    def data(self, kind):
        self.calls.append(('data', kind))
        return 17

    def lock(self, handle):
        self.calls.append(('lock', handle))
        return ctypes.addressof(self.buffer)

    def copy(self, pointer, size):
        self.calls.append(('copy', size))
        result = ctypes.string_at(pointer, size)
        self.copy_hook()
        return result

    def unlock(self, handle):
        self.calls.append(('unlock', handle))
        self.error = self.unlock_error
        return False  # The actual API also returns zero after its last successful unlock.

    def close(self):
        self.calls.append(('close',))
        return self.close_ok

    def install(self, monkeypatch):
        monkeypatch.setattr(entry, '_clipboard_api', lambda: (self.ctypes, self.user, self.kernel))
        return self


def raw(text):
    return text.encode('utf-16-le') + b'\0\0'


def test_actual_unicode_buffer_is_copied_only_while_the_native_lock_is_owned(monkeypatch):
    text = 'Manual Україна 😀.\r\nNext paragraph.'
    api = ClipboardAPI(raw(text)).install(monkeypatch)
    result = entry.read_clipboard_text()
    assert result == entry.ClipboardText(text, 73)
    assert api.calls == [('open', None), ('data', 13), ('lock', 17),
                         ('copy', len(raw(text))), ('unlock', 17), ('close',)]
    assert text not in repr(result)
    with pytest.raises(FrozenInstanceError):
        result.sequence = 9


@pytest.mark.parametrize('size', [0, 1, 3, entry.MAX_CLIPBOARD_BYTES + 2])
def test_size_refusal_precedes_native_lock_and_python_payload_allocation(monkeypatch, size):
    api = ClipboardAPI(raw('Bounded source.')).install(monkeypatch)
    api.size = size
    with pytest.raises(ValueError, match='bounded|malformed'):
        entry.read_clipboard_text()
    assert api.calls == [('open', None), ('data', 13), ('close',)]


@pytest.mark.parametrize('payload', [b'A\0', b'\x00\xd8\0\0', b'\0\0', b' \0\0\0'])
def test_invalid_or_unterminated_unicode_releases_the_actual_borrowed_handle(monkeypatch, payload):
    api = ClipboardAPI(payload).install(monkeypatch)
    with pytest.raises(ValueError):
        entry.read_clipboard_text()
    assert api.calls[-2:] == [('unlock', 17), ('close',)]


def test_non_text_clipboard_never_requests_a_different_format(monkeypatch):
    api = ClipboardAPI(raw('Text')).install(monkeypatch)
    api.available = False
    with pytest.raises(ValueError, match='Unicode'):
        entry.read_clipboard_text()
    assert api.calls == [('open', None), ('close',)]


def test_cancellation_after_actual_copy_returns_no_text_and_releases_every_handle(monkeypatch):
    api = ClipboardAPI(raw('Never delivered.')).install(monkeypatch)
    cancelled = Event()
    api.copy_hook = cancelled.set
    with pytest.raises(InterruptedError, match='cancelled'):
        entry.read_clipboard_text(cancelled=cancelled.is_set)
    assert ('copy', len(api.raw)) in api.calls
    assert api.calls[-2:] == [('unlock', 17), ('close',)]


def test_original_source_guard_exception_survives_clipboard_release(monkeypatch):
    api = ClipboardAPI(raw('Exact source.')).install(monkeypatch)
    error = PermissionError('The selected library was revoked.')
    def guard():
        if ('copy', len(api.raw)) in api.calls:
            raise error
    with pytest.raises(PermissionError) as caught:
        entry.read_clipboard_text(guard=guard)
    assert caught.value is error
    assert api.calls[-2:] == [('unlock', 17), ('close',)]


@pytest.mark.parametrize('failure', ['unlock', 'close'])
def test_unacknowledged_native_release_is_not_reported_as_a_success(monkeypatch, failure):
    api = ClipboardAPI(raw('Exact source.')).install(monkeypatch)
    if failure == 'unlock':
        api.unlock_error = 5
    else:
        api.close_ok = False
    with pytest.raises(OSError, match='acknowledge'):
        entry.read_clipboard_text()
    assert api.calls[-1] == ('close',)


def test_expired_request_refuses_before_any_clipboard_open(monkeypatch):
    api = ClipboardAPI(raw('Exact source.')).install(monkeypatch)
    clock = iter((0, 5))
    monkeypatch.setattr(entry, 'monotonic', lambda: next(clock))
    with pytest.raises(TimeoutError):
        entry.read_clipboard_text(seconds=5)
    assert api.calls == []


@pytest.mark.parametrize('value', ['', ' \n', 'A\0B', '\ud800', None, b'text', True])
def test_manual_entry_requires_bounded_actual_unicode(value):
    with pytest.raises(ValueError):
        entry.input_text(value)


def test_manual_entry_cap_is_enforced_without_truncating_accepted_text():
    text = 'x' * entry.MAX_TEXT_CHARACTERS
    assert entry.input_text(text) is text
    with pytest.raises(ValueError):
        entry.input_text(text + 'x')


@pytest.mark.parametrize('sequence', [-1, 2**32, True, '73'])
def test_clipboard_generation_is_a_typed_bounded_identity(sequence):
    with pytest.raises(ValueError):
        entry.ClipboardText('Exact text.', sequence)


@pytest.mark.parametrize('action', ['close', 'cancel'])
def test_real_host_worker_is_retained_until_exit_but_late_text_is_revoked(action):
    entered, release, stopped, posted = Event(), Event(), Event(), Event()
    queue, delivered, failed, workers = deque(), [], [], []
    def read(*, cancelled, guard):
        workers.append(get_ident())
        entered.set()
        assert release.wait(5), 'The actual clipboard owner was not released.'
        try:
            guard()
            if cancelled():
                raise InterruptedError('Stopped before clipboard delivery.')
            return entry.ClipboardText('Private temporary candidate.', 73)
        finally:
            stopped.set()
    def post(callback):
        queue.append(callback)
        posted.set()
    with ThreadPoolExecutor(max_workers=1) as executor:
        capture = entry.ClipboardCapture(executor, post, reader=read,
            received=delivered.append, failed=failed.append)
        assert capture.executor is executor and capture.request()
        try:
            assert entered.wait(5)
            assert not capture.request()
            future = capture.future
            getattr(capture, action)()
            assert not future.done() and not stopped.is_set()
            assert not delivered and not failed
        finally:
            release.set()
        assert stopped.wait(5) and posted.wait(5)
        while queue:
            queue.popleft()()
        assert future.done() and capture.future is None
        assert workers and workers[0] != get_ident()
        assert not delivered and not failed
        capture.close()


@pytest.mark.parametrize('revoked', [False, True])
def test_real_completed_worker_rechecks_the_current_host_before_gui_delivery(revoked):
    queue, posted, delivered, failed = deque(), Event(), [], []
    allowed = [True]
    original = PermissionError('The exact library is no longer selected.')
    def guard():
        if not allowed[0]:
            raise original
    def post(callback):
        queue.append(callback)
        posted.set()
    with ThreadPoolExecutor(max_workers=1) as executor:
        capture = entry.ClipboardCapture(executor, post, guard=guard,
            reader=lambda **kwargs: entry.ClipboardText('Explicit candidate.', 73),
            received=delivered.append, failed=failed.append)
        assert capture.request() and posted.wait(5)
        allowed[0] = not revoked
        queue.popleft()()
        assert capture.future is None
        assert delivered == ([] if revoked else [entry.ClipboardText('Explicit candidate.', 73)])
        assert failed == ([original] if revoked else [])
        capture.close()


def test_pending_host_request_does_not_create_another_executor_or_speech_owner():
    queued, received = [], []
    class Executor:
        def submit(self, action, **kwargs):
            from concurrent.futures import Future
            future = Future()
            queued.append((action, kwargs, future))
            return future
    executor = Executor()
    capture = entry.ClipboardCapture(executor, lambda callback: callback(),
        reader=lambda **kwargs: entry.ClipboardText('Candidate only.', 1), received=received.append)
    assert capture.request() and len(queued) == 1 and capture.executor is executor
    assert queued[0][1]['cancelled']() is False
    capture.close()
    assert capture.closed and queued[0][2].cancelled()
    assert received == []


def test_clipboard_close_still_runs_if_native_unlock_raises(monkeypatch):
    api = ClipboardAPI(raw('Exact source.')).install(monkeypatch)
    original = OSError('The selected native unlock raised.')
    def unlock(handle):
        api.calls.append(('unlock', handle))
        raise original
    api.kernel.GlobalUnlock = unlock
    with pytest.raises(OSError) as caught:
        entry.read_clipboard_text()
    assert caught.value is original
    assert api.calls[-2:] == [('unlock', 17), ('close',)]

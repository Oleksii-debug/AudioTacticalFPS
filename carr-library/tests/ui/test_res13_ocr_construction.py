"""Fault injection for OCR options construction and single publication.

Synthetic controls and executor; no native, OCR or NVDA verdict.
"""
import sys
import threading
import concurrent.futures
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui import ocr_language_dialog as module


class Control:
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class NativeDialog(Control):
    created = []

    def __init__(self, *args, **kwargs):
        self.destroy_calls = 0
        self.created.append(self)

    def Destroy(self):
        self.destroy_calls += 1
        return True


class FakeWx:
    Dialog = NativeDialog

    def __init__(self):
        self.pending = []
        self.after_failure = False

    def CallAfter(self, callback):
        self.pending.append(callback)
        if self.after_failure:
            raise RuntimeError('queue failure')

    def __getattr__(self, name):
        if name[0].isupper() and not name.isupper():
            return Control
        return 1


@pytest.fixture
def env(monkeypatch):
    NativeDialog.created.clear()
    wx = FakeWx()
    executor = Mock()
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(module, 'dialog_translator',
                        lambda *args: lambda text, **kw: text.format(**kw))
    monkeypatch.setattr(module.OcrOptionsActions, 'create_pack_page',
                        lambda self, parent: Control())
    monkeypatch.setattr(concurrent.futures, 'ThreadPoolExecutor',
                        Mock(return_value=executor))
    return SimpleNamespace(wx=wx, executor=executor)


@pytest.mark.parametrize('point', ['event', 'executor', 'controls', 'focus', 'queue'])
def test_partial_constructor_is_disposed_and_original_error_survives(env, monkeypatch, point):
    error = RuntimeError('construction failed at ' + point)
    if point == 'event':
        monkeypatch.setattr(threading, 'Event', Mock(side_effect=error))
    elif point == 'executor':
        monkeypatch.setattr(concurrent.futures, 'ThreadPoolExecutor', Mock(side_effect=error))
    elif point == 'controls':
        monkeypatch.setattr(env.wx, 'BoxSizer', Mock(side_effect=error))
    elif point == 'focus':
        class FocusFailure(Control):
            def SetFocus(self):
                raise error
        monkeypatch.setattr(env.wx, 'TextCtrl', FocusFailure)
    else:
        env.wx.after_failure = True
    with pytest.raises(RuntimeError) as caught:
        module.create_ocr_dialog(None)
    if point != 'queue':
        assert caught.value is error
    else:
        assert str(caught.value) == 'queue failure'
    view, = NativeDialog.created
    assert view.destroy_calls == 1
    assert view.closed
    if point not in ('event', 'executor'):
        env.executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
        assert view.cancel_event.is_set()
    else:
        env.executor.shutdown.assert_not_called()
    for callback in env.wx.pending:
        callback()
    env.executor.submit.assert_not_called()


def test_shutdown_failure_does_not_replace_primary_construction_error(env, monkeypatch):
    error = RuntimeError('original construction failure')
    monkeypatch.setattr(env.wx, 'BoxSizer', Mock(side_effect=error))
    env.executor.shutdown.side_effect = OSError('cleanup failure')
    with pytest.raises(RuntimeError) as caught:
        module.create_ocr_dialog(None)
    assert caught.value is error
    view, = NativeDialog.created
    assert view.closed and view.destroy_calls == 1 and view.cancel_event.is_set()


def test_normal_destroy_only_releases_once_and_drops_queued_scan(env):
    view = module.create_ocr_dialog(None)
    assert not view.closed
    assert view.Destroy() is True
    assert view.Destroy() is False
    assert view.destroy_calls == 1
    env.executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    for callback in env.wx.pending:
        callback()
    env.executor.submit.assert_not_called()


def test_native_release_even_when_normal_executor_shutdown_fails(env):
    view = module.create_ocr_dialog(None)
    env.executor.shutdown.side_effect = OSError('cleanup failure')
    with pytest.raises(OSError, match='cleanup failure'):
        view.Destroy()
    assert view.destroy_calls == 1 and view.closed
    assert view.Destroy() is False
    env.executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)


@pytest.mark.parametrize('closed', [True, False])
def test_accept_is_inert_after_close_or_publication(env, closed):
    view = module.OcrOptionsActions()
    view.closed = closed
    view.result = None if closed else object()
    original = view.result
    view.current_config = Mock(return_value=object())
    view.EndModal = Mock()
    view.accept()
    assert view.result is original
    view.current_config.assert_not_called()
    view.EndModal.assert_not_called()


def test_reentrant_and_late_accept_publish_only_once(env):
    view = module.OcrOptionsActions()
    view.closed = False
    view.result = None
    reviewed = object()
    view.current_config = Mock(return_value=reviewed)
    def reenter(*args):
        if view.EndModal.call_count == 1:
            view.accept()
    view.EndModal = Mock(side_effect=reenter)
    view.accept()
    view.accept()
    assert view.result is reviewed
    view.current_config.assert_called_once_with()
    view.EndModal.assert_called_once_with(env.wx.ID_OK)

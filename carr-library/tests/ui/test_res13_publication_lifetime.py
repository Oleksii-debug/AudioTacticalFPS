"""Synthetic controls and owners; no native, audio, or NVDA acceptance."""
import importlib.util
import os
import sys
from types import ModuleType, SimpleNamespace

import pytest

if os.environ.get('RES13_FRAGMENT'):
    package = ModuleType('res13_fragments')
    package.__path__ = []
    sys.modules[package.__name__] = package
    spec = importlib.util.spec_from_file_location('res13_fragments.media_overlay_dialog', os.environ['RES13_FRAGMENT'])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
else:
    from carr_library.ui import media_overlay_dialog as module


@pytest.mark.parametrize('bad_owner', ['timer', 'player', 'registration', 'executor', 'dialog', None])
def test_construction_cleanup_preserves_primary_error(monkeypatch, tmp_path, bad_owner):
    seen = []
    primary = RuntimeError('primary initialization failure')
    def cleanup(name):
        def run(*args, **kwargs):
            seen.append(name)
            if name == bad_owner:
                raise RuntimeError('cleanup ' + name)
        return run
    def fail(*args):
        raise primary
    dialog = SimpleNamespace(SetName=lambda *a: None, Bind=lambda *a: None,
                             Destroy=cleanup('dialog'))
    timer = SimpleNamespace(Start=fail, Stop=cleanup('timer'))
    wx = SimpleNamespace(Dialog=lambda *a, **k: dialog, Timer=lambda *a: timer,
                         DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2, EVT_TIMER=3)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    progress = SimpleNamespace(register_player=lambda player: cleanup('registration'))
    progress_module = ModuleType(module.__package__ + '.operation_progress')
    progress_module.operation_progress_for = lambda frame: progress
    monkeypatch.setitem(sys.modules, progress_module.__name__, progress_module)
    monkeypatch.setattr(module, 'WavePlayer', lambda: SimpleNamespace(close=cleanup('player')))
    monkeypatch.setattr(module, 'ThreadPoolExecutor', lambda **kw: SimpleNamespace(shutdown=cleanup('executor')))
    monkeypatch.setattr(module.MediaOverlayDialog, '_build', lambda self: None)
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), ui_language='en')
    with pytest.raises(RuntimeError) as caught:
        module.MediaOverlayDialog(frame)
    assert caught.value is primary
    assert seen == ['timer', 'player', 'registration', 'executor', 'dialog']
    if bad_owner is not None:
        assert any('cleanup ' + bad_owner in note for note in caught.value.__notes__)


def make_window():
    window = object.__new__(module.MediaOverlayDialog)
    window.closed = window.close_pending = window.stop_pending = window._choosing = False
    window.future = None
    window.serial = 7
    window.library = SimpleNamespace()
    window.frame = SimpleNamespace(library=window.library, ui_language='en')
    window.dialog = object()
    window.chapter_start = window.interval_start = 0
    writes, errors = [], []
    window.path = SimpleNamespace(ChangeValue=writes.append)
    window._error = errors.append
    return window, writes, errors


@pytest.mark.parametrize('change', ['close', 'stop', 'serial', 'library', 'future', 'none', 'cancel'])
def test_picker_result_requires_live_intent(change):
    window, writes, errors = make_window()
    destroyed = []
    def modal():
        if change == 'close': window.closed = True
        elif change == 'stop': window.stop_pending = True
        elif change == 'serial': window.serial += 1
        elif change == 'library': window.frame.library = object()
        elif change == 'future': window.future = object()
        return 0 if change == 'cancel' else 1
    picker = SimpleNamespace(ShowModal=modal, GetPath=lambda: 'synthetic.epub', Destroy=lambda: destroyed.append(1))
    window.wx = SimpleNamespace(FileDialog=lambda *a, **kw: picker, FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=1)
    window.choose()
    assert writes == (['synthetic.epub'] if change == 'none' else [])
    assert len(errors) == (1 if change == 'library' else 0)
    assert destroyed == [1]
    assert not window._choosing


def test_picker_reentry_and_load_are_ignored():
    window, writes, errors = make_window()
    calls = []
    def modal():
        if len(calls) == 1:
            window.choose()
            window.load()
        return 1
    def picker(*args, **kw):
        calls.append('picker')
        return SimpleNamespace(ShowModal=modal, GetPath=lambda: 'synthetic.epub', Destroy=lambda: None)
    window.wx = SimpleNamespace(FileDialog=picker, FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=1)
    window.choose()
    assert calls == ['picker']
    assert writes == ['synthetic.epub']
    assert errors == []
    assert not window._choosing


@pytest.mark.parametrize('state', ['closed', 'close_pending', 'stop_pending'])
def test_picker_does_not_open_inactive_window(state):
    window, writes, errors = make_window()
    setattr(window, state, True)
    window.wx = SimpleNamespace(FileDialog=lambda *a, **kw: pytest.fail('stale picker'),
                                FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=1)
    window.choose()
    assert not writes and not errors


@pytest.mark.parametrize('method,args', [('load', ()), ('seek', ()), ('_navigate', (0,)),
                                          ('select_interval', ()), ('select_chapter', ()), ('where', ())])
def test_closed_commands_do_not_touch_native_controls(method, args):
    window, writes, errors = make_window()
    window.closed = True
    window.session = object()
    def forbidden(*args):
        pytest.fail('closed window accessed native controls or session')
    window.guard = forbidden
    window.chapter = window.interval = SimpleNamespace(GetSelection=forbidden)
    window._error = forbidden
    getattr(window, method)(*args)
    assert not writes and not errors

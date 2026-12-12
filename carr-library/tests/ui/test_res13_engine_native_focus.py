"""Windows engine-dialog focus, provider names and exact local registration.

Actual wx controls, injected native keys, UIA/MSAA client and local profile
store. Assets are synthetic and never execute; no inference, NVDA speech,
physical keyboard or installed-product acceptance is claimed.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
import sys
from threading import Event
from time import monotonic
from types import SimpleNamespace

import pytest


def pump(wx, predicate, *, timeout=10):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        wx.YieldIfNeeded()
        if predicate():
            return
        wx.MilliSleep(10)
    raise AssertionError('The native engine-dialog transition did not complete.')


@contextmanager
def native_engine(tmp_path, language, *, registered=False):
    assert sys.platform == 'win32', 'This gate requires actual Windows native wx.'
    import wx
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.ui.engine_settings import EngineSettingsDialog
    from tests.audio.test_engine_profiles import installation

    app = wx.GetApp() or wx.App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    root = tmp_path / 'library'
    root.mkdir()
    manifest = installation(tmp_path, name='Synthetic engine {literal} & Україна')
    original = {path.name: sha256(path.read_bytes()).hexdigest()
                for path in manifest.parent.iterdir()}
    store = EngineProfileStore(root)
    if registered:
        store.register(manifest, name='Exact profile {literal} & Україна')
    frame = wx.Frame(None, title='Native local-engine accessibility acceptance')
    frame.library = SimpleNamespace(root=root)
    frame.ui_language = language
    frame.cancel_event = Event()
    frame.working = frame._closing = False
    app.SetTopWindow(frame)
    frame.Show()
    executor, release = ThreadPoolExecutor(max_workers=1), Event()
    release.set()

    def run_job(title, perform, *, done, failed, **options):
        frame.working = True
        def work():
            if not release.wait(10):
                raise TimeoutError('The native engine worker was not released.')
            return perform()
        def finish(future):
            def deliver():
                frame.working = False
                try:
                    result = future.result()
                except Exception as exc:
                    failed(exc)
                else:
                    done(result)
            wx.CallAfter(deliver)
        executor.submit(work).add_done_callback(finish)
        return True

    frame.run_job = run_job
    view = EngineSettingsDialog(frame, store=store)
    view.dialog.Show()
    view.dialog.Raise()
    simulator = wx.UIActionSimulator()
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]

    def focus(control):
        control.SetFocus()
        pump(wx, control.HasFocus)

    def press(key):
        import os
        foreground = user32.GetForegroundWindow()
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(foreground, ctypes.byref(owner))
        assert foreground == int(view.dialog.GetHandle()) and owner.value == os.getpid()
        assert simulator.Char(key)

    def activate(control):
        focus(control)
        press(wx.WXK_SPACE)

    def choose_profile():
        focus(view.list)
        press(wx.WXK_HOME)
        pump(wx, lambda: view.list.GetSelection() == 0 and view.buttons['review'].IsEnabled())

    host = SimpleNamespace(wx=wx, app=app, view=view, store=store, release=release,
                           focus=focus, press=press, activate=activate,
                           choose_profile=choose_profile, manifest=manifest)
    try:
        yield host
        assert {path.name: sha256(path.read_bytes()).hexdigest()
                for path in manifest.parent.iterdir()} == original
    finally:
        release.set()
        view.close()
        pump(wx, lambda: not frame.working and not view.session.busy)
        executor.shutdown(wait=True, cancel_futures=True)
        view.dialog.Destroy()
        frame.Destroy()
        wx.YieldIfNeeded()
        del activation


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_engine_fields_expose_exact_bilingual_uia_msaa_names(tmp_path, language):
    from tests.ui.probe_literature_matrix_providers import observe

    with native_engine(tmp_path, language, registered=True) as host:
        wx, view = host.wx, host.view
        host.choose_profile()
        host.focus(view.details)
        expected = {
            'list': ('Збережені профілі локальних рушіїв і стан доступності' if language == 'uk'
                     else 'Saved local engine profiles and enabled state'),
            'details': ('Ідентичність вибраного маніфесту, ліцензія та стан реєстрації' if language == 'uk'
                        else 'Selected manifest identity, license and registration status'),
            'status': ('Перебіг операцій локальних рушіїв і помилки' if language == 'uk'
                       else 'Local engine operation progress and errors'),
        }
        children, targets = view.dialog.GetChildren(), []
        for key, name in expected.items():
            control, label = getattr(view, key), getattr(view, key + '_label')
            assert children[children.index(control) - 1] == label
            assert isinstance(label, wx.StaticText) and label.GetLabelText() == name
            assert not label.AcceptsFocusFromKeyboard()
            target = dict(control=key, hwnd=int(control.GetHandle()), expected_name=name)
            if key != 'list':
                target['value_pattern'] = 'multiline'
            targets.append(target)
        rows = observe(host.app, targets, 15)
        for target, row in zip(targets, rows, strict=True):
            key = target['control']
            assert row['hwnd'] == target['hwnd'] and row['control'] == key
            for layer in ('uia', 'msaa'):
                observed = row[layer]
                assert observed['result'] == 'OBSERVED', row
                assert observed['name'] == expected[key], row
                assert observed['role'] == (
                    (50008 if key == 'list' else 50004) if layer == 'uia'
                    else (33 if key == 'list' else 42)), row
                if key != 'list':
                    value = observed['value_observation']
                    assert value['result'] == 'OBSERVED' and value['complete'], row
                    assert value['value'].replace('\r\n', '\n') == getattr(view, key).GetValue(), row
            assert row['uia']['has_focus'] is (key == 'details'), row
            assert bool(row['msaa']['state'] & 4) is (key == 'details'), row


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_profile_registration_recheck_error_toggle_remove_preserve_focus(tmp_path, language):
    with native_engine(tmp_path, language) as host:
        wx, view, store = host.wx, host.view, host.store
        view._reviewed(store.inspect(host.manifest))
        name = 'Exact reviewed profile {literal} & Україна'
        view.name.ChangeValue(name)

        def run(key):
            host.release.clear()
            host.activate(view.buttons[key])
            pump(wx, lambda: view.session.busy)
            pump(wx, view.status.HasFocus)
            assert view.status.IsEnabled() and view.buttons['close'].IsEnabled()
            assert not view.buttons[key].IsEnabled()
            host.release.set()
            pump(wx, lambda: not view.session.busy)
            assert view.status.HasFocus()

        run('register')
        saved = store.snapshot().profiles
        assert len(saved) == 1 and saved[0].name == name and saved[0].enabled
        assert saved[0].manifest_sha256 == sha256(host.manifest.read_bytes()).hexdigest()
        host.choose_profile()
        run('review')
        reviewed = view.reviewed
        assert reviewed.manifest.manifest_sha256 == saved[0].manifest_sha256
        assert view.name.GetValue() == name

        view.name.ChangeValue('')
        run('register')
        assert view.reviewed is reviewed and store.snapshot().profiles == saved
        assert view.status.GetValue() == (
            'Введіть непорожню назву локального профілю до 128 символів.' if language == 'uk'
            else 'Use a nonempty local profile name of at most 128 characters.')

        host.choose_profile()
        run('toggle')
        disabled = store.snapshot().profiles
        assert len(disabled) == 1 and disabled[0].id == saved[0].id and not disabled[0].enabled
        host.choose_profile()
        run('remove')
        assert store.snapshot().profiles == () and view.profiles == ()
        assert view.list.GetSelection() == wx.NOT_FOUND


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_close_cancels_pending_verification_and_keeps_registered_profile(tmp_path, language):
    with native_engine(tmp_path, language, registered=True) as host:
        wx, view = host.wx, host.view
        saved = host.store.snapshot().profiles
        host.choose_profile()
        host.release.clear()
        host.activate(view.buttons['review'])
        pump(wx, lambda: view.session.busy)
        pump(wx, view.status.HasFocus)
        host.activate(view.buttons['close'])
        pump(wx, lambda: view.session.close_requested and view.session.cancel.is_set())
        assert not view.session.closed and view.session.busy
        host.release.set()
        pump(wx, lambda: view.session.closed and not view.session.busy)
        assert host.store.snapshot().profiles == saved

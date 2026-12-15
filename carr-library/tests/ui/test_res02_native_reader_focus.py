"""Actual Windows wx reader focus and language modal acceptance.

Synthetic source and voice descriptors only. No synthesized speech, physical
input, audible output or NVDA claim. Source-page work uses real SQLite and
the existing worker; native modal answers use explicit scheduled controls.
"""
import sys
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def native_app():
    assert sys.platform == 'win32', 'This gate requires actual Windows native wx.'
    import wx
    return wx, wx.GetApp() or wx.App(False)


def pump(wx, predicate, *, timeout=10):
    end = monotonic() + timeout
    while monotonic() < end:
        wx.YieldIfNeeded()
        if predicate():
            return
        wx.MilliSleep(10)
    raise AssertionError('The native focus/worker transition did not complete.')


def live_window(wx, app, root, language):
    from carr_library.audio.engines import Voice
    from carr_library.ui.live_reading import LiveReadingDialog
    frame = wx.Frame(None, title='Reader native focus acceptance')
    frame.ui_language = language
    app.SetTopWindow(frame)
    frame.Show()
    view = LiveReadingDialog(frame, root, 'Exact source. Український уривок 🚂.')
    view.timer.Stop()  # State-only native gate; no player is started.
    view.voice_rows = [Voice('fixture:en', 'English', ('en',), 'fixture', controls=('rate', 'pitch', 'volume')),
                       Voice('fixture:uk', 'Український', ('uk',), 'fixture', controls=('volume',))]
    view.voice.SetItems([voice.name for voice in view.voice_rows])
    view.voice.SetSelection(0)
    view._enable()
    view.dialog.Show()
    view.dialog.Raise()
    return frame, view


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_speech_controls_keep_an_enabled_keyboard_focus(tmp_path, language):
    wx, app = native_app()
    frame, view = live_window(wx, app, tmp_path, language)
    source = view.source

    def focus(control):
        control.SetFocus()
        pump(wx, control.HasFocus)

    try:
        focus(view.controls['voices'])
        view.future = object()
        view._enable()
        pump(wx, view.controls['stop'].HasFocus)
        assert not view.controls['voices'].IsEnabled()
        view.future = None
        view._enable()
        pump(wx, view.controls['read'].HasFocus)

        focus(view.controls['prepare'])
        view.session = SimpleNamespace(current=object())
        view._enable()
        pump(wx, view.controls['play'].HasFocus)
        view.playing = view.auto_advance = True
        view._enable()
        pump(wx, view.controls['pause'].HasFocus)
        view.session = None
        view.playing = view.auto_advance = False
        view._enable()
        pump(wx, view.controls['read'].HasFocus)

        focus(view.text)
        view.future = object()
        view._enable()
        assert view.text.HasFocus()
        view.future = None
        view._enable()
        assert view.text.HasFocus()

        focus(view.rate)
        view.voice.SetSelection(1)
        view._voice_controls()
        pump(wx, view.voice.HasFocus)
        assert not view.rate.IsEnabled() and not view.pitch.IsEnabled()
        assert view.volume.IsEnabled()
        assert view.text.GetValue() == view.source == source
        # A programmatic SetSelection above is not a user's wx choice.
        assert view.language.GetValue() == 'en'
        def send_choice(index):
            view.voice.SetSelection(index)
            event = wx.CommandEvent(wx.EVT_CHOICE.typeId, view.voice.GetId())
            event.SetEventObject(view.voice)
            event.SetInt(index)
            assert view.voice.GetEventHandler().ProcessEvent(event)
            wx.YieldIfNeeded()

        send_choice(1)
        assert view.language.GetValue() == view._settings().language == 'uk'
        send_choice(0)
        assert view.language.GetValue() == view._settings().language == 'en'
        view.language.SetValue('uk-UA')  # Fires real wx.EVT_TEXT on Windows.
        pump(wx, lambda: view._language_edited)
        send_choice(1)
        assert view._settings().language == 'uk-UA'
        send_choice(0)
        assert view.language.GetValue() == 'uk-UA'
        with pytest.raises(ValueError, match='does not advertise'):
            view._settings()
        assert view.voice.HasFocus()
        assert view.future is view.session is None and not view.playing
        assert view.text.GetValue() == view.source == source
    finally:
        view.future = view.session = None
        view.playing = view.auto_advance = False
        view.close()
        view.executor.shutdown(wait=True, cancel_futures=True)
        frame.Destroy()
        wx.YieldIfNeeded()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_source_worker_exposes_cancel_and_restores_exact_reading_state(tmp_path, language):
    wx, app = native_app()
    from carr_library.application import LibraryApp
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.reading_desk import ReadingDialog
    library = LibraryApp(tmp_path / 'library')
    workspace = library.create_workspace('Native reader focus')
    raw = 'First exact source.\fДругий точний уривок 🚂.'
    book = library.add_text(workspace, 'Synthetic reader source', raw)
    state = ReadingState(library.root)
    frame = wx.Frame(None, title='Reader operation focus acceptance')
    frame.ui_language = language
    app.SetTopWindow(frame)
    frame.Show()
    view = ReadingDialog(frame, ReadingDesk(library, workspace, book['edition']), state, lambda: None)
    view.dialog.Show()
    view.dialog.Raise()
    entered, release = Event(), Event()

    def blocked_start():
        entered.set()
        if not release.wait(10):
            raise TimeoutError('Native reader worker was not released.')
        return view.controller.start()

    try:
        button, _ = view.command_buttons['reader.first']
        button.SetFocus()
        pump(wx, button.HasFocus)
        view._run('Resuming source reading', blocked_start, view._page)
        assert entered.wait(5)
        pump(wx, view.cancel.HasFocus)
        assert view.busy and view.cancel.IsEnabled() and not button.IsEnabled()
        release.set()
        pump(wx, lambda: not view.busy)
        pump(wx, view.text.HasFocus)
        assert view.text.GetValue() == raw.split('\f')[0]
        remembered = state.resume(workspace, book['edition'])
        assert remembered == view.controller.current.location

        entered.clear()
        release.clear()
        button.SetFocus()
        pump(wx, button.HasFocus)
        view._run('Resuming source reading', blocked_start, view._page)
        assert entered.wait(5)
        pump(wx, view.cancel.HasFocus)
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, view.cancel.GetId())
        event.SetEventObject(view.cancel)
        assert view.cancel.GetEventHandler().ProcessEvent(event)
        assert view.cancelled.is_set()
        release.set()
        pump(wx, lambda: not view.busy)
        pump(wx, view.status.HasFocus)
        assert view.status.GetValue() == (
            'Операцію читання скасовано.' if language == 'uk' else 'Reading operation cancelled.')
        assert view.text.GetValue() == raw.split('\f')[0]
        assert state.resume(workspace, book['edition']) == remembered
        assert not view.cancel.IsEnabled() and all(button.IsEnabled() for button in view.buttons)
        assert library._selections == {}
    finally:
        release.set()
        view.close()
        view.executor.shutdown(wait=True, cancel_futures=True)
        view.dialog.Destroy()
        frame.Destroy()
        wx.YieldIfNeeded()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accept', [False, True])
def test_native_language_voice_modal_has_localized_controls_and_preserves_focus(tmp_path, language, accept):
    wx, app = native_app()
    frame, view = live_window(wx, app, tmp_path, language)
    view.language_voices = (('fixture:en', 'en'),)
    previous = view.language_voices
    constructor = wx.MultiChoiceDialog
    errors, dialogs = [], []

    def create(*args, **kwargs):
        dialog = constructor(*args, **kwargs)
        dialogs.append(dialog)
        def answer():
            try:
                assert dialog.IsModal()
                assert dialog.GetTitle() == dialog.GetName() == (
                    'Голоси для автоматичного вибору мови' if language == 'uk' else 'Automatic language voices')
                for identity, english, ukrainian in ((wx.ID_OK, 'OK', 'Гаразд'),
                                                     (wx.ID_CANCEL, 'Cancel', 'Скасувати')):
                    button = dialog.FindWindow(identity)
                    assert button.GetName() == (ukrainian if language == 'uk' else english)
                # GetSelections is the committed result, filled by the native
                # OK handler's TransferDataFromWindow, not the live checklist.
                choices = [child for child in dialog.GetChildren()
                           if isinstance(child, wx.CheckListBox)]
                assert len(choices) == 1
                checklist = choices[0]
                assert checklist.GetCount() == 2
                assert tuple(i for i in range(checklist.GetCount())
                             if checklist.IsChecked(i)) == (0,)
                checklist.Check(0, False)
                checklist.Check(1, True)
                assert tuple(i for i in range(checklist.GetCount())
                             if checklist.IsChecked(i)) == (1,)
                # Dispatch the native standard button; EndModal(ID_OK) would
                # bypass validation and the committed selection transfer.
                identity = wx.ID_OK if accept else wx.ID_CANCEL
                button = dialog.FindWindow(identity)
                event = wx.CommandEvent(wx.EVT_BUTTON.typeId, identity)
                event.SetEventObject(button)
                assert button.GetEventHandler().ProcessEvent(event)
                # EndModal requests loop exit; IsModal stays true until the
                # nested ShowModal event loop has unwound after this callback.
                assert dialog.GetReturnCode() == identity
                if accept:
                    assert tuple(dialog.GetSelections()) == (1,)
            except BaseException as exc:
                errors.append(exc)
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
        wx.CallAfter(answer)
        return dialog

    try:
        view.controls['language_voices'].SetFocus()
        pump(wx, view.controls['language_voices'].HasFocus)
        with patch.object(wx, 'MultiChoiceDialog', create):
            view.choose_language_voices()
        assert not errors, errors
        assert len(dialogs) == 1
        assert view.language_voices == ((('fixture:uk', 'uk'),) if accept else previous)
        pump(wx, view.controls['language_voices'].HasFocus)
        assert view.future is view.session is None and not view.playing
        assert view.status.GetValue()
    finally:
        view.close()
        view.executor.shutdown(wait=True, cancel_futures=True)
        frame.Destroy()
        wx.YieldIfNeeded()

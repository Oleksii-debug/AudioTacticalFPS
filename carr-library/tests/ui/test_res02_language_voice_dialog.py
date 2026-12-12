"""Automatic voice selection belongs to its still-current reader/catalog."""
from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.engines import Voice
from carr_library.ui.live_reading import LiveReadingDialog


def reader(*, selected=(1,), accepted=True, during=lambda view: None,
           on_destroy=lambda view: None, language='en'):
    view = LiveReadingDialog.__new__(LiveReadingDialog)
    view.native_alive = True
    view.parent = SimpleNamespace(ui_language=language)
    view.dialog = object()
    view.closed = view.close_pending = view.cleanup_pending = False
    view.playing = view.through_book = view.auto_advance = view.pause_requested = False
    view.future = view.session = None
    view.cancelled = Event()
    view.guard = lambda: None
    view.voice_rows = [Voice('fixture:en', 'English', ('en',), 'fixture'),
                       Voice('fixture:uk', 'Український', ('uk',), 'fixture')]
    view.language_voices = (('fixture:en', 'en'),)
    view._enable = lambda: None
    messages, focused, modal = [], [], []
    view.status = SimpleNamespace(ChangeValue=messages.append)
    view.controls = {'language_voices': SimpleNamespace(SetFocus=lambda: focused.append('language_voices'))}

    class Choice:
        def __init__(self, parent, prompt, title, labels):
            self.parent, self.prompt, self.title, self.labels = parent, prompt, title, labels
            self.destroyed = False
            self.name = None
            modal.append(self)

        def SetName(self, value):
            self.name = value

        def SetSelections(self, values):
            self.preselected = values

        def ShowModal(self):
            during(view)
            return 1 if accepted else 0

        def GetSelections(self):
            return selected

        def Destroy(self):
            self.destroyed = True
            on_destroy(view)

    view.wx = SimpleNamespace(MultiChoiceDialog=Choice, ID_OK=1)
    return view, messages, focused, modal


@pytest.mark.parametrize('selected', [(-1,), (True,), (2,), (1.0,), ('1',)])
def test_invalid_native_choice_never_selects_another_voice_or_escapes_handler(selected):
    view, messages, _, dialogs = reader(selected=selected)
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages[-1] == 'Choose valid voices from the current list.'
    assert dialogs[0].destroyed


@pytest.mark.parametrize('invalidation', ['closed', 'closing', 'cancelled', 'busy', 'session', 'catalog', 'choices', 'guard'])
def test_modal_result_cannot_replace_language_choices_after_reader_changes(invalidation):
    def change(view):
        if invalidation == 'closed':
            view.closed = True
        elif invalidation == 'closing':
            view.close_pending = True
        elif invalidation == 'cancelled':
            view.cancelled.set()
        elif invalidation == 'busy':
            view.future = object()
        elif invalidation == 'session':
            view.session = object()
        elif invalidation == 'catalog':
            view.voice_rows = [view.voice_rows[0]]
        elif invalidation == 'choices':
            view.language_voices = ()
        else:
            def expired():
                raise ValueError('The selected library changed.')
            view.guard = expired
    view, messages, focused, dialogs = reader(during=change)
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == (() if invalidation == 'choices' else before)
    assert dialogs[0].destroyed
    if invalidation in ('closed', 'closing', 'busy', 'session'):
        assert not focused


@pytest.mark.parametrize('language, message', [
    ('en', 'Automatic language voice selection cancelled. Existing language voices were kept.'),
    ('uk', 'Вибір голосів для автоматичного перемикання мови скасовано. Наявні голоси збережено.'),
])
def test_cancel_retains_routes_and_returns_focus_with_localized_status(language, message):
    view, messages, focused, dialogs = reader(accepted=False, language=language)
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages[-1] == message
    assert focused == ['language_voices']
    assert dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selected,expected', [((1,), (('fixture:uk', 'uk'),)), ((), ())])
def test_current_explicit_selection_is_applied_once_and_owns_named_modal(language, selected, expected):
    view, messages, focused, dialogs = reader(selected=selected, language=language)
    # A previous settled Stop must not prevent a fresh explicit settings action.
    view.cancelled.set()
    view.choose_language_voices()
    assert view.language_voices == expected
    assert len(dialogs) == 1 and dialogs[0].destroyed
    assert dialogs[0].name == dialogs[0].title == (
        'Голоси для автоматичного вибору мови' if language == 'uk' else 'Automatic language voices')
    assert dialogs[0].preselected == [0]
    assert focused == ['language_voices']
    assert messages and not view.cancelled.is_set()


def test_duplicate_language_keeps_the_existing_explicit_assignment():
    view, messages, _, dialogs = reader(selected=(0, 1))
    view.voice_rows[1] = Voice('fixture:en-gb', 'British English', ('en-GB',), 'fixture')
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages[-1] == 'Choose only one automatic voice for each language.'
    assert dialogs[0].destroyed


@pytest.mark.parametrize('phase', ['during', 'on_destroy'])
def test_equal_catalog_replacement_is_a_new_voice_inventory(phase):
    def replace_catalog(view):
        view.voice_rows = list(view.voice_rows)
    view, messages, focused, dialogs = reader(**{phase: replace_catalog})
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages[-1] == 'The local voice choices changed. Reopen automatic language voices.'
    assert not focused and dialogs[0].destroyed
    assert view._language_picker is None


@pytest.mark.parametrize('phase', ['during', 'on_destroy'])
def test_reentrant_language_picker_is_rejected_until_native_teardown(phase):
    calls = []

    def reenter(view):
        calls.append(True)
        if len(calls) == 1:
            view.choose_language_voices()
    view, messages, focused, dialogs = reader(**{phase: reenter})
    view.choose_language_voices()
    assert len(calls) == len(dialogs) == 1
    assert view.language_voices == (('fixture:uk', 'uk'),)
    assert len(messages) == 1 and focused == ['language_voices']
    assert dialogs[0].destroyed and view._language_picker is None
    view.choose_language_voices()
    assert len(dialogs) == 2 and dialogs[1].destroyed


@pytest.mark.parametrize('phase', ['during', 'on_destroy'])
def test_even_a_fully_settled_worker_retires_the_prior_modal(phase):
    def work(view):
        future = Future()
        future.set_result('New operation completed.')
        view.executor = SimpleNamespace(submit=lambda action: future)
        view.wx.CallAfter = lambda callback: callback()
        assert view._work(lambda: None, view._say)
        assert view.future is None
    view, messages, focused, dialogs = reader(**{phase: work})
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages == ['New operation completed.'] and not focused
    assert dialogs[0].destroyed and view._language_picker is None


def test_stop_retires_modal_even_after_cancel_is_rearmed():
    def stop(view):
        view.player = Mock()
        view.media_request = None
        view.stop()
        assert view.cancelled.is_set() and not view.cleanup_pending
        # A later admission may clear this reusable Event; the old modal
        # must still be retired, rather than becoming authorized again.
        view.cancelled.clear()
    view, messages, focused, dialogs = reader(during=stop)
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages[-1] == 'Reading stopped; the current source text is unchanged.'
    assert not focused and dialogs[0].destroyed
    assert view._language_picker is None


def test_retired_modal_exception_cannot_replace_new_operation_status():
    def work_then_fail(view):
        future = Future()
        future.set_result('New operation completed.')
        view.executor = SimpleNamespace(submit=lambda action: future)
        view.wx.CallAfter = lambda callback: callback()
        assert view._work(lambda: None, view._say)
        raise RuntimeError('Old native modal failure.')
    view, messages, focused, dialogs = reader(on_destroy=work_then_fail)
    before = view.language_voices
    view.choose_language_voices()
    assert view.language_voices == before
    assert messages == ['New operation completed.'] and not focused
    assert dialogs[0].destroyed and view._language_picker is None

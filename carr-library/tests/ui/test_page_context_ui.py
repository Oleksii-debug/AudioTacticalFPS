"""Exercise the complete modal callback code with deterministic native-control doubles."""
import sys
from types import SimpleNamespace

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.reader.context import Context, open_context
from carr_library.ui.page_context_dialog import show_page_context


IDENTITY = ('workspace', 'ref', 'revision')
SOURCE_ID = Identity(IDENTITY[0], 'edition', 'a' * 64, IDENTITY[2])
RAW = tuple(f'Оригінал & source {n}' for n in range(1, 4))
ANCHORS = tuple(make_anchor(SOURCE_ID, Locator('physical_page', n, 'iv' if n == 1 else None,
                                             n == 1), raw, 0, len(raw),
                            Metadata('Author & автор', 'Source & джерело'), text_verified=True)
                for n, raw in enumerate(RAW, 1))
CONTEXT = open_context(IDENTITY[0], ANCHORS,
                       lambda identity, loc: (identity, loc, RAW[loc.index - 1], True))


class Control:
    def __init__(self, parent, *args, label='', **kwargs):
        self.parent = parent
        self.label = args[-1] if args and isinstance(args[-1], str) else label
        self.name = self.value = ''
        self.enabled = True
        self.callback = None
        self.position = None
        parent.controls.append(self)

    def GetLabel(self): return self.label
    def SetName(self, value): self.name = value
    def ChangeValue(self, value):
        assert not self.parent.destroyed
        self.parent.mutations.append(('value', self, value))
        self.value = value
    def Enable(self, value=True):
        self.parent.mutations.append(('enabled', self, value))
        self.enabled = value
    def IsEnabled(self): return self.enabled
    def SetInsertionPoint(self, value):
        self.parent.mutations.append(('position', self, value))
        self.position = value
    def SetFocus(self):
        self.parent.mutations.append(('focus', self))
        self.parent.focus = self
    def Bind(self, event, callback): self.callback = callback
    def click(self):
        assert self.enabled
        self.callback(None)


class Sizer:
    def __init__(self, *args): pass
    def Add(self, *args): pass


@pytest.fixture
def exercise(monkeypatch):
    def run(script, *, language='en', initial=CONTEXT, dispatch='queue'):
        state = SimpleNamespace(selection=IDENTITY, jobs=[], reads=0, dialog=None,
                                selection_hook=None, load_hook=None)
        class Dialog:
            def __init__(self, parent, title, size):
                self.title, self.controls, self.focus = title, [], None
                self.escape, self.destroyed = None, False
                self.shown, self.modal = False, False
                self.mutations = []
                state.dialog = self
            def SetSizer(self, layout): pass
            def SetEscapeId(self, value): self.escape = value
            def IsModal(self): return self.modal
            def IsShown(self): return self.shown
            def ShowModal(self):
                self.shown, self.modal = True, True
                state.status, state.reader = self.controls[1], self.controls[3]
                state.previous, state.following, state.back = self.controls[4:7]
                try:
                    script(state)
                finally:
                    self.shown, self.modal = False, False
            def Destroy(self): self.destroyed = True
        wx = SimpleNamespace(Dialog=Dialog, BoxSizer=Sizer, StaticText=Control,
                             TextCtrl=Control, Button=Control)
        for name in ('VERTICAL', 'HORIZONTAL', 'ALL', 'TE_READONLY',
                     'TE_MULTILINE', 'EXPAND', 'ID_CANCEL', 'EVT_BUTTON'):
            setattr(wx, name, 1)
        monkeypatch.setitem(sys.modules, 'wx', wx)
        parent = SimpleNamespace(GetParent=lambda: SimpleNamespace(ui_language=language))
        def current_selection():
            if state.selection_hook is not None:
                state.selection_hook()
            return state.selection
        def load(*selection):
            assert selection == IDENTITY
            state.reads += 1
            if state.load_hook is not None:
                state.load_hook()
            return CONTEXT
        def run_job(title, work, done, failed):
            state.jobs.append(SimpleNamespace(title=title, work=work, done=done, failed=failed))
            if dispatch == 'refuse': return None
            if dispatch == 'raise': raise RuntimeError('dispatch failure')
            if dispatch == 'sync_failure':
                failed(RuntimeError('submission failure'))
                return None
            if dispatch == 'sync_success':
                done(work())
                return None
            return object()
        show_page_context(parent, IDENTITY, current_selection, load,
                          initial_context=initial, run_job=None if dispatch == 'direct' else run_job)
        return state
    return run


@pytest.mark.parametrize('language,title,information,text,buttons,header', [
    ('en', 'Original source context', 'Page information', 'Original page text',
     ('Previous page', 'Next page', 'Back'), 'Context page 1 of 3'),
    ('uk', 'Контекст першоджерела', 'Відомості про сторінку', 'Оригінальний текст сторінки',
     ('Попередня сторінка', 'Наступна сторінка', 'Назад'), 'Сторінка контексту 1 з 3'),
])
def test_locale_names_mnemonics_and_original_text(exercise, language, title, information, text, buttons, header):
    def check(s):
        assert s.dialog.title == title
        assert (s.status.name, s.reader.name) == (information, text)
        controls = (s.previous, s.following, s.back)
        assert tuple(c.name for c in controls) == buttons
        assert [c.label.split('&')[1][0] for c in controls] == ['P', 'N', 'B']
        assert s.dialog.escape == 1
        assert s.status.value == header + '\n' + CONTEXT.pages[0].citation
        assert s.reader.value == CONTEXT.pages[0].raw_text
        assert s.dialog.focus is s.status
    exercise(check, language=language)


@pytest.mark.parametrize('language,message', [
    ('en', 'Page verification did not start.'), ('uk', 'Перевірка сторінки не розпочалася.'),
])
def test_dispatch_refusal_is_terminal(exercise, language, message):
    def check(s):
        s.following.click()
        assert s.status.value.startswith(message)
        assert s.reader.value == ''
        assert not s.previous.enabled and not s.following.enabled
        assert s.back.enabled and s.dialog.focus is s.status
    exercise(check, language=language, dispatch='refuse')


def test_dispatch_exception_is_terminal(exercise):
    def check(s):
        s.following.click()
        assert s.status.value.startswith('Context unavailable')
        assert s.dialog.focus is s.status
    exercise(check, dispatch='raise')


def test_duplicate_success_cannot_replace_newer_page(exercise):
    def check(s):
        s.following.click()
        old = s.jobs[-1]
        old.done(old.work())
        s.following.click()
        new = s.jobs[-1]
        old.done(CONTEXT)
        assert s.reader.value == '' and not s.following.enabled
        new.done(new.work())
        old.done(CONTEXT)
        assert s.reader.value == CONTEXT.pages[2].raw_text
        assert not s.following.enabled and s.previous.enabled
    exercise(check)


def test_late_failure_cannot_clear_newer_page(exercise):
    def check(s):
        s.following.click()
        old = s.jobs[-1]
        old.done(old.work())
        s.following.click()
        new = s.jobs[-1]
        new.done(new.work())
        old.failed(RuntimeError('late'))
        assert s.reader.value == CONTEXT.pages[2].raw_text
        assert s.previous.enabled
    exercise(check)


def test_failure_then_success_does_not_resurrect_result(exercise):
    def check(s):
        s.following.click()
        job = s.jobs[-1]
        job.failed(InterruptedError('cancelled'))
        job.done(CONTEXT)
        assert s.reader.value == '' and s.status.value.startswith('Context unavailable')
    exercise(check)


def test_none_from_worker_never_reads_on_ui_thread(exercise):
    def check(s):
        s.following.click()
        s.jobs[-1].done(None)
        assert s.reads == 0
        assert s.reader.value == '' and s.status.value.startswith('Context unavailable')
    exercise(check)


@pytest.mark.parametrize('dispatch,prefix', [('sync_failure', 'Context unavailable'),
                                           ('sync_success', 'Context page 2 of 3')])
def test_synchronous_completion_not_overwritten(exercise, dispatch, prefix):
    def check(s):
        s.following.click()
        assert s.status.value.startswith(prefix)
    exercise(check, dispatch=dispatch)


def test_changed_selection_rejects_late_result(exercise):
    def check(s):
        s.following.click()
        s.selection = ('another', 'ref', 'revision')
        s.jobs[-1].done(CONTEXT)
        assert s.reader.value == '' and s.status.value.startswith('Context unavailable')
    exercise(check)


def test_callbacks_after_modal_destruction(exercise):
    state = exercise(lambda s: s.following.click())
    assert state.dialog.destroyed
    state.jobs[-1].done(CONTEXT)
    state.jobs[-1].failed(RuntimeError('late'))


def test_direct_mode_keeps_navigation_and_focus(exercise):
    def check(s):
        assert not s.previous.enabled
        s.following.click()
        s.following.click()
        assert not s.following.enabled
        assert s.reader.value == CONTEXT.pages[2].raw_text
        s.previous.click()
        assert s.reader.value == CONTEXT.pages[1].raw_text
        assert s.dialog.focus is s.status and s.status.position == 0
    exercise(check, dispatch='direct')


def test_initial_async_loading_and_localized_progress(exercise):
    def check(s):
        assert s.status.value == 'Перевірка оригінальної сторінки…'
        assert s.jobs[0].title == 'Перевірка оригінальної сторінки'
        assert not s.previous.enabled and not s.following.enabled
        s.jobs[0].done(s.jobs[0].work())
        assert s.status.value.startswith('Сторінка контексту 1 з 3')
        assert s.dialog.focus is s.status
    exercise(check, language='uk', initial=None)


def test_verified_and_unknown_printed_page_labels_preserved(exercise):
    def check(s):
        assert 'p. iv' in s.status.value
        s.following.click()
        job = s.jobs[-1]
        job.done(job.work())
        assert 'printed page unverified' in s.status.value
        assert s.reader.value == RAW[1]
    exercise(check, language='uk')


def test_changed_anchor_rejects_late_result(exercise):
    def check(s):
        s.following.click()
        s.jobs[-1].done(Context(CONTEXT.pages[1:]))
        assert s.reader.value == '' and s.status.value.startswith('Context unavailable')
    exercise(check)


def _no_native_mutation(state, action):
    before = list(state.dialog.mutations), len(state.jobs)
    action()
    assert (state.dialog.mutations, len(state.jobs)) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_hidden_modal_ignores_pending_completion(exercise, language, outcome):
    def check(s):
        s.following.click()
        job = s.jobs[-1]
        # MSW can hide on EndModal before IsModal becomes false.
        s.dialog.shown = False
        assert s.dialog.modal
        action = (lambda: job.done(CONTEXT)) if outcome == 'success' else (
            lambda: job.failed(RuntimeError('late failure')))
        _no_native_mutation(s, action)
    exercise(check, language=language)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['hidden', 'nonmodal'])
def test_queued_navigation_after_dismissal_cannot_dispatch(exercise, language, state):
    def check(s):
        if state == 'hidden':
            s.dialog.shown = False
        else:
            s.dialog.modal = False
        _no_native_mutation(s, lambda: s.following.callback(None))
    exercise(check, language=language)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['first', 'last', 'terminal'])
def test_queued_disabled_navigation_cannot_dispatch(exercise, language, boundary):
    def check(s):
        if boundary == 'first':
            button = s.previous
        elif boundary == 'last':
            for _ in range(2):
                s.following.click()
                s.jobs[-1].done(CONTEXT)
            button = s.following
        else:
            s.following.click()
            s.jobs[-1].failed(RuntimeError('verification failed'))
            button = s.following
        assert not button.enabled
        _no_native_mutation(s, lambda: button.callback(None))
    exercise(check, language=language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_selection_reentry_hiding_modal_cannot_dispatch(exercise, language):
    def check(s):
        s.selection_hook = lambda: setattr(s.dialog, 'shown', False)
        _no_native_mutation(s, lambda: s.following.click())
    exercise(check, language=language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_direct_loader_reentry_hiding_modal_cannot_publish(exercise, language):
    def check(s):
        s.load_hook = lambda: setattr(s.dialog, 'shown', False)
        _no_native_mutation(s, lambda: s.following.click())
    exercise(check, language=language, dispatch='direct')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('dispatch', ['direct', 'sync_success', 'sync_failure', 'refuse'])
def test_initial_pre_modal_settlement_retained(exercise, language, dispatch):
    def check(s):
        if dispatch in ('direct', 'sync_success'):
            assert s.reader.value == RAW[0]
            assert s.following.enabled
        else:
            assert s.reader.value == ''
            assert not s.following.enabled
        assert s.dialog.focus is s.status
    exercise(check, language=language, initial=None, dispatch=dispatch)

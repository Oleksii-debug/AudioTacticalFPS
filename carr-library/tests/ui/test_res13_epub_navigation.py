"""Synthetic EPUB section event tests, not native Windows or NVDA evidence."""
from threading import Event
from types import SimpleNamespace
import sys

import pytest
from carr_library.citations.anchors import Identity
from carr_library.reader.ebook import EbookBook, EbookChapter, EbookSection
from carr_library.ui.ebook_reader import show_ebook_reader


def fixture(monkeypatch, language, interaction, mode='deferred'):
    wx = SimpleNamespace(VERTICAL=1, HORIZONTAL=2, ALL=4, EXPAND=8, LEFT=16,
                         RIGHT=32, TE_READONLY=64, TE_MULTILINE=128,
                         ID_CANCEL=5101, EVT_CHOICE='choice', EVT_BUTTON='button')
    controls, jobs, loads = [], [], []
    wx.focus = None

    class Control:
        def __init__(self, *args, **kw):
            self.name = self.value = ''
            self.label = kw.get('label', args[2] if len(args) > 2 else '')
            self.title = kw.get('title', '')
            self.enabled = True
            self.items = []
            self.index = -1
            self.handlers = {}
            self.destroyed = False
            controls.append(self)

        def Add(self, *_): pass
        def SetName(self, v): self.name = v
        def GetLabel(self): return self.label
        def SetMinSize(self, *_): pass
        def SetSizer(self, *_): pass
        def SetEscapeId(self, v): self.escape = v
        def Enable(self, v): self.enabled = v
        def ChangeValue(self, v): self.value = v
        def SetInsertionPoint(self, v): self.insertion = v
        def SetFocus(self): wx.focus = self
        def SetItems(self, v): self.items = v
        def SetSelection(self, v): self.index = v
        def GetSelection(self): return self.index
        def Bind(self, evt, fn): self.handlers[evt] = fn
        def Destroy(self): self.destroyed = True
        def ShowModal(self): interaction(state)
        def click(self): self.handlers['button'](None)

    for name in ('Dialog', 'BoxSizer', 'StaticText', 'Choice', 'TextCtrl', 'Button'):
        setattr(wx, name, Control)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    parent = SimpleNamespace(ui_language=language, cancel_event=Event())
    book = EbookBook('lib', 'ed', 'rev', 'Назва {book}', 'Author', '', 3)
    chapters = tuple(EbookChapter(i, f'Chapter {{{i}}}', f'{i}.xhtml', i != 2)
                     for i in range(1, 4))

    def section(i):
        c = chapters[i-1]
        return EbookSection(Identity('lib', 'ed', 'a'*64, 'rev'), book.title,
            c.title, c.resource, i, 3, c.linear, f'Exact {i}: Ґанок\nEN {{raw}}',
            chapters, ('layout_not_verified',), ((1, 'Image {original}'),) if i == 2 else ())

    def load(i):
        loads.append(i)
        return section(i)

    def dispatch(title, work, done, failed):
        jobs.append((work, done, failed))
        parent.cancel_event.clear()
        if mode == 'refuse': return None
        if mode == 'raise': raise RuntimeError('start failed')
        if mode == 'sync_failure':
            failed(RuntimeError('start failed'))
            return None
        if mode == 'sync_success':
            done(work())
            return None
        return object()

    state = SimpleNamespace(wx=wx, controls=controls, jobs=jobs, loads=loads, parent=parent,
                            section=section, current=True)
    state.named = lambda en, uk: next(c for c in controls if c.name == (uk if language == 'uk' else en))
    # Use captions for pre-patch controls too; they lacked explicit button names.
    state.button = lambda key: next(c for c in controls if c.label.startswith('&'+key) or c.label.endswith('(&'+key+')'))
    state.status = lambda: state.named('Section information', 'Відомості про розділ')
    state.text = lambda: state.named('Extracted section text — unverified', 'Вилучений текст розділу — не перевірено')
    state.alt = lambda: state.named('Authored image descriptions — separate from quotation text', 'Авторські описи зображень — окремо від тексту цитати')
    show_ebook_reader(parent, book, lambda: state.current, load, dispatch, section(1))
    assert controls[0].destroyed
    return state


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_locale_and_source_identity(monkeypatch, language):
    def interact(s):
        assert s.controls[0].title == ('Читати книжку EPUB' if language == 'uk' else 'Read EPUB book')
        assert s.controls[0].escape == 5101
        assert s.text().value == s.section(1).raw_text
        assert s.wx.focus is s.status()
        for key in 'PNBC':
            button = s.button(key)
            assert button.name and '&' not in button.name
        s.button('N').click()
        assert s.text().value == '' and s.alt().value == ''
        work, done, _ = s.jobs[-1]
        done(work())
        assert s.text().value == s.section(2).raw_text
        assert s.alt().value == ('Зображення 1: Image {original}' if language == 'uk' else 'Image 1: Image {original}')
        assert 'Chapter {2}' in s.status().value
        assert ('Друковані сторінки невідомі' if language == 'uk' else 'Printed pages are unknown') in s.status().value
        assert ('додатковий' if language == 'uk' else 'supplementary') in s.named('EPUB section','Розділ EPUB').items[1]
        assert s.parent.ui_language == language
    fixture(monkeypatch, language, interact)


@pytest.mark.parametrize('mode', ['refuse', 'raise', 'sync_failure'])
def test_failed_submission_settles_and_keeps_back(monkeypatch, mode):
    def interact(s):
        s.button('N').click()
        assert 'Loading the selected' not in s.status().value
        assert s.wx.focus is s.status()
        assert not s.button('N').enabled and not s.button('P').enabled
        assert s.button('B').enabled
        assert s.text().value == ''
        _, done, _ = s.jobs[0]
        done(s.section(2))
        assert s.text().value == ''
    fixture(monkeypatch, 'en', interact, mode)


def test_sync_completion_not_misclassified_as_refusal(monkeypatch):
    def interact(s):
        s.button('N').click()
        assert s.text().value == s.section(2).raw_text
        assert s.button('N').enabled
    fixture(monkeypatch, 'en', interact, 'sync_success')


@pytest.mark.parametrize('late', ['success', 'failure'])
def test_old_callbacks_cannot_settle_new_navigation(monkeypatch, late):
    def interact(s):
        s.button('N').click()
        work, done, failed = s.jobs[0]
        done(work())
        s.button('N').click()
        work2, done2, _ = s.jobs[1]
        if late == 'success': done(s.section(2))
        else: failed(RuntimeError('late'))
        assert s.text().value == ''
        assert not s.button('N').enabled
        done2(work2())
        assert s.text().value == s.section(3).raw_text
        assert not s.button('N').enabled and s.button('P').enabled
    fixture(monkeypatch, 'en', interact)


@pytest.mark.parametrize('callback', ['done','failed'])
def test_cancelled_navigation_never_publishes_text(monkeypatch, callback):
    def interact(s):
        s.button('N').click()
        work, done, failed = s.jobs[0]
        s.button('C').click()
        assert s.parent.cancel_event.is_set()
        assert 'Cancellation requested' in s.status().value
        assert s.button('B').enabled and not s.button('C').enabled
        if callback == 'done': done(s.section(2))
        else: failed(InterruptedError())
        assert s.text().value == '' and 'Loading cancelled' in s.status().value
        assert s.wx.focus is s.status()
    fixture(monkeypatch, 'en', interact)


def test_cancel_before_worker_starts(monkeypatch):
    def interact(s):
        s.button('N').click()
        work, _, _ = s.jobs[0]
        s.button('C').click()
        with pytest.raises(InterruptedError): work()
        assert s.loads == []
    fixture(monkeypatch, 'en', interact)


def test_late_worker_after_dismissal_is_not_started(monkeypatch):
    state = fixture(monkeypatch, 'en', lambda s: s.button('N').click())
    work, done, failed = state.jobs[0]
    with pytest.raises(InterruptedError): work()
    done(state.section(2)); failed(RuntimeError('late'))
    assert state.loads == [] and state.text().value == ''


def test_scope_change_rejects_result(monkeypatch):
    def interact(s):
        s.button('N').click()
        _, done, _ = s.jobs[0]
        s.current = False
        done(s.section(2))
        assert s.text().value == '' and not s.button('N').enabled
        assert 'unavailable' in s.status().value
    fixture(monkeypatch, 'en', interact)

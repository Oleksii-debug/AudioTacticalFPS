"""Retained source context and modal dismissal at native presentation boundaries."""
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.reader.context import Context
from carr_library.ui.page_context_dialog import show_page_context


TEXT = 'Railway & canal context. Український оригінал.\fRailway on the second segment. Другий сегмент.'


def load_retained(root, workspace):
    app = LibraryApp(root)
    hits = sorted(app.search(workspace, 'Railway'), key=lambda hit: hit.page)
    assert len(hits) == 2 and hits[0].revision == hits[1].revision
    identity = (workspace, hits[0].ref, hits[0].revision)

    def load(*selected):
        assert selected == identity
        # Each page is independently read from the ordinary source service.
        return Context(tuple(app.context(workspace, hit.ref, hit.revision).pages[0] for hit in hits))

    return identity, load


def exercise(monkeypatch, language, identity, load, script):
    state = SimpleNamespace(selection=identity, jobs=[], mutations=[], hook=None)

    class Control:
        def __init__(self, parent, *args, **kwargs):
            self.index = len(parent.controls)
            self.value, self.enabled, self.callback = '', True, None
            parent.controls.append(self)

        def SetName(self, value): pass
        def Bind(self, event, callback): self.callback = callback
        def IsEnabled(self): return self.enabled
        def ChangeValue(self, value):
            self.value = value
            self.mutate('value')
        def Enable(self, value):
            self.enabled = value
            self.mutate('enable')
        def SetInsertionPoint(self, value): self.mutate('caret')
        def SetFocus(self): self.mutate('focus')
        def mutate(self, action):
            state.mutations.append((self.index, action, state.dialog.shown))
            if state.hook is not None:
                state.hook(self.index, action)

    class Dialog:
        def __init__(self, *args, **kwargs):
            state.dialog = self
            self.controls, self.shown, self.modal = [], False, False
            self.destroyed = False
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): pass
        def IsShown(self): return self.shown
        def IsModal(self): return self.modal
        def ShowModal(self):
            self.shown = self.modal = True
            state.status, state.reader = self.controls[1], self.controls[3]
            state.previous, state.following = self.controls[4:6]
            try:
                script(state)
            finally:
                self.shown = self.modal = False
        def Destroy(self): self.destroyed = True

    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args): pass

    wx = SimpleNamespace(Dialog=Dialog, BoxSizer=Sizer, StaticText=Control,
                         TextCtrl=Control, Button=Control)
    for key in ('VERTICAL', 'HORIZONTAL', 'ALL', 'TE_READONLY', 'TE_MULTILINE',
                'EXPAND', 'ID_CANCEL', 'EVT_BUTTON'):
        setattr(wx, key, 1)
    monkeypatch.setitem(sys.modules, 'wx', wx)

    def run_job(title, work, done, failed):
        state.jobs.append(SimpleNamespace(work=work, done=done, failed=failed))
        return object()

    parent = SimpleNamespace(ui_language=language)
    initial = load(*identity)
    show_page_context(parent, identity, lambda: state.selection, load,
                      initial_context=initial, run_job=run_job)
    assert state.dialog.destroyed
    return state


def check_navigation(monkeypatch, language, root, workspace, boundary):
    identity, load = load_retained(root, workspace)
    original = load(*identity)
    assert [page.raw_text for page in original.pages] == TEXT.split('\f')
    triggers = {'loading_disable': (4, 'enable'), 'loading_status': (1, 'value'),
                'success_header': (1, 'value'), 'success_text': (3, 'value'),
                'failure_clear': (3, 'value')}

    def normal(s):
        assert s.reader.value == original.pages[0].raw_text
        s.following.callback(None)
        job, = s.jobs
        job.done(job.work())
        assert s.reader.value == original.pages[1].raw_text
        assert s.previous.enabled and not s.following.enabled
        assert s.mutations[-1] == (1, 'focus', True)

    def interrupted(s):
        assert s.reader.value == original.pages[0].raw_text
        if not boundary.startswith('loading_'):
            s.following.callback(None)
            job, = s.jobs
            result = job.work()
            if boundary == 'failure_clear':
                s.selection = None
        closed = []

        def hide(index, action):
            if (index, action) == triggers[boundary] and not closed:
                closed.append(len(s.mutations))
                # Windows can hide the dialog before IsModal becomes false.
                s.dialog.shown = False

        s.hook = hide
        if boundary.startswith('loading_'):
            s.following.callback(None)
            assert not s.jobs
        else:
            job.done(result)
        assert closed and s.dialog.modal and not s.dialog.shown
        assert s.mutations[closed[0]:] == []
        # A queued completion/navigation after dismissal may not revive it.
        before = list(s.mutations)
        if not boundary.startswith('loading_'):
            job.done(result)
            job.failed(RuntimeError('late completion'))
        s.following.callback(None)
        assert s.mutations == before

    if boundary != 'normal':
        exercise(monkeypatch, language, identity, load, interrupted)
    # Explicitly reopen the same retained source after dismissal.
    identity, load = load_retained(root, workspace)
    exercise(monkeypatch, language, identity, load, normal)
    assert load(*identity) == original


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['loading_disable', 'loading_status', 'success_header',
                                      'success_text', 'failure_clear', 'normal'])
def test_context_modal_dismissal_stops_native_updates_and_allows_reopen(tmp_path, monkeypatch, language, boundary):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Retained source library')
    imported = app.add_text(workspace, 'A retained source', TEXT)
    assert imported['state'] == 'complete'
    original = app.assets.resolve(imported['asset']).read_bytes()
    assert original == TEXT.encode('utf-8')
    check_navigation(monkeypatch, language, app.root, workspace, boundary)
    assert LibraryApp(app.root).assets.resolve(imported['asset']).read_bytes() == original

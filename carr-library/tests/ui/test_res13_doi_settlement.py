"""Independent exact-source method tests; synthetic UI and host, not Windows/NVDA."""
import ast
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest


class Control:
    def __init__(self, value=None):
        self.value = value
        self.items = []
        self.index = -1
        self.fail = None
        self.hook = None

    def _effect(self, name):
        if self.fail == name:
            raise RuntimeError('synthetic native projection error: ' + name)
        if self.hook is not None:
            self.hook(name)

    def GetValue(self):
        return self.value

    def SetValue(self, value):
        self._effect('SetValue')
        self.value = value

    def Set(self, items):
        self._effect('Set')
        self.items = list(items)
        self.index = -1

    def SetSelection(self, index):
        self._effect('SetSelection')
        self.index = index

    def SetFocus(self):
        self._effect('SetFocus')


@pytest.fixture
def methods():
    path = Path(os.environ.get('RES13_DOI_SOURCE', Path(__file__).resolve().parents[2]
                              / 'src/carr_library/ui/acquisition_dialog.py'))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == 'AcquisitionDialog')
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                and node.name in ('_start', 'lookup')]
    assert len(cls.body) == 2
    ns = dict(wx=SimpleNamespace(ID_CANCEL=42), PROVIDERS=(('crossref', 'Crossref'),
              ('unpaywall', 'Unpaywall')), metadata_text=lambda p, tr=None: p.text,
              _set_complete=lambda control, text: control.SetValue(text))
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), 'exec'), ns)
    return ns['AcquisitionDialog']


@pytest.fixture
def form(methods):
    class Form(methods):
        def __init__(self):
            self.frame = SimpleNamespace(working=False, cancel_event=Event())
            self.frame.run_job = self.queue
            self._request = self._generation = 0
            self.pending = self._network_job = self._closed = self._close_when_idle = False
            self._online_allowed = True
            self._tr = lambda message, **values: message.format(**values) if values else message
            self.changed = False
            self.same_host = True
            self.messages = []
            self.jobs = []
            self.modal = []
            self.workspace = 'w'
            self.preview = None
            self.online = Control(True)
            self.doi = Control('10.1234/uk')
            self.email = Control('')
            self.providers = dict(crossref=Control(True), unpaywall=Control(False))
            self.metadata_preview = Control('')
            self.sources = Control()
            self.source_preview = Control('')
            self.tabs = Control()
            self.status = Control('')
            self.rights = Control(False)
            self.response = SimpleNamespace(workspace='w', text='Пропозиція — Ž',
                sources=[SimpleNamespace(provider='crossref', format='pdf', host='example.test')])
            self.library = SimpleNamespace(lookup_doi=lambda *a, **k: self.response)

        def queue(self, title, work, done, failed):
            self.frame.working = True
            self.jobs.append((work, done, failed))

        def _available(self):
            return not self.pending and not self._closed and self.same_host

        def _same_host(self):
            return self.same_host

        def _enabled(self):
            pass

        def _message(self, value):
            self.messages.append(value)
            self.status.value = value

        def _clear_preview(self):
            self.preview = None
            self.metadata_preview.SetValue('')
            self.sources.Set([])
            self.source_preview.SetValue('')
            self.rights.SetValue(False)

        def on_source_changed(self):
            self.source_preview.SetValue('Source details')

        def EndModal(self, value):
            self.modal.append(value)

    return Form()


@pytest.mark.parametrize('mutation', [False, True])
@pytest.mark.parametrize('network', [False, True])
@pytest.mark.parametrize('first', ['done', 'failed'])
@pytest.mark.parametrize('second', ['done', 'failed'])
def test_first_terminal_callback_is_authoritative(form, mutation, network, first, second):
    completed = []
    assert form._start('Job', lambda cancelled: 'real', completed.append,
                       mutation=mutation, network=network)
    work, done, failed = form.jobs[0]
    assert work() == 'real'
    form.frame.working = False
    callbacks = {'done': lambda: done('real'), 'failed': lambda: failed(ValueError('error'))}
    callbacks[first]()
    snapshot = (list(completed), list(form.messages), form.changed, form.pending, form._network_job)
    callbacks[second]()
    assert (completed, form.messages, form.changed, form.pending, form._network_job) == snapshot
    assert completed == (['real'] if first == 'done' else [])
    assert form.changed == (mutation and first == 'done')


@pytest.mark.parametrize('mutation', [False, True])
@pytest.mark.parametrize('network', [False, True])
@pytest.mark.parametrize('late', ['done', 'failed', 'work'])
def test_rejected_dispatch_cannot_be_revived(form, mutation, network, late):
    calls = []
    def rejected(title, work, done, failed):
        form.jobs.append((work, done, failed))
    form.frame.run_job = rejected
    assert form._start('Job', lambda cancelled: calls.append('work'), calls.append,
                       mutation=mutation, network=network)
    work, done, failed = form.jobs[0]
    snapshot = list(form.messages)
    if late == 'done':
        done('late')
    elif late == 'failed':
        failed(ValueError('late'))
    else:
        with pytest.raises(InterruptedError):
            work()
    assert form.messages == snapshot and calls == []
    assert not form.changed and not form.pending


@pytest.mark.parametrize('mutation', [False, True])
@pytest.mark.parametrize('network', [False, True])
def test_sync_success_then_dispatch_exception_retains_result(form, mutation, network):
    calls = []
    def dispatch(title, work, done, failed):
        done(work())
        raise RuntimeError('late dispatch exception')
    form.frame.run_job = dispatch
    assert form._start('Job', lambda cancelled: 'saved', calls.append,
                       mutation=mutation, network=network)
    assert calls == ['saved'] and not form.pending
    assert not any('late dispatch' in message for message in form.messages)


@pytest.mark.parametrize('target,method', [('sources', 'Set'), ('sources', 'SetSelection'),
    ('source_preview', 'SetValue'), ('tabs', 'SetSelection'), ('status', 'SetValue'),
    ('metadata_preview', 'SetFocus')])
def test_partial_projection_never_authorizes_preview(form, target, method):
    assert form.lookup()
    work, done, failed = form.jobs[0]
    value = work()
    getattr(form, target).fail = method
    form.frame.working = False
    done(value)
    assert form.preview is None
    assert not form.pending
    assert 'could not be displayed' in form.messages[-1]


@pytest.mark.parametrize('target,method', [('metadata_preview', 'SetValue'), ('sources', 'Set'),
    ('sources', 'SetSelection'), ('tabs', 'SetSelection'), ('status', 'SetValue'),
    ('metadata_preview', 'SetFocus')])
@pytest.mark.parametrize('change', ['generation', 'host'])
def test_context_change_during_projection_invalidates_preview(form, target, method, change):
    assert form.lookup()
    work, done, failed = form.jobs[0]
    value = work()
    def changed(name):
        if name != method:
            return
        if change == 'generation':
            form._generation += 1
        else:
            form.same_host = False
    getattr(form, target).hook = changed
    form.frame.working = False
    done(value)
    assert form.preview is None and not form.pending
    assert 'could not be displayed' in form.messages[-1]


@pytest.mark.parametrize('sources', [True, False])
def test_complete_projection_preserves_data(form, sources):
    if not sources:
        form.response.sources = []
    assert form.lookup()
    work, done, failed = form.jobs[0]
    value = work()
    form.frame.working = False
    done(value)
    assert form.preview is value and form.metadata_preview.value == value.text
    assert not form.pending and 'Complete DOI proposal' in form.status.value

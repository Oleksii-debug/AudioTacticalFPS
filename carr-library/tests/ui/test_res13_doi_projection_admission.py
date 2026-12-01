"""Exercise production completion admission and control availability during reentry."""
import ast
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from test_res13_doi_settlement import Control


@pytest.fixture
def form():
    path = Path(os.environ.get('RES13_DOI_SOURCE', Path(__file__).resolve().parents[2]
                              / 'src/carr_library/ui/acquisition_dialog.py'))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == 'AcquisitionDialog')
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                and node.name in ('_start', '_available', '_enabled')]
    assert len(cls.body) == 3
    ns = dict(wx=SimpleNamespace(ID_CANCEL=42), _downloadable=lambda source: source is not None)
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), 'exec'), ns)

    class NativeControl(Control):
        def Enable(self, value):
            self.enabled = bool(value)

    class Form(ns['AcquisitionDialog']):
        def __init__(self):
            self.frame = SimpleNamespace(working=False, busy=False, cancel_event=Event())
            self.frame.run_job = self.queue
            self._request = self._generation = 0
            self.pending = self._network_job = self._closed = self._close_when_idle = False
            self._presenting = False
            self._online_allowed = True
            self.changed = False
            self.messages, self.jobs, self.modal = [], [], []
            self.preview = self.selected_metadata = self.source = object()
            self._applied_token = None
            self.providers = dict(unpaywall=NativeControl(True))
            for name in ('doi', 'collection', 'sources', 'email', 'online', 'lookup_button',
                         'save_button', 'apply_button', 'rights', 'download_button',
                         'cancel_button', 'close_button'):
                setattr(self, name, NativeControl(True))

        def queue(self, title, work, done, failed):
            self.frame.working = True
            self.jobs.append((work, done, failed))

        def _same_host(self):
            return True

        def _message(self, value):
            self.messages.append(value)

        def _selected_source(self, *, required=False):
            return self.source

        def EndModal(self, value):
            self.modal.append(value)

    return Form()


@pytest.mark.parametrize('network', [False, True])
@pytest.mark.parametrize('mutation', [False, True])
@pytest.mark.parametrize('raises', [False, True])
def test_completion_blocks_reentrant_actions_until_projection_returns(form, network, mutation, raises):
    observations = []
    def render(value):
        form._enabled()
        observations.append((form._available(), form.lookup_button.enabled,
            form.save_button.enabled, form.apply_button.enabled, form.download_button.enabled))
        if raises:
            raise RuntimeError('synthetic projection fault')
    assert form._start('Job', lambda cancelled: 'value', render, network=network, mutation=mutation)
    work, done, failed = form.jobs[0]
    value = work()
    form.frame.working = False
    done(value)
    assert observations == [(False, False, False, False, False)]
    assert form._available() and not form._presenting
    assert all(getattr(form, name).enabled for name in ('lookup_button', 'save_button',
        'apply_button', 'download_button'))
    assert form.changed == mutation
    assert any('could not be displayed' in message for message in form.messages) == raises


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_error_or_success_presentation_cannot_start_second_job(form, terminal):
    attempts = []
    original = form._message
    def message(value):
        original(value)
        if 'was not completed' in value:
            attempts.append(form._start('nested', lambda c: None, lambda r: None))
    form._message = message
    def render(value):
        attempts.append(form._start('nested', lambda c: None, lambda r: None))
    assert form._start('Job', lambda cancelled: 'value', render)
    work, done, failed = form.jobs[0]
    form.frame.working = False
    if terminal == 'done':
        done(work())
    else:
        failed(RuntimeError('synthetic failure'))
    assert attempts == [False] and len(form.jobs) == 1
    assert form._available()

"""Drive actual dialog handlers with controlled widget presentation only.

These are source contracts; native keyboard, UIA/MSAA and NVDA are separately
qualified. Durable requests, journals, estimates and file publication are real.
"""
import json
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace as N

import pytest

from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest
from carr_library.provider_history import ProviderHistory
from carr_library.provider_preferences import ProviderPreferenceStore
from carr_library.provider_jobs import MISSING_PROGRESS, ProviderJobs, ProviderStep
from carr_library.ui import provider_jobs_dialog as jobs_ui, provider_history_dialog as history_ui
from carr_library.ui.provider_job_labels import UK
from carr_library.ui.studio_dialog_language import accessible_caption


class Vault:
    def __init__(self): self.values = {}
    def put(self, ref, binding, secret): self.values[ref, binding] = secret
    def get(self, ref, binding): return self.values[ref, binding]
    def delete(self, ref, binding): self.values.pop((ref, binding), None)


@pytest.fixture
def view(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    vault, calls = Vault(), []
    store = ProfileStore(root / 'api-connections.json', vault)
    local = store.save(ProviderProfile('local', 'Owned local', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'local-fixture', ('llm',), local=True))
    remote = store.save(ProviderProfile('remote', 'Owned remote', 'openai-compatible',
        'https://example.invalid/v1', 'remote-fixture', ('llm',)), secret='synthetic-key')
    class Transport:
        fail = False
        before_upload = None
        after_response = None
        def post(self, profile, route, body, headers, **options):
            if self.before_upload is not None:
                self.before_upload()
                options['cancelled']()
            calls.append((profile, json.loads(body)))
            if self.fail:
                raise TimeoutError('controlled uncertainty')
            if self.after_response is not None:
                self.after_response()
            return b'{"choices":[{"finish_reason":"stop","message":{"content":"retained synthetic result"}}]}'
    transport = Transport()
    gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault, transport=transport)
    service = ProviderJobs(root, store=store, gateway=gateway)
    preferences = ProviderPreferenceStore(root, store)
    monkeypatch.setattr(jobs_ui, 'ProviderJobs', lambda root: service)
    monkeypatch.setattr(history_ui, 'ProviderHistory', lambda root: service.history)
    def open_view(language, inspect, *, history=False, choices=(), texts=(), files=(), decisions=(), picker=None,
                  defer_destroy=False, before_decision=None, before_queued=None, project='library'):
        wx = ModuleType('wx')
        constants = ('VERTICAL', 'HORIZONTAL', 'ALL', 'LEFT', 'EXPAND', 'TE_MULTILINE', 'TE_READONLY',
            'TE_PASSWORD', 'ID_CLOSE', 'ID_OK', 'ID_CANCEL', 'EVT_BUTTON', 'EVT_LISTBOX', 'YES', 'NO',
            'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'OK', 'CANCEL', 'FD_SAVE', 'FD_OPEN',
            'FD_FILE_MUST_EXIST', 'FD_MULTIPLE', 'EVT_WINDOW_DESTROY')
        for index, key in enumerate(constants): setattr(wx, key, 1 << index)
        widgets, queued, questions, reports, pending_destroy = [], [], [], [], []
        selections, answers, filenames, approvals = list(choices), list(texts), list(files), list(decisions)
        class Widget:
            def __init__(self, parent=None, *args, **kw):
                self.parent, self.title = parent, kw.get('title', '')
                self.name, self.label, self.value = '', kw.get('label', args[1] if len(args) > 1 else ''), kw.get('value', '')
                self.items, self.selection, self.enabled, self.destroyed = list(kw.get('choices', [])), -1, True, False
                self.bindings = {}
                self.identifier = 1000 + len(widgets)
                widgets.append(self)
            def SetName(self, x): self.name = x
            def SetSelection(self, x): self.selection = x
            def GetSelection(self): return self.selection
            def SetItems(self, x): self.items = list(x)
            def SetValue(self, x): self.value = x
            def ChangeValue(self, x): self.value = x
            def GetValue(self): return self.value
            def SetFocus(self): self.focused = True
            def Enable(self, x): self.enabled = x
            def Bind(self, event, callback, id=None): self.bindings[event if id is None else (event, id)] = callback
            def GetId(self): return self.identifier
            def SetSizer(self, x): pass
            def SetEscapeId(self, x): self.escape = x
            def Add(self, *args): pass
            def EndModal(self, x): self.result = x
            def finish_destroy(self):
                callback = self.bindings.get((wx.EVT_WINDOW_DESTROY, self.identifier))
                if callback is not None:
                    callback(N(GetId=lambda: self.identifier + 1, Skip=lambda: None))
                    assert not queued, 'A child destruction released the owner handoff.'
                    callback(N(GetId=lambda: self.identifier, Skip=lambda: None))
                    callback(N(GetId=lambda: self.identifier, Skip=lambda: None))
                    assert len(queued) == 1, 'The same owner queued the handoff more than once.'
                self.destroyed = True
            def Destroy(self):
                if defer_destroy and self.parent is frame:
                    pending_destroy.append(self)
                else:
                    self.finish_destroy()
            def ShowModal(self):
                inspect(N(dialog=self, wx=wx, find=find, click=click, widgets=widgets,
                          questions=questions, queued=queued, frame=frame, service=service))
                # Exercise the real wx ordering: queued work may drain before
                # the outer caller destroys its dialog. There must be none yet.
                assert not queued
                return wx.ID_CLOSE
        class TextEntry(Widget):
            def __init__(self, parent, label, title, value='', **kw):
                super().__init__(parent, title=title, value=value)
            def ShowModal(self):
                self.value = answers.pop(0)
                return wx.ID_OK if self.value is not None else wx.ID_CANCEL
        class ChoiceDialog(Widget):
            def __init__(self, parent, label, title, items):
                super().__init__(parent, title=title, choices=items)
            def ShowModal(self):
                self.selection = selections.pop(0)
                return wx.ID_OK if self.selection is not None else wx.ID_CANCEL
        class FileDialog(Widget):
            def ShowModal(self):
                self.path = filenames.pop(0)
                return wx.ID_OK if self.path is not None else wx.ID_CANCEL
            def GetPath(self): return str(self.path)
            def GetPaths(self): return [str(self.path)]
        for name in ('Dialog', 'ListBox', 'TextCtrl', 'StaticText', 'Button', 'Choice', 'BoxSizer', 'WrapSizer'):
            setattr(wx, name, Widget)
        wx.TextEntryDialog, wx.SingleChoiceDialog, wx.FileDialog = TextEntry, ChoiceDialog, FileDialog
        def question(message, title, style, parent):
            questions.append((message, title, style, parent))
            assert style & wx.NO_DEFAULT
            if before_decision is not None:
                before_decision()
            return wx.YES if approvals.pop(0) else wx.NO
        wx.MessageBox = question
        wx.CallAfter = lambda callback: queued.append(callback)
        def find(key):
            caption = accessible_caption(UK.get(key, key) if language == 'uk' else key)
            return next(w for w in widgets if w.name == caption)
        def click(key):
            widget = find(key)
            assert widget.enabled
            widget.bindings[wx.EVT_BUTTON](None)
        frame = N(library=N(root=root), cancel_event=Event(), _closing=False,
                  ui_language=language, report=reports.append)
        def run_job(label, work, done):
            assert next(w for w in widgets if w.parent is frame).destroyed
            done(work())
        frame.run_job = run_job
        monkeypatch.setitem(__import__('sys').modules, 'wx', wx)
        if history:
            history_ui.show_provider_history(frame)
        else:
            jobs_ui.show_provider_jobs(frame, prepare_request=picker, preference_store=preferences, project=project)
        if pending_destroy:
            assert not queued, 'A still-live native owner released its handoff.'
            for widget in pending_destroy:
                widget.finish_destroy()
        if before_queued is not None:
            before_queued(frame)
        while queued: queued.pop(0)()
        assert not selections and not answers and not filenames and not approvals
        return N(widgets=widgets, questions=questions, reports=reports)
    return N(open=open_view, service=service, transport=transport, calls=calls, local=local,
             remote=remote, gateway=gateway, root=root, output=tmp_path / 'exported.txt', preferences=preferences)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('defer_destroy', [False, True])
def test_actual_job_handlers_review_entire_hybrid_and_default_no_then_dispatch_after_destroy(view, language, defer_destroy):
    def inspect(v):
        assert not view.calls and not view.service.summaries()
        v.dialog.mode.SetSelection(2)
        v.click('&Add step')
        v.click('&Add step')
        v.click('Re&view and run')
        assert not view.calls and not view.service.summaries()
        v.click('Re&view and run')
        assert len(view.service.summaries()) == 1 and not view.calls
        message = v.questions[-1][0]
        assert 'Owned local' in message and 'Owned remote' in message and '0.000100' in message
        assert v.find('Plan details').value in message
        assert not v.queued
    result = view.open(language, inspect, choices=(0, 0, 1, 0), texts=('Local exact task', 'Remote exact task', '0.000100'),
        files=(view.output.parent / 'local.txt', view.output.parent / 'remote.txt'), decisions=(False, True),
        defer_destroy=defer_destroy)
    assert len(view.calls) == 2 and view.service.summaries()[0]['status'] == 'complete'
    assert [row[1]['messages'][0]['content'] for row in view.calls] == ['Local exact task', 'Remote exact task']
    assert result.reports and ('завершено' if language == 'uk' else 'completed') in result.reports[-1]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_history_default_no_reconciliation_preserves_uncertainty_until_exact_confirmation(view, language):
    request = ProviderRequest('llm', 'controlled uncertain task')
    approval = JobApproval('uncertain-job', view.remote.fingerprint, (request.fingerprint(view.remote),),
                           budget_micros=100, mode='APPROVED_REMOTE')
    view.transport.fail = True
    with pytest.raises(ValueError):
        view.service.history.perform(view.gateway, view.remote, request, approval=approval,
            operation_id='uncertain-operation', estimated_micros=100, output=view.output)
    def inspect(v):
        assert v.find('Confirm &no charge').enabled
        assert v.find('Operation details').name
        v.click('Confirm &no charge')
        assert view.gateway.ledger.report('uncertain-job')[0]['state'] == 'uncertain'
        v.click('Confirm &no charge')
        assert view.gateway.ledger.report('uncertain-job')[0]['state'] == 'reconciled_no_charge'
        assert not v.find('Confirm &no charge').enabled
        assert ('нічого не надсилалося' if language == 'uk' else 'no request was sent') in v.find('Operation details').value
    view.open(language, inspect, history=True, decisions=(False, True))
    assert len(view.calls) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_history_is_accessible_and_has_no_spending_actions(view, language):
    def inspect(v):
        assert not v.find('&Export retained result').enabled
        assert not v.find('Confirm &no charge').enabled
        assert ('ще не записано' if language == 'uk' else 'have been recorded') in v.find('Operation details').value
        assert v.dialog.escape == v.wx.ID_CLOSE
    view.open(language, inspect, history=True)
    assert not view.calls


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_uncertain_resume_runs_real_worker_and_preserves_localized_refusal(view, language):
    review = view.service.review((ProviderStep(view.local, ProviderRequest('llm', 'uncertain exact task'),
                                              view.output, 0),), mode='LOCAL_ONLY')
    job = view.service.submit(review, approved=True)
    view.transport.fail = True
    with pytest.raises(ValueError):
        view.service.run(job, approved=True, expected_plan_sha256=review.fingerprint)
    view.transport.fail = False
    def inspect(v):
        v.dialog.saved_list.SetSelection(next(i for i, row in enumerate(v.dialog.saved) if row['id'] == job))
        v.click('Review and &continue')
    with pytest.raises(ProviderError) as error:
        view.open(language, inspect, decisions=(True,), defer_destroy=True)
    expected = 'A previous step has an unresolved or reconciled request. Review its history; no request was repeated.'
    assert str(error.value) == (UK[expected] if language == 'uk' else expected)
    assert len(view.calls) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_missing_progress_plan_remains_visible_but_resume_creates_no_authority(view, language):
    review = view.service.review((ProviderStep(view.local, ProviderRequest('llm', 'selected input'),
                                              view.output, 0),), mode='LOCAL_ONLY')
    job = view.service.submit(review, approved=True)
    state = view.service.folder / (job + '.state.json')
    state.unlink()
    plan = view.service.folder / (job + '.plan.json')
    before = plan.read_bytes()
    expected = UK[MISSING_PROGRESS] if language == 'uk' else MISSING_PROGRESS
    def inspect(v):
        assert len(v.dialog.saved) == 1 and v.dialog.saved[0]['state_available'] is False
        assert ('невідомо' if language == 'uk' else 'unknown') in v.dialog.saved_list.items[0]
        v.dialog.describe_saved()
        assert expected in v.dialog.details.value
        v.click('Review and &continue')
        assert v.dialog.details.value == expected
        assert not v.questions and not v.queued
    view.open(language, inspect)
    assert not state.exists() and plan.read_bytes() == before and not view.calls


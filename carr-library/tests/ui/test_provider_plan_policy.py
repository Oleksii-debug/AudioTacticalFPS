"""Finite native-dialog handlers bind the sole current project policy.

Controlled widgets exercise real handlers, ledger and retention. They are
source tests; actual keyboard/NVDA is provided by the existing native journey.
"""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from carr_library.provider_preferences import ProviderPreferences
from carr_library.providers import ProviderError
from tests.ui.test_provider_jobs_dialog import view


def change_preferences(view):
    current = view.preferences.load('owned-project')
    view.preferences.save(ProviderPreferences(mode='LOCAL_ONLY'), project='owned-project',
                          expected_token=current.token)


def add_and_approve(v):
    v.click('&Add step')
    v.click('Re&view and run')


@pytest.mark.parametrize('boundary', ['confirmation', 'queued', 'upload'])
def test_changed_project_policy_never_uses_saved_task_authority(view, boundary):
    options = dict(choices=(0, 0), texts=('Exact selected input',), files=(view.output,),
                   decisions=(True,), project='owned-project', defer_destroy=True)
    if boundary == 'confirmation':
        options['before_decision'] = lambda: change_preferences(view)
        def inspect(v):
            add_and_approve(v)
            assert 'changed after review' in v.dialog.details.value
        view.open('en', inspect, **options)
        assert not view.service.summaries()
    else:
        if boundary == 'queued':
            options['before_queued'] = lambda frame: change_preferences(view)
        else:
            view.transport.before_upload = lambda: change_preferences(view)
        with pytest.raises(ProviderError):
            view.open('en', add_and_approve, **options)
        saved, = view.service.summaries()
        assert saved['status'] == 'attention' and saved['completed'] == 0
    assert not view.calls and not view.output.exists()


def test_paid_completion_is_retained_before_changed_policy_stops_next_step_and_fresh_review_resumes(view):
    first, second = view.output.parent / 'first.txt', view.output.parent / 'second.txt'
    def completed():
        if len(view.calls) == 1:
            change_preferences(view)
    view.transport.after_response = completed
    def prepare(v):
        v.click('&Add step')
        v.click('&Add step')
        v.click('Re&view and run')
    with pytest.raises(ProviderError, match='changed after review'):
        view.open('en', prepare, choices=(0, 0, 0, 0), texts=('First exact input', 'Second exact input'),
                  files=(first, second), decisions=(True,), project='owned-project')
    saved, = view.service.summaries()
    assert saved['completed'] == 1 and saved['status'] == 'attention'
    row, = view.service.history.records()
    assert row['state'] == 'complete' and row['receipt'] and row['published'] == str(first)
    assert view.service.history.artifact(row['context']['operation']) == first.read_bytes()
    assert not second.exists() and len(view.calls) == 1
    view.transport.after_response = None
    before = view.preferences.path.read_bytes()
    def continue_plan(v):
        v.click('Review and &continue')
        assert '1/2' in v.questions[-1][0]
        assert 'First exact input' not in v.questions[-1][0]  # hash/size, no repeated private payload
    view.open('en', continue_plan, decisions=(False,), project='owned-project')
    assert len(view.calls) == 1 and not second.exists()
    view.open('en', continue_plan, decisions=(True,), project='owned-project')
    assert len(view.calls) == 2 and second.read_bytes() == first.read_bytes()
    assert view.service.summaries()[0]['status'] == 'complete'
    assert view.preferences.path.read_bytes() == before


@pytest.mark.parametrize('change', ['library', 'root', 'account'])
def test_deferred_plan_rechecks_original_library_and_exact_account(view, change):
    def mutate(frame):
        if change == 'library':
            frame.library = SimpleNamespace(root=view.root)
        elif change == 'root':
            frame.library.root = view.root.parent / 'changed-root'
        else:
            view.service.store.save(replace(view.local, model='changed-after-whole-plan-review'))
    options = dict(choices=(0, 0), texts=('Exact input',), files=(view.output,), decisions=(True,),
                   project='owned-project', before_queued=mutate, defer_destroy=True)
    if change in ('root', 'account'):
        with pytest.raises(ProviderError):
            view.open('en', add_and_approve, **options)
    else:
        view.open('en', add_and_approve, **options)
    assert not view.calls and not view.service.history.records() and not view.output.exists()


def test_root_changed_inside_whole_plan_confirmation_cannot_publish_approved_plan(view):
    selected = {}
    def inspect(v):
        selected['frame'] = v.frame
        add_and_approve(v)
        assert 'selected library changed' in v.dialog.details.value
    def change_root():
        selected['frame'].library.root = view.root.parent / 'changed-during-confirmation'
    view.open('en', inspect, choices=(0, 0), texts=('Exact input',), files=(view.output,),
              decisions=(True,), before_decision=change_root, project='owned-project')
    assert not view.calls and not view.service.summaries() and not view.service.history.records()


def test_project_mode_is_visible_without_changing_library_defaults_or_approving_calls(view):
    view.preferences.save(ProviderPreferences(mode='HYBRID'), project='owned-project')
    original = view.preferences.path.read_bytes()
    def inspect(v):
        assert v.dialog.mode.GetSelection() == 2
        assert not v.questions and not v.service.summaries()
    view.open('en', inspect, project='owned-project')
    assert view.preferences.load().preferences.mode == 'LOCAL_ONLY'
    assert view.preferences.path.read_bytes() == original and not view.calls

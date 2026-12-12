"""Exercise the actual proposal event closure at preflight/modal boundaries.

No wx process or model is started; native and human acceptance are separate.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.assistant import llm
from carr_library import providers
from carr_library.ui import assistant_dialog


def bind_propose(monkeypatch, tmp_path, *, failure=False, decision="cancel",
                 boundary="profile"):
    tree = ast.parse(Path(assistant_dialog.__file__).read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
             and n.name == "propose"]
    assert len(nodes) == 1
    old_plan, new_plan = object(), object()
    old_job, new_job = object(), object()
    old_results, new_results = (object(),), (object(),)
    state = SimpleNamespace(invalidations=0, reports=[], sends=0,
                            destroyed=[], changed=False)
    profile = SimpleNamespace(local=True, provider="openai-compatible",
                              capabilities=("llm",), name="fixture",
                              endpoint="http://127.0.0.1:1/v1", model="fixture")
    monkeypatch.setattr(providers, "ProfileStore",
                        lambda path: SimpleNamespace(profiles=lambda: (profile,)))
    monkeypatch.setattr(llm, "local_plan_request", lambda *a, **k: object())

    def forbid(*args, **kwargs):
        state.sends += 1
        raise AssertionError("A cancelled or stale proposal must not dispatch")

    monkeypatch.setattr(providers, "JobApproval", forbid)
    wrapper = ast.parse("""
def bind():
    alive, busy = True, False
    revision = 1
    plan, job_id, studio_results = old_plan, old_job, old_results
    proposal_modal_active = False
    model_goal = model_selection = audio_selection = None
    instruction = SimpleNamespace(GetValue=lambda: 'goal')
    bound_root = root
    dialog = object()

    def selected_scope():
        if failure:
            raise ValueError('invalid scope')
        return object()

    def input_identity():
        return ('same goal',)

    def library_current():
        return True

    def invalidate():
        nonlocal plan, job_id, studio_results, revision
        state.invalidations += 1
        revision += 1
        plan = job_id = None
        studio_results = ()

    def report(value):
        state.reports.append(str(value))

    def modal(kind):
        class Picker:
            def ShowModal(self):
                nonlocal plan, job_id, studio_results, revision
                if kind != boundary:
                    return 1
                if decision == 'newer':
                    plan, job_id, studio_results = new_plan, new_job, new_results
                    revision += 1
                    state.changed = True
                    state.reports.append('newer review')
                    return 1
                if decision == 'cancel':
                    return 0
                raise ValueError('modal failed')
            def GetSelection(self):
                return 0
            def GetValue(self):
                return 'private script'
            def Destroy(self):
                state.destroyed.append(kind)
        return Picker()

    wx = SimpleNamespace(ID_OK=1, ID_YES=1, OK=1, CANCEL=2, TE_MULTILINE=4,
                         YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32,
                         TextEntryDialog=lambda *a, **k: modal('script'),
                         SingleChoiceDialog=lambda *a, **k: modal('profile'),
                         MessageDialog=lambda *a, **k: modal('consent'))

    def _(message, **kwargs):
        return message.format(**kwargs) if kwargs else message

    def current():
        return plan, job_id, studio_results, revision, proposal_modal_active

    pass
    return propose, current
""")
    wrapper.body[0].body[-2] = nodes[0]
    ast.fix_missing_locations(wrapper)
    namespace = {"__name__": assistant_dialog.__name__,
                 "__package__": assistant_dialog.__package__,
                 "SimpleNamespace": SimpleNamespace, "root": tmp_path,
                 "old_plan": old_plan, "old_job": old_job,
                 "old_results": old_results, "new_plan": new_plan,
                 "new_job": new_job, "new_results": new_results,
                 "state": state, "failure": failure, "decision": decision,
                 "boundary": boundary}
    exec(compile(wrapper, assistant_dialog.__file__, "exec"), namespace)
    propose, current = namespace["bind"]()
    return SimpleNamespace(propose=propose, current=current, state=state,
                           old=(old_plan, old_job, old_results, 1, False),
                           newer=(new_plan, new_job, new_results, 2, False))


@pytest.mark.parametrize("selected_script", [False, True])
def test_preflight_failure_invalidates_only_its_old_review(monkeypatch, tmp_path,
                                                        selected_script):
    e = bind_propose(monkeypatch, tmp_path, failure=True)
    e.propose(select_script=selected_script)
    assert e.current() == (None, None, (), 2, False)
    assert e.state.invalidations == 1
    assert e.state.reports == ["invalid scope"]
    assert e.state.sends == 0


@pytest.mark.parametrize("selected_script,boundary",
                         [(False, "profile"), (False, "consent"),
                          (True, "script"), (True, "profile"), (True, "consent")])
@pytest.mark.parametrize("decision", ["newer", "cancel", "error"])
def test_modal_exit_preserves_newer_or_explicitly_cancelled_review(
        monkeypatch, tmp_path, selected_script, boundary, decision):
    e = bind_propose(monkeypatch, tmp_path, decision=decision, boundary=boundary)
    e.propose(select_script=selected_script)
    assert boundary in e.state.destroyed
    assert e.state.sends == 0
    if decision == "newer":
        assert e.current() == e.newer
        assert e.state.reports == ["newer review"]
        assert e.state.invalidations == 0
    elif decision == "cancel":
        assert e.current() == e.old
        assert e.state.reports == []
        assert e.state.invalidations == 0
    else:
        assert e.current() == (None, None, (), 2, False)
        assert e.state.reports == ["modal failed"]
        assert e.state.invalidations == 1


def bind_settings(*, decision="cancel", concurrent="none", already_open=False):
    """Run the exact dialog closure with adversarial native-modal settlement."""
    tree = ast.parse(Path(assistant_dialog.__file__).read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
             and n.name == "draft_settings"]
    assert len(nodes) == 1
    old_plan, new_plan, old_job, new_job = (object() for _ in range(4))
    old_results, new_results = (object(),), (object(),)
    state = SimpleNamespace(invalidations=0, reports=[], focus=0, opens=0,
                            summaries=[], locked=[])
    wrapper = ast.parse("""
def bind():
    alive, busy, current_library = True, False, True
    revision = 1
    plan, job_id, studio_results = old_plan, old_job, old_results
    proposal_modal_active = already_open
    audio_selection = 'old'
    dialog, ui_language = object(), 'en'
    settings_button = SimpleNamespace(SetFocus=lambda: setattr(state, 'focus', state.focus + 1))
    settings_summary = SimpleNamespace(ChangeValue=state.summaries.append)

    def input_identity():
        return ('same goal',)
    def library_current():
        return current_library
    def invalidate():
        nonlocal plan, job_id, studio_results, revision
        state.invalidations += 1
        revision += 1
        plan = job_id = None
        studio_results = ()
    def report(value):
        state.reports.append(str(value))
    def _audio_draft_text(language, message):
        return message
    def _audio_selection_summary(selection, language):
        return selection
    def _choose_audio_draft_settings(*args, **kwargs):
        nonlocal plan, job_id, studio_results, revision, alive, busy, current_library
        state.opens += 1
        state.locked.append(proposal_modal_active)
        if concurrent in ('newer', 'same-revision'):
            plan, job_id, studio_results = new_plan, new_job, new_results
            if concurrent == 'newer':
                revision += 1
            state.reports.append('newer review')
        elif concurrent == 'closed':
            alive = False
        elif concurrent == 'busy':
            busy = True
        elif concurrent == 'library':
            current_library = False
        elif concurrent == 'reentry':
            draft_settings()
        if decision == 'error':
            raise ValueError('settings failed')
        if decision == 'cancel':
            return False, 'old'
        if decision == 'unchanged':
            return True, 'old'
        return True, 'new'
    def current():
        return plan, job_id, studio_results, revision, proposal_modal_active, audio_selection
    pass
    return draft_settings, current
""")
    wrapper.body[0].body[-2] = nodes[0]
    ast.fix_missing_locations(wrapper)
    namespace = {"__name__": assistant_dialog.__name__,
                 "SimpleNamespace": SimpleNamespace, "state": state,
                 "old_plan": old_plan, "old_job": old_job,
                 "old_results": old_results, "new_plan": new_plan,
                 "new_job": new_job, "new_results": new_results,
                 "decision": decision, "concurrent": concurrent,
                 "already_open": already_open}
    exec(compile(wrapper, assistant_dialog.__file__, "exec"), namespace)
    draft_settings, current = namespace["bind"]()
    return SimpleNamespace(
        draft_settings=draft_settings, current=current, state=state,
        old=(old_plan, old_job, old_results, 1, False, 'old'),
        newer=(new_plan, new_job, new_results,
               1 if concurrent == 'same-revision' else 2, False, 'old'))


@pytest.mark.parametrize("decision", ["accept", "cancel", "error", "unchanged"])
@pytest.mark.parametrize("concurrent", ["newer", "same-revision"])
def test_stale_settings_never_replace_review_or_steal_focus(decision, concurrent):
    e = bind_settings(decision=decision, concurrent=concurrent)
    e.draft_settings()
    assert e.current() == e.newer
    assert e.state.reports == ["newer review"]
    assert e.state.focus == e.state.invalidations == 0
    assert e.state.summaries == []
    assert e.state.locked == [True]


@pytest.mark.parametrize("decision", ["accept", "cancel", "error"])
@pytest.mark.parametrize("concurrent", ["closed", "busy"])
def test_settings_do_not_touch_closed_or_busy_owner(decision, concurrent):
    e = bind_settings(decision=decision, concurrent=concurrent)
    e.draft_settings()
    assert e.current() == e.old
    assert e.state.reports == e.state.summaries == []
    assert e.state.focus == e.state.invalidations == 0


@pytest.mark.parametrize("decision", ["cancel", "unchanged"])
def test_settings_cancel_or_no_change_preserves_review(decision):
    e = bind_settings(decision=decision)
    e.draft_settings()
    assert e.current() == e.old
    assert e.state.reports == e.state.summaries == []
    assert e.state.invalidations == 0
    assert e.state.focus == 1


def test_settings_owned_error_requires_new_preview():
    e = bind_settings(decision="error")
    e.draft_settings()
    assert e.current() == (None, None, (), 2, False, 'old')
    assert e.state.invalidations == e.state.focus == 1
    assert e.state.reports == ["settings failed"]
    assert e.state.summaries == []


def test_settings_library_change_clears_owned_review_without_focus():
    e = bind_settings(decision="accept", concurrent="library")
    e.draft_settings()
    assert e.current() == (None, None, (), 2, False, 'old')
    assert e.state.invalidations == 1 and e.state.focus == 0
    assert len(e.state.reports) == 1
    assert e.state.summaries == []


def test_settings_lock_rejects_reentry_and_applies_one_selection():
    e = bind_settings(decision="accept", concurrent="reentry")
    e.draft_settings()
    assert e.current() == (None, None, (), 2, False, 'new')
    assert e.state.opens == e.state.invalidations == e.state.focus == 1
    assert e.state.locked == [True]
    assert e.state.summaries == ['new']
    assert len(e.state.reports) == 1


def test_settings_cannot_enter_an_open_proposal_modal():
    e = bind_settings(already_open=True)
    e.draft_settings()
    assert e.current() == (*e.old[:4], True, 'old')
    assert e.state.opens == e.state.invalidations == e.state.focus == 0
    assert e.state.reports == e.state.summaries == []

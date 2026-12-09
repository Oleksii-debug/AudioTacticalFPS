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

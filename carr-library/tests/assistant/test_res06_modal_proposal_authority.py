"""Exercise the actual native proposal callback with controlled modal events.

No wx window, model, provider request or job is launched by this source test.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest


SOURCE = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/assistant_dialog.py'


class ExtractCallback(ast.NodeTransformer):
    def visit_Nonlocal(self, node):
        return ast.copy_location(ast.Global(names=node.names), node)

    def visit_ImportFrom(self, node):
        # The fixture injects the boundary services, not their implementations.
        return ast.copy_location(ast.Pass(), node) if node.level else node


def harness():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    outer = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name == 'show_assistant')
    callback = next(n for n in outer.body if isinstance(n, ast.FunctionDef)
                    and n.name == 'propose')
    program = ast.fix_missing_locations(ast.Module(
        body=[ExtractCallback().visit(callback)], type_ignores=[]))
    env = dict(alive=True, busy=False, busy_kind=None, revision=2,
               plan=object(), job_id='previous', studio_results=(object(),),
               model_goal='previous goal', inputs=('scope', 'goal'), library=True,
               audio_selection=None, model_selection=None, ui_language='en',
               messages=[], changes=[], invalidations=[], approvals=[], submissions=[],
               clears=[], opened=[], destroyed=[], hooks={})
    profile = SimpleNamespace(local=True, provider='openai-compatible', capabilities=('llm',),
                              name='test', endpoint='http://127.0.0.1:1234', model='synthetic',
                              fingerprint='profile')

    class Modal:
        def __init__(self, kind):
            self.kind = kind
            env['opened'].append(kind)

        def ShowModal(self):
            hook = env['hooks'].get(self.kind)
            return hook(env) if hook else 1

        def GetSelection(self):
            return 0

        def Destroy(self):
            env['destroyed'].append(self.kind)

    def change_busy(kind):
        env['changes'].append(kind)
        env.update(busy=kind is not None, busy_kind=kind)

    def invalidate():
        env['invalidations'].append(True)
        env.update(revision=env['revision'] + 1, plan=None, job_id=None, studio_results=())

    def approval(*args, **kwargs):
        env['approvals'].append((args, kwargs))
        return object()

    def submit(action):
        env['submissions'].append(action)
        if env.get('submit_failure'):
            raise RuntimeError('synthetic worker admission failure')
        return SimpleNamespace(add_done_callback=lambda cb: env.update(callback=cb))

    env.update(wx=SimpleNamespace(ID_OK=1, ID_YES=1, YES_NO=2, NO_DEFAULT=4,
                                  ICON_QUESTION=8,
                                  SingleChoiceDialog=lambda *args: Modal('picker'),
                                  MessageDialog=lambda *args: Modal('confirmation')),
               dialog=object(), bound_root=Path('/synthetic'),
               selected_scope=lambda: 'scope',
               instruction=SimpleNamespace(GetValue=lambda: 'goal'),
               input_identity=lambda: env['inputs'], library_current=lambda: env['library'],
               local_plan_request=lambda _, *, audio_selection=None: SimpleNamespace(fingerprint=lambda _: 'request'),
               ProfileStore=lambda _: SimpleNamespace(profiles=lambda: (profile,)),
               JobApproval=approval, submit_checked=submit, invalidate=invalidate,
               change_busy=change_busy, report=env['messages'].append,
               cancel=SimpleNamespace(clear=lambda: env['clears'].append(True)),
               stopped=lambda: False, post=lambda callback: callback(),
               review=SimpleNamespace(SetFocus=lambda: None),
               _=lambda message, **kwargs: message.format(**kwargs) if kwargs else message)
    exec(compile(program, str(SOURCE), 'exec'), env)
    return env


def foreign_event(kind, env):
    if kind == 'busy':
        env.update(busy=True, busy_kind='scheduled')
    elif kind == 'closed':
        env['alive'] = False
    elif kind == 'revision':
        env['revision'] += 2  # edited then restored, same visible input
    elif kind == 'new_plan':
        env['plan'] = object()
    elif kind == 'new_job':
        env['job_id'] = 'another'
    elif kind == 'new_results':
        env['studio_results'] = (object(),)
    elif kind == 'foreign_failure':
        env.update(busy=True, busy_kind='scheduled')
        raise RuntimeError('modal failed after another operation started')
    return 1


@pytest.mark.parametrize('phase', ['picker', 'confirmation'])
@pytest.mark.parametrize('kind', ['busy', 'closed', 'revision', 'new_plan', 'new_job',
                                  'new_results', 'foreign_failure'])
def test_modal_must_not_steal_another_operations_state(phase, kind):
    env = harness()
    env['hooks'][phase] = lambda e: foreign_event(kind, e)
    env['propose']()
    assert not env['approvals'] and not env['submissions']
    assert not env['invalidations'] and not env['changes'] and not env['clears']
    assert env['opened'] == (['picker'] if phase == 'picker' else ['picker', 'confirmation'])
    assert env['destroyed'] == env['opened']
    if kind in ('busy', 'foreign_failure'):
        assert env['busy_kind'] == 'scheduled'


@pytest.mark.parametrize('phase', ['picker', 'confirmation'])
def test_declined_modal_is_inert(phase):
    env = harness()
    env['hooks'][phase] = lambda e: 0
    env['propose']()
    assert not env['submissions'] and not env['invalidations'] and not env['approvals']
    assert env['destroyed'] == env['opened']


@pytest.mark.parametrize('kind', ['inputs', 'library'])
def test_stale_picker_does_not_open_confirmation(kind):
    env = harness()
    def change(e):
        e[kind] = ('different',) if kind == 'inputs' else False
        return 1
    env['hooks']['picker'] = change
    env['propose']()
    assert env['opened'] == ['picker']
    assert not env['approvals'] and not env['submissions']


def test_closed_dialog_never_opens_picker():
    env = harness()
    env['alive'] = False
    env['propose']()
    assert not env['opened'] and not env['approvals'] and not env['submissions']


def test_unchanged_review_starts_exactly_one_proposal_worker():
    env = harness()
    env['propose']()
    assert len(env['approvals']) == len(env['submissions']) == 1
    assert env['changes'] == ['model'] and env['clears'] == [True]
    assert env['invalidations'] == [True] and env['busy_kind'] == 'model'


def test_failed_owned_worker_admission_cleans_its_own_state():
    env = harness()
    env['submit_failure'] = True
    env['propose']()
    assert len(env['submissions']) == 1 and env['changes'] == ['model', None]
    assert env['invalidations'] == [True, True] and not env['busy']


def test_stale_completion_does_not_release_foreign_busy_state():
    env = harness()
    env['propose']()
    env.update(busy=True, busy_kind='scheduled')
    env['callback'](SimpleNamespace(result=lambda: pytest.fail('stale result consumed')))
    assert env['busy_kind'] == 'scheduled' and env['changes'] == ['model']
    assert env['invalidations'] == [True]

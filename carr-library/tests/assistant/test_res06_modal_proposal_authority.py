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
               model_goal='previous goal', model_selection=None, audio_selection=None,
               proposal_modal_active=False, inputs=('scope', 'goal'), library=True,
               messages=[], changes=[], invalidations=[], approvals=[], submissions=[],
               clears=[], opened=[], destroyed=[], hooks={}, source='synthetic script',
               wire_calls=[], model_calls=[])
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

        def GetValue(self):
            return env['source']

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

    def request(goal, **kwargs):
        env['wire_calls'].append((goal, kwargs))
        return SimpleNamespace(fingerprint=lambda _: ('request', kwargs.get('selected_script')))

    def model(*args, **kwargs):
        env['model_calls'].append((args, kwargs))
        return 'proposal'

    env.update(wx=SimpleNamespace(ID_OK=1, ID_YES=1, YES_NO=2, NO_DEFAULT=4,
                                  OK=16, CANCEL=32, TE_MULTILINE=64,
                                  ICON_QUESTION=8,
                                  TextEntryDialog=lambda *args, **kwargs: Modal('source'),
                                  SingleChoiceDialog=lambda *args: Modal('picker'),
                                  MessageDialog=lambda *args: Modal('confirmation')),
               dialog=object(), bound_root=Path('/synthetic'),
               selected_scope=lambda: 'scope',
               instruction=SimpleNamespace(GetValue=lambda: 'goal'),
               input_identity=lambda: env['inputs'], library_current=lambda: env['library'],
               local_plan_request=request, propose_local_plan=model, service=object(),
               BudgetLedger=lambda path: path, ProviderGateway=lambda ledger: object(),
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


@pytest.mark.parametrize('script', ['Наратор: Привіт.\n', 'Actor: Hello.\r\n',
                                   'Наратор: і\u0301 🜁\\n\n', 'Actor: No final LF.'])
def test_exact_selected_source_reaches_both_request_and_worker(script):
    env = harness()
    env['source'] = script
    env['propose'](select_script=True)
    assert env['opened'] == env['destroyed'] == ['source', 'picker', 'confirmation']
    assert env['wire_calls'] == [('goal', {'audio_selection': None, 'selected_script': script})]
    assert len(env['approvals']) == len(env['submissions']) == 1
    assert env['approvals'][0][0][2] == (('request', script),)
    assert not env['model_calls']
    env['source'] = 'later modal text is not the selected snapshot'
    assert env['submissions'][0]() == 'proposal'
    assert env['model_calls'][0][1]['selected_script'] == script
    assert len(env['model_calls']) == 1


@pytest.mark.parametrize('phase', ['source', 'picker', 'confirmation'])
def test_selected_source_declined_modal_is_inert(phase):
    env = harness()
    env['hooks'][phase] = lambda e: 0
    env['propose'](select_script=True)
    assert not env['approvals'] and not env['submissions'] and not env['model_calls']
    assert not env['invalidations'] and not env['changes']
    assert env['destroyed'] == env['opened']


@pytest.mark.parametrize('kind', ['busy', 'closed', 'revision', 'new_plan', 'new_job',
                                  'new_results', 'foreign_failure'])
def test_selected_source_modal_cannot_steal_another_operations_state(kind):
    env = harness()
    env['hooks']['source'] = lambda e: foreign_event(kind, e)
    env['propose'](select_script=True)
    assert env['opened'] == env['destroyed'] == ['source']
    assert not env['wire_calls'] and not env['approvals'] and not env['submissions']
    assert not env['invalidations'] and not env['changes'] and not env['clears']


def test_original_free_text_path_does_not_bind_a_script():
    env = harness()
    env['propose']()
    assert env['opened'] == ['picker', 'confirmation']
    assert env['wire_calls'] == [('goal', {'audio_selection': None})]
    assert env['submissions'][0]() == 'proposal'
    assert 'selected_script' not in env['model_calls'][0][1]


def test_reentrant_modal_does_not_open_another_picker():
    env = harness()
    def reenter(e):
        e['propose']()
        return 1
    env['hooks']['picker'] = reenter
    env['propose']()
    assert env['opened'] == env['destroyed'] == ['picker', 'confirmation']
    assert len(env['approvals']) == len(env['submissions']) == 1
    assert env['proposal_modal_active'] is False


@pytest.mark.parametrize('phase', ['picker', 'confirmation'])
@pytest.mark.parametrize('before,after', [
    ({'language': 'en'}, {'language': 'uk'}),
    ({'narration_text': 'First selected passage.'},
     {'narration_text': 'Other selected passage.'}),
], ids=['language', 'same_length_exact_narration'])
def test_changed_audio_selection_cannot_reuse_modal_approval(phase, before, after):
    from carr_library.assistant.llm import AudioDraftSelection
    from carr_library.ui.assistant_dialog import _audio_selection_summary

    env = harness()
    original, changed = AudioDraftSelection(**before), AudioDraftSelection(**after)
    if 'narration_text' in before:
        assert len(original.narration_text) == len(changed.narration_text)
        assert _audio_selection_summary(original, 'en') == _audio_selection_summary(changed, 'en')
    env.update(audio_selection=original, ui_language='en',
               _audio_selection_summary=_audio_selection_summary)
    # Bind the actual input identity callback so the regression checks exact
    # typed selection content, including text hidden behind a length summary.
    outer = next(n for n in ast.parse(SOURCE.read_text(encoding='utf-8')).body
                 if isinstance(n, ast.FunctionDef) and n.name == 'show_assistant')
    identity = next(n for n in outer.body if isinstance(n, ast.FunctionDef)
                    and n.name == 'input_identity')
    env.update(scope_choice=SimpleNamespace(GetSelection=lambda: 0))
    for name in ('input_folder', 'output_folder', 'full_backup', 'budget', 'file_budget', 'deadline'):
        env[name] = SimpleNamespace(GetValue=lambda: 'unchanged')
    exec(compile(ast.fix_missing_locations(ast.Module(body=[identity], type_ignores=[])),
                 str(SOURCE), 'exec'), env)

    def replace_selection(current):
        current['audio_selection'] = changed
        return 1

    env['hooks'][phase] = replace_selection
    env['propose']()
    assert env['wire_calls'] == [('goal', {'audio_selection': original})]
    assert not env['approvals'] and not env['submissions'] and not env['model_calls']
    assert not env['changes'] and not env['clears']
    assert env['messages'] == ['The goal or selected scope changed before the proposal was sent.']
    assert env['invalidations'] == [True]
    assert env['destroyed'] == env['opened']
    assert env['opened'] == (['picker'] if phase == 'picker' else ['picker', 'confirmation'])
    assert env['proposal_modal_active'] is False

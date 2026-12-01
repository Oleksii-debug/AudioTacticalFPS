"""Source component checks for exact resource budgets and task-dialog closure."""
import ast
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import runpy
from threading import Event
from types import SimpleNamespace as NS

import pytest


@pytest.fixture(scope='module')
def source():
    root = Path(__file__).resolve().parents[2] / 'src/carr_library'
    model = Path(os.environ.get('RES13_POLICY_MODEL_SOURCE', root / 'operations/models.py'))
    ui = Path(os.environ.get('RES13_POLICY_UI_SOURCE', root / 'ui/operations_dialog.py'))
    env = dict(dataclass=dataclass, field=field, os=os, re=re, json=json,
               MIB=1024**2, GIB=1024**3)
    def run(nodes, path):
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), env)
    model_tree = ast.parse(model.read_text(encoding='utf-8'))
    run([node for node in model_tree.body if getattr(node, 'name', None) in
         {'_count', '_token', 'ResourceLimits'}], model)
    ui_tree = ast.parse(ui.read_text(encoding='utf-8'))
    run([node for node in ui_tree.body if getattr(node, 'name', None) in
         {'policy_fields', 'policy_from_fields'}], ui)
    for cls, methods in [('OperationsController', {'_display', '_job', 'save', 'control'}),
                         ('OperationsDialog', {'render_controls', 'render'})]:
        node = next(n for n in ast.walk(ui_tree) if isinstance(n, ast.ClassDef) and n.name == cls)
        wrapper = ast.parse(f'class {cls}:\n    pass\n').body[0]
        wrapper.body = [n for n in node.body if getattr(n, 'name', None) in methods]
        run([ast.fix_missing_locations(wrapper)], ui)
    labels = Path(os.environ.get('RES13_POLICY_LABEL_SOURCE', root / 'ui/operations_labels.py'))
    presentation = runpy.run_path(str(labels))
    for name in ('task_text', 'operation_row', 'resource_details'):
        env[name] = presentation[name]
    return NS(**env)


@pytest.mark.parametrize('size', [1, 1048575, 1048576, 1048577, 5*1048576-17, 2**63-1])
@pytest.mark.parametrize('edit', ['unchanged', 'another', 'reorder', 'whitespace',
                                  'remove', 'add', 'rename', 'leading_zero'])
def test_gpu_edits_preserve_exact_untouched_capacity(source, size, edit):
    old = source.ResourceLimits(gpu_devices=(('cuda:0', size), ('cuda:1', 2*source.MIB-3)))
    fields = source.policy_fields(old)
    n = (size + source.MIB-1)//source.MIB
    a, b = f'cuda:0={n}', 'cuda:1=2'
    expected = dict(old.gpu_devices)
    if edit == 'another':
        fields['gpu'] = a+'\ncuda:1=3'; expected['cuda:1'] = 3*source.MIB
    elif edit == 'reorder': fields['gpu'] = b+'\n'+a
    elif edit == 'whitespace': fields['gpu'] = f'  cuda:0 = {n} \r\n\r\n {b}  '
    elif edit == 'remove': fields['gpu'] = a; del expected['cuda:1']
    elif edit == 'add': fields['gpu'] += '\ncuda:2=7'; expected['cuda:2'] = 7*source.MIB
    elif edit == 'rename':
        fields['gpu'] = a+'\ncuda:2=2'; del expected['cuda:1']; expected['cuda:2'] = 2*source.MIB
    elif edit == 'leading_zero': fields['gpu'] = f'cuda:0=0{n}\n{b}'
    actual = source.policy_from_fields(**fields, previous=old)
    assert dict(actual.gpu_devices) == expected
    assert old.gpu_devices[0] == ('cuda:0', size)


@pytest.mark.parametrize('size', [1, 1048575, 1048576, 1048577, 2**63-1])
def test_intentional_gpu_edit_uses_new_value(source, size):
    old = source.ResourceLimits(gpu_devices=(('cuda:0', size),))
    fields = source.policy_fields(old)
    fields['gpu'] = 'cuda:0=3'
    assert source.policy_from_fields(**fields, previous=old).gpu_devices == (('cuda:0', 3*source.MIB),)


@pytest.mark.parametrize('text', ['cuda:0=0', 'CUDA:0=2', 'cuda:0=2\ncuda:0=3',
                                  'cuda:0=-2', 'cuda:0=２', 'cuda:0=1.5', 'cuda:0',
                                  'cuda:0=99999999999999999999', 'cuda:0=9223372036854775807'])
def test_gpu_validation_still_applies(source, text):
    old = source.ResourceLimits(gpu_devices=(('cuda:0', source.MIB-1),))
    fields = source.policy_fields(old)
    fields['gpu'] = text
    with pytest.raises(ValueError):
        source.policy_from_fields(**fields, previous=old)


@pytest.mark.parametrize('fault', ['missing_jobs', 'null_jobs', 'missing_resources', 'null_resources',
                                  'missing_limits', 'invalid_limits', 'missing_leases', 'null_leases'])
@pytest.mark.parametrize('populated', [False, True])
def test_invalid_refresh_does_not_partially_publish(source, fault, populated):
    view = source.OperationsController()
    view.jobs = ('old',) if populated else ()
    view.policy = source.ResourceLimits(cpu_slots=1) if populated else None
    view.snapshot = {'previous': True} if populated else None
    view.status = 'previous status'
    before = view.jobs, view.snapshot, view.policy, view.status
    result = {'jobs': ('new',), 'resources': {'limits': source.ResourceLimits(cpu_slots=2).to_dict(), 'leases': []}}
    if fault == 'missing_jobs': del result['jobs']
    elif fault == 'null_jobs': result['jobs'] = None
    elif fault == 'missing_resources': del result['resources']
    elif fault == 'null_resources': result['resources'] = None
    elif fault == 'missing_limits': del result['resources']['limits']
    elif fault == 'invalid_limits': result['resources']['limits']['cpu_slots'] = 0
    elif fault == 'missing_leases': del result['resources']['leases']
    elif fault == 'null_leases': result['resources']['leases'] = None
    with pytest.raises((KeyError, TypeError, ValueError)):
        view._display(result)
    assert all(a is b for a,b in zip(before, (view.jobs, view.snapshot, view.policy, view.status)))


@pytest.mark.parametrize('jobs,leases', [(0,0), (1,0), (0,1), (2,3)])
def test_valid_refresh_publishes_all_fields(source, jobs, leases):
    view = source.OperationsController()
    result = {'jobs': tuple(range(jobs)), 'resources': {'limits': source.ResourceLimits(cpu_slots=2).to_dict(),
                                                        'leases': list(range(leases))}}
    view._display(result)
    assert view.jobs == result['jobs'] and view.snapshot is result['resources']
    assert view.policy.cpu_slots == 2
    assert view.status.startswith(f'{jobs} saved operations; {leases} live reservations.')


@pytest.mark.parametrize('title', ['Loading tasks and allowances', 'Saving local resource allowances',
                                  'Requesting pause', 'Requesting cancel'])
@pytest.mark.parametrize('current,busy,working', [(True,False,False), (True,True,True),
                                                (True,False,True), (False,False,False)])
def test_closing_controller_never_admits_or_reports_new_request(source, title, current, busy, working):
    view = source.OperationsController()
    reports, calls = [], []
    view.close_pending = True; view.current = lambda: current
    view.closed = False; view.busy = busy; view.operation_finished = True
    view._token = token = object(); view._stop = Event(); view._stop.set()
    view.report = lambda *a, **k: reports.append((a,k))
    view.frame = NS(working=working, run_job=lambda *a, **k: calls.append((a,k)) or True)
    assert view._job(title, lambda: None, lambda _: None) is False
    assert not calls and not reports and view._token is token and view._stop.is_set()
    assert view.busy is busy and view.operation_finished


class Control:
    def __init__(self): self.enabled = None; self.focused = 0; self.value = ''
    def Enable(self, value): self.enabled = value
    def Set(self, rows): pass
    def SetSelection(self, index): pass
    def SetFocus(self): self.focused += 1
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value


def dialog(source, current, closing, busy, policy, selected):
    d = source.OperationsDialog()
    d.controller = NS(current=lambda: current, close_pending=closing, closed=False,
                      busy=busy, policy=policy, jobs=(), snapshot=None, status='status')
    d.selection = lambda: selected
    for name in ('listing','cpu','memory','disk','free','gpu','maximum','status','reservations'):
        setattr(d, name, Control())
    d.buttons = {key: Control() for key in ('refresh','save','pause','cancel','close')}
    d._shown_policy = policy.to_dict() if policy else None
    d._displayed_jobs = ()
    d._language = 'en'; d.selected = lambda: d.render_controls(); d.close = lambda: None
    return d


@pytest.mark.parametrize('current,closing,busy', [(True,False,False), (True,False,True),
                                                  (True,True,False), (True,True,True),
                                                  (False,False,False), (False,True,False)])
@pytest.mark.parametrize('has_policy', [False,True])
@pytest.mark.parametrize('controls', [None, (), ('pause',), ('cancel',), ('pause','cancel')])
def test_controls_follow_lifetime_not_just_busy(source, current, closing, busy, has_policy, controls):
    selected = None if controls is None else NS(controls=controls, key='a')
    policy = source.ResourceLimits() if has_policy else None
    d = dialog(source, current, closing, busy, policy, selected)
    d.render_controls()
    idle = current and not closing and not busy
    ready = idle and has_policy
    assert d.buttons['refresh'].enabled is idle
    for name in ('listing','cpu','memory','disk','free','gpu','maximum'):
        assert getattr(d,name).enabled is ready
    assert d.buttons['save'].enabled is ready
    for action in ('pause','cancel'):
        assert d.buttons[action].enabled is (ready and selected is not None and action in selected.controls)


@pytest.mark.parametrize('focus', [False,True])
@pytest.mark.parametrize('current,closing,busy', [(True,False,False), (True,True,False),
                                                  (True,True,True), (False,False,False), (False,True,False)])
def test_focus_never_moves_to_closing_or_stale_dialog(source, focus, current, closing, busy):
    d = dialog(source, current, closing, busy, None, None)
    deferred = []
    d.render.__func__.__globals__['wx'] = NS(NOT_FOUND=-1, CallAfter=deferred.append)
    d.render(focus=focus)
    assert d.status.focused == int(focus and current and not closing)
    assert len(deferred) == int(closing and not busy)


def action_view(source, fault):
    view = source.OperationsController()
    old = source.ResourceLimits(cpu_slots=1)
    chosen = source.ResourceLimits(cpu_slots=2)
    row = NS(key='asr:abc', kind='asr', id='abc', workspace='work', controls=('pause','cancel'))
    view.jobs = (row,); view.policy = old
    view.snapshot = {'previous': True}; view.status = 'previous'
    configured, requests = [], []
    receipt = {'requested': True, 'acknowledged': False}
    def control(*args, **kwargs):
        requests.append((args, kwargs)); return receipt
    view.cancelled = lambda: False
    view._pair = lambda: (NS(configure=configured.append), NS(control=control))
    def load():
        if fault == 'raises': raise InterruptedError('PRIVATE')
        if fault == 'none': return None
        if fault == 'list': return ['invalid']
        value = {'jobs': (), 'resources': {'limits': chosen.to_dict(), 'leases': []}}
        if fault == 'missing_jobs': del value['jobs']
        elif fault == 'null_jobs': value['jobs'] = None
        elif fault == 'missing_resources': del value['resources']
        elif fault == 'invalid_limits': value['resources']['limits']['cpu_slots'] = 0
        elif fault == 'missing_leases': del value['resources']['leases']
        elif fault == 'null_leases': value['resources']['leases'] = None
        return value
    view._load = load
    def run(title, work, done):
        done(work()); return True
    view._job = run
    return view, chosen, configured, requests, receipt


@pytest.mark.parametrize('fault', ['raises','none','list','missing_jobs','null_jobs','missing_resources',
                                  'invalid_limits','missing_leases','null_leases','valid'])
def test_durable_policy_save_is_not_misreported_by_optional_refresh(source, fault):
    view, chosen, configured, requests, receipt = action_view(source, fault)
    old_jobs = view.jobs
    assert view.save(chosen)
    assert configured == [chosen] and not requests and view.policy == chosen
    assert view.status.startswith('Resource allowances saved.')
    if fault == 'valid':
        assert view.jobs == () and view.snapshot['limits'] == chosen.to_dict()
    else:
        assert view.jobs is old_jobs and view.snapshot is None
        assert 'Refresh was not completed' in view.status and 'PRIVATE' not in view.status


@pytest.mark.parametrize('action', ['pause','cancel'])
@pytest.mark.parametrize('fault', ['raises','none','list','missing_jobs','null_jobs','missing_resources',
                                  'invalid_limits','missing_leases','null_leases','valid'])
def test_admitted_control_is_not_misreported_by_optional_refresh(source, action, fault):
    view, chosen, configured, requests, receipt = action_view(source, fault)
    before = view.jobs, view.policy, view.snapshot
    assert view.control('asr:abc', action)
    assert not configured and len(requests) == 1
    assert requests[0][0] == ('asr','abc',action)
    assert requests[0][1]['workspace'] == 'work'
    assert view.status.startswith(action.capitalize()+' requested.')
    assert 'when it stops' in view.status and 'PRIVATE' not in view.status
    if fault == 'valid':
        assert view.jobs == () and view.policy == chosen
    else:
        assert all(a is b for a,b in zip(before, (view.jobs, view.policy, view.snapshot)))


@pytest.mark.parametrize('action', ['pause','cancel'])
@pytest.mark.parametrize('requested', [False,None,1,'true'])
def test_missing_control_admission_is_not_reported_as_requested(source, action, requested):
    view, chosen, configured, requests, receipt = action_view(source, 'valid')
    receipt['requested'] = requested
    with pytest.raises(ValueError):
        view.control('asr:abc', action)
    assert len(requests) == 1 and view.status == 'previous'

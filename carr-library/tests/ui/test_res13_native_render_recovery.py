"""Failure-injected task dialog projections; no claim of native wx or NVDA execution."""
import ast
from dataclasses import dataclass, replace, field
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from carr_library.ui import operations_labels as labels


@dataclass(frozen=True)
class Row:
    id: str
    kind: str = 'asr'
    workspace: str = 'work'
    status: str = 'running'
    completed: int = 0
    total: int = 2
    phase: str = 'Stored transcription checkpoint; verify outputs in Local speech transcription.'
    updated: str = ''
    controls: tuple = ('pause', 'cancel')
    checkpoint: str = 'checkpoint.json'
    live: bool | None = None
    unit: str = 'files'
    verification: str = 'not_performed'

    @property
    def key(self):
        return self.kind + ':' + self.id


@dataclass(frozen=True)
class Policy:
    cpu: int = 1
    memory_mib: int = 4
    disk_gib: int = 5
    free_mib: int = 6
    gpu: str = 'cuda:0=8'
    max_leases: int = 9

    def to_dict(self):
        return vars(self).copy()


class Control:
    def __init__(self, value=''):
        self.value = value
        self.enabled = True
        self.fault = None
        self.observer = lambda: None

    def write(self, value):
        if self.fault == 'before':
            self.fault = None
            raise RuntimeError('native write before mutation')
        self.value = value
        self.observer()
        if self.fault == 'after':
            self.fault = None
            raise RuntimeError('native write after mutation')

    SetValue = ChangeValue = write

    def GetValue(self): return self.value
    def Enable(self, value): self.enabled = value
    def SetFocus(self): pass


class Listing(Control):
    def __init__(self, rows, index):
        super().__init__()
        self.index = index
        self.rows = rows
        self.sets = 0
        self.selects = 0
        self.set_fault = None
        self.select_fault = None

    def GetSelection(self): return self.index

    def Set(self, rows):
        self.sets += 1
        if self.set_fault == 'before':
            self.set_fault = None
            raise RuntimeError('before Set')
        self.rows = list(rows)
        # Model native controls that temporarily select the first row.
        self.index = 0 if self.rows else -1
        self.observer()
        if self.set_fault == 'after':
            self.set_fault = None
            raise RuntimeError('after Set')

    def SetSelection(self, index):
        self.selects += 1
        if self.select_fault == 'before':
            self.select_fault = None
            raise RuntimeError('before SetSelection')
        self.index = index
        self.observer()
        if self.select_fault == 'after':
            self.select_fault = None
            raise RuntimeError('after SetSelection')


@pytest.fixture(scope='module')
def dialog_type():
    from carr_library.ui import operations_dialog
    path = Path(os.environ.get('RES13_RENDER_SOURCE', operations_dialog.__file__))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
               and node.name == 'OperationsDialog')
    names = {'selection', 'selected', 'render_controls', 'render', 'control', 'save'}
    body = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in body} == names
    wrapper = ast.ClassDef(name='Dialog', bases=[], keywords=[], body=body, decorator_list=[])
    env = dict(wx=NS(NOT_FOUND=-1, CallAfter=lambda *a: None),
               task_text=labels.task_text, operation_row=labels.operation_row,
               operation_details=labels.operation_details, resource_details=labels.resource_details,
               policy_fields=lambda p: p.to_dict(),
               policy_from_fields=lambda previous, **kw: Policy(**kw))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])),
                 str(path), 'exec'), env)
    return env['Dialog']


FIELDS = dict(cpu='cpu', memory='memory_mib', disk='disk_gib', free='free_mib',
              gpu='gpu', maximum='max_leases')


def make(dialog_type, language, old, new, index=0, policy=None, new_policy=None):
    policy = policy or Policy()
    d = dialog_type()
    d._language = language
    d._displayed_jobs = old
    d._shown_policy = policy.to_dict()
    d.controller = NS(jobs=new, policy=new_policy or policy, closed=False,
                      busy=False, close_pending=False, current=lambda: True,
                      snapshot=None, status='Updated', control=Mock(), save=Mock(), report=Mock())
    d.listing = Listing([labels.operation_row(language, row) for row in old], index)
    for name in ('detail','reservations','status'):
        setattr(d, name, Control())
    for name, key in FIELDS.items():
        setattr(d, name, Control(getattr(policy, key)))
    d.buttons = {key: Control() for key in ('refresh','pause','cancel','save','close')}
    return d


def row(id): return Row(str(id) * 32)


@pytest.mark.parametrize('language', ['uk','en'])
@pytest.mark.parametrize('stage', ['set_fault','select_fault'])
@pytest.mark.parametrize('timing', ['before','after'])
@pytest.mark.parametrize('change', ['reorder','replace','empty','insert'])
def test_failed_native_list_mutation_invalidates_mapping_and_retries(dialog_type, language, stage, timing, change):
    a,b,c = row(1),row(2),row(3)
    new = {'reorder':(b,a), 'replace':(b,c), 'empty':(), 'insert':(c,a,b)}[change]
    d = make(dialog_type, language, (a,b), new)
    setattr(d.listing,stage,timing)
    with pytest.raises(RuntimeError):
        d.render()
    assert d.selection() is None
    assert not d.buttons['pause'].enabled and not d.buttons['cancel'].enabled
    assert not d.buttons['save'].enabled and d.buttons['refresh'].enabled
    d.control('cancel'); d.save()
    d.controller.control.assert_not_called(); d.controller.save.assert_not_called()
    d.render()
    assert d._displayed_jobs == new
    assert d.listing.rows == [labels.operation_row(language, r) for r in new]
    assert d.selection() == (a if a in new else None)
    assert d.buttons['cancel'].enabled == (a in new)
    assert d.buttons['save'].enabled
    if a in new:
        d.control('cancel'); d.controller.control.assert_called_once_with(a.key, 'cancel')
    sets, selects = d.listing.sets, d.listing.selects
    d.render(); assert (d.listing.sets,d.listing.selects) == (sets,selects)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('index',[0,1,-1])
@pytest.mark.parametrize('change',['reorder','insert','remove'])
def test_sync_native_events_cannot_dispatch_uncertain_selection(dialog_type,language,index,change):
    a,b,c=row(1),row(2),row(3)
    new={'reorder':(b,a),'insert':(c,b,a),'remove':(b,)}[change]
    d=make(dialog_type,language,(a,b),new,index)
    observed=[]
    def event():
        observed.append(d.selection())
        d.selected()
        d.control('cancel'); d.save()
    d.listing.observer=event
    d.render()
    assert observed == [None,None]
    d.controller.control.assert_not_called();d.controller.save.assert_not_called()
    expected=(a,b)[index] if index>=0 else None
    assert d.selection()==(expected if expected in new else None)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('field_name',list(FIELDS))
@pytest.mark.parametrize('timing',['before','after'])
def test_failed_native_policy_write_cannot_save_partial_policy(dialog_type,language,field_name,timing):
    old=Policy(); new=Policy(2,12,13,14,'cuda:1=16',17)
    a=row(1)
    d=make(dialog_type,language,(a,),(a,),policy=old,new_policy=new)
    ctrl=getattr(d,field_name);ctrl.fault=timing
    ctrl.observer=lambda: d.save()
    with pytest.raises(RuntimeError): d.render()
    assert not d.buttons['save'].enabled and not d.buttons['cancel'].enabled
    assert d.buttons['refresh'].enabled
    d.save();d.control('pause')
    d.controller.save.assert_not_called();d.controller.control.assert_not_called()
    d.render()
    assert d._shown_policy==new.to_dict()
    for name,key in FIELDS.items(): assert getattr(d,name).value==getattr(new,key)
    assert d.buttons['save'].enabled
    d.save();d.controller.save.assert_called_once_with(new)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['pause','cancel'])
@pytest.mark.parametrize('fault',['busy','closing','stale','policy-changed','workspace-changed','checkpoint-changed','removed','duplicate','no-longer-allowed','never-allowed'])
def test_queued_native_action_rechecks_displayed_authority(dialog_type,language,action,fault):
    a=row(1)
    d=make(dialog_type,language,(a,),(a,))
    if fault=='busy': d.controller.busy=True
    elif fault=='closing': d.controller.close_pending=True
    elif fault=='stale': d.controller.current=lambda: False
    elif fault=='policy-changed': d.controller.policy=Policy(cpu=3)
    elif fault=='workspace-changed': d.controller.jobs=(replace(a,workspace='other'),)
    elif fault=='checkpoint-changed': d.controller.jobs=(replace(a,checkpoint='other.json'),)
    elif fault=='removed': d.controller.jobs=()
    elif fault=='duplicate': d.controller.jobs=(a,a)
    elif fault=='no-longer-allowed': d.controller.jobs=(replace(a,controls=()),)
    elif fault=='never-allowed': d._displayed_jobs=(replace(a,controls=()),)
    d.control(action)
    d.controller.control.assert_not_called()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('fault',['busy','closing','stale','policy-changed'])
def test_queued_save_cannot_submit_stale_form(dialog_type,language,fault):
    a=row(1);d=make(dialog_type,language,(a,),(a,))
    if fault=='busy': d.controller.busy=True
    elif fault=='closing': d.controller.close_pending=True
    elif fault=='stale': d.controller.current=lambda: False
    else: d.controller.policy=Policy(cpu=4)
    d.save();d.controller.save.assert_not_called()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('action',['pause','cancel'])
def test_valid_action_and_user_draft_survive_unchanged_render(dialog_type,language,action):
    a=row(1);d=make(dialog_type,language,(a,),(replace(a,completed=1),))
    d.memory.value=55
    d.render();d.render()
    assert d.memory.value==55
    d.control(action);d.controller.control.assert_called_once_with(a.key,action)
    d.save();d.controller.save.assert_called_once_with(Policy(memory_mib=55))

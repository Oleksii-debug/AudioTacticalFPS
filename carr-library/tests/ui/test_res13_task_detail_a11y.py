"""Localized task observations and non-disruptive native-control refresh."""
import ast
from dataclasses import dataclass, replace, asdict
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.ui import operations_dialog, operations_labels as labels

operation_details = labels.operation_details
resource_details = labels.resource_details


def native_methods():
    source = Path(operations_dialog.__file__)
    tree = ast.parse(source.read_text(encoding='utf-8'))
    factory = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                   and node.name == 'create_operations_dialog')
    dialog = next(node for node in factory.body if isinstance(node, ast.ClassDef)
                  and node.name == 'OperationsDialog')
    names = ('selection', 'selected', 'render_controls', 'render', 'control')
    methods = [node for node in dialog.body if isinstance(node, ast.FunctionDef) and node.name in names]
    result = ast.ClassDef(name='NativePolicy', bases=[], keywords=[], body=methods, decorator_list=[])
    namespace = dict(asdict=asdict, json=json, wx=SimpleNamespace(NOT_FOUND=-1),
                     task_text=labels.task_text, operation_row=labels.operation_row,
                     operation_details=operation_details, resource_details=resource_details)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[result], type_ignores=[])),
                 str(source), 'exec'), namespace)
    return namespace['NativePolicy']


NativePolicy = native_methods()


@dataclass(frozen=True)
class Row:
    kind: str = 'asr'
    id: str = '1' * 32
    workspace: str | None = 'study'
    status: str = 'running'
    completed: int | None = 0
    total: int | None = 9
    phase: str = 'Stored transcription checkpoint; verify outputs in Local speech transcription.'
    updated: str = '2026-12-01T10:00:00+00:00'
    controls: tuple = ('pause', 'cancel')
    checkpoint: str = 'transcription-jobs/' + '1' * 32 + '/job.json'
    live: bool | None = None
    unit: str = 'files'
    verification: str = 'not_performed'
    @property
    def key(self): return self.kind + ':' + self.id


KIND_UK = {'assistant':'помічник','asr':'транскрипція','document':'документ','import':'імпорт','studio':'студія','translation':'переклад','recording':'запис','media':'конвертація'}
STATE_UK = {'complete':'завершено','cancelled':'скасовано','failed':'помилка','attention':'потрібна увага','superseded':'замінено','quarantined':'у карантині','conflict':'конфлікт','timed_out':'час вичерпано','queued':'у черзі','running':'виконується','paused':'призупинено','verifying':'перевірка','prepared':'підготовлено','pending':'очікує'}
UNIT_UK = {'steps':'кроки','chunks':'частини','PCM frames':'кадри PCM','files':'файли','records':'записи','checkpoints':'контрольні точки'}


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('kind', ['assistant','asr','document','import','studio','translation','recording','media','future'])
def test_detail_kind_and_identity(language, kind):
    row = replace(Row(), kind=kind)
    text = operation_details(language, row)
    expected = KIND_UK.get(kind, kind) if language == 'uk' else kind
    assert text.splitlines()[0] == ('Тип: ' if language == 'uk' else 'Kind: ') + expected
    assert text.splitlines()[1].endswith(row.id)
    assert row.key == kind + ':' + row.id
    assert row.checkpoint in text


@pytest.mark.parametrize('language', ['uk','en'])
@pytest.mark.parametrize('state', ['complete','cancelled','failed','attention','superseded','quarantined','conflict','timed_out','queued','running','paused','verifying','prepared','pending','future'])
def test_recorded_status_not_qualification(language,state):
    row = replace(Row(), status=state)
    text = operation_details(language,row)
    expected = STATE_UK.get(state,state) if language == 'uk' else state
    assert ('Стан за журналом: ' if language == 'uk' else 'Recorded status: ') + expected in text.splitlines()
    assert ('Перевірка результатів: не виконано' if language == 'uk' else 'Output verification: not performed') in text.splitlines()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('completed,total',[(None,None),(None,0),(0,None),(0,0),(0,9),(9,9),(2**63-1,None)])
def test_counts_are_exact_or_unknown(language,completed,total):
    text=operation_details(language,replace(Row(),completed=completed,total=total))
    unknown='невідомо' if language=='uk' else 'unknown'
    for key,value in zip(('Виконано','Загальна кількість') if language=='uk' else ('Completed','Total'),(completed,total)):
        assert f'{key}: {unknown if value is None else value}' in text.splitlines()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('live',[None,False,True])
@pytest.mark.parametrize('controls',[(),('pause',),('cancel',),('pause','cancel'),('future',)])
def test_live_and_controls(language,live,controls):
    row=replace(Row(),live=live,controls=controls)
    text=operation_details(language,row)
    uk=language=='uk'
    status=('активне резервування' if uk else 'live reservation') if live is True else ('невідомо' if uk else 'unknown')
    actions=', '.join(({'pause':'призупинити','cancel':'скасувати'}.get(a,a) if uk else a) for a in controls) or ('немає' if uk else 'none')
    assert ('Поточний стан: ' if uk else 'Live state: ')+status in text.splitlines()
    assert ('Доступні дії: ' if uk else 'Available controls: ')+actions in text.splitlines()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('unit',['steps','chunks','PCM frames','files','records','checkpoints','future'])
def test_units(language,unit):
    text=operation_details(language,replace(Row(),unit=unit))
    assert ('Одиниця: ' if language=='uk' else 'Unit: ')+(UNIT_UK.get(unit,unit) if language=='uk' else unit) in text.splitlines()


PHASES = [
    'Stored assistant checkpoint; completed steps.',
    'Archived assistant approval needs review in Local assistant.',
    'Stored translation checkpoint; accepted chunks.',
    'Archived translation binding; reopen Translation to review access.',
    'Stored capture receipt; opening the saved recording verifies its PCM bytes.',
    'Stored conversion checkpoint; verify outputs in Audio and video conversion.',
    'Stored batch checkpoint; completed, duplicate or excluded files.',
    'Stored import request; verify its publication in Import centre.',
    'Stored render checkpoints; no comparable total. Verify the master in Audio Studio.',
    'Stored transcription checkpoint; verify outputs in Local speech transcription.',
    'Checkpoint needs review in its original workflow.',
]
@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('phase',PHASES)
def test_phase_localization(language,phase):
    text=operation_details(language,replace(Row(),phase=phase))
    prefix='Етап: ' if language=='uk' else 'Phase: '
    entry=next(line for line in text.splitlines() if line.startswith(prefix))
    if language=='uk':
        assert entry[len(prefix):] != phase and any('а' <= char <= 'я' for char in entry[len(prefix):])
    else: assert entry==prefix+phase


@pytest.mark.parametrize('language',['en','uk'])
def test_exact_metadata_and_unknown_values(language):
    row=replace(Row(),workspace='raw-workspace',phase='New Ω / діагностика',updated='2026-11-30T23:15:00-03:00',verification='future_verification',checkpoint='state/тест/Ω.json')
    text=operation_details(language,row)
    for value in (row.workspace,row.phase,row.updated,row.verification,row.checkpoint): assert value in text
    assert operation_details(language,None)==''


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('capacity',[0,1,1048575,1048576,1048577,2**63-1])
@pytest.mark.parametrize('active',[False,True])
def test_resource_exactness(language,capacity,active):
    lease={'id':'f'*32,'operation_id':'asr:'+'a'*32,'cpu_slots':1,'memory_bytes':capacity,'disk_bytes':capacity,'gpu_device':'cuda:0','gpu_memory_bytes':capacity,'devices':['audio:out']}
    snapshot={'schema':'carr-resource-view/1','limits':{'cpu_slots':1,'memory_bytes':capacity,'disk_bytes':capacity,'min_free_disk_bytes':capacity,'gpu_devices':[['cuda:0',capacity]],'max_leases':4},'usage':{'cpu_slots':1,'memory_bytes':capacity,'disk_bytes':capacity},'leases':[lease] if active else [],'gpu_devices_reserved':['cuda:0'] if active else [],'exclusive_devices':['audio:out'] if active else [],'measurement':'declared cooperative reservations, not measured CPU/RAM/VRAM usage'}
    before=json.dumps(snapshot,ensure_ascii=False)
    text=resource_details(language,snapshot)
    assert 'carr-resource-view/1' in text and 'cuda:0' in text
    label='Пам’ять (байти)' if language=='uk' else 'Memory (bytes)'
    assert any(line.strip()==f'{label}: {capacity}' for line in text.splitlines())
    if active: assert lease['id'] in text and lease['operation_id'] in text and 'audio:out' in text
    else: assert ('Активні резервування: немає' if language=='uk' else 'Active reservations: none') in text
    assert ('а не виміряне використання' if language=='uk' else 'not measured CPU/RAM/VRAM usage') in text
    assert json.dumps(snapshot,ensure_ascii=False)==before
    assert resource_details(language,None)==''


class Control:
    def __init__(self,value=''): self.value=value; self.writes=0; self.enabled=None
    def GetValue(self): return self.value
    def ChangeValue(self,value): self.writes+=1; self.value=value
    def Enable(self,value): self.enabled=value
    def SetFocus(self): pass


class NativeList(Control):
    def __init__(self,index): super().__init__();self.index=index;self.sets=0;self.selects=0
    def GetSelection(self):return self.index
    def Set(self,labels):self.sets+=1;self.labels=labels;self.index=-1
    def SetSelection(self,index):self.selects+=1;self.index=index


def native(language,old,new,index):
    obj=NativePolicy();obj._language=language;obj._displayed_jobs=old
    policy=SimpleNamespace(to_dict=lambda: {'test':1});obj._shown_policy=policy.to_dict()
    obj.listing=NativeList(index)
    obj.controller=SimpleNamespace(jobs=new,policy=policy,closed=False,close_pending=False,busy=False,snapshot=None,status='Updated',control=Mock(),current=lambda:True)
    for name in ('detail','cpu','memory','disk','free','gpu','maximum','production_seconds','thermal_uuid','thermal_celsius','reservations','status'):setattr(obj,name,Control())
    obj.buttons={key:Control() for key in ('refresh','pause','cancel','save')}
    return obj


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('index',[-1,0,1])
@pytest.mark.parametrize('changed',['same','phase','updated','controls','workspace','verification','checkpoint'])
def test_no_rebuild_for_unchanged_list_labels(language,index,changed):
    first,last=Row(),replace(Row(),id='2'*32)
    fields={'same':{},'phase':{'phase':'Changed'},'updated':{'updated':'New timestamp'},'controls':{'controls':()},'workspace':{'workspace':'other'},'verification':{'verification':'reviewed'},'checkpoint':{'checkpoint':'new.json'}}[changed]
    new=(replace(first,**fields),last)
    obj=native(language,(first,last),new,index)
    obj.render();obj.render()
    assert obj.listing.sets==obj.listing.selects==0 and obj.listing.index==index
    assert obj._displayed_jobs==new
    assert obj.status.writes==1
    assert obj.detail.writes==(0 if index==-1 else 1)
    if index==0:
        assert obj.selection()==new[0]
        assert obj.buttons['cancel'].enabled==('cancel' in new[0].controls)


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('change',['insert','reorder','remove','same-id-other-kind','visible-progress'])
def test_visible_change_retains_exact_identity(language,change):
    first,last=Row(),replace(Row(),id='2'*32)
    insert=replace(Row(),id='3'*32)
    new={'insert':(insert,first,last),'reorder':(last,first),'remove':(last,), 'same-id-other-kind':(replace(first,kind='assistant'),last),'visible-progress':(replace(first,completed=1),last)}[change]
    obj=native(language,(first,last),new,0);obj.render()
    assert obj.listing.sets==1 and obj.listing.selects==1
    if change in ('remove','same-id-other-kind'):
        assert obj.selection() is None and not obj.buttons['cancel'].enabled
    else:assert obj.selection().key==first.key
    obj.render();assert obj.listing.sets==1 and obj.listing.selects==1


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('missing',['workspace','phase','updated'])
def test_missing_metadata(language,missing):
    value=None if missing=='workspace' else ''
    text=operation_details(language,replace(Row(),**{missing:value}))
    keys={'workspace':('Workspace','Робочий простір'),'phase':('Phase','Етап'),'updated':('Updated','Оновлено')}
    assert f'{keys[missing][language=="uk"]}: '+('не вказано' if language=='uk' else 'not specified') in text.splitlines()


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('change',['same','capacity','lease','unknown-field','cleared'])
def test_resource_observer_does_not_replace_unchanged_text(language,change):
    obj=native(language,(Row(),),(Row(),),0)
    initial={'schema':'carr-resource-view/1','limits':{'memory_bytes':1048577},'leases':[]}
    obj.controller.snapshot=initial; obj.render()
    update={'same':dict(initial),'capacity':{**initial,'limits':{'memory_bytes':1048578}},'lease':{**initial,'leases':[{'id':'a'*32}]},'unknown-field':{**initial,'future':'Ω'},'cleared':None}[change]
    obj.controller.snapshot=update;obj.render();obj.render()
    assert obj.reservations.writes==(1 if change=='same' else 2)
    assert obj.status.writes==1 and obj.detail.writes==1
    assert obj.reservations.value==resource_details(language,update)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_current_resource_policy_fields_are_readable(language):
    snapshot = {'limits': {'production_seconds': 3600, 'thermal': {'gpu_uuid': 'GPU-exact', 'maximum_celsius': 80}}}
    result = resource_details(language, snapshot)
    expected = ('Ліміт часу виробництва (секунди): 3600', 'Температурна політика:', 'UUID GPU: GPU-exact', 'Ліміт температури (Цельсій): 80') if language == 'uk' else ('Production time limit (seconds): 3600', 'Thermal policy:', 'GPU UUID: GPU-exact', 'Temperature limit (Celsius): 80')
    assert all(value in result for value in expected)
    assert snapshot['limits']['thermal']['gpu_uuid'] == 'GPU-exact'

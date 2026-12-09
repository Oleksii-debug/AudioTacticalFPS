"""Exercise the actual saved-job handler with simulated native modal events."""
import ast
import inspect
import json
from types import SimpleNamespace

import pytest
from carr_library.ui import assistant_dialog


class Control:
    def __init__(self):
        self.enabled = True
        self.value = None
        self.focuses = 0

    def Disable(self):
        self.enabled = False

    def Enable(self, value=True):
        self.enabled = value

    def SetFocus(self):
        self.focuses += 1

    def ChangeValue(self, value):
        self.value = value


def handler():
    source = ast.parse(inspect.getsource(assistant_dialog.show_assistant))
    node = next(n for n in source.body[0].body if isinstance(n, ast.FunctionDef) and n.name == 'jobs')
    # Expose closure state as test namespace variables without changing the
    # handler's decisions. No native wx event loop or real execution is claimed.
    node.body[0] = ast.copy_location(ast.Global(names=node.body[0].names), node.body[0])
    code = compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), '<jobs>', 'exec')
    e = dict(job_id='old', plan='old', approved_inputs='old', studio_results=('old',),
             busy=False, alive=True, current=True, dialog=object(), json=json,
             frame=SimpleNamespace(library=SimpleNamespace(root='root')),
             buttons={key: Control() for key in ('run', 'schedule', 'studio')},
             review=Control(), instruction=Control(), events=[], reports=[])
    # The extracted closure must retain the real dialog's language binding.
    e['_'] = assistant_dialog.dialog_translator(e['frame'], assistant_dialog._UK)
    complete = SimpleNamespace(id='saved', status='complete', completed=1, total=1,
                               results=({'production_plan': {}},), message='saved')
    attention = SimpleNamespace(id='saved', status='attention', completed=1, total=1,
                                results=complete.results, message='changed')
    record = dict(data_dir='root', plan={'schema':'carr-assistant-plan/1','steps':[], 'summary':''})
    e.update(answer=1, modal=lambda: None, row=complete, latest=complete, record=record,
             error_at=None, attention=attention)
    def call(name, value):
        e['events'].append(name)
        if e['error_at'] == name:
            raise ValueError('damaged ' + name)
        if e.get('change_at') == name:
            e['current'] = False
        return value
    e['service'] = SimpleNamespace(jobs=lambda: call('list', (e['row'],)),
        store=SimpleNamespace(load=lambda identity: call('load', e['record'])),
        get=lambda identity: call('get', e['latest']),
        review_instruction=lambda identity: call('review', '{}'))
    def modal():
        e['modal']()
        return e['answer']
    e['wx'] = SimpleNamespace(ID_OK=1, SingleChoiceDialog=lambda *args: SimpleNamespace(
        ShowModal=modal, GetSelection=lambda:0, Destroy=lambda: e['events'].append('destroy')))
    def invalidate():
        e.update(job_id=None, plan=None, approved_inputs=None, studio_results=())
        for control in e['buttons'].values():
            control.Disable()
    def offer(row):
        e['studio_results'] = row.results if row.status == 'complete' else ()
        e['buttons']['studio'].Enable(bool(e['studio_results']))
    def change_busy(kind):
        e['buttons']['run'].Enable(bool(e['job_id'] or e['plan']))
        e['buttons']['schedule'].Enable(bool(e['job_id'] or e['plan']))
    e.update(invalidate=invalidate, offer_studio_results=offer, change_busy=change_busy,
             report=e['reports'].append, library_current=lambda: e['current'])
    exec(code, e)
    return e


def no_authority(e):
    assert e['job_id'] is None and e['plan'] is None and e['approved_inputs'] is None
    assert e['studio_results'] == ()
    assert not any(c.enabled for c in e['buttons'].values())


@pytest.mark.parametrize('point', ['list', 'load'])
def test_failed_inventory_or_load_clears_previous_authority(point):
    e = handler()
    e['error_at'] = point
    e['jobs']()
    no_authority(e)
    assert any('damaged' in report for report in e['reports'])


def test_changed_owner_in_modal_never_loads_job():
    e = handler()
    e['modal'] = lambda: e.update(current=False)
    e['jobs']()
    no_authority(e)
    assert e['events'] == ['list', 'destroy']


def test_closed_dialog_in_modal_never_loads_job():
    e = handler()
    e['modal'] = lambda: e.update(alive=False)
    e['jobs']()
    assert e['events'] == ['list', 'destroy']


@pytest.mark.parametrize('point', ['load', 'get', 'review'])
def test_changed_owner_during_checkpoint_read_never_offers_result(point):
    e = handler()
    e['change_at'] = point
    if point == 'review':
        e['record']['requires_reapproval'] = True
    e['jobs']()
    no_authority(e)
    assert e['instruction'].value is None


def test_stale_completed_result_is_not_offered_after_refresh():
    e = handler()
    e['latest'] = e['attention']
    e['jobs']()
    assert e['job_id'] == 'saved'
    assert e['studio_results'] == () and not e['buttons']['studio'].enabled
    assert 'attention' in e['reports'][-1]


def test_restored_review_failure_is_inert_and_reported():
    e = handler()
    e['record']['requires_reapproval'] = True
    e['error_at'] = 'review'
    e['jobs']()
    no_authority(e)
    assert any('damaged review' in report for report in e['reports'])


def test_valid_reopen_and_cancelled_selection_remain_available():
    e = handler()
    e['jobs']()
    assert e['job_id'] == 'saved' and e['buttons']['run'].enabled and e['buttons']['studio'].enabled
    e['answer'] = 0
    e['jobs']()
    assert e['job_id'] == 'saved' and e['buttons']['studio'].enabled


def test_restored_job_is_only_an_unapproved_draft():
    e = handler()
    e['record']['requires_reapproval'] = True
    e['jobs']()
    no_authority(e)
    assert e['instruction'].value == '{}'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('authority', ['requires_reapproval', 'moved_directory'])
def test_restored_permission_notice_is_localized_without_rewriting_original_authority(language, authority):
    e = handler()
    e['frame'].ui_language = language
    e['_'] = assistant_dialog.dialog_translator(e['frame'], assistant_dialog._UK)
    if authority == 'requires_reapproval':
        e['record']['requires_reapproval'] = True
    else:
        e['record']['data_dir'] = 'another-root'
    e['record']['plan']['scope'] = {'output_root': 'C:/Original {scope}/Україна', 'allow_full_backup': False}
    e['record']['plan']['steps'] = [{'op': 'library.extract', 'args': {'name': 'exact.txt'}}]
    e['row'].message = 'Restored plan requires review and a new approval; its original paths were preserved.'
    before = json.dumps(e['record'], ensure_ascii=False, sort_keys=True)
    original_plan = json.dumps(e['record']['plan'], ensure_ascii=False, indent=2)
    e['jobs']()
    no_authority(e)
    assert e['instruction'].value == '{}'
    assert json.dumps(e['record'], ensure_ascii=False, sort_keys=True) == before
    assert original_plan in e['reports'][-1]
    if language == 'uk':
        assert e['reports'][-1].startswith('Відновлений план потребує перегляду й нового дозволу;')
        assert 'Початкова затверджена область дозволів і кроки:' in e['reports'][-1]
        assert 'Збережене завдання та його початкові дозволи залишаються незмінними.' in e['reports'][-1]
        assert 'Original approved scope' not in e['reports'][-1]
    else:
        assert e['reports'][-1].startswith(e['row'].message)
        assert 'Original approved scope and steps:' in e['reports'][-1]
        assert 'The saved job and its original permissions remain unchanged.' in e['reports'][-1]


def test_unknown_saved_job_diagnostic_retains_literal_braces_and_paths():
    e = handler()
    e['frame'].ui_language = 'uk'
    e['_'] = assistant_dialog.dialog_translator(e['frame'], assistant_dialog._UK)
    e['record']['requires_reapproval'] = True
    message = 'Unrecognised {diagnostic}: C:/record/{library}/точні байти'
    e['row'].message = message
    e['jobs']()
    no_authority(e)
    assert e['reports'][-1].startswith(message + '\n')


def test_scheduled_run_started_in_modal_keeps_active_authority():
    e = handler()
    e['modal'] = lambda: e.update(busy=True)
    e['jobs']()
    assert e['events'] == ['list', 'destroy']
    assert e['job_id'] == 'old' and e['studio_results'] == ('old',)

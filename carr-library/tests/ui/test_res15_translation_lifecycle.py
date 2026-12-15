"""Exercise exact nested translation UI handlers with synthetic controls.

This is not a native wx or provider qualification.
"""
import ast
import json
import os
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.assistant.translation_state import rendered_translation
from tests.assistant.test_translation import ready, submit

def handlers():
    default = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/translation_dialog.py'
    tree = ast.parse(Path(os.environ.get('RES15_TRANSLATION_SOURCE', default)).read_text(encoding='utf-8'))
    # Extract the real scope helper when present, not a permissive mock.
    # The baseline handlers predate this helper.
    names = ('begin', 'jobs')
    if any(isinstance(n, ast.FunctionDef) and n.name == 'scope_current' for n in ast.walk(tree)):
        names = ('scope_current', *names)
    found = {name: [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name] for name in names}
    assert all(len(v) == 1 for v in found.values())
    wrapper = ast.parse('''def factory():
    busy, alive = False, True
    closing = False
    export_request = None
    history_request = None
    policy_admission_failed = False
    current_job, source_codes, target_codes, structured_source = 'old', [], [], None
    def state(**changes):
        nonlocal busy, alive
        busy = changes.get('busy', busy)
        alive = changes.get('alive', alive)
        return busy, alive, current_job
    return begin, jobs, state
''')
    wrapper.body[0].body[-1:-1] = [found[n][0] for n in names]
    return compile(ast.fix_missing_locations(wrapper), '<production handlers>', 'exec')


@pytest.fixture
def ui(tmp_path):
    library = NS(root=tmp_path)
    job = dict(source_language='uk', target_language='en', title='Saved', source_text='Текст',
               receipts=[{'text': 'Text'}], approval={'profile_fingerprint': 'p', 'budget_micros': 1500000},
               profile={'name': 'Local', 'endpoint': 'local'})
    service = NS(root=tmp_path, list=Mock(return_value=[dict(id='new', title='Saved', status='ready', completed=1, total=2, target='en')]), jobs=NS(load=Mock(return_value=job)))
    chooser = NS(ShowModal=Mock(return_value=1), GetSelection=Mock(return_value=0), Destroy=Mock())
    frame = NS(library=library, working=False, _closing=False, run_job=Mock())
    cancel = Event()
    controller = NS(reviewed='old approval', task_policy=None, terminology_selection=None)
    controls = {n: Mock() for n in ('source', 'target', 'provider', 'job_title', 'glossary', 'selected', 'result_view', 'budget', 'rate', 'background')}
    env = dict(frame=frame, scoped_library=library, service=service, cancel=cancel, controller=controller,
               dialog=object(), wx=NS(ID_OK=1, NOT_FOUND=-1, SingleChoiceDialog=Mock(return_value=chooser)),
               profiles=[NS(fingerprint='p')], controls=Mock(), report=Mock(),
               preference_store=None, preference_project='library',
               t=lambda s, **kw: 'UK:' + s.format(**kw), Path=Path, Decimal=Decimal, json=json,
               rendered_translation=rendered_translation, **controls)
    exec(handlers(), env)
    begin, jobs, state = env['factory']()
    return NS(**env, begin=begin, jobs=jobs, state=state, chooser=chooser)


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_old_callbacks_cannot_settle_new_job(ui, terminal):
    ui.frame.working = False
    def accept(*args, **kw):
        ui.frame.working = True
        return True
    ui.frame.run_job.side_effect = accept
    complete, error = Mock(), Mock()
    assert ui.begin('Translate', Mock(), complete, error)
    args, cb = ui.frame.run_job.call_args
    assert args[0] == 'UK:Translate'
    cb[terminal]('first')
    ui.frame.working = False
    assert ui.begin('Next', Mock(), Mock(), Mock())
    cb['done']('late')
    cb['failed']('late')
    assert ui.state()[0] is True
    assert complete.call_count + error.call_count == 1
    with pytest.raises(InterruptedError):
        args[1]()


@pytest.mark.parametrize('mode', ['reject', 'exception', 'cancel', 'close'])
def test_submission_guard(ui, mode):
    operation = Mock()
    def submit(*args, **kwargs):
        if mode == 'exception':
            raise RuntimeError('submission failed')
        if mode == 'reject':
            return False
        ui.frame.working = True
        return True
    ui.frame.run_job.side_effect = submit
    assert ui.begin('Translate', operation, Mock()) is (mode in ('cancel', 'close'))
    if mode == 'cancel':
        ui.cancel.set()
    if mode == 'close':
        ui.state(alive=False)
    with pytest.raises(InterruptedError):
        ui.frame.run_job.call_args.args[1]()
    operation.assert_not_called()
    if mode in ('reject', 'exception'):
        assert ui.state()[0] is False


@pytest.mark.parametrize('phase', ['busy', 'closed', 'library-before', 'library-modal', 'busy-modal', 'closed-modal', 'cancel', 'invalid'])
def test_saved_job_rejects_stale_context(ui, phase):
    if phase == 'busy':
        ui.state(busy=True)
    elif phase == 'closed':
        ui.state(alive=False)
    elif phase == 'library-before':
        ui.frame.library = NS(root=ui.service.root)
    elif phase.endswith('-modal'):
        def modal():
            if phase == 'library-modal':
                ui.frame.library = NS(root=ui.service.root)
            elif phase == 'busy-modal':
                ui.state(busy=True)
            else:
                ui.state(alive=False)
            return 1
        ui.chooser.ShowModal.side_effect = modal
    elif phase == 'cancel':
        ui.chooser.ShowModal.return_value = 0
    else:
        ui.chooser.GetSelection.return_value = -1
    ui.jobs(None)
    ui.service.jobs.load.assert_not_called()
    assert ui.state()[2] == 'old'
    assert ui.controller.reviewed == 'old approval'
    ui.selected.ChangeValue.assert_not_called()
    if phase in ('busy', 'closed', 'library-before'):
        ui.service.list.assert_not_called()
    else:
        ui.chooser.Destroy.assert_called_once()
    if phase in ('busy-modal', 'closed-modal', 'cancel'):
        ui.chooser.GetSelection.assert_not_called()


def test_saved_job_load_error_preserves_old_identity(ui):
    ui.service.jobs.load.side_effect = ValueError('bad receipt')
    ui.jobs(None)
    assert ui.state()[2] == 'old'
    assert ui.controller.reviewed == 'old approval'
    ui.selected.ChangeValue.assert_not_called()
    ui.chooser.Destroy.assert_called_once()


def test_saved_job_success_preserves_text_and_invalidates_approval(ui):
    ui.jobs(None)
    assert ui.state()[2] == 'new'
    assert ui.controller.reviewed is None
    ui.selected.ChangeValue.assert_called_once_with('Текст')
    ui.result_view.ChangeValue.assert_called_once_with('Text')
    ui.rate.ChangeValue.assert_called_once_with('')
    ui.budget.ChangeValue.assert_called_once_with('1.5')
    ui.chooser.Destroy.assert_called_once()
    assert ui.chooser.GetSelection.call_count == 1
    assert ui.wx.SingleChoiceDialog.call_args.args[2] == 'UK:Translation jobs'


def export_handlers():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/translation_dialog.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    names = ('scope_current', 'begin', 'stopped', 'export', 'new', 'jobs')
    found = {name: [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
             for name in names}
    assert all(len(nodes) == 1 for nodes in found.values())
    wrapper = ast.parse('''def factory(identity):
    busy, alive, current_job = False, True, identity
    closing = False
    export_request = None
    history_request = None
    source_codes, target_codes, structured_source = [], [], None
    policy_admission_failed = False
    def state():
        return busy, alive, current_job
    return export, new, jobs, state
''')
    wrapper.body[0].body[-1:-1] = [found[name][0] for name in names]
    return compile(ast.fix_missing_locations(wrapper), '<production translation export handlers>', 'exec')


@pytest.fixture
def export_ui(ready, tmp_path):
    service, selected, _, transport = ready
    original = tmp_path / 'original.txt'
    original.write_bytes('Reviewed original — Український текст.\r\nSecond paragraph.\n'.encode())
    identity = submit(service, selected, original.read_bytes().decode('utf-8'))
    assert service.resume(identity)['status'] == 'complete'
    retained = service.jobs.path(identity).read_bytes()
    calls = len(transport.calls)
    library = NS(root=service.root)
    frame = NS(library=library, working=False, _closing=False, cancel_event=Event())
    queued, reports = [], []

    def run_job(label, operation, *, done, failed):
        frame.working = True
        queued.append((operation, done, failed))
        return True

    def finish():
        operation, done, failed = queued.pop(0)
        try:
            result = operation()
        except Exception as error:
            frame.working = False
            failed(error)
        else:
            frame.working = False
            done(result)

    frame.run_job = Mock(side_effect=run_job)
    parent = tmp_path / 'exports'
    parent.mkdir()
    chooser = NS(ShowModal=Mock(return_value=1), GetPath=Mock(return_value=str(parent)), Destroy=Mock())
    history = NS(ShowModal=Mock(return_value=1), GetSelection=Mock(return_value=0), Destroy=Mock())
    fields = {name: Mock() for name in ('source', 'target', 'provider', 'job_title', 'glossary',
                                      'selected', 'result_view', 'budget', 'rate', 'background')}
    env = dict(service=service, frame=frame, scoped_library=library, cancel=Event(),
               dialog=object(), controller=NS(reviewed=None, terminology_selection=None, task_policy=None),
               wx=NS(ID_OK=1, NOT_FOUND=-1, DirDialog=Mock(return_value=chooser),
                     SingleChoiceDialog=Mock(return_value=history)),
               profiles=[selected], preference_store=None, preference_project='library',
               controls=Mock(), load_profiles=lambda: True, report=reports.append,
               t=lambda value, **values: value.format(**values), Path=Path, Decimal=Decimal, json=json,
               rendered_translation=rendered_translation, uuid4=lambda: NS(hex='d' * 32), **fields)
    exec(export_handlers(), env)
    export, new, jobs, state = env['factory'](identity)
    return NS(**env, export=export, new=new, jobs=jobs, state=state, chooser=chooser, history=history,
              finish=finish, queued=queued, reports=reports, identity=identity, original=original,
              original_bytes=original.read_bytes(), retained=retained, transport=transport, calls=calls,
              destination=parent / ('Translation-' + identity[:8] + '-dddddddd'))


def assert_export_inputs_unchanged(view):
    assert view.original.read_bytes() == view.original_bytes
    assert view.service.jobs.path(view.identity).read_bytes() == view.retained
    assert len(view.transport.calls) == view.calls


@pytest.mark.parametrize('boundary', ['constructor', 'modal', 'path', 'destroy'])
def test_translation_export_drops_job_replaced_in_native_choice(export_ui, boundary):
    view = export_ui
    def changed(value):
        view.new(None)
        return value
    if boundary == 'constructor':
        view.wx.DirDialog.side_effect = lambda *a, **k: changed(view.chooser)
    elif boundary == 'modal':
        view.chooser.ShowModal.side_effect = lambda: changed(1)
    elif boundary == 'path':
        view.chooser.GetPath.side_effect = lambda: changed(str(view.destination.parent))
    else:
        view.chooser.Destroy.side_effect = lambda: changed(None)
    view.export(None)
    while view.queued:
        view.finish()
    assert not view.destination.exists()
    view.frame.run_job.assert_not_called()
    view.chooser.Destroy.assert_called_once()
    assert view.state() == (False, True, None)
    assert view.reports[-1].startswith('New translation:')
    assert_export_inputs_unchanged(view)


def test_translation_export_reselecting_same_saved_job_revokes_chooser(export_ui):
    view = export_ui
    def reselect():
        view.jobs(None)
        return str(view.destination.parent)
    view.chooser.GetPath.side_effect = reselect
    view.export(None)
    assert view.state() == (False, True, view.identity)
    view.history.Destroy.assert_called_once()
    view.frame.run_job.assert_not_called()
    assert not view.destination.exists()
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('change', ['pause', 'library', 'working', 'closing'])
def test_translation_export_rechecks_authority_after_native_path(export_ui, change):
    view = export_ui
    def changed():
        if change == 'pause':
            view.cancel.set()
        elif change == 'library':
            view.frame.library = NS(root=view.service.root)
        else:
            setattr(view.frame, '_closing' if change == 'closing' else 'working', True)
        return str(view.destination.parent)
    view.chooser.GetPath.side_effect = changed
    view.export(None)
    view.frame.run_job.assert_not_called()
    view.chooser.Destroy.assert_called_once()
    assert not view.destination.exists()
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('change', ['new', 'closing'])
def test_translation_export_rechecks_authority_before_queued_worker(export_ui, change):
    view = export_ui
    view.export(None)
    assert len(view.queued) == 1
    if change == 'new':
        view.new(None)
    else:
        view.frame._closing = True
    view.finish()
    assert not view.destination.exists()
    assert not any('saved in:' in report for report in view.reports)
    assert_export_inputs_unchanged(view)


def test_translation_export_revoked_before_real_marker_publication(export_ui, monkeypatch):
    from carr_library.assistant import translation
    view = export_ui
    write = translation.write_export
    def publish(path, *args, **kwargs):
        if path.name == 'translation-provenance.json':
            view.new(None)
        return write(path, *args, **kwargs)
    monkeypatch.setattr(translation, 'write_export', publish)
    view.export(None)
    view.finish()
    assert view.destination.is_dir()
    assert not (view.destination / 'translation-provenance.json').exists()
    assert view.reports[-1].startswith('New translation:')
    assert not any('saved in:' in report for report in view.reports)
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_translation_export_old_terminal_cannot_replace_new_job_status(export_ui, terminal):
    view = export_ui
    view.export(None)
    if terminal == 'failed':
        view.destination.mkdir()
    def new_during_settlement():
        view.controls.side_effect = None
        view.new(None)
    view.controls.side_effect = new_during_settlement
    view.finish()
    assert (view.destination / 'translation-provenance.json').exists() is (terminal == 'done')
    assert view.state() == (False, True, None)
    assert view.reports[-1].startswith('New translation:')
    assert not any('saved in:' in report for report in view.reports)
    assert_export_inputs_unchanged(view)


def test_translation_export_native_reentry_queues_one_copy(export_ui):
    view = export_ui
    def reenter():
        view.export(None)
        return 1
    view.chooser.ShowModal.side_effect = reenter
    view.export(None)
    view.wx.DirDialog.assert_called_once()
    assert len(view.queued) == 1
    view.finish()
    assert (view.destination / 'translation-provenance.json').is_file()
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('interruption', ['cancel', 'exception', 'reject'])
def test_translation_export_releases_abandoned_request_for_explicit_retry(export_ui, interruption):
    view = export_ui
    if interruption == 'cancel':
        view.chooser.ShowModal.return_value = 0
    elif interruption == 'exception':
        view.wx.DirDialog.side_effect = RuntimeError('Synthetic native chooser unavailable')
    else:
        original_run = view.frame.run_job.side_effect
        view.frame.run_job.side_effect = lambda *a, **k: False
    view.export(None)
    assert not view.queued and not view.destination.exists()
    view.chooser.ShowModal.return_value = 1
    view.wx.DirDialog.side_effect = None
    if interruption == 'reject':
        view.frame.run_job.side_effect = original_run
    view.export(None)
    assert len(view.queued) == 1
    view.finish()
    assert (view.destination / 'translation-provenance.json').is_file()
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('previous_pause', [False, True])
def test_translation_export_preserves_real_original_and_provenance(export_ui, previous_pause):
    view = export_ui
    if previous_pause:
        view.cancel.set()
    view.export(None)
    view.finish()
    assert (view.destination / 'original.txt').read_bytes() == view.original_bytes
    provenance = json.loads((view.destination / 'translation-provenance.json').read_text(encoding='utf-8'))
    assert provenance['job_id'] == view.identity
    assert provenance['source_is_immutable'] is True
    assert provenance['quotation_authority'] is False
    for name, digest in provenance['files'].items():
        assert sha256((view.destination / name).read_bytes()).hexdigest() == digest
    assert view.reports[-1].endswith(str(view.destination))
    assert_export_inputs_unchanged(view)


@pytest.mark.parametrize('boundary', ['constructor', 'modal', 'selection', 'destroy'])
def test_saved_history_rejects_new_workspace_during_native_choice(export_ui, boundary):
    view = export_ui

    def changed(value):
        view.new(None)
        return value

    if boundary == 'constructor':
        view.wx.SingleChoiceDialog.side_effect = lambda *a, **k: changed(view.history)
    elif boundary == 'modal':
        view.history.ShowModal.side_effect = lambda: changed(1)
    elif boundary == 'selection':
        view.history.GetSelection.side_effect = lambda: changed(0)
    else:
        view.history.Destroy.side_effect = lambda: changed(None)
    view.jobs(None)
    assert view.state() == (False, True, None)
    view.selected.ChangeValue.assert_not_called()
    view.frame.run_job.assert_not_called()
    view.history.Destroy.assert_called_once()
    assert view.reports[-1].startswith('New translation:')
    assert_export_inputs_unchanged(view)

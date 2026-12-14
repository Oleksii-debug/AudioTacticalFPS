"""Exercise actual translation dialog closures with controlled native boundaries."""
import ast
from decimal import Decimal
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
import carr_library


def callbacks(frame, service, *, current_job=None):
    override = os.environ.get('RES09_DIALOG_SOURCE')
    path = (Path(override) if override else Path(carr_library.__file__).resolve().parent
            / 'ui/translation_dialog.py')
    content = path.read_text(encoding='utf-8')
    if override:
        content = 'def show_translation():\n' + content
    tree = ast.parse(content)
    show = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'show_translation')
    helpers = {n.name: n for n in show.body if isinstance(n, ast.FunctionDef)}
    factory = ast.parse('''
def harness(frame, service, current_job):
    alive, busy = True, False
    closing = False
    export_request = None
    history_request = None
    source_codes, target_codes, structured_source = [], [], None
    # Lifecycle/read-only history checks carry no provider execution authority.
    policy_admission_failed, preference_store, preference_project = False, None, 'library'
    scoped_library = frame.library
    cancel = Event()
    report, controls = Mock(), Mock()
    controller = SimpleNamespace(reviewed=('old preview',), task_policy=None,
                                 terminology_selection=None, check_policy=Mock())
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetSelection.return_value = 0
    wx = SimpleNamespace(ID_OK=1, ID_CLOSE=2, NOT_FOUND=-1, SingleChoiceDialog=Mock(return_value=chooser),
                         DirDialog=Mock(return_value=chooser), YES=1, YES_NO=2,
                         NO_DEFAULT=4, ICON_QUESTION=8, MessageBox=Mock(return_value=1))
    dialog = Mock()
    profiles = [SimpleNamespace(fingerprint='fp', provider='qwen-translation-local')]
    t = lambda message, **kwargs: message.format(**kwargs)
    QWEN_TRANSLATION_PROVIDER = 'qwen-translation-local'
    LOCAL_TRANSLATION_PROVIDERS = {QWEN_TRANSLATION_PROVIDER}
    from carr_library.ui.translation_dialog import supports_background
    from carr_library.ui.translation_terminology import terminology_key
    from carr_library.assistant.models import canonical
    edit_terminology = Mock(return_value=(True, [[['Original', 'Оригінал']]]))
    terminology_fragments = Mock(return_value=[{'text': 'Original text', 'translatable': True}])
    rendered_translation = Mock(return_value='Porch 123')
    source_text = Mock(return_value='Retained document')
    capture_text = Mock(return_value={'documents': [{}]})
    def profile():
        return profiles[0]
    source, target, provider, job_title, glossary, selected, result_view, budget, rate, background = [Mock() for _ in range(10)]
    background.GetValue.return_value = ''
    provider.GetSelection.return_value = 0
    source.GetValue.return_value = 'en'
    target.GetValue.return_value = 'uk'
    def values():
        return profile(), selected.GetValue(), source.GetValue(), target.GetValue(), '0'
    def state():
        return busy, current_job, controller.reviewed
    def languages_state():
        return source_codes, target_codes
    def change_job():
        nonlocal current_job
        current_job = 'different-job'
    def change_review():
        controller.reviewed = object()
    def change_structure():
        nonlocal structured_source
        structured_source = {'documents': [{'new': True}]}
    def stopped():
        return cancel.is_set()
    def lifecycle():
        return alive, closing, cancel.is_set()
    return SimpleNamespace(begin=begin, jobs=jobs, charges=charges, export=export, state=state, close=close, cancel=cancel,
        report=report, controls=controls, chooser=chooser, selected=selected, rate=rate, change_job=change_job,
        rendered=rendered_translation, languages_state=languages_state, load_languages=load_languages,
        source=source, target=target, provider=provider, job_title=job_title, glossary=glossary,
        result_view=result_view, budget=budget, choose_documents=choose_documents,
        preserve_structure=preserve_structure, change_review=change_review,
        change_structure=change_structure, capture_text=capture_text,
        review_terms=review_terms, controller=controller, editor=edit_terminology,
        terms_message=wx.MessageBox, active_profile=profiles[0], background=background,
        history_factory=wx.SingleChoiceDialog, dialog=dialog, lifecycle=lifecycle)
''').body[0]
    factory.body[-1:-1] = [helpers[name] for name in ('begin', 'close', 'jobs', 'load_languages',
                            'charges', 'export', 'scope_current', 'captured',
                            'choose_documents', 'preserve_structure',
                            'source_selection_snapshot', 'source_selection_current', 'review_terms') if name in helpers]
    namespace = dict(globals())
    # The extracted closures still perform production-relative imports. Resolve
    # those imports from their real package, not the test module's package.
    namespace['__package__'] = 'carr_library.ui'
    exec(compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])), str(path), 'exec'), namespace)
    return namespace['harness'](frame, service, current_job)


@pytest.fixture
def scenario(tmp_path):
    frame = SimpleNamespace(working=False, _closing=False, library=SimpleNamespace(root=tmp_path))
    captured = []
    def start(label, operation, **kw):
        captured.append((operation, kw))
        frame.working = True
        return True
    frame.run_job = Mock(side_effect=start)
    result = dict(id='new-job', title='Книга', status='paused', completed=1, total=2, target='en')
    job = dict(title='Книга', source_language='uk', target_language='en', source_text='Ґанок 123', receipts=[{'text':'Porch 123'}], approval=dict(profile_fingerprint='fp',budget_micros=0),profile=dict(name='Local',endpoint='http://127.0.0.1:5000'))
    service = SimpleNamespace(root=tmp_path, list=Mock(return_value=[result]), jobs=SimpleNamespace(load=Mock(return_value=job)),
                              charge_report=Mock(return_value={'cost': 0}), export=Mock(return_value={'path': 'new'}))
    return frame, service, captured


@pytest.mark.parametrize('first,second',[('done','done'),('done','failed'),('failed','done'),('failed','failed')])
def test_terminal_callback_exactly_once(scenario, first, second):
    frame, service, captured = scenario
    h = callbacks(frame, service)
    complete, fail = Mock(), Mock()
    assert h.begin('translation', Mock(), complete, fail)
    kw = captured[0][1]
    kw[first]('first'); kw[second]('second')
    assert complete.call_count + fail.call_count == 1
    assert h.controls.call_count == 2


@pytest.mark.parametrize('late',['done','failed'])
def test_previous_callback_does_not_release_next_worker(scenario, late):
    frame, service, captured = scenario
    h = callbacks(frame, service)
    first, second = Mock(), Mock()
    assert h.begin('first', Mock(), first)
    frame.working = False
    captured[0][1]['done']('first')
    assert h.begin('second', Mock(), second)
    captured[0][1][late]('stale')
    assert h.state()[0] is True
    first.assert_called_once_with('first')
    second.assert_not_called()


@pytest.mark.parametrize('event',['cancel','close','decline','settled'])
def test_deferred_operation_cannot_start_after_invalidated_admission(scenario,event):
    frame, service, captured = scenario
    h = callbacks(frame, service)
    operation = Mock()
    if event == 'decline':
        frame.run_job = lambda label, worker, **kw: (captured.append((worker, kw)) or False)
    h.begin('translation', operation, Mock())
    if event == 'cancel': h.cancel.set()
    elif event == 'close': h.close()
    elif event == 'settled': captured[0][1]['done']('done')
    with pytest.raises(InterruptedError): captured[0][0]()
    operation.assert_not_called()


def test_submission_exception_releases_busy_and_reports(scenario):
    frame, service, _ = scenario
    h = callbacks(frame, service)
    frame.run_job.side_effect = OSError('synthetic submission failure')
    error = Mock()
    assert h.begin('translation', Mock(), Mock(), error) is False
    assert h.state()[0] is False
    assert isinstance(error.call_args.args[0], OSError)


def test_normal_operation_and_completion(scenario):
    frame, service, captured = scenario
    h = callbacks(frame, service)
    complete = Mock()
    assert h.begin('translation', lambda:'result', complete)
    worker, kw = captured[0]
    kw['done'](worker())
    complete.assert_called_once_with('result')
    assert h.state()[0] is False


@pytest.mark.parametrize('prior',[None,'previous-job'])
def test_failed_saved_job_load_preserves_display_binding(scenario,prior):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job=prior)
    service.jobs.load.side_effect = ValueError('checkpoint damaged')
    h.jobs(None)
    assert h.state()[1:] == (prior, ('old preview',))
    h.selected.ChangeValue.assert_not_called()
    h.chooser.Destroy.assert_called_once()


def test_successful_saved_job_revokes_preview_and_stale_price(scenario):
    frame, service, _ = scenario
    h = callbacks(frame, service)
    h.jobs(None)
    assert h.state()[1:] == ('new-job', None)
    h.rate.ChangeValue.assert_called_once_with('')
    h.selected.ChangeValue.assert_called_once_with('Ґанок 123')


@pytest.mark.parametrize('when',['before','during'])
def test_changed_library_never_admits_old_saved_job(scenario,when):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job='previous-job')
    other = SimpleNamespace(root=service.root / 'other')
    if when == 'before': frame.library = other
    else:
        def switched():
            frame.library = other
            return 1
        h.chooser.ShowModal.side_effect = switched
    h.jobs(None)
    service.jobs.load.assert_not_called()
    assert h.state()[1] == 'previous-job'


def test_busy_job_selection_is_ignored(scenario):
    frame, service, captured = scenario
    h = callbacks(frame, service)
    h.begin('translation', Mock(), Mock())
    h.jobs(None)
    service.list.assert_not_called()


@pytest.mark.parametrize('prior', [None, 'previous-job'])
def test_failed_saved_derivative_render_preserves_entire_display(scenario, prior):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job=prior)
    h.rendered.side_effect = ValueError('synthetic derivative render rejected')
    h.jobs(None)
    assert h.state()[1:] == (prior, ('old preview',))
    assert h.languages_state() == ([], [])
    for widget in (h.source, h.target, h.provider, h.job_title, h.glossary,
                   h.selected, h.result_view, h.budget, h.rate):
        # History now reads the editable state; no setter or other mutation
        # is allowed on failed preparation.
        assert all(call[0] in ('GetValue', 'GetSelection') for call in widget.mock_calls)
    h.background.ChangeValue.assert_not_called()
    h.report.assert_called_once_with('synthetic derivative render rejected')
    h.chooser.Destroy.assert_called_once()


@pytest.mark.parametrize('failure', [False, True])
def test_qwen_without_language_inventory_does_not_select_empty_choice(scenario, failure):
    frame, service, _ = scenario
    service.languages = Mock(return_value=())
    if failure:
        service.languages.side_effect = ValueError('synthetic missing inventory')
    h = callbacks(frame, service)
    h.load_languages()
    assert h.languages_state() == ([], [])
    h.source.SetItems.assert_called_once_with([])
    h.source.SetSelection.assert_not_called()
    h.target.SetSelection.assert_not_called()
    h.controls.assert_called_once()


def test_qwen_with_language_inventory_selects_valid_indices(scenario):
    frame, service, _ = scenario
    service.languages = Mock(return_value=[
        {'language': 'en', 'name': 'English', 'targets': ['uk']},
        {'language': 'uk', 'name': 'Ukrainian', 'targets': ['en']},
    ])
    h = callbacks(frame, service)
    h.load_languages()
    assert h.languages_state() == (['en', 'uk'], ['en', 'uk'])
    h.source.SetSelection.assert_called_once_with(0)
    h.target.SetSelection.assert_called_once_with(1)


def switch_scope(frame, service, kind):
    if kind == 'identity':
        frame.library = SimpleNamespace(root=service.root)
    elif kind == 'root':
        frame.library.root = service.root / 'other'
    else:
        frame.library = None


@pytest.mark.parametrize('kind', ['identity', 'root', 'closed'])
def test_scope_change_blocks_worker_admission(scenario, kind):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    switch_scope(frame, service, kind)
    assert h.begin('resume', Mock(), Mock()) is False
    frame.run_job.assert_not_called()


@pytest.mark.parametrize('kind', ['identity', 'root', 'closed'])
def test_scope_change_blocks_deferred_worker(scenario, kind):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    operation = Mock()
    assert h.begin('resume', operation, Mock())
    switch_scope(frame, service, kind)
    with pytest.raises(InterruptedError):
        captured[0][0]()
    operation.assert_not_called()


@pytest.mark.parametrize('kind', ['identity', 'root', 'closed'])
@pytest.mark.parametrize('terminal', ['done', 'failed'])
def test_stale_worker_terminal_does_not_render_old_workspace(scenario, kind, terminal):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    complete, fail = Mock(), Mock()
    assert h.begin('resume', Mock(), complete, fail)
    switch_scope(frame, service, kind)
    captured[0][1][terminal]('old workspace payload')
    assert h.state()[0] is False
    complete.assert_not_called()
    fail.assert_not_called()
    assert 'library changed' in h.report.call_args.args[0]


@pytest.mark.parametrize('kind', ['identity', 'root', 'closed'])
def test_scope_change_blocks_saved_charge_read(scenario, kind):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job='previous-job')
    switch_scope(frame, service, kind)
    h.charges(None)
    service.charge_report.assert_not_called()


@pytest.mark.parametrize('kind', ['identity', 'root', 'closed'])
@pytest.mark.parametrize('when', ['before', 'modal'])
def test_scope_change_blocks_export(scenario, kind, when):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    h.chooser.GetPath.return_value = str(service.root.parent)
    if when == 'before':
        switch_scope(frame, service, kind)
    else:
        def changed():
            switch_scope(frame, service, kind)
            return 1
        h.chooser.ShowModal.side_effect = changed
    h.export(None)
    frame.run_job.assert_not_called()
    service.export.assert_not_called()
    assert 'library changed' in h.report.call_args.args[0]


def test_current_scope_can_read_charge_and_export(scenario):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    h.chooser.GetPath.return_value = str(service.root.parent)
    h.charges(None)
    service.charge_report.assert_called_once_with('previous-job')
    h.export(None)
    assert len(captured) == 1
    # The actual export closure captures the current job before the modal.
    assert captured[0][0]() == {'path': 'new'}
    assert service.export.call_args.args[0] == 'previous-job'
    assert service.export.call_args.args[1].parent == service.root.parent


def test_changed_job_during_export_modal_is_not_admitted(scenario):
    frame, service, captured = scenario
    h = callbacks(frame, service, current_job='previous-job')
    h.chooser.GetPath.return_value = str(service.root.parent)
    def changed():
        h.change_job()
        return 1
    h.chooser.ShowModal.side_effect = changed
    h.export(None)
    frame.run_job.assert_not_called()
    service.export.assert_not_called()


@pytest.mark.parametrize('route', ['documents', 'structure'])
@pytest.mark.parametrize('change', ['saved_job', 'close', 'library', 'text', 'title', 'review', 'structure'])
def test_retired_source_chooser_cannot_replace_newer_selection(scenario, monkeypatch, route, change):
    from carr_library.ui import translation_sources
    frame, service, submitted = scenario
    h = callbacks(frame, service)
    h.selected.GetValue.return_value = 'Original text'
    h.job_title.GetValue.return_value = 'Original title'

    def retired(*args):
        if change == 'saved_job':
            h.change_job()
        elif change == 'close':
            h.close()
        elif change == 'library':
            frame.library = SimpleNamespace(root=service.root)
        elif change == 'text':
            h.selected.GetValue.return_value = 'New text'
        elif change == 'title':
            h.job_title.GetValue.return_value = 'New title'
        elif change == 'review':
            h.change_review()
        else:
            h.change_structure()
        return {'documents': [{}]} if route == 'documents' else 1

    if route == 'documents':
        monkeypatch.setattr(translation_sources, 'choose_translation_sources', retired)
        h.choose_documents()
    else:
        h.chooser.ShowModal.side_effect = retired
        h.preserve_structure()
        h.chooser.Destroy.assert_called_once()
    assert not submitted
    h.capture_text.assert_not_called()
    h.selected.ChangeValue.assert_not_called()


@pytest.mark.parametrize('route', ['documents', 'structure'])
def test_current_source_chooser_retains_exact_selected_input(scenario, monkeypatch, route):
    from carr_library.ui import translation_sources
    frame, service, submitted = scenario
    h = callbacks(frame, service)
    h.selected.GetValue.return_value = 'Original text'
    h.job_title.GetValue.return_value = 'Original title'
    if route == 'documents':
        monkeypatch.setattr(translation_sources, 'choose_translation_sources',
                            lambda *args: {'documents': [{}]})
        h.choose_documents()
        assert not submitted
    else:
        h.chooser.GetSelection.return_value = 1
        h.preserve_structure()
        assert len(submitted) == 1
        operation, callbacks_ = submitted[0]
        result = operation()
        frame.working = False
        callbacks_['done'](result)
        assert h.capture_text.call_args.args == ('Original text',)
        assert h.capture_text.call_args.kwargs['title'] == 'Original title'
        assert h.capture_text.call_args.kwargs['markdown'] is True
    h.selected.ChangeValue.assert_called_once_with('Retained document')
    assert h.state()[2] is None


def test_late_structure_worker_does_not_replace_changed_source(scenario):
    frame, service, submitted = scenario
    h = callbacks(frame, service)
    h.selected.GetValue.return_value = 'Original text'
    h.job_title.GetValue.return_value = 'Original title'
    h.preserve_structure()
    assert len(submitted) == 1
    operation, callbacks_ = submitted[0]
    result = operation()
    h.selected.GetValue.return_value = 'Replacement source'
    frame.working = False
    callbacks_['done'](result)
    h.selected.ChangeValue.assert_not_called()
    assert h.state()[2] == ('old preview',)


@pytest.mark.parametrize('boundary', ['list', 'modal', 'selection', 'destroy'])
@pytest.mark.parametrize('change', ['job', 'review', 'closing', 'working'])
def test_retired_history_chooser_cannot_replace_current_job(scenario, boundary, change):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job='previous-job')

    def changed(value):
        if change == 'job':
            h.change_job()
        elif change == 'review':
            h.change_review()
        elif change == 'closing':
            frame._closing = True
        else:
            frame.working = True
        return value

    if boundary == 'list':
        service.list.side_effect = lambda: changed([dict(id='new-job', title='Saved',
            status='paused', completed=1, total=2, target='en')])
    elif boundary == 'modal':
        h.chooser.ShowModal.side_effect = lambda: changed(1)
    elif boundary == 'selection':
        h.chooser.GetSelection.side_effect = lambda: changed(0)
    else:
        h.chooser.Destroy.side_effect = lambda: changed(None)
    h.jobs(None)
    service.jobs.load.assert_not_called()
    h.selected.ChangeValue.assert_not_called()
    assert h.state()[1] == ('different-job' if change == 'job' else 'previous-job')


def test_history_reentry_keeps_one_native_chooser_and_allows_next_attempt(scenario):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job='previous-job')

    def nested():
        h.chooser.ShowModal.side_effect = None
        h.jobs(None)
        return 1

    h.chooser.ShowModal.side_effect = nested
    h.jobs(None)
    service.list.assert_called_once()
    service.jobs.load.assert_called_once_with('new-job')
    h.chooser.Destroy.assert_called_once()
    assert h.state()[1] == 'new-job'
    h.jobs(None)
    assert service.jobs.load.call_count == 2


@pytest.mark.parametrize('boundary', ['list', 'constructor', 'modal', 'selection', 'destroy', 'load'])
@pytest.mark.parametrize('field', ['selected', 'job_title', 'glossary', 'background', 'budget',
                                   'rate', 'source', 'target', 'provider', 'terms'])
def test_history_preserves_newer_unsaved_inputs(scenario, boundary, field):
    frame, service, _ = scenario
    h = callbacks(frame, service, current_job=None)
    h.controller.reviewed = None
    editable = (h.selected, h.job_title, h.glossary, h.background, h.budget, h.rate)
    choices = (h.source, h.target, h.provider)
    for widget in editable:
        widget.GetValue.return_value = 'old draft'
    for widget in choices:
        widget.GetSelection.return_value = 0
    sentinel = ('new reviewed terms',)
    if field == 'terms':
        getter, newer = None, sentinel
    else:
        widget = getattr(h, field)
        getter = widget.GetSelection if field in ('source', 'target', 'provider') else widget.GetValue
        newer = 1 if field in ('source', 'target', 'provider') else 'нові дані'

    def changed(value):
        if getter is None:
            h.controller.terminology_selection = sentinel
        else:
            getter.return_value = newer
        return value

    mock, value = {
        'list': (service.list, service.list.return_value),
        'constructor': (h.history_factory, h.chooser),
        'modal': (h.chooser.ShowModal, 1),
        'selection': (h.chooser.GetSelection, 0),
        'destroy': (h.chooser.Destroy, None),
        'load': (service.jobs.load, service.jobs.load.return_value),
    }[boundary]
    mock.side_effect = lambda *args, **kwargs: changed(value)
    h.jobs(None)
    assert h.state()[1:] == (None, None)
    for widget in editable + (h.result_view,):
        widget.ChangeValue.assert_not_called()
    for widget in choices:
        widget.SetSelection.assert_not_called()
        widget.SetItems.assert_not_called()
    if getter is None:
        assert h.controller.terminology_selection is sentinel
    else:
        assert getter.return_value == newer
    if boundary != 'load':
        service.jobs.load.assert_not_called()
    else:
        service.jobs.load.assert_called_once_with('new-job')
        h.rendered.assert_not_called()


def test_history_snapshot_failure_releases_request(scenario):
    frame, service, _ = scenario
    h = callbacks(frame, service)
    h.selected.GetValue.side_effect = OSError('native control unavailable')
    h.jobs(None)
    service.list.assert_not_called()
    h.selected.ChangeValue.assert_not_called()
    h.report.assert_called_once_with('native control unavailable')
    h.selected.GetValue.side_effect = None
    h.jobs(None)
    service.jobs.load.assert_called_once_with('new-job')
    assert h.state()[1] == 'new-job'


def configure_terminology(h, route):
    from carr_library.providers import LOCAL_TRANSLATION_PROVIDER, HYMT_CONTEXT_MODEL
    from carr_library.ui.translation_terminology import terminology_key
    h.selected.GetValue.return_value = 'Original text'
    h.job_title.GetValue.return_value = 'Original title'
    if route == 'local':
        h.active_profile.provider = LOCAL_TRANSLATION_PROVIDER
        h.active_profile.model = HYMT_CONTEXT_MODEL
        h.active_profile.local = True
        h.active_profile.credential_ref = None
    key = terminology_key(h.active_profile, 'Original text', 'en', 'uk', None)
    h.controller.terminology_selection = (key, '[[["Original","Старий"]]]')
    return key


@pytest.mark.parametrize('route', ['local', 'clear'])
@pytest.mark.parametrize('change', ['saved_job', 'close', 'library', 'text', 'review',
                                    'terminology', 'policy', 'account', 'pair', 'structure'])
def test_retired_terminology_modal_preserves_current_authority(scenario, route, change):
    frame, service, submitted = scenario
    h = callbacks(frame, service)
    configure_terminology(h, route)
    observed = []

    def retired(*args):
        if change == 'saved_job':
            h.change_job()
        elif change == 'close':
            h.close()
        elif change == 'library':
            frame.library = SimpleNamespace(root=service.root)
        elif change == 'text':
            h.selected.GetValue.return_value = 'New text'
        elif change == 'review':
            h.change_review()
        elif change == 'terminology':
            h.controller.terminology_selection = object()
        elif change == 'policy':
            h.controller.task_policy = object()
        elif change == 'account':
            h.active_profile.fingerprint = 'replacement'
        elif change == 'pair':
            h.target.GetValue.return_value = 'de'
        else:
            h.change_structure()
        observed.append((h.controller.terminology_selection, h.controller.reviewed))
        return (True, [[['Original', 'Оригінал']]]) if route == 'local' else 1

    modal = h.editor if route == 'local' else h.terms_message
    modal.side_effect = retired
    h.review_terms()
    modal.assert_called_once()
    assert len(observed) == 1
    assert h.controller.terminology_selection is observed[0][0]
    assert h.controller.reviewed is observed[0][1]
    h.controls.assert_not_called()
    assert not submitted


@pytest.mark.parametrize('route', ['local', 'clear'])
@pytest.mark.parametrize('accepted', [True, False])
def test_current_terminology_modal_changes_only_on_acceptance(scenario, route, accepted):
    frame, service, submitted = scenario
    h = callbacks(frame, service)
    key = configure_terminology(h, route)
    old = h.controller.terminology_selection
    preview = h.controller.reviewed
    if route == 'local':
        h.editor.return_value = (accepted, [[['Original', 'Оригінал']]])
    else:
        h.terms_message.return_value = 1 if accepted else 0
    h.review_terms()
    (h.editor if route == 'local' else h.terms_message).assert_called_once()
    if accepted:
        assert h.controller.reviewed is None
        if route == 'local':
            assert h.controller.terminology_selection[0] == key
            assert json.loads(h.controller.terminology_selection[1]) == [[['Original', 'Оригінал']]]
        else:
            assert h.controller.terminology_selection is None
        h.controls.assert_called_once()
    else:
        assert h.controller.terminology_selection is old
        assert h.controller.reviewed is preview
        h.controls.assert_not_called()
    assert not submitted


@pytest.mark.parametrize('previous_stop', [False, True])
def test_workspace_failed_native_close_keeps_original_stop_and_allows_retry(scenario, previous_stop):
    frame, service, _ = scenario
    h = callbacks(frame, service)
    if previous_stop:
        h.cancel.set()
    h.dialog.EndModal.side_effect = [RuntimeError('Native close failed'), None]
    h.close()
    assert h.lifecycle() == (True, False, previous_stop)
    h.report.assert_called_once_with('Native close failed')
    h.close()
    assert h.lifecycle() == (False, True, True)
    h.close()
    assert h.dialog.EndModal.call_count == 2


@pytest.mark.parametrize('fail', [False, True])
def test_workspace_close_rejects_reentrant_close_and_new_worker(scenario, fail):
    frame, service, _ = scenario
    h = callbacks(frame, service)
    operation = Mock()
    def dismiss(code):
        h.close()
        assert h.begin('New work', operation, Mock()) is False
        if fail:
            raise RuntimeError('Native close failed')
    h.dialog.EndModal.side_effect = dismiss
    h.close()
    h.dialog.EndModal.assert_called_once_with(2)
    frame.run_job.assert_not_called()
    operation.assert_not_called()
    assert h.lifecycle() == ((True, False, False) if fail else (False, True, True))
    if fail:
        assert h.begin('Retry work', operation, Mock()) is True
        frame.run_job.assert_called_once()


def test_workspace_failed_native_close_does_not_cancel_admitted_worker(scenario):
    frame, service, queued = scenario
    h = callbacks(frame, service)
    operation, completed = Mock(return_value='retained result'), Mock()
    assert h.begin('Translate', operation, completed)
    h.dialog.EndModal.side_effect = RuntimeError('Native close failed')
    h.close()
    assert h.lifecycle() == (True, False, False)
    work, callbacks_ = queued.pop()
    result = work()
    frame.working = False
    callbacks_['done'](result)
    completed.assert_called_once_with('retained result')
    operation.assert_called_once()
    assert h.state()[0] is False

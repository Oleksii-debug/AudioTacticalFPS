"""Actual saved evidence and UI approval/lifetime boundaries; no model inference."""
from dataclasses import replace
from hashlib import sha256
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.providers import ProfileStore, ProviderProfile
from carr_library.research.grounded_answers import (
    EvidenceSelection, GroundedClaim, GroundedResult, GroundedSupport)
from carr_library.ui import grounded_research as ui


class Frame:
    def __init__(self, library, workspace, topic):
        self.library, self.active = library, (workspace, topic)
        self.working = self.busy = self._closing = False
        self.ui_language = 'en'
        self.cancel_event = Event()
        self.jobs = []

    def run_job(self, title, operation, *, done, failed):
        self.working = self.busy = True
        self.cancel_event.clear()
        self.jobs.append((operation, done, failed))

    def complete(self):
        operation, done, failed = self.jobs.pop(0)
        try:
            value = operation()
        except Exception as error:
            self.working = self.busy = False
            failed(error)
        else:
            self.working = self.busy = False
            done(value)


class View:
    def __init__(self):
        self.chosen = None
        self.report, self.set_busy, self.loaded = Mock(), Mock(), Mock()
        self.set_review, self.show_result, self.set_citations, self.show_source = (Mock() for _ in range(4))
        self.confirm = Mock(return_value=True)

    def inputs(self, records, profiles):
        return self.chosen


@pytest.fixture
def research(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source research')
    topic = app.create_topic(workspace, 'Selected topic')
    other = app.create_topic(workspace, 'Unselected topic')
    for edition, count in (('first', 17), ('second', 29)):
        app.add_text(workspace, 'Counted survey', f'The survey recorded {count} sealed parcels.',
                     work_id='survey', edition_id=edition, edition=edition)
        hit, = app.search(workspace, str(count))
        app.save_hit(workspace, topic, hit.ref, hit.revision, 'PRIVATE NOTE NEVER SENT')
    foreign, = app.search(workspace, '17')
    app.save_hit(workspace, other, foreign.ref, foreign.revision, 'OTHER TOPIC NOTE')
    profile = ProviderProfile('local-test', 'Local test model', 'openai-compatible',
                              'http://127.0.0.1:18089/v1', 'local-test-model', ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    frame, view = Frame(app, workspace, topic), View()
    factory = Mock(return_value=object())
    controller = ui.GroundedResearchController(frame, view, store=store, gateway_factory=factory)
    controller.load()
    frame.complete()
    rows = controller.records
    selections = tuple(EvidenceSelection(row.topic_id, row.evidence_id, row.checksum) for row in rows)
    view.chosen = ui.ResearchInputs(selections, 'Compare the recorded parcel counts.', 'answer', profile)
    return SimpleNamespace(app=app, frame=frame, view=view, controller=controller, factory=factory,
                           profile=profile, store=store, rows=rows, other=other)


def preview(research):
    research.controller.preview()
    research.frame.complete()
    assert research.controller.prepared is not None
    return research.controller.prepared


def draft(prepared):
    source = prepared.sources[0]
    return GroundedResult('draft', None, prepared.mode, prepared.language,
        (GroundedClaim('This is a generated test claim, not model inference.',
                       (GroundedSupport(source.source_id, source.anchor),)),),
        prepared.sources, prepared.snapshot_sha256)


def test_load_and_preview_authenticate_selected_sources_without_model_call_or_private_notes(research):
    prepared = preview(research)
    assert len(prepared.sources) == 2
    assert {source.topic_id for source in prepared.sources} == {research.frame.active[1]}
    text = research.view.set_review.call_args.args[0]
    assert all(source.anchor.quote in text and source.citation in text for source in prepared.sources)
    assert 'PRIVATE NOTE' not in text and 'OTHER TOPIC' not in text
    assert 'PRIVATE NOTE' not in prepared.request.text
    research.factory.assert_not_called()


def test_preview_is_not_approval_and_single_use_permission_binds_exact_data(research, monkeypatch):
    research.controller.run()
    assert not research.frame.jobs
    prepared = preview(research)
    generated = Mock(return_value=draft(prepared))
    monkeypatch.setattr(ui, 'generate_grounded_answer', generated)
    research.controller.run()
    assert research.controller.prepared is None and research.controller.reviewed is None
    research.factory.assert_not_called()
    research.frame.complete()
    args, kwargs = generated.call_args
    permit = kwargs['approval']
    assert args[:2] == (research.app, prepared) and args[3] == research.profile
    assert permit.mode == 'LOCAL_ONLY' and permit.allow_loopback
    assert permit.budget_micros == 0 and permit.max_calls == 1
    assert permit.profile_fingerprint == research.profile.fingerprint
    assert permit.request_hashes == (prepared.request.fingerprint(research.profile),)
    assert kwargs['profile_store'] is research.store
    research.view.show_result.assert_called_with(draft(prepared).render_text(), focus=True)
    research.controller.run()
    assert not research.frame.jobs
    assert generated.call_count == research.factory.call_count == 1


def test_declined_native_consent_does_not_create_gateway_or_queue_request(research):
    preview(research)
    research.view.confirm.return_value = False
    research.controller.run()
    assert not research.frame.jobs and research.controller.prepared is not None
    research.factory.assert_not_called()


@pytest.mark.parametrize('when', ['before', 'during'])
@pytest.mark.parametrize('field', ['instruction', 'mode', 'profile', 'selections'])
def test_changed_exact_inputs_cannot_reuse_review_or_confirmation(research, when, field):
    preview(research)

    def change():
        chosen = research.view.chosen
        value = {'instruction': 'A different question', 'mode': 'summary',
                 'profile': replace(research.profile, model='another-model'),
                 'selections': chosen.selections[:1]}[field]
        research.view.chosen = replace(chosen, **{field: value})
        return True

    if when == 'before':
        change()
    else:
        research.view.confirm.side_effect = lambda *args: change()
    research.controller.run()
    assert not research.frame.jobs
    research.factory.assert_not_called()


@pytest.mark.parametrize('change', ['topic', 'library', 'data', 'closing'])
def test_changed_scope_in_confirmation_prevents_private_transfer(research, tmp_path, change):
    preview(research)

    def confirm(*args):
        if change == 'topic':
            research.frame.active = research.frame.active[0], research.other
        elif change == 'library':
            research.frame.library = LibraryApp(tmp_path / 'different')
        elif change == 'data':
            research.app.database = tmp_path / 'different.sqlite'
        else:
            research.frame._closing = True
        return True

    research.view.confirm.side_effect = confirm
    research.controller.run()
    assert not research.frame.jobs
    research.factory.assert_not_called()


def test_missing_model_leaves_explicit_unavailable_route_without_a_call(research):
    research.view.chosen = replace(research.view.chosen, profile=None)
    preview(research)
    assert research.view.set_review.call_args.kwargs['ready'] is False
    research.controller.run()
    assert not research.frame.jobs
    research.factory.assert_not_called()


def test_empty_selection_renders_actual_local_abstention_without_approval_or_gateway(research):
    research.view.chosen = replace(research.view.chosen, selections=(), profile=None)
    research.controller.preview()
    research.frame.complete()
    assert research.controller.prepared is None
    assert 'Abstained: no saved, verified evidence was selected.' == research.view.show_result.call_args.args[0]
    research.view.confirm.assert_not_called()
    research.factory.assert_not_called()


def test_cancel_before_worker_runs_consumes_approval_without_contacting_model(research):
    preview(research)
    research.controller.run()
    research.controller.stop()
    research.frame.complete()
    research.factory.assert_not_called()
    assert research.controller.prepared is None and not research.controller.busy
    assert 'cancelled' in research.view.report.call_args.args[0]


def test_close_and_late_callbacks_do_not_touch_destroyed_widgets(research):
    preview(research)
    research.controller.run()
    research.controller.dispose()
    for value in vars(research.view).values():
        if isinstance(value, Mock):
            value.reset_mock()
    research.frame.complete()
    research.factory.assert_not_called()
    for value in vars(research.view).values():
        if isinstance(value, Mock):
            value.assert_not_called()


def test_current_worker_failure_never_reuses_consumed_consent(research, monkeypatch):
    prepared = preview(research)
    generated = Mock(side_effect=ValueError('Exact synthetic failure'))
    monkeypatch.setattr(ui, 'generate_grounded_answer', generated)
    research.controller.run()
    research.frame.complete()
    assert not research.controller.busy and research.controller.prepared is None
    assert 'Exact synthetic failure' in research.view.report.call_args.args[0]
    research.controller.run()
    assert not research.frame.jobs
    generated.assert_called_once()
    assert prepared.sources


def test_citation_navigation_reverifies_source_without_another_model_call(research, monkeypatch):
    prepared = preview(research)
    generated = Mock(return_value=draft(prepared))
    monkeypatch.setattr(ui, 'generate_grounded_answer', generated)
    research.controller.run()
    research.frame.complete()
    research.controller.open_citation(0)
    research.frame.complete()
    source = prepared.sources[0]
    research.view.show_source.assert_called_once_with(source.citation + '\n\n' + source.anchor.quote, focus=True)
    assert generated.call_count == research.factory.call_count == 1
    path = research.app.assets.resolve(source.anchor.identity.asset_sha256)
    path.write_bytes(b'Changed original')
    research.view.show_source.reset_mock()
    research.controller.open_citation(0)
    research.frame.complete()
    research.view.show_source.assert_not_called()
    assert generated.call_count == research.factory.call_count == 1


def test_citation_list_uses_only_actual_supports_with_the_same_navigation_mapping(research, monkeypatch):
    prepared = preview(research)
    second = prepared.sources[1]
    result = replace(draft(prepared), claims=(GroundedClaim('Second selected source only.',
        (GroundedSupport(second.source_id, second.anchor),)),))
    monkeypatch.setattr(ui, 'generate_grounded_answer', Mock(return_value=result))
    research.controller.run()
    research.frame.complete()
    research.view.set_citations.assert_called_with((second,))
    research.controller.open_citation(0)
    research.frame.complete()
    research.view.show_source.assert_called_once_with(second.citation + '\n\n' + second.anchor.quote, focus=True)
    research.controller.open_citation(1)
    assert not research.frame.jobs


def test_summary_uses_locale_and_retains_source_text(research):
    research.frame.ui_language = 'uk'
    research.view.chosen = replace(research.view.chosen, mode='summary', instruction='Підсумуй точні кількості.')
    prepared = preview(research)
    assert prepared.mode == 'summary' and prepared.language == 'uk'
    assert {row.anchor.quote for row in prepared.sources} == {row.anchor.quote for row in research.rows}


def test_profile_filter_never_admits_remote_or_credentialed_connections(research):
    assert ui.eligible_profile(research.profile)
    remote = replace(research.profile, endpoint='https://model.example.test/v1', local=False)
    assert not ui.eligible_profile(remote)
    assert not ui.eligible_profile(SimpleNamespace(local=True, provider='openai-compatible',
                                                   capabilities=('llm',), credential_ref='credential'))


def test_failed_job_admission_restores_controls(research):
    research.frame.run_job = Mock(return_value=False)
    research.controller.preview()
    assert not research.controller.busy
    research.view.set_busy.assert_called_with(False)
    research.factory.assert_not_called()


def test_request_cannot_send_after_scope_changes_while_queued(research, monkeypatch):
    prepared = preview(research)
    generated = Mock(return_value=draft(prepared))
    monkeypatch.setattr(ui, 'generate_grounded_answer', generated)
    research.controller.run()
    research.frame.active = research.frame.active[0], research.other
    research.frame.complete()
    research.factory.assert_not_called()
    generated.assert_not_called()


def test_source_assets_and_saved_notes_remain_unchanged_after_ui_preview(research):
    paths = {row.anchor.identity.asset_sha256: research.app.assets.resolve(row.anchor.identity.asset_sha256)
             for row in research.rows}
    before = {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}
    preview(research)
    assert {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()} == before
    assert research.app.evidence(*research.frame.active) == research.rows


@pytest.fixture
def native_protocol(monkeypatch):
    """The actual form constructor with native widget calls recorded, not simulated Windows proof."""
    import sys
    controls = []

    class Control:
        def __init__(self, kind, parent=None, **options):
            self.kind, self.parent, self.options = kind, parent, options
            self.name, self.value, self.label = '', options.get('value', ''), options.get('label', '')
            self.choices, self.checked, self.selection = list(options.get('choices', [])), set(), -1
            self.enabled, self.default, self.focused = True, False, False
            self.bindings, self.destroyed, self.modal_result = {}, False, None
            controls.append(self)
        def Bind(self, event, callback): self.bindings[event] = callback
        def SetName(self, value): self.name = value
        def SetMinSize(self, value): pass
        def SetMaxLength(self, value): self.maximum = value
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape = value
        def Wrap(self, value): pass
        def Add(self, *args, **kwargs): pass
        def SetInsertionPoint(self, value): pass
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def ChangeValue(self, value): self.value = value
        def GetValue(self): return self.value
        def SetItems(self, value): self.choices, self.checked, self.selection = list(value), set(), -1
        def IsChecked(self, index): return index in self.checked
        def Enable(self, value): self.enabled = value
        def SetFocus(self): self.focused = True
        def SetDefault(self): self.default = True
        def EndModal(self, value): self.modal_result = value
        def ShowModal(self): return wx.ID_CANCEL
        def Destroy(self): self.destroyed = True

    wx = SimpleNamespace(Platform='__WXGTK__', NOT_FOUND=-1)
    for kind in ('Dialog', 'BoxSizer', 'StaticText', 'TextCtrl', 'Choice', 'CheckListBox', 'Button', 'ListBox'):
        setattr(wx, kind, lambda *args, kind=kind, **kwargs: Control(kind, *args, **kwargs))
    flags = ('DEFAULT_DIALOG_STYLE RESIZE_BORDER VERTICAL HORIZONTAL ALL EXPAND LEFT RIGHT ALIGN_RIGHT '
             'TE_MULTILINE TE_READONLY ID_CANCEL ID_ANY ID_OK EVT_BUTTON EVT_CLOSE EVT_CHOICE EVT_TEXT '
             'EVT_LISTBOX EVT_CHECKLISTBOX').split()
    for number, name in enumerate(flags):
        setattr(wx, name, 1 << number)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx, controls


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_form_has_localized_labels_readonly_outputs_and_explicit_empty_selection(research, native_protocol, language):
    wx, controls = native_protocol
    research.frame.ui_language = language
    view = ui.NativeGroundedResearch(research.frame)
    view.controller.records, view.controller.profiles = research.rows, (research.profile,)
    view.loaded(research.rows, (research.profile,))
    t = ui.dialog_translator(research.frame, ui.UK)
    assert view.task.name == t('Task') and view.model.name == t('Local model connection')
    assert view.evidence.name == t('Saved quotations; Space selects, maximum {count}', count=ui.MAX_SELECTIONS)
    assert view.model.selection == -1 and not view.evidence.checked
    assert not view.buttons['run'].enabled and not view.buttons['stop'].enabled
    assert view.instruction.maximum == ui.MAX_INSTRUCTION_CHARS
    for control in (view.source, view.review, view.result, view.status):
        assert control.options['style'] & wx.TE_READONLY
        position = controls.index(control)
        assert controls[position - 1].kind == 'StaticText'
        assert controls[position - 1].label == control.name
    assert all(row.anchor.quote not in str(view.evidence.choices) for row in research.rows)
    view.evidence.checked = {1}
    view.model.SetSelection(0)
    view.instruction.ChangeValue('Selected evidence only')
    value = view.inputs(research.rows, (research.profile,))
    assert value.selections == (EvidenceSelection(research.rows[1].topic_id,
        research.rows[1].evidence_id, research.rows[1].checksum),)
    assert value.profile is research.profile


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_summary_prefill_preserves_user_instruction_and_invalidates_review(research, native_protocol, language):
    research.frame.ui_language = language
    view = ui.NativeGroundedResearch(research.frame)
    view.task.SetSelection(1)
    view.task_changed()
    assert view.instruction.GetValue() == view.t(
        'Summarize the selected source excerpts and cite the evidence for each point.')
    view.instruction.ChangeValue('Do not replace my selected focus.')
    view.task_changed()
    assert view.instruction.GetValue() == 'Do not replace my selected focus.'
    assert view.controller.prepared is None and not view.buttons['run'].enabled


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_consent_defaults_to_cancel_and_names_exact_local_destination(research, native_protocol, language):
    research.frame.ui_language = language
    wx, controls = native_protocol
    view = ui.NativeGroundedResearch(research.frame)
    prepared = preview(research)
    offset = len(controls)
    assert view.confirm(prepared, research.profile) is False
    created = controls[offset:]
    details = next(row for row in created if row.kind == 'TextCtrl')
    assert research.profile.endpoint in details.value and research.profile.model in details.value
    assert details.options['style'] & wx.TE_READONLY
    buttons = [row for row in created if row.kind == 'Button']
    assert [(row.name, row.default) for row in buttons] == [
        (view.t('Approve one local request'), False), (view.t('Cancel'), True)]
    assert created[0].destroyed and view.confirmation is None
    research.factory.assert_not_called()


def test_academic_action_guards_topic_and_uses_integrated_dialog(research, monkeypatch):
    from carr_library.ui.academic_tools import AcademicActions
    opened = Mock()
    monkeypatch.setattr(ui, 'open_grounded_research', opened)
    research.frame.report = Mock()
    actions = AcademicActions(research.frame)
    actions.grounded_answer()
    opened.assert_called_once_with(research.frame)
    research.frame.active = research.frame.active[0], None
    actions.grounded_answer()
    assert opened.call_count == 1
    assert 'research topic' in research.frame.report.call_args.args[0]

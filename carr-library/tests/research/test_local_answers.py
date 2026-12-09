"""Real library/evidence/ledger contracts; synthetic transport is not model QA."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway, ProviderProfile
from carr_library.research.local_answers import (SCHEMA, generate_research, prepare_research,
    render_research, research_prompt, research_request, save_research)


def response(*, status='answer', claims=None, reason=''):
    return dict(schema=SCHEMA, status=status, claims=claims if claims is not None else
        [dict(text='The observation lasted 37 minutes.', evidence=['E1'])], reason=reason)


@pytest.fixture
def research(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research')
    topic = app.create_topic(workspace, 'Selected original evidence')
    raw = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
    app.add_text(workspace, 'Original edition', raw, authors=('Synthetic author',), edition='First')
    hit, = app.search(workspace, raw)
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'PRIVATE NOTE NOT FOR MODEL')
    other = app.create_workspace('Other library')
    app.add_text(other, 'Private other source', 'OTHER WORKSPACE MUST NOT BE SENT')
    selected = prepare_research(app, workspace, topic, 'How long did the observation last?')
    profile = ProviderProfile('local-fixture', 'Synthetic local response', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    state = SimpleNamespace(app=app, workspace=workspace, topic=topic, raw=raw, evidence=evidence,
        selected=selected, profile=profile, store=store, calls=[], document=response(), after=None)
    class Transport:
        def post(self, profile, route, body, headers, **options):
            state.calls.append(json.loads(body))
            if state.after:
                state.after()
            return json.dumps(dict(model=profile.model, choices=[dict(index=0, finish_reason='stop',
                message=dict(role='assistant', content=json.dumps(state.document)))]), ensure_ascii=False).encode()
    state.gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    return state


def generate(state, *, selected=None, operation=None, **options):
    selected = selected or state.selected
    request = research_request(selected)
    approval = JobApproval(uuid4().hex, state.profile.fingerprint,
        (request.fingerprint(state.profile),), allow_loopback=True)
    return generate_research(state.app, selected, state.gateway, state.profile,
        approval=approval, operation_id=operation or uuid4().hex, profile_store=state.store, **options)


def test_actual_scoped_evidence_is_separate_from_generated_prose(research):
    original = research.app.evidence(research.workspace, research.topic)
    draft = generate(research)
    assert len(research.calls) == 1
    wire = research.calls[0]
    assert wire['response_format'] == {'type': 'json_object'}
    assert 'PRIVATE NOTE' not in str(wire) and 'OTHER WORKSPACE' not in str(wire)
    assert research.raw in wire['messages'][0]['content']
    assert draft.status == 'answer' and draft.claims[0].evidence == ('E1',)
    text = render_research(draft)
    assert 'generated reasoning, not a verified quotation' in text
    assert json.dumps(research.raw, ensure_ascii=False) in text
    anchor = original[0].anchor
    assert f'edition={anchor.identity.edition_id}; revision={anchor.identity.revision}' in text
    assert f'offsets=[{anchor.start},{anchor.end})' in text
    assert 'Segment 1 (unpaginated)' in text
    assert research.app.evidence(research.workspace, research.topic) == original


def test_related_source_abstention_keeps_no_answer_claims(research):
    selected = prepare_research(research.app, research.workspace, research.topic,
        'What temperature was measured?')
    research.document = response(status='abstain', claims=[], reason='The excerpt contains no measured temperature.')
    draft = generate(research, selected=selected)
    assert draft.status == 'abstain' and draft.claims == ()
    assert 'Abstained: insufficient evidence.' in render_research(draft)
    # This proves the protocol, not the actual model's answer-support accuracy.


def test_empty_topic_abstains_without_a_model_or_profile(research):
    topic = research.app.create_topic(research.workspace, 'No evidence')
    selected = prepare_research(research.app, research.workspace, topic, 'Де наведено вимір?', language='uk')
    draft = generate_research(research.app, selected)
    assert draft.status == 'abstain' and not draft.model and not research.calls
    assert 'Утримання від відповіді' in render_research(draft)
    with pytest.raises(ValueError):
        save_research(research.app, draft)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['answer', 'summary'])
def test_prompt_requires_all_four_fields_and_uses_only_selected_locale_examples(language, mode):
    prompt = research_prompt(language, mode=mode)
    answer = json.loads(prompt.split('evidence):\n', 1)[1].split('\n', 1)[0])
    abstain = json.loads(prompt.split('unsupported):\n', 1)[1].split('\n', 1)[0])
    assert list(answer) == list(abstain) == ['schema', 'status', 'reason', 'claims']
    assert answer['reason'] == '' and answer['claims'][0]['evidence'] == ['E1']
    assert abstain['status'] == 'abstain' and abstain['claims'] == []
    if language == 'uk':
        assert abstain['reason'] == 'Надані уривки не підтверджують запитуваного факту.'
        assert 'The supplied excerpts do not establish' not in prompt
        assert 'in Ukrainian, never English' in prompt
    else:
        assert abstain['reason'] == 'The supplied excerpts do not establish the requested fact.'


@pytest.mark.parametrize('language,mode,expected', [
    ('en', 'answer', '6045022411b3cd0cd723ee90908c2548275a6e1042bc66facbb6db8c70d8468a'),
    ('uk', 'answer', 'd05cc6821a3c4e8a5fca15e815b7af6214736dedcc6e5eed82346df5bcfdd5ae'),
    ('en', 'summary', '03017118348c2d93e9d238672ebbc4ee6da092ad629bdd4bf0e6d2b58bcd23f1'),
    ('uk', 'summary', '97398443b3ca217b11f5d080cf6af1090b6271d123b5f6e41e27871a7befe08e'),
])
def test_real_request_preserves_observed_prompt_for_selected_mode(research, language, mode, expected):
    # Immutable prefix hashes from first7ac answer and first215 summary requests.
    # No cohort facts, labels or model response are needed by this contract.
    selected = prepare_research(research.app, research.workspace, research.topic,
        research.selected.question, mode=mode, language=language)
    generate(research, selected=selected)
    wire, = research.calls
    assert set(wire) == {'messages', 'model', 'response_format', 'stream'}
    assert wire['model'] == research.profile.model
    assert wire['response_format'] == {'type': 'json_object'} and wire['stream'] is False
    message, = wire['messages']
    assert message['role'] == 'user'
    marker = 'RESEARCH INPUT JSON:\n'
    prefix, data = message['content'].split(marker, 1)
    assert sha256((prefix + marker).encode('utf-8')).hexdigest() == expected
    assert json.loads(data) == dict(mode=mode, language=language,
        question=selected.question, sources=[dict(id='E1', text=research.raw)])
    assert 'PRIVATE NOTE' not in message['content'] and 'OTHER WORKSPACE' not in message['content']


@pytest.mark.parametrize('bad_mode', ['', 'outline', 'ANSWER', None, False])
def test_unknown_prompt_mode_cannot_build_a_request(research, bad_mode):
    with pytest.raises(ValueError, match='answer or summary'):
        research_prompt('en', mode=bad_mode)
    with pytest.raises(ValueError, match='answer or summary'):
        research_request(replace(research.selected, mode=bad_mode))
    assert research.calls == []


@pytest.mark.parametrize('bad', [
    response(claims=[dict(text='Unsupported', evidence=['E999'])]),
    response(claims=[dict(text='Unsupported', evidence=[])]),
    response(claims=[dict(text='Unsupported', evidence=['E1', 'E1'])]),
    response(claims=[dict(text='Original says "invented quotation".', evidence=['E1'])]),
    response(claims=[dict(text='On page 999 this is established.', evidence=['E1'])]),
    response(claims=[dict(text='На сторінці 999 наведено відповідь.', evidence=['E1'])]),
    response(claims=[dict(text='Claim', evidence=['E1'], quote='Invented original')]),
    response(status='abstain', reason='No evidence'),
    response(status='abstain', claims=[], reason=''),
    response(claims=[], reason=''),
    response(reason='Contradictory status'),
    {key: value for key, value in response().items() if key != 'reason'},
    {**response(), 'tools': []},
])
def test_invalid_or_invented_citation_fields_never_become_a_draft(research, bad):
    research.document = bad
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_original_change_after_consent_is_rejected_before_transmission(research):
    raw = 'A second independent source states a different experiment.'
    research.app.add_text(research.workspace, 'Added source', raw)
    hit, = research.app.search(research.workspace, raw)
    research.app.save_hit(research.workspace, research.topic, hit.ref, hit.revision)
    with pytest.raises(ValueError, match='changed'):
        generate(research)
    assert research.calls == []


def test_source_selection_changed_during_model_call_discards_response(research):
    def change():
        raw = 'A second independent source states a different experiment.'
        research.app.add_text(research.workspace, 'Added source', raw)
        hit, = research.app.search(research.workspace, raw)
        research.app.save_hit(research.workspace, research.topic, hit.ref, hit.revision)
    research.after = change
    with pytest.raises(ValueError, match='changed'):
        generate(research)
    assert len(research.calls) == 1


@pytest.mark.parametrize('when', ['before', 'during'])
def test_changed_local_profile_cannot_authorize_or_publish(research, when):
    changed = lambda: research.store.save(replace(research.profile, model='changed-model'))
    if when == 'before':
        changed()
    else:
        research.after = changed
    with pytest.raises(PermissionError, match='authority changed'):
        generate(research)
    assert len(research.calls) == int(when == 'during')


def test_remote_profile_and_other_library_ledger_never_receive_excerpts(research, tmp_path):
    research.profile = ProviderProfile('remote', 'Remote', 'openai-compatible',
        'https://example.invalid/v1', 'fixture-model', ('llm',))
    with pytest.raises(PermissionError, match='local'):
        generate(research)
    research.profile = research.store.profiles()[0]
    research.gateway.ledger = BudgetLedger(tmp_path / 'other.sqlite')
    with pytest.raises(PermissionError, match='this library'):
        generate(research)
    assert research.calls == []


def test_stop_and_duplicate_operation_do_not_resend(research):
    with pytest.raises(InterruptedError):
        generate(research, cancelled=lambda: True)
    assert not research.calls
    operation = uuid4().hex
    generate(research, operation=operation)
    with pytest.raises(Exception):
        generate(research, operation=operation)
    assert len(research.calls) == 1


def test_cancel_after_model_response_does_not_save_or_return_draft(research):
    stopped = [False]
    research.after = lambda: stopped.__setitem__(0, True)
    with pytest.raises(Exception):
        generate(research, cancelled=lambda: stopped[0])
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_save_creates_ordinary_note_and_reopen_uses_no_model(research):
    from carr_library.library_backup import create_backup, restore_backup
    original = research.app.evidence(research.workspace, research.topic)[0]
    draft = generate(research)
    identity = save_research(research.app, draft)
    rows = {r.evidence_id: r for r in research.app.evidence(research.workspace, research.topic)}
    assert rows[research.evidence] == original
    assert rows[identity].anchors == original.anchors
    assert rows[identity].note == render_research(draft)
    reopened = LibraryApp(research.app.root)
    assert reopened.evidence(research.workspace, research.topic) == research.app.evidence(research.workspace, research.topic)
    backup = research.app.root.parent / 'research-backup'
    manifest = create_backup(reopened, backup)
    restored_root = research.app.root.parent / 'restored'
    restore_backup(backup, restored_root, manifest)
    restored = LibraryApp(restored_root)
    assert restored.evidence(research.workspace, research.topic) == reopened.evidence(research.workspace, research.topic)
    assert len(research.calls) == 1


def test_removed_or_archived_source_topic_cannot_save_after_preview(research):
    draft = generate(research)
    with research.app.topic_transaction(research.workspace) as tree:
        tree.archive(research.topic)
    with pytest.raises(ValueError):
        save_research(research.app, draft)


def test_input_limits_reject_without_silently_truncating(research):
    for number in range(32):
        raw = f'Independent source number {number:03} in the bounded topic.'
        research.app.add_text(research.workspace, 'Bounded source', raw)
        hit, = research.app.search(research.workspace, raw)
        research.app.save_hit(research.workspace, research.topic, hit.ref, hit.revision)
    with pytest.raises(ValueError, match='budget'):
        prepare_research(research.app, research.workspace, research.topic, 'Summarize', mode='summary')
    assert not research.calls


def test_generated_notes_do_not_duplicate_source_budget_or_change_ids(research):
    draft = generate(research)
    save_research(research.app, draft)
    with research.app.evidence_transaction(research.workspace) as store:
        for _ in range(40):
            store.save(research.topic, uuid4().hex, research.selected.sources[0].anchor, 'Another independent note')
    again = prepare_research(research.app, research.workspace, research.topic, research.selected.question)
    assert again == research.selected and len(again.sources) == 1


def test_repeated_answers_bind_original_records_without_reference_chains(research):
    from carr_library.research.span_snapshot import decode_evidence_snapshot
    saved = []
    for _ in range(3):
        selected = prepare_research(research.app, research.workspace, research.topic, research.selected.question)
        assert selected == research.selected
        saved.append(save_research(research.app, generate(research, selected=selected)))
    with research.app.read(research.workspace) as db:
        for identity in saved:
            payload, checksum = db.execute('SELECT payload,checksum FROM research_evidence '
                'WHERE workspace=? AND topic=? AND id=?', (research.workspace, research.topic, identity)).fetchone()
            _, references = decode_evidence_snapshot(payload, checksum)
            assert len(references) == 1
            assert references[0].evidence == research.evidence
            assert references[0].evidence not in saved
    assert len(research.calls) == 3


def two_source_draft(state):
    raw = 'The second synthetic observation lasted 14 minutes in the revised edition.'
    state.app.add_text(state.workspace, 'Revised observation', raw, edition='Revised')
    hit, = state.app.search(state.workspace, raw)
    second_evidence = state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic, 'Compare the two durations.')
    first = next(s for s in selected.sources if s.anchor.quote == state.raw)
    second = next(s for s in selected.sources if s.anchor.quote == raw)
    state.document = response(claims=[
        dict(text='The first observation lasted 37 minutes.', evidence=[first.key]),
        dict(text='The revised observation lasted 14 minutes.', evidence=[second.key])])
    return generate(state, selected=selected), second, second_evidence


@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_all_references_survive_restore_and_second_original_is_rechecked(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    draft, second, _ = two_source_draft(research)
    saved = save_research(research.app, draft)
    ordinary = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence
    assert len(ordinary.anchors) == 1
    assert ordinary.anchor.quote == research.raw  # The other edition is not joined to the original quote.
    assert ordinary.note == render_research(draft)
    root = research.app.root.parent
    manifest = create_backup(research.app, root / 'two-source-backup')
    restore_backup(root / 'two-source-backup', root / 'two-source-restored', manifest)
    restored = LibraryApp(root / 'two-source-restored')
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence == ordinary
    path = restored.assets.resolve(second.anchor.identity.asset_sha256)
    if fault == 'corrupt':
        path.write_bytes(b'Changed second source, while the primary source remains intact.')
    else:
        path.unlink()
    with pytest.raises((ValueError, OSError)):
        restored.get_notebook_hit(research.workspace, research.topic, saved)
    assert len(research.calls) == 1


@pytest.mark.parametrize('fault', ['membership', 'checksum'])
def test_reopen_rejects_missing_or_stale_second_reference_record(research, fault):
    draft, _, second_evidence = two_source_draft(research)
    saved = save_research(research.app, draft)
    # Fault injection into this disposable test DB only. Restore its exact
    # protective trigger before commit; production never removes the guard.
    trigger = 'research_evidence_no_delete' if fault == 'membership' else 'research_evidence_immutable'
    with research.app.write(research.workspace) as db:
        definition, = db.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('trigger', trigger)).fetchone()
        db.execute('DROP TRIGGER ' + trigger)
        if fault == 'membership':
            db.execute('DELETE FROM research_evidence WHERE workspace=? AND topic=? AND id=?',
                       (research.workspace, research.topic, second_evidence))
        else:
            db.execute('UPDATE research_evidence SET checksum=? WHERE workspace=? AND topic=? AND id=?',
                       ('f' * 64, research.workspace, research.topic, second_evidence))
        db.execute(definition)
    with pytest.raises(ValueError, match='reference membership or snapshot changed'):
        research.app.get_notebook_hit(research.workspace, research.topic, saved)


def test_editable_note_cannot_remove_immutable_reference_checks(research):
    draft, second, _ = two_source_draft(research)
    saved = save_research(research.app, draft)
    with research.app.evidence_transaction(research.workspace) as store:
        store.edit_note(research.topic, saved, 'Independently edited research note.')
    assert research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note == 'Independently edited research note.'
    research.app.assets.resolve(second.anchor.identity.asset_sha256).write_bytes(b'Damaged second source')
    with pytest.raises(ValueError):
        research.app.get_notebook_hit(research.workspace, research.topic, saved)


def test_damaged_original_cannot_be_submitted_or_saved(research):
    draft = generate(research)
    original = research.app.assets.resolve(research.selected.sources[0].anchor.identity.asset_sha256)
    original.write_bytes(b'Damaged retained source')
    with pytest.raises(ValueError):
        generate(research)
    with pytest.raises(ValueError):
        save_research(research.app, draft)
    assert len(research.calls) == 1


class ActionFrame:
    def __init__(self, state, *, language='en'):
        from threading import Event
        self.library, self.active = state.app, (state.workspace, state.topic)
        self.ui_language = language
        self.working = self.busy = self._closing = False
        self.cancel_event = Event()
        self.jobs, self.messages = [], []

    def report(self, text):
        self.messages.append(text)

    def run_job(self, title, operation, done):
        self.cancel_event.clear()
        self.jobs.append((title, operation, done))

    def complete(self, index):
        _, operation, done = self.jobs[index]
        value = operation()
        done(value)
        return value


def actions(state, *, approve=True, save=True, language='en'):
    from unittest.mock import Mock
    from carr_library.ui.research_answers import ResearchActions
    frame = ActionFrame(state, language=language)
    dialogs = SimpleNamespace(options=Mock(return_value=('How long was the trial?', 'answer')),
        profile=Mock(return_value=state.profile), approve=Mock(return_value=approve),
        review=Mock(return_value=save))
    action = ResearchActions(frame, dialogs, gateway_factory=lambda path: state.gateway)
    return frame, dialogs, action


def test_ordinary_research_action_prepares_approves_generates_and_saves(research):
    frame, dialogs, action = actions(research)
    action.open()
    selected = frame.complete(0)
    dialogs.approve.assert_called_once_with(frame, selected, research.profile)
    assert research.calls == []
    draft = frame.complete(1)
    dialogs.review.assert_called_once_with(frame, draft)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1
    frame.complete(2)
    assert len(research.app.evidence(research.workspace, research.topic)) == 2
    assert len(research.calls) == 1


def test_consent_cancel_has_no_model_or_note_side_effect(research):
    frame, dialogs, action = actions(research, approve=False, language='uk')
    action.open()
    frame.complete(0)
    assert len(frame.jobs) == 1 and not research.calls
    dialogs.review.assert_not_called()
    assert frame.messages[-1] == 'Локальне дослідження скасовано. Запит до моделі не надсилався.'


def test_scope_change_after_preparation_does_not_open_profile_consent(research):
    frame, dialogs, action = actions(research)
    action.open()
    _, operation, done = frame.jobs[0]
    selected = operation()
    frame.active = research.workspace, research.app.create_topic(research.workspace, 'Different topic')
    done(selected)
    dialogs.profile.assert_not_called()
    assert not research.calls


def test_scope_change_after_consent_does_not_transmit(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.active = research.workspace, research.app.create_topic(research.workspace, 'Different topic')
    with pytest.raises(ValueError, match='changed'):
        frame.complete(1)
    assert not research.calls


def test_review_close_keeps_current_notes_and_does_not_resend(research):
    frame, dialogs, action = actions(research, save=False)
    action.open()
    frame.complete(0)
    frame.complete(1)
    assert len(frame.jobs) == 2 and len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_existing_stop_event_reaches_the_model_request(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.cancel_event.set()
    with pytest.raises(InterruptedError):
        frame.complete(1)
    assert not research.calls
    dialogs.review.assert_not_called()


def test_stop_after_prepare_returns_does_not_open_consent_or_clear_stop(research):
    frame, dialogs, action = actions(research)
    action.open()
    _, operation, done = frame.jobs[0]
    selected = operation()
    # DesktopFrame receives Stop while the completed worker's callback is queued.
    frame.cancel_event.set()
    done(selected)
    dialogs.profile.assert_not_called()
    dialogs.approve.assert_not_called()
    assert len(frame.jobs) == 1 and not research.calls
    assert frame.cancel_event.is_set()


def test_stop_after_generate_returns_does_not_open_review_or_save(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    _, operation, done = frame.jobs[1]
    draft = operation()
    frame.cancel_event.set()
    done(draft)
    dialogs.review.assert_not_called()
    assert len(frame.jobs) == 2 and len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1
    assert frame.cancel_event.is_set()


def test_new_action_clearing_stop_does_not_revive_an_old_completion(research):
    frame, dialogs, action = actions(research)
    action.open()
    _, operation, old_done = frame.jobs[0]
    selected = operation()
    frame.cancel_event.set()
    action.open()
    assert not frame.cancel_event.is_set()  # run_job intentionally clears it.
    old_done(selected)
    dialogs.profile.assert_not_called()
    assert len(frame.jobs) == 2 and not research.calls
    # The explicitly opened replacement action is still usable.
    frame.complete(1)
    frame.complete(2)
    frame.complete(3)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 2


@pytest.mark.parametrize('modal', ['profile', 'approve', 'review'])
def test_stop_during_modal_does_not_schedule_a_stage_that_clears_stop(research, modal):
    frame, dialogs, action = actions(research)
    def stopped(*args):
        frame.cancel_event.set()
        return research.profile if modal == 'profile' else True
    getattr(dialogs, modal).side_effect = stopped
    action.open()
    frame.complete(0)
    if modal == 'review':
        frame.complete(1)
    assert len(frame.jobs) == (2 if modal == 'review' else 1)
    assert len(research.calls) == (1 if modal == 'review' else 0)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1
    assert frame.cancel_event.is_set()


@pytest.mark.parametrize('modal', ['profile', 'approve', 'review'])
def test_reentrant_new_action_invalidates_the_old_modal_result(research, modal):
    frame, dialogs, action = actions(research)
    def replacement(*args):
        action.open()
        return research.profile if modal == 'profile' else True
    getattr(dialogs, modal).side_effect = replacement
    action.open()
    frame.complete(0)
    if modal == 'review':
        frame.complete(1)
    # Only the replacement preparation is queued; no old generation/save follows.
    assert len(frame.jobs) == (3 if modal == 'review' else 2)
    assert len(research.calls) == (1 if modal == 'review' else 0)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_late_stop_does_not_hide_an_already_committed_save_receipt(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.complete(1)
    _, operation, done = frame.jobs[2]
    identity = operation()
    frame.cancel_event.set()
    done(identity)
    assert any(row.evidence_id == identity for row in research.app.evidence(
        research.workspace, research.topic))
    assert frame.messages[-1].startswith('Research draft saved as a new note.')
    assert len(frame.jobs) == 3 and len(research.calls) == 1

"""Real library/evidence/ledger contracts; synthetic transport is not model QA."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
                                    ProviderGateway, ProviderProfile)
from carr_library.research.local_answers import (SCHEMA, MAX_CLAIMS, MAX_SOURCES,
    _parse, _parse_stored_draft, generate_research, prepare_research, render_research,
    research_prompt, research_request, research_schema, research_spans, save_research)


def response(*, evidence=None, joint=None, requirements=None):
    return dict(schema=SCHEMA,
        evidence=evidence if evidence is not None else {
            'E1': dict(basis=['E1.1'], finding='The observation lasted 37 minutes.', role='answer')},
        result=dict(joint=joint if joint is not None else dict(basis=[], text=''),
            requirements=requirements if requirements is not None else [
                dict(question='How long did the observation last?', units=['E1'], verdict='established')]))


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
    assert wire['response_format'] == {'type': 'json_object', 'schema': research_schema(research.selected)}
    assert [message['role'] for message in wire['messages']] == ['system', 'user']
    assert 'PRIVATE NOTE' not in str(wire) and 'OTHER WORKSPACE' not in str(wire)
    assert research.raw in wire['messages'][1]['content']
    assert research.raw not in wire['messages'][0]['content']
    assert draft.status == 'answer' and draft.claims[0].evidence == ('E1',)
    text = render_research(draft)
    assert 'generated reasoning, not a verified quotation' in text
    assert json.dumps(research.raw, ensure_ascii=False) in text
    anchor = original[0].anchor
    assert f'edition={anchor.identity.edition_id}; revision={anchor.identity.revision}' in text
    assert f'offsets=[{anchor.start},{anchor.end})' in text
    assert 'Segment 1 (unpaginated)' in text
    assert research.app.evidence(research.workspace, research.topic) == original


def test_quoted_name_is_generated_prose_and_original_quotes_remain_application_owned(research):
    research.document['evidence']['E1']['finding'] = 'The "Reed" observation lasted 37 minutes.'
    draft = generate(research)
    saved = save_research(research.app, draft)
    note = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert 'generated reasoning, not a verified quotation' in note
    assert 'The "Reed" observation lasted 37 minutes.' in note
    assert json.dumps(research.raw, ensure_ascii=False) in note
    assert research.selected.sources[0].anchor.quote == research.raw


@pytest.mark.parametrize('raw', [
    '  A short sentence.\n\nAnother sentence.\tEnd.  ',
    ('Початок «назви». Етап з умовою, одиницею та запереченням.\r\n' * 40),
    ('No whitespace界e\u0301' * 130),
    ('Line one. ' * 45) + 'Unless both final conditions hold, stop.',
])
def test_source_spans_preserve_every_scalar_whitespace_boundary_and_order(research, raw):
    source = research.selected.sources[0]
    selected = replace(research.selected, sources=(replace(source,
        anchor=replace(source.anchor, quote=raw, end=source.anchor.start + len(raw))),))
    spans = research_spans(selected)
    assert ''.join(span.text for span in spans) == raw
    assert spans[0].start == 0 and spans[-1].end == len(raw)
    assert all(span.source_key == source.key and span.text == raw[span.start:span.end]
               and 0 < len(span.text) <= 384 for span in spans)
    assert all(left.end == right.start for left, right in zip(spans, spans[1:]))
    assert [span.key for span in spans] == [f'{source.key}.{n}' for n in range(1, len(spans) + 1)]
    wire = json.loads(research_request(selected).text)
    assert ''.join(span['text'] for span in wire['sources'][0]['spans']) == raw
    active = research_schema(selected)['properties']['evidence']['properties']['E1']['anyOf'][0]
    assert active['properties']['basis']['items']['enum'] == [span.key for span in spans]
    assert 'pattern' not in active['properties']['finding']


def test_changed_exact_span_changes_the_approved_request_identity(research):
    source = research.selected.sources[0]
    changed = replace(research.selected, sources=(replace(source,
        anchor=replace(source.anchor, quote=source.anchor.quote.replace('37', '38'))),))
    assert research_request(changed).fingerprint(research.profile) != research_request(research.selected).fingerprint(research.profile)
    with pytest.raises(ValueError, match='changed'):
        generate(research, selected=changed)
    assert research.calls == []


def test_model_cannot_supply_a_replacement_literal_span(research):
    research.document['evidence']['E1']['source_text'] = 'A model-created quotation.'
    with pytest.raises(ValueError, match='exact basis'):
        generate(research)
    assert len(research.calls) == 1


def test_wire4_has_no_model_status_and_host_derives_missing_abstention(research):
    schema = research_schema(research.selected)
    assert SCHEMA == 'carr-research-draft/4' and 'anyOf' not in schema
    assert schema['required'] == ['evidence', 'result', 'schema']
    assert set(schema['properties']) == {'evidence', 'result', 'schema'}
    research.document['result']['requirements'][0].update(units=[], verdict='missing')
    draft = generate(research)
    assert draft.status == 'abstain' and draft.claims == ()
    assert draft.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 1


def test_related_source_abstention_keeps_no_answer_claims(research):
    selected = prepare_research(research.app, research.workspace, research.topic,
        'What temperature was measured?')
    research.document['evidence']['E1'].update(
        finding='No temperature was recorded.', role='premise')
    research.document['result']['requirements'] = [
        dict(question='What temperature was measured?', units=[], verdict='missing')]
    draft = generate(research, selected=selected)
    assert draft.status == 'abstain' and draft.claims == ()
    assert 'Abstained: insufficient evidence.' in render_research(draft)
    assert len(research.calls) == 1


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
def test_factual_protocol_has_selected_locale_and_no_rewrite(language, mode):
    prompt = research_prompt(language, mode)
    assert 'NEUTRAL QUESTION' in prompt and '240' in prompt
    assert 'ALL selected source IDs' in prompt and 'basis' in prompt
    assert 'without a second rewrite' in prompt and 'verdict=missing' in prompt
    assert 'Original edition' not in prompt and '37 minutes' not in prompt
    expected = 'Ukrainian (uk)' if language == 'uk' else 'English (en)'
    assert f'Write finding, joint text and requirement question in {expected}.' in prompt


@pytest.mark.parametrize(('language', 'historical_sha256'), [
    ('en', '9392c120b7951a4cdfab729b4d12dcc4d0ac42f908342f6628de9c38b583b858'),
    ('uk', '396b8c5ae562d278928f0d38aea4d127d3e6d7088deb7d6444e8ac2ea252b4f5'),
])
def test_summary_protocol_preserves_complete_procedures_after_historical_failures(language, historical_sha256):
    summary = research_prompt(language, 'summary')
    assert sha256(summary.encode('utf-8')).hexdigest() != historical_sha256
    assert 'actual steps, their order' in summary
    assert 'interval alone does not answer how' in summary
    assert 'only if is not if' in summary and 'condition and\nexception' in summary
    assert 'final step' in summary and 'original finite verbs' in summary
    assert research_prompt(language, 'answer') == research_prompt(language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_answer_protocol_keeps_requested_relation_and_supported_negative(language):
    answer = research_prompt(language, 'answer')
    assert 'An absence\nexplanation is not an answer to a missing value' in answer
    assert 'Never assume a missing trigger' in answer
    assert 'explicit triggering\nfacts' in answer
    assert 'permissions,\nprohibitions' in answer


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['answer', 'summary'])
def test_approved_actual_request_uses_its_immutable_mode_prefix(research, language, mode):
    selected = replace(research.selected, language=language, mode=mode)
    other = replace(selected, mode='summary' if mode == 'answer' else 'answer')
    request, other_request = research_request(selected), research_request(other)
    assert selected.fingerprint != other.fingerprint
    assert request.fingerprint(research.profile) != other_request.fingerprint(research.profile)
    draft = generate(research, selected=selected)
    assert len(research.calls) == 1 and draft.input == selected
    messages = research.calls[0]['messages']
    assert messages[0] == dict(role='system', content=research_prompt(language, mode))
    assert messages[1]['role'] == 'user'
    actual_input = json.loads(messages[1]['content'])
    assert research.calls[0]['response_format']['schema'] == research_schema(selected)
    assert actual_input['mode'] == mode and actual_input['language'] == language
    assert actual_input['sources'] == [dict(id='E1', spans=[dict(id='E1.1', text=research.raw)])]
    assert 'PRIVATE NOTE' not in messages[1]['content'] and 'OTHER WORKSPACE' not in messages[1]['content']


def test_wrong_mode_approval_never_sends_the_different_request(research):
    answer_request = research_request(research.selected)
    approval = JobApproval(uuid4().hex, research.profile.fingerprint,
        (answer_request.fingerprint(research.profile),), allow_loopback=True)
    with pytest.raises(ProviderError, match='outside the approved job'):
        generate_research(research.app, replace(research.selected, mode='summary'),
            research.gateway, research.profile, approval=approval, operation_id=uuid4().hex,
            profile_store=research.store)
    assert research.calls == []


def test_supported_negative_answer_is_not_rewritten_into_abstention(research):
    selected = prepare_research(research.app, research.workspace, research.topic,
        'Was any temperature recorded during the observation?')
    research.document['evidence']['E1']['finding'] = 'No temperature was recorded.'
    research.document['result']['requirements'][0]['question'] = 'Was any temperature recorded?'
    draft = generate(research, selected=selected)
    assert draft.status == 'answer' and draft.reason == ''
    assert draft.claims[0].text == 'No temperature was recorded.'
    saved = save_research(research.app, draft)
    reopened = LibraryApp(research.app.root)
    row = next(item for item in reopened.evidence(research.workspace, research.topic)
               if item.evidence_id == saved)
    assert row.note == render_research(draft)
    assert '1. No temperature was recorded. [E1]' in row.note


def test_missing_relation_does_not_publish_findings_or_trigger_retry(research):
    research.document['result']['requirements'] = [
        dict(question='What unknown value was measured?', units=[], verdict='missing')]
    draft = generate(research)
    assert draft.status == 'abstain' and not draft.claims
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


@pytest.mark.parametrize('bad_basis', [
    [], ['E1.99'], ['E1.1', 'E1.1'], [True], ['Е1.1'], 'E1.1',
])
def test_findings_require_distinct_authentic_own_source_spans(research, bad_basis):
    research.document['evidence']['E1']['basis'] = bad_basis
    with pytest.raises(ValueError, match='distinct exact spans'):
        generate(research)
    assert len(research.calls) == 1


@pytest.mark.parametrize('units', [[], ['E999'], [True], ['E1', 'E1'], 'E1', [1]])
def test_requirement_units_reject_missing_foreign_duplicate_or_coerced_refs(research, units):
    research.document['result']['requirements'][0]['units'] = units
    with pytest.raises(ValueError):
        generate(research)


def test_structural_coverage_does_not_claim_semantic_entailment(research):
    # This intentionally answers a different relation. The parser cannot prove
    # semantic entailment; actual independent claim review must reject it.
    research.document['evidence']['E1']['finding'] = 'No temperature was recorded.'
    draft = generate(research)
    assert draft.status == 'answer' and draft.claims[0].text == 'No temperature was recorded.'


@pytest.mark.parametrize('schema', ['carr-research-draft/1', 'carr-research-draft/3'])
def test_legacy_wire_cannot_bypass_findings_but_saved_draft_keeps_ordinary_shape(research, schema):
    research.document = dict(schema=schema, status='answer', reason='',
        claims=[dict(text='The observation lasted 37 minutes.', evidence=['E1'])])
    with pytest.raises(ValueError, match='exact research schema'):
        generate(research)
    research.document = response()
    draft = generate(research)
    saved = save_research(research.app, draft)
    note = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert note == render_research(draft) and '"basis"' not in note and '"role"' not in note


def test_unknown_prompt_mode_is_rejected_before_a_provider_request(research):
    with pytest.raises(ValueError):
        research_request(replace(research.selected, mode='invented'))
    assert not research.calls


@pytest.mark.parametrize('fault', [
    'foreign-source', 'missing-source', 'extra-source-field', 'extra-top-status',
    'extra-result-field', 'empty-finding', 'oversized-finding', 'page-en', 'page-uk',
    'irrelevant-text', 'irrelevant-basis', 'irrelevant-direct', 'premise-direct',
    'joint-no-basis', 'joint-no-text', 'joint-whitespace', 'joint-foreign',
    'joint-duplicate', 'joint-irrelevant', 'joint-unused', 'joint-empty-used',
    'missing-with-units', 'duplicate-requirement', 'oversized-question',
    'unknown-verdict', 'unknown-role', 'empty-requirements', 'extra-requirement-field',
])
def test_malformed_or_invented_wire_never_becomes_a_draft(research, fault):
    document = research.document
    item = document['evidence']['E1']
    requirement = document['result']['requirements'][0]
    joint = document['result']['joint']
    if fault == 'foreign-source':
        document['evidence']['E999'] = document['evidence'].pop('E1')
    elif fault == 'missing-source':
        document['evidence'].clear()
    elif fault == 'extra-source-field':
        item['quote'] = 'Invented original'
    elif fault == 'extra-top-status':
        document['status'] = 'answer'
    elif fault == 'extra-result-field':
        document['result']['reason'] = 'Invented'
    elif fault == 'empty-finding':
        item['finding'] = ''
    elif fault == 'oversized-finding':
        item['finding'] = 'x' * 1801
    elif fault == 'page-en':
        item['finding'] = 'On page 999 this is established.'
    elif fault == 'page-uk':
        item['finding'] = 'На сторінці 999 наведено відповідь.'
    elif fault == 'irrelevant-text':
        item.update(role='irrelevant', basis=[])
    elif fault == 'irrelevant-basis':
        item.update(role='irrelevant', finding='')
    elif fault == 'irrelevant-direct':
        item.update(role='irrelevant', basis=[], finding='')
    elif fault == 'premise-direct':
        item['role'] = 'premise'
    elif fault == 'joint-no-basis':
        joint['text'] = 'A conclusion.'
    elif fault == 'joint-no-text':
        joint['basis'] = ['E1']
    elif fault == 'joint-whitespace':
        joint['text'] = ' '
    elif fault == 'joint-foreign':
        joint.update(basis=['E999'], text='A conclusion.')
    elif fault == 'joint-duplicate':
        joint.update(basis=['E1', 'E1'], text='A conclusion.')
    elif fault == 'joint-irrelevant':
        item.update(role='irrelevant', basis=[], finding='')
        joint.update(basis=['E1'], text='A conclusion.')
        requirement['units'] = ['J']
    elif fault == 'joint-unused':
        joint.update(basis=['E1'], text='An unused conclusion.')
    elif fault == 'joint-empty-used':
        requirement['units'] = ['J']
    elif fault == 'missing-with-units':
        requirement['verdict'] = 'missing'
    elif fault == 'duplicate-requirement':
        document['result']['requirements'].append(dict(requirement))
    elif fault == 'oversized-question':
        requirement['question'] = 'x' * 241
    elif fault == 'unknown-verdict':
        requirement['verdict'] = 'answer'
    elif fault == 'unknown-role':
        item['role'] = 'supported'
    elif fault == 'empty-requirements':
        document['result']['requirements'] = []
    elif fault == 'extra-requirement-field':
        requirement['sufficient'] = True
    else:
        raise AssertionError(fault)
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_findings_are_published_exactly_once_without_shortening_or_a_second_call(research):
    finding = 'First inspect the complete record; then compare it with the control log after the stated wait.'
    research.document['evidence']['E1']['finding'] = finding
    draft = generate(research)
    assert tuple(claim.text for claim in draft.claims) == (finding,)
    assert len(research.calls) == 1


def test_schema_order_and_worst_case_source_span_budget_remain_bounded(research):
    template = research.selected.sources[0]
    raw = 'x' * (384 * 8)
    sources = tuple(replace(template, key=f'E{n}',
        anchor=replace(template.anchor, quote=raw, end=template.anchor.start + len(raw)))
        for n in range(1, 33))
    selected = replace(research.selected, sources=sources, mode='summary')
    assert len(research_spans(selected)) == 256
    with pytest.raises(ValueError):
        research_schema(replace(selected, sources=sources + (replace(template, key='E33'),)))
    request = research_request(selected)
    assert len(request.response_schema.encode('utf-8')) <= 64 * 1024
    assert request.max_output_tokens == 1536
    schema = json.loads(request.response_schema)
    assert list(schema['properties']) == ['evidence', 'result', 'schema']
    groups = schema['properties']['evidence']
    assert set(groups['required']) == {source.key for source in sources}
    assert groups['additionalProperties'] is False
    for source in sources:
        active = groups['properties'][source.key]['anyOf'][0]
        assert list(active['properties']) == ['basis', 'finding', 'role']
        allowed = active['properties']['basis']['items']['enum']
        assert len(allowed) == 8 and all(value.startswith(source.key + '.') for value in allowed)
        assert active['properties']['finding']['maxLength'] == 1800
    result = schema['properties']['result']
    assert list(result['properties']) == ['joint', 'requirements']
    requirements = result['properties']['requirements']
    assert requirements['maxItems'] == 33
    assert all(list(branch['properties']) == ['question', 'units', 'verdict']
               for branch in requirements['items']['anyOf'])


def test_thirty_two_source_findings_and_one_joint_are_33_claims_with_stable_citations(research):
    template = research.selected.sources[0]
    sources = tuple(replace(template, key=f'E{n}') for n in range(1, 33))
    selected = replace(research.selected, sources=sources, mode='summary')
    keys = [source.key for source in sources]
    document = response(
        evidence={key: dict(basis=[key + '.1'], finding='Generated finding ' + key, role='answer')
                  for key in reversed(keys)},
        joint=dict(basis=list(reversed(keys)), text='A combined requested conclusion.'),
        requirements=[dict(question='Which requested findings are recorded?',
                           units=keys + ['J'], verdict='established')])
    status, claims, reason = _parse(json.dumps(document), selected)
    assert status == 'answer' and reason == ''
    assert MAX_SOURCES == 32 and MAX_CLAIMS == 33 and len(claims) == 33
    assert [claim.evidence for claim in claims[:-1]] == [(key,) for key in keys]
    assert claims[-1].evidence == tuple(keys)
    stored = dict(schema='carr-research-draft/1', status=status, reason=reason,
        claims=[dict(text=claim.text, evidence=list(claim.evidence)) for claim in claims])
    assert len(_parse_stored_draft(json.dumps(stored), selected)[1]) == 33
    stored['claims'].append(dict(stored['claims'][0]))
    with pytest.raises(ValueError):
        _parse_stored_draft(json.dumps(stored), selected)


def test_requirement_count_and_utf8_output_budget_are_not_expanded(research):
    document = response()
    document['result']['requirements'] = [
        dict(question=f'Part {number}?', units=['E1'], verdict='established')
        for number in range(34)]
    with pytest.raises(ValueError, match='bounded requested-relation'):
        _parse(json.dumps(document), research.selected)
    sources = tuple(replace(research.selected.sources[0], key=f'E{number}') for number in range(1, 9))
    selected = replace(research.selected, sources=sources)
    document = response(evidence={
        source.key: dict(basis=[source.key + '.1'], finding='ї' * 1500, role='answer')
        for source in sources}, requirements=[
            dict(question='What is recorded?', units=[source.key for source in sources],
                 verdict='established')])
    value = json.dumps(document, ensure_ascii=False)
    assert len(value) < 24000 < len(value.encode('utf-8'))
    with pytest.raises(ValueError, match='response budget'):
        _parse(value, selected)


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
    state.document = response(evidence={
        first.key: dict(basis=[first.key + '.1'], role='answer',
                        finding='The first observation lasted 37 minutes.'),
        second.key: dict(basis=[second.key + '.1'], role='answer',
                         finding='The revised observation lasted 14 minutes.')},
        requirements=[
            dict(question='How long was the first observation?', units=[first.key], verdict='established'),
            dict(question='How long was the revised observation?', units=[second.key], verdict='established')])
    return generate(state, selected=selected), second, second_evidence


@pytest.mark.parametrize('fault', ['borrowed_basis', 'invented_citation_field'])
def test_a_finding_cannot_borrow_a_different_editions_evidence(research, fault):
    draft, second, _ = two_source_draft(research)
    first_key = next(source.key for source in draft.input.sources if source.anchor.quote == research.raw)
    first = research.document['evidence'][first_key]
    if fault == 'borrowed_basis':
        first['basis'] = [second.key + '.1']
        error = 'distinct exact spans'
    else:
        first['evidence'] = [second.key]
        error = 'exact basis'
    with pytest.raises(ValueError, match=error):
        generate(research, selected=draft.input)
    assert len(research.calls) == 2  # Two explicit synthetic operations, no retry.


@pytest.mark.parametrize('fault', ['missing_source', 'unused_answer', 'unused_premise'])
def test_all_selected_summary_sources_are_reviewed_and_active_units_are_represented(research, fault):
    draft, second, _ = two_source_draft(research)
    document = research.document
    if fault == 'missing_source':
        document['evidence'].pop(second.key)
    elif fault == 'unused_answer':
        document['result']['requirements'] = [
            item for item in document['result']['requirements'] if second.key not in item['units']]
    else:
        document['evidence'][second.key]['role'] = 'premise'
        document['result']['requirements'] = [
            item for item in document['result']['requirements'] if second.key not in item['units']]
    with pytest.raises(ValueError):
        generate(research, selected=replace(draft.input, mode='summary'))


def test_any_missing_part_abstains_without_requiring_unused_facts_to_be_published(research):
    draft, second, _ = two_source_draft(research)
    research.document['evidence'][second.key]['role'] = 'premise'
    for item in research.document['result']['requirements']:
        if second.key in item['units']:
            item.update(units=[], verdict='missing')
    result = generate(research, selected=draft.input)
    assert result.status == 'abstain' and result.claims == ()
    assert result.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 2


@pytest.mark.parametrize('explicit_negative', [True, False])
def test_cross_source_rule_and_state_can_support_no_but_an_unknown_trigger_abstains(research, explicit_negative):
    topic = research.app.create_topic(research.workspace, 'Synthetic rule and recorded state')
    rule = 'Release is permitted only after a reviewer has approved the revision.'
    observation = ('At the recorded moment no reviewer had approved the revision.'
                   if explicit_negative else
                   'A reviewer read the revision, but the approval decision was not recorded.')
    for number, raw in enumerate((rule, observation), 1):
        research.app.add_text(research.workspace, f'Synthetic joint source {number}', raw)
        hit, = research.app.search(research.workspace, raw)
        research.app.save_hit(research.workspace, topic, hit.ref, hit.revision)
    selected = prepare_research(research.app, research.workspace, topic,
        'May this revision be released at the recorded moment?')
    keys = [source.key for source in selected.sources]
    research.document = response(
        evidence={source.key: dict(basis=[source.key + '.1'], finding=source.anchor.quote, role='premise')
                  for source in selected.sources},
        joint=dict(basis=list(reversed(keys)) if explicit_negative else [],
                   text=('No. The revision may not be released without the required reviewer approval.'
                         if explicit_negative else '')),
        requirements=[dict(question='May the revision be released at the recorded moment?',
                           units=['J'] if explicit_negative else [],
                           verdict='established' if explicit_negative else 'missing')])
    draft = generate(research, selected=selected)
    assert len(research.calls) == 1
    if explicit_negative:
        assert draft.status == 'answer' and len(draft.claims) == 1
        assert draft.claims[0].text == research.document['result']['joint']['text']
        assert draft.claims[0].evidence == tuple(keys)
    else:
        assert draft.status == 'abstain' and draft.claims == ()
    # Synthetic selected findings verify transport/projection, not model reasoning.


@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_all_references_survive_restore_and_second_original_is_rechecked(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import EvidenceReference, decode_evidence_snapshot
    draft, _, _ = two_source_draft(research)
    assert len(draft.input.sources) == 2
    assert tuple(claim.evidence for claim in draft.claims) == tuple(
        (source.key,) for source in draft.input.sources)
    # Wire4 keeps selected-source order; the first cited source anchors the note.
    primary, secondary = draft.input.sources
    assert primary.anchor.identity.asset_sha256 != secondary.anchor.identity.asset_sha256
    expected_refs = tuple(EvidenceReference(research.topic, source.evidence_id,
        source.evidence_checksum, (source.anchor,)) for source in draft.input.sources)
    assets = {source.anchor.identity.asset_sha256:
        research.app.assets.resolve(source.anchor.identity.asset_sha256).read_bytes()
        for source in draft.input.sources}
    assert all(sha256(data).hexdigest() == digest for digest, data in assets.items())
    saved = save_research(research.app, draft)
    ordinary = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence
    assert ordinary.anchors == (primary.anchor,)
    assert ordinary.note == render_research(draft)

    def retained_snapshot(app):
        with app.read(research.workspace) as db:
            return tuple(db.execute('SELECT payload,checksum FROM research_evidence '
                'WHERE workspace=? AND topic=? AND id=?',
                (research.workspace, research.topic, saved)).fetchone())

    before = retained_snapshot(research.app)
    assert decode_evidence_snapshot(*before) == ((primary.anchor,), expected_refs)
    assert ordinary.checksum == before[1]
    root = research.app.root.parent
    manifest = create_backup(research.app, root / 'two-source-backup')
    restore_backup(root / 'two-source-backup', root / 'two-source-restored', manifest)
    restored = LibraryApp(root / 'two-source-restored')
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence == ordinary
    assert retained_snapshot(restored) == before
    for digest, data in assets.items():
        assert restored.assets.resolve(digest).read_bytes() == data
    # Keep the primary intact so reopening must revalidate the other reference.
    path = restored.assets.resolve(secondary.anchor.identity.asset_sha256)
    if fault == 'corrupt':
        path.write_bytes(b'Changed nonprimary source, while the primary source remains intact.')
    else:
        path.unlink()
    assert restored.assets.resolve(primary.anchor.identity.asset_sha256).read_bytes() == (
        assets[primary.anchor.identity.asset_sha256])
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

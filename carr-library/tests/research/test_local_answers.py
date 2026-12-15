"""Real library/evidence/ledger contracts; synthetic transport is not model QA."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4
import pytest
from carr_library.application import LibraryApp
from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderGateway, ProviderProfile
from carr_library.research.local_answers import SCHEMA, MAX_CLAIMS, MAX_SOURCES, MAX_AUDIT_CHARS, _parse, _parse_stored_draft, generate_research, prepare_research, render_research, research_prompt, research_request, research_schema, research_spans, save_research

def finding(*, basis=None, text='The observation lasted 37 minutes.'):
    return dict(basis=['E1.1'] if basis is None else basis, text=text)

def response(*, findings=None, reasoning='The excerpt records the elapsed observation duration.', verdict='answer'):
    return dict(audit=dict(reasoning=reasoning, verdict=verdict),
        findings=[finding()] if findings is None else findings, schema=SCHEMA)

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
    profile = ProviderProfile('local-fixture', 'Synthetic local response', 'openai-compatible', 'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    state = SimpleNamespace(app=app, workspace=workspace, topic=topic, raw=raw, evidence=evidence, selected=selected, profile=profile, store=store, calls=[], document=response(), after=None)

    class Transport:

        def post(self, profile, route, body, headers, **options):
            state.calls.append(json.loads(body))
            if state.after:
                state.after()
            return json.dumps(dict(model=profile.model, choices=[dict(index=0, finish_reason='stop', message=dict(role='assistant', content=json.dumps(state.document)))]), ensure_ascii=False).encode()
    state.gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    return state

def generate(state, *, selected=None, operation=None, **options):
    selected = selected or state.selected
    request = research_request(selected)
    approval = JobApproval(uuid4().hex, state.profile.fingerprint, (request.fingerprint(state.profile),), allow_loopback=True)
    return generate_research(state.app, selected, state.gateway, state.profile, approval=approval, operation_id=operation or uuid4().hex, profile_store=state.store, **options)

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
    research.document['findings'][0]['text'] = 'The "Reed" observation lasted 37 minutes.'
    draft = generate(research)
    saved = save_research(research.app, draft)
    note = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert 'generated reasoning, not a verified quotation' in note
    assert 'The "Reed" observation lasted 37 minutes.' in note
    assert json.dumps(research.raw, ensure_ascii=False) in note
    assert research.selected.sources[0].anchor.quote == research.raw

@pytest.mark.parametrize('raw', ['  A short sentence.\n\nAnother sentence.\tEnd.  ', 'Початок «назви». Етап з умовою, одиницею та запереченням.\r\n' * 40, 'No whitespace界é' * 130, 'Line one. ' * 45 + 'Unless both final conditions hold, stop.'])
def test_source_spans_preserve_every_scalar_whitespace_boundary_and_order(research, raw):
    source = research.selected.sources[0]
    selected = replace(research.selected, sources=(replace(source, anchor=replace(source.anchor, quote=raw, end=source.anchor.start + len(raw))),))
    spans = research_spans(selected)
    assert ''.join((span.text for span in spans)) == raw
    assert spans[0].start == 0 and spans[-1].end == len(raw)
    assert all((span.source_key == source.key and span.text == raw[span.start:span.end] and (0 < len(span.text) <= 384) for span in spans))
    assert all((left.end == right.start for left, right in zip(spans, spans[1:])))
    assert [span.key for span in spans] == [f'{source.key}.{n}' for n in range(1, len(spans) + 1)]
    wire = json.loads(research_request(selected).text)
    assert ''.join((span['text'] for span in wire['sources'][0]['spans'])) == raw
    active = research_schema(selected)['properties']['findings']['items']
    assert active['properties']['basis']['items']['enum'] == [span.key for span in spans]
    assert 'pattern' not in active['properties']['text']

def test_changed_exact_span_changes_the_approved_request_identity(research):
    source = research.selected.sources[0]
    changed = replace(research.selected, sources=(replace(source, anchor=replace(source.anchor, quote=source.anchor.quote.replace('37', '38'))),))
    assert research_request(changed).fingerprint(research.profile) != research_request(research.selected).fingerprint(research.profile)
    with pytest.raises(ValueError, match='changed'):
        generate(research, selected=changed)
    assert research.calls == []

def test_model_cannot_supply_a_replacement_literal_span(research):
    research.document['findings'][0]['source_text'] = 'A model-created quotation.'
    with pytest.raises(ValueError, match='exact basis'):
        generate(research)
    assert len(research.calls) == 1

def test_wire7_has_no_rewritten_question_and_host_derives_abstention_from_closed_verdict(research):
    schema = research_schema(research.selected)
    assert SCHEMA == 'carr-research-draft/7' and 'anyOf' not in schema
    assert schema['required'] == ['audit', 'findings', 'schema']
    assert set(schema['properties']) == {'audit', 'findings', 'schema'}
    assert not {'ask', 'verdict', 'status', 'claims'} & set(schema['properties'])
    audit = schema['properties']['audit']
    assert audit['required'] == ['reasoning', 'verdict']
    assert set(audit['properties']) == {'reasoning', 'verdict'}
    assert audit['properties']['verdict'] == dict(type='string', enum=['answer', 'abstain'])
    assert audit['additionalProperties'] is False
    research.document = response(findings=[], reasoning='The required relation is absent.', verdict='abstain')
    result = generate(research)
    assert result.status == 'abstain' and (not result.claims)
    assert result.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 1

def test_related_source_abstention_keeps_no_answer_claims(research):
    selected = prepare_research(research.app, research.workspace, research.topic, 'What temperature was measured during the observation?')
    research.document = response(findings=[], reasoning='No measured temperature is supplied.', verdict='abstain')
    result = generate(research, selected=selected)
    assert result.status == 'abstain' and (not result.claims)
    assert 'Abstained: insufficient evidence.' in render_research(result)
    assert len(research.calls) == 1

def test_empty_topic_abstains_without_a_model_or_profile(research):
    topic = research.app.create_topic(research.workspace, 'No evidence')
    selected = prepare_research(research.app, research.workspace, topic, 'Де наведено вимір?', language='uk')
    draft = generate_research(research.app, selected)
    assert draft.status == 'abstain' and (not draft.model) and (not research.calls)
    assert 'Утримання від відповіді' in render_research(draft)
    with pytest.raises(ValueError):
        save_research(research.app, draft)

@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['answer', 'summary'])
def test_factual_protocol_has_selected_locale_and_no_rewrite(language, mode):
    prompt = ' '.join(research_prompt(language, mode).split())
    assert 'WHOLE ORIGINAL' in prompt and 'ONE audit' in prompt
    assert 'EVERY consecutive span' in prompt and 'After reasoning, set verdict' in prompt
    assert 'without a second inference' in prompt
    assert 'Original edition' not in prompt and '37 minutes' not in prompt
    expected = 'Ukrainian (uk)' if language == 'uk' else 'English (en)'
    assert f'Write audit and finding text in {expected}.' in prompt

@pytest.mark.parametrize(('language', 'historical_sha256'), [('en', 'c76d2d28f39ef8e621c36127a3cce08e7f28e4b1e3394f4ee9f08a1e66921be0'), ('uk', '0eecbcd1d01313adb25e3e16e7ca6a5dedd3342367535f257c2a61993f995870')])
def test_summary_protocol_preserves_complete_procedures_after_historical_failures(language, historical_sha256):
    summary = ' '.join(research_prompt(language, 'summary').split())
    assert sha256(research_prompt(language, 'summary').encode()).hexdigest() != historical_sha256
    for phrase in ('steps, order, objects, methods, comparisons and instruments', 'schedule alone does not answer how', 'only-if requirements', 'final steps', 'original finite verbs', 'prerequisites, not source IDs'):
        assert phrase in summary
    assert research_prompt(language, 'answer') == research_prompt(language)

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_answer_protocol_keeps_requested_relation_and_supported_negative(language):
    answer = ' '.join(research_prompt(language, 'answer').split())
    for phrase in ('missing trigger', 'explicit triggering facts', 'Sequence, proximity', 'actual observations, including later records, resets and exceptions', 'different answers remain compatible', 'audit is NOT displayed'):
        assert phrase in answer

@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['answer', 'summary'])
def test_approved_actual_request_uses_its_immutable_mode_prefix(research, language, mode):
    selected = replace(research.selected, language=language, mode=mode)
    other = replace(selected, mode='summary' if mode == 'answer' else 'answer')
    request, other_request = (research_request(selected), research_request(other))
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
    assert actual_input['sources'] == [dict(id='E1',
        labels=dict(title='Original edition', edition='First'),
        spans=[dict(id='E1.1', text=research.raw)])]
    assert 'PRIVATE NOTE' not in messages[1]['content'] and 'OTHER WORKSPACE' not in messages[1]['content']

def test_wrong_mode_approval_never_sends_the_different_request(research):
    answer_request = research_request(research.selected)
    approval = JobApproval(uuid4().hex, research.profile.fingerprint, (answer_request.fingerprint(research.profile),), allow_loopback=True)
    with pytest.raises(ProviderError, match='outside the approved job'):
        generate_research(research.app, replace(research.selected, mode='summary'), research.gateway, research.profile, approval=approval, operation_id=uuid4().hex, profile_store=research.store)
    assert research.calls == []

def test_supported_negative_answer_is_not_rewritten_into_abstention(research):
    selected = prepare_research(research.app, research.workspace, research.topic, 'Was any temperature recorded during the observation?')
    research.document['audit']['reasoning'] = 'The excerpt explicitly says no temperature was recorded.'
    research.document['findings'][0]['text'] = 'No temperature was recorded.'
    draft = generate(research, selected=selected)
    assert draft.status == 'answer' and draft.reason == ''
    assert draft.claims[0].text == 'No temperature was recorded.'
    saved = save_research(research.app, draft)
    reopened = LibraryApp(research.app.root)
    row = next((item for item in reopened.evidence(research.workspace, research.topic) if item.evidence_id == saved))
    assert row.note == render_research(draft)
    assert '1. No temperature was recorded. [E1]' in row.note

def test_missing_relation_does_not_publish_findings_or_trigger_retry(research):
    research.document = response(findings=[], reasoning='The requested value is missing.', verdict='abstain')
    draft = generate(research)
    assert draft.status == 'abstain' and (not draft.claims)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1

@pytest.mark.parametrize('bad_basis', [[], ['E1.99'], ['E1.1', 'E1.1'], [True], ['Е1.1'], 'E1.1'])
def test_findings_require_distinct_authentic_exact_source_spans(research, bad_basis):
    research.document['findings'][0]['basis'] = bad_basis
    with pytest.raises(ValueError, match='spans'):
        generate(research)
    assert len(research.calls) == 1

@pytest.mark.parametrize('basis', [['E999'], ['E1'], ['J'], [1], [None]])
def test_parts_cannot_use_source_aliases_global_units_or_coerced_span_refs(research, basis):
    research.document['findings'][0]['basis'] = basis
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1

def test_structural_verdict_does_not_claim_semantic_entailment(research):
    research.document['findings'][0]['text'] = 'No temperature was recorded.'
    draft = generate(research)
    assert draft.status == 'answer' and draft.claims[0].text == 'No temperature was recorded.'

@pytest.mark.parametrize('schema', ['carr-research-draft/1', 'carr-research-draft/3', 'carr-research-draft/4', 'carr-research-draft/5', 'carr-research-draft/6'])
def test_legacy_wire_cannot_bypass_findings_but_saved_draft_keeps_ordinary_shape(research, schema):
    research.document = dict(schema=schema, status='answer', reason='', claims=[dict(text='The observation lasted 37 minutes.', evidence=['E1'])])
    with pytest.raises(ValueError, match='exact research schema'):
        generate(research)
    research.document = response()
    draft = generate(research)
    saved = save_research(research.app, draft)
    note = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert note == render_research(draft) and '"basis"' not in note and ('"role"' not in note)

def test_unknown_prompt_mode_is_rejected_before_a_provider_request(research):
    with pytest.raises(ValueError):
        research_request(replace(research.selected, mode='invented'))
    assert not research.calls

@pytest.mark.parametrize('fault', ['missing-findings','empty-answer-findings','nonarray-findings','extra-top-status','extra-top-claims','extra-finding-field','missing-audit','nonobject-audit','extra-audit-field','missing-reasoning','empty-reasoning','blank-reasoning','oversized-reasoning','nontext-reasoning','missing-verdict','unknown-verdict','nontext-verdict','old-evidence','old-coverage','old-unresolved','empty-finding','oversized-finding','page-en','page-uk','empty-basis','duplicate-finding','unknown-schema'])
def test_malformed_or_invented_wire_never_becomes_a_draft(research, fault):
    d = research.document
    a = d['audit']
    item = d['findings'][0]
    if fault == 'missing-findings':
        d.pop('findings')
    elif fault == 'empty-answer-findings':
        d['findings'] = []
    elif fault == 'nonarray-findings':
        d['findings'] = {}
    elif fault == 'extra-top-status':
        d['status'] = 'answer'
    elif fault == 'extra-top-claims':
        d['claims'] = []
    elif fault == 'extra-finding-field':
        item['ask'] = 'A narrowed question?'
    elif fault == 'missing-audit':
        d.pop('audit')
    elif fault == 'nonobject-audit':
        d['audit'] = []
    elif fault == 'extra-audit-field':
        a['status'] = 'established'
    elif fault == 'missing-reasoning':
        a.pop('reasoning')
    elif fault == 'empty-reasoning':
        a['reasoning'] = ''
    elif fault == 'blank-reasoning':
        a['reasoning'] = ' \n '
    elif fault == 'oversized-reasoning':
        a['reasoning'] = 'x' * (MAX_AUDIT_CHARS + 1)
    elif fault == 'nontext-reasoning':
        a['reasoning'] = []
    elif fault == 'missing-verdict':
        a.pop('verdict')
    elif fault == 'unknown-verdict':
        a['verdict'] = 'supported'
    elif fault == 'nontext-verdict':
        a['verdict'] = False
    elif fault == 'old-evidence':
        a['evidence'] = 'A retired audit field.'
    elif fault == 'old-coverage':
        a['request_coverage'] = {}
    elif fault == 'old-unresolved':
        a['unresolved'] = []
    elif fault == 'empty-finding':
        item['text'] = ''
    elif fault == 'oversized-finding':
        item['text'] = 'x' * 1801
    elif fault == 'page-en':
        item['text'] = 'On page 999 this is established.'
    elif fault == 'page-uk':
        item['text'] = 'На сторінці 999 наведено відповідь.'
    elif fault == 'empty-basis':
        item['basis'] = []
    elif fault == 'duplicate-finding':
        d['findings'].append(dict(item))
    elif fault == 'unknown-schema':
        d['schema'] = 'other'
    else:
        raise AssertionError(fault)
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1

def test_findings_are_published_exactly_once_without_shortening_or_a_second_call(research):
    finding = 'First inspect the complete record; then compare it with the control log after the stated wait.'
    research.document['findings'][0]['text'] = finding
    draft = generate(research)
    assert tuple((claim.text for claim in draft.claims)) == (finding,)
    assert len(research.calls) == 1

def test_schema_order_and_worst_case_source_span_budget_remain_bounded(research):
    template = research.selected.sources[0]
    raw = 'x' * (384 * 8)
    sources = tuple((replace(template, key=f'E{n}', anchor=replace(template.anchor, quote=raw, end=template.anchor.start + len(raw))) for n in range(1, 33)))
    selected = replace(research.selected, sources=sources, mode='summary')
    spans = research_spans(selected)
    assert len(spans) == 256
    with pytest.raises(ValueError):
        research_schema(replace(selected, sources=sources + (replace(template, key='E33'),)))
    # Exercise the maximum schema identity count independently of the stricter
    # total input-byte bound; this artificial span table is not dispatchable.
    schema_text = json.dumps(research_schema(selected), ensure_ascii=False,
                             sort_keys=True, separators=(',', ':'))
    assert len(schema_text.encode()) <= 64 * 1024
    with pytest.raises(ValueError, match='budget'):
        research_request(selected)
    schema = json.loads(schema_text)
    assert list(schema['properties']) == ['audit', 'findings', 'schema']
    a = schema['properties']['audit']['properties']
    assert list(a) == ['reasoning', 'verdict']
    assert schema['properties']['audit']['required'] == ['reasoning', 'verdict']
    assert a['reasoning'] == dict(type='string', minLength=1, maxLength=800)
    assert MAX_AUDIT_CHARS == 800
    assert a['verdict'] == dict(type='string', enum=['answer', 'abstain'])
    assert 'pattern' not in schema_text and 'anyOf' not in schema_text
    findings = schema['properties']['findings']
    assert findings['minItems'] == 0 and findings['maxItems'] == 33
    item = findings['items']
    assert list(item['properties']) == ['basis', 'text']
    assert item['required'] == ['basis', 'text'] and item['additionalProperties'] is False
    assert item['properties']['basis']['items']['enum'] == [span.key for span in spans]
    assert item['properties']['basis']['maxItems'] == 64 and item['properties']['basis']['minItems'] == 1
    assert item['properties']['text']['maxLength'] == 1800
    provider_sorted = json.loads(json.dumps(schema, sort_keys=True))
    assert list(provider_sorted['properties']) == ['audit', 'findings', 'schema']
    assert list(provider_sorted['properties']['audit']['properties']) == ['reasoning', 'verdict']

    from carr_library.research.local_answers import MAX_SOURCE_BYTES
    labels = json.loads(research_request(research.selected).text)['sources'][0]['labels']
    label_bytes = len(json.dumps(labels, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')).encode('utf-8'))
    bounded_raw = 'x' * (MAX_SOURCE_BYTES // MAX_SOURCES - label_bytes)
    assert (len(bounded_raw.encode('utf-8')) + label_bytes) * MAX_SOURCES == MAX_SOURCE_BYTES
    bounded_sources = tuple(replace(template, key=f'E{n}', anchor=replace(
        template.anchor, quote=bounded_raw, end=template.anchor.start + len(bounded_raw)))
        for n in range(1, MAX_SOURCES + 1))
    bounded = replace(research.selected, sources=bounded_sources, mode='summary')
    request = research_request(bounded)
    assert request.max_output_tokens == 1536
    assert len(request.response_schema.encode()) <= 64 * 1024
    first = bounded.sources[0]
    oversized = replace(bounded, sources=(replace(first, anchor=replace(
        first.anchor, quote=bounded_raw + 'x', end=first.anchor.end + 1)),
        *bounded.sources[1:]))
    with pytest.raises(ValueError, match='budget'):
        research_request(oversized)


def test_thirty_three_parts_keep_requested_order_and_stable_cross_source_citations(research):
    template = research.selected.sources[0]
    sources = tuple((replace(template, key=f'E{n}') for n in range(1, 33)))
    selected = replace(research.selected, sources=sources, mode='summary')
    keys = [source.key for source in sources]
    parts = [finding(basis=[key + '.1'], text='Generated finding ' + key) for number, key in enumerate(reversed(keys), 1)]
    parts.append(finding(basis=[key + '.1' for key in reversed(keys)], text='A combined requested conclusion.'))
    status, claims, reason = _parse(json.dumps(response(findings=parts)), selected)
    assert status == 'answer' and reason == ''
    assert MAX_SOURCES == 32 and MAX_CLAIMS == 33 and (len(claims) == 33)
    assert [claim.evidence for claim in claims[:-1]] == [(key,) for key in reversed(keys)]
    assert [claim.text for claim in claims] == [row['text'] for row in parts]
    assert claims[-1].evidence == tuple(keys)
    stored = dict(schema='carr-research-draft/1', status=status, reason=reason, claims=[dict(text=claim.text, evidence=list(claim.evidence)) for claim in claims])
    assert len(_parse_stored_draft(json.dumps(stored), selected)[1]) == 33
    stored['claims'].append(dict(stored['claims'][0]))
    with pytest.raises(ValueError):
        _parse_stored_draft(json.dumps(stored), selected)

def test_part_count_and_utf8_output_budget_are_not_expanded(research):
    document = response(findings=[finding() for number in range(34)])
    with pytest.raises(ValueError, match='bounded list of complete findings'):
        _parse(json.dumps(document), research.selected)
    sources = tuple((replace(research.selected.sources[0], key=f'E{number}') for number in range(1, 9)))
    selected = replace(research.selected, sources=sources)
    document = response(findings=[finding(basis=[source.key + '.1'], text='ї' * 1500) for source in sources])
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
    research.profile = ProviderProfile('remote', 'Remote', 'openai-compatible', 'https://example.invalid/v1', 'fixture-model', ('llm',))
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


def test_restored_research_note_does_not_restore_model_authority(research):
    from carr_library.library_backup import create_backup, restore_backup
    request = research_request(research.selected)
    approval = JobApproval(uuid4().hex, research.profile.fingerprint,
        (request.fingerprint(research.profile),), allow_loopback=True)
    operation = uuid4().hex
    draft = generate_research(research.app, research.selected, research.gateway,
        research.profile, approval=approval, operation_id=operation,
        profile_store=research.store)
    saved = save_research(research.app, draft)
    original = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence
    assert research.store.profiles() == (research.profile,)
    assert research.gateway.ledger.path.is_file()

    backup = research.app.root.parent / 'research-authority-backup'
    manifest = create_backup(research.app, backup)
    restored_root = research.app.root.parent / 'research-authority-restored'
    restore_backup(backup, restored_root, manifest)
    restored = LibraryApp(restored_root)
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence == original
    restored_store = ProfileStore(restored.root / 'api-connections.json')
    restored_ledger_path = restored.root / 'api-operations.sqlite'
    assert not restored_store.path.exists()
    assert not restored_ledger_path.exists()
    assert restored_store.profiles() == ()

    # The original evidence and request identity survive; the authority does not.
    selected = prepare_research(restored, research.workspace, research.topic,
        research.selected.question, mode=research.selected.mode, language=research.selected.language)
    assert research_request(selected).fingerprint(research.profile) == request.fingerprint(research.profile)
    with pytest.raises(PermissionError, match='this library'):
        generate_research(restored, selected, research.gateway, research.profile,
            approval=approval, operation_id=operation, profile_store=research.store)

    # A newly initialized empty ledger cannot revive the old saved approval.
    fresh_gateway = ProviderGateway(BudgetLedger(restored_ledger_path),
        transport=research.gateway.transport)
    with pytest.raises(PermissionError, match='authority changed'):
        generate_research(restored, selected, fresh_gateway, research.profile,
            approval=approval, operation_id=operation, profile_store=restored_store)
    assert len(research.calls) == 1
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence == original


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
            payload, checksum = db.execute('SELECT payload,checksum FROM research_evidence WHERE workspace=? AND topic=? AND id=?', (research.workspace, research.topic, identity)).fetchone()
            _, references = decode_evidence_snapshot(payload, checksum)
            assert len(references) == 1
            assert references[0].evidence == research.evidence
            assert references[0].evidence not in saved
    assert len(research.calls) == 3

def two_source_input(state):
    raw = 'The second synthetic observation lasted 14 minutes in the revised edition.'
    state.app.add_text(state.workspace, 'Revised observation', raw, edition='Revised')
    hit, = state.app.search(state.workspace, raw)
    second_evidence = state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic, 'Compare the two durations.')
    first = next((s for s in selected.sources if s.anchor.quote == state.raw))
    second = next((s for s in selected.sources if s.anchor.quote == raw))
    findings = {first.key: finding(basis=[first.key + '.1'], text='The first observation lasted 37 minutes.'), second.key: finding(basis=[second.key + '.1'], text='The revised observation lasted 14 minutes.')}
    state.document = response(findings=[findings[source.key] for source in selected.sources])
    return (selected, second, second_evidence)

def two_source_draft(state):
    selected, second, second_evidence = two_source_input(state)
    return (generate(state, selected=selected), second, second_evidence)

def test_a_finding_cannot_supply_its_own_source_identity_or_citation_field(research):
    selected, second, _ = two_source_input(research)
    research.document['findings'][0]['evidence'] = [second.key]
    with pytest.raises(ValueError, match='exact basis'):
        generate(research, selected=selected)
    assert len(research.calls) == 1

def test_authentic_span_identity_alone_does_not_prove_the_requested_edition_relation(research):
    selected, second, _ = two_source_input(research)
    first = next((row for row in research.document['findings'] if 'first observation' in row['text']))
    first['basis'] = [second.key + '.1']
    draft = generate(research, selected=selected)
    claim = next((row for row in draft.claims if 'first observation' in row.text))
    assert claim.evidence == (second.key,) and claim.text == first['text']
    assert len(research.calls) == 1

def focused_summary_input(state):
    raw = 'The unrelated synthetic register cover is green.'
    state.app.add_text(state.workspace, 'Unrelated register', raw)
    hit, = state.app.search(state.workspace, raw)
    state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic, 'Summarize the observation duration only.', mode='summary')
    relevant = next((row for row in selected.sources if row.anchor.quote == state.raw))
    unrelated = next((row for row in selected.sources if row.anchor.quote == raw))
    state.document = response(findings=[finding(basis=[relevant.key + '.1'])])
    return (selected, relevant, unrelated)

def test_focused_summary_can_cite_only_relevant_selected_source(research):
    selected, relevant, unrelated = focused_summary_input(research)
    draft = generate(research, selected=selected)
    assert draft.status == 'answer' and draft.claims[0].evidence == (relevant.key,)
    assert unrelated.key not in draft.claims[0].evidence
    transmitted = json.loads(research.calls[0]['messages'][1]['content'])
    assert {row['id'] for row in transmitted['sources']} == {row.key for row in selected.sources}
    assert len(draft.input.sources) == 2 and len(research.calls) == 1

@pytest.mark.parametrize('missing', [False, True])
def test_every_selected_original_is_reauthenticated_even_if_not_cited_or_abstaining(research, missing):
    selected, _, unrelated = focused_summary_input(research)
    if missing:
        research.document['audit'] = dict(reasoning='A required relation is missing.', verdict='abstain')
    path = research.app.assets.resolve(unrelated.anchor.identity.asset_sha256)
    research.after = lambda: path.write_bytes(b'Changed unreferenced original.')
    with pytest.raises((ValueError, OSError)):
        generate(research, selected=selected)
    assert len(research.calls) == 1

def test_any_missing_link_abstains_without_publishing_partial_findings(research):
    selected, _, _ = two_source_input(research)
    research.document['audit'] = dict(reasoning='A required relation is unsupported.', verdict='abstain')
    result = generate(research, selected=selected)
    assert result.status == 'abstain' and result.claims == ()
    assert result.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 1

@pytest.mark.parametrize('explicit_negative', [True, False])
def test_cross_source_rule_and_state_can_support_no_but_an_unknown_trigger_abstains(research, explicit_negative):
    topic = research.app.create_topic(research.workspace, 'Synthetic rule and recorded state')
    rule = 'Release is permitted only after a reviewer has approved the revision.'
    observation = 'At the recorded moment no reviewer had approved the revision.' if explicit_negative else 'A reviewer read the revision, but the approval decision was not recorded.'
    for number, raw in enumerate((rule, observation), 1):
        research.app.add_text(research.workspace, f'Synthetic joint source {number}', raw)
        hit, = research.app.search(research.workspace, raw)
        research.app.save_hit(research.workspace, topic, hit.ref, hit.revision)
    selected = prepare_research(research.app, research.workspace, topic, 'May this revision be released at the recorded moment?')
    keys = [source.key for source in selected.sources]
    finding = 'No. The revision may not be released because the required reviewer approval is absent.'
    research.document = response(findings=[dict(basis=[key + '.1' for key in reversed(keys)], text=finding)] if explicit_negative else [], reasoning='The required approval is explicitly absent.' if explicit_negative else 'The approval decision is unrecorded.', verdict='answer' if explicit_negative else 'abstain')
    draft = generate(research, selected=selected)
    assert len(research.calls) == 1
    if explicit_negative:
        assert draft.status == 'answer' and len(draft.claims) == 1
        assert draft.claims[0].text == finding and draft.claims[0].evidence == tuple(keys)
    else:
        assert draft.status == 'abstain' and draft.claims == ()

@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_all_references_survive_restore_and_second_original_is_rechecked(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import EvidenceReference, decode_evidence_snapshot
    draft, _, _ = two_source_draft(research)
    assert len(draft.input.sources) == 2
    assert tuple((claim.evidence for claim in draft.claims)) == tuple(((source.key,) for source in draft.input.sources))
    primary, secondary = draft.input.sources
    assert primary.anchor.identity.asset_sha256 != secondary.anchor.identity.asset_sha256
    expected_refs = tuple((EvidenceReference(research.topic, source.evidence_id, source.evidence_checksum, (source.anchor,)) for source in draft.input.sources))
    assets = {source.anchor.identity.asset_sha256: research.app.assets.resolve(source.anchor.identity.asset_sha256).read_bytes() for source in draft.input.sources}
    assert all((sha256(data).hexdigest() == digest for digest, data in assets.items()))
    saved = save_research(research.app, draft)
    ordinary = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence
    assert ordinary.anchors == (primary.anchor,)
    assert ordinary.note == render_research(draft)

    def retained_snapshot(app):
        with app.read(research.workspace) as db:
            return tuple(db.execute('SELECT payload,checksum FROM research_evidence WHERE workspace=? AND topic=? AND id=?', (research.workspace, research.topic, saved)).fetchone())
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
    path = restored.assets.resolve(secondary.anchor.identity.asset_sha256)
    if fault == 'corrupt':
        path.write_bytes(b'Changed nonprimary source, while the primary source remains intact.')
    else:
        path.unlink()
    assert restored.assets.resolve(primary.anchor.identity.asset_sha256).read_bytes() == assets[primary.anchor.identity.asset_sha256]
    with pytest.raises((ValueError, OSError)):
        restored.get_notebook_hit(research.workspace, research.topic, saved)
    assert len(research.calls) == 1

@pytest.mark.parametrize('fault', ['membership', 'checksum'])
def test_reopen_rejects_missing_or_stale_second_reference_record(research, fault):
    draft, _, second_evidence = two_source_draft(research)
    saved = save_research(research.app, draft)
    trigger = 'research_evidence_no_delete' if fault == 'membership' else 'research_evidence_immutable'
    with research.app.write(research.workspace) as db:
        definition, = db.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?', ('trigger', trigger)).fetchone()
        db.execute('DROP TRIGGER ' + trigger)
        if fault == 'membership':
            db.execute('DELETE FROM research_evidence WHERE workspace=? AND topic=? AND id=?', (research.workspace, research.topic, second_evidence))
        else:
            db.execute('UPDATE research_evidence SET checksum=? WHERE workspace=? AND topic=? AND id=?', ('f' * 64, research.workspace, research.topic, second_evidence))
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
        self.library, self.active = (state.app, (state.workspace, state.topic))
        self.ui_language = language
        self.working = self.busy = self._closing = False
        self.cancel_event = Event()
        self.jobs, self.messages = ([], [])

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
    dialogs = SimpleNamespace(options=Mock(return_value=('How long was the trial?', 'answer')), profile=Mock(return_value=state.profile), approve=Mock(return_value=approve), review=Mock(return_value=save))
    action = ResearchActions(frame, dialogs, gateway_factory=lambda path: state.gateway)
    return (frame, dialogs, action)

def test_ordinary_research_action_prepares_approves_generates_and_saves(research):
    frame, dialogs, action = actions(research)
    action.open()
    selected = frame.complete(0)
    dialogs.approve.assert_called_once_with(frame, selected, research.profile)
    assert research.calls == []
    draft = frame.complete(1).draft
    dialogs.review.assert_called_once_with(frame, draft)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1
    frame.complete(2)
    assert len(research.app.evidence(research.workspace, research.topic)) == 2
    assert len(research.calls) == 1

def test_consent_cancel_has_no_model_or_note_side_effect(research):
    frame, dialogs, action = actions(research, approve=False, language='uk')
    action.open()
    frame.complete(0)
    assert len(frame.jobs) == 1 and (not research.calls)
    dialogs.review.assert_not_called()
    assert frame.messages[-1] == 'Локальне дослідження скасовано. Запит до моделі не надсилався.'

def test_scope_change_after_preparation_does_not_open_profile_consent(research):
    frame, dialogs, action = actions(research)
    action.open()
    _, operation, done = frame.jobs[0]
    selected = operation()
    frame.active = (research.workspace, research.app.create_topic(research.workspace, 'Different topic'))
    done(selected)
    dialogs.profile.assert_not_called()
    assert not research.calls

def test_scope_change_after_consent_does_not_transmit(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.active = (research.workspace, research.app.create_topic(research.workspace, 'Different topic'))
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
    frame.cancel_event.set()
    done(selected)
    dialogs.profile.assert_not_called()
    dialogs.approve.assert_not_called()
    assert len(frame.jobs) == 1 and (not research.calls)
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
    assert not frame.cancel_event.is_set()
    old_done(selected)
    dialogs.profile.assert_not_called()
    assert len(frame.jobs) == 2 and (not research.calls)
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
    assert len(frame.jobs) == (3 if modal == 'review' else 2)
    assert len(research.calls) == (1 if modal == 'review' else 0)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1

def test_late_stop_does_not_hide_an_already_committed_save_receipt(research):
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.complete(1)
    _, operation, done = frame.jobs[2]
    receipt = operation()
    frame.cancel_event.set()
    done(receipt)
    assert any((row.evidence_id == receipt.identity for row in research.app.evidence(research.workspace, research.topic)))
    assert frame.messages[-1].startswith('Research draft saved as a new note.')
    assert len(frame.jobs) == 3 and len(research.calls) == 1

@pytest.mark.parametrize('verdict', ['answer', 'abstain'])
@pytest.mark.parametrize('late_stop', [False, True])
def test_research_generation_progress_is_independent_of_factual_verdict(research, verdict, late_stop):
    from carr_library.progress import ProgressHub, finish_result
    if verdict == 'abstain':
        research.document = response(findings=[], reasoning='The required relation is absent.', verdict=verdict)
    frame, dialogs, action = actions(research, save=False)
    action.open()
    frame.complete(0)
    title, operation, done = frame.jobs[1]
    reporter = ProgressHub().start(title)
    receipt = operation()
    if late_stop:
        frame.cancel_event.set()
    event = finish_result(reporter, receipt, cancelled=frame.cancel_event.is_set())
    assert event.state == ('cancelled' if late_stop else 'complete')
    assert event.verified is (not late_stop)
    assert receipt.draft.status == verdict
    done(receipt)
    if late_stop:
        dialogs.review.assert_not_called()
    else:
        dialogs.review.assert_called_once_with(frame, receipt.draft)
    assert len(frame.jobs) == 2 and len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


@pytest.mark.parametrize('late_stop', [False, True])
def test_research_committed_save_progress_is_not_cancelled(research, late_stop):
    from carr_library.progress import ProgressHub, finish_result
    frame, dialogs, action = actions(research)
    action.open()
    frame.complete(0)
    frame.complete(1)
    title, operation, done = frame.jobs[2]
    reporter = ProgressHub().start(title)
    receipt = operation()
    if late_stop:
        frame.cancel_event.set()
    event = finish_result(reporter, receipt, cancelled=frame.cancel_event.is_set())
    assert event.state == 'complete' and event.verified
    done(receipt)
    assert any(row.evidence_id == receipt.identity
               for row in research.app.evidence(research.workspace, research.topic))
    assert len(frame.jobs) == 3 and len(research.calls) == 1
    assert frame.messages[-1].startswith('Research draft saved as a new note.')


@pytest.mark.parametrize('verdict', ['answer', 'abstain'])
@pytest.mark.parametrize('field,maximum', [('reasoning', 800), ('text', 1800)])
def test_whole_request_text_limits_preserve_exact_text_without_trimming(research, field, maximum, verdict):
    value = ' ' + 'x' * (maximum - 2) + ' '
    research.document['audit']['verdict'] = verdict
    target = research.document['findings'][0] if field == 'text' else research.document['audit']
    target[field] = value
    result = _parse(json.dumps(research.document), research.selected)
    assert result[0] == verdict
    if verdict == 'abstain':
        assert result[1] == ()
    elif field == 'text':
        assert result[1][0].text == value
    target[field] += 'x'
    with pytest.raises(ValueError):
        _parse(json.dumps(research.document), research.selected)

@pytest.mark.parametrize('fault', ['foreign-span', 'missing-finding', 'empty-audit', 'extra-field'])
def test_abstain_verdict_does_not_bypass_full_response_validation(research, fault):
    research.document = response(reasoning='An original required value is missing.', verdict='abstain')
    item = research.document['findings'][0]
    if fault == 'foreign-span':
        item['basis'] = ['E999.1']
    elif fault == 'missing-finding':
        item['text'] = ''
    elif fault == 'empty-audit':
        research.document['audit']['reasoning'] = ''
    else:
        item['reason'] = 'Invented'
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1

@pytest.mark.parametrize('verdict', [None, True, 1, [], {}, '', 'ANSWER', ' answer', 'answer ', 'no', 'unknown'])
def test_answerability_verdict_is_closed_without_coercion_or_normalization(research, verdict):
    research.document['audit']['verdict'] = verdict
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1

@pytest.mark.parametrize('verdict', ['answer', 'abstain'])
@pytest.mark.parametrize('field', ['reasoning', 'text'])
@pytest.mark.parametrize('invalid', ['\u00ad', '\u200b', '\x00', '\t', '\r', '\ud800'])
def test_invalid_unicode_in_audit_or_later_finding_rejects_whole_response(research, verdict, field, invalid):
    research.document['audit']['verdict'] = verdict
    value = 'A complete synthetic statement.' + invalid
    if field == 'reasoning':
        research.document['audit']['reasoning'] = value
    else:
        research.document['findings'].append(finding(text=value))
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1
    if field == 'reasoning':
        assert research.document['audit']['reasoning'] == value
    else:
        assert research.document['findings'][-1]['text'] == value

def test_canonical_span_order_cannot_disguise_a_duplicate_finding(research):
    selected, _, _ = two_source_input(research)
    basis = [row.key + '.1' for row in selected.sources]
    first = finding(basis=basis)
    second = dict(first, basis=list(reversed(basis)))
    with pytest.raises(ValueError, match='duplicated'):
        _parse(json.dumps(response(findings=[first, second])), selected)

def test_factual_audit_never_substitutes_for_or_enters_the_displayed_answer(research):
    marker = 'GROUNDING_AUDIT_NOT_FOR_DISPLAY'
    text = 'The observation lasted 37 minutes.'
    research.document['audit']['reasoning'] = marker
    research.document['findings'][0]['text'] = text
    draft = generate(research)
    assert draft.claims[0].text == text
    assert marker not in render_research(draft)
    saved = save_research(research.app, draft)
    reopened = LibraryApp(research.app.root)
    note = reopened.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert text in note and marker not in note and (len(research.calls) == 1)

@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_saved_abstention_retains_all_selected_references_across_restore(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import decode_evidence_snapshot
    selected, _, _ = focused_summary_input(research)
    research.document['audit'] = dict(reasoning='A required relation is missing.', verdict='abstain')
    draft = generate(research, selected=selected)
    assert draft.status == 'abstain' and (not draft.claims)
    saved = save_research(research.app, draft)
    with research.app.read(research.workspace) as db:
        payload, checksum = db.execute('SELECT payload,checksum FROM research_evidence WHERE workspace=? AND topic=? AND id=?', (research.workspace, research.topic, saved)).fetchone()
    _, references = decode_evidence_snapshot(payload, checksum)
    assert {reference.evidence for reference in references} == {source.evidence_id for source in selected.sources}
    root = research.app.root.parent
    manifest = create_backup(research.app, root / 'abstention-backup')
    restore_backup(root / 'abstention-backup', root / 'abstention-restored', manifest)
    restored = LibraryApp(root / 'abstention-restored')
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence.note == render_research(draft)
    primary, secondary = selected.sources
    primary_bytes = restored.assets.resolve(primary.anchor.identity.asset_sha256).read_bytes()
    path = restored.assets.resolve(secondary.anchor.identity.asset_sha256)
    if fault == 'corrupt':
        path.write_bytes(b'Changed selected source retained by the abstention.')
    else:
        path.unlink()
    assert restored.assets.resolve(primary.anchor.identity.asset_sha256).read_bytes() == primary_bytes
    with pytest.raises((ValueError, OSError)):
        restored.get_notebook_hit(research.workspace, research.topic, saved)
    assert len(research.calls) == 1


def _selected_source_labels(selected, **labels):
    source, = selected.sources
    anchor = replace(source.anchor, metadata=replace(source.anchor.metadata, **labels))
    return replace(selected, sources=(replace(source, anchor=anchor),))


def test_source_label_swap_changes_actual_request_without_changing_original_spans(tmp_path):
    """The edition name may occur only in authentic bibliography, not the quote."""
    selections = []
    for number, labels in enumerate((('First', 'Revised'), ('Revised', 'First'))):
        app = LibraryApp(tmp_path / f'label-library-{number}')
        workspace = app.create_workspace('Source labels')
        topic = app.create_topic(workspace, 'Selected editions')
        for days, edition in zip((6, 11), labels):
            raw = f'The permitted interval is {days} days.'
            app.add_text(workspace, 'Test manual', raw, edition=edition)
            hit, = app.search(workspace, raw)
            app.save_hit(workspace, topic, hit.ref, hit.revision)
        selections.append(prepare_research(app, workspace, topic,
            'What is the permitted interval in the revised edition?'))
    first, second = map(research_request, selections)
    documents = [json.loads(request.text) for request in (first, second)]
    originals = [[dict(id=source['id'], spans=source['spans'])
                  for source in document['sources']] for document in documents]
    assert originals[0] == originals[1]
    assert first.response_schema == second.response_schema
    assert first.system_text == second.system_text
    assert first.text != second.text
    profile = ProviderProfile('local-labels', 'Local labels', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    assert first.fingerprint(profile) != second.fingerprint(profile)
    revised_texts = [next(''.join(span['text'] for span in source['spans'])
        for source in document['sources'] if source['labels']['edition'] == 'Revised')
        for document in documents]
    assert revised_texts == ['The permitted interval is 11 days.',
                             'The permitted interval is 6 days.']


@pytest.mark.parametrize(('title', 'edition'), [
    (None, None), ('', ''),
    ('Науковий «Літопис»\nСерія І', 'Переглянуте — 2026'),
    ('Cafe\u0301 🧭', 'Druhé vydanie'),
], ids=['missing', 'empty', 'uk-multiline', 'decomposed-and-astral'])
def test_source_labels_preserve_missing_values_and_exact_unicode(research, title, edition):
    selected = _selected_source_labels(research.selected, title=title, edition=edition,
        author='AUTHOR_NOT_FOR_MODEL', volume='VOLUME_NOT_FOR_MODEL')
    request = research_request(selected)
    source, = json.loads(request.text)['sources']
    assert source['labels'] == dict(title=title, edition=edition)
    assert set(source) == {'id', 'labels', 'spans'}
    assert ''.join(span['text'] for span in source['spans']) == research.raw
    for private in ('AUTHOR_NOT_FOR_MODEL', 'VOLUME_NOT_FOR_MODEL', 'PRIVATE NOTE',
                    'OTHER WORKSPACE', str(research.app.root), selected.workspace,
                    selected.topic, selected.sources[0].evidence_id):
        assert private not in request.text
    assert not research.calls


@pytest.mark.parametrize(('field', 'value'), [
    ('title', 23), ('edition', False), ('title', 'bad\x00label'),
    ('edition', '\ud800'), ('title', 'x' * 24_001),
], ids=['title-type', 'edition-type', 'nul', 'surrogate', 'oversized'])
def test_invalid_source_labels_fail_before_any_local_request(research, field, value):
    selected = _selected_source_labels(research.selected, **{field: value})
    with pytest.raises(ValueError):
        research_request(selected)
    assert not research.calls


def test_source_labels_share_the_existing_evidence_budget(research, monkeypatch):
    from carr_library.research import local_answers
    # Original text alone exactly fits. Its newly disclosed labels must also fit,
    # not escape the bound merely because they are catalog metadata.
    monkeypatch.setattr(local_answers, 'MAX_SOURCE_BYTES', len(research.raw.encode('utf-8')))
    with pytest.raises(ValueError, match='budget'):
        prepare_research(research.app, research.workspace, research.topic,
            research.selected.question)
    with pytest.raises(ValueError, match='budget'):
        research_request(research.selected)
    assert not research.calls


def test_source_label_change_cannot_reuse_an_old_consent_fingerprint(research):
    previous = _selected_source_labels(research.selected, edition='Previously approved edition')
    request = research_request(previous)
    approval = JobApproval(uuid4().hex, research.profile.fingerprint,
        (request.fingerprint(research.profile),), allow_loopback=True)
    with pytest.raises(ProviderError, match='outside the approved job'):
        generate_research(research.app, research.selected, research.gateway,
            research.profile, approval=approval, operation_id=uuid4().hex,
            profile_store=research.store)
    assert not research.calls


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_source_labels_are_disclosed_by_the_ordinary_consent_dialog(research, monkeypatch, language):
    import sys
    from carr_library.ui import research_answers
    selected = _selected_source_labels(research.selected,
        title='Науковий «Літопис»', edition='Переглянуте — 2026')
    preview = {}
    destroyed = []
    def dialog(frame, **options):
        preview.update(options)
        return SimpleNamespace(ShowModal=lambda: 1, Destroy=lambda: destroyed.append(True))
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_OK=1))
    monkeypatch.setattr(research_answers, 'make_text_dialog', dialog)
    assert research_answers.ResearchDialogs().approve(
        SimpleNamespace(ui_language=language), selected, research.profile)
    labels = json.loads(research_request(selected).text)['sources'][0]['labels']
    assert labels['title'] in preview['value'] and labels['edition'] in preview['value']
    assert research.raw in preview['value'] and selected.question in preview['value']
    assert research.profile.endpoint in preview['value'] and research.profile.model in preview['value']
    assert ('назви джерел' if language == 'uk' else 'source titles') in preview['value']
    assert ('Назва джерела:' if language == 'uk' else 'Source title:') in preview['value']
    assert ('Видання:' if language == 'uk' else 'Edition:') in preview['value']
    assert 'PRIVATE NOTE' not in preview['value'] and str(research.app.root) not in preview['value']
    assert destroyed == [True] and not research.calls

@pytest.mark.parametrize('text', [
    'See pp. 999–1000.',
    'Див. с. 999.',
    'Див. сс. 999–1000.',
    'Page: 999.',
    'Стор.: 999.',
])
def test_generated_page_locator_variants_are_refused_in_wire_and_saved_schema(research, text):
    research.document['findings'][0]['text'] = text
    with pytest.raises(ValueError, match='invent page citations'):
        generate(research)
    assert len(research.calls) == 1
    stored = dict(schema='carr-research-draft/1', status='answer', reason='',
                  claims=[dict(text=text, evidence=[research.selected.sources[0].key])])
    with pytest.raises(ValueError, match='invent page citations'):
        _parse_stored_draft(json.dumps(stored), research.selected)
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


@pytest.mark.parametrize('text', [
    'Wait 20 seconds.',
    'Очікуйте 20 с.',
    'Compare page layouts before export.',
    'Use the next page.',
    'Порівняйте сторінки перед експортом.',
    'The applied version is 2.',
])
def test_ordinary_prose_without_page_locator_remains_accepted(research, text):
    research.document['findings'][0]['text'] = text
    draft = generate(research)
    assert draft.claims[0].text == text
    stored = dict(schema='carr-research-draft/1', status='answer', reason='',
                  claims=[dict(text=text, evidence=list(draft.claims[0].evidence))])
    assert _parse_stored_draft(json.dumps(stored), research.selected)[1][0].text == text
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1

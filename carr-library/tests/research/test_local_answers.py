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


def part(*, ask='How long did the observation last?',
         audit='The excerpt records the elapsed observation duration.',
         basis=None, finding='The observation lasted 37 minutes.', verdict='established'):
    return dict(ask=ask, audit=audit, basis=['E1.1'] if basis is None else basis,
                finding=finding, verdict=verdict)


def response(*, parts=None):
    return dict(parts=[part()] if parts is None else parts, schema=SCHEMA)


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
    research.document['parts'][0]['finding'] = 'The "Reed" observation lasted 37 minutes.'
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
    active = research_schema(selected)['properties']['parts']['items']['anyOf'][0]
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
    research.document['parts'][0]['source_text'] = 'A model-created quotation.'
    with pytest.raises(ValueError, match='exact ask'):
        generate(research)
    assert len(research.calls) == 1


def test_wire5_has_no_model_status_and_host_derives_missing_abstention(research):
    schema = research_schema(research.selected)
    assert SCHEMA == 'carr-research-draft/5' and 'anyOf' not in schema
    assert schema['required'] == ['parts', 'schema']
    assert set(schema['properties']) == {'parts', 'schema'}
    research.document['parts'][0].update(basis=[], finding='', verdict='missing')
    draft = generate(research)
    assert draft.status == 'abstain' and draft.claims == ()
    assert draft.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 1


def test_related_source_abstention_keeps_no_answer_claims(research):
    selected = prepare_research(research.app, research.workspace, research.topic,
        'What temperature was measured?')
    research.document = response(parts=[part(ask='What temperature was measured?',
        audit='The source explicitly says no temperature was recorded; it supplies no measured value.',
        basis=[], finding='', verdict='missing')])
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
    assert 'EVERY' in prompt and 'span' in prompt and 'SHORT' in prompt
    assert 'without a second' in prompt and 'verdict=missing' in prompt
    assert 'Original edition' not in prompt and '37 minutes' not in prompt
    expected = 'Ukrainian (uk)' if language == 'uk' else 'English (en)'
    assert f'Write ask, audit and finding in {expected}.' in prompt


@pytest.mark.parametrize(('language', 'historical_sha256'), [
    ('en', 'eb8cfd70c18857c4db60ff2fc77f5d46d1112e3e3fb85ea0a9984f6eecdaea36'),
    ('uk', '428060204cdffaafd54fe353f1f01ba89dbb9038a23ce8c137e849499fa7845f'),
])
def test_summary_protocol_preserves_complete_procedures_after_historical_failures(language, historical_sha256):
    summary = research_prompt(language, 'summary')
    assert sha256(summary.encode('utf-8')).hexdigest() != historical_sha256
    assert 'actual steps, their order' in summary
    assert 'interval alone does not answer how' in summary
    assert 'only if is not if' in summary and 'condition' in summary and 'exception' in summary
    assert 'final step' in summary and 'original finite verbs' in summary
    assert 'prerequisites, not by source IDs' in summary
    assert research_prompt(language, 'answer') == research_prompt(language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_answer_protocol_keeps_requested_relation_and_supported_negative(language):
    answer = ' '.join(research_prompt(language, 'answer').split())
    assert 'missing trigger' in answer and 'explicit triggering facts' in answer
    assert 'order, proximity or related subject matter' in answer
    assert 'actual observations and intervals' in answer
    assert 'requested attribute type and relation' in answer
    assert 'audit is NOT displayed' in answer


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
    research.document['parts'][0].update(ask='Was any temperature recorded?',
        audit='The excerpt explicitly states that no temperature was recorded.',
        finding='No temperature was recorded.')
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
    research.document['parts'] = [part(ask='What unknown value was measured?',
        audit='The requested value is not present in the excerpt.',
        basis=[], finding='', verdict='missing')]
    draft = generate(research)
    assert draft.status == 'abstain' and not draft.claims
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


@pytest.mark.parametrize('bad_basis', [
    [], ['E1.99'], ['E1.1', 'E1.1'], [True], ['Е1.1'], 'E1.1',
])
def test_findings_require_distinct_authentic_exact_source_spans(research, bad_basis):
    research.document['parts'][0]['basis'] = bad_basis
    with pytest.raises(ValueError, match='spans'):
        generate(research)
    assert len(research.calls) == 1


@pytest.mark.parametrize('basis', [['E999'], ['E1'], ['J'], [1], [None]])
def test_parts_cannot_use_source_aliases_global_units_or_coerced_span_refs(research, basis):
    research.document['parts'][0]['basis'] = basis
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1


def test_structural_coverage_does_not_claim_semantic_entailment(research):
    # This intentionally answers a different relation. The parser cannot prove
    # semantic entailment; actual independent claim review must reject it.
    research.document['parts'][0]['finding'] = 'No temperature was recorded.'
    draft = generate(research)
    assert draft.status == 'answer' and draft.claims[0].text == 'No temperature was recorded.'


@pytest.mark.parametrize('schema', ['carr-research-draft/1', 'carr-research-draft/3', 'carr-research-draft/4'])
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
    'missing-parts', 'empty-parts', 'nonarray-parts', 'extra-top-status', 'extra-top-claims',
    'extra-part-field', 'missing-ask', 'empty-ask', 'oversized-ask', 'empty-audit',
    'oversized-audit', 'nontext-audit', 'empty-finding', 'oversized-finding',
    'page-en', 'page-uk', 'missing-with-basis', 'missing-with-finding',
    'missing-whitespace-finding', 'duplicate-part', 'unknown-verdict', 'unknown-schema',
])
def test_malformed_or_invented_wire_never_becomes_a_draft(research, fault):
    document = research.document
    item = document['parts'][0]
    if fault == 'missing-parts':
        document.pop('parts')
    elif fault == 'empty-parts':
        document['parts'] = []
    elif fault == 'nonarray-parts':
        document['parts'] = {}
    elif fault == 'extra-top-status':
        document['status'] = 'answer'
    elif fault == 'extra-top-claims':
        document['claims'] = []
    elif fault == 'extra-part-field':
        item['source_text'] = 'Invented original'
    elif fault == 'missing-ask':
        item.pop('ask')
    elif fault == 'empty-ask':
        item['ask'] = ' '
    elif fault == 'oversized-ask':
        item['ask'] = 'x' * 241
    elif fault == 'empty-audit':
        item['audit'] = ''
    elif fault == 'oversized-audit':
        item['audit'] = 'x' * 801
    elif fault == 'nontext-audit':
        item['audit'] = ['A factual check']
    elif fault == 'empty-finding':
        item['finding'] = ''
    elif fault == 'oversized-finding':
        item['finding'] = 'x' * 1801
    elif fault == 'page-en':
        item['finding'] = 'On page 999 this is established.'
    elif fault == 'page-uk':
        item['finding'] = 'На сторінці 999 наведено відповідь.'
    elif fault == 'missing-with-basis':
        item.update(verdict='missing', finding='')
    elif fault == 'missing-with-finding':
        item.update(verdict='missing', basis=[])
    elif fault == 'missing-whitespace-finding':
        item.update(verdict='missing', basis=[], finding=' ')
    elif fault == 'duplicate-part':
        document['parts'].append(dict(item))
    elif fault == 'unknown-verdict':
        item['verdict'] = 'answer'
    elif fault == 'unknown-schema':
        document['schema'] = 'carr-research-draft/4'
    else:
        raise AssertionError(fault)
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_findings_are_published_exactly_once_without_shortening_or_a_second_call(research):
    finding = 'First inspect the complete record; then compare it with the control log after the stated wait.'
    research.document['parts'][0]['finding'] = finding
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
    spans = research_spans(selected)
    assert len(spans) == 256
    with pytest.raises(ValueError):
        research_schema(replace(selected, sources=sources + (replace(template, key='E33'),)))
    request = research_request(selected)
    assert len(request.response_schema.encode('utf-8')) <= 64 * 1024
    assert request.max_output_tokens == 1536
    schema = json.loads(request.response_schema)
    assert list(schema['properties']) == ['parts', 'schema']
    parts = schema['properties']['parts']
    assert parts['minItems'] == 1 and parts['maxItems'] == 33
    for branch in parts['items']['anyOf']:
        assert list(branch['properties']) == ['ask', 'audit', 'basis', 'finding', 'verdict']
        assert branch['required'] == ['ask', 'audit', 'basis', 'finding', 'verdict']
        assert branch['additionalProperties'] is False
        assert branch['properties']['ask']['maxLength'] == 240
        assert branch['properties']['audit']['maxLength'] == 800
    active, missing = parts['items']['anyOf']
    assert active['properties']['basis']['items']['enum'] == [span.key for span in spans]
    assert active['properties']['basis']['maxItems'] == 64
    assert active['properties']['finding']['maxLength'] == 1800
    assert missing['properties']['basis'] == {'const': []}
    assert missing['properties']['finding']['const'] == ''
    provider_sorted = json.loads(json.dumps(schema, sort_keys=True))
    assert list(provider_sorted['properties']) == ['parts', 'schema']
    assert all(list(branch['properties']) == ['ask', 'audit', 'basis', 'finding', 'verdict']
               for branch in provider_sorted['properties']['parts']['items']['anyOf'])


def test_thirty_three_parts_keep_requested_order_and_stable_cross_source_citations(research):
    template = research.selected.sources[0]
    sources = tuple(replace(template, key=f'E{n}') for n in range(1, 33))
    selected = replace(research.selected, sources=sources, mode='summary')
    keys = [source.key for source in sources]
    parts = [part(ask=f'What is recorded for requested part {number}?',
                  basis=[key + '.1'], finding='Generated finding ' + key)
             for number, key in enumerate(reversed(keys), 1)]
    parts.append(part(ask='What combined relation is requested?',
        basis=[key + '.1' for key in reversed(keys)], finding='A combined requested conclusion.'))
    status, claims, reason = _parse(json.dumps(response(parts=parts)), selected)
    assert status == 'answer' and reason == ''
    assert MAX_SOURCES == 32 and MAX_CLAIMS == 33 and len(claims) == 33
    assert [claim.evidence for claim in claims[:-1]] == [(key,) for key in reversed(keys)]
    assert [claim.text for claim in claims] == [row['finding'] for row in parts]
    assert claims[-1].evidence == tuple(keys)
    stored = dict(schema='carr-research-draft/1', status=status, reason=reason,
        claims=[dict(text=claim.text, evidence=list(claim.evidence)) for claim in claims])
    assert len(_parse_stored_draft(json.dumps(stored), selected)[1]) == 33
    stored['claims'].append(dict(stored['claims'][0]))
    with pytest.raises(ValueError):
        _parse_stored_draft(json.dumps(stored), selected)


def test_part_count_and_utf8_output_budget_are_not_expanded(research):
    document = response(parts=[part(ask=f'Part {number}?') for number in range(34)])
    with pytest.raises(ValueError, match='bounded original requested'):
        _parse(json.dumps(document), research.selected)
    sources = tuple(replace(research.selected.sources[0], key=f'E{number}') for number in range(1, 9))
    selected = replace(research.selected, sources=sources)
    document = response(parts=[part(ask=f'What is recorded for {source.key}?',
        basis=[source.key + '.1'], finding='ї' * 1500) for source in sources])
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


def two_source_input(state):
    raw = 'The second synthetic observation lasted 14 minutes in the revised edition.'
    state.app.add_text(state.workspace, 'Revised observation', raw, edition='Revised')
    hit, = state.app.search(state.workspace, raw)
    second_evidence = state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic, 'Compare the two durations.')
    first = next(s for s in selected.sources if s.anchor.quote == state.raw)
    second = next(s for s in selected.sources if s.anchor.quote == raw)
    findings = {
        first.key: part(ask='How long was the first observation?',
            basis=[first.key + '.1'], finding='The first observation lasted 37 minutes.'),
        second.key: part(ask='How long was the revised observation?',
            audit='The revised source records the duration of the revised observation.',
            basis=[second.key + '.1'], finding='The revised observation lasted 14 minutes.')}
    # This fixture requests selected-source order deliberately. Other tests
    # reverse part order to prove that the parser never sorts generated prose.
    state.document = response(parts=[findings[source.key] for source in selected.sources])
    return selected, second, second_evidence


def two_source_draft(state):
    selected, second, second_evidence = two_source_input(state)
    return generate(state, selected=selected), second, second_evidence


def test_a_part_cannot_supply_its_own_source_identity_or_citation_field(research):
    selected, second, _ = two_source_input(research)
    research.document['parts'][0]['evidence'] = [second.key]
    with pytest.raises(ValueError, match='exact ask'):
        generate(research, selected=selected)
    assert len(research.calls) == 1


def test_authentic_span_identity_alone_does_not_prove_the_requested_edition_relation(research):
    selected, second, _ = two_source_input(research)
    first = next(row for row in research.document['parts'] if 'first observation' in row['ask'])
    first['basis'] = [second.key + '.1']
    # Wire5 legitimately allows a part to combine sources. An authentic but
    # semantically wrong basis must fail independent claim review, not acquire
    # a fabricated structural guarantee about the edition's meaning.
    draft = generate(research, selected=selected)
    claim = next(row for row in draft.claims if 'first observation' in row.text)
    assert claim.evidence == (second.key,) and claim.text == first['finding']
    assert len(research.calls) == 1


def focused_summary_input(state):
    raw = 'The unrelated synthetic register cover is green.'
    state.app.add_text(state.workspace, 'Unrelated register', raw)
    hit, = state.app.search(state.workspace, raw)
    state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic,
        'Summarize the observation duration only.', mode='summary')
    relevant = next(row for row in selected.sources if row.anchor.quote == state.raw)
    unrelated = next(row for row in selected.sources if row.anchor.quote == raw)
    state.document = response(parts=[part(basis=[relevant.key + '.1'])])
    return selected, relevant, unrelated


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
        research.document['parts'][0].update(basis=[], finding='', verdict='missing')
    path = research.app.assets.resolve(unrelated.anchor.identity.asset_sha256)
    research.after = lambda: path.write_bytes(b'Changed unreferenced original.')
    with pytest.raises((ValueError, OSError)):
        generate(research, selected=selected)
    assert len(research.calls) == 1


def test_any_missing_part_abstains_without_requiring_partial_findings_to_be_published(research):
    selected, second, _ = two_source_input(research)
    row = next(item for item in research.document['parts'] if second.key + '.1' in item['basis'])
    row.update(basis=[], finding='', verdict='missing')
    result = generate(research, selected=selected)
    assert result.status == 'abstain' and result.claims == ()
    assert result.reason == 'The supplied excerpts do not establish the requested fact.'
    assert len(research.calls) == 1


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
    finding = 'No. The revision may not be released because the required reviewer approval is absent.'
    research.document = response(parts=[part(
        ask='May the revision be released at the recorded moment?',
        audit=('The rule requires approval and the observation explicitly records its absence.'
               if explicit_negative else
               'Reading the revision does not establish whether the required approval was given.'),
        basis=[key + '.1' for key in reversed(keys)] if explicit_negative else [],
        finding=finding if explicit_negative else '',
        verdict='established' if explicit_negative else 'missing')])
    draft = generate(research, selected=selected)
    assert len(research.calls) == 1
    if explicit_negative:
        assert draft.status == 'answer' and len(draft.claims) == 1
        assert draft.claims[0].text == finding and draft.claims[0].evidence == tuple(keys)
    else:
        assert draft.status == 'abstain' and draft.claims == ()
    # The response is synthetic: this verifies projection, not model reasoning.
    # Synthetic selected findings verify transport/projection, not model reasoning.


@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_all_references_survive_restore_and_second_original_is_rechecked(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import EvidenceReference, decode_evidence_snapshot
    draft, _, _ = two_source_draft(research)
    assert len(draft.input.sources) == 2
    assert tuple(claim.evidence for claim in draft.claims) == tuple(
        (source.key,) for source in draft.input.sources)
    # This fixture requests selected-source order; the first cited source anchors the note.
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


@pytest.mark.parametrize('field,maximum', [('ask', 240), ('audit', 800), ('finding', 1800)])
def test_part_text_limits_preserve_exact_text_without_trimming(research, field, maximum):
    value = ' ' + 'x' * (maximum - 2) + ' '
    research.document['parts'][0][field] = value
    result = _parse(json.dumps(research.document), research.selected)
    assert result[0] == 'answer'
    if field == 'finding':
        assert result[1][0].text == value
    research.document['parts'][0][field] += 'x'
    with pytest.raises(ValueError):
        _parse(json.dumps(research.document), research.selected)


@pytest.mark.parametrize('fault', ['foreign-span', 'missing-finding', 'empty-audit', 'extra-field'])
def test_missing_first_part_does_not_bypass_validation_of_later_parts(research, fault):
    first = part(ask='Which unrecorded value is requested?',
                 audit='The requested value is absent.', basis=[], finding='', verdict='missing')
    second = part()
    if fault == 'foreign-span':
        second['basis'] = ['E999.1']
    elif fault == 'missing-finding':
        second['finding'] = ''
    elif fault == 'empty-audit':
        second['audit'] = ''
    else:
        second['reason'] = 'Invented'
    research.document = response(parts=[first, second])
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.calls) == 1


def test_canonical_span_order_cannot_disguise_a_duplicate_part(research):
    selected, _, _ = two_source_input(research)
    basis = [row.key + '.1' for row in selected.sources]
    first = part(ask='What is the requested comparison?', basis=basis)
    second = dict(first, basis=list(reversed(basis)), audit='Different audit wording.')
    with pytest.raises(ValueError, match='duplicated'):
        _parse(json.dumps(response(parts=[first, second])), selected)


def test_factual_audit_never_substitutes_for_or_enters_the_displayed_answer(research):
    audit_marker = 'GROUNDING_AUDIT_NOT_FOR_DISPLAY'
    finding = 'The observation lasted 37 minutes.'
    research.document['parts'][0].update(audit=audit_marker, finding=finding)
    draft = generate(research)
    assert draft.claims[0].text == finding
    assert audit_marker not in render_research(draft)
    saved = save_research(research.app, draft)
    reopened = LibraryApp(research.app.root)
    note = reopened.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert finding in note and audit_marker not in note
    assert len(research.calls) == 1


@pytest.mark.parametrize('fault', ['corrupt', 'delete'])
def test_saved_abstention_retains_all_selected_references_across_restore(research, fault):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import decode_evidence_snapshot
    selected, _, _ = focused_summary_input(research)
    research.document['parts'][0].update(basis=[], finding='', verdict='missing')
    draft = generate(research, selected=selected)
    assert draft.status == 'abstain' and not draft.claims
    saved = save_research(research.app, draft)
    with research.app.read(research.workspace) as db:
        payload, checksum = db.execute('SELECT payload,checksum FROM research_evidence '
            'WHERE workspace=? AND topic=? AND id=?',
            (research.workspace, research.topic, saved)).fetchone()
    _, references = decode_evidence_snapshot(payload, checksum)
    assert {reference.evidence for reference in references} == {
        source.evidence_id for source in selected.sources}
    root = research.app.root.parent
    manifest = create_backup(research.app, root / 'abstention-backup')
    restore_backup(root / 'abstention-backup', root / 'abstention-restored', manifest)
    restored = LibraryApp(root / 'abstention-restored')
    assert restored.get_notebook_hit(research.workspace, research.topic, saved).evidence.note == (
        render_research(draft))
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

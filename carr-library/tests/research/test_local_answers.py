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
from carr_library.research.local_answers import (SCHEMA, generate_research, prepare_research,
    render_research, research_prompt, research_request, research_schema, research_spans, save_research)


def response(*, status='answer', claims=None, reason='', assessment=None):
    claims = claims if claims is not None else [dict(text='The observation lasted 37 minutes.')]
    claims = [dict(claim, covers=claim.get('covers', [number])) for number, claim in enumerate(claims, 1)]
    if assessment is None:
        assessment = [dict(requirement='Requested observation duration',
            span_ids=['E1.1'], source_id='E1',
            sufficient=status == 'answer')]
    if isinstance(assessment, list):
        # Test fixture shorthand only; real provider responses must use the
        # exact grouped wire protocol and are never repaired by the parser.
        grouped = dict(checks=[], missing_index=None)
        for item in assessment:
            item = dict(item)
            if 'evidence' not in item:
                item['evidence'] = [dict(source_id=item.pop('source_id'),
                                        span_ids=item.pop('span_ids'))]
            grouped['checks'].append(item)
            if not item['sufficient'] and grouped['missing_index'] is None:
                grouped['missing_index'] = len(grouped['checks'])
        assessment = grouped
    return dict(schema=SCHEMA, assessment=assessment, status=status, claims=claims, reason=reason)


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


def test_canonical_provider_schema_keeps_checklist_before_branch_decision(research):
    # b6000 emits required properties in their serialized order. Inspect the
    # actual typed provider payload after canonical serialization.
    generate(research)
    schema = research.calls[0]['response_format']['schema']
    for branch in schema['anyOf']:
        properties = branch['properties']
        assert properties['schema']['const'] == 'carr-research-draft/6'
        assert list(properties['assessment']['properties']) == ['checks', 'missing_index']
    claim = schema['anyOf'][0]['properties']['claims']['items']
    assert list(claim['properties']) == ['covers', 'text']
    assert claim['additionalProperties'] is False


def test_even_authentic_redundant_claim_evidence_is_rejected_without_repair(research):
    research.document['claims'][0]['evidence'] = ['E1']
    with pytest.raises(ValueError, match='may only contain generated prose and assessed-part references'):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_quoted_name_is_generated_prose_and_original_quotes_remain_application_owned(research):
    # A name's punctuation is not a trusted quotation field or page locator.
    # This synthetic contract does not certify the factual correctness of prose.
    research.document = response(claims=[dict(
        text='The "Reed" observation lasted 37 minutes.')])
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
    grammar = research_schema(selected)
    supported = grammar['anyOf'][0]['properties']['assessment']['properties']['checks']
    evidence = supported['items']['properties']['evidence']['items']['anyOf']
    assert evidence[0]['properties']['source_id'] == dict(type='string', const=source.key)
    assert evidence[0]['properties']['span_ids']['items']['enum'] == [span.key for span in spans]
    assert 'pattern' not in grammar['anyOf'][0]['properties']['claims']['items']['properties']['text']


def test_changed_exact_span_changes_the_approved_request_identity(research):
    source = research.selected.sources[0]
    changed = replace(research.selected, sources=(replace(source,
        anchor=replace(source.anchor, quote=source.anchor.quote.replace('37', '38'))),))
    assert research_request(changed).fingerprint(research.profile) != research_request(research.selected).fingerprint(research.profile)
    # The real generate path separately reauthenticates this altered snapshot.
    with pytest.raises(ValueError, match='changed'):
        generate(research, selected=changed)
    assert research.calls == []


def test_model_cannot_supply_a_replacement_literal_span(research):
    research.document['assessment']['checks'][0]['source_text'] = 'A model-created quotation.'
    with pytest.raises(ValueError, match='exact source'):
        generate(research)
    assert len(research.calls) == 1


def test_decode_schema_agrees_with_status_for_both_answer_and_abstention(research):
    answer, abstain = research_schema(research.selected)['anyOf']
    answer_parts = answer['properties']['assessment']['properties']
    abstain_parts = abstain['properties']['assessment']['properties']
    assert answer_parts['checks']['minItems'] == 1
    assert answer_parts['checks']['maxItems'] == 8
    assert answer_parts['checks']['items']['properties']['sufficient'] == dict(type='boolean', const=True)
    assert answer_parts['missing_index'] == dict(const=None)
    assert abstain_parts['checks']['minItems'] == 1
    assert abstain_parts['checks']['maxItems'] == 8
    assert abstain_parts['checks']['items']['properties']['sufficient'] == dict(type='boolean')
    assert abstain_parts['missing_index'] == dict(type='integer', enum=list(range(1, 9)))
    assert abstain['properties']['claims'] == dict(const=[])
    # Application parsing still validates the same invariant independently.
    research.document['assessment']['checks'][0]['sufficient'] = False
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)


def test_grouped_schema_stays_within_provider_budget_at_maximum_selected_sources(research):
    from carr_library.providers import MAX_LOCAL_RESEARCH_SCHEMA
    from carr_library.research.local_answers import MAX_SOURCES, MAX_SOURCE_BYTES
    original = research.selected.sources[0]
    labels = json.loads(research_request(research.selected).text)['sources'][0]['labels']
    label_bytes = len(json.dumps(labels, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')).encode('utf-8'))
    raw = 'x' * (MAX_SOURCE_BYTES // MAX_SOURCES - label_bytes)
    assert (len(raw.encode('utf-8')) + label_bytes) * MAX_SOURCES == MAX_SOURCE_BYTES
    selected = replace(research.selected, sources=tuple(replace(original, key=f'E{n}',
        anchor=replace(original.anchor, quote=raw, end=original.anchor.start + len(raw)))
        for n in range(1, MAX_SOURCES + 1)))
    # Constructing the actual typed request applies the existing provider's
    # byte budget and reference prohibition; neither is relaxed for the schema.
    request = research_request(selected)
    assert len(request.response_schema.encode('utf-8')) <= MAX_LOCAL_RESEARCH_SCHEMA
    parts = json.loads(request.response_schema)['anyOf'][0]['properties']['assessment']['properties']
    alternatives = parts['checks']['items']['properties']['evidence']['items']['anyOf']
    assert len(alternatives) == MAX_SOURCES
    actual = {span.key: span.source_key for span in research_spans(selected)}
    for alternative in alternatives:
        properties = alternative['properties']
        source = properties['source_id']['const']
        assert all(actual[key] == source for key in properties['span_ids']['items']['enum'])
    # Labels and quote bytes share the same unchanged input budget. One extra
    # quote byte must be rejected even though the source count still fits.
    first = selected.sources[0]
    oversized = replace(selected, sources=(replace(first,
        anchor=replace(first.anchor, quote=raw + 'x', end=first.anchor.end + 1)),
        *selected.sources[1:]))
    with pytest.raises(ValueError, match='budget'):
        research_request(oversized)


def test_related_source_abstention_keeps_no_answer_claims(research):
    selected = prepare_research(research.app, research.workspace, research.topic,
        'What temperature was measured?')
    research.document = response(status='abstain', claims=[],
        reason='The supplied excerpts do not establish the requested fact.',
        assessment=[dict(requirement='Measured temperature', span_ids=['E1.1'],
                         source_id='E1', sufficient=False)])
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
def test_assessed_protocol_has_only_selected_language_and_brief_source_checklist(language, mode):
    prompt = research_prompt(language, mode)
    assert 'assessment' in prompt and 'span_ids' in prompt
    assert 'one-based assessment item' in prompt and 'empty claim object' in prompt
    assert '240' in prompt and 'NEUTRAL QUESTION' in prompt
    if language == 'uk':
        assert 'Write claim text and assessment requirement in Ukrainian (uk).' in prompt
        assert 'Надані уривки не підтверджують запитуваного факту.' in prompt
        assert 'The supplied excerpts do not establish' not in prompt
    else:
        assert 'Write claim text and assessment requirement in English (en).' in prompt
        assert 'The supplied excerpts do not establish the requested fact.' in prompt


@pytest.mark.parametrize(('language', 'historical_sha256'), [
    ('en', '9392c120b7951a4cdfab729b4d12dcc4d0ac42f908342f6628de9c38b583b858'),
    ('uk', '396b8c5ae562d278928f0d38aea4d127d3e6d7088deb7d6444e8ac2ea252b4f5'),
])
def test_assessed_summary_explicitly_supersedes_failed_05a_protocol(language, historical_sha256):
    # First dd044 proves method omissions under this old prefix. Historical
    # hashes and raw failures remain preserved, not reclassified as new quality.
    summary = research_prompt(language, 'summary')
    assert sha256(summary.encode('utf-8')).hexdigest() != historical_sha256
    assert 'actual steps, their order' in summary
    assert 'interval alone does not answer how' in summary
    assert 'only if is not if' in summary and 'condition and exception' in summary
    assert research_prompt(language, 'answer') == research_prompt(language)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_answer_protocol_preserves_requested_relation_and_supported_negative(language):
    answer = research_prompt(language, 'answer')
    assert 'inventory does not establish permission' in answer
    assert 'absence explanation is' in answer and 'not an answer to a missing value' in answer
    assert 'negative of the relation actually asked about' in answer
    assert 'permissions and prohibitions unambiguously' in answer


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
    prefix = research_prompt(language, mode)
    messages = research.calls[0]['messages']
    assert messages[0] == dict(role='system', content=prefix)
    assert messages[1]['role'] == 'user'
    content = messages[1]['content']
    actual_input = json.loads(content)
    assert research.calls[0]['response_format']['schema'] == research_schema(selected)
    assert actual_input['mode'] == mode and actual_input['language'] == language
    assert actual_input['sources'] == [dict(id='E1',
        labels=dict(title='Original edition', edition='First'),
        spans=[dict(id='E1.1', text=research.raw)])]
    assert 'PRIVATE NOTE' not in content and 'OTHER WORKSPACE' not in content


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
    research.document = response(claims=[dict(text='No temperature was recorded.')],
        assessment=[dict(requirement='Whether temperature was recorded', span_ids=['E1.1'],
                         source_id='E1', sufficient=True)])
    draft = generate(research, selected=selected)
    assert draft.status == 'answer' and draft.reason == ''
    assert draft.claims[0].text == 'No temperature was recorded.'
    saved = save_research(research.app, draft)
    reopened = LibraryApp(research.app.root)
    row = next(item for item in reopened.evidence(research.workspace, research.topic)
               if item.evidence_id == saved)
    assert row.note == render_research(draft)
    assert '1. No temperature was recorded. [E1]' in row.note


def test_missing_relation_assessment_cannot_publish_an_answer_or_trigger_retry(research):
    research.document = response(assessment=[dict(requirement='An unknown measured value',
        span_ids=['E1.1'], source_id='E1', sufficient=False)])
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


@pytest.mark.parametrize('bad_basis', [
    [], ['E1.99'], ['E1.1', 'E1.1'], [True], ['Е1.1'], 'E1.1',
])
def test_assessment_basis_requires_distinct_authentic_span_ids(research, bad_basis):
    research.document['assessment']['checks'][0]['evidence'][0]['span_ids'] = bad_basis
    with pytest.raises(ValueError, match='distinct exact spans'):
        generate(research)
    assert len(research.calls) == 1


def test_assessed_component_cannot_be_dropped_from_a_summary(research):
    research.document['assessment']['checks'].append(dict(requirement='Whether a temperature was recorded',
        evidence=[dict(span_ids=['E1.1'], source_id='E1')], sufficient=True))
    selected = replace(research.selected, mode='summary')
    with pytest.raises(ValueError, match='omitted an assessed requested part'):
        generate(research, selected=selected)
    assert len(research.calls) == 1


@pytest.mark.parametrize('covers', [[], [0], [2], [True], [1, 1], ['1']])
def test_claim_coverage_rejects_missing_out_of_range_duplicate_or_coerced_parts(research, covers):
    research.document['claims'][0]['covers'] = covers
    with pytest.raises(ValueError, match='assessed-part references'):
        generate(research)


def test_supported_part_does_not_authorize_an_abstention(research):
    research.document = response(status='abstain', claims=[],
        reason='The supplied excerpts do not establish the requested fact.',
        assessment=[dict(requirement='Requested duration', source_id='E1',
            span_ids=['E1.1'], sufficient=True)])
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)


def test_supported_and_missing_parts_can_abstain_without_rewriting_claims(research):
    research.document = response(status='abstain', claims=[],
        reason='The supplied excerpts do not establish the requested fact.',
        assessment=[dict(requirement='Observation duration', source_id='E1',
            span_ids=['E1.1'], sufficient=True),
            dict(requirement='Measured temperature value', source_id='E1',
            span_ids=['E1.1'], sufficient=False)])
    draft = generate(research)
    assert draft.status == 'abstain' and draft.claims == ()
    assert len(research.calls) == 1
    # The parser separately rejects a transport that labels a missing part true.
    assessment = research.document['assessment']
    assessment['checks'][assessment['missing_index'] - 1]['sufficient'] = True
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)
    assert len(research.calls) == 2  # Two explicit operations; no automatic retry.


@pytest.mark.parametrize('bad_pointer', [None, 0, -1, 3, 9, True, 2.0, '2', {}, [], 1])
def test_abstention_rejects_noncanonical_or_wrong_missing_index(research, bad_pointer):
    research.document = response(status='abstain', claims=[],
        reason='The supplied excerpts do not establish the requested fact.',
        assessment=[dict(requirement='Observation duration', source_id='E1',
            span_ids=['E1.1'], sufficient=True),
            dict(requirement='Measured temperature value', source_id='E1',
            span_ids=['E1.1'], sufficient=False)])
    research.document['assessment']['missing_index'] = bad_pointer
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 1


def test_abstention_can_point_to_either_distinct_insufficient_check(research):
    research.document = response(status='abstain', claims=[],
        reason='The supplied excerpts do not establish the requested fact.',
        assessment=[dict(requirement='Measured temperature', source_id='E1',
            span_ids=['E1.1'], sufficient=False),
            dict(requirement='Measured humidity', source_id='E1',
            span_ids=['E1.1'], sufficient=False)])
    for index in (1, 2):
        research.document['assessment']['missing_index'] = index
        draft = generate(research)
        assert draft.status == 'abstain' and draft.claims == ()
    assert len(research.calls) == 2  # Separate explicit operations.


def test_answer_rejects_missing_pointer_even_with_supported_checks(research):
    research.document['assessment']['missing_index'] = 1
    with pytest.raises(ValueError, match='sufficiency assessment'):
        generate(research)


def test_legacy_missing_object_is_not_accepted_under_wire6(research):
    assessment = research.document['assessment']
    assessment.pop('missing_index')
    assessment['missing'] = dict(assessment['checks'][0], sufficient=False)
    with pytest.raises(ValueError, match='bounded factual evidence checklist'):
        generate(research)


@pytest.mark.parametrize(('count', 'missing_count'), [(8, 0), (8, 1), (8, 8), (9, 0), (9, 1), (9, 9)])
def test_schema_and_parser_keep_same_eight_item_bound_for_every_status(research, count, missing_count):
    status = 'abstain' if missing_count else 'answer'
    claims = [] if missing_count else [dict(text='The observation lasted 37 minutes.',
        covers=list(range(1, count + 1)))]
    research.document = response(status=status, claims=claims,
        reason='The supplied excerpts do not establish the requested fact.' if missing_count else '',
        assessment=[dict(requirement=f'Requested component {number}', source_id='E1',
            span_ids=['E1.1'], sufficient=number >= missing_count) for number in range(count)])
    assessment = research.document['assessment']
    assert len(assessment['checks']) == count
    branch = research_schema(research.selected)['anyOf'][bool(missing_count)]
    part_schema = branch['properties']['assessment']['properties']['checks']
    assert (len(assessment['checks']) <= part_schema['maxItems']) is (count == 8)
    if count == 8:
        assert generate(research).status == status
    else:
        with pytest.raises(ValueError, match='bounded factual evidence checklist'):
            generate(research)
    assert len(research.calls) == 1


def test_assessment_structure_does_not_claim_to_prove_semantic_entailment(research):
    # A deliberately wrong-relation synthetic answer can still have exact
    # literal support. This protocol test is not a quality PASS: the independent
    # actual reviewer must reject an answer to a different requested relation.
    research.document = response(claims=[dict(text='No temperature was recorded.')],
        assessment=[dict(requirement='Whether temperature was recorded', span_ids=['E1.1'],
                         source_id='E1', sufficient=True)])
    draft = generate(research)
    assert draft.status == 'answer' and draft.claims[0].text == 'No temperature was recorded.'


def test_legacy_wire_body_cannot_bypass_assessment_but_saved_draft_keeps_legacy_shape(research):
    legacy = dict(schema='carr-research-draft/1', status='answer', reason='',
        claims=[dict(text='The observation lasted 37 minutes.', evidence=['E1'])])
    research.document = legacy
    with pytest.raises(ValueError, match='exact research schema'):
        generate(research)
    research.document = dict(schema='carr-research-draft/3', status='answer', reason='',
        assessment=[dict(requirement='Observation duration', source_id='E1',
            span_ids=['E1.1'], sufficient=True)],
        claims=[dict(text='The observation lasted 37 minutes.', evidence=['E1'], covers=[1])])
    with pytest.raises(ValueError, match='exact research schema'):
        generate(research)
    previous_wire = response()
    previous_wire['schema'] = 'carr-research-draft/4'
    previous_wire['assessment']['parts'] = previous_wire['assessment'].pop('checks')
    previous_wire['claims'][0]['evidence'] = ['E1']
    research.document = previous_wire
    with pytest.raises(ValueError, match='exact research schema'):
        generate(research)
    research.document = response()
    draft = generate(research)
    saved = save_research(research.app, draft)
    note = research.app.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert note == render_research(draft) and 'assessment' not in note and 'covers' not in note


def test_unknown_prompt_mode_is_rejected_before_a_provider_request(research):
    with pytest.raises(ValueError, match='answer or summary'):
        research_request(replace(research.selected, mode='unknown'))
    assert research.calls == []


@pytest.mark.parametrize('bad', [
    response(claims=[dict(text='Unsupported', evidence=['E999'])]),
    response(claims=[dict(text='Unsupported', evidence=[])]),
    response(claims=[dict(text='Unsupported', evidence=['E1', 'E1'])]),
    response(claims=[dict(text='On page 999 this is established.')]),
    response(claims=[dict(text='На сторінці 999 наведено відповідь.')]),
    response(claims=[dict(text='Claim', quote='Invented original')]),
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


def two_source_input(state):
    raw = 'The second synthetic observation lasted 14 minutes in the revised edition.'
    state.app.add_text(state.workspace, 'Revised observation', raw, edition='Revised')
    hit, = state.app.search(state.workspace, raw)
    second_evidence = state.app.save_hit(state.workspace, state.topic, hit.ref, hit.revision)
    selected = prepare_research(state.app, state.workspace, state.topic, 'Compare the two durations.')
    first = next(s for s in selected.sources if s.anchor.quote == state.raw)
    second = next(s for s in selected.sources if s.anchor.quote == raw)
    return selected, first, second, second_evidence


def two_source_draft(state):
    selected, first, second, second_evidence = two_source_input(state)
    state.document = response(claims=[
        dict(text='The first observation lasted 37 minutes.'),
        dict(text='The revised observation lasted 14 minutes.')],
        assessment=[dict(requirement='First edition duration', source_id=first.key,
            span_ids=[first.key + '.1'], sufficient=True),
            dict(requirement='Revised edition duration', source_id=second.key, span_ids=[second.key + '.1'], sufficient=True)])
    return generate(state, selected=selected), second, second_evidence


def joint_source_response(first, second):
    return response(claims=[dict(
        text='The first observation lasted 37 minutes and the revised observation 14 minutes.',
        covers=[1])],
        assessment=[dict(requirement='How do the two observation durations compare?',
            evidence=[dict(source_id=source.key, span_ids=[source.key + '.1'])
                      for source in (first, second)], sufficient=True)])


def test_claim_source_union_is_exact_unique_and_in_selected_source_order(research):
    selected, _, _, _ = two_source_input(research)
    first = selected.sources[0]
    research.document = response(claims=[dict(
        text='The two synthetic observations are compared.', covers=[2, 1])],
        assessment=[
            dict(requirement='First requested relation', sufficient=True,
                evidence=[dict(source_id=first.key, span_ids=[first.key + '.1'])]),
            dict(requirement='Joint requested relation', sufficient=True,
                evidence=[dict(source_id=source.key, span_ids=[source.key + '.1'])
                          for source in reversed(selected.sources)])])
    draft = generate(research, selected=selected)
    expected = tuple(source.key for source in selected.sources)
    assert draft.claims[0].evidence == expected
    # Overlapping covered checks contribute each source once. A separate
    # single-check claim cannot gain an unrelated selected original.
    research.document['claims'] = [dict(text='The first relation.', covers=[1]),
                                   dict(text='The joint relation.', covers=[2])]
    other = generate(research, selected=selected)
    assert other.claims[0].evidence == (first.key,)
    assert other.claims[1].evidence == expected
    assert len(research.calls) == 2  # Two explicit operations; no automatic retry.


def test_one_requested_relation_can_bind_two_originals_without_splitting_its_assessment(research):
    from carr_library.library_backup import create_backup, restore_backup
    from carr_library.research.span_snapshot import decode_evidence_snapshot
    selected, first, second, second_evidence = two_source_input(research)
    research.document = joint_source_response(first, second)
    draft = generate(research, selected=selected)
    assert len(research.document['assessment']['checks']) == 1
    assert draft.claims[0].evidence == tuple(source.key for source in selected.sources)
    saved = save_research(research.app, draft)
    with research.app.read(research.workspace) as db:
        payload, checksum = db.execute('SELECT payload,checksum FROM research_evidence '
            'WHERE workspace=? AND topic=? AND id=?',
            (research.workspace, research.topic, saved)).fetchone()
        _, references = decode_evidence_snapshot(payload, checksum)
        assert {ref.evidence for ref in references} == {research.evidence, second_evidence}
    root = research.app.root.parent
    manifest = create_backup(research.app, root / 'joint-source-backup')
    restore_backup(root / 'joint-source-backup', root / 'joint-source-restored', manifest)
    restored = LibraryApp(root / 'joint-source-restored')
    note = restored.get_notebook_hit(research.workspace, research.topic, saved).evidence.note
    assert note == render_research(draft)
    assert json.dumps(first.anchor.quote) in note and json.dumps(second.anchor.quote) in note
    restored.assets.resolve(second.anchor.identity.asset_sha256).write_bytes(b'Damaged joint premise')
    with pytest.raises(ValueError):
        restored.get_notebook_hit(research.workspace, research.topic, saved)
    assert len(research.calls) == 1


@pytest.mark.parametrize('fault', ['missing_citation', 'borrowed_span', 'duplicate_source', 'empty_sources', 'unknown_source'])
def test_joint_relation_rejects_lost_or_misbound_premises_before_saving(research, fault):
    selected, first, second, _ = two_source_input(research)
    research.document = joint_source_response(first, second)
    item = research.document['assessment']['checks'][0]
    if fault == 'missing_citation':
        research.document['claims'][0]['evidence'] = [first.key]
        error = 'may only contain generated prose and assessed-part references'
    elif fault == 'borrowed_span':
        item['evidence'][0]['span_ids'] = [second.key + '.1']
        error = 'distinct exact spans'
    elif fault == 'duplicate_source':
        item['evidence'].append(dict(item['evidence'][0]))
        error = 'distinct authentic source references'
    elif fault == 'unknown_source':
        item['evidence'][0]['source_id'] = 'E999'
        error = 'distinct authentic source references'
    else:
        item['evidence'] = []
        error = 'distinct authentic source references'
    with pytest.raises(ValueError, match=error):
        generate(research, selected=selected)
    assert len(research.calls) == 1
    assert len(research.app.evidence(research.workspace, research.topic)) == 2


@pytest.mark.parametrize('fault', ['borrowed_basis', 'borrowed_citation'])
def test_assessment_and_claim_cannot_borrow_a_different_editions_evidence(research, fault):
    draft, second, _ = two_source_draft(research)
    first = research.document['assessment']['checks'][0]
    if fault == 'borrowed_basis':
        first['evidence'][0]['span_ids'] = [second.key + '.1']
        error = 'distinct exact spans'
    else:
        research.document['claims'][0]['evidence'] = [second.key]
        error = 'may only contain generated prose and assessed-part references'
    with pytest.raises(ValueError, match=error):
        generate(research, selected=draft.input)
    assert len(research.calls) == 2  # Two explicit synthetic operations, no retry.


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

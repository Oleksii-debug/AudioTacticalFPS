"""Real saved-source authority and gateway ledger; responses are synthetic.

These tests establish structural/source admission, never model factual quality.
No model is installed, launched, contacted or downloaded by this test module.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import shutil
from types import SimpleNamespace
import unicodedata
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import resolve
from carr_library.providers import (
    BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderGateway, ProviderProfile,
)
from carr_library.research.grounded_answers import (
    EvidenceSelection, MAX_INSTRUCTION_CHARS, MAX_SELECTIONS, SCHEMA,
    generate_grounded_answer, prepare_grounded_request,
)
from carr_library.research.topic_tree import TopicTree


FIRST = 'The reed bed was planted in 2011. Samples were collected every Tuesday.'
SECOND = 'The second edition gives 2012. Its Slovak label is cita\u0301cia, not a calendar date.'
PRIVATE_NOTE = 'PRIVATE-NOTE-NEVER-SEND: an unpublished interpretation.'
UNSELECTED = 'UNSELECTED-SOURCE-NEVER-SEND: hidden laboratory expenses.'


@pytest.fixture(scope='module')
def seed(tmp_path_factory):
    root = tmp_path_factory.mktemp('grounded-source-seed') / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Source-grounded research')
    topic = app.create_topic(workspace, 'Selected evidence')
    foreign = app.create_workspace('Unrelated private workspace')
    selections = []
    for edition, raw in (('First', FIRST), ('Second', SECOND), ('Private', UNSELECTED)):
        imported = app.add_text(workspace, 'Wetland records', raw,
            authors=('Synthetic Source Author',), work_id='wetland', edition_id=edition,
            edition=edition)
        assert imported['state'] == 'complete'
        hit, = app.search(workspace, raw, edition_id=edition)
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, PRIVATE_NOTE)
        row = next(row for row in app.evidence(workspace, topic) if row.evidence_id == evidence)
        assert row.anchor.quote == raw
        selections.append(EvidenceSelection(topic, evidence, row.checksum))
    return SimpleNamespace(root=root, workspace=workspace, topic=topic, foreign=foreign,
                           selections=tuple(selections))


@pytest.fixture
def library(seed, tmp_path):
    root = tmp_path / 'library'
    shutil.copytree(seed.root, root)
    app = LibraryApp(root)
    profile = ProviderProfile('local-fixture', 'Synthetic local research endpoint',
        'openai-compatible', 'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    calls = []
    response = {'document': {
        'schema': SCHEMA, 'status': 'draft', 'claims': [{
            'text': 'The first edition dates the planting to 2011.',
            'supports': [{'source_id': 'S1', 'quote': 'The reed bed was planted in 2011.'}],
        }],
    }}

    class Transport:
        def post(self, selected, route, body, headers, **options):
            calls.append((selected, route, json.loads(body), dict(headers)))
            if response.get('during'):
                response['during']()
            if 'bytes' in response:
                return response['bytes']
            content = response.get('content', json.dumps(response['document'], ensure_ascii=False))
            envelope = {'model': profile.model, 'choices': [{
                'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': content},
            }]}
            envelope.update(response.get('envelope', {}))
            return json.dumps(envelope, ensure_ascii=False).encode('utf-8')

    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    value = SimpleNamespace(app=app, workspace=seed.workspace, topic=seed.topic, foreign=seed.foreign,
        selections=seed.selections[:2], unselected=seed.selections[2], profile=profile,
        store=store, gateway=gateway, calls=calls, response=response)
    value.prepared = prepare_grounded_request(app, value.workspace, value.selections,
                                              'When was the reed bed planted in the first edition?')
    return value


def run(value, prepared=None, **options):
    prepared = prepared or value.prepared
    approval = JobApproval(uuid4().hex, value.profile.fingerprint,
        (prepared.request.fingerprint(value.profile),), allow_loopback=True)
    parameters = dict(profile_store=value.store, approval=approval, operation_id=uuid4().hex)
    parameters.update(options)
    return generate_grounded_answer(value.app, prepared, value.gateway, value.profile, **parameters)


def test_answer_uses_one_exact_local_call_and_server_owned_source_identity(library):
    value = library
    result = run(value)
    assert result.status == 'draft' and result.reason is None
    assert result.factual_support == 'NOT_ASSESSED'
    claim, = result.claims
    support, = claim.supports
    source = value.prepared.sources[0]
    assert support.source_id == source.source_id == 'S1'
    assert support.anchor.identity == source.anchor.identity
    assert support.anchor.locator == source.anchor.locator
    assert support.anchor.raw_sha256 == source.anchor.raw_sha256
    assert support.quote_sha256 == sha256(support.anchor.quote.encode('utf-8')).hexdigest()
    assert source.quote_sha256 == sha256(FIRST.encode('utf-8')).hexdigest()
    assert support.anchor.start == source.anchor.start
    assert support.anchor.end == source.anchor.start + len(support.anchor.quote)
    assert resolve(support.anchor, source.anchor.identity, source.anchor.locator, FIRST) == FIRST
    assert 'edition First' in support.citation and 'Segment 1 (unpaginated)' in support.citation
    assert result.snapshot_sha256 == value.prepared.snapshot_sha256
    assert len(value.calls) == 1
    _, route, body, headers = value.calls[0]
    assert route == '/chat/completions' and body['response_format'] == {'type': 'json_object'}
    assert body['model'] == value.profile.model and body['stream'] is False
    prompt = body['messages'][0]['content']
    assert prompt == value.prepared.request.text and FIRST in prompt and SECOND in prompt
    assert PRIVATE_NOTE not in prompt and UNSELECTED not in prompt
    assert str(value.app.root) not in prompt and value.foreign not in prompt
    assert 'Authorization' not in headers
    rendered = result.render_text()
    assert 'Model reasoning:' in rendered and 'Verified source quote [S1]:' in rendered
    assert 'not automatically verified' in rendered
    assert PRIVATE_NOTE not in rendered
    # Generation does not save model reasoning or replace the source records.
    assert len(value.app.evidence(value.workspace, value.topic)) == 3


def test_summary_retains_two_exact_editions_and_unmodified_unicode(library):
    value = library
    prepared = prepare_grounded_request(value.app, value.workspace, value.selections,
        'Підсумуй відмінності між двома виданнями.', mode='summary', language='uk')
    value.response['document']['claims'] = [{
        'text': 'Видання містять різні роки.',
        'supports': [{'source_id': 'S1', 'quote': 'The reed bed was planted in 2011.'},
                     {'source_id': 'S2', 'quote': SECOND}],
    }]
    result = run(value, prepared)
    assert result.mode == 'summary' and result.language == 'uk'
    assert {s.anchor.identity.edition_id for s in result.claims[0].supports} == {'First', 'Second'}
    assert result.claims[0].supports[1].anchor.quote == SECOND
    assert 'cita\u0301cia' in result.render_text()
    assert 'Міркування моделі:' in result.render_text()
    assert 'Перевірена цитата з джерела' in result.render_text()


def test_missing_fact_is_explicit_model_abstention_with_no_fabricated_answer(library):
    value = library
    value.response['document'] = {'schema': SCHEMA, 'status': 'abstain', 'claims': []}
    prepared = prepare_grounded_request(value.app, value.workspace, value.selections,
        'Who paid for the reed bed planting?')
    result = run(value, prepared)
    assert result.status == 'abstained' and result.reason == 'insufficient_evidence'
    assert result.claims == () and len(value.calls) == 1
    assert 'sufficient evidence' in result.render_text()


@pytest.mark.parametrize('empty', [True, False])
def test_empty_selection_or_unconfigured_model_never_calls_gateway(library, empty):
    value = library
    prepared = prepare_grounded_request(value.app, value.workspace,
        () if empty else value.selections, 'Summarize selected source passages.', mode='summary')
    result = generate_grounded_answer(value.app, prepared, None, None,
        profile_store=None, approval=None, operation_id=None)
    assert (result.status, result.reason) == (
        ('abstained', 'no_selected_evidence') if empty else ('unavailable', 'local_model_unavailable'))
    assert not result.claims and not value.calls
    assert (prepared.request is None) is empty


def test_private_notes_do_not_change_approval_payload_or_enter_model_context(library):
    value = library
    with value.app.write(value.workspace) as db:
        db.execute('UPDATE research_evidence SET note=? WHERE workspace=?',
                   ('CHANGED-PRIVATE-NOTE', value.workspace))
    fresh = prepare_grounded_request(value.app, value.workspace, value.selections,
                                     value.prepared.instruction)
    assert fresh == value.prepared
    result = run(value)
    assert result.status == 'draft' and len(value.calls) == 1
    assert 'CHANGED-PRIVATE-NOTE' not in value.calls[0][2]['messages'][0]['content']


@pytest.mark.parametrize('change', ['workspace', 'topic', 'checksum', 'unselected_source'])
def test_wrong_or_changed_scope_never_transmits(library, change):
    value = library
    workspace, selections = value.workspace, value.selections
    if change == 'workspace':
        workspace = value.foreign
    elif change == 'topic':
        selections = (replace(selections[0], topic_id='not-selected-topic'),)
    elif change == 'checksum':
        selections = (replace(selections[0], checksum='a' * 64),)
    else:
        forged = replace(value.prepared, sources=(replace(value.prepared.sources[0],
            evidence_id=value.unselected.evidence_id),))
        with pytest.raises(ValueError, match='snapshot or request changed'):
            run(value, forged)
        assert not value.calls
        return
    with pytest.raises(ValueError):
        prepare_grounded_request(value.app, workspace, selections, 'Answer from these sources.')
    assert not value.calls


@pytest.mark.parametrize('when', ['before', 'during'])
@pytest.mark.parametrize('change', ['original', 'archived_topic', 'archived_workspace'])
def test_source_freshness_changes_discard_entire_response(library, when, change):
    value = library

    def mutate():
        if change == 'original':
            path = value.app.assets.resolve(value.prepared.sources[0].anchor.identity.asset_sha256)
            path.write_bytes(path.read_bytes() + b' Changed retained original.')
        elif change == 'archived_workspace':
            value.app.archive_workspace(value.workspace)
        else:
            with value.app.write(value.workspace) as db:
                if change == 'archived_topic':
                    TopicTree(db, value.workspace).archive(value.topic)

    if when == 'before':
        mutate()
    else:
        value.response['during'] = mutate
    with pytest.raises((ValueError, RuntimeError)):
        run(value)
    assert len(value.calls) == int(when == 'during')


@pytest.mark.parametrize('change', [
    'bogus_id', 'altered_quote', 'joined_quotes', 'normalized_unicode', 'no_support',
    'extra_page', 'extra_claim', 'extra_root', 'no_claim', 'abstain_with_claim',
    'duplicate_support', 'oversized_claim', 'blank_quote', 'ambiguous_quote', 'wrong_schema',
])
def test_invalid_or_unselected_support_fails_closed_without_retry(library, change):
    value = library
    document = deepcopy(value.response['document'])
    claim = document['claims'][0]
    support = claim['supports'][0]
    if change == 'bogus_id':
        support['source_id'] = 'S3'
    elif change == 'altered_quote':
        support['quote'] = 'The reed bed was planted in 2020.'
    elif change == 'joined_quotes':
        support['quote'] = FIRST + SECOND
    elif change == 'normalized_unicode':
        support.update(source_id='S2', quote=unicodedata.normalize('NFC', SECOND))
    elif change == 'no_support':
        claim['supports'] = []
    elif change == 'extra_page':
        support['page'] = '99'
    elif change == 'extra_claim':
        claim['citation'] = 'Invented author, p. 99'
    elif change == 'extra_root':
        document['workspace'] = value.foreign
    elif change == 'no_claim':
        document['claims'] = []
    elif change == 'abstain_with_claim':
        document['status'] = 'abstain'
    elif change == 'duplicate_support':
        claim['supports'].append(deepcopy(support))
    elif change == 'oversized_claim':
        claim['text'] = 'x' * 2049
    elif change == 'blank_quote':
        support['quote'] = ' '
    elif change == 'ambiguous_quote':
        support['quote'] = 'e'
    else:
        document['schema'] = 'other-schema'
    value.response['document'] = document
    with pytest.raises(ValueError):
        run(value)
    assert len(value.calls) == 1


@pytest.mark.parametrize('content', [
    '{"schema":"carr-grounded-answer/1","status":"abstain","claims":[],"claims":[]}',
    '{"schema":"carr-grounded-answer/1","status":"abstain","claims":NaN}',
    '{"schema":"carr-grounded-answer/1","status":"abstain","claims":1e999}',
    '```json\n{"schema":"carr-grounded-answer/1","status":"abstain","claims":[]}\n```',
    '{"schema":"carr-grounded-answer/1","status":"abstain","claims":"\\ud800"}',
    '[' * 1200 + ']' * 1200,
    'x' * 65537,
    'ї' * 32769,
], ids=('duplicate-key', 'nonfinite', 'overflow-number', 'markdown-wrapper',
        'invalid-unicode', 'excessive-nesting', 'oversized-ascii', 'oversized-utf8'))
def test_malformed_bounded_json_is_not_retried(library, content):
    value = library
    value.response['content'] = content
    with pytest.raises(ValueError):
        run(value)
    assert len(value.calls) == 1


@pytest.mark.parametrize('envelope', [
    {'model': 'different-model'},
    {'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}]},
    {'choices': [{'message': {'content': '{}', 'tool_calls': [{'id': 'unexpected-tool'}]}}]},
    {'choices': [{'message': {'content': '{}', 'refusal': 'Refused'}}]},
    {'choices': []},
])
def test_incomplete_or_nontext_envelope_never_publishes(library, envelope):
    library.response['envelope'] = envelope
    with pytest.raises(ValueError):
        run(library)
    assert len(library.calls) == 1


@pytest.mark.parametrize('when', ['before', 'during', 'after_parse'])
def test_cancellation_discards_result_and_never_issues_another_call(library, monkeypatch, when):
    value = library
    state = {'cancelled': when == 'before'}
    if when == 'during':
        value.response['during'] = lambda: state.update(cancelled=True)
    if when == 'after_parse':
        from carr_library.research import grounded_answers as service
        original = service._parse_answer
        def parse(*args):
            result = original(*args)
            state['cancelled'] = True
            return result
        monkeypatch.setattr(service, '_parse_answer', parse)
    with pytest.raises(InterruptedError, match='no answer was published'):
        run(value, cancelled=lambda: state['cancelled'])
    assert len(value.calls) == int(when != 'before')


def test_one_exact_approval_cannot_be_replayed_or_expand_its_request(library):
    value = library
    approval = JobApproval(uuid4().hex, value.profile.fingerprint,
        (value.prepared.request.fingerprint(value.profile),), allow_loopback=True)
    operation = uuid4().hex
    assert run(value, approval=approval, operation_id=operation).status == 'draft'
    with pytest.raises(ProviderError):
        run(value, approval=approval, operation_id=operation)
    assert len(value.calls) == 1
    changed = prepare_grounded_request(value.app, value.workspace, value.selections,
                                       'Summarize both editions.', mode='summary')
    with pytest.raises(PermissionError, match='exactly this one'):
        run(value, changed, approval=approval)
    assert len(value.calls) == 1


@pytest.mark.parametrize('when', ['before', 'during'])
@pytest.mark.parametrize('change', ['removed', 'model'])
def test_selected_saved_profile_is_current_before_and_after_call(library, when, change):
    value = library
    def mutate():
        if change == 'removed':
            value.store.remove(value.profile.id)
        else:
            value.store.save(replace(value.profile, model='changed-model'))
    if when == 'before':
        mutate()
    else:
        value.response['during'] = mutate
    with pytest.raises(PermissionError, match='profile changed or was removed'):
        run(value)
    assert len(value.calls) == int(when == 'during')


def test_other_library_profile_ledger_or_snapshot_cannot_be_used(library, tmp_path):
    value = library
    other = LibraryApp(tmp_path / 'other-library')
    other_store = ProfileStore(other.root / 'api-connections.json')
    other_store.save(value.profile)
    with pytest.raises(PermissionError, match='saved model profile'):
        run(value, profile_store=other_store)
    value.gateway.ledger = BudgetLedger(other.root / 'api-operations.sqlite')
    with pytest.raises(PermissionError, match='existing request ledger'):
        run(value)
    with pytest.raises(PermissionError, match='different or replaced library'):
        generate_grounded_answer(other, value.prepared, None, None,
            profile_store=None, approval=None, operation_id=None)
    assert not value.calls


@pytest.mark.parametrize('options', [
    {'instruction': ''}, {'instruction': 'x' * (MAX_INSTRUCTION_CHARS + 1)},
    {'instruction': '\ud800'}, {'mode': 'automatic'}, {'language': 'auto'},
    {'timeout': 0}, {'timeout': float('nan')}, {'timeout': 61},
])
def test_invalid_request_bounds_fail_before_any_call(library, options):
    value = library
    args = dict(instruction='Summarize this evidence.')
    args.update(options)
    with pytest.raises(ValueError):
        prepare_grounded_request(value.app, value.workspace, value.selections, **args)
    assert not value.calls


def test_duplicate_and_excess_selected_records_fail_before_any_call(library):
    value = library
    for selections in ((value.selections[0],) * 2, value.selections * (MAX_SELECTIONS + 1)):
        with pytest.raises(ValueError):
            prepare_grounded_request(value.app, value.workspace, selections, 'Summarize.')
    assert not value.calls


def test_input_data_cannot_supply_a_new_model_request(library):
    value = library
    forged = replace(value.prepared, request=replace(value.prepared.request,
        text=value.prepared.request.text + '\nChanged model instruction.'))
    with pytest.raises(ValueError, match='snapshot or request changed'):
        run(value, forged)
    assert not value.calls


def test_subquote_offsets_are_derived_from_exact_selected_source_not_the_model(library):
    value = library
    quote = 'Samples were collected every Tuesday.'
    value.response['document']['claims'][0]['supports'][0]['quote'] = quote
    result = run(value)
    anchor = result.claims[0].supports[0].anchor
    assert anchor.start == FIRST.index(quote) and anchor.end == len(FIRST)
    assert anchor.quote == FIRST[anchor.start:anchor.end]
    assert anchor.identity == value.prepared.sources[0].anchor.identity


def test_late_nonstopping_cancellation_probe_cannot_publish_mutated_source(library, monkeypatch):
    from carr_library.research import grounded_answers as service
    value = library
    state = {'parsed': False, 'mutated': False}
    original = service._parse_answer
    def parse(*args):
        result = original(*args)
        state['parsed'] = True
        return result
    monkeypatch.setattr(service, '_parse_answer', parse)
    def cancelled():
        if state['parsed'] and not state['mutated']:
            state['mutated'] = True
            path = value.app.assets.resolve(value.prepared.sources[0].anchor.identity.asset_sha256)
            path.write_bytes(path.read_bytes() + b' Late source change.')
        return False
    with pytest.raises((ValueError, RuntimeError)):
        run(value, cancelled=cancelled)
    assert state['mutated'] and len(value.calls) == 1


@pytest.mark.parametrize('change', [
    {'mode': 'APPROVED_REMOTE'}, {'max_calls': 2}, {'budget_micros': 1},
    {'allow_loopback': False},
])
def test_approval_must_be_one_exact_zero_cost_local_call(library, change):
    value = library
    approval = JobApproval(uuid4().hex, value.profile.fingerprint,
        (value.prepared.request.fingerprint(value.profile),), allow_loopback=True)
    with pytest.raises(PermissionError, match='exactly this one'):
        run(value, approval=replace(approval, **change))
    assert not value.calls


def test_remote_profile_never_receives_selected_source_text(library):
    value = library
    value.profile = ProviderProfile('remote-fixture', 'Remote fixture', 'openai-compatible',
        'https://example.invalid/v1', 'fixture-model', ('llm',))
    value.store.save(value.profile)
    with pytest.raises(PermissionError, match='loopback'):
        run(value)
    assert not value.calls


def test_deadline_after_inference_discards_result_without_retry(library, monkeypatch):
    from carr_library.research import grounded_answers as service
    value = library
    clock = {'now': 0.0}
    monkeypatch.setattr(service, 'monotonic', lambda: clock['now'])
    value.response['during'] = lambda: clock.update(now=601.0)
    with pytest.raises(TimeoutError, match='no answer was published'):
        run(value)
    assert len(value.calls) == 1


def test_replaced_ledger_after_inference_prevents_publication(library, monkeypatch):
    value = library
    original = value.gateway.perform
    def perform(*args, **kwargs):
        output = original(*args, **kwargs)
        path = value.gateway.ledger.path
        path.rename(path.with_suffix('.previous'))
        value.gateway.ledger = BudgetLedger(path)
        return output
    monkeypatch.setattr(value.gateway, 'perform', perform)
    with pytest.raises(PermissionError, match='ledger changed'):
        run(value)
    assert len(value.calls) == 1


def test_physical_backup_restore_requires_fresh_source_request_and_local_approval(library, tmp_path):
    """The restored path must supply actual bytes; the former root is unavailable."""
    from carr_library.library_backup import restore_backup

    value = library
    original_root = value.app.root
    before = value.app.evidence(value.workspace, value.topic)
    original_bytes = {source.anchor.identity.asset_sha256:
        value.app.assets.resolve(source.anchor.identity.asset_sha256).read_bytes()
        for source in value.prepared.sources}
    old_approval = JobApproval(uuid4().hex, value.profile.fingerprint,
        (value.prepared.request.fingerprint(value.profile),), allow_loopback=True)
    backup = tmp_path / 'Резервна копія'
    checksum = value.app.backup(backup)
    original_root.rename(tmp_path / 'Від’єднана бібліотека')
    assert not original_root.exists()
    restored_root = restore_backup(backup, tmp_path / 'Відновлена бібліотека-ї', checksum)
    restored = LibraryApp(restored_root)
    current = restored.evidence(value.workspace, value.topic)
    assert current == before
    for asset, expected in original_bytes.items():
        path = restored.assets.resolve(asset)
        assert path.is_relative_to(restored.assets_dir)
        assert path.read_bytes() == expected
        assert sha256(path.read_bytes()).hexdigest() == asset

    # Identical logical source IDs do not authorize reuse of a different physical
    # library's frozen request, even before any model/gateway is selected.
    with pytest.raises(PermissionError, match='different or replaced library'):
        generate_grounded_answer(restored, value.prepared, None, None,
            profile_store=None, approval=None, operation_id=None)
    assert not value.calls
    by_id = {(row.topic_id, row.evidence_id): row for row in current}
    selections = tuple(EvidenceSelection(row.topic_id, row.evidence_id, row.checksum)
        for selected in value.selections
        for row in (by_id[selected.topic_id, selected.evidence_id],))
    prepared = prepare_grounded_request(restored, value.workspace, selections,
                                         value.prepared.instruction)
    assert prepared.sources == value.prepared.sources
    assert prepared.snapshot_sha256 != value.prepared.snapshot_sha256
    assert prepared.request.fingerprint(value.profile) != value.prepared.request.fingerprint(value.profile)

    # Restore does not replace explicit choice/consent for this new request.
    profile = replace(value.profile, id='restored-local-fixture', name='Restored local fixture')
    store = ProfileStore(restored.root / 'api-connections.json')
    store.save(profile)
    ledger = BudgetLedger(restored.root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, transport=value.gateway.transport)
    assert gateway.ledger.path != value.gateway.ledger.path
    with pytest.raises(PermissionError, match='exactly this one'):
        generate_grounded_answer(restored, prepared, gateway, profile, profile_store=store,
            approval=old_approval, operation_id=uuid4().hex)
    assert not value.calls
    operation = uuid4().hex
    approval = JobApproval(operation, profile.fingerprint,
        (prepared.request.fingerprint(profile),), allow_loopback=True)
    result = generate_grounded_answer(restored, prepared, gateway, profile,
        profile_store=store, approval=approval, operation_id=operation)
    assert result.status == 'draft' and result.factual_support == 'NOT_ASSESSED'
    assert len(value.calls) == 1 and value.calls[0][0] == profile
    prompt = value.calls[0][2]['messages'][0]['content']
    assert prompt == prepared.request.text and PRIVATE_NOTE not in prompt and UNSELECTED not in prompt
    support, = result.claims[0].supports
    source = prepared.sources[0]
    assert support.anchor.identity == source.anchor.identity
    assert support.citation == source.citation == value.prepared.sources[0].citation
    raw = restored.assets.resolve(source.anchor.identity.asset_sha256).read_bytes().decode('utf-8')
    assert resolve(support.anchor, source.anchor.identity, source.anchor.locator, raw) == raw
    assert PRIVATE_NOTE not in result.render_text()
    record, = ledger.report(operation)
    assert record['state'] == 'complete' and record['estimate_micros'] == 0
    assert record['request_hash'] == prepared.request.fingerprint(profile)
    assert restored.evidence(value.workspace, value.topic) == before
    assert all(restored.assets.resolve(asset).read_bytes() == raw
               for asset, raw in original_bytes.items())
    assert not original_root.exists()

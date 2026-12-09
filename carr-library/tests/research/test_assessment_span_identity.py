"""One requested part cannot be counted twice by permuting authentic spans."""
from copy import deepcopy
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore,
                                    ProviderGateway, ProviderProfile)
from carr_library.research.local_answers import (
    SCHEMA, generate_research, prepare_research, render_research,
    research_request, research_spans, save_research,
)


@pytest.fixture
def long_original(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic span identity')
    topic = app.create_topic(workspace, 'Original evidence')
    raw = ('A self-authored sentence for the source-identity contract. ' * 8).rstrip()
    app.add_text(workspace, 'Original synthetic edition', raw)
    hit, = app.search(workspace, raw)
    app.save_hit(workspace, topic, hit.ref, hit.revision)
    selected = prepare_research(app, workspace, topic, 'What is retained?')
    source, = selected.sources
    spans = [span.key for span in research_spans(selected)]
    assert len(spans) == 2
    assert source.anchor.quote == raw
    profile = ProviderProfile('span-fixture', 'Synthetic local response',
        'openai-compatible', 'http://127.0.0.1:8080/v1', 'fixture-model',
        ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    part = dict(requirement='The one requested relation',
                evidence=[dict(source_id=source.key, span_ids=spans)], sufficient=True)
    state = SimpleNamespace(app=app, workspace=workspace, topic=topic, raw=raw,
        selected=selected, source=source, spans=spans, profile=profile, store=store,
        calls=[], document=dict(schema=SCHEMA, status='answer', reason='',
            assessment=dict(parts=[deepcopy(part), deepcopy(part)], missing=None),
            claims=[dict(text='The original is retained.', evidence=[source.key],
                         covers=[1, 2])]))

    class Transport:
        def post(self, profile, route, body, headers, **options):
            state.calls.append(json.loads(body))
            return json.dumps(dict(model=profile.model, choices=[dict(index=0,
                finish_reason='stop', message=dict(role='assistant',
                content=json.dumps(state.document)))]), ensure_ascii=False).encode()

    state.gateway = ProviderGateway(
        BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    return state


def _generate(state):
    request = research_request(state.selected)
    approval = JobApproval(uuid4().hex, state.profile.fingerprint,
        (request.fingerprint(state.profile),), allow_loopback=True)
    return generate_research(state.app, state.selected, state.gateway,
        state.profile, approval=approval, operation_id=uuid4().hex,
        profile_store=state.store)


@pytest.mark.parametrize('order', ['unchanged', 'reversed'])
@pytest.mark.parametrize('status', ['answer', 'abstain'])
def test_duplicate_part_rejects_every_span_order_without_retry_or_save(
        long_original, order, status):
    state = long_original
    assessment = state.document['assessment']
    second = assessment['parts'][1]
    if order == 'reversed':
        second['evidence'][0]['span_ids'].reverse()
    state.document['status'] = status
    if status == 'abstain':
        assessment['missing'] = assessment['parts'].pop()
        assessment['missing']['sufficient'] = False
        state.document['claims'] = []
        state.document['reason'] = 'The supplied excerpts do not establish the requested fact.'
    before = state.app.evidence(state.workspace, state.topic)
    original_response = deepcopy(state.document)
    with pytest.raises(ValueError, match='may not be duplicated'):
        _generate(state)
    assert len(state.calls) == 1
    assert state.document == original_response
    assert state.app.evidence(state.workspace, state.topic) == before


@pytest.mark.parametrize('difference', ['requirement', 'basis'])
def test_distinct_parts_preserve_original_order_and_save_reopen(long_original, difference):
    state = long_original
    second = state.document['assessment']['parts'][1]
    if difference == 'requirement':
        second['requirement'] = 'The separately requested relation'
        second['evidence'][0]['span_ids'].reverse()
    else:
        second['evidence'][0]['span_ids'] = second['evidence'][0]['span_ids'][:-1]
    original_response = deepcopy(state.document)
    draft = _generate(state)
    saved = save_research(state.app, draft)
    reopened = LibraryApp(state.app.root)
    evidence = reopened.get_notebook_hit(state.workspace, state.topic, saved).evidence
    assert evidence.note == render_research(draft)
    assert evidence.anchor.quote == state.raw
    assert draft.input == state.selected
    assert state.document == original_response
    assert len(state.calls) == 1

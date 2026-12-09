"""Pinned historical wire4 parser controls; inert values, never model quality.

Only pure parser/span/text functions are extracted from the exact archived
service. No archived authorization, generator, save or transport code executes.
The old role/J/source-group rejection cases remain meaningful after wire5.
"""
import ast
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from carr_library.research import local_answers as current

SCHEMA = 'carr-research-draft/4'
FROZEN = Path(__file__).with_name('fixtures') / 'historical_wire4_local_answers_c3f5.py.txt'
FROZEN_SHA256 = '78f1e8322a3bcb6a7ff741126815bf368941afe0f3b701fd5da63f41c04c079b'


@pytest.fixture
def historical():
    raw = FROZEN.read_bytes()
    assert sha256(raw).hexdigest() == FROZEN_SHA256
    constants = {'SCHEMA', 'MAX_OUTPUT_BYTES', 'MAX_SOURCES', 'MAX_CLAIMS', 'MAX_ASSESSMENT_PART',
                 'MAX_SOURCE_SPAN_CHARS', 'MAX_SOURCE_SPANS', 'MAX_PART_SPANS'}
    functions = {'_text', '_abstention', 'research_spans', '_parse'}
    nodes, observed = [], set()
    for node in ast.parse(raw.decode('utf-8')).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in constants):
            nodes.append(node)
            observed.add(node.targets[0].id)
        elif isinstance(node, ast.FunctionDef) and node.name in functions:
            nodes.append(node)
            observed.add(node.name)
    assert observed == constants | functions
    namespace = {name: getattr(current, name) for name in (
        'ResearchInput', 'ResearchSource', 'ResearchSpan', 'ResearchClaim',
        '_object', '_constant', '_finite_float', '_check_unicode_scalars')}
    namespace.update(json=json, re=re)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(FROZEN), 'exec'), namespace)
    result = SimpleNamespace(**namespace)
    source = current.ResearchSource('E1', 'inert-evidence', 'a' * 64,
                                   SimpleNamespace(quote='An inert original excerpt.'))
    result.selected = current.ResearchInput('inert-workspace', 'inert-topic',
        'What is requested?', 'answer', 'en', (source,))
    return result


@pytest.fixture
def research():
    return SimpleNamespace(document=response())

def response(*, evidence=None, joint=None, requirements=None):
    return dict(schema=SCHEMA,
        evidence=evidence if evidence is not None else {
            'E1': dict(basis=['E1.1'], finding='The observation lasted 37 minutes.', role='answer')},
        result=dict(joint=joint if joint is not None else dict(basis=[], text=''),
            requirements=requirements if requirements is not None else [
                dict(question='How long did the observation last?', units=['E1'], verdict='established')]))


@pytest.mark.parametrize('fault', [
    'foreign-source', 'missing-source', 'extra-source-field', 'extra-top-status',
    'extra-result-field', 'empty-finding', 'oversized-finding', 'page-en', 'page-uk',
    'irrelevant-text', 'irrelevant-basis', 'irrelevant-direct', 'premise-direct',
    'joint-no-basis', 'joint-no-text', 'joint-whitespace', 'joint-foreign',
    'joint-duplicate', 'joint-irrelevant', 'joint-unused', 'joint-empty-used',
    'missing-with-units', 'duplicate-requirement', 'oversized-question',
    'unknown-verdict', 'unknown-role', 'empty-requirements', 'extra-requirement-field',
])
def test_frozen_wire4_malformed_cases_keep_their_original_rejection(historical, research, fault):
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
        historical._parse(json.dumps(research.document), historical.selected)



@pytest.mark.parametrize('fault', ['borrowed-basis', 'missing-group', 'unused-answer', 'unused-premise'])
def test_frozen_wire4_source_group_totality_and_own_source_basis(historical, fault):
    first = historical.selected.sources[0]
    second = replace(first, key='E2', evidence_id='inert-second',
                     anchor=SimpleNamespace(quote='Another inert original excerpt.'))
    selected = replace(historical.selected, sources=(first, second), mode='summary')
    document = response(evidence={
        source.key: dict(basis=[source.key + '.1'], finding='Inert generated finding.', role='answer')
        for source in selected.sources}, requirements=[
            dict(question='What is supplied for this source?', units=[source.key], verdict='established')
            for source in selected.sources])
    if fault == 'borrowed-basis':
        document['evidence']['E1']['basis'] = ['E2.1']
    elif fault == 'missing-group':
        document['evidence'].pop('E2')
    else:
        document['result']['requirements'] = document['result']['requirements'][:1]
        if fault == 'unused-premise':
            document['evidence']['E2']['role'] = 'premise'
    with pytest.raises(ValueError):
        historical._parse(json.dumps(document), selected)


def test_frozen_wire4_missing_verdict_cannot_hide_invalid_later_source(historical):
    first = historical.selected.sources[0]
    selected = replace(historical.selected, sources=(first, replace(first, key='E2')))
    document = response(evidence={
        'E1': dict(basis=[], finding='', role='irrelevant'),
        'E2': dict(basis=['foreign'], finding='Inert finding.', role='answer')},
        requirements=[dict(question='What missing fact is requested?', units=[], verdict='missing')])
    with pytest.raises(ValueError):
        historical._parse(json.dumps(document), selected)

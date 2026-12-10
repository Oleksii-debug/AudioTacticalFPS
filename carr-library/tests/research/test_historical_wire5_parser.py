"""Historical wire5 parser controls isolated from the current wire6 service.

The exact first7aa service is hash-bound. Only pure parser/span/text functions
and literal bounds execute. These are inert historical protocol regressions;
no prior generator, gateway, storage function or actual model is called.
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
SCHEMA='carr-research-draft/5'
FROZEN=Path(__file__).with_name('fixtures')/'historical_wire5_local_answers_7aa.py.txt'
FROZEN_SHA256='4f0f06e83563624985d9f5949d57bfb60465b55516f7a8778f8550727c92a20f'

@pytest.fixture
def historical():
    raw=FROZEN.read_bytes()
    assert sha256(raw).hexdigest()==FROZEN_SHA256
    constants={'SCHEMA','MAX_OUTPUT_BYTES','MAX_SOURCES','MAX_CLAIMS','MAX_ASSESSMENT_PART',
               'MAX_AUDIT_CHARS','MAX_SOURCE_SPAN_CHARS','MAX_SOURCE_SPANS','MAX_PART_SPANS'}
    functions={'_text','_abstention','research_spans','_parse'}
    nodes=[];seen=set()
    for node in ast.parse(raw.decode()).body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in constants:
            ast.literal_eval(node.value);nodes.append(node);seen.add(node.targets[0].id)
        elif isinstance(node,ast.FunctionDef) and node.name in functions:
            nodes.append(node);seen.add(node.name)
    assert seen==constants|functions
    namespace={name:getattr(current,name) for name in ('ResearchInput','ResearchSource','ResearchSpan','ResearchClaim',
        '_object','_constant','_finite_float','_check_unicode_scalars')}
    namespace.update(json=json,re=re)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(FROZEN),'exec'),namespace)
    parser=SimpleNamespace(**namespace)
    source=current.ResearchSource('E1','inert-evidence','a'*64,SimpleNamespace(quote='An inert original excerpt.'))
    parser.selected=current.ResearchInput('inert-workspace','inert-topic','What is requested?','answer','en',(source,))
    return parser

@pytest.fixture
def research(historical):
    return SimpleNamespace(document=response(),selected=historical.selected,parser=historical,parser_calls=[])

def generate(state):
    state.parser_calls.append('historical-pure-parser')
    return state.parser._parse(json.dumps(state.document),state.selected)

def part(*, ask='How long did the observation last?', audit='The excerpt records the elapsed observation duration.', basis=None, finding='The observation lasted 37 minutes.', verdict='established'):
    return dict(ask=ask, audit=audit, basis=['E1.1'] if basis is None else basis, finding=finding, verdict=verdict)

def response(*, parts=None):
    return dict(parts=[part()] if parts is None else parts, schema=SCHEMA)

@pytest.mark.parametrize('bad_basis', [[], ['E1.99'], ['E1.1', 'E1.1'], [True], ['Е1.1'], 'E1.1'])
def test_frozen_wire5_findings_require_distinct_authentic_exact_source_spans(research, bad_basis):
    research.document['parts'][0]['basis'] = bad_basis
    with pytest.raises(ValueError, match='spans'):
        generate(research)
    assert len(research.parser_calls) == 1

@pytest.mark.parametrize('basis', [['E999'], ['E1'], ['J'], [1], [None]])
def test_frozen_wire5_parts_cannot_use_source_aliases_global_units_or_coerced_span_refs(research, basis):
    research.document['parts'][0]['basis'] = basis
    with pytest.raises(ValueError):
        generate(research)
    assert len(research.parser_calls) == 1

@pytest.mark.parametrize('fault', ['missing-parts', 'empty-parts', 'nonarray-parts', 'extra-top-status', 'extra-top-claims', 'extra-part-field', 'missing-ask', 'empty-ask', 'oversized-ask', 'empty-audit', 'oversized-audit', 'nontext-audit', 'empty-finding', 'oversized-finding', 'page-en', 'page-uk', 'missing-with-basis', 'missing-with-finding', 'missing-whitespace-finding', 'duplicate-part', 'unknown-verdict', 'unknown-schema'])
def test_frozen_wire5_malformed_or_invented_wire_never_becomes_a_draft(research, fault):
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
    assert len(research.parser_calls) == 1

@pytest.mark.parametrize('fault', ['foreign-span', 'missing-finding', 'empty-audit', 'extra-field'])
def test_frozen_wire5_missing_first_part_does_not_bypass_validation_of_later_parts(research, fault):
    first = part(ask='Which unrecorded value is requested?', audit='The requested value is absent.', basis=[], finding='', verdict='missing')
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
    assert len(research.parser_calls) == 1


def test_frozen_wire5_valid_projection_and_current_service_rejection(historical):
    document=response()
    status,claims,reason=historical._parse(json.dumps(document),historical.selected)
    assert status=='answer' and claims[0].text==document['parts'][0]['finding'] and reason==''
    with pytest.raises(ValueError,match='exact research schema'):
        current._parse(json.dumps(document),historical.selected)
    document['parts'].append(part(ask='Which unrecorded value is requested?',audit='The requested value is absent.',basis=[],finding='',verdict='missing'))
    status,claims,reason=historical._parse(json.dumps(document),historical.selected)
    assert status=='abstain' and claims==() and reason==current._abstention('en')

@pytest.mark.parametrize('field,maximum',[('ask',240),('audit',800),('finding',1800)])
def test_frozen_wire5_original_text_limits(historical,field,maximum):
    document=response();value=' '+'x'*(maximum-2)+' ';document['parts'][0][field]=value
    status,claims,_=historical._parse(json.dumps(document),historical.selected)
    assert status=='answer'
    if field=='finding':assert claims[0].text==value
    document['parts'][0][field]+='x'
    with pytest.raises(ValueError):historical._parse(json.dumps(document),historical.selected)

def test_frozen_wire5_canonical_basis_still_rejects_duplicate_part(historical):
    first=historical.selected.sources[0]
    selected=replace(historical.selected,sources=(first,replace(first,key='E2')))
    row=part(basis=['E1.1','E2.1'])
    other=dict(row,basis=['E2.1','E1.1'],audit='Different factual audit wording.')
    with pytest.raises(ValueError,match='duplicated'):
        historical._parse(json.dumps(response(parts=[row,other])),selected)

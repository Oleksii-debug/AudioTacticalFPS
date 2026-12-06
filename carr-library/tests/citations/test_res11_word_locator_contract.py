"""Keep passive Word locator records consistent with the existing CSL contract."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from carr_library.citations import word_records as model
from carr_library.citations.csl import _LABELS

_spec = importlib.util.spec_from_file_location(
    'res11_locator_contract_fixtures', Path(__file__).with_name('word_fixtures.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


def _with_item(data, fields):
    cluster = data['clusters'][0]
    cluster['items'][0].update(fields)
    cluster['locator_evidence'][0]['locator_verified'] = (
        True if 'locator' in fields else None)
    return data


def _raw_xml(metadata):
    # Do not use the validating writer to manufacture an invalid reader fixture.
    payload = model.canonical(metadata)
    node = ET.Element('{' + model.NAMESPACE + '}citations',
                      {'schema': '1', 'sha256': sha256(payload).hexdigest()})
    node.text = payload.decode('ascii')
    return ET.tostring(node, encoding='unicode')


INVALID = [
    pytest.param({'label': 'page'}, id='orphan-page-label'),
    pytest.param({'label': None}, id='orphan-null-label'),
    pytest.param({'label': ['page']}, id='orphan-list-label'),
    pytest.param({'locator': '12', 'label': 'pages'}, id='unsupported-plural-label'),
    pytest.param({'locator': '§ 2', 'label': 'невідома'}, id='unsupported-unicode-label'),
]


@pytest.mark.parametrize('fields', INVALID)
def test_invalid_locator_rejected_at_preview(fields):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], fields)
    before = deepcopy((current, proposal))
    with pytest.raises(ValueError, match='locator label'):
        model.validate_proposal(proposal, current)
    assert (current, proposal) == before


@pytest.mark.parametrize('fields', INVALID)
def test_invalid_locator_rejected_on_reopen_even_with_matching_hash(fields):
    metadata = fixture.installed_capture(fixture.proposal())['metadata']
    _with_item(metadata['interchange'], fields)
    before = deepcopy(metadata)
    with pytest.raises(ValueError, match='locator label'):
        model.parse_metadata_xml(_raw_xml(metadata))
    with pytest.raises(ValueError, match='locator label'):
        model.metadata_xml(metadata)
    assert metadata == before


@pytest.mark.parametrize('fields', [
    {}, {'locator': '12', 'label': 'page'},
    {'locator': '§ 2', 'label': 'section'},
    {'locator': 'IV', 'label': 'chapter'},
    {'locator': '3–5', 'label': 'paragraph'},
])
def test_valid_locator_roundtrip_preserves_exact_fields(fields):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], fields)
    before = deepcopy(proposal)
    assert model.validate_proposal(proposal, current) is proposal
    metadata = fixture.installed_capture(proposal)['metadata']
    assert model.parse_metadata_xml(model.metadata_xml(metadata)) == metadata
    assert proposal == before


def test_all_existing_csl_labels_remain_admitted_without_a_second_vocabulary():
    for label in sorted(_LABELS):
        data = _with_item(fixture.interchange(), {'locator': '12', 'label': label})
        assert model.validate_interchange(data) is data


# A page pinpoint with a Boolean evidence flag is still not admissible when
# its label is invisible or contains disallowed page-display controls.
@pytest.mark.parametrize('locator', [
    '\u200b', '\u0301', '\u20dd', '\u2800',
    '\u115f', '\u1160', '\u3164', '\uffa0',
    '1\u202e2', '1\u0085', '1\u2028', '1\u200f2',
], ids=['zero-width', 'combining', 'enclosing', 'blank-braille',
        'hangul-leading', 'hangul-vowel', 'hangul-filler', 'halfwidth-filler',
        'directional-override', 'c1-control', 'line-separator', 'rtl-mark'])
def test_verified_page_requires_visible_label_at_preview_and_reopen(locator):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy((current, proposal))
    with pytest.raises(ValueError, match='verified page locator'):
        model.validate_proposal(proposal, current)
    assert (current, proposal) == before

    metadata = fixture.installed_capture(fixture.proposal())['metadata']
    _with_item(metadata['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy(metadata)
    with pytest.raises(ValueError, match='verified page locator'):
        model.parse_metadata_xml(_raw_xml(metadata))
    with pytest.raises(ValueError, match='verified page locator'):
        model.metadata_xml(metadata)
    assert metadata == before


@pytest.mark.parametrize('locator', [
    '12', 'IV', '3–5', 'А-12', '١٢', 'A\u0301', '1\u200d2', '第十二頁',
])
def test_verified_visible_page_label_roundtrips_exactly(locator):
    current = fixture.capture()
    proposal = fixture.proposal(current)
    _with_item(proposal['interchange'], {'locator': locator, 'label': 'page'})
    before = deepcopy(proposal)
    assert model.validate_proposal(proposal, current) is proposal
    metadata = fixture.installed_capture(proposal)['metadata']
    assert model.parse_metadata_xml(model.metadata_xml(metadata)) == metadata
    assert proposal == before

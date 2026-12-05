"""Validate the optional spelling inventory and its composed lock authority."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    'res14_spelling_builder', Path(__file__).parents[2] / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

PINS = {'fixture': ('1.0', {'a' * 64})}
VERSION = '0.1.7+carr.1'
REF = 'pypi:spylls@' + VERSION
SPELL_PINS = {'spylls': (VERSION, {builder.SPELLCHECK_SHA256})}


def optional():
    return {'bomFormat': 'CycloneDX', 'specVersion': '1.5', 'components': [{
        'type': 'library', 'name': 'spylls', 'version': VERSION, 'bom-ref': REF,
        'purl': 'pkg:pypi/spylls@0.1.7%2Bcarr.1',
        'licenses': [{'license': {'id': 'MPL-2.0'}}],
        'hashes': [{'alg': 'SHA-256', 'content': builder.SPELLCHECK_SHA256}],
    }], 'dependencies': [{'ref': REF, 'dependsOn': []}]}


def base():
    return {'bomFormat': 'CycloneDX', 'specVersion': '1.5',
            'metadata': {'component': {'bom-ref': 'root'}},
            'components': [{'name': 'fixture', 'version': '1.0', 'bom-ref': 'f'}],
            'dependencies': [{'ref': 'root', 'dependsOn': ['f']}, {'ref': 'f'}]}


def records():
    bom = optional()
    return {'component': bom['components'][0], 'dependency': bom['dependencies'][0]}


@pytest.mark.parametrize('bad', ['wrong_name', 'qualifier', 'literal_plus', 'wrong_version', 'nested'])
def test_optional_rejects_contradictory_inventory(bad):
    bom = optional()
    component = bom['components'][0]
    if bad == 'wrong_name':
        component['purl'] = 'pkg:pypi/other@0.1.7%2Bcarr.1'
    elif bad == 'qualifier':
        component['purl'] += '?repository_url=other'
    elif bad == 'literal_plus':
        component['purl'] = 'pkg:pypi/spylls@0.1.7+carr.1'
    elif bad == 'wrong_version':
        component['purl'] = 'pkg:pypi/spylls@0.1.7'
    elif bad == 'nested':
        component['components'] = [{'name': 'unreviewed', 'version': '1'}]
    with pytest.raises(ValueError):
        builder._load_spellcheck_sbom(json.dumps(bom).encode())


@pytest.mark.parametrize('bad', ['duplicate', 'nonfinite', 'overflow'])
def test_optional_rejects_ambiguous_raw_json(bad):
    raw = json.dumps(optional()).encode()
    prefix = {'duplicate': b'"components": [], ', 'nonfinite': b'"extra": NaN, ',
              'overflow': b'"extra": 1e999, '}[bad]
    with pytest.raises(ValueError):
        builder._load_spellcheck_sbom(b'{' + prefix + raw[1:])


def test_encoded_local_version_is_valid():
    builder.validate_runtime_sbom(optional(), SPELL_PINS)


def test_exact_optional_records_are_preserved():
    bom = optional()
    assert builder._load_spellcheck_sbom(json.dumps(bom).encode()) == (
        bom['components'][0], bom['dependencies'][0])


@pytest.mark.parametrize('bad', ['root_collision', 'missing_ref', 'optional_wrong_hash', 'optional_wrong_edge'])
def test_combined_inventory_must_retain_single_authority(bad):
    bom, spelling = base(), records()
    if bad == 'root_collision':
        bom['metadata']['component']['bom-ref'] = REF
        bom['dependencies'] = []
    elif bad == 'missing_ref':
        del bom['components'][0]['bom-ref']
        bom['dependencies'] = []
    elif bad == 'optional_wrong_hash':
        spelling['component']['hashes'][0]['content'] = 'b' * 64
    elif bad == 'optional_wrong_edge':
        spelling['dependency']['dependsOn'] = ['unreviewed']
    builder.validate_runtime_sbom(bom, PINS)
    original = deepcopy(bom)
    with pytest.raises(ValueError):
        builder.spellcheck_sbom_bytes(bom, spelling, PINS)
    assert bom == original


def test_combined_valid_inventory_preserves_base():
    bom, spelling = base(), records()
    original, old_spelling = deepcopy(bom), deepcopy(spelling)
    result = json.loads(builder.spellcheck_sbom_bytes(bom, spelling, PINS))
    assert bom == original and spelling == old_spelling
    assert result['components'] == bom['components'] + [spelling['component']]
    assert result['dependencies'] == bom['dependencies'] + [spelling['dependency']]

"""Reject contradictory SBOM evidence without building a distribution."""
import importlib.util
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('res14_bundle', ROOT / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

PINS = {'fixture': ('1.0', {'a' * 64}), 'other': ('2.0', {'b' * 64})}


def inventory():
    return {
        'bomFormat': 'CycloneDX', 'specVersion': '1.5',
        'metadata': {'component': {'bom-ref': 'root'}},
        'components': [
            {'name': 'fixture', 'version': '1.0', 'bom-ref': 'f',
             'hashes': [{'alg': 'SHA-256', 'content': 'a' * 64}]},
            {'name': 'other', 'version': '2.0', 'bom-ref': 'o'},
        ],
        'dependencies': [{'ref': 'root', 'dependsOn': ['f']},
                         {'ref': 'f', 'dependsOn': ['o']}, {'ref': 'o'}],
    }


@pytest.mark.parametrize('case', ['full', 'minimal', 'empty_graph', 'other_hash_algorithm'])
def test_compatible_inventories_are_not_mutated(case):
    bom = inventory()
    if case == 'minimal':
        bom.pop('metadata'); bom.pop('dependencies')
        for item in bom['components']:
            item.pop('bom-ref'); item.pop('hashes', None)
    elif case == 'empty_graph':
        bom['dependencies'] = []
    elif case == 'other_hash_algorithm':
        bom['components'][0]['hashes'].append({'alg': 'SHA-512', 'content': 'c' * 128})
    original = deepcopy(bom)
    builder.validate_runtime_sbom(bom, PINS)
    assert bom == original


@pytest.mark.parametrize('case', [
    'wrong_hash', 'hash_from_other_pin', 'hash_container', 'hash_row',
    'empty_ref', 'nonstring_ref', 'duplicate_ref', 'root_collision', 'null_root',
    'missing_component_ref', 'unknown_origin', 'unknown_target', 'duplicate_origin',
    'duplicate_target', 'target_type', 'graph_type', 'wrong_version', 'duplicate_component',
])
def test_contradictory_inventory_is_refused(case):
    bom = inventory()
    component = bom['components'][0]
    graph = bom['dependencies']
    if case == 'wrong_hash': component['hashes'][0]['content'] = 'c' * 64
    elif case == 'hash_from_other_pin': component['hashes'][0]['content'] = 'b' * 64
    elif case == 'hash_container': component['hashes'] = {}
    elif case == 'hash_row': component['hashes'] = [None]
    elif case == 'empty_ref': component['bom-ref'] = ''
    elif case == 'nonstring_ref': component['bom-ref'] = 1
    elif case == 'duplicate_ref': component['bom-ref'] = 'o'
    elif case == 'root_collision': bom['metadata']['component']['bom-ref'] = 'f'
    elif case == 'null_root': bom['metadata']['component']['bom-ref'] = None
    elif case == 'missing_component_ref': component.pop('bom-ref')
    elif case == 'unknown_origin': graph[1]['ref'] = 'unknown'
    elif case == 'unknown_target': graph[1]['dependsOn'] = ['unknown']
    elif case == 'duplicate_origin': graph.append(deepcopy(graph[1]))
    elif case == 'duplicate_target': graph[1]['dependsOn'] = ['o', 'o']
    elif case == 'target_type': graph[1]['dependsOn'] = 'o'
    elif case == 'graph_type': bom['dependencies'] = {}
    elif case == 'wrong_version': component['version'] = '9.0'
    elif case == 'duplicate_component': bom['components'].append(deepcopy(component))
    with pytest.raises(ValueError):
        builder.validate_runtime_sbom(bom, PINS)


@pytest.mark.parametrize('raw', [
    b'{"components":[],"components":[]}',
    b'{"components":[{"name":"wrong","name":"fixture"}]}',
    b'{"components":[{"hashes":[{"alg":"SHA-256","content":"wrong","content":"right"}]}]}',
    b'{"dependencies":[{"ref":"wrong","ref":"fixture"}]}',
    b'{"version":NaN}', b'{"version":Infinity}', b'{"version":-Infinity}',
])
def test_ambiguous_raw_sbom_is_refused(raw):
    with pytest.raises(ValueError):
        builder.load_runtime_sbom(raw)


def test_unique_unicode_json_is_preserved():
    assert builder.load_runtime_sbom('{"назва":"Доказ","version":1}'.encode()) == {
        'назва': 'Доказ', 'version': 1,
    }

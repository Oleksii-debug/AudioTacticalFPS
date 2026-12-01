"""Reject type-confused execution identities in cross-axis comparisons."""
from copy import deepcopy

import pytest

from test_res11_rank_receipt import gold, receipt
from verify_retrieval_receipt import compare_axes


@pytest.mark.parametrize('field,original,changed', [
    ('runtime_profile', {'threads': 2}, {'threads': 2.0}),
    ('runtime_profile', {'diagnostic_threshold_override': False}, {'diagnostic_threshold_override': 0}),
    ('runtime_profile', {'diagnostic_threshold_override': True}, {'diagnostic_threshold_override': 1}),
    ('runtime_profile', {'minimum_similarity': 0.0}, {'minimum_similarity': False}),
    ('runtime_profile', {'minimum_similarity': 0.25}, {'minimum_similarity': 0.25000000000001}),
    ('model', {'files': [{'size': 1}]}, {'files': [{'size': True}]}),
    ('model', {'files': [{'size': 1}]}, {'files': [{'size': 1.0}]}),
    ('versions', {'engine': '1'}, {'engine': 1}),
    ('module_sha256', {'module': 'a'}, {'module': 'b'}),
    ('runtime_profile', {'nested': [1, {'flag': False}]}, {'nested': [1, {'flag': 0}]}),
    ('runtime_profile', {'nested': [1, 2]}, {'nested': [1, 2, 3]}),
    ('runtime_profile', {'nested': [1, 2]}, {'nested': [2, 1]}),
    ('runtime_profile', {'nested': {'a': None}}, {'nested': {}}),
    ('runtime_profile', {'nested': {'a': None}}, {'nested': {'a': False}}),
    ('runtime_profile', {'minimum_similarity': float('inf')}, {'minimum_similarity': float('inf')}),
    ('runtime_profile', {'minimum_similarity': float('-inf')}, {'minimum_similarity': float('-inf')}),
    ('runtime_profile', {'minimum_similarity': float('nan')}, {'minimum_similarity': float('nan')}),
])
def test_execution_identity_rejects_nonidentical_or_nonfinite_values(field, original, changed):
    raw = gold()
    a = receipt(raw, (1, 2))
    b = deepcopy(a)
    a[field] = original
    b[field] = changed
    with pytest.raises(ValueError, match='execution identity'):
        compare_axes(raw, a, raw, b)


def test_identical_nested_execution_identity_allows_key_reordering():
    raw = gold()
    a = receipt(raw, (1, 2))
    b = deepcopy(a)
    a['runtime_profile'] = {'threads': 2, 'nested': [0.25, {'flag': False, 'mode': None}]}
    b['runtime_profile'] = {'nested': [0.25, {'mode': None, 'flag': False}], 'threads': 2}
    assert compare_axes(raw, a, raw, b) == {'thematic': []}

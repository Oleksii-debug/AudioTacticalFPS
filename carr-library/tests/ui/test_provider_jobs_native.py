"""Source-only refusal contracts for the terminal native journey gate.

Synthetic dictionaries exercise receipt validation, never claim Windows,
keyboard, NVDA or provider acceptance. The workflow also requires both actual
native processes, exact source, transcript and non-silent bound WASAPI bytes.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).with_name('native_provider_jobs_smoke.py')
SPEC = importlib.util.spec_from_file_location('provider_jobs_probe_contract', PATH)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


def receipts():
    initial = {
        'job_acceptance': {'hybrid': 'PASS', 'default_no': 'PASS', 'saved_output': 'PASS',
            'uncertain_no_replay': 'PASS', 'no_charge_reconciliation': 'PASS', 'actual_requests': 3},
        'controlled_transport': [{'approved_remote': remote, 'request_sha256': str(index) * 64}
                                 for index, remote in enumerate((False, True, True))],
        'protocol_fixture': {'requests': [{'task': task, 'request_sha256': str(index) * 64}
                             for index, task in enumerate(('complete', 'complete', 'cancel'))]},
        'consent_decisions': [{'approved': value, 'default_no': True} for value in (False, True, True, True, False, True)],
        'product_pid': 100,
        'backup': {'status': 'PASS', 'api_authority_exported': False},
        'retained_component': {'state/provider-jobs/history.json': '1' * 64},
    }
    restored = {
        'job_acceptance': {'fresh_process_inert': 'PASS', 'restored_output': 'PASS',
            'restored_no_reconciliation': 'PASS', 'restored_no_send': 'PASS', 'actual_requests': 0},
        'protocol_fixture': {'requests': []},
        'consent_decisions': [{'approved': value, 'default_no': True} for value in (False, True)],
        'prior_product_pid': 100, 'product_pid': 200,
    }
    return initial, restored


def test_complete_structured_relationships_are_consistent():
    PROBE.validate_journey_relationships(*receipts())


@pytest.mark.parametrize('defect', (
    'missing_hybrid', 'missing_history', 'partial_request_count', 'remote_relabelled',
    'wire_request_replaced', 'cancellation_response_relabelled', 'restored_replay',
    'restored_transport', 'missing_initial_no', 'missing_reconciliation_no',
    'missing_restored_no', 'default_yes', 'same_process', 'unrelated_prior',
    'authority_in_snapshot', 'empty_component', 'untyped_component',
))
def test_relationship_gate_rejects_relabelled_or_incomplete_acceptance(defect):
    first, restored = deepcopy(receipts())
    if defect == 'missing_hybrid':
        first['job_acceptance']['hybrid'] = 'NOT_RUN'
    elif defect == 'missing_history':
        del first['job_acceptance']['no_charge_reconciliation']
    elif defect == 'partial_request_count':
        first['protocol_fixture']['requests'].pop()
    elif defect == 'remote_relabelled':
        first['controlled_transport'][1]['approved_remote'] = False
    elif defect == 'wire_request_replaced':
        first['protocol_fixture']['requests'][1]['request_sha256'] = 'f' * 64
    elif defect == 'cancellation_response_relabelled':
        first['protocol_fixture']['requests'][2]['task'] = 'complete'
    elif defect == 'restored_replay':
        restored['protocol_fixture']['requests'].append(first['protocol_fixture']['requests'][0])
    elif defect == 'restored_transport':
        restored['controlled_transport'] = [first['controlled_transport'][0]]
    elif defect == 'missing_initial_no':
        first['consent_decisions'].pop(0)
    elif defect == 'missing_reconciliation_no':
        first['consent_decisions'].pop(-2)
    elif defect == 'missing_restored_no':
        restored['consent_decisions'].pop(0)
    elif defect == 'default_yes':
        first['consent_decisions'][0]['default_no'] = False
    elif defect == 'same_process':
        restored['product_pid'] = first['product_pid']
    elif defect == 'unrelated_prior':
        restored['prior_product_pid'] = 300
    elif defect == 'authority_in_snapshot':
        first['backup']['api_authority_exported'] = True
    elif defect == 'empty_component':
        first['retained_component'] = {}
    elif defect == 'untyped_component':
        first['retained_component'] = {'api-operations.sqlite': '1' * 64}
    with pytest.raises((AssertionError, KeyError)):
        PROBE.validate_journey_relationships(first, restored)

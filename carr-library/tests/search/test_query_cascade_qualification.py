"""Qualification admission/receipt guards, without model inference or acceptance claims."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import qualify_query_cascade_case as qualification


def gold():
    return (Path(__file__).parent / 'fixtures/res11_retrieval_gold_v1.json').read_bytes()


def never(*args, **kwargs):
    pytest.fail('Rejected qualification input reached inference')


def test_unknown_fixture_cannot_reach_model(monkeypatch):
    monkeypatch.setattr(qualification, 'evaluate', never)
    with pytest.raises(ValueError, match='three frozen historical topic fixtures'):
        qualification.run(b'unknown acceptance input', 'unused', 'unused')


def test_runtime_change_rejected_before_model(monkeypatch):
    monkeypatch.setattr(qualification, 'evaluate', never)
    monkeypatch.setattr(qualification.importlib.metadata, 'version',
                        lambda name: 'changed' if name == 'tokenizers' else qualification.RUNTIME_VERSIONS[name])
    with pytest.raises(ValueError, match='runtime versions differ'):
        qualification.run(gold(), 'unused', 'unused')


@pytest.mark.parametrize('change', ['source', 'runner', 'profile', 'runtime'])
def test_changed_execution_identity_cannot_publish_qualified_receipt(monkeypatch, change):
    report = {'source_checks': 'PASS', 'versions': dict(qualification.RUNTIME_VERSIONS),
              'diagnostic_query_cascade': {'profile': deepcopy(qualification.QUERY_PROFILE),
                  'script_sha256': qualification.FROZEN_RUNNER_SHA256}}
    if change == 'source':
        report['source_checks'] = 'NOT_EXERCISED'
    elif change == 'runner':
        report['diagnostic_query_cascade']['script_sha256'] = '0' * 64
    elif change == 'profile':
        report['diagnostic_query_cascade']['profile']['minimum_logit'] = 0.0
    else:
        report['versions']['numpy'] = 'changed'
    monkeypatch.setattr(qualification.importlib.metadata, 'version', qualification.RUNTIME_VERSIONS.__getitem__)
    monkeypatch.setattr(qualification, 'evaluate', lambda *args: report)
    monkeypatch.setattr(qualification, 'verify', lambda *args: None)
    with pytest.raises(ValueError, match='source, profile or exact quotation checks differ'):
        qualification.run(gold(), 'unused', 'unused')

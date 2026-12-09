"""Retained native preference evidence is checked against an actual job ledger."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.provider_preferences import ProfileChoice, ProviderPreferences
from carr_library.providers import ProviderProfile, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController


def load_helper():
    path = Path(__file__).with_name('native_provider_preferences_journey.py')
    spec = importlib.util.spec_from_file_location('native_preferences_evidence', path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


class SyntheticTransport:
    def post(self, *_args, **_kwargs):
        return b'{"choices":[{"finish_reason":"stop","message":{"content":"Exact retained output"}}]}'


@pytest.fixture
def completed(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    controller = ConnectionsController(root, transport=SyntheticTransport())
    first = ProviderProfile('first', 'First account', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'synthetic', ('llm',), local=True)
    chosen = replace(first, id='chosen', name='Chosen account')
    controller.store.save(first)
    controller.store.save(chosen)
    controller.preferences.save(ProviderPreferences('HYBRID', (ProfileChoice.of(chosen),),
        (('llm', ProfileChoice.of(chosen)),)))
    selected, policy = controller.preferences.task('llm')
    request = ProviderRequest('llm', 'Only this exact reviewed fixture text.')
    output = tmp_path / 'output.txt'
    result = controller.run(selected, request, output, approved=True, estimate_micros=0, task_policy=policy)
    review = json.loads((root / 'api-task-reviews' / (result['job_id'] + '.json')).read_text())
    with closing(sqlite3.connect(root / 'api-operations.sqlite')) as connection:
        operations = connection.execute('SELECT id,job,state FROM operation').fetchall()
    return chosen, request, output.read_bytes(), review, operations


def validate(value):
    chosen, request, output, review, operations = value
    load_helper().verify_review(review, chosen, request.text, 'Exact retained output', operations,
                                request=request, output=output)


def test_native_oracle_admits_exact_completed_nonfirst_default(completed):
    validate(completed)


@pytest.mark.parametrize('fault', ['account', 'mode', 'explicit_override', 'request',
                                  'operation', 'extra_operation', 'output', 'text_retained'])
def test_native_oracle_refuses_changed_or_partial_evidence(completed, fault):
    chosen, request, output, review, operations = deepcopy(completed)
    if fault == 'account':
        review['allowed_profiles'][0]['id'] = 'first'
    elif fault == 'mode':
        review['mode'] = 'APPROVED_REMOTE'
    elif fault == 'explicit_override':
        review['explicit_override'] = True
    elif fault == 'request':
        review['request_hashes'] = ['0' * 64]
    elif fault == 'operation':
        operations = [(review['operation_id'], review['job_id'], 'reserved')]
    elif fault == 'extra_operation':
        operations += operations
    elif fault == 'output':
        output = b'partial'
    elif fault == 'text_retained':
        review['unapproved_text'] = request.text
    with pytest.raises(AssertionError):
        validate((chosen, request, output, review, operations))


def account_list(checked, *, caret=1):
    class CheckListBox:
        def GetCount(self):
            return 2

        def IsChecked(self, index):
            return index in checked

        def GetSelection(self):
            return caret

        def GetSelections(self):
            raise AssertionError('A checklist caret is not its checked-account selection.')

    return SimpleNamespace(CheckListBox=CheckListBox), CheckListBox()


def test_live_account_observer_reads_checks_before_dialog_result_is_committed():
    wx, control = account_list((1,))
    # wxMultiChoiceDialog.GetSelections still returns its initial cached result
    # at this point; only the real control exposes the user's pending checks.
    cached_dialog_result = ()
    assert cached_dialog_result != (1,)
    assert load_helper().verify_live_allowed_accounts(wx, control, (1,)) == (1,)


@pytest.mark.parametrize('checked', [(), (0,), (0, 1)])
def test_live_account_observer_refuses_wrong_checks_even_with_right_caret(checked):
    wx, control = account_list(checked)
    assert control.GetSelection() == 1
    with pytest.raises(AssertionError, match='reviewed accounts'):
        load_helper().verify_live_allowed_accounts(wx, control, (1,))


def test_live_account_observer_reads_actual_multiselect_list_when_not_checklist():
    wx, _ = account_list(())
    control = SimpleNamespace(GetSelections=lambda: (1,))
    assert load_helper().verify_live_allowed_accounts(wx, control, (1,)) == (1,)

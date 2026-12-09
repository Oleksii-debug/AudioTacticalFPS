"""Retained native preference evidence is checked against an actual job ledger."""
import ast
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.provider_preferences import ProfileChoice, ProviderPreferences
from carr_library.providers import ProviderProfile, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController
from carr_library.ui.api_connection_labels import UK
from carr_library.ui.studio_dialog_language import accessible_caption
from tests.ui.test_api_connections_locale import settings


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


def test_native_capability_oracle_uses_the_installed_versioned_registry(completed):
    from carr_library.provider_capabilities import manifest_for

    profile = completed[0]
    manifest = manifest_for(profile, 'llm')
    assert 'streaming' not in manifest and 'remote_job_cancellation' not in manifest
    load_helper().verify_capability(manifest, profile)


@pytest.mark.parametrize('fault', ['account', 'streaming', 'server_cancel', 'authority'])
def test_native_capability_oracle_refuses_invented_or_unbound_contract(completed, fault):
    from carr_library.provider_capabilities import manifest_for

    profile = completed[0]
    manifest = manifest_for(profile, 'llm')
    if fault == 'account':
        manifest['profile_fingerprint'] = '0' * 64
    elif fault == 'streaming':
        manifest['execution']['response_streaming'] = True
    elif fault == 'server_cancel':
        manifest['execution']['provider_cancel_endpoint'] = True
    else:
        manifest['authorization']['manifest_grants_permission'] = True
    with pytest.raises(AssertionError):
        load_helper().verify_capability(manifest, profile)


@pytest.fixture
def completed_test(tmp_path):
    from carr_library.provider_history import ProviderHistory, result_names
    from carr_library.ui.provider_request_input import TEST_TEXT

    answer = 'Exact retained connection Test output'
    response = json.dumps({'choices': [{'message': {'content': answer},
        'finish_reason': 'stop'}]}, separators=(',', ':')).encode()
    wire = {}

    class Transport:
        def post(self, profile, path, raw, headers, **_kwargs):
            assert type(raw) is bytes and not headers and not wire
            wire.update(path='/v1' + path, request_utf8=raw.decode(),
                request_sha256=sha256(raw).hexdigest(), bytes=len(raw),
                response_utf8=response.decode(), response_sha256=sha256(response).hexdigest(),
                credential_headers=False)
            return response

    root = tmp_path / 'library'
    root.mkdir()
    controller = ConnectionsController(root, transport=Transport())
    profile = ProviderProfile('chosen', 'Chosen local account', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'owned-fixture', ('llm',), local=True)
    controller.store.save(profile)
    controller.preferences.save(ProviderPreferences('LOCAL_ONLY', (ProfileChoice.of(profile),),
        (('llm', ProfileChoice.of(profile)),)))
    selected, policy = controller.preferences.task('llm', override=profile, mode='LOCAL_ONLY')
    request = ProviderRequest('llm', TEST_TEXT)
    output = tmp_path / 'connection-test.txt'
    result = controller.run(selected, request, output, approved=True, estimate_micros=0, task_policy=policy)
    review = json.loads((root / 'api-task-reviews' / (result['job_id'] + '.json')).read_text())
    with closing(sqlite3.connect(root / 'api-operations.sqlite')) as connection:
        operations = connection.execute('SELECT id,job,request_hash,estimate_micros,state,output_sha256 '
                                        'FROM operation ORDER BY rowid').fetchall()
    history = ProviderHistory(root)
    record, = history.records()
    raw_name, _ = result_names(result['operation'])
    return dict(profile=profile, request=request, wire=wire, review=review, operations=operations,
        record=record, retained_raw=(history.folder / raw_name).read_bytes(),
        retained_artifact=history.artifact(result['operation']), output=output.read_bytes(),
        answer=answer, root=root, output_path=output)


def test_connection_test_oracle_accepts_actual_controller_history_and_exact_constant(completed_test):
    result = load_helper().verify_test_completion(**completed_test)
    assert result['completed_history'] is True
    assert result['operation_id'] == completed_test['review']['operation_id']
    assert result['job_id'] == completed_test['review']['job_id']


@pytest.mark.parametrize('fault', ['task_text', 'wire', 'wire_digest', 'credentials', 'account',
    'mode', 'explicit_override', 'operation', 'extra_operation', 'history_request',
    'history_approval', 'unpublished', 'foreign_ledger', 'raw', 'artifact', 'output'])
def test_connection_test_oracle_refuses_unmatched_or_incomplete_evidence(completed_test, fault):
    value = deepcopy(completed_test)
    if fault == 'task_text':
        value['request'] = ProviderRequest('llm', 'Ordinary task text is not the Test constant.')
    elif fault == 'wire':
        value['wire']['request_utf8'] = value['wire']['request_utf8'].replace('Connection test.', 'Different test.')
    elif fault == 'wire_digest':
        value['wire']['request_sha256'] = '0' * 64
    elif fault == 'credentials':
        value['wire']['credential_headers'] = True
    elif fault == 'account':
        value['review']['allowed_profiles'][0]['id'] = 'another'
    elif fault == 'mode':
        value['review']['mode'] = 'APPROVED_REMOTE'
    elif fault == 'explicit_override':
        value['review']['explicit_override'] = False
    elif fault == 'operation':
        row = list(value['operations'][0])
        row[4] = 'reserved'
        value['operations'] = [tuple(row)]
    elif fault == 'extra_operation':
        value['operations'] *= 2
    elif fault == 'history_request':
        value['record']['context']['request']['data_sha256'] = '0' * 64
    elif fault == 'history_approval':
        value['record']['context']['approval']['max_calls'] = 2
    elif fault == 'unpublished':
        value['record']['published'] = None
    elif fault == 'foreign_ledger':
        value['record']['original_ledger'] = False
    elif fault == 'raw':
        value['retained_raw'] = b'partial'
    elif fault == 'artifact':
        value['retained_artifact'] = b'partial'
    else:
        value['output'] = b'partial'
    with pytest.raises(AssertionError):
        load_helper().verify_test_completion(**value)


def test_connection_test_authority_observation_does_not_create_absent_files(tmp_path):
    assert load_helper().test_authority(tmp_path) == dict(files={}, ledger=None)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('header', ['Authorization', 'X-Api-Key', 'Xi-Api-Key', 'X-Goog-Api-Key', 'Cookie'])
def test_connection_test_fixture_refuses_credential_headers(completed_test, header):
    value = completed_test
    with pytest.raises(AssertionError):
        load_helper().verify_test_request(value['wire']['path'], {header: 'fixture-only'},
            value['wire']['request_utf8'].encode(), value['profile'].model)


def test_connection_test_uses_one_owned_response_and_restores_existing_listener(completed_test):
    helper = load_helper()
    original = type('OwnedExistingHandler', (), {})
    peer = SimpleNamespace(server=SimpleNamespace(RequestHandlerClass=original), requests=[], errors=[])
    raw = completed_test['wire']['request_utf8'].encode()
    with helper.connection_test_response(peer, completed_test['profile'], completed_test['answer']) as records:
        def submit():
            handler = peer.server.RequestHandlerClass()
            handler.client_address = ('127.0.0.1', 12345)
            handler.path = '/v1/chat/completions'
            handler.headers = {'Content-Length': str(len(raw))}
            handler.rfile, handler.wfile = BytesIO(raw), BytesIO()
            handler.send_response = lambda status: None
            handler.send_header = lambda key, value: None
            handler.end_headers = lambda: None
            handler.do_POST()
            return handler.wfile.getvalue()

        assert submit() == completed_test['retained_raw']
        assert len(records) == len(peer.requests) == 1 and not peer.errors
        assert submit() == b''
        assert len(records) == len(peer.requests) == 1
        assert len(peer.errors) == 1 and 'extra connection Test request' in peer.errors[0]
    assert peer.server.RequestHandlerClass is original


def test_connection_test_restores_existing_listener_if_the_stage_does_not_finish(completed_test):
    original = type('OwnedExistingHandler', (), {})
    peer = SimpleNamespace(server=SimpleNamespace(RequestHandlerClass=original), requests=[], errors=[])
    with pytest.raises(RuntimeError, match='stage stopped'):
        with load_helper().connection_test_response(peer, completed_test['profile'], completed_test['answer']):
            raise RuntimeError('stage stopped')
    assert peer.server.RequestHandlerClass is original and not peer.requests and not peer.errors


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('entry', ['default', 'test'])
def test_native_completion_consumers_read_the_exact_actual_product_result(settings, language, entry):
    """A finished file is not an automatic NVDA completion announcement."""
    profile = ProviderProfile('completion-account', 'Owned completion account', 'openai-compatible',
        'http://127.0.0.1:8123/v1', 'owned-fixture', ('llm',), local=True)
    translate = lambda value: UK.get(value, value) if language == 'uk' else value

    def inspect(view):
        if entry == 'default':
            view.controller.preferences.save(ProviderPreferences('HYBRID',
                (ProfileChoice.of(profile),), (('llm', ProfileChoice.of(profile)),)))
        if entry == 'default':
            view.click(accessible_caption(translate('Run a &default task')))
        else:
            view.click('Test connection' if language == 'en' else 'Перевірити підключення')
        actual_status, = view.frame.reports
        assert view.output.is_file() and len(view.transport.calls) == 1
        observed = []

        def read_provider_result(expected, label):
            # Compare the probe's full expected text with the real production
            # callback, including language, output path and billing caveat.
            assert expected == actual_status
            observed.append((expected, label))
            yield 'actual native read and speech still required'

        helper = load_helper()
        source = ast.parse(Path(helper.__file__).read_text())
        function_name = 'run_preferences_journey' if entry == 'default' else 'run_connection_test'
        function = next(node for node in source.body
                        if isinstance(node, ast.FunctionDef) and node.name == function_name)
        reads = [node for node in ast.walk(function) if isinstance(node, ast.YieldFrom)
                 and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
                 and node.value.func.attr == 'read_provider_result']
        assert len(reads) == 1, 'Completion must request one owned native read, not await an announcement.'
        probe = ast.FunctionDef(name='observed_completion',
            args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
            body=[ast.Expr(value=reads[0])], decorator_list=[])
        namespace = dict(vars(helper), o=SimpleNamespace(tr=translate,
            read_provider_result=read_provider_result), path=view.output, accepted=view.output)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[probe], type_ignores=[])),
                     str(helper.__file__), 'exec'), namespace)
        assert list(namespace['observed_completion']()) == ['actual native read and speech still required']
        assert observed == [(actual_status, 'default task result' if entry == 'default'
                             else 'connection Test result')]

    answers = ['Exact completed preference output.', '0'] if entry == 'default' else ['0']
    settings(language, inspect, profile=profile, choices=[0], answers=answers, approved=True)

"""Strict fixture/receipt contracts; these do not claim native OCR acceptance."""
from base64 import b64encode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.provider_ocr import OcrRequest, build_ocr_request
from carr_library.providers import ProviderProfile


spec = importlib.util.spec_from_file_location('owned_ocr_journey',
    Path(__file__).with_name('native_provider_ocr_journey.py'))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def profile_request():
    profile = ProviderProfile('owned-image', probe.PROFILE, 'openai-compatible',
        'http://127.0.0.1:12345/v1', probe.MODEL, ('ocr',), local=True)
    request = OcrRequest(probe.IMAGE_NAME, 'image/png', probe.IMAGE)
    return profile, request


def body():
    profile, request = profile_request()
    route, raw, media_type = build_ocr_request(profile, request)
    assert route == '/chat/completions' and media_type == 'application/json'
    return raw


def completion(expected):
    profile, request = profile_request()
    wire = probe.validate_request('/v1/chat/completions', {}, body())
    response = json.dumps({'choices': [{'message': {'content': expected}, 'finish_reason': 'stop'}]},
                          ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    wire.update(path='/v1/chat/completions', response_utf8=response.decode(),
                response_sha256=sha256(response).hexdigest())
    root = Path('owned-fixture-library').absolute()
    output_path = root.parent / 'owned-fixture-image-result.txt'
    review = dict(schema='carr-provider-task-review/1', library_root=str(root),
        capability='ocr', provider=profile.provider,
        model=profile.model, mode='LOCAL_ONLY', call_approval_mode='LOCAL_ONLY', explicit_override=True,
        allowed_profiles=[dict(id=profile.id, fingerprint=profile.fingerprint)],
        request_hashes=[request.fingerprint(profile)], max_calls=1, budget_micros=0,
        billed_cost='unknown', currency='USD', capability_manifest=dict(profile_fingerprint=profile.fingerprint),
        operation_id='owned-operation', job_id='owned-job')
    artifact = expected.encode('utf-8')
    history = dict(context=dict(operation=review['operation_id'], root=str(root), output=str(output_path),
        profile=dict(id=profile.id, name=profile.name, provider=profile.provider, endpoint=profile.endpoint,
                     model=profile.model, local=profile.local, fingerprint=profile.fingerprint),
        approval=dict(job_id=review['job_id'], profile_fingerprint=profile.fingerprint,
            request_hashes=review['request_hashes'], budget_micros=0, max_calls=1, mode='LOCAL_ONLY',
            currency='USD', allow_loopback=True), estimate_micros=0,
        request_hash=request.fingerprint(profile),
        request=dict(capability='ocr', data_sha256=sha256(probe.IMAGE).hexdigest())),
        recorded_state='complete', published=str(output_path), receipt=dict(billed_cost='unknown',
            raw_sha256=sha256(response).hexdigest(), raw_size=len(response),
            artifact_sha256=sha256(artifact).hexdigest(), artifact_size=len(artifact)))
    return profile, request, dict(mode='LOCAL_ONLY', wire=wire, review=review,
        operation=(review['operation_id'], review['job_id'], request.fingerprint(profile),
                   0, 'complete', sha256(response).hexdigest()), history=history,
        retained_raw=response, retained_artifact=artifact, output=artifact, expected=expected,
        root=root, output_path=output_path)


def test_current_canonical_request_is_exactly_the_owned_fixture():
    receipt = probe.validate_request('/v1/chat/completions', {'Content-Type': 'application/json'}, body())
    assert receipt['image_sha256'] == '7f74252b6c4105cd80e5892043ffbb3950727f1da7e65d6dc3a7589e7af97888'
    assert receipt['credential_headers'] is False
    assert receipt['request_sha256'] == sha256(body()).hexdigest()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_paired_disclosure_requires_actual_full_cost_size_and_privacy_notice(language):
    import ast
    from carr_library.ui import provider_ocr_tasks
    from carr_library.ui.provider_ocr_labels import UK
    tree = ast.parse(Path(provider_ocr_tasks.__file__).read_text(encoding='utf-8'))
    notices = [node.value.args[0].value for node in ast.walk(tree) if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'notice' for target in node.targets)
        and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
        and node.value.func.id == 't' and node.value.args and isinstance(node.value.args[0], ast.Constant)]
    assert notices == [probe.NOTICE]
    profile, request = profile_request()
    translated = (lambda text: UK.get(text, text)) if language == 'uk' else (lambda text: text)
    parts = probe.disclosure_parts(translated, profile, request, 'LOCAL_ONLY', 'owned-result.txt')
    assert len(parts) == 13
    assert ('Size: 76 bytes' if language == 'en' else 'Розмір: 76 байтів') in parts
    assert ('Estimated cost approved: USD 0.' if language == 'en'
            else 'Погоджена оцінка вартості: 0 USD.') in parts
    assert request.image_sha256 in '\n'.join(parts)
    assert ('no automatic retry or fallback' if language == 'en'
            else 'без автоматичного повтору або зміни постачальника') in parts[-1]
    assert ('unverified derivative' if language == 'en' else 'неперевіреним похідним матеріалом') in parts[-1]


@pytest.mark.parametrize('change', ['route', 'oversize', 'model', 'stream', 'image', 'instruction',
                                  'detail', 'additional-message', 'filename', 'duplicate-field'])
def test_fixture_refuses_any_unreviewed_wire_variant(change):
    raw, path = body(), '/v1/chat/completions'
    value = json.loads(raw)
    if change == 'route':
        path += '/other'
    elif change == 'oversize':
        raw += b' ' * 4096
    elif change == 'model':
        value['model'] += '-other'
    elif change == 'stream':
        value['stream'] = True
    elif change == 'image':
        value['messages'][0]['content'][1]['image_url']['url'] = 'data:image/png;base64,' + b64encode(b'other').decode()
    elif change == 'instruction':
        value['messages'][0]['content'][0]['text'] += ' changed'
    elif change == 'detail':
        value['messages'][0]['content'][1]['image_url']['detail'] = 'high'
    elif change == 'additional-message':
        value['messages'].append(dict(role='user', content='unreviewed text'))
    elif change == 'filename':
        value['filename'] = 'private-path.png'
    elif change == 'duplicate-field':
        raw = raw[:-1] + b',"stream":false}'
    if change not in ('route', 'oversize', 'duplicate-field'):
        raw = json.dumps(value).encode()
    with pytest.raises(AssertionError):
        probe.validate_request(path, {}, raw)


@pytest.mark.parametrize('header', ['Authorization', 'X-API-Key', 'xi-api-key', 'X-Goog-Api-Key', 'Cookie'])
def test_owned_loopback_never_admits_credentials(header):
    with pytest.raises(AssertionError, match='credentials'):
        probe.validate_request('/v1/chat/completions', {header: 'synthetic'}, body())


@pytest.mark.parametrize('expected', probe.RESULTS, ids=['unicode', 'empty'])
def test_complete_raw_and_derivative_are_distinct_exact_records(expected):
    profile, request, inputs = completion(expected)
    result = probe.verify_completion(profile, request, **inputs)
    assert result['output_bytes'] == len(expected.encode('utf-8'))
    assert result['output_utf8'] == expected
    assert result['raw_sha256'] != result['output_sha256']
    assert result['billed_cost'] == 'unknown'


@pytest.mark.parametrize('change', ['request-hash', 'image-hash', 'raw-hash', 'raw', 'output',
    'retained-raw', 'retained-artifact', 'account', 'model', 'mode', 'call-mode', 'request-review',
    'additional-call', 'budget', 'billed', 'operation', 'state', 'history-input', 'history-result',
    'history-root', 'review-root', 'history-output', 'published-output', 'history-profile', 'history-approval'])
def test_completion_cannot_promote_mismatched_policy_wire_or_saved_bytes(change):
    profile, request, inputs = completion(probe.RESULTS[0])
    if change in ('request-hash', 'image-hash', 'raw-hash'):
        inputs['wire'][{'request-hash': 'request_sha256', 'image-hash': 'image_sha256',
                        'raw-hash': 'response_sha256'}[change]] = '0' * 64
    elif change == 'raw':
        inputs['wire']['response_utf8'] += ' '
    elif change in ('output', 'retained-raw', 'retained-artifact'):
        inputs[change.replace('-', '_')] = b'changed'
    elif change == 'account':
        inputs['review']['allowed_profiles'][0]['id'] = 'another-account'
    elif change in ('model', 'mode', 'call-mode'):
        inputs['review'][{'call-mode': 'call_approval_mode'}.get(change, change)] = 'changed'
    elif change == 'request-review':
        inputs['review']['request_hashes'] = ['0' * 64]
    elif change == 'additional-call':
        inputs['review']['max_calls'] = 2
    elif change == 'budget':
        inputs['review']['budget_micros'] = 1
    elif change == 'billed':
        inputs['review']['billed_cost'] = 0
    elif change == 'operation':
        inputs['operation'] = ('another-operation', *inputs['operation'][1:])
    elif change == 'state':
        inputs['history']['recorded_state'] = 'prepared'
    elif change == 'history-input':
        inputs['history']['context']['request']['data_sha256'] = '0' * 64
    elif change == 'history-result':
        inputs['history']['receipt']['artifact_sha256'] = '0' * 64
    elif change in ('history-root', 'history-output'):
        inputs['history']['context'][change.split('-')[1]] = 'another-location'
    elif change == 'review-root':
        inputs['review']['library_root'] = 'another-library'
    elif change == 'published-output':
        inputs['history']['published'] = 'another-output'
    elif change == 'history-profile':
        inputs['history']['context']['profile']['model'] = 'another-model'
    else:
        inputs['history']['context']['approval']['mode'] = 'HYBRID'
    with pytest.raises(AssertionError):
        probe.verify_completion(profile, request, **inputs)


def test_absent_ledger_authority_observation_is_passive(tmp_path):
    assert probe.authority_snapshot(tmp_path) == {'ledger': None, 'files': {}}
    assert list(tmp_path.iterdir()) == []


def test_output_cancel_uses_owned_escape_and_requires_exact_picker_destruction():
    state = {'open': True}
    actions = []
    title = 'Choose a new result file'
    def wait(predicate, label):
        yield predicate, label
    o = SimpleNamespace(tr=lambda value: value,
        native=SimpleNamespace(GetForegroundWindow=lambda: 71, IsWindow=lambda hwnd: state['open']),
        window_text=lambda hwnd: title, guard_foreground=lambda: 71,
        press=lambda key: actions.append(key), wait=wait)
    journey = probe.cancel_result_dialog(SimpleNamespace(WXK_ESCAPE=27), o)
    ready, _ = next(journey)
    assert ready() and not actions
    closed, _ = next(journey)
    assert actions == [27] and not closed()
    state['open'] = False
    assert closed()
    with pytest.raises(StopIteration) as finished:
        next(journey)
    assert finished.value.value == {'owned_hwnd': 71, 'native_escape': True, 'closed': True}


@pytest.mark.parametrize('changed', ['title', 'ownership'])
def test_output_cancel_refuses_changed_foreground_before_any_key(changed):
    actions = []
    title = 'Choose a new result file'
    current = {'title': title}
    def wait(predicate, label):
        yield predicate, label
    def owned():
        if changed == 'ownership':
            raise AssertionError('The application does not own actual foreground input.')
        return 71
    o = SimpleNamespace(tr=lambda value: value,
        native=SimpleNamespace(GetForegroundWindow=lambda: 71, IsWindow=lambda hwnd: True),
        window_text=lambda hwnd: current['title'], guard_foreground=owned,
        press=lambda key: actions.append(key), wait=wait)
    journey = probe.cancel_result_dialog(SimpleNamespace(WXK_ESCAPE=27), o)
    ready, _ = next(journey)
    assert ready()
    current['title'] = 'Approve task data and estimated cost'
    with pytest.raises(AssertionError):
        next(journey)
    assert actions == []


def test_fixture_reuses_the_owned_listener_and_restores_handler_on_failure():
    class Original(BaseHTTPRequestHandler):
        def do_GET(self):
            raise AssertionError('The original fixture refuses GET')
    peer = SimpleNamespace(server=SimpleNamespace(RequestHandlerClass=Original),
                           requests=[], errors=[])
    original_server = peer.server
    with pytest.raises(RuntimeError, match='owned-stop'):
        with probe.selected_image_responses(peer) as rows:
            assert peer.server is original_server
            assert issubclass(peer.server.RequestHandlerClass, Original)
            assert peer.server.RequestHandlerClass.do_GET is Original.do_GET
            assert rows == []
            raise RuntimeError('owned-stop')
    assert peer.server.RequestHandlerClass is Original and not peer.requests


def test_controlled_response_fixture_accepts_two_explicit_results_and_refuses_a_third():
    class Original:
        pass
    peer = SimpleNamespace(server=SimpleNamespace(RequestHandlerClass=Original), requests=[], errors=[])
    with probe.selected_image_responses(peer) as records:
        for index in range(3):
            handler = peer.server.RequestHandlerClass()
            handler.client_address = ('127.0.0.1', 12345)
            handler.headers = {'Content-Length': str(len(body()))}
            handler.path = '/v1/chat/completions'
            handler.rfile, handler.wfile = BytesIO(body()), BytesIO()
            codes, headers = [], []
            handler.send_response = codes.append
            handler.send_header = lambda *values: headers.append(values)
            handler.end_headers = lambda: None
            handler.do_POST()
            assert handler.close_connection is True
            if index < 2:
                assert codes == [200]
                raw = handler.wfile.getvalue()
                assert int(dict(headers)['Content-Length']) == len(raw)
                assert json.loads(raw)['choices'][0]['message']['content'] == probe.RESULTS[index]
                assert records[index]['response_sha256'] == sha256(raw).hexdigest()
            else:
                assert not codes and not handler.wfile.getvalue()
        assert len(records) == len(peer.requests) == 2
        assert len(peer.errors) == 1 and 'extra OCR request' in peer.errors[0]
    assert peer.server.RequestHandlerClass is Original


def test_real_canonical_controller_retains_nonempty_and_empty_ocr_without_resend(tmp_path):
    """One actual source integration, using the existing controlled transport seam."""
    import sqlite3
    from contextlib import closing
    from carr_library.provider_history import DIRECTORY, HISTORY, result_names, validate_history
    from carr_library.ui.api_connections import ConnectionsController

    root = tmp_path / 'library'
    root.mkdir()
    source = tmp_path / probe.IMAGE_NAME
    source.write_bytes(probe.IMAGE)
    calls = []

    class Transport:
        def post(self, selected, route, payload, headers, **options):
            assert selected == profile and not options['cancelled']()
            observed = probe.validate_request('/v1' + route, headers, payload)
            assert len(calls) < 2
            response = json.dumps({'choices': [{'message': {'content': probe.RESULTS[len(calls)]},
                'finish_reason': 'stop'}]}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            observed.update(path='/v1' + route, response_utf8=response.decode(),
                            response_sha256=sha256(response).hexdigest())
            calls.append(observed)
            return response

    controller = ConnectionsController(root, transport=Transport())
    profile, _ = profile_request()
    profile = controller.store.save(profile)
    request = OcrRequest.from_path(source)
    for index, expected in enumerate(probe.RESULTS):
        _, policy = controller.preferences.task('ocr', override=profile)
        output = tmp_path / ('accepted-' + str(index) + '.txt')
        receipt = controller.run(profile, request, output, approved=True, estimate_micros=0, task_policy=policy)
        review = json.loads((root / 'api-task-reviews' / (receipt['job_id'] + '.json')).read_bytes())
        with closing(sqlite3.connect((root / 'api-operations.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
            operation = db.execute('SELECT * FROM operation WHERE id=?', (receipt['operation'],)).fetchone()
        history = validate_history((root / DIRECTORY / HISTORY).read_bytes())
        retained, = [row for row in history['operations'] if row['context']['operation'] == receipt['operation']]
        raw_name, result_name = result_names(receipt['operation'])
        result = probe.verify_completion(profile, request, mode=policy.mode, wire=calls[index],
            review=review, operation=operation, history=retained,
            retained_raw=(root / DIRECTORY / raw_name).read_bytes(),
            retained_artifact=(root / DIRECTORY / result_name).read_bytes(),
            output=output.read_bytes(), expected=expected, root=root, output_path=output)
        assert result['output_utf8'] == expected and receipt['ocr_result']['text'] == expected
        assert len(calls) == index + 1 and source.read_bytes() == probe.IMAGE
    assert len(probe.authority_snapshot(root)['ledger'][1]) == len(calls) == 2

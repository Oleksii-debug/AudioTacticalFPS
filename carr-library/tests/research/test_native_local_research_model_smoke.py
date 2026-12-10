"""Pure first-output and observer controls; no model, native GUI or network."""
from dataclasses import replace
from hashlib import sha256
import http.client
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import providers
from carr_library.research.local_model_profile import build_profile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'fixed_native_research_model_proof', ROOT / 'scripts/native_local_research_model_smoke.py')
proof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proof)


def body(**changes):
    value = {'model': proof.MODEL, 'stream': False, 'max_tokens': 1536,
             'response_format': {'type': 'json_object'}, 'messages': [
                 {'role': 'system', 'content': 'Synthetic observer protocol.'},
                 {'role': 'user', 'content': 'Synthetic observer input.'}]}
    value.update(changes)
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode()


def connection(peer=('127.0.0.1', 18089)):
    return SimpleNamespace(sock=SimpleNamespace(getpeername=lambda: peer))


def completed(recorder, raw):
    row = recorder.begin(build_profile(), '/chat/completions', raw, {})
    recorder.sent(connection(), 'POST', '/v1/chat/completions', raw)
    recorder.finish(row, response=b'Original opaque bytes; observer must not parse or repair.')
    return row


def test_first_output_is_exclusive_and_preserves_exact_binary_bytes(tmp_path):
    raw = b'\xff\x00unchanged first response\r\n'
    path = tmp_path / 'response.json'
    record = proof.first_bytes(path, raw, 100)
    assert path.read_bytes() == raw
    assert record == {'file': 'response.json', 'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    with pytest.raises(FileExistsError):
        proof.first_bytes(path, b'replacement', 100)
    assert path.read_bytes() == raw
    with pytest.raises(ValueError):
        proof.first_bytes(tmp_path / 'oversize', b'xx', 1)
    assert not (tmp_path / 'oversize').exists()


def test_recorder_refuses_concurrent_or_third_posts_before_delegation(tmp_path):
    recorder = proof.OriginalCalls(tmp_path)
    raw = body()
    row = recorder.begin(build_profile(), '/chat/completions', raw, {})
    with pytest.raises(ValueError, match='concurrent'):
        recorder.begin(build_profile(), '/chat/completions', raw, {})
    recorder.sent(connection(), 'POST', '/v1/chat/completions', raw)
    recorder.finish(row, response=b'first')
    completed(recorder, raw)
    with pytest.raises(ValueError, match='third POST'):
        recorder.begin(build_profile(), '/chat/completions', raw, {})
    assert len(recorder.calls) == 2
    assert not (tmp_path / 'request-3.json').exists()
    assert len(recorder.violations) == 2


@pytest.mark.parametrize('change', ['remote-route', 'wrong-model', 'credential',
    'wrong-path', 'header', 'wrong-budget', 'boolean-budget', 'stream', 'wrong-format'])
def test_only_the_exact_one_call_local_research_route_is_recorded(tmp_path, change):
    profile, route, headers, raw = build_profile(), '/chat/completions', {}, body()
    if change == 'remote-route':
        profile = replace(profile, endpoint='https://example.invalid/v1', local=False)
    elif change == 'wrong-model':
        profile = replace(profile, model='another-model')
    elif change == 'credential':
        profile = replace(profile, credential_ref='url-api-' + '1' * 32)
    elif change == 'wrong-path':
        route = '/completion'
    elif change == 'header':
        headers = {'Authorization': 'not-admitted'}
    elif change == 'wrong-budget':
        raw = body(max_tokens=2048)
    elif change == 'boolean-budget':
        raw = body(max_tokens=True)
    elif change == 'stream':
        raw = body(stream=True)
    else:
        raw = body(response_format={'type': 'text'})
    recorder = proof.OriginalCalls(tmp_path)
    with pytest.raises(ValueError):
        recorder.begin(profile, route, raw, headers)
    assert recorder.calls == [] and not list(tmp_path.iterdir())


@pytest.mark.parametrize('change', ['foreign-peer', 'wrong-port', 'wrong-body', 'wrong-path', 'duplicate'])
def test_sent_receipt_requires_one_exact_body_on_the_owned_numeric_loopback(tmp_path, change):
    recorder, raw = proof.OriginalCalls(tmp_path), body()
    recorder.begin(build_profile(), '/chat/completions', raw, {})
    peer, path, submitted = ('127.0.0.1', 18089), '/v1/chat/completions', raw
    if change == 'foreign-peer':
        peer = ('192.0.2.1', 18089)
    elif change == 'wrong-port':
        peer = ('127.0.0.1', 8080)
    elif change == 'wrong-body':
        submitted = raw + b' '
    elif change == 'wrong-path':
        path = '/v1/completion'
    else:
        recorder.sent(connection(), 'POST', path, raw)
    with pytest.raises(ValueError):
        recorder.sent(connection(peer), 'POST', path, submitted)
    assert recorder.calls[0]['sent'] is (change == 'duplicate')


def test_transport_observer_delegates_once_and_returns_original_bytes(tmp_path, monkeypatch):
    recorder, raw, expected = proof.OriginalCalls(tmp_path), body(), b'\xfforiginal response bytes'
    calls, cancelled = [], lambda: False
    profile, headers = build_profile(), {}
    def underlying(transport, selected, route, payload, passed_headers, **options):
        calls.append((transport, selected, route, payload, passed_headers, options))
        return expected
    monkeypatch.setattr(providers.DirectTransport, 'post', underlying)
    transport = providers.DirectTransport()
    with recorder.observing():
        actual = transport.post(profile, '/chat/completions', raw, headers, cancelled=cancelled)
    assert actual is expected and len(calls) == 1
    assert calls[0][:5] == (transport, profile, '/chat/completions', raw, headers)
    assert calls[0][5]['cancelled'] is cancelled
    assert (tmp_path / 'request-1.json').read_bytes() == raw
    assert (tmp_path / 'response-1.json').read_bytes() == expected
    assert providers.DirectTransport.post is underlying


def test_transport_observer_preserves_the_same_original_exception(tmp_path, monkeypatch):
    recorder, raw = proof.OriginalCalls(tmp_path), body()
    original = providers.ProviderError(proof.CANCEL_REASON)
    calls = []
    def underlying(*args, **options):
        calls.append(options)
        raise original
    monkeypatch.setattr(providers.DirectTransport, 'post', underlying)
    with recorder.observing():
        with pytest.raises(providers.ProviderError) as failure:
            providers.DirectTransport().post(build_profile(), '/chat/completions', raw, {},
                                             cancelled=lambda: True)
    assert failure.value is original and len(calls) == 1
    assert recorder.calls[0]['error'] == proof.CANCEL_REASON
    assert recorder.calls[0]['cancelled_observed'] is True
    assert recorder.calls[0]['sent'] is False
    assert not proof.stop_confirmed(recorder.calls[0], recorder.calls[0]['started'])
    assert not (tmp_path / 'response-1.json').exists()


@pytest.mark.parametrize('failure', [False, True])
def test_http_observer_marks_sent_only_after_the_original_request_returns(tmp_path, monkeypatch, failure):
    recorder, raw, sentinel = proof.OriginalCalls(tmp_path), body(), object()
    recorder.begin(build_profile(), '/chat/completions', raw, {})
    calls = []
    def underlying(conn, method, url, body=None, headers=None, *, encode_chunked=False):
        assert recorder.calls[0]['sent'] is False
        calls.append((conn, method, url, body, headers, encode_chunked))
        if failure:
            raise OSError('Original synthetic send failure.')
        return sentinel
    monkeypatch.setattr(http.client.HTTPConnection, 'request', underlying)
    conn, headers = connection(), {'Content-Type': 'application/json'}
    with recorder.observing():
        if failure:
            with pytest.raises(OSError, match='Original synthetic send'):
                http.client.HTTPConnection.request(conn, 'POST', '/v1/chat/completions',
                                                    body=raw, headers=headers)
        else:
            assert http.client.HTTPConnection.request(conn, 'POST', '/v1/chat/completions',
                body=raw, headers=headers) is sentinel
    assert len(calls) == 1 and calls[0] == (conn, 'POST', '/v1/chat/completions', raw, headers, False)
    assert recorder.calls[0]['sent'] is (not failure)
    assert http.client.HTTPConnection.request is underlying


def test_approval_observer_preserves_original_typed_call_and_ledger(tmp_path, monkeypatch):
    recorder, profile, sentinel = proof.OriginalCalls(tmp_path), build_profile(), object()
    proposal = providers.LocalResearchRequest(capability='llm', text='Synthetic input',
        system_text='Synthetic protocol', response_schema='{"type":"object"}')
    approval = providers.JobApproval('synthetic-proof', profile.fingerprint,
                                     (proposal.fingerprint(profile),), allow_loopback=True)
    ledger_rows = [{'id': 'op1', 'job': approval.job_id, 'state': 'complete', 'estimate_micros': 0}]
    ledger = SimpleNamespace(report=lambda job: ledger_rows)
    gateway = providers.ProviderGateway(ledger)
    calls, cancelled = [], lambda: False
    def underlying(owner, selected, request, **options):
        calls.append((owner, selected, request, options))
        return sentinel
    monkeypatch.setattr(providers.ProviderGateway, 'perform', underlying)
    with recorder.observing():
        assert gateway.perform(profile, proposal, approval=approval, operation_id='op1',
                               estimated_micros=0, cancelled=cancelled) is sentinel
    assert len(calls) == 1 and calls[0][:3] == (gateway, profile, proposal)
    assert calls[0][3]['approval'] is approval and calls[0][3]['cancelled'] is cancelled
    assert json.loads((tmp_path / 'ledger-1.json').read_bytes()) == ledger_rows
    assert providers.ProviderGateway.perform is underlying


@pytest.mark.parametrize('change', ['returned', 'unsent', 'wrong-error', 'wrong-type',
    'not-cancelled', 'completion-before-click', 'late', 'nan', 'boolean-time'])
def test_stop_never_relabels_completion_or_an_unconfirmed_failure(change):
    row = {'sent': True, 'status': 'ERROR', 'error_type': 'ProviderError',
           'error': proof.CANCEL_REASON, 'cancelled_observed': True,
           'sent_at': 10.0, 'finished': 12.0}
    assert proof.stop_confirmed(row, 11.0)
    if change == 'returned':
        row['status'] = 'RETURNED_ORIGINAL_BYTES'
    elif change == 'unsent':
        row['sent'] = False
    elif change == 'wrong-error':
        row['error'] = 'Provider returned HTTP 500; no automatic retry was made.'
    elif change == 'wrong-type':
        row['error_type'] = 'TimeoutError'
    elif change == 'not-cancelled':
        row['cancelled_observed'] = False
    elif change == 'completion-before-click':
        row['finished'] = 10.5
    elif change == 'late':
        row['finished'] = 42.0
    elif change == 'nan':
        row['finished'] = float('nan')
    else:
        row['sent_at'] = True
    assert not proof.stop_confirmed(row, 11.0)


def native_receipts(directory):
    sources = {
        'carr_library.research.local_answers': 'src/carr_library/research/local_answers.py',
        'carr_library.ui.research_answers': 'src/carr_library/ui/research_answers.py',
        'carr_library.ui.desktop_app': 'src/carr_library/ui/desktop_app.py',
    }
    for language in ('en', 'uk'):
        row = {'status': 'PASS', 'language': language, 'platform': 'Windows',
            'windows_native': 'PASS', 'model_transport': 'SYNTHETIC_NO_NETWORK',
            'actual_model': 'NOT_RUN_BY_THIS_PROBE', 'errors': [], 'checks': ['synthetic control'],
            'probe_sha256': sha256((ROOT / 'tests/ui/native_local_research_smoke.py').read_bytes()).hexdigest(),
            'source_sha256': {name: sha256((ROOT / path).read_bytes()).hexdigest()
                              for name, path in sources.items()},
            'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN'}
        (directory / ('native-' + language + '.json')).write_text(json.dumps(row), encoding='utf-8')


@pytest.mark.parametrize('change', ['missing', 'failed', 'foreign-source', 'foreign-probe',
    'actual-model', 'wrong-language', 'errors'])
def test_actual_model_stage_requires_both_exact_early_zero_model_native_receipts(tmp_path, change):
    native_receipts(tmp_path)
    assert set(proof.native_prerequisites(tmp_path)) == {'en', 'uk'}
    path = tmp_path / 'native-uk.json'
    row = json.loads(path.read_bytes())
    if change == 'missing':
        path.unlink()
    else:
        if change == 'failed':
            row['status'] = 'FAIL'
        elif change == 'foreign-source':
            row['source_sha256']['carr_library.providers'] = '0' * 64
        elif change == 'foreign-probe':
            row['probe_sha256'] = '0' * 64
        elif change == 'actual-model':
            row['model_transport'] = 'ACTUAL'
        elif change == 'wrong-language':
            row['language'] = 'en'
        else:
            row['errors'] = ['original failure']
        path.write_text(json.dumps(row), encoding='utf-8')
    with pytest.raises(ValueError):
        proof.native_prerequisites(tmp_path)


@pytest.mark.parametrize('outcome', ['response', 'error'])
def test_recording_failure_does_not_replace_original_transport_result(tmp_path, monkeypatch, outcome):
    recorder, raw, original = proof.OriginalCalls(tmp_path), body(), providers.ProviderError(proof.CANCEL_REASON)
    response, called = b'unchanged first result', []
    write_bytes, write_json = proof.first_bytes, proof.first_json
    def underlying(*args, **options):
        called.append(True)
        if outcome == 'error':
            raise original
        return response
    def broken_bytes(path, value, maximum):
        if path.name.startswith('response-'):
            raise OSError('Synthetic receipt storage failure.')
        return write_bytes(path, value, maximum)
    def broken_json(path, value, maximum=4 * 1024 * 1024):
        if outcome == 'error' and path.name.startswith('call-'):
            raise OSError('Synthetic receipt storage failure.')
        return write_json(path, value, maximum)
    monkeypatch.setattr(providers.DirectTransport, 'post', underlying)
    monkeypatch.setattr(proof, 'first_bytes', broken_bytes)
    monkeypatch.setattr(proof, 'first_json', broken_json)
    with recorder.observing():
        if outcome == 'error':
            with pytest.raises(providers.ProviderError) as failure:
                providers.DirectTransport().post(build_profile(), '/chat/completions', raw, {},
                                                 cancelled=lambda: True)
            assert failure.value is original
        else:
            assert providers.DirectTransport().post(
                build_profile(), '/chat/completions', raw, {}) is response
            assert recorder.calls[0]['original_response_retained'] is False
    assert called == [True] and recorder.violations
    assert recorder.active is None


def firewall_owner(directory):
    program = directory / 'llama-server.exe'
    value = {'schema': 'carr-native-research-firewall-owner/1',
        'name': 'RES11-qwen3-native-' + 'a' * 32, 'program': str(program),
        'server_sha256': proof.SERVER_SHA256, 'source_lock_sha256': proof.LOCK_SHA256}
    proof.first_json(directory / 'firewall-owned.json', value)
    proof.first_json(directory / 'actual-server-argv.json', {'command': [str(program)]})
    return value


@pytest.mark.parametrize('mutation', ['name', 'hash', 'lock', 'relative', 'argv', 'extra'])
def test_firewall_recovery_refuses_unrelated_receipts_before_any_mutation(tmp_path, monkeypatch, mutation):
    value = firewall_owner(tmp_path)
    if mutation == 'name':
        value['name'] = 'Unrelated existing rule'
    elif mutation == 'hash':
        value['server_sha256'] = '0' * 64
    elif mutation == 'lock':
        value['source_lock_sha256'] = '0' * 64
    elif mutation == 'relative':
        value['program'] = 'llama-server.exe'
    elif mutation == 'argv':
        (tmp_path / 'actual-server-argv.json').write_text('{"command":["another.exe"]}', encoding='utf-8')
    else:
        value['unrecognized'] = True
    (tmp_path / 'firewall-owned.json').write_text(json.dumps(value), encoding='utf-8')
    called = []
    monkeypatch.setattr(proof.NativeFirewall, 'operate', lambda *args: called.append(args))
    with pytest.raises(ValueError):
        proof.NativeFirewall.recover(tmp_path)
    assert called == []


def test_firewall_recovery_keeps_first_cleanup_and_runs_only_its_owned_fallback(tmp_path, monkeypatch):
    value, calls = firewall_owner(tmp_path), []
    def cleanup(owner, phase):
        calls.append((owner.name, str(owner.program), phase))
        return {'status': 'PASS', 'owned_program_quiescent': True}
    monkeypatch.setattr(proof.NativeFirewall, 'cleanup', cleanup)
    assert proof.NativeFirewall.recover(tmp_path)['status'] == 'PASS'
    assert calls == [(value['name'], value['program'], 'supervisor')]
    prior = {'status': 'PASS', 'name': value['name'], 'program': value['program'],
             'owned_program_quiescent': True}
    record = proof.first_json(tmp_path / 'firewall-cleanup-worker.json', prior)
    assert proof.NativeFirewall.recover(tmp_path)['status'] == 'ALREADY_RESTORED'
    assert len(calls) == 1
    assert sha256((tmp_path / record['file']).read_bytes()).hexdigest() == record['sha256']


@pytest.mark.parametrize('valid', [False, True])
def test_firewall_install_verifies_exact_executable_before_program_rule(tmp_path, monkeypatch, valid):
    raw, calls = b'synthetic inert executable identity', []
    program = tmp_path / 'llama-server.exe'
    program.write_bytes(raw)
    monkeypatch.setattr(proof, 'SERVER_BYTES', len(raw))
    monkeypatch.setattr(proof, 'SERVER_SHA256', sha256(raw).hexdigest() if valid else '0' * 64)
    def operation(owner, stage, phase='worker'):
        calls.append((stage, phase, owner.program))
        proof.first_json(tmp_path / 'firewall-before.json', {
            'status': 'PASS', 'programs': [str(program)], 'rules': [owner.name],
            'attempt_measurement': 'NOT_MEASURED'})
    monkeypatch.setattr(proof.NativeFirewall, 'operate', operation)
    firewall = proof.NativeFirewall(tmp_path, program)
    if valid:
        firewall.install()
        assert calls == [('install', 'worker', program)]
    else:
        with pytest.raises(ValueError, match='authenticated'):
            firewall.install()
        assert calls == []


@pytest.mark.parametrize('isolation_fails', [False, True])
def test_ordinary_controller_observer_blocks_native_spawn_until_firewall_pass(tmp_path, monkeypatch, isolation_fails):
    events = []
    process = SimpleNamespace(pid=12345, returncode=None, _carr_family_quiescent=False)
    process.poll = lambda: process.returncode
    command = [str(tmp_path / 'llama-server.exe'), '--model', 'synthetic-not-loaded']
    controller = SimpleNamespace(_command=lambda executable, root: command)
    def spawn(actual, **options):
        assert events == ['firewall-install']
        events.append('native-spawn')
        assert actual is command
        return process
    controller.start_owned_process = spawn
    def run(manifest, *, cancelled, on_ready, diagnostics):
        owned = controller.start_owned_process(command, cwd=tmp_path, env={})
        on_ready({'pid': owned.pid, 'model_alias': proof.MODEL,
            'endpoint': 'http://127.0.0.1:18089', 'source_lock_sha256': proof.LOCK_SHA256})
        while not cancelled():
            proof.sleep(.001)
        process.returncode, process._carr_family_quiescent = 0, True
        events.append('owned-family-quiet')
        diagnostics(b'Original synthetic controller diagnostic.')
        return {'status': 'STOPPED'}
    controller.run = run
    class Firewall:
        def __init__(self, directory, program):
            self.name, self.program = 'RES11-qwen3-native-' + 'b' * 32, program
        def install(self):
            events.append('firewall-install')
            if isolation_fails:
                raise ValueError('Synthetic native isolation refused.')
            proof.first_json(tmp_path / 'firewall-before.json', {'status': 'PASS'})
            proof.first_json(tmp_path / 'firewall-owned.json', {'status': 'owned'})
        def after(self):
            assert process._carr_family_quiescent
            events.append('firewall-after')
        def cleanup(self, phase):
            assert process._carr_family_quiescent and phase == 'worker'
            events.append('firewall-cleanup')
    monkeypatch.setattr(proof, 'NativeFirewall', Firewall)
    if isolation_fails:
        with pytest.raises(ValueError):
            with proof.OrdinaryServer(controller, tmp_path / 'manifest.json', tmp_path) as server:
                server.await_ready()
        assert events == ['firewall-install']
    else:
        with proof.OrdinaryServer(controller, tmp_path / 'manifest.json', tmp_path) as server:
            server.await_ready()
            assert server.ready_info['pid'] == process.pid
        assert events == ['firewall-install', 'native-spawn', 'owned-family-quiet',
                          'firewall-after', 'firewall-cleanup']
    assert controller.start_owned_process is spawn


@pytest.mark.parametrize('had_active_rule', [False, True])
def test_lost_firewall_owner_cannot_be_treated_as_unneeded_cleanup(tmp_path, monkeypatch, had_active_rule):
    called = []
    monkeypatch.setattr(proof.NativeFirewall, 'operate', lambda *args: called.append(args))
    if had_active_rule:
        proof.first_json(tmp_path / 'firewall-before.json', {'status': 'PASS'})
        with pytest.raises(ValueError, match='ownership receipt was lost'):
            proof.NativeFirewall.recover(tmp_path)
    else:
        assert proof.NativeFirewall.recover(tmp_path)['status'] == 'NOT_NEEDED'
    assert called == []


@pytest.mark.parametrize('spelling', [None, 'PSModulePath', 'PSMODULEPATH', 'psmodulepath'])
def test_legacy_child_replaces_inherited_pwsh_module_path_without_parent_mutation(tmp_path, spelling):
    inherited = {'SystemRoot': str(tmp_path), 'PATH': 'unchanged-path', 'Other': 'unchanged-value'}
    if spelling is not None:
        inherited[spelling] = 'C:\\Program Files\\PowerShell\\7\\Modules;C:\\Users\\inert\\PowerShell\\Modules'
    original = dict(inherited)
    executable, child, context = proof.legacy_powershell_environment(inherited)
    home = tmp_path / 'System32/WindowsPowerShell/v1.0'
    assert inherited == original
    assert executable == home / 'powershell.exe'
    assert child['PSModulePath'] == str(home / 'Modules')
    assert [name for name in child if name.casefold() == 'psmodulepath'] == ['PSModulePath']
    assert {name: value for name, value in child.items() if name != 'PSModulePath'} == {
        name: value for name, value in original.items() if name.casefold() != 'psmodulepath'}
    assert context['scope'] == 'HELPER_CHILD_ONLY'
    assert context['parent_environment_modified'] is False


def test_legacy_child_removes_all_case_variants_before_one_canonical_override(tmp_path):
    original = {'SYSTEMROOT': str(tmp_path), 'PSModulePath': 'first',
                'psmodulepath': 'second', 'PSMODULEPATH': 'third'}
    _, environment, context = proof.legacy_powershell_environment(original)
    assert [key for key in environment if key.casefold() == 'psmodulepath'] == ['PSModulePath']
    assert context['inherited_module_paths'] == {
        'PSModulePath': 'first', 'psmodulepath': 'second', 'PSMODULEPATH': 'third'}
    assert original['PSMODULEPATH'] == 'third'


@pytest.mark.parametrize('root', [None, 'relative-system-root', 'C:relative-system-root'])
def test_legacy_child_rejects_missing_or_relative_system_root_before_dispatch(root):
    environment = {} if root is None else {'SystemRoot': root}
    with pytest.raises(ValueError, match='absolute system root'):
        proof.legacy_powershell_environment(environment)


@pytest.mark.parametrize('stage,phase', [('install', 'worker'), ('after', 'worker'),
    ('cleanup', 'worker'), ('cleanup', 'supervisor')])
def test_every_firewall_helper_stage_uses_the_same_bound_environment(tmp_path, monkeypatch, stage, phase):
    monkeypatch.setenv('SystemRoot', str(tmp_path))
    monkeypatch.setenv('PSModulePath', 'C:\\Program Files\\PowerShell\\7\\Modules')
    inherited = dict(proof.os.environ)
    calls = []
    def run(command, **options):
        calls.append((command, options))
    monkeypatch.setattr(proof.subprocess, 'run', run)
    firewall = proof.NativeFirewall(tmp_path, tmp_path / 'llama-server.exe',
                                   'RES11-qwen3-native-' + 'a' * 32)
    firewall.operate(stage, phase)
    assert dict(proof.os.environ) == inherited
    assert len(calls) == 1
    command, options = calls[0]
    assert command == [str(tmp_path / 'System32/WindowsPowerShell/v1.0/powershell.exe'),
                       '-NoProfile', '-NonInteractive', '-Command', proof.FIREWALL_SCRIPT]
    assert options['check'] is True and options['timeout'] == proof.FIREWALL_SECONDS == 45
    assert options['stdin'] is proof.subprocess.DEVNULL
    assert options['env']['PSModulePath'] == str(tmp_path / 'System32/WindowsPowerShell/v1.0/Modules')
    assert options['env']['CARR_PROOF_FIREWALL_STAGE'] == stage
    assert options['env']['CARR_PROOF_FIREWALL_PHASE'] == phase
    receipt = proof.decode((tmp_path / ('firewall-helper-' + stage + '-' + phase + '.json')).read_bytes())
    assert receipt['inherited_module_paths'] == {
        name: value for name, value in inherited.items() if name.casefold() == 'psmodulepath'}


def test_module_bootstrap_retains_the_entire_original_hash_isolation_and_liveness_body():
    original = proof.FIREWALL_SCRIPT[len(proof.LEGACY_POWERSHELL_MODULES):]
    assert proof.FIREWALL_SCRIPT.startswith(proof.LEGACY_POWERSHELL_MODULES)
    reader = ("        $profiles = (Get-Content -LiteralPath (Join-Path $directory 'firewall-profiles-before.json') -Raw | ConvertFrom-Json)\n")
    assert original.count(reader) == 1
    restored = original.replace(reader, reader.replace(' = (', ' = @(', 1), 1)
    assert sha256(restored.encode('utf-8')).hexdigest() == '8fce01c85d8ff63e5e88e6b24e1fc6cc3282049d3218cb4eb7be36bb07d9d0f3'
    assert 'Import-Module -Name $res11ModuleManifest -PassThru -ErrorAction Stop' in proof.LEGACY_POWERSHELL_MODULES
    assert '$env:PSModulePath = $res11SystemModuleRoot' in proof.LEGACY_POWERSHELL_MODULES
    assert 'READ_ONLY_COMMAND_RESOLUTION' in proof.LEGACY_POWERSHELL_MODULES


def module_context(module_root):
    owners = {
        'Get-FileHash': 'Microsoft.PowerShell.Utility',
        'ConvertTo-Json': 'Microsoft.PowerShell.Utility',
        'ConvertFrom-Json': 'Microsoft.PowerShell.Utility',
        'Compare-Object': 'Microsoft.PowerShell.Utility',
        'Sort-Object': 'Microsoft.PowerShell.Utility',
        'Select-Object': 'Microsoft.PowerShell.Utility',
        'Get-Item': 'Microsoft.PowerShell.Management',
        'Get-Content': 'Microsoft.PowerShell.Management',
        'Test-Path': 'Microsoft.PowerShell.Management',
        'Join-Path': 'Microsoft.PowerShell.Management',
        'Get-CimInstance': 'CimCmdlets',
        'Get-NetFirewallProfile': 'NetSecurity',
        'Set-NetFirewallProfile': 'NetSecurity',
        'Get-NetFirewallRule': 'NetSecurity',
        'Get-NetFirewallApplicationFilter': 'NetSecurity',
        'New-NetFirewallRule': 'NetSecurity',
        'Remove-NetFirewallRule': 'NetSecurity',
    }
    return {'schema': 'carr-native-legacy-powershell-modules/1', 'status': 'MODULES_RESOLVED',
        'powershell_version': '5.1.26100.1', 'edition': 'Desktop',
        'powershell_home': str(module_root.parent), 'module_root': str(module_root),
        'effective_module_path': str(module_root), 'module_path_at_script_start': str(module_root),
        'proof_scope': 'READ_ONLY_COMMAND_RESOLUTION', 'firewall_operations': 0, 'model_calls': 0,
        'modules': [{'name': name, 'version': 'synthetic',
                     'module_base': str(module_root.parent if name in (
                         'Microsoft.PowerShell.Utility', 'Microsoft.PowerShell.Management')
                         else module_root / name),
                     'manifest': str(module_root / name / (name + '.psd1'))}
                    for name in ('Microsoft.PowerShell.Utility', 'Microsoft.PowerShell.Management',
                                 'CimCmdlets', 'NetSecurity')],
        'commands': [{'name': name, 'command_type': 'Function', 'module_name': owner,
                      'module_base': str(module_root.parent if owner in (
                          'Microsoft.PowerShell.Utility', 'Microsoft.PowerShell.Management')
                          else module_root / owner)} for name, owner in owners.items()]}


@pytest.mark.parametrize('outcome', ['complete', 'nonzero', 'timeout', 'wrong-root'])
def test_read_only_module_preflight_keeps_original_output_and_fails_before_weights(tmp_path, monkeypatch, outcome):
    monkeypatch.setenv('SystemRoot', str(tmp_path))
    monkeypatch.setenv('PSModulePath', 'C:\\Program Files\\PowerShell\\7\\Modules')
    calls = []
    module_root = tmp_path / 'System32/WindowsPowerShell/v1.0/Modules'
    observed = module_context(module_root)
    if outcome == 'wrong-root':
        observed['effective_module_path'] = 'unrelated-module-root'
    def run(command, **options):
        calls.append(command)
        assert command[-1].startswith(proof.LEGACY_POWERSHELL_MODULES)
        assert command[-1] != proof.FIREWALL_SCRIPT
        assert 'if ($stage -eq' not in command[-1]
        assert options['check'] is False and options['timeout'] == 45
        assert options['env']['PSModulePath'] == str(module_root)
        options['stdout'].write(b'First original helper stdout.\r\n')
        options['stderr'].write(b'First original helper stderr.\r\n')
        if outcome == 'timeout':
            raise proof.subprocess.TimeoutExpired(command, 45)
        if outcome != 'nonzero':
            Path(options['env']['CARR_PROOF_MODULE_RECEIPT']).write_bytes(
                (json.dumps(observed) + '\n').encode('utf-8'))
        return SimpleNamespace(returncode=1 if outcome == 'nonzero' else 0)
    monkeypatch.setattr(proof.subprocess, 'run', run)
    if outcome == 'complete':
        result = proof.legacy_module_preflight(tmp_path)
        assert result['resolved_modules'] == observed
        assert result['proof_scope'] == 'READ_ONLY_COMMAND_RESOLUTION'
        assert result['firewall_operations'] == result['model_calls'] == 0
        assert result['receipt_sha256'] == sha256((tmp_path / 'legacy-modules.json').read_bytes()).hexdigest()
    else:
        with pytest.raises((ValueError, proof.subprocess.TimeoutExpired)):
            proof.legacy_module_preflight(tmp_path)
    assert len(calls) == 1
    assert (tmp_path / 'legacy-modules-stdout.txt').read_bytes() == b'First original helper stdout.\r\n'
    assert (tmp_path / 'legacy-modules-stderr.txt').read_bytes() == b'First original helper stderr.\r\n'
    process = proof.decode((tmp_path / 'legacy-module-process.json').read_bytes())
    assert process['status'] == ('PASS' if outcome == 'complete' else 'FAIL')
    assert process['model_calls'] == process['firewall_operations'] == 0
    assert process['automatic_retry'] is False



@pytest.mark.skipif(proof.os.name != 'nt', reason='Requires the existing Windows PowerShell 5.1 helper')
def test_legacy_profile_reader_roundtrips_original_values_and_rejects_unbound_inventories(tmp_path):
    # Exact first-run original: blob 81c4c9ecc59927bfc046a17b777c47012b468212.
    original = (
        b"[\r\n"
        b"    {\r\n"
        b"        \"Name\":  \"Domain\",\r\n"
        b"        \"Enabled\":  \"True\"\r\n"
        b"    },\r\n"
        b"    {\r\n"
        b"        \"Name\":  \"Private\",\r\n"
        b"        \"Enabled\":  \"True\"\r\n"
        b"    },\r\n"
        b"    {\r\n"
        b"        \"Name\":  \"Public\",\r\n"
        b"        \"Enabled\":  \"True\"\r\n"
        b"    }\r\n"
        b"]\r\n"
    )
    assert len(original) == 219
    assert sha256(original).hexdigest() == '34242e760a27e97b53f3aef5cd5f5200b35665785784c839e274e4a70ebde177'
    valid = json.loads(original)
    mixed = [{'Name': 'Public', 'Enabled': 'False'},
             {'Name': 'Domain', 'Enabled': 'True'},
             {'Name': 'Private', 'Enabled': 'False'}]
    payloads = {'original': original, 'mixed': json.dumps(mixed).encode('utf-8')}
    invalid = {
        'missing': valid[:2],
        'duplicate': [valid[0], valid[0], valid[2]],
        'unknown': [valid[0], {'Name': 'Workgroup', 'Enabled': 'True'}, valid[2]],
        'invalid-enabled': [valid[0], {'Name': 'Private', 'Enabled': 'Unknown'}, valid[2]],
        'nested': [valid],
        'extra': valid + [{'Name': 'Domain', 'Enabled': 'True'}],
        'empty': [],
    }
    payloads.update({name: json.dumps(rows).encode('utf-8') for name, rows in invalid.items()})
    payloads['malformed'] = b'['
    for name, raw in payloads.items():
        directory = tmp_path / name
        directory.mkdir()
        (directory / 'firewall-profiles-before.json').write_bytes(raw)

    # Execute the exact saved-inventory reader and unchanged guard only.
    # No Get/Set/Remove-NetFirewall command is invoked by this regression.
    start = proof.FIREWALL_SCRIPT.index('        $profiles = (Get-Content ')
    end = proof.FIREWALL_SCRIPT.index('        $owned = ', start)
    reader = proof.FIREWALL_SCRIPT[start:end]
    old_assignment = reader.splitlines()[0].replace('$profiles = (', '$wrapped = @(', 1)
    names = ','.join("'" + name + "'" for name in payloads)
    script = proof.LEGACY_POWERSHELL_MODULES + r"""
$res11RoundtripRoot = $env:CARR_TEST_PROFILE_DIRECTORY
$directory = [IO.Path]::Combine($res11RoundtripRoot, 'original')
""" + old_assignment + r"""
$res11RoundtripRows = @()
foreach ($res11Case in @(""" + names + r""")) {
    $directory = [IO.Path]::Combine($res11RoundtripRoot, $res11Case)
    $res11Row = [ordered]@{
        case=$res11Case;status='REJECTED';count=0;names=@();enabled=@();error=$null
    }
    try {
""" + reader + r"""
        $res11Row.status = 'ACCEPTED'
        $res11Row.count = $profiles.Count
        $res11Row.names = @($profiles | ForEach-Object {[string]$_.Name})
        $res11Row.enabled = @($profiles | ForEach-Object {[string]$_.Enabled})
    } catch {
        $res11Row.error = $_.Exception.Message
    }
    $res11RoundtripRows += [pscustomobject]$res11Row
}
$res11Roundtrip = [ordered]@{
    old_outer_count=$wrapped.Count;old_inner_count=$wrapped[0].Count;
    rows=$res11RoundtripRows
}
[IO.File]::WriteAllText(
    [IO.Path]::Combine($res11RoundtripRoot, 'roundtrip.json'),
    ($res11Roundtrip | ConvertTo-Json -Depth 8),
    [Text.UTF8Encoding]::new($false))
"""
    executable, environment, _ = proof.legacy_powershell_environment(dict(proof.os.environ))
    environment['CARR_TEST_PROFILE_DIRECTORY'] = str(tmp_path)
    completed = proof.subprocess.run(
        [str(executable), '-NoProfile', '-NonInteractive', '-Command', script],
        env=environment, capture_output=True, timeout=45, check=False)
    assert completed.returncode == 0, completed.stderr.decode('utf-8', errors='replace')
    raw_report = (tmp_path / 'roundtrip.json').read_bytes()
    assert len(raw_report) <= 16384
    report = json.loads(raw_report)
    assert report['old_outer_count'] == 1
    assert report['old_inner_count'] == 3
    assert [row['case'] for row in report['rows']] == list(payloads)
    accepted = {'original': valid, 'mixed': mixed}
    for row in report['rows']:
        if row['case'] in accepted:
            expected = accepted[row['case']]
            assert row['status'] == 'ACCEPTED'
            assert row['count'] == 3
            assert row['names'] == [profile['Name'] for profile in expected]
            assert row['enabled'] == [profile['Enabled'] for profile in expected]
            assert row['error'] is None
        else:
            assert row['status'] == 'REJECTED'
            assert row['error']
            if row['case'] != 'malformed':
                assert row['error'] == 'Cannot restore an unbound original firewall profile inventory'

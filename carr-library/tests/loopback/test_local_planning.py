"""Actual local HTTP/gateway/ledger/CLI integration, with synthetic proposals.

The bound server is a test fixture, never an installed-model quality claim.
No request leaves loopback and no executable model is started.
"""
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
                                    ProviderGateway, ProviderProfile)


def cli(root, *arguments):
    # Preserve source versus installed-wheel origin selected by this test runner.
    import bootstrap
    import carr_library
    roots = dict.fromkeys(str(Path(module.__file__).resolve().parent.parent)
                          for module in (carr_library, bootstrap))
    env = dict(os.environ, PYTHONUTF8='1', PYTHONPATH=os.pathsep.join(roots))
    policy_file = Path(__file__).resolve().parents[2] / 'scripts/ci_check.py'
    # The CLI is a fresh interpreter: explicitly install the same numeric-only
    # test guard before importing the actual application. This is a Python
    # protocol fixture, not a claim about native executable network isolation.
    bootstrap = ("import sys,runpy; policy=sys.argv.pop(1); "
                 "namespace=runpy.run_path(policy); sys.argv.insert(1,'numeric-loopback'); "
                 "exec(namespace['NETWORK_POLICY']); "
                 "sys.argv[0]='carr_library'; runpy.run_module('carr_library',run_name='__main__')")
    return subprocess.run([sys.executable, '-B', '-c', bootstrap, str(policy_file), 'assistant',
        '--data-dir', str(root), *map(str, arguments)], env=env, cwd=root.parent,
        text=True, encoding='utf-8', capture_output=True, timeout=20)


@pytest.fixture
def planner_server():
    state = {'requests': [], 'status': 200, 'on_request': lambda: None,
             'plan': {'schema': 'carr-assistant-plan/1', 'summary': 'Synthetic local proposal',
                      'steps': [{'tool': 'library.create', 'arguments': {'name': 'Reviewed library'}}]}}
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers['Content-Length'])
            assert 0 < length <= 1024 * 1024
            state['requests'].append((self.path, json.loads(self.rfile.read(length))))
            state['on_request']()
            body = json.dumps({'choices': [{'message': {'content': json.dumps(state['plan'])}}]}).encode('utf-8')
            self.send_response(state['status'])
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A cancelled request may close its connection before reading.
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state['endpoint'] = f'http://127.0.0.1:{server.server_port}/v1'
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


@pytest.fixture
def configured(tmp_path, planner_server):
    app = LibraryApp(tmp_path / 'library')
    store = ProfileStore(app.root / 'api-connections.json')
    profile = ProviderProfile('chosen-local', 'Chosen local model', 'openai-compatible',
        planner_server['endpoint'], 'synthetic-protocol-model', ('llm',), local=True)
    store.save(profile)
    return app, store, profile


def propose(configured, instruction, scope, *, cancelled=lambda: False):
    app, store, profile = configured
    service = AssistantService(app)
    request = local_plan_request(instruction)
    approval = JobApproval(uuid4().hex, profile.fingerprint,
        (request.fingerprint(profile),), allow_loopback=True)
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'))
    return propose_local_plan(service, gateway, profile, instruction, scope, approval=approval,
        operation_id=uuid4().hex, cancelled=cancelled, profile_store=store)


def test_real_gateway_sends_only_the_selected_goal_and_never_submits_it(configured, planner_server, tmp_path):
    app, _, profile = configured
    selected = tmp_path / 'selected'
    selected.mkdir()
    (selected / 'private.txt').write_text('Never transmit this original source automatically.', encoding='utf-8')
    scope = Scope(input_roots=(selected,), allow_create=True)
    plan = propose(configured, 'Create one named library.', scope)
    assert plan.scope is scope and plan.steps[0].arguments == {'name': 'Reviewed library'}
    assert AssistantService(app).jobs() == () and app.workspaces() == ()
    route, payload = planner_server['requests'][0]
    assert route == '/v1/chat/completions' and payload['model'] == profile.model
    assert payload['stream'] is False
    assert type(payload['temperature']) is int and payload['temperature'] == 0
    assert payload['response_format'] == {'type': 'json_object'}
    assert set(payload) == {'model', 'messages', 'stream', 'response_format', 'temperature'}
    assert payload['messages'][0]['content'].endswith('{"instruction_lines": [[1, "Create one named library."]]}')
    assert 'Never transmit' not in json.dumps(payload) and str(selected) not in json.dumps(payload)
    service = AssistantService(app)
    result = service.run(service.submit(plan))
    assert result.status == 'complete'
    assert [row.name for row in app.workspaces()] == ['Reviewed library']
    assert len(planner_server['requests']) == 1


@pytest.mark.parametrize('change', [
    {'steps': [{'tool': 'shell.run', 'arguments': {'command': 'never execute'}}]},
    {'steps': [{'tool': 'library.list', 'arguments': {'delete': True}}]},
    {'scope': {'allow_create': True}},
    {'steps': [{'tool': 'library.create', 'arguments': {'name': 'Unapproved'}}]},
    {'steps': []},
])
def test_real_model_response_cannot_expand_scope(configured, planner_server, change):
    app, _, _ = configured
    planner_server['plan'] = {**planner_server['plan'], **change}
    with pytest.raises((ValueError, PermissionError)):
        propose(configured, 'List libraries.', Scope())
    assert AssistantService(app).jobs() == () and app.workspaces() == ()


def test_saved_profile_change_during_real_response_discards_proposal(configured, planner_server):
    app, store, profile = configured
    planner_server['on_request'] = lambda: store.save(replace(profile, model='edited-model'))
    with pytest.raises(PermissionError, match='profile changed'):
        propose(configured, 'Create a library.', Scope(allow_create=True))
    assert AssistantService(app).jobs() == () and app.workspaces() == ()


@pytest.mark.parametrize('when', ['before', 'during'])
def test_real_cancellation_does_not_create_an_approved_job(configured, planner_server, when):
    app, store, profile = configured
    instruction = 'Create a library.'
    request = local_plan_request(instruction)
    approval = JobApproval(uuid4().hex, profile.fingerprint,
        (request.fingerprint(profile),), allow_loopback=True)
    operation_id = uuid4().hex
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger)
    cancelled = Event()
    if when == 'before':
        cancelled.set()
    else:
        planner_server['on_request'] = cancelled.set

    # The shared gateway preserves its safe error and durable transmission
    # outcome; a later assistant cancellation must not erase uncertain state.
    message = 'cancelled before transmission' if when == 'before' else 'uncertain charge status'
    with pytest.raises(ProviderError, match=message):
        propose_local_plan(AssistantService(app), gateway, profile, instruction,
            Scope(allow_create=True), approval=approval, operation_id=operation_id,
            cancelled=cancelled.is_set, profile_store=store)
    assert len(planner_server['requests']) == int(when == 'during')
    recorded = ledger.report(approval.job_id)
    if when == 'before':
        assert recorded == []
    else:
        assert recorded == [{
            'id': operation_id, 'job': approval.job_id,
            'request_hash': request.fingerprint(profile), 'estimate_micros': 0,
            'state': 'uncertain', 'output_sha256': None,
        }]
        cancelled.clear()
        with pytest.raises(ProviderError, match='already recorded'):
            propose_local_plan(AssistantService(app), gateway, profile, instruction,
                Scope(allow_create=True), approval=approval, operation_id=operation_id,
                cancelled=cancelled.is_set, profile_store=store)
        assert len(planner_server['requests']) == 1
        assert ledger.report(approval.job_id) == recorded
    assert AssistantService(app).jobs() == () and app.workspaces() == ()


def test_real_cli_proposal_then_separate_explicit_review_and_run(configured, planner_server, tmp_path):
    app, _, profile = configured
    instructions = tmp_path / 'goal.txt'
    instructions.write_text('Create one named library.', encoding='utf-8')
    proposed = cli(app.root, '--instructions', instructions, '--allow-create', '--local-profile', profile.id)
    assert proposed.returncode == 0, proposed.stderr
    plan = json.loads(proposed.stdout)
    assert plan['scope']['allow_create'] is True and 'proposal only' in proposed.stderr
    assert app.workspaces() == () and AssistantService(app).jobs() == ()
    reviewed = tmp_path / 'reviewed-plan.json'
    reviewed.write_text(proposed.stdout, encoding='utf-8')
    wrong_scope = cli(app.root, '--instructions', reviewed, '--run')
    assert wrong_scope.returncode == 1 and 'permissions' in wrong_scope.stderr
    assert app.workspaces() == ()
    executed = cli(app.root, '--instructions', reviewed, '--allow-create', '--run')
    assert executed.returncode == 0, executed.stderr
    report = json.loads(executed.stdout)
    assert report['status'] == 'complete'
    assert [row.name for row in app.workspaces()] == ['Reviewed library']
    assert len(planner_server['requests']) == 1
    reopened = cli(app.root, '--resume', report['id'])
    assert reopened.returncode == 0 and json.loads(reopened.stdout)['status'] == 'complete'


def test_cli_cannot_request_and_execute_model_plan_in_one_invocation(configured, planner_server, tmp_path):
    app, _, profile = configured
    instructions = tmp_path / 'goal.txt'
    instructions.write_text('Create a library.', encoding='utf-8')
    result = cli(app.root, '--instructions', instructions, '--local-profile', profile.id, '--run')
    assert result.returncode == 2 and not result.stdout and 'cannot combine' in result.stderr
    assert planner_server['requests'] == [] and app.workspaces() == ()


def test_cli_provider_failure_returns_no_executable_plan(configured, planner_server, tmp_path):
    app, _, profile = configured
    planner_server['status'] = 503
    instructions = tmp_path / 'goal.txt'
    instructions.write_text('List libraries.', encoding='utf-8')
    result = cli(app.root, '--instructions', instructions, '--local-profile', profile.id)
    assert result.returncode == 1 and not result.stdout and 'did not complete' in result.stderr
    assert AssistantService(app).jobs() == () and app.workspaces() == ()


def test_cli_profile_listing_contacts_no_service(configured, planner_server):
    app, _, profile = configured
    result = cli(app.root, '--list-local-profiles')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {'id': profile.id, 'name': profile.name, 'endpoint': profile.endpoint, 'model': profile.model}]
    assert not planner_server['requests']


def test_cli_expired_explicit_execution_is_not_reported_as_success(configured, planner_server, tmp_path):
    app, _, _ = configured
    instructions = tmp_path / 'guided.txt'
    instructions.write_text('Create library "Must remain uncreated"', encoding='utf-8')
    result = cli(app.root, '--instructions', instructions, '--allow-create',
                 '--max-seconds', '0.000000000001', '--run')
    assert result.returncode == 130, result.stderr
    report = json.loads(result.stdout)
    assert report['status'] == 'paused' and report['completed'] == 0
    assert not app.workspaces() and not planner_server['requests']
    reviewed = cli(app.root, '--resume', report['id'])
    assert reviewed.returncode == 0 and json.loads(reviewed.stdout)['status'] == 'paused'
    forbidden_override = cli(app.root, '--resume', report['id'], '--max-seconds', '3600', '--run')
    assert forbidden_override.returncode == 2 and 'original approved scope' in forbidden_override.stderr


def test_real_audio_handoff_review_managed_reopen_and_render(configured, planner_server, tmp_path):
    """Actual HTTP, durable job, Studio and shared renderer; only the model is synthetic."""
    from hashlib import sha256
    import math
    import shutil
    import struct
    import wave
    from carr_library.assistant import Plan, Step
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.engines import FliteEngine, VoiceRegistry
    from carr_library.audio.ffmpeg import wav_info
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.production import parse_script, render_project
    from carr_library.ui.audio_studio import StudioController

    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if binary is None:
        pytest.skip('Requires an installed FFmpeg executable.')
    binary = Path(binary).resolve(strict=True)
    registry = VoiceRegistry((FliteEngine(binary),))
    voices = registry.voices()
    if not voices:
        pytest.skip('Requires an FFmpeg build with installed Flite voices.')
    voice = voices[0].id
    app, store, profile = configured
    output = tmp_path / 'approved-output'
    output.mkdir()
    original = tmp_path / 'original-script.txt'
    source = ('[output format=wav sample_rate=8000 stems=false disk_budget_mb=256]\n'
              f'[role Narrator voice={voice} language=en]\n'
              f'[role Actor voice={voices[-1].id} language=en pan=left]\n'
              'Narrator: First line.\n[pause 0.125]\n'
              '[delivery profile=dry tempo=1.02]\nActor: Second line.')
    original.write_bytes(source.encode('utf-8'))
    original_hash = sha256(original.read_bytes()).hexdigest()
    scope = Scope(output_root=output, max_bytes=256 * 1024 ** 2)
    manual = parse_script(source, title='Reviewed scene', voice=voice, language='en')
    planner_server['plan'] = {
        'schema': 'carr-assistant-plan/1', 'summary': 'Prepare an editable scene',
        'steps': [{'tool': 'audio.plan', 'arguments': {'script': manual.to_dict()}}]}
    producer = LocalProduction(app.root, registry=registry, ffmpeg=binary)
    assert producer.renderer is render_project
    service = AssistantService(app, production=producer)
    instruction = 'Prepare a detached English audio scene.'
    request = local_plan_request(instruction)
    approval = JobApproval(uuid4().hex, profile.fingerprint,
        (request.fingerprint(profile),), allow_loopback=True)
    ledger = BudgetLedger(app.root / 'api-operations.sqlite')
    draft = propose_local_plan(service, ProviderGateway(ledger), profile, instruction,
        scope, approval=approval, operation_id=uuid4().hex, profile_store=store)
    assert service.store.identities() == () and not list(output.iterdir())
    reviewed = service.review(draft)
    assert service.store.identities() == () and not list(output.iterdir())
    identity = service.submit(reviewed)
    restarted = AssistantService(app, production=producer)
    assert restarted.run(identity).status == 'complete'
    capture = studio_results(restarted.get(identity))
    row = current_studio_result(restarted, capture, 0)
    assert row['rendered'] is False
    plan = ProductionPlan.from_dict(row['production_plan'])
    assert plan == manual and not list(output.iterdir())

    studio = StudioController.from_production_plan(app.root, plan,
        studio_defaults=row.get('studio_defaults'))
    document = studio.save_in_library()
    assert studio.plan() == plan and not list(studio.output_dir.iterdir())
    reopened = StudioController(private_root=app.root, registry=registry,
                                ffmpeg=binary).open(document)
    assert reopened.plan() == manual and reopened.renderer is None
    with pytest.raises(InterruptedError):
        reopened.render(cancelled=lambda: True)
    assert not list(reopened.output_dir.iterdir())

    # Both execution modes use the unmodified shared production renderer.
    approved = restarted.review(Plan(scope, (Step('audio.produce',
                                                  {'script': plan.to_dict()}),)))
    assert not list(output.iterdir())
    report = restarted.run(restarted.submit(approved))
    assert report.status == 'complete', report
    direct = report.results[0]
    rendered = reopened.render()
    assert rendered['status'] == 'complete'
    a, b = wav_info(direct['output']), wav_info(rendered['output'])
    assert a.frames == b.frames and a.rate == b.rate == 8000 and a.channels == b.channels == 2
    assert a.frames > 1000
    assert 'First line.' in Path(rendered['subtitles']).read_text('utf-8')
    initial_master = Path(rendered['output'])
    initial_hash = sha256(initial_master.read_bytes()).hexdigest()

    # Real asset import through the existing clip editor, never direct agent access.
    source_wav = tmp_path / 'synthetic-ambience.wav'
    with wave.open(str(source_wav), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', int(2000 * math.sin(i*2*math.pi*220/8000)))
                                    for i in range(8000)))
    asset_hash = sha256(source_wav.read_bytes()).hexdigest()
    editor = reopened.clip_editor(reopened.clip_snapshot())
    values = {'start': 0.0, 'duration': 0.5, 'gain_db': -12.0, 'track': 'ambience'}
    request = {'action': 'add', 'scene_id': plan.scenes[0].id, 'values': values,
               'source': str(tmp_path / 'missing.wav')}
    with pytest.raises((OSError, ValueError)):
        reopened.prepare_clip_edit(editor, request)
    assert reopened.plan() == manual
    request['source'] = str(source_wav)
    candidate = reopened.prepare_clip_edit(editor, request)
    assert reopened.plan() == manual
    reopened.accept_clip_edit(candidate)
    edited = reopened.plan()
    assert edited != manual and len(edited.scenes[0].clips) == 1
    assert edited.scenes[0].events == manual.scenes[0].events
    reopened.save()
    latest = StudioController(private_root=app.root, registry=registry,
                              ffmpeg=binary).open(document)
    assert latest.plan() == edited
    with pytest.raises(ValueError, match='import its local assets'):
        restarted.review(Plan(scope, (Step('audio.produce', {'script': edited.to_dict()}),)))
    final = latest.render()
    assert final['status'] == 'complete' and Path(final['output']) != initial_master
    assert sha256(initial_master.read_bytes()).hexdigest() == initial_hash
    assert wav_info(final['output']).frames >= b.frames
    assert current_studio_result(restarted, capture, 0) == row
    assert sha256(source_wav.read_bytes()).hexdigest() == asset_hash
    assert sha256(original.read_bytes()).hexdigest() == original_hash
    assert len(planner_server['requests']) == 1
    records = ledger.report(approval.job_id)
    assert len(records) == 1 and records[0]['state'] == 'complete'
    assert records[0]['estimate_micros'] == 0


@pytest.mark.parametrize('cancel_wait', [False, True])
def test_real_quiet_local_response_stays_cancellable(configured, planner_server, cancel_wait):
    """The actual loopback socket waits for first bytes, not another POST."""
    app, _, _ = configured
    entered, release, cancelled, done = Event(), Event(), Event(), Event()
    observed = []

    def quiet_server():
        entered.set()
        release.wait(10)

    def plan():
        try:
            observed.append(propose(configured, 'Create one named library.',
                                    Scope(allow_create=True), cancelled=cancelled.is_set))
        except Exception as exc:
            observed.append(exc)
        finally:
            done.set()

    planner_server['on_request'] = quiet_server
    worker = Thread(target=plan, daemon=True)
    worker.start()
    try:
        assert entered.wait(5)
        if cancel_wait:
            cancelled.set()
            # Do not let the server send even its first response bytes yet.
            # The worker must stop while the server is still quiet.
            assert done.wait(2), 'Local wait ignored cancellation before response headers.'
        else:
            assert not done.wait(0.35)
            release.set()
            assert done.wait(5)
        assert len(planner_server['requests']) == 1
        assert AssistantService(app).jobs() == () and app.workspaces() == ()
        assert len(observed) == 1
        if cancel_wait:
            assert isinstance(observed[0], ProviderError)
            assert 'uncertain charge status' in str(observed[0])
        else:
            assert observed[0].steps[0].arguments == {'name': 'Reviewed library'}
    finally:
        release.set()
        cancelled.set()
        worker.join(5)

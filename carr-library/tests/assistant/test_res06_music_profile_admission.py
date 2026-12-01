"""Direct production must preflight saved music authority before queue publication.

The profile-store boundary is controlled; no model, device or renderer is started.
"""
from types import SimpleNamespace

import pytest
from carr_library import runtime_settings
from carr_library.assistant import production
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.audio.production import parse_script

REF = 'profiles/' + 'a' * 32 + '.json'
OTHER = 'profiles/' + 'b' * 32 + '.json'
ENGINES = ('musicgen', 'ace-step', 'fluidsynth')
BUDGET = 8 * 1024**2


@pytest.fixture
def context(tmp_path, monkeypatch):
    root, output = tmp_path / 'private', tmp_path / 'output'
    root.mkdir()
    output.mkdir()
    original = tmp_path / 'original.txt'
    original.write_text('The original remains unchanged.', encoding='utf-8')
    initial = original.read_bytes()
    c = SimpleNamespace(root=root, output=output, original=original, initial=initial,
                        calls=[], constructed=[], stopped=False, failure=None)

    class Store:
        def __init__(self, path):
            assert path == root
            c.constructed.append(path)

        def music_manifest(self, reference, engine, *, cancelled):
            assert not cancelled()
            c.calls.append((reference, engine))
            if c.failure == 'cancel':
                c.stopped = True
            elif c.failure is not None:
                raise ValueError('Music profile ' + c.failure)
            return object()  # The real renderer independently verifies model bytes.

    def forbidden(*args, **kwargs):
        pytest.fail('A review or queue admission must not render or enumerate speech.')

    monkeypatch.setattr(runtime_settings, 'EngineProfileStore', Store)
    monkeypatch.setattr(production, 'render_project', forbidden)
    adapter = production.LocalProduction(root)
    monkeypatch.setattr(adapter, '_registry', forbidden)
    c.adapter = adapter
    c.service = AssistantService(SimpleNamespace(root=root), production=adapter,
        validation_cancelled=lambda: c.stopped)
    c.scope = Scope(output_root=output, max_bytes=BUDGET)
    return c


def args_for(engine, form, *, reference=REF, scenes=1, second_reference=None):
    def cue(ref):
        return '[music engine=' + engine + ' model_manifest=' + ref + ']\n[pause 0.1]'
    script = cue(reference)
    for i in range(1, scenes):
        script += '\n# Scene ' + str(i + 1) + '\n' + cue(second_reference or reference)
    return ({'text': script, 'input_kind': 'script'} if form == 'text' else
            {'script': parse_script(script).to_dict()})


def no_publication(c):
    assert c.service.store.identities() == ()
    assert not list(c.output.iterdir())
    assert c.original.read_bytes() == c.initial


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('stage', ['review', 'submit'])
@pytest.mark.parametrize('failure', ['missing', 'disabled', 'wrong engine', 'changed bytes'])
def test_unavailable_music_profile_cannot_be_reviewed_or_queued(context, engine, form, stage, failure):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(engine, form)),))
    before = draft.to_dict()
    c.failure = failure
    with pytest.raises(ValueError, match='Music profile'):
        (c.service.review if stage == 'review' else c.service.submit)(draft)
    assert c.calls == [(REF, engine)]
    assert draft.to_dict() == before
    no_publication(c)


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('failure', ['missing', 'disabled', 'wrong engine', 'changed bytes'])
def test_profile_changed_after_review_cannot_enter_queue(context, engine, form, failure):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(engine, form)),))
    approved = c.service.review(draft)
    assert approved.digest == draft.digest and c.calls == [(REF, engine)]
    c.failure = failure
    with pytest.raises(ValueError, match='Music profile'):
        c.service.submit(approved)
    assert c.calls == [(REF, engine)] * 2
    no_publication(c)


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('scenes, second', [(1, None), (3, None), (3, OTHER)])
def test_valid_music_is_checked_once_per_identity_per_boundary(context, engine, form, scenes, second):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(engine, form, scenes=scenes, second_reference=second)),))
    approved = c.service.review(draft)
    expected = [(REF, engine)] + ([(OTHER, engine)] if second else [])
    assert c.calls == expected
    no_publication(c)
    identity = c.service.submit(approved)
    assert c.calls == expected * 2
    assert len(c.constructed) == 2
    record = c.service.store.load(identity)
    assert record['status'] == 'queued' and record['plan_sha256'] == approved.digest
    assert not list(c.output.iterdir()) and c.original.read_bytes() == c.initial


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
def test_editable_plan_can_keep_uninstalled_music_reference(context, engine, form):
    c = context
    c.failure = 'missing'
    draft = Plan(c.scope, (Step('audio.plan', args_for(engine, form)),))
    approved = c.service.review(draft)
    identity = c.service.submit(approved)
    assert c.service.store.load(identity)['plan_sha256'] == approved.digest
    assert not c.calls and not c.constructed and not list(c.output.iterdir())


@pytest.mark.parametrize('stage', ['review', 'submit'])
@pytest.mark.parametrize('engine', ENGINES)
def test_cancellation_after_first_profile_stops_before_second(context, stage, engine):
    c = context
    c.failure = 'cancel'
    draft = Plan(c.scope, (Step('audio.produce', args_for(engine, 'text', scenes=2, second_reference=OTHER)),))
    with pytest.raises(InterruptedError):
        (c.service.review if stage == 'review' else c.service.submit)(draft)
    assert c.calls == [(REF, engine)]
    no_publication(c)


@pytest.mark.parametrize('script', ['[pause 0.1]', '[music mood=calm]\n[pause 0.1]'])
def test_voice_free_procedural_production_never_loads_profile_store(context, script):
    c = context
    c.failure = 'missing'
    plan = Plan(c.scope, (Step('audio.produce', {'text': script, 'input_kind': 'script'}),))
    approved = c.service.review(plan)
    identity = c.service.submit(approved)
    assert c.service.store.load(identity)['status'] == 'queued'
    assert not c.calls and not c.constructed and not list(c.output.iterdir())


def test_explicit_custom_renderer_keeps_its_own_music_admission(context):
    c = context
    def custom(*args, **kwargs):
        pytest.fail('Review and submission cannot call custom renderer.')
    adapter = production.LocalProduction(c.root, renderer=custom)
    service = AssistantService(SimpleNamespace(root=c.root), production=adapter)
    draft = Plan(c.scope, (Step('audio.produce', args_for('fluidsynth', 'typed')),))
    approved = service.review(draft)
    assert service.store.load(service.submit(approved))['status'] == 'queued'
    assert not c.calls and not c.constructed


@pytest.mark.parametrize('engine', ENGINES)
@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('scenario', ['missing', 'disabled', 'wrong engine', 'changed bytes',
    'valid-direct', 'valid-editable', 'decline', 'invalid-json'])
def test_loopback_music_proposal_has_no_execution_authority(context, engine, form, scenario):
    """Real HTTP and ledger, synthetic LLM and controlled profile authority."""
    import json
    import socket
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile

    c = context
    args = args_for(engine, form)
    tool = 'audio.plan' if scenario == 'valid-editable' else 'audio.produce'
    doc = {'schema': 'carr-assistant-plan/1', 'summary': 'Review music',
           'steps': [{'tool': tool, 'arguments': args}]}
    content = '{broken JSON' if scenario == 'invalid-json' else json.dumps(doc)
    response = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0,
        'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': content}}]}).encode()
    wire = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            wire.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    rejected = scenario in ('missing', 'disabled', 'wrong engine', 'changed bytes')
    c.failure = scenario if rejected else ('missing' if scenario == 'valid-editable' else None)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        original_dns = socket.getaddrinfo

        def loopback_only(host, *args, **kwargs):
            assert host == '127.0.0.1', 'Network egress forbidden in this test.'
            return original_dns(host, *args, **kwargs)

        socket.getaddrinfo = loopback_only
        try:
            profile = ProviderProfile('fixture', 'Loopback fixture', 'openai-compatible',
                f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
            ledger = BudgetLedger(c.root / 'api-operations.sqlite')
            gateway = ProviderGateway(ledger)
            goal = 'Prepare a local music proposal for manual review.'
            approval = JobApproval('music-review', profile.fingerprint,
                (local_plan_request(goal).fingerprint(profile),), allow_loopback=True)
            if rejected or scenario == 'invalid-json':
                with pytest.raises(ValueError):
                    propose_local_plan(c.service, gateway, profile, goal, c.scope,
                        approval=approval, operation_id='music-review')
                assert c.calls == ([(REF, engine)] if rejected else [])
                no_publication(c)
            else:
                reviewed = propose_local_plan(c.service, gateway, profile, goal, c.scope,
                    approval=approval, operation_id='music-review')
                assert reviewed.steps[0].tool == tool
                no_publication(c)
                if scenario != 'decline':
                    identity = c.service.submit(reviewed)
                    assert c.service.store.load(identity)['plan_sha256'] == reviewed.digest
                else:
                    no_publication(c)
                assert c.calls == ([] if scenario == 'valid-editable' else
                    [(REF, engine)] * (1 if scenario == 'decline' else 2))
            assert len(wire) == 1 and wire[0][0] == '/v1/chat/completions'
            assert wire[0][1]['model'] == 'fixture-model' and wire[0][1]['stream'] is False
            assert ledger.report('music-review')[0]['estimate_micros'] == 0
            assert not list(c.output.iterdir()) and c.original.read_bytes() == c.initial
        finally:
            socket.getaddrinfo = original_dns
            server.shutdown()
            thread.join(timeout=3)

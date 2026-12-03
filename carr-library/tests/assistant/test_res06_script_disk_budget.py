"""Assistant scope must never enlarge an explicit production disk ceiling.

Uses the real parsers, typed models and pure Studio reconstruction. Formats are
configuration values here, not real codec or audio quality qualifications.
"""
from dataclasses import replace
import json
from hashlib import sha256

import pytest
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.audio.models import FORMATS, ProductionPlan
from carr_library.audio.production import parse_script, plan_narration, save_plan, load_plan
from carr_library.audio.studio_document import reconstruct_studio_settings

MIB = 1024 ** 2
VOICE = 'fixture:actor'
TITLE = 'Сцена / Scene'
MATERIALS = [
    '[pause 0.1]',
    '[role Actor pan=left]\n[delivery profile=dry tempo=1.02]\nActor: Hello.\n'
    '[language uk]\nNarrator: Привіт.\n[pause 0.25]',
    '# First\n[music mood=calm gain=0.1 seed=7]\nNarrator: Hello.\n'
    '# Second\n[music off]\n[pause 0.1]\nNarrator: Again.',
    '[clip rain.wav id=rain-bed start=0 duration=1 gain_db=-18 track=ambience]\n'
    '[take retained.wav]\nNarrator: Recorded line.\n[sound door.wav]\n[pause 0.2]',
]
CAPS = [(1, 1), (1, 8), (8, 1), (8, 8), (8, 32), (32768, 65536)]


def proposal(scope, arguments):
    raw = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Review a local scene',
                      'steps': [{'tool': 'audio.plan', 'arguments': arguments}]}, ensure_ascii=False)
    return parse_local_proposal(raw, scope).steps[0].arguments


@pytest.mark.parametrize('material', MATERIALS, ids=['pause', 'speech', 'music', 'retained-assets'])
@pytest.mark.parametrize('declared,scope_mb', CAPS)
@pytest.mark.parametrize('fmt', FORMATS)
def test_script_text_and_typed_plan_share_tighter_budget(tmp_path, material, declared, scope_mb, fmt):
    root = tmp_path / 'private'
    root.mkdir()
    source = tmp_path / 'source.txt'
    script = f'[output format=wav sample_rate=24000 stems=true disk_budget_mb={declared}]\n' + material
    source.write_bytes(script.encode('utf-8'))
    original = source.read_bytes()
    scope = Scope(max_bytes=scope_mb * MIB)
    adapter = LocalProduction(root)
    manual = parse_script(script, title=TITLE, voice=VOICE, language='en')
    expected = replace(manual, output_format=fmt, disk_budget_bytes=min(declared, scope_mb)*MIB)
    text_args = proposal(scope, dict(text=script, input_kind='script', title=TITLE,
                                     voice_ids=[VOICE], language='en', format=fmt))
    typed_args = proposal(scope, {'script': manual.to_dict(), 'format': fmt})
    text_plan, defaults = adapter.plan_for_studio(text_args, max_bytes=scope.max_bytes)
    typed_plan, typed_defaults = adapter.plan_for_studio(typed_args, max_bytes=scope.max_bytes)
    assert text_plan == typed_plan == expected
    assert defaults == {'voice': VOICE, 'language': 'en'} and typed_defaults is None
    for plan, known in ((text_plan, defaults), (typed_plan, typed_defaults)):
        voice, language, settings = reconstruct_studio_settings(plan, studio_defaults=known)
        rebuilt = replace(parse_script(script, title=TITLE, voice=voice, language=language), **settings)
        assert rebuilt == expected
    saved = tmp_path / 'plan.json'
    save_plan(text_plan, saved)
    before = sha256(saved.read_bytes()).hexdigest()
    reopened = load_plan(saved)
    assert reopened == expected and ProductionPlan.from_dict(reopened.to_dict()) == expected
    assert sha256(saved.read_bytes()).hexdigest() == before
    assert source.read_bytes() == original and manual.disk_budget_bytes == declared * MIB
    assert typed_args['script'] == json.loads(json.dumps(manual.to_dict())) and not list(root.iterdir())


@pytest.mark.parametrize('kind', ['script', 'narration'])
@pytest.mark.parametrize('scope_mb', [1, 32768, 65536])
@pytest.mark.parametrize('literal', [False, True])
def test_default_budget_and_literal_directive(tmp_path, kind, scope_mb, literal):
    if kind == 'script' and literal:
        script = '[output disk_budget_mb=2]\n[pause 0.1]'
    elif kind == 'script':
        script = '[pause 0.1]'
    elif literal:
        script = '[output disk_budget_mb=2]\r\nLiteral narration.\fПривіт.'
    else:
        script = 'Literal narration.\fПривіт.'
    parser = parse_script if kind == 'script' else plan_narration
    manual = parser(script, title=TITLE, voice=VOICE, language='en')
    expected = replace(manual, disk_budget_bytes=min(manual.disk_budget_bytes, scope_mb*MIB))
    adapter = LocalProduction(tmp_path)
    args = dict(text=script, input_kind=kind, title=TITLE, voice_ids=[VOICE], language='en')
    text_plan = adapter.plan(args, max_bytes=scope_mb*MIB)
    typed_plan = adapter.plan({'script': manual.to_dict()}, max_bytes=scope_mb*MIB)
    assert text_plan == typed_plan == expected
    assert text_plan.original_script == script
    if kind == 'narration' and literal:
        assert manual.disk_budget_bytes != 2*MIB
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('form', ['text', 'typed'])
@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('scope_mb', [1, 2, 8])
@pytest.mark.parametrize('decision', ['decline', 'approve'])
def test_loopback_review_budget_survives_queue_and_dispatch(tmp_path, monkeypatch, form, tool, scope_mb, decision):
    """Real loopback, ledger and files; controlled renderer, no model inference."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from pathlib import Path
    import socket
    from threading import Thread
    from types import SimpleNamespace
    import wave
    from carr_library.assistant import production as bridge
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.assistant.service import AssistantService
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile

    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    script = '[output disk_budget_mb=2 sample_rate=24000 stems=false]\n[pause 0.1]'
    original = tmp_path / 'source.txt'
    original.write_bytes(script.encode('utf-8'))
    before = original.read_bytes()
    manual = parse_script(script, title=TITLE, voice=VOICE, language='en')
    expected = replace(manual, disk_budget_bytes=min(scope_mb, 2)*MIB)
    calls = []

    def renderer(plan, folder, **kwargs):
        assert decision == 'approve' and tool == 'audio.produce'
        assert plan == expected and kwargs['engine'] is None
        calls.append(plan)
        folder.mkdir()
        master = folder / 'master.wav'
        with wave.open(str(master), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * 2400)
        data = master.read_bytes()
        return {'status': 'complete', 'output': str(master), 'files': [
            {'name': master.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}]}

    monkeypatch.setattr(bridge, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    adapter = LocalProduction(private, renderer=renderer)
    app = SimpleNamespace(root=private)
    service = AssistantService(app, production=adapter)
    scope = Scope(output_root=output, max_bytes=scope_mb*MIB)
    args = (dict(text=script, input_kind='script', title=TITLE, voice_ids=[VOICE], language='en')
            if form == 'text' else {'script': manual.to_dict()})
    doc = {'schema': 'carr-assistant-plan/1', 'summary': 'Review the bounded scene',
           'steps': [{'tool': tool, 'arguments': args}]}
    response = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0,
        'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': json.dumps(doc)}}]}).encode()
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

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        original_dns = socket.getaddrinfo

        def loopback_only(host, *args, **kwargs):
            assert host == '127.0.0.1'
            return original_dns(host, *args, **kwargs)

        try:
            with monkeypatch.context() as patch:
                patch.setattr(socket, 'getaddrinfo', loopback_only)
                profile = ProviderProfile('fixture', 'Loopback fixture', 'openai-compatible',
                    f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
                ledger = BudgetLedger(private / 'api-operations.sqlite')
                gateway = ProviderGateway(ledger)
                goal = 'Prepare a bounded local scene for review.'
                approval = JobApproval('budget-review', profile.fingerprint,
                    (local_plan_request(goal).fingerprint(profile),), allow_loopback=True)
                reviewed = propose_local_plan(service, gateway, profile, goal, scope,
                    approval=approval, operation_id='budget-review')
        finally:
            server.shutdown()
            thread.join(timeout=3)
    assert len(wire) == 1 and wire[0][0] == '/v1/chat/completions'
    assert wire[0][1]['model'] == 'fixture-model' and wire[0][1]['stream'] is False
    assert ledger.report('budget-review')[0]['estimate_micros'] == 0
    assert service.store.identities() == () and not calls and not list(output.iterdir())
    actual = adapter.plan(reviewed.steps[0].arguments, max_bytes=reviewed.scope.max_bytes)
    assert actual == expected
    if decision == 'approve':
        identity = service.submit(reviewed)
        assert not calls and not list(output.iterdir())
        reopened = AssistantService(app, production=adapter)
        assert reopened.store.load(identity)['plan_sha256'] == reviewed.digest
        report = reopened.run(identity)
        assert report.status == 'complete', report.message
        if tool == 'audio.plan':
            rows = studio_results(reopened.get(identity))
            row = current_studio_result(reopened, rows, 0)
            assert row['rendered'] is False
            result = ProductionPlan.from_dict(row['production_plan'])
            assert result == expected and not calls and not list(output.iterdir())
            voice, language, settings = reconstruct_studio_settings(result, studio_defaults=row.get('studio_defaults'))
            assert replace(parse_script(script, title=TITLE, voice=voice, language=language), **settings) == expected
        else:
            assert calls == [expected]
            master = Path(report.results[0]['output'])
            with wave.open(str(master), 'rb') as stream:
                assert stream.getnframes() == 2400 and stream.getframerate() == 24000
        assert reopened.run(identity).status == 'complete'
        assert len(calls) == (tool == 'audio.produce')
    else:
        assert service.store.identities() == () and not calls and not list(output.iterdir())
    assert original.read_bytes() == before

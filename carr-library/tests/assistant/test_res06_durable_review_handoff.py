"""Durable assistant review/run/reopen using the ordinary JobStore and executor.

No network, voice inference, native window or external audio files are needed.
The catalogue and renderer are intentionally synthetic; no renderer may run.
"""
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest
from carr_library.assistant import service as service_module
from carr_library.assistant import state as state_module
from carr_library.assistant.llm import parse_local_proposal
from carr_library.assistant.models import Scope
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


SOURCE = ('[role Narrator voice=explicit:narrator language=en]\r\n'
          'Narrator: Hello.\r\n[pause 1.5]\r\nAlice: Привіт.\r\n'
          '[role Bob pan=left]\r\nBob: Test.')
VOICE = 'fixture:voice'
BUDGET = 8 * 1024 ** 2


class Catalogue:
    languages = ('uk', 'en')

    def voices(self, *, cancelled=lambda: False):
        return (SimpleNamespace(id=VOICE, languages=self.languages, available=True),)


@pytest.fixture
def context(tmp_path, monkeypatch):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    source = tmp_path / 'source.txt'
    source.write_bytes(SOURCE.encode('utf-8'))
    scope = Scope(output_root=output, max_bytes=BUDGET)
    catalogue = Catalogue()

    def forbidden(*args, **kwargs):
        pytest.fail('A reviewed plan or detached copy must not render.')

    production = LocalProduction(root, registry=catalogue, renderer=forbidden)
    dispatches = []
    execute_local = service_module.execute_local

    def count_dispatch(service, step, *args, **kwargs):
        dispatches.append(step.tool)
        return execute_local(service, step, *args, **kwargs)

    monkeypatch.setattr(service_module, 'execute_local', count_dispatch)
    app = SimpleNamespace(root=root)

    def reopen():
        return AssistantService(app, production=production)

    service = reopen()
    manual = replace(parse_script(SOURCE, voice=VOICE, language='uk', title='Scene'),
                     output_format='flac', export_stems=False, disk_budget_bytes=BUDGET)

    def propose(legacy=False):
        args = {'script': manual.to_dict()} if legacy else dict(text=SOURCE,
            input_kind='script', voice_ids=[VOICE], title='Scene', format='flac', stems=False)
        raw = json.dumps(dict(schema='carr-assistant-plan/1', summary='Review only',
                              steps=[dict(tool='audio.plan', arguments=args)]), ensure_ascii=False)
        return parse_local_proposal(raw, scope)

    return SimpleNamespace(service=service, reopen=reopen, propose=propose,
        catalogue=catalogue, root=root, output=output, source=source, scope=scope,
        manual=manual, dispatches=dispatches)


def approved_job(c, *, legacy=False):
    proposal = c.propose(legacy)
    approved = c.service.review(proposal)
    assert c.service.store.identities() == ()
    assert c.dispatches == []
    assert not list(c.output.iterdir())
    identity = c.service.submit(approved)
    record = c.service.store.load(identity)
    assert record['plan_sha256'] == approved.digest
    assert record['plan'] == approved.to_dict()
    assert record['status'] == 'queued'
    assert record['steps'][0]['result'] is None
    assert c.dispatches == []
    return identity, approved


def completed_job(c, *, legacy=False):
    identity, approved = approved_job(c, legacy=legacy)
    c.catalogue.languages = ('en', 'uk')
    report = c.reopen().run(identity)
    assert report.status == 'complete', report.message
    assert report.completed == report.total == 1
    assert c.dispatches == ['audio.plan']
    assert report.results[0]['rendered'] is False
    assert ProductionPlan.from_dict(report.results[0]['production_plan']) == c.manual
    assert c.service.store.load(identity)['plan_sha256'] == approved.digest
    return identity, report


@pytest.mark.parametrize('legacy', [False, True])
def test_approved_plan_survives_durable_run_and_detached_edit(context, legacy):
    c = context
    identity, report = completed_job(c, legacy=legacy)
    store_path = c.service.store.path(identity)
    checkpoint = store_path.read_bytes()
    restarted = c.reopen()
    captured = studio_results(restarted.get(identity))
    assert len(captured) == 1
    row = current_studio_result(restarted, captured, 0)
    assert row == report.results[0]
    assert row.get('studio_defaults') == (None if legacy else {'voice': VOICE, 'language': 'uk'})
    controller = StudioController.from_production_plan(c.root,
        ProductionPlan.from_dict(row['production_plan']), studio_defaults=row.get('studio_defaults'))
    assert controller.plan() == c.manual
    controller.configure(voice='fixture:edited', language='en')
    assert controller.plan() != c.manual
    assert current_studio_result(restarted, captured, 0) == row
    assert store_path.read_bytes() == checkpoint
    assert c.source.read_bytes() == SOURCE.encode('utf-8')
    assert c.dispatches == ['audio.plan']
    assert not list(c.output.iterdir())


@pytest.mark.parametrize('stop', ['cancel', 'pause', 'callback'])
def test_stop_before_dispatch_survives_reopen(context, stop):
    c = context
    identity, approved = approved_job(c)
    if stop != 'callback':
        getattr(c.service, stop)(identity)
    restarted = c.reopen()
    report = restarted.run(identity, cancelled=lambda: stop == 'callback')
    assert report.status == ('cancelled' if stop == 'cancel' else 'paused')
    assert report.completed == 0 and not report.results
    assert c.dispatches == []
    assert not studio_results(restarted.get(identity))
    record = restarted.store.load(identity)
    assert record['plan_sha256'] == approved.digest
    assert record['steps'][0]['result'] is None
    assert not list(c.output.iterdir())
    # Resume is a separate explicit operation, not a side effect of reopening.
    resumed = c.reopen().resume(identity)
    assert resumed.status == 'complete', resumed.message
    assert c.dispatches == ['audio.plan']


def test_complete_rerun_is_verification_only(context):
    c = context
    identity, report = completed_job(c)
    saved = c.service.store.load(identity)['steps'][0]['result']
    assert c.reopen().run(identity).results == report.results
    assert c.dispatches == ['audio.plan']
    assert c.service.store.load(identity)['steps'][0]['result'] == saved


@pytest.mark.parametrize('change', ['result', 'reapproval', 'missing-output'])
def test_captured_result_rejects_changed_durable_state(context, change):
    c = context
    identity, report = completed_job(c)
    captured = studio_results(report)
    record = c.service.store.load(identity)
    if change == 'result':
        record['steps'][0]['result']['production_plan']['title'] = 'Changed after capture'
        c.service.store.save(record)
    elif change == 'reapproval':
        record['requires_reapproval'] = True
        c.service.store.save(record)
    else:
        c.output.rmdir()
    path = c.service.store.path(identity)
    saved = path.read_bytes()
    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(c.reopen(), captured, 0)
    assert path.read_bytes() == saved
    assert c.dispatches == ['audio.plan']


@pytest.mark.parametrize('change', ['result', 'reapproval', 'missing-output'])
def test_final_false_stop_probe_rechecks_real_saved_job(context, change):
    c = context
    identity, report = completed_job(c)
    captured = studio_results(report)
    restarted = c.reopen()
    path = c.service.store.path(identity)
    probes = 0
    changed_bytes = None

    def stopped():
        nonlocal probes, changed_bytes
        probes += 1
        if probes == 2:
            record = c.service.store.load(identity)
            if change == 'result':
                record['steps'][0]['result']['production_plan']['title'] = 'Changed at handoff'
                c.service.store.save(record)
            elif change == 'reapproval':
                record['requires_reapproval'] = True
                c.service.store.save(record)
            else:
                c.output.rmdir()
            changed_bytes = path.read_bytes()
        return False

    with pytest.raises(ValueError, match='changed or needs attention'):
        current_studio_result(restarted, captured, 0, cancelled=stopped)
    assert probes == 2
    assert path.read_bytes() == changed_bytes
    assert c.dispatches == ['audio.plan']
    assert c.source.read_bytes() == SOURCE.encode('utf-8')


def test_tampered_approved_digest_rejected_without_dispatch(context):
    c = context
    identity, _ = approved_job(c)
    path = c.service.store.path(identity)
    record = c.service.store.load(identity)
    record['plan']['steps'][0]['arguments']['text'] += '\nChanged after approval.'
    path.write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
    damaged = path.read_bytes()
    restarted = c.reopen()
    with pytest.raises(ValueError, match='checksum changed'):
        restarted.run(identity)
    assert restarted.jobs()[0].status == 'attention'
    assert c.dispatches == []
    assert path.read_bytes() == damaged


def test_malformed_checkpoint_does_not_hide_other_jobs(context):
    c = context
    identity, report = completed_job(c)
    other = c.service.submit(c.service.review(c.propose()))
    damaged = c.service.store.path(other)
    damaged.write_bytes(b'{"schema":')
    restarted = c.reopen()
    reports = {r.id: r for r in restarted.jobs()}
    assert reports[other].status == 'attention'
    assert reports[identity] == report
    assert current_studio_result(restarted, studio_results(report), 0) == report.results[0]
    assert damaged.read_bytes() == b'{"schema":'
    assert c.dispatches == ['audio.plan']


def test_active_job_lock_refuses_second_run(context):
    c = context
    identity, _ = approved_job(c)
    path = c.service.store.path(identity)
    saved = path.read_bytes()
    restarted = c.reopen()
    with c.service.store.lock(identity):
        with pytest.raises(RuntimeError, match='already running'):
            restarted.run(identity)
    assert c.dispatches == [] and path.read_bytes() == saved
    assert restarted.run(identity).status == 'complete'
    assert c.dispatches == ['audio.plan']


def test_checkpoint_publication_failure_retains_original(context, monkeypatch):
    c = context
    identity, _ = approved_job(c)
    path = c.service.store.path(identity)
    saved = path.read_bytes()
    record = c.service.store.load(identity)
    record['message'] = 'Unpublished review message'

    def fail_publish(source, destination, *, expected_stage_identity,
                     expected_parent_identity, expected_target_identity):
        assert destination == path
        assert expected_stage_identity == state_module._replacement_identity(source.stat())
        parent = path.parent.stat()
        assert expected_parent_identity == (parent.st_dev, parent.st_ino)
        assert expected_target_identity == state_module._replacement_identity(path.stat())
        raise OSError('synthetic publication failure')

    with monkeypatch.context() as patch:
        patch.setattr(state_module, 'replace_json_file', fail_publish)
        with pytest.raises(OSError, match='synthetic publication failure'):
            c.service.store.save(record)
    assert path.read_bytes() == saved
    assert not list(path.parent.glob('*.tmp'))
    assert c.reopen().get(identity).status == 'queued'
    assert c.dispatches == []


@pytest.mark.parametrize('case', ['run', 'decline', 'invalid-json', 'unknown-voice'])
def test_local_http_review_to_durable_studio(context, tmp_path, monkeypatch, case):
    """Use actual loopback transport and ledger, then the ordinary job store."""
    from hashlib import sha256
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import socket
    from threading import Thread
    from carr_library.assistant.llm import local_plan_request, propose_local_plan
    from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile

    c = context
    args = dict(text=SOURCE, input_kind='script', voice_ids=[VOICE], title='Scene',
                format='flac', stems=False)
    if case == 'unknown-voice':
        args['voice_ids'] = ['fixture:unknown']
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Review only',
                'steps': [{'tool': 'audio.plan', 'arguments': args}]}
    content = '{broken JSON' if case == 'invalid-json' else json.dumps(document, ensure_ascii=False)
    raw = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0, 'finish_reason': 'stop',
                     'message': {'role': 'assistant', 'content': content}}]}).encode()
    requests = []
    real_dns = socket.getaddrinfo

    def loopback_only(host, *a, **kw):
        assert host == '127.0.0.1'
        return real_dns(host, *a, **kw)

    monkeypatch.setattr(socket, 'getaddrinfo', loopback_only)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        try:
            profile = ProviderProfile('fixture', 'Loopback fixture', 'openai-compatible',
                f'http://127.0.0.1:{server.server_port}/v1', 'fixture-model', ('llm',), local=True)
            ledger = BudgetLedger(tmp_path / 'operations.sqlite')
            gateway = ProviderGateway(ledger)
            goal = 'Prepare a detached bilingual scene.'
            approval = JobApproval('review', profile.fingerprint,
                (local_plan_request(goal).fingerprint(profile),), allow_loopback=True)

            def propose():
                return propose_local_plan(c.service, gateway, profile, goal, c.scope,
                    approval=approval, operation_id='one')

            if case in ('invalid-json', 'unknown-voice'):
                with pytest.raises(ValueError, match='valid bounded JSON|available, unambiguous local voice'):
                    propose()
            else:
                reviewed = propose()
                assert reviewed.steps[0].arguments == {**args, 'language': 'uk'}
                assert c.service.store.identities() == ()
                assert c.dispatches == []
                if case == 'run':
                    identity = c.service.submit(reviewed)
                    assert c.dispatches == []
                    c.catalogue.languages = ('en', 'uk')
                    report = c.reopen().run(identity)
                    assert report.status == 'complete', report.message
                    assert c.dispatches == ['audio.plan']
                    restarted = c.reopen()
                    captured = studio_results(restarted.get(identity))
                    row = current_studio_result(restarted, captured, 0)
                    controller = StudioController.from_production_plan(c.root,
                        ProductionPlan.from_dict(row['production_plan']), studio_defaults=row['studio_defaults'])
                    assert controller.plan() == c.manual
                    controller.configure(voice='fixture:edited', language='en')
                    assert controller.plan() != c.manual
                    assert current_studio_result(restarted, captured, 0) == row
                    assert restarted.store.load(identity)['plan_sha256'] == reviewed.digest
            if case != 'run':
                assert c.service.store.identities() == () and c.dispatches == []
            assert c.source.read_bytes() == SOURCE.encode('utf-8')
            assert not list(c.output.iterdir())
            assert len(requests) == 1
            path, wire = requests[0]
            assert path == '/v1/chat/completions' and wire['model'] == 'fixture-model'
            assert wire['stream'] is False
            assert 'Narrator: Hello.' not in json.dumps(wire)
            row, = ledger.report('review')
            assert row['state'] == 'complete' and row['estimate_micros'] == 0
            assert row['output_sha256'] == sha256(raw).hexdigest()
            with pytest.raises(ValueError):
                propose()
            assert len(requests) == 1
        finally:
            server.shutdown()
            thread.join(timeout=3)

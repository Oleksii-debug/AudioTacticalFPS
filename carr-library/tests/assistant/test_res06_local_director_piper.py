"""Admission tests use synthetic HTTP only; the workflow separately requires real Qwen/Piper."""
import base64
import importlib
import json
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.assistant.production import LocalProduction
from carr_library.audio.engines import VoiceRegistry
from carr_library.providers import DirectTransport, ProfileStore, ProviderProfile
from tests.assistant.test_res06_registered_profile_handoff import FixtureEngine, VOICE


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    probe = importlib.import_module('qualify_local_director_piper')
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'assistant-output'
    output.mkdir()
    engine = FixtureEngine()
    registry = VoiceRegistry([engine])
    service = AssistantService(app, production=LocalProduction(app.root, registry=registry))
    scope = Scope(output_root=output, max_bytes=probe.BUDGET)
    profile = ProviderProfile('public-qwen', 'Public test model', 'openai-compatible',
                              probe.ENDPOINT, probe.MODEL_ID, ('llm',), local=True)
    ProfileStore(app.root / 'api-connections.json').save(profile)
    return probe, service, scope, profile, engine


def response(probe, arguments, *, tool='audio.plan', extra=False, model=None):
    steps = [{'tool': tool, 'arguments': arguments}]
    if extra:
        steps.append({'tool': 'voice.list', 'arguments': {}})
    wire = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Authored public test',
                       'steps': steps}, ensure_ascii=False)
    return json.dumps({'model': model or probe.MODEL_ID, 'choices': [{
        'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': wire}
    }]}, ensure_ascii=False).encode()


@pytest.mark.parametrize('variant', ['exact', 'changed-text', 'wrong-voice', 'wrong-language',
    'output-override', 'direct-render', 'extra-step', 'malformed', 'wrong-model', 'clarification'])
def test_model_response_must_match_operator_fixture_before_any_job(case, monkeypatch, variant):
    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    arguments = probe.exact_arguments(script)
    if variant == 'changed-text':
        arguments['text'] = script.replace(probe.SECOND, 'Змінений текст.')
    elif variant == 'wrong-voice':
        arguments['text'] = script.replace(VOICE, 'unselected:voice')
    elif variant == 'wrong-language':
        arguments['text'] = script.replace('language=uk-UA', 'language=en')
    elif variant == 'output-override':
        arguments['format'] = 'mp3'
    encoded = response(probe, arguments, tool='audio.produce' if variant == 'direct-render' else 'audio.plan',
                       extra=variant == 'extra-step', model='other-model' if variant == 'wrong-model' else None)
    if variant == 'malformed':
        encoded = encoded[:-1]
    elif variant == 'clarification':
        document = json.loads(encoded)
        document['choices'][0]['message']['content'] = json.dumps({
            'schema': 'carr-assistant-plan/1',
            'summary': 'Which local voice ID should I use?', 'steps': []})
        encoded = json.dumps(document).encode()
    calls = []
    evidence = {}

    def post(self, selected, route, payload, headers, **options):
        body = json.loads(payload)
        assert selected == profile and route == '/chat/completions' and not headers
        assert body['model'] == probe.MODEL_ID and body['response_format'] == {'type': 'json_object'}
        assert body['stream'] is False
        instruction = json.loads(body['messages'][0]['content'].split(
            'USER INSTRUCTION JSON:\n', 1)[1])['instruction']
        assert ('The operator has selected the verified local Piper voice ID '
                + json.dumps(VOICE) + ' for the Narrator role, language uk-UA.') in instruction
        calls.append(payload)
        return encoded

    monkeypatch.setattr(DirectTransport, 'post', post)
    if variant == 'exact':
        plan, receipt = probe.propose_fixture(service, scope, script, profile.id,
                                             selected_voice=VOICE, evidence=evidence)
        assert dict(plan.steps[0].arguments) == probe.exact_arguments(script)
        assert receipt['model_calls'] == 1 and receipt['estimated_micros'] == 0
        assert receipt['automatic_retry'] is False and receipt['calls'][0]['status'] == 'RECEIVED'
        assert receipt['response_sha256'] == receipt['calls'][0]['response_sha256']
        # The ordinary typed Studio adapter must accept the exact saved role,
        # parser defaults, source and output contract before real runtime CI.
        typed, _ = service.production.editable_plan(dict(plan.steps[0].arguments), max_bytes=scope.max_bytes)
        probe.check_plan(typed, script, VOICE)
    else:
        with pytest.raises((ValueError, PermissionError)):
            probe.propose_fixture(service, scope, script, profile.id,
                                  selected_voice=VOICE, evidence=evidence)
    assert base64.b64decode(evidence['transport_observations'][0]['response_body_base64']) == encoded
    assert len(calls) == 1 and engine.calls == []
    assert service.store.identities() == () and not list(scope.output_root.iterdir())


def test_explicit_voice_selection_cannot_diverge_from_authored_source(case, monkeypatch):
    probe, service, scope, profile, engine = case
    calls = []
    monkeypatch.setattr(DirectTransport, 'post', lambda *args, **kwargs: calls.append(True))
    with pytest.raises(ValueError, match='explicit selected voice'):
        probe.propose_fixture(service, scope, probe.script_for(VOICE), profile.id,
                              selected_voice='unselected:voice')
    assert calls == [] and engine.calls == [] and service.store.identities() == ()
    assert not list(scope.output_root.iterdir())


@pytest.mark.parametrize('when', ['before-dispatch', 'after-response'])
def test_cancelled_proposal_never_submits_or_synthesizes(case, monkeypatch, when):
    probe, service, scope, profile, engine = case
    stopped = [when == 'before-dispatch']
    calls = []

    def post(self, selected, route, payload, headers, **options):
        assert not stopped[0]
        calls.append(payload)
        stopped[0] = True
        return response(probe, probe.exact_arguments(probe.script_for(VOICE)))

    monkeypatch.setattr(DirectTransport, 'post', post)
    with pytest.raises((ValueError, InterruptedError)):
        probe.propose_fixture(service, scope, probe.script_for(VOICE), profile.id,
                              selected_voice=VOICE, cancelled=lambda: stopped[0])
    assert len(calls) == (0 if when == 'before-dispatch' else 1)
    assert not engine.calls and service.store.identities() == ()
    assert not list(scope.output_root.iterdir())


def test_model_call_is_not_retried_after_uncertain_transport(case, monkeypatch):
    probe, service, scope, profile, engine = case
    calls = []

    def post(*args, **kwargs):
        calls.append(True)
        raise TimeoutError('No complete local response within its existing deadline.')

    monkeypatch.setattr(DirectTransport, 'post', post)
    with pytest.raises((ValueError, TimeoutError)):
        probe.propose_fixture(service, scope, probe.script_for(VOICE), profile.id,
                              selected_voice=VOICE)
    assert calls == [True] and not engine.calls and service.store.identities() == ()


@pytest.mark.parametrize('kind', ['request', 'response'])
def test_wire_budgets_are_enforced_without_another_request(case, monkeypatch, kind):
    probe, _, _, profile, _ = case
    calls = []

    def post(*args, **kwargs):
        calls.append(True)
        return b'x' * (probe.MAX_RESPONSE_BYTES + 1)

    monkeypatch.setattr(DirectTransport, 'post', post)
    observer = probe.OneLocalRequest(profile)
    payload = (b'x' * (probe.MAX_REQUEST_BYTES + 1) if kind == 'request' else
               json.dumps({'model': probe.MODEL_ID, 'stream': False,
                           'response_format': {'type': 'json_object'}}).encode())
    with pytest.raises(ValueError, match='body budget'):
        observer.post(profile, '/chat/completions', payload, {})
    assert calls == ([] if kind == 'request' else [True])
    if kind == 'response':
        with pytest.raises(ValueError, match='Only the selected'):
            observer.post(profile, '/chat/completions', payload, {})
        assert calls == [True]


def test_reviewed_model_plan_reopens_as_the_same_editable_project(case, monkeypatch):
    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    monkeypatch.setattr(DirectTransport, 'post',
        lambda *args, **kwargs: response(probe, probe.exact_arguments(script)))
    plan, receipt = probe.propose_fixture(service, scope, script, profile.id, selected_voice=VOICE)
    root = service.app.root.parent / 'handoff'
    root.mkdir()
    registry = probe.ObservedRegistry(VoiceRegistry([engine]))
    studio, saved, job, snapshot, row = probe.open_typed_plan(
        service, plan, scope, script, VOICE, root, registry, None)
    probe.check_plan(studio.plan(), script, VOICE)
    assert studio.script == script and saved.is_file()
    assert row['rendered'] is False and receipt['model_calls'] == 1
    assert service.store.identities() == (job,)
    assert engine.calls == registry.calls == []
    assert not list(studio.output_dir.iterdir()) and not list(scope.output_root.iterdir())


@pytest.mark.parametrize('variant', ['exact', 'swapped', 'repeated', 'changed'])
def test_first_real_call_receipts_bind_ordered_source_even_with_identical_pcm(case, tmp_path, variant):
    """Geometry and output hashes alone cannot establish which text was sent."""
    import wave
    probe, _, _, _, _ = case

    class SamePCM:
        def synthesize(self, text, output, **settings):
            with wave.open(str(output), 'wb') as stream:
                stream.setparams((1, 2, 24000, 32, 'NONE', 'not compressed'))
                stream.writeframes(b'\x01\x00' * 32)
            return output

    observed = probe.ObservedRegistry(SamePCM())
    texts = [probe.FIRST, probe.SECOND]
    if variant == 'swapped':
        texts.reverse()
    elif variant == 'repeated':
        texts[1] = probe.FIRST
    elif variant == 'changed':
        texts[1] = probe.EDITED
    for index, text in enumerate(texts):
        observed.synthesize(text, tmp_path / f'{index}.wav', voice=VOICE, language=probe.LANGUAGE)
    assert len(observed.calls) == 2 and len({row['pcm_sha256'] for row in observed.calls}) == 1
    assert all(row['voice'] == VOICE and row['language'] == probe.LANGUAGE for row in observed.calls)
    if variant == 'exact':
        probe.verify_initial_synthesis(observed.calls, VOICE)
    else:
        with pytest.raises(ValueError, match='ordered text'):
            probe.verify_initial_synthesis(observed.calls, VOICE)

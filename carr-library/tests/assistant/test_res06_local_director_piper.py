"""Admission tests use synthetic HTTP only; the workflow separately requires real Qwen/Piper."""
import base64
import hashlib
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
    'output-override', 'direct-render', 'extra-step', 'malformed', 'wrong-model', 'clarification',
    'missing-title', 'missing-final-line-break'])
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
    elif variant == 'missing-title':
        del arguments['title']
    elif variant == 'missing-final-line-break':
        arguments['text'] = script[:-1]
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


def test_request_explicitly_preserves_title_and_the_final_script_line_break(case, monkeypatch):
    """The instruction names all three keys and retains the complete literal script."""
    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    calls = []

    def post(self, selected, route, payload, headers, **options):
        body = json.loads(payload)
        content = body['messages'][0]['content']
        instruction = json.loads(content.split('USER INSTRUCTION JSON:\n', 1)[1])['instruction']
        start, end = 'BEGIN AUTHORED SCRIPT\n', 'END AUTHORED SCRIPT\n'
        assert instruction.count(start) == instruction.count(end) == 1
        authored = instruction.split(start, 1)[1].split(end, 1)[0]
        assert authored == script and authored.endswith('\n')
        assert f'voice="{VOICE}"' in authored
        assert 'exactly the keys text, input_kind and title' in instruction
        assert 'Set input_kind to "script" and title to "' + probe.TITLE + '"' in instruction
        assert 'Do not trim the final line break or omit title.' in instruction
        calls.append(payload)
        return response(probe, probe.exact_arguments(script))

    monkeypatch.setattr(DirectTransport, 'post', post)
    plan, receipt = probe.propose_fixture(service, scope, script, profile.id,
                                         selected_voice=VOICE)
    assert dict(plan.steps[0].arguments) == probe.exact_arguments(script)
    assert len(calls) == receipt['model_calls'] == 1
    assert engine.calls == [] and service.store.identities() == ()
    assert not list(scope.output_root.iterdir())


def test_recorded_real_proposal_still_requires_title_and_terminal_line_break(case):
    """Replay actual CI bytes without filling metadata or repairing model output.

    Run47011278283, artifact15676404984, source ecb378141b735b278253d8dff7796218e5f61380.
    This response has ordinary newlines and quotes; title and the final LF are absent.
    """
    from carr_library.assistant.llm import parse_local_proposal
    probe, service, scope, _, engine = case
    encoded = base64.b64decode(
        'eyJjaG9pY2VzIjpbeyJmaW5pc2hfcmVhc29uIjoic3RvcCIsImluZGV4IjowLCJtZXNzYWdlIjp7InJvbGUiOiJhc3Npc3Rh'
        'bnQiLCJjb250ZW50Ijoie1wic2NoZW1hXCI6XCJjYXJyLWFzc2lzdGFudC1wbGFuLzFcIixcInN1bW1hcnlcIjpcIkVkaXRh'
        'YmxlIHNjZW5lXCIsXCJzdGVwc1wiOlt7XCJ0b29sXCI6XCJhdWRpby5wbGFuXCIsXCJhcmd1bWVudHNcIjp7XCJ0ZXh0XCI6'
        'XCJbb3V0cHV0IGZvcm1hdD13YXYgc2FtcGxlX3JhdGU9MjQwMDAgc3RlbXM9dHJ1ZSBkaXNrX2J1ZGdldF9tYj0yNTZdXFxu'
        'W3JvbGUgTmFycmF0b3Igdm9pY2U9XFxcImxvY2FsLWM5NmVjMGVlZDA2MzIyMzM4YWU1OTVlYWU5ZWQ2NDYxOjc1YTJhMmRj'
        'MWM2MTA3NzFjZWM3YTJhYjpzcGVha2VyOjBcXFwiIGxhbmd1YWdlPXVrLVVBXVxcbiMg0JHRltCx0LvRltC+0YLQtdC60LBc'
        'XG5OYXJyYXRvcjog0J3QsMyB0YjQsCDQsdGW0LHQu9GW0L7RgtC1zIHQutCwINC30LHQtdGA0ZbQs9CwzIHRlCDQutC90LjM'
        'gdCz0LguXFxuW3BhdXNlIDAuMV1cXG5OYXJyYXRvcjog0JrQvtC20L3QtSDRgdC70L7MgdCy0L4g0LzQsNGUINGB0LLQvtGU'
        'zIEg0LzRlsyB0YHRhtC1LlwiLFwiaW5wdXRfa2luZFwiOlwic2NyaXB0XCJ9fV19In19XSwiY3JlYXRlZCI6MTc5NjI2NDk2'
        'NCwibW9kZWwiOiJxd2VuMi41LTdiLWluc3RydWN0LXE0X2tfbSIsInN5c3RlbV9maW5nZXJwcmludCI6ImI2MDAwLTQ3NjJh'
        'ZDczIiwib2JqZWN0IjoiY2hhdC5jb21wbGV0aW9uIiwidXNhZ2UiOnsiY29tcGxldGlvbl90b2tlbnMiOjE4NiwicHJvbXB0'
        'X3Rva2VucyI6MjE1OCwidG90YWxfdG9rZW5zIjoyMzQ0fSwiaWQiOiJjaGF0Y21wbC1EY2kzWWRpaVNvaTNhbWJpMTBJQ2lY'
        'Q3dCZDU3QUY0QSIsInRpbWluZ3MiOnsicHJvbXB0X24iOjIxNTgsInByb21wdF9tcyI6NjEyMDYuNDYzLCJwcm9tcHRfcGVy'
        'X3Rva2VuX21zIjoyOC4zNjI1ODcxMTc3MDE1NzYsInByb21wdF9wZXJfc2Vjb25kIjozNS4yNTc3MTQ1MzI1MzIyOSwicHJl'
        'ZGljdGVkX24iOjE4NiwicHJlZGljdGVkX21zIjo0MzQ5OC4xMTksInByZWRpY3RlZF9wZXJfdG9rZW5fbXMiOjIzMy44NjA4'
        'NTQ4Mzg3MDk2OCwicHJlZGljdGVkX3Blcl9zZWNvbmQiOjQuMjc2MDQ2OTcxMTM0NTQ1fX0='
    )
    assert len(encoded) == 1133
    assert hashlib.sha256(encoded).hexdigest() == 'f59a27db39985eb3739f5c22a565742dce72424e7288c3c3affa1c1beab350dc'
    wire = json.loads(encoded)
    assert wire['model'] == probe.MODEL_ID and wire['choices'][0]['finish_reason'] == 'stop'
    plan = parse_local_proposal(wire['choices'][0]['message']['content'], scope)
    voice = 'local-c96ec0eed06322338ae595eae9ed6461:75a2a2dc1c610771cec7a2ab:speaker:0'
    script = probe.script_for(voice)
    arguments = dict(plan.steps[0].arguments)
    assert set(arguments) == {'text', 'input_kind'} and arguments['input_kind'] == 'script'
    assert arguments['text'] == script[:-1] and script.endswith('\n')
    assert arguments['text'].count('\n') == 5 and '\\n' not in arguments['text']
    assert '\\"' not in arguments['text']
    with pytest.raises(ValueError, match='changed the authorized script or supplied other arguments'):
        probe.validate_fixture(plan, scope, script)
    assert engine.calls == [] and service.store.identities() == ()
    assert not list(scope.output_root.iterdir())


@pytest.mark.parametrize('variant', ['exact', 'editable-only', 'changed-text', 'wrong-voice',
                                     'wrong-language', 'extra-step', 'missing-title'])
def test_direct_proposal_requires_its_own_exact_review(case, monkeypatch, variant):
    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    arguments = probe.exact_arguments(script)
    if variant == 'changed-text':
        arguments['text'] = script.replace(probe.SECOND, probe.EDITED)
    elif variant == 'wrong-voice':
        arguments['text'] = script.replace(VOICE, 'unselected:voice')
    elif variant == 'wrong-language':
        arguments['text'] = script.replace('language=uk-UA', 'language=fr')
    elif variant == 'missing-title':
        del arguments['title']
    encoded = response(probe, arguments, tool='audio.plan' if variant == 'editable-only' else 'audio.produce',
                       extra=variant == 'extra-step')
    calls = []

    def post(self, selected, route, payload, headers, **options):
        instruction = json.loads(json.loads(payload)['messages'][0]['content'].split(
            'USER INSTRUCTION JSON:\n', 1)[1])['instruction']
        assert 'explicitly requests direct local production' in instruction
        assert 'Propose exactly one audio.produce' in instruction
        calls.append(payload)
        return encoded

    monkeypatch.setattr(DirectTransport, 'post', post)
    if variant == 'exact':
        plan, receipt = probe.propose_fixture(service, scope, script, profile.id,
            selected_voice=VOICE, tool='audio.produce')
        assert receipt['model_calls'] == 1 and receipt['estimated_micros'] == 0
        probe.validate_fixture(plan, scope, script, tool='audio.produce')
        with pytest.raises(ValueError, match='editable audio.plan'):
            probe.validate_fixture(plan, scope, script)
    else:
        with pytest.raises((ValueError, PermissionError)):
            probe.propose_fixture(service, scope, script, profile.id,
                selected_voice=VOICE, tool='audio.produce')
    assert len(calls) == 1 and engine.calls == [] and service.store.identities() == ()
    assert not list(scope.output_root.iterdir())


def test_direct_route_executes_only_after_review_and_replays_receipt(case, monkeypatch):
    import shutil
    probe, service, scope, profile, _ = case

    class RegionalFixture(FixtureEngine):
        def synthesize(self, text, output, *, language, **kwargs):
            return super().synthesize(text, output, language=language.split('-')[0], **kwargs)

    binary = shutil.which('ffmpeg')
    assert binary, 'This source contract requires FFmpeg.'
    engine = RegionalFixture()
    observed = probe.ObservedRegistry(VoiceRegistry([engine]))
    service.production = LocalProduction(service.app.root, registry=observed, ffmpeg=binary)
    script = probe.script_for(VOICE)
    monkeypatch.setattr(DirectTransport, 'post', lambda *args, **kwargs:
        response(probe, probe.exact_arguments(script), tool='audio.produce'))
    plan, receipt = probe.propose_fixture(service, scope, script, profile.id,
        selected_voice=VOICE, tool='audio.produce')
    manual, _ = service.production.editable_plan(probe.exact_arguments(script), max_bytes=scope.max_bytes)
    assert not observed.calls and not service.store.identities()
    proof = probe.run_direct_fixture(service, scope, plan, script, VOICE, observed, manual)
    assert proof['synthesis_calls'] == 2 and proof['replay_synthesis_calls'] == 0
    assert receipt['model_calls'] == 1 and len(engine.calls) == len(observed.calls) == 2
    assert proof['artifact_receipts'] and proof['frames'] > 0


@pytest.mark.parametrize('variant', [
    'valid', 'empty', 'missing-master', 'missing-stem', 'missing-subtitles',
    'missing-timeline', 'duplicate', 'traversal', 'absolute', 'symlink',
    'bool-size', 'wrong-stem-directory', 'master-as-stem', 'symlink-master', 'symlink-stem',
])
def test_render_proof_requires_complete_confined_receipts(tmp_path, monkeypatch, variant):
    """The qualification verifier must fail closed even if readable WAVs exist."""
    import wave
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    probe = importlib.import_module('qualify_local_director_piper')
    root = tmp_path / 'audio'
    root.mkdir()
    run = root / 'run'
    run.mkdir()
    master, stem = run / 'master.wav', run / 'stem.wav'
    for path in (master, stem):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((2, 2, 24000, 64, 'NONE', 'not compressed'))
            stream.writeframes(b'\x41\x01' * 128)
    srt, timeline = run / 'subtitles.srt', run / 'timeline.json'
    srt.write_text('Ранок.\nHello.', encoding='utf-8')
    timeline.write_text(json.dumps({'lines': [{'role': 'Narrator'}] * 2}), encoding='utf-8')

    def receipt(path, name=None):
        return {'name': name or path.name, 'size': path.stat().st_size,
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}

    def link_to(path, target):
        try:
            path.symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip('Creating symbolic links is unavailable on this host.')

    files = [receipt(path) for path in (master, stem, srt, timeline)]
    result = {'status': 'complete', 'source_sha256': 'fixture', 'output': str(master),
              'frames': 64, 'files': files, 'stems': [str(stem)],
              'measurements': {'clipped': False},
              'stem_labels': {'stem.wav': 'Narrator (pre-master)'}, 'run_key': 'fixture'}
    plan = SimpleNamespace(source_sha256='fixture', render_schema_version=3)
    if variant == 'empty':
        files.clear()
    elif variant.startswith('missing-'):
        del files[{'missing-master': 0, 'missing-stem': 1,
                   'missing-subtitles': 2, 'missing-timeline': 3}[variant]]
    elif variant == 'duplicate':
        files.append(dict(files[0]))
    elif variant in ('traversal', 'absolute'):
        outside = root / 'other.txt'
        outside.write_text('fixture', encoding='utf-8')
        files.append(receipt(outside, '../other.txt' if variant == 'traversal' else str(outside)))
    elif variant == 'symlink':
        alias = run / 'alias.wav'
        link_to(alias, master)
        files.append(receipt(alias))
    elif variant == 'bool-size':
        tiny = run / 'tiny'
        tiny.write_bytes(b'x')
        row = receipt(tiny)
        row['size'] = True
        files.append(row)
    elif variant == 'wrong-stem-directory':
        outside = root / 'stem.wav'
        outside.write_bytes(stem.read_bytes())
        result['stems'] = [str(outside)]
    elif variant == 'master-as-stem':
        result['stems'] = [str(master)]
    elif variant == 'symlink-master':
        alias = run / 'master-alias.wav'
        link_to(alias, master)
        result['output'] = str(alias)
    elif variant == 'symlink-stem':
        alias = run / 'stem-alias.wav'
        link_to(alias, stem)
        result['stems'] = [str(alias)]
    if variant == 'valid':
        assert probe.verify_render(result, plan, ('Ранок.', 'Hello.'), root)['frames'] == 64
    else:
        with pytest.raises(ValueError):
            probe.verify_render(result, plan, ('Ранок.', 'Hello.'), root)


@pytest.mark.parametrize('edited', [False, True])
def test_complete_dry_fixture_semantics_accepts_exact_authored_plan(case, edited):
    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE, edited=edited)
    plan, _ = service.production.editable_plan(probe.exact_arguments(script), max_bytes=scope.max_bytes)
    probe.check_plan(plan, script, VOICE, edited=edited)
    assert not engine.calls and not service.store.identities()


@pytest.mark.parametrize('variant', [
    'title', 'chapter', 'extra-chapter', 'pause-length', 'pause-removed', 'pause-added',
    'pause-moved', 'sound', 'background', 'clip', 'duration', 'pan', 'rate', 'pitch',
    'volume', 'effect', 'delivery', 'line-language', 'take', 'extra-role',
    'master-mix', 'master-effect', 'marker',
])
def test_complete_dry_fixture_semantics_rejects_typed_drift(case, variant):
    from dataclasses import replace
    from carr_library.audio.production import parse_script

    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    first = 'Narrator: ' + probe.FIRST
    second = 'Narrator: ' + probe.SECOND
    role_end = 'language=uk-UA]'
    changes = {
        'chapter': ('# Бібліотека', '# Інша глава'),
        'extra-chapter': (second, '# Інша глава\n' + second),
        'pause-length': ('[pause 0.1]', '[pause 0.2]'),
        'pause-removed': ('[pause 0.1]\n', ''),
        'pause-added': ('[pause 0.1]', '[pause 0.1]\n[pause 0.1]'),
        'pause-moved': (first + '\n[pause 0.1]', '[pause 0.1]\n' + first),
        'sound': (second, '[sound bell.wav]\n' + second),
        'background': (first, '[music mood=calm]\n' + first),
        'clip': (first, '[clip rain.wav track=ambience]\n' + first),
        'duration': (first, '[duration 12]\n' + first),
        'pan': (role_end, 'language=uk-UA pan=left]'),
        'rate': (role_end, 'language=uk-UA rate=2]'),
        'pitch': (role_end, 'language=uk-UA pitch=2]'),
        'volume': (role_end, 'language=uk-UA volume=0.8]'),
        'effect': (first, '[effect Narrator gain gain_db=-3]\n' + first),
        'delivery': (first, '[delivery profile=dry]\n' + first),
        'line-language': (first, '[language en]\n' + first),
        'take': (first, '[take alternate.wav]\n' + first),
        'extra-role': ('# Бібліотека', '[role Extra]\n# Бібліотека'),
        'master-mix': (first, '[master mix=0.5]\n' + first),
        'master-effect': (first, '[master-effect gain gain_db=-3]\n' + first),
        'marker': (first, '[marker id=entry scene=scene-000001 position=0 label=Start]\n' + first),
    }
    if variant == 'title':
        changed = parse_script(script, title='Different title')
    else:
        old, new = changes[variant]
        assert script.count(old) == 1
        changed = parse_script(script.replace(old, new), title=probe.TITLE)
    # Simulate divergence between the retained exact source and its typed plan.
    # Construct the differing plan successfully before asserting gate rejection.
    changed = replace(changed, original_script=script)
    with pytest.raises(ValueError, match='The typed plan changed'):
        probe.check_plan(changed, script, VOICE)
    assert not engine.calls and not service.store.identities()


@pytest.mark.parametrize('variant', [
    'valid', 'plan', 'kind', 'marker-kind', 'source', 'run-key', 'duration',
    'zero-duration', 'bool-duration', 'marker-bool-duration', 'nan-duration',
    'incomplete', 'wrong-name', 'duplicate', 'missing', 'wrong-path',
    'wrong-hash', 'bool-size', 'outside', 'symlink-marker', 'symlink-parent',
])
def test_direct_receipt_is_bound_to_reviewed_plan(case, tmp_path, variant):
    from carr_library.audio.models import digest

    probe, service, scope, _, _ = case
    plan, _ = service.production.editable_plan(
        probe.exact_arguments(probe.script_for(VOICE)), max_bytes=scope.max_bytes)
    run = scope.output_root / 'run'
    if variant == 'outside':
        run = tmp_path / 'outside'
    run.mkdir()
    master = run / 'master.wav'
    master.write_bytes(b'x')
    sha256 = hashlib.sha256(b'x').hexdigest()
    marker = {'status': 'complete', 'output_name': master.name, 'run_key': 'fixture',
              'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
              'plan_sha256': digest(plan.to_dict()), 'duration_seconds': 1.0,
              'files': [{'name': master.name, 'size': 1, 'sha256': sha256}],
              'stem_names': []}
    actual = {'output': str(master), 'run_key': 'fixture',
              'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
              'duration_seconds': 1.0,
              'artifacts': [{'path': str(master), 'size': 1, 'sha256': sha256}]}
    if variant == 'plan':
        marker['plan_sha256'] = '0' * 64
    elif variant == 'kind':
        actual['input_kind'] = 'text'
    elif variant == 'marker-kind':
        marker['input_kind'] = 'text'
    elif variant == 'source':
        actual['source_sha256'] = '0' * 64
    elif variant == 'run-key':
        actual['run_key'] = 'other'
    elif variant == 'duration':
        actual['duration_seconds'] = 2.0
    elif variant == 'zero-duration':
        actual['duration_seconds'] = marker['duration_seconds'] = 0
    elif variant == 'bool-duration':
        actual['duration_seconds'] = True
    elif variant == 'marker-bool-duration':
        marker['duration_seconds'] = True
    elif variant == 'nan-duration':
        actual['duration_seconds'] = marker['duration_seconds'] = float('nan')
    elif variant == 'incomplete':
        marker['status'] = 'pending'
    elif variant == 'wrong-name':
        marker['output_name'] = 'other.wav'
    elif variant == 'duplicate':
        actual['artifacts'].append(dict(actual['artifacts'][0]))
    elif variant == 'missing':
        actual['artifacts'].clear()
    elif variant == 'wrong-path':
        actual['artifacts'][0]['path'] = str(tmp_path / master.name)
    elif variant == 'wrong-hash':
        actual['artifacts'][0]['sha256'] = '0' * 64
    elif variant == 'bool-size':
        actual['artifacts'][0]['size'] = True
    marker_path = run / 'complete.json'
    if variant == 'symlink-marker':
        target = tmp_path / 'actual-marker.json'
        target.write_text(json.dumps(marker), encoding='utf-8')
        try:
            marker_path.symlink_to(target)
        except (OSError, NotImplementedError):
            pytest.skip('Creating symbolic links is unavailable on this host.')
    else:
        marker_path.write_text(json.dumps(marker), encoding='utf-8')
    if variant == 'symlink-parent':
        alias = scope.output_root / 'alias'
        try:
            alias.symlink_to(run, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip('Creating symbolic links is unavailable on this host.')
        actual['output'] = str(alias / master.name)
    if variant == 'valid':
        assert probe.verify_direct_receipt(actual, scope, plan)['output'] == str(master)
    else:
        with pytest.raises(ValueError):
            probe.verify_direct_receipt(actual, scope, plan)


@pytest.mark.parametrize('route', ['plain-delegate', 'admitted-delegate'])
def test_observed_admitted_synthesis_preserves_the_original_lease_and_exact_calls(case, tmp_path, route):
    import wave
    from carr_library.audio.engines import synthesize_with_resources

    probe, _, _, _, _ = case
    lease = object()
    cancelled = lambda: False
    settings = dict(voice=VOICE, language=probe.LANGUAGE, rate=0, pitch=0,
                    volume=1, cancelled=cancelled)
    dispatched = []

    def render(text, output, actual, held=None):
        dispatched.append((text, output, actual, held))
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 24000, 32, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' * 32)
        return output

    class Plain:
        def synthesize(self, text, output, **actual):
            return render(text, output, actual)

    class Admitted(Plain):
        def synthesize(self, *args, **kwargs):
            raise AssertionError('The admitted delegate must keep its existing resource lease.')

        def synthesize_admitted(self, text, output, *, resource_lease, **actual):
            return render(text, output, actual, resource_lease)

    observed = probe.ObservedRegistry(Admitted() if route == 'admitted-delegate' else Plain())
    for index, text in enumerate((probe.FIRST, probe.SECOND)):
        output = tmp_path / f'admitted-{index}.wav'
        assert synthesize_with_resources(observed, text, output,
            resource_lease=lease, **settings) is output
    assert len(dispatched) == len(observed.calls) == 2
    assert [row[0] for row in dispatched] == [probe.FIRST, probe.SECOND]
    assert all(row[2] == settings and row[2]['cancelled'] is cancelled for row in dispatched)
    assert all(row[3] is (lease if route == 'admitted-delegate' else None) for row in dispatched)
    assert [call['pcm_sha256'] for call in observed.calls] == [
        hashlib.sha256(row[1].read_bytes()).hexdigest() for row in dispatched]
    probe.verify_initial_synthesis(observed.calls, VOICE)


@pytest.mark.parametrize('failure', ['native-refusal', 'cancellation'])
def test_observed_admitted_synthesis_preserves_failure_without_retry_or_success_receipt(case, tmp_path, failure):
    from carr_library.audio.engines import synthesize_with_resources
    from carr_library.audio.jobs import RenderCancelled

    probe, _, _, _, _ = case
    error = ValueError('Native fixture refused') if failure == 'native-refusal' else RenderCancelled('Stopped')
    lease = object()
    calls = []
    output = tmp_path / 'partial.wav'

    class Refused:
        def synthesize_admitted(self, text, destination, *, resource_lease, **settings):
            calls.append((text, destination, resource_lease, settings))
            destination.write_bytes(b'Unfinished synthetic fixture')
            raise error

        def synthesize(self, *args, **kwargs):
            raise AssertionError('An uncertain admitted call must never be retried through another route.')

    observed = probe.ObservedRegistry(Refused())
    with pytest.raises(type(error)) as failed:
        synthesize_with_resources(observed, probe.FIRST, output,
            resource_lease=lease, voice=VOICE, language=probe.LANGUAGE)
    assert failed.value is error
    assert calls == [(probe.FIRST, output, lease, dict(voice=VOICE, language=probe.LANGUAGE))]
    assert observed.calls == [] and output.read_bytes() == b'Unfinished synthetic fixture'

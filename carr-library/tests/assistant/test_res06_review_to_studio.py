"""Review-only local proposal through the existing typed service and detached Studio."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Scope
from carr_library.assistant.llm import local_plan_request, propose_local_plan
from carr_library.assistant.production import LocalProduction
from carr_library.audio.models import ProductionPlan
from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile
from carr_library.ui.audio_studio import StudioController


SCRIPT = '''# Control scene
[role Alice voice="sapi5:fixture" language=uk pan=left]
[role Bob voice="sapi5:fixture" language=en pan=right]
[music mood=calm tempo=90 gain=0.15 seed=7]
[delivery profile=dry tempo=1.02 pitch=-0.55 gain=0.9 pause_after=0.23]
Alice: Що сталося?
[pause 2]
Bob: Nothing happened.
[clip rain.wav id=rain-bed start=0 duration=2 gain_db=-18 track=ambience]
'''


@pytest.mark.parametrize('layouts', [(None, None), ('mono', 'stereo'), ('stereo', 'mono')],
                         ids=['legacy-stereo', 'alice-mono', 'bob-mono'])
def test_proposal_review_submit_edit_reopen_without_synthesis(tmp_path, layouts):
    script = SCRIPT
    for pan, layout in zip(('left', 'right'), layouts):
        if layout is not None:
            script = script.replace(f'pan={pan}]', f'pan={pan} stem_layout={layout}]')
    expected_roles = {'Narrator': ('stereo', 0),
                      'Alice': (layouts[0] or 'stereo', -1),
                      'Bob': (layouts[1] or 'stereo', 1)}
    app = LibraryApp(tmp_path / 'library')
    source = tmp_path / 'original.txt'
    source.write_bytes(script.encode('utf-8'))
    original = source.read_bytes()
    calls = []

    def forbidden(*args, **kwargs):
        raise AssertionError('Review must not synthesize or render audio.')

    registry = SimpleNamespace(voices=lambda: (), synthesize=forbidden)
    production = LocalProduction(app.root, registry=registry, renderer=forbidden)
    service = AssistantService(app, production=production)
    scope = Scope(max_bytes=64 * 1024**2)
    profile = ProviderProfile('local-fixture', 'Synthetic model response',
        'openai-compatible', 'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    instruction = 'Propose a separate bilingual scene for manual review.'
    if layouts[0] is not None:
        instruction += f' Keep Alice left and Bob right; export Alice {layouts[0]} and Bob {layouts[1]} stems.'
    arguments = {'text': script, 'input_kind': 'script', 'language': 'uk',
                 'voice_ids': ['sapi5:fixture'], 'format': 'wav', 'stems': True}
    document = {'schema': 'carr-assistant-plan/1', 'summary': 'Review separately',
                'steps': [{'tool': 'audio.plan', 'arguments': arguments}]}

    class Transport:
        def post(self, selected, route, body, headers, **kwargs):
            calls.append(json.loads(body))
            return json.dumps({'choices': [{'index': 0, 'finish_reason': 'stop',
                'message': {'role': 'assistant', 'content': json.dumps(document)}}]}).encode()

    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=Transport())
    request = local_plan_request(instruction)
    approval = JobApproval(uuid4().hex, profile.fingerprint,
        (request.fingerprint(profile),), allow_loopback=True)
    candidate = propose_local_plan(service, gateway, profile, instruction, scope,
        approval=approval, operation_id=uuid4().hex)
    assert len(calls) == 1 and calls[0]['model'] == 'fixture-model'
    assert 'stem_layout=mono or stem_layout=stereo' in calls[0]['messages'][0]['content']
    assert service.jobs() == () and source.read_bytes() == original
    assert not (app.root / 'audio-projects').exists()

    # Mirror the native dialog's separate review step: strip scope from the
    # model proposal, review it again under caller-selected permissions, then run.
    draft = {key: value for key, value in candidate.to_dict().items() if key != 'scope'}
    reviewed = service.preview(json.dumps(draft, ensure_ascii=False), scope)
    assert service.jobs() == ()
    identity = service.submit(reviewed)
    report = service.run(identity)
    assert report.status == 'complete', report.message
    assert report.results[0]['rendered'] is False
    plan = ProductionPlan.from_dict(report.results[0]['production_plan'])
    assert plan == production.plan(arguments, max_bytes=scope.max_bytes)
    assert {role.name: (role.stem_layout, role.pan) for role in plan.roles} == expected_roles
    # Default and explicit stereo retain the legacy serialized role shape.
    for role in plan.to_dict()['roles']:
        if expected_roles[role['name']][0] == 'stereo':
            assert 'stem_layout' not in role
        else:
            assert role['stem_layout'] == 'mono'
    checkpoint = service.store.path(identity).read_bytes()

    controller = StudioController.from_production_plan(app.root, plan)
    assert controller.plan() == plan and controller.project_path is None
    assert controller.result is None and controller.output_dir is None
    assert controller.edit_script(script.replace('Nothing happened.', 'Everything is fine.'))
    saved = controller.save(tmp_path / 'reviewed-scene.json')
    reopened = StudioController(private_root=app.root).open(saved)
    assert reopened.plan() == controller.plan()
    assert {role.name: (role.stem_layout, role.pan) for role in reopened.plan().roles} == expected_roles
    assert 'Everything is fine.' in reopened.script
    assert source.read_bytes() == original
    assert plan.original_script == script and controller.plan() != plan
    assert service.store.path(identity).read_bytes() == checkpoint
    assert service.resume(identity).results == report.results
    assert len(calls) == 1

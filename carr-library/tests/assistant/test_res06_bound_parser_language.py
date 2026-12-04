"""An approved plan must not infer a different language from a changed catalogue."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.assistant import production as p
from carr_library.assistant.local_tools import execute
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import parse_script
from carr_library.audio.models import ProductionPlan, FORMATS

VOICE = 'fixture:voice'
MIB = 1024**2


class Catalogue:
    id = 'fixture'

    def __init__(self):
        self.languages = ('uk', 'en')
        self.reads = 0
        self.default = None

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return (Voice(id=VOICE, name=VOICE, engine=self.id,
                      languages=self.languages, available=True),)

    def legacy_sapi_voices(self, *, cancelled=lambda: False):
        # Keep the legacy alias in its own engine-bound synthetic catalogue.
        if self.default:
            return (Voice(id='sapi5:default', name='Legacy SAPI default', engine='sapi5',
                          languages=(self.default,), available=True),)
        return ()


@pytest.fixture
def context(tmp_path, monkeypatch):
    root, output = tmp_path / 'private', tmp_path / 'output'
    root.mkdir()
    output.mkdir()
    engine = Catalogue()
    calls = []

    def renderer(plan, directory, **kwargs):
        calls.append(plan)
        directory.mkdir()
        master = directory / 'master.wav'
        data = b'fixture receipt; not audio synthesis'
        master.write_bytes(data)
        return {'status': 'complete', 'output': str(master), 'files': [
            {'name': master.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}]}

    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    registry = VoiceRegistry([engine, SimpleNamespace(id='sapi5', voices=engine.legacy_sapi_voices)])
    adapter = p.LocalProduction(root, registry=registry, renderer=renderer)
    service = AssistantService(SimpleNamespace(root=root), production=adapter)
    scope = Scope(output_root=output, max_bytes=2*MIB)
    return SimpleNamespace(adapter=adapter, engine=engine, calls=calls, service=service,
                           scope=scope, root=root, output=output)


def args_for(kind, **kwargs):
    return {'text': 'Original text.' if kind == 'narration' else 'Narrator: Original text.',
            'input_kind': kind, 'voice_ids': [VOICE], **kwargs}


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('kind', ['narration', 'script'])
def test_unreviewed_implicit_language_cannot_enter_durable_queue(context, tool, kind):
    c = context
    args = args_for(kind)
    draft = Plan(c.scope, (Step(tool, args),))
    with pytest.raises(ValueError, match='explicit language'):
        c.service.submit(draft)
    assert c.service.store.identities() == () and not c.calls and not list(c.output.iterdir())
    assert draft.steps[0].arguments == args


@pytest.mark.parametrize('kind', ['narration', 'script'])
@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
def test_unbound_legacy_dispatch_does_not_infer_current_catalogue(context, tool, kind):
    c = context
    args = args_for(kind)
    c.engine.languages = ('en', 'uk')
    with pytest.raises(ValueError, match='explicit language'):
        if tool == 'audio.plan':
            execute(c.service, Step(tool, args), c.scope, workspace=None, cancelled=lambda: False)
        else:
            c.adapter({**args, 'operation_id': 'a'*32, '_artifact_budget_bytes': c.scope.max_bytes},
                      c.output, lambda: False, lambda _: None)
    assert c.engine.reads == 0 and not c.calls and not list(c.output.iterdir())


@pytest.mark.parametrize('kind', ['narration', 'script'])
@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('initial', [('uk','en'), ('en','uk'), ('pl','en')])
@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('stems', [True, False])
def test_reviewed_defaults_survive_catalogue_reorder(context, kind, tool, initial, format, stems):
    c = context
    c.engine.languages = initial
    args = args_for(kind, format=format, stems=stems)
    draft = Plan(c.scope, (Step(tool, args),))
    reviewed = c.service.review(draft)
    selected = reviewed.steps[0].arguments
    assert selected == {**args, 'language': initial[0]}
    expected = c.adapter.plan(selected, max_bytes=c.scope.max_bytes)
    c.engine.languages = tuple(reversed(initial))
    identity = c.service.submit(reviewed)
    reopened = AssistantService(SimpleNamespace(root=c.root), production=c.adapter)
    assert reopened.store.load(identity)['plan_sha256'] == reviewed.digest
    assert not c.calls and not list(c.output.iterdir())
    report = reopened.run(identity)
    assert report.status == 'complete', report.message
    if tool == 'audio.plan':
        assert ProductionPlan.from_dict(report.results[0]['production_plan']) == expected
        assert report.results[0]['studio_defaults'] == {'voice': VOICE, 'language': initial[0]}
        assert not c.calls and not list(c.output.iterdir())
    else:
        assert c.calls == [expected]
        assert report.results[0]['source_sha256'] == expected.source_sha256
    assert draft.steps[0].arguments == args
    assert reopened.store.load(identity)['plan_sha256'] == reviewed.digest


@pytest.mark.parametrize('kind', ['narration', 'script'])
@pytest.mark.parametrize('catalogue_default', ['uk', 'de', None])
def test_unselected_parser_default_is_deterministic_without_discovery(context, kind, catalogue_default):
    c = context
    c.engine.default = catalogue_default
    args = args_for(kind)
    del args['voice_ids']
    plan, defaults = c.adapter.plan_for_studio(args, max_bytes=c.scope.max_bytes)
    assert defaults == {'voice': 'sapi5:default', 'language': 'en'}
    assert all(role.language == 'en' for role in plan.roles)
    assert c.engine.reads == 0 and not c.calls


@pytest.mark.parametrize('form', ['sound', 'clip', 'take'])
def test_unreviewed_assets_cannot_enter_render_queue(context, form):
    c = context
    script = {'sound': '[sound missing.wav]',
              'clip': '[clip missing.wav id=missing start=0 duration=1]',
              'take': '[take missing.wav]\nNarrator: Text.'}[form]
    typed = parse_script(script, voice=VOICE, language='en').to_dict()
    draft = Plan(c.scope, (Step('audio.produce', {'script': typed}),))
    with pytest.raises(ValueError, match='import its local assets'):
        c.service.submit(draft)
    assert c.service.store.identities() == () and not c.calls and not list(c.output.iterdir())
    editable = c.service.review(Plan(c.scope, (Step('audio.plan', {'script': typed}),)))
    assert c.service.submit(editable) in c.service.store.identities()


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('kind', ['narration', 'script'])
def test_persisted_pre_fix_job_requires_new_review(context, tool, kind):
    from carr_library.assistant.state import now
    c = context
    draft = Plan(c.scope, (Step(tool, args_for(kind)),))
    identity = 'b' * 32
    c.service.store.save({'schema': 'carr-assistant-job/1', 'id': identity,
        'data_dir': str(c.root), 'plan': draft.to_dict(), 'plan_sha256': draft.digest,
        'created': now(), 'updated': now(), 'status': 'queued', 'message': '',
        'workspace': None, 'steps': [{'status': 'pending', 'intent': {},
                                      'result': None, 'message': ''}]})
    c.engine.languages = ('en', 'uk')
    reopened = AssistantService(SimpleNamespace(root=c.root), production=c.adapter)
    for _ in range(2):
        report = reopened.run(identity)
        assert report.status == 'failed' and 'explicit language' in report.message
        stored = reopened.store.load(identity)
        assert stored['plan_sha256'] == draft.digest and stored['steps'][0]['result'] is None
    assert c.engine.reads == 0 and not c.calls and not list(c.output.iterdir())


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
@pytest.mark.parametrize('malformed', [None, False, 4, ['en']])
def test_non_string_language_cannot_bypass_execution_guard(context, tool, malformed):
    c = context
    args = args_for('narration', language=malformed)
    with pytest.raises(ValueError, match='explicit language'):
        if tool == 'audio.plan':
            execute(c.service, Step(tool, args), c.scope, workspace=None, cancelled=lambda: False)
        else:
            c.adapter({**args, 'operation_id': 'a'*32, '_artifact_budget_bytes': c.scope.max_bytes},
                      c.output, lambda: False, lambda _: None)
    assert c.engine.reads == 0 and not c.calls and not list(c.output.iterdir())


@pytest.mark.parametrize('tool', ['audio.plan', 'audio.produce'])
def test_cancellation_after_authority_never_publishes_job(context, monkeypatch, tool):
    c = context
    stopped = False
    service = AssistantService(SimpleNamespace(root=c.root), production=c.adapter,
                               validation_cancelled=lambda: stopped)
    draft = Plan(c.scope, (Step(tool, args_for('narration', language='en')),))
    reviewed = service.review(draft)
    attribute = 'require_plan_authority' if tool == 'audio.plan' else 'require_render_authority'
    # Also works against the pre-fix version, where audio.plan had no guard.
    def late_cancel(*args, **kwargs):
        nonlocal stopped
        stopped = True
    monkeypatch.setattr(c.adapter, attribute, late_cancel, raising=False)
    with pytest.raises(InterruptedError, match='before saving'):
        service.submit(reviewed)
    assert service.store.identities() == () and not c.calls and not list(c.output.iterdir())

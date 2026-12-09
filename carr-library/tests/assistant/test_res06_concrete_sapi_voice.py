"""A direct assistant approval must identify the voice, not a mutable OS alias."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.assistant import production as p
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import parse_script

MIB = 1024 ** 2
ALIASES = ('sapi5:default', 'sapi5-32:default')
CONCRETE = 'sapi5:0123456789abcdef01234567'


class Catalogue:
    id = 'sapi5'

    def __init__(self):
        self.reads = 0

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return (Voice(id=CONCRETE, name=CONCRETE, engine='sapi5', available=True,
                      languages=('en',), controls=('rate', 'volume')),)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    engine = Catalogue()
    calls = []

    def runtime(*args):
        calls.append('runtime')
        return Path('fixture-ffmpeg')

    def forbidden(*args, **kwargs):
        calls.append('render')
        pytest.fail('A rejected or reviewed operation must not invoke the renderer.')

    monkeypatch.setattr(p, 'resolve_ffmpeg', runtime)
    adapter = p.LocalProduction(private, registry=VoiceRegistry([engine]), renderer=forbidden)
    return adapter, engine, output, calls


def args_for(alias, form):
    if form == 'literal':
        return {'text': 'Original text.', 'voice_ids': [alias], 'language': 'en'}
    script = f'[role Actor voice={alias} language=en]\nActor: Original text.'
    if form == 'script':
        return {'text': script, 'input_kind': 'script', 'language': 'en', 'voice_ids': [CONCRETE]}
    return {'script': parse_script(script, voice=CONCRETE, language='en').to_dict()}


@pytest.mark.parametrize('alias', ALIASES)
@pytest.mark.parametrize('form', ['literal', 'script', 'typed'])
def test_direct_review_rejects_mutable_default(fixture, alias, form):
    adapter, engine, output, calls = fixture
    args = args_for(alias, form)
    with pytest.raises(ValueError, match='concrete local voice.*'+alias):
        adapter.review_audio_choices(args, max_bytes=2*MIB, render=True)
    assert engine.reads == 0 and not calls and not list(output.iterdir())


@pytest.mark.parametrize('alias', ALIASES)
def test_legacy_dispatch_cannot_use_unbound_default(fixture, alias):
    adapter, engine, output, calls = fixture
    args = {**args_for(alias, 'typed'), 'operation_id': 'a'*32, '_artifact_budget_bytes': 2*MIB}
    with pytest.raises(ValueError, match='concrete local voice.*'+alias):
        adapter(args, output, lambda: False, lambda _: None)
    assert engine.reads == 0 and not calls and not list(output.iterdir())


@pytest.mark.parametrize('alias', ALIASES)
def test_editable_plan_can_keep_default_without_speech_runtime(fixture, alias):
    adapter, engine, output, calls = fixture
    args = args_for(alias, 'typed')
    assert adapter.review_audio_choices(args, max_bytes=2*MIB, render=False) is args
    assert adapter.plan(args, max_bytes=2*MIB).synthesis_roles == frozenset({'Actor'})
    assert engine.reads == 0 and not calls and not list(output.iterdir())


def test_unselected_text_preview_stays_inert_until_voice_binding(fixture):
    from carr_library.assistant.models import Plan, Scope, Step
    from carr_library.assistant.service import AssistantService
    adapter, engine, output, calls = fixture
    service = AssistantService(SimpleNamespace(root=adapter.private_root), production=adapter)
    args = {'text': 'Original text.', 'language': 'en'}
    draft = Plan(Scope(output_root=output, max_bytes=2*MIB), (Step('audio.produce', args),))
    assert service.review(draft) == draft
    assert service.store.identities() == () and engine.reads == 0
    with pytest.raises(ValueError, match='concrete local voice.*sapi5:default'):
        service.submit(draft)
    assert service.store.identities() == ()
    chosen = Plan(draft.scope, (Step('audio.produce', {**args, 'voice_ids': [CONCRETE]}),))
    approved = service.review(chosen)
    identity = service.submit(approved)
    assert service.store.load(identity)['plan_sha256'] == approved.digest
    assert service.store.load(identity)['status'] == 'queued'
    assert draft.steps[0].arguments == args
    assert engine.reads == 2 and not calls and not list(output.iterdir())


def test_unused_default_and_voice_free_script_are_not_blocked(fixture):
    adapter, engine, output, calls = fixture
    args = {'text': '[pause 0.1]', 'input_kind':'script', 'language':'en'}
    assert adapter.review_audio_choices(args, max_bytes=2*MIB, render=True) == args
    assert engine.reads == 0
    args = {'text': f'[role Unused voice=sapi5:default language=en]\nNarrator: Text.',
            'input_kind':'script', 'language':'en', 'voice_ids':[CONCRETE]}
    assert adapter.review_audio_choices(args, max_bytes=2*MIB, render=True) == args
    assert engine.reads == 1 and not calls and not list(output.iterdir())


def test_sapi_integral_rate_is_accepted(fixture):
    adapter, _, output, calls = fixture
    args = {'text': f'[role Narrator voice={CONCRETE} language=en rate=2]\nNarrator: Text.',
            'input_kind':'script', 'language':'en', 'voice_ids':[CONCRETE]}
    assert adapter.review_audio_choices(args, max_bytes=2*MIB, render=True) == args
    assert not calls and not list(output.iterdir())

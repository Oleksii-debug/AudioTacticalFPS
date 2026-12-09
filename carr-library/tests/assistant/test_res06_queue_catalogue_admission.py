"""An approved production must still name a usable voice when it enters the queue.

Synthetic catalogue and inert renderer; no installed model or native UI needed.
"""
from types import SimpleNamespace
from pathlib import Path

import pytest
from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import parse_script

VOICE = 'fixture:voice'
MIB = 1024 ** 2


def voice(identity=VOICE, *, available=True, languages=('en', 'uk'), controls=('rate', 'pitch', 'volume')):
    return Voice(id=identity, name=identity, engine='fixture',
                 available=available, languages=languages, controls=controls)


class Catalogue:
    id = 'fixture'

    def __init__(self):
        self.rows = [voice()]
        self.reads = 0
        self.on_read = lambda: None

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        self.on_read()
        return tuple(self.rows)


@pytest.fixture
def context(tmp_path):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    source = tmp_path / 'source.txt'
    source.write_text('The original remains unchanged.', encoding='utf-8')
    original = source.read_bytes()
    engine = Catalogue()
    calls = []

    def forbidden(*args, **kwargs):
        calls.append('render')
        pytest.fail('Queue admission cannot render.')

    adapter = LocalProduction(root, registry=VoiceRegistry([engine]), renderer=forbidden)
    service = AssistantService(SimpleNamespace(root=root), production=adapter)
    scope = Scope(output_root=output, max_bytes=8*MIB)
    return SimpleNamespace(root=root, output=output, source=source, original=original,
        engine=engine, adapter=adapter, service=service, scope=scope, calls=calls)


def args_for(form, *, language='en', rate=0, voice_id=VOICE):
    if form == 'narration':
        assert rate == 0
        return {'text': 'Original text.', 'voice_ids': [voice_id], 'language': language}
    script = f'[role Actor voice={voice_id} language={language} rate={rate}]\nActor: Original text.'
    if form == 'script':
        return {'text': script, 'input_kind': 'script', 'voice_ids': [voice_id], 'language': language}
    return {'script': parse_script(script, voice=voice_id, language=language).to_dict()}


def no_publication(c):
    assert c.service.store.identities() == ()
    assert not c.calls and not list(c.output.iterdir())
    assert c.source.read_bytes() == c.original


@pytest.mark.parametrize('form', ['narration', 'script', 'typed'])
@pytest.mark.parametrize('prior_review', [False, True])
@pytest.mark.parametrize('failure', ['missing', 'unavailable', 'duplicate', 'language', 'empty_languages'])
def test_catalogue_changed_or_bypassed_review(context, form, prior_review, failure):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(form)),))
    approved = c.service.review(draft) if prior_review else draft
    before = approved.to_dict()
    c.engine.rows = {'missing': [], 'unavailable': [voice(available=False)],
        'duplicate': [voice(), voice()], 'language': [voice(languages=('uk',))],
        'empty_languages': [voice(languages=())]}[failure]
    with pytest.raises(ValueError):
        c.service.submit(approved)
    no_publication(c)
    assert approved.to_dict() == before
    assert c.engine.reads == 1 + int(prior_review)


@pytest.mark.parametrize('form', ['script', 'typed'])
@pytest.mark.parametrize('prior_review', [False, True])
def test_removed_native_control_prevents_submission(context, form, prior_review):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(form, rate=2)),))
    approved = c.service.review(draft) if prior_review else draft
    c.engine.rows = [voice(controls=('volume',))]
    with pytest.raises(ValueError, match='native control'):
        c.service.submit(approved)
    no_publication(c)


@pytest.mark.parametrize('form', ['narration', 'script', 'typed'])
@pytest.mark.parametrize('prior_review', [False, True])
def test_valid_concrete_voice_queues_without_rendering(context, form, prior_review):
    c = context
    draft = Plan(c.scope, (Step('audio.produce', args_for(form)),))
    approved = c.service.review(draft) if prior_review else draft
    c.engine.rows = [voice(languages=('uk', 'en'))]
    identity = c.service.submit(approved)
    stored = c.service.store.load(identity)
    assert stored['status'] == 'queued' and stored['plan_sha256'] == approved.digest
    assert c.engine.reads == 1 + int(prior_review)
    assert not c.calls and not list(c.output.iterdir())
    assert c.source.read_bytes() == c.original


@pytest.mark.parametrize('form', ['script', 'typed'])
def test_editable_plan_can_keep_uninstalled_voice(context, form):
    c = context
    args = args_for(form, voice_id='fixture:uninstalled')
    draft = Plan(c.scope, (Step('audio.plan', args),))
    c.engine.rows = []
    identity = c.service.submit(draft)
    assert c.service.store.load(identity)['plan_sha256'] == draft.digest
    assert c.engine.reads == 0 and not c.calls


def test_pause_only_queue_does_not_initialize_voice_catalogue(context):
    c = context
    c.engine.rows = []
    c.engine.on_read = lambda: pytest.fail('Voice-free project must not enumerate speech.')
    plan = Plan(c.scope, (Step('audio.produce', {'text': '[pause 0.1]', 'input_kind': 'script'}),))
    identity = c.service.submit(plan)
    assert c.service.store.load(identity)['status'] == 'queued' and c.engine.reads == 0


def test_cancellation_during_catalogue_admission_prevents_queue_publication(context):
    c = context
    stopped = False
    def stop():
        nonlocal stopped
        stopped = True
    c.engine.on_read = stop
    c.service = AssistantService(SimpleNamespace(root=c.root), production=c.adapter,
        validation_cancelled=lambda: stopped)
    draft = Plan(c.scope, (Step('audio.produce', args_for('narration')),))
    with pytest.raises(InterruptedError):
        c.service.submit(draft)
    no_publication(c)

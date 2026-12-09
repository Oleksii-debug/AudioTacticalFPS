"""Assistant admission of effective dialogue languages; no model inference."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.assistant import production as p
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.production import parse_script

MIB = 1024 ** 2
VOICE = 'fixture:voice'


class Catalogue:
    id = 'fixture'

    def __init__(self, languages):
        self.languages = languages
        self.reads = 0

    def voices(self, *, cancelled=lambda: False):
        self.reads += 1
        return (Voice(id=VOICE, name=VOICE, engine=self.id,
                      languages=self.languages, available=True),)


def setup(tmp_path, monkeypatch, languages):
    root = tmp_path / 'private'
    root.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    engine = Catalogue(languages)
    def forbidden(*args, **kwargs):
        pytest.fail('A rejected or reviewed operation must not invoke the renderer.')
    adapter = p.LocalProduction(root, registry=VoiceRegistry([engine]), renderer=forbidden)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    return adapter, engine, output


def args_for(script, *, language='uk'):
    return {'text': script, 'input_kind': 'script', 'voice_ids': [VOICE], 'language': language}


@pytest.mark.parametrize('arguments', [
    args_for('Текст.', language='pl'),
    args_for('[language pl]\nNarrator: Text.'),
    args_for('[role Actor voice=fixture:voice language=pl]\nActor: Text.'),
    {'script': parse_script('[language pl]\nNarrator: Text.', voice=VOICE, language='uk').to_dict()},
    {'text': 'Text.', 'voice_ids': [VOICE], 'language': 'pl'},
])
def test_review_rejects_unadvertised_effective_language(tmp_path, monkeypatch, arguments):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk', 'en'))
    with pytest.raises(ValueError, match='advertise.*language'):
        adapter.review_audio_choices(arguments, max_bytes=2 * MIB, render=True)
    assert engine.reads == 1 and not list(output.iterdir())


@pytest.mark.parametrize('languages', [(), None, 'uk', ('en', None)])
def test_review_rejects_missing_or_malformed_language_inventory(tmp_path, monkeypatch, languages):
    adapter, engine, output = setup(tmp_path, monkeypatch, languages)
    # The receiver registry rejects the entire malformed catalogue before
    # the assistant can check effective languages on an admitted voice.
    with pytest.raises(ValueError, match=r'^Choose a currently available, unambiguous local voice: fixture:voice


def test_dispatch_rechecks_removed_language_after_review(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk', 'en'))
    approved = adapter.review_audio_choices(args_for('[language en]\nNarrator: Text.'), max_bytes=2 * MIB, render=True)
    engine.languages = ('uk',)
    with pytest.raises(ValueError, match='advertise.*language'):
        adapter({**approved, 'operation_id': 'a' * 32, '_artifact_budget_bytes': 2 * MIB}, output,
                lambda: False, lambda _: None)
    assert engine.reads == 2 and not list(output.iterdir())


@pytest.mark.parametrize('script, language', [
    ('[language en-US]\nNarrator: Text.\nNarrator: Текст.', 'uk-UA'),
    ('[role Actor voice=fixture:voice language=pl]\n[language uk]\nActor: Текст.', 'uk'),
    ('[role Unused voice=fixture:voice language=pl]\nNarrator: Текст.', 'uk'),
])
def test_review_accepts_advertised_effective_languages(tmp_path, monkeypatch, script, language):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('UK_ua', 'en-GB'))
    args = args_for(script, language=language)
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=True) == args
    assert engine.reads == 1 and not list(output.iterdir())


def test_detached_plan_can_keep_unavailable_language_for_manual_edit(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk',))
    args = args_for('[language pl]\nNarrator: Text.')
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=False) == args
    assert engine.reads == 0 and not list(output.iterdir())


@pytest.mark.parametrize('arguments', [
    args_for('Текст.', language='uk-'),
    args_for('[role Actor voice=fixture:voice language=uk-abc!]\nActor: Текст.'),
    {'text': 'Text.', 'language': 'en-123456789'},
    {'script': parse_script('Narrator: Text.', voice=VOICE, language='uk-').to_dict()},
])
def test_invalid_effective_language_is_rejected_even_for_detached_plan(tmp_path, monkeypatch, arguments):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk', 'en'))
    with pytest.raises(ValueError, match='Use a language code'):
        adapter.plan_for_studio(arguments, max_bytes=2 * MIB)
    assert engine.reads == 0 and not list(output.iterdir())


def test_invalid_unused_role_default_does_not_override_valid_line(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk',))
    args = args_for('[role Actor voice=fixture:voice language=uk-]\n[language uk]\nActor: Текст.')
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=True) == args
    assert engine.reads == 1 and not list(output.iterdir())


@pytest.mark.parametrize('availability', [None, 0, 1, 'false', 'true', [], {}])
def test_review_rejects_nonboolean_voice_availability(availability):
    row = SimpleNamespace(id=VOICE, available=availability)
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        p._review_voice([row], VOICE)


def test_review_retains_legacy_missing_availability_and_true():
    for row in (SimpleNamespace(id=VOICE), SimpleNamespace(id=VOICE, available=True)):
        assert p._review_voice([row], VOICE) is row


@pytest.mark.parametrize('languages', [('uk-',), ('uk-abc!',), ('uk-123456789',), ('uk', None)])
def test_review_rejects_malformed_legacy_language_inventory(languages):
    plan = parse_script('Narrator: Текст.', voice=VOICE, language='uk')
    row = SimpleNamespace(id=VOICE, languages=languages, available=True)
    with pytest.raises(ValueError, match='advertise.*language'):
        p._review_synthesis_languages(plan, {VOICE: row}, lambda: False)
):
        adapter.review_audio_choices(args_for('Текст.'), max_bytes=2 * MIB, render=True)
    registry = adapter._registry()
    assert registry.voices() == ()
    assert any(notice['engine'] == engine.id and notice['available'] is False
               and notice['reason'] == 'The configured local engine could not enumerate usable voices.'
               for notice in registry.notices)
    assert engine.reads == 1 and not list(output.iterdir())


def test_dispatch_rechecks_removed_language_after_review(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk', 'en'))
    approved = adapter.review_audio_choices(args_for('[language en]\nNarrator: Text.'), max_bytes=2 * MIB, render=True)
    engine.languages = ('uk',)
    with pytest.raises(ValueError, match='advertise.*language'):
        adapter({**approved, 'operation_id': 'a' * 32, '_artifact_budget_bytes': 2 * MIB}, output,
                lambda: False, lambda _: None)
    assert engine.reads == 2 and not list(output.iterdir())


@pytest.mark.parametrize('script, language', [
    ('[language en-US]\nNarrator: Text.\nNarrator: Текст.', 'uk-UA'),
    ('[role Actor voice=fixture:voice language=pl]\n[language uk]\nActor: Текст.', 'uk'),
    ('[role Unused voice=fixture:voice language=pl]\nNarrator: Текст.', 'uk'),
])
def test_review_accepts_advertised_effective_languages(tmp_path, monkeypatch, script, language):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('UK_ua', 'en-GB'))
    args = args_for(script, language=language)
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=True) == args
    assert engine.reads == 1 and not list(output.iterdir())


def test_detached_plan_can_keep_unavailable_language_for_manual_edit(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk',))
    args = args_for('[language pl]\nNarrator: Text.')
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=False) == args
    assert engine.reads == 0 and not list(output.iterdir())


@pytest.mark.parametrize('arguments', [
    args_for('Текст.', language='uk-'),
    args_for('[role Actor voice=fixture:voice language=uk-abc!]\nActor: Текст.'),
    {'text': 'Text.', 'language': 'en-123456789'},
    {'script': parse_script('Narrator: Text.', voice=VOICE, language='uk-').to_dict()},
])
def test_invalid_effective_language_is_rejected_even_for_detached_plan(tmp_path, monkeypatch, arguments):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk', 'en'))
    with pytest.raises(ValueError, match='Use a language code'):
        adapter.plan_for_studio(arguments, max_bytes=2 * MIB)
    assert engine.reads == 0 and not list(output.iterdir())


def test_invalid_unused_role_default_does_not_override_valid_line(tmp_path, monkeypatch):
    adapter, engine, output = setup(tmp_path, monkeypatch, ('uk',))
    args = args_for('[role Actor voice=fixture:voice language=uk-]\n[language uk]\nActor: Текст.')
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=True) == args
    assert engine.reads == 1 and not list(output.iterdir())


@pytest.mark.parametrize('availability', [None, 0, 1, 'false', 'true', [], {}])
def test_review_rejects_nonboolean_voice_availability(availability):
    row = SimpleNamespace(id=VOICE, available=availability)
    with pytest.raises(ValueError, match='available, unambiguous local voice'):
        p._review_voice([row], VOICE)


def test_review_retains_legacy_missing_availability_and_true():
    for row in (SimpleNamespace(id=VOICE), SimpleNamespace(id=VOICE, available=True)):
        assert p._review_voice([row], VOICE) is row


@pytest.mark.parametrize('languages', [('uk-',), ('uk-abc!',), ('uk-123456789',), ('uk', None)])
def test_review_rejects_malformed_legacy_language_inventory(languages):
    plan = parse_script('Narrator: Текст.', voice=VOICE, language='uk')
    row = SimpleNamespace(id=VOICE, languages=languages, available=True)
    with pytest.raises(ValueError, match='advertise.*language'):
        p._review_synthesis_languages(plan, {VOICE: row}, lambda: False)

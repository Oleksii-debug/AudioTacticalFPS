"""Source-level tests for a detached, exactly reconstructed legacy Studio copy."""
from dataclasses import replace
import inspect

import pytest
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


SOURCE = ('[role Narrator voice=explicit:narrator language=en]\n'
          'Narrator: Hello.\n[pause 1.5]\nAlice: Привіт.\n'
          '[role Bob pan=left]\nBob: Test.\n'
          '[role Carol voice=explicit:carol language=pl]\nCarol: Dzień dobry.')


@pytest.mark.parametrize('voice,language', [('local:alice', 'uk'), ('explicit:narrator', 'uk'),
                                            ('local:alice', 'en')])
@pytest.mark.parametrize('ending', ['\n', '\r\n'])
def test_legacy_defaults_reconstructed(tmp_path, voice, language, ending):
    source = SOURCE.replace('\n', ending)
    original = replace(parse_script(source, voice=voice, language=language, title='Scene'),
                       output_format='flac', export_stems=False, disk_budget_bytes=8*1024**2)
    before = original.to_dict()
    controller = StudioController.from_production_plan(tmp_path, original)
    assert (controller.voice, controller.language) == (voice, language)
    assert controller.plan() == original
    assert original.to_dict() == before
    assert controller.script == source
    # A subsequent explicit edit can use the recovered defaults without touching the old plan.
    edited = parse_script(source + ending + 'New role: Edited.', title=original.title,
                          voice=controller.voice, language=controller.language)
    assert edited.roles[-1].voice == voice and edited.roles[-1].language == language
    assert original.original_script == source


def test_exact_narrator_defaults_unchanged(tmp_path):
    original = parse_script(SOURCE, voice='explicit:narrator', language='en')
    controller = StudioController.from_production_plan(tmp_path, original)
    assert controller.plan() == original
    assert controller.voice == 'explicit:narrator'


def test_conflicting_role_values_fail_closed(tmp_path):
    original = parse_script(SOURCE, voice='local:alice', language='uk')
    roles = tuple(replace(role, voice='local:other') if role.name == 'Bob' else role
                  for role in original.roles)
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, replace(original, roles=roles))


def test_changed_line_payload_cannot_be_inferred_away(tmp_path):
    original = parse_script(SOURCE, voice='local:alice', language='uk')
    scene = original.scenes[0]
    events = tuple(replace(event, text='Changed text') if getattr(event, 'role', None) == 'Alice'
                   else event for event in scene.events)
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, replace(original, scenes=(replace(scene, events=events),)))


def test_changed_role_pan_cannot_be_inferred_away(tmp_path):
    original = parse_script(SOURCE, voice='local:alice', language='uk')
    roles = tuple(replace(role, pan=0.5) if role.name == 'Bob' else role for role in original.roles)
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, replace(original, roles=roles))


def test_explicit_defaults_never_overridden(tmp_path):
    if 'studio_defaults' not in inspect.signature(StudioController.from_production_plan).parameters:
        pytest.skip('Exact-default metadata is introduced by the existing integration candidate.')
    original = parse_script(SOURCE, voice='local:alice', language='uk')
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, original,
            studio_defaults={'voice': 'explicit:narrator', 'language': 'en'})
    controller = StudioController.from_production_plan(tmp_path, original,
            studio_defaults={'voice': 'local:alice', 'language': 'uk'})
    assert controller.plan() == original

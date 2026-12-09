"""Replay the complex Qwen 7B failures without invoking a model or renderer."""
import json

import pytest

from carr_library.assistant import llm
from carr_library.assistant.models import Scope
from carr_library.audio.models import Line, Pause
from carr_library.audio.production import parse_script


def test_prompt_distinguishes_missing_audio_input_from_search():
    assert '"steps":[]' in llm.SYSTEM
    assert 'Do not substitute evidence.search, library.search' in llm.SYSTEM
    assert 'voice= option is REQUIRED' in llm.SYSTEM


@pytest.mark.parametrize('missing', ['voice ID', 'recording', 'asset filename'])
def test_empty_steps_is_clarification_not_authority(missing):
    with pytest.raises(llm.PlanNeedsInput, match=missing):
        llm.parse_local_proposal(json.dumps({
            'schema': 'carr-assistant-plan/1', 'summary': 'Select ' + missing,
            'steps': []}), Scope())


def test_truncated_real_model_response_still_rejected():
    raw = '{"schema":"carr-assistant-plan/1","summary":"Scene","steps":[{"tool":"audio.plan","arguments":{"text":"Hello","input_kind":"script"}]}'
    with pytest.raises(ValueError, match='valid bounded JSON'):
        llm.parse_local_proposal(raw, Scope())


@pytest.mark.parametrize('invalid', ['filename="bed.wav"', 'asset="bed.wav"'])
def test_invalid_clip_option_does_not_alias_selected_filename(invalid):
    # The parser treats this token as a filename, never as an option.
    script = 'Narrator: Hello.\n[clip ' + invalid + ' start=0 duration=0.2 gain_db=-18 track=ambience]'
    try:
        plan = parse_script(script)
    except ValueError:
        return
    assert plan.scenes[0].clips[0].asset != 'bed.wav'


@pytest.mark.parametrize('language,first,delivery,mood', [
    ('en', 'Is it ready?', 'question', 'calm'),
    ('uk', 'Їжак і ґедзь.', 'ironic', 'suspense'),
])
@pytest.mark.parametrize('explicit_voices', [True, False])
def test_scene_grammar_and_active_roles(language, first, delivery, mood, explicit_voices):
    voice_a = ' voice="flite:awb"' if explicit_voices else ''
    voice_b = ' voice="flite:kal"' if explicit_voices else ''
    script = (
        '[output format=wav sample_rate=24000 stems=true]\n'
        f'[role Alice{voice_a} language={language} pan=left]\n'
        f'[role Bob{voice_b} language=en pan=right]\n'
        f'[music mood={mood} tempo=90 gain=0.1 seed=7]\n'
        f'[delivery profile={delivery}]\nAlice: {first}\n'
        '[pause 0.25]\nBob: Ready.\n'
        '[clip "bed.wav" start=0 duration=0.2 gain_db=-18 track=ambience]'
    )
    plan = parse_script(script)
    scene, = plan.scenes
    active = {e.role for e in scene.events if isinstance(e, Line)}
    roles = [r for r in plan.roles if r.name in active]
    assert [(r.name, r.language, r.pan) for r in roles] == [
        ('Alice', language, -1), ('Bob', 'en', 1)]
    assert [r.voice for r in roles] == (
        ['flite:awb', 'flite:kal'] if explicit_voices else ['sapi5:default'] * 2)
    assert 'Narrator' in {r.name for r in plan.roles} - active
    a, pause, b = scene.events
    assert a.text == first and a.delivery.profile == delivery
    assert isinstance(pause, Pause) and pause.seconds == .25 and b.text == 'Ready.'
    assert (scene.music.mood, scene.music.tempo, scene.music.gain, scene.music.seed) == (mood, 90, .1, 7)
    clip, = scene.clips
    assert (clip.asset, clip.track, clip.start, clip.duration, clip.gain_db) == ('bed.wav', 'ambience', 0, .2, -18)
    assert plan.original_script == script


def test_prompt_clip_example_is_accepted_by_real_parser():
    example, = [line for line in llm.SYSTEM.splitlines() if line.startswith('[clip ')]
    plan = parse_script('Narrator: Hello.\n' + example)
    assert plan.scenes[0].clips[0].asset == 'example.wav'
    assert 'Never write filename= or asset=' in llm.SYSTEM

"""Exact source selection is a separate, opt-in, review-only wire contract."""
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from carr_library.assistant.llm import (
    PlanNeedsInput, local_plan_request, parse_local_proposal,
)
from carr_library.assistant.models import Scope


def selected():
    return {'tool': 'audio.plan', 'arguments': {'selected_source': 'script'}}


def wire(steps, **extra):
    return json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Review',
                       'steps': steps, **extra}, ensure_ascii=False)


@pytest.mark.parametrize('source', [
    'Текст\nLine\n', 'Текст\r\nLine', 'a\n\n', 'a\\n', 'emoji 🎵\n',
    'no final LF', '\ufeffText\n', '[role A voice="local:voice" language=uk]\nA: Так.\n',
])
def test_exact_selected_source_becomes_normal_typed_plan(source, tmp_path):
    scope = Scope(output_root=tmp_path)
    draft = parse_local_proposal(wire([selected()]), scope, selected_script=source)
    assert draft.scope is scope
    assert draft.steps[0].to_dict() == {
        'tool': 'audio.plan', 'arguments': {'text': source, 'input_kind': 'script'}}
    assert draft.steps[0].arguments['text'].encode('utf-8') == source.encode('utf-8')
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('steps', [
    [{'tool': 'audio.produce', 'arguments': {'selected_source': 'script'}}],
    [selected(), {'tool': 'voice.list', 'arguments': {}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': 'other'}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': True}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': 'script', 'text': 'altered'}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': 'script', 'voice_ids': ['invented']}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': 'script', 'language': 'en'}}],
    [{'tool': 'audio.plan', 'arguments': {'selected_source': 'script', 'format': 'mp3'}}],
    [{'tool': 'audio.plan', 'arguments': {'text': 'replacement', 'input_kind': 'script'}}],
    [{'tool': 'audio.plan'}], {'tool': 'audio.plan'}, None,
])
def test_selected_source_rejects_any_other_model_authority(steps):
    with pytest.raises(ValueError):
        parse_local_proposal(wire(steps), Scope(), selected_script='Original\n')


def test_clarification_does_not_bind_or_submit():
    with pytest.raises(PlanNeedsInput):
        parse_local_proposal(wire([]), Scope(), selected_script='Original\n')


def test_source_reference_without_caller_selection_is_rejected():
    with pytest.raises(ValueError, match='No caller-selected'):
        parse_local_proposal(wire([selected()]), Scope())


def test_legacy_literal_wire_is_not_rewritten():
    args = {'text': 'Текст\n', 'input_kind': 'script'}
    assert parse_local_proposal(wire([{'tool': 'audio.plan', 'arguments': args}]),
                                Scope()).steps[0].arguments == args


@pytest.mark.parametrize('source', ['', '   ', 'NUL\x00', '\ud800', '"' * (3 * 1024 * 1024)],
                         ids=['empty', 'blank', 'nul', 'surrogate', 'oversized-escaped-source'])
def test_invalid_source_rejected_before_request(source):
    with pytest.raises((ValueError, UnicodeError)):
        local_plan_request('Open draft', selected_script=source)


def test_request_approval_is_bound_to_source_without_transmitting_script():
    profile = SimpleNamespace(fingerprint='fixture-profile')
    source = 'Confidential selected fixture. local-private:voice\n'
    one = local_plan_request('Open draft', selected_script=source)
    two = local_plan_request('Open draft', selected_script=source[:-1])
    normal = local_plan_request('Open draft')
    assert source.strip() not in one.text
    assert 'local-private:voice' not in one.text
    assert sha256(source.encode()).hexdigest() in one.text
    assert len({one.fingerprint(profile), two.fingerprint(profile),
                normal.fingerprint(profile)}) == 3
    assert local_plan_request('Open draft', selected_script=source).fingerprint(profile) == one.fingerprint(profile)


@pytest.mark.parametrize('payload', [
    '{"schema":"carr-assistant-plan/1","summary":"a","summary":"b","steps":[]}',
    '{"schema":"carr-assistant-plan/1","summary":"x","steps":[{"tool":"audio.plan","arguments":{"selected_source":"other","selected_source":"script"}}]}',
    '{"schema":"carr-assistant-plan/1","summary":"x","steps":[{"tool":"audio.plan","arguments":{"selected_source":"script"}}],"scope":{}}',
    '{"schema":"carr-assistant-plan/1","summary":"x","steps":[',
])
def test_bound_mode_retains_strict_wire_validation(payload):
    with pytest.raises(ValueError):
        parse_local_proposal(payload, Scope(), selected_script='Original\n')


def test_selected_script_and_draft_metadata_compose_without_narration():
    from carr_library.assistant.llm import AudioDraftSelection, _apply_audio_draft_selection
    source = 'A: exact text\r\n'
    choice = AudioDraftSelection(title='My episode', language='uk', stems=False)
    profile = SimpleNamespace(fingerprint='fixture-profile')
    one = local_plan_request('Open draft', selected_script=source, audio_selection=choice)
    two = local_plan_request('Open draft', selected_script=source)
    assert one.fingerprint(profile) != two.fingerprint(profile)
    assert source.strip() not in one.text
    plan = parse_local_proposal(wire([selected()]), Scope(), selected_script=source)
    derived = _apply_audio_draft_selection(plan, choice)
    assert derived.steps[0].arguments == {'text': source, 'input_kind': 'script', 'title': 'My episode', 'language': 'uk', 'stems': False}


def test_selected_script_rejects_competing_narration_before_request():
    from carr_library.assistant.llm import AudioDraftSelection
    with pytest.raises(ValueError, match='not both'):
        local_plan_request('Open draft', selected_script='A: exact\n', audio_selection=AudioDraftSelection(narration_text='Different'))

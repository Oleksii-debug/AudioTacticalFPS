"""The audio.plan tool must preserve its actual script-parser defaults."""
from dataclasses import replace
from types import SimpleNamespace
import copy

import pytest
from carr_library.assistant.local_tools import execute
from carr_library.assistant.models import Scope, Step
from carr_library.assistant.production import LocalProduction
from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import parse_script


SCRIPT = ('[role Narrator voice=explicit:narrator language=en]\n'
          'Narrator: Hello.\n[pause 1.5]\nAlice: Привіт.\n'
          '[role Bob pan=left]\nBob: Test.')
BUDGET = 8 * 1024**2


class Registry:
    def __init__(self):
        self.calls = 0
        self.languages = ('uk', 'en')

    def voices(self, *, cancelled=lambda: False):
        self.calls += 1
        return (SimpleNamespace(id='local:alice', languages=self.languages),)


def run(production, arguments, *, cancelled=lambda: False, max_bytes=BUDGET):
    return execute(SimpleNamespace(production=production), Step('audio.plan', arguments),
                   Scope(max_bytes=max_bytes), workspace=None, cancelled=cancelled)


@pytest.mark.parametrize('language', [None, 'uk', 'pl'])
@pytest.mark.parametrize('line_ending', ['\n', '\r\n'])
def test_exact_inherited_defaults_reconstruct_script(tmp_path, language, line_ending):
    registry = Registry()
    production = LocalProduction(tmp_path, registry=registry)
    source = SCRIPT.replace('\n', line_ending)
    args = dict(text=source, input_kind='script', voice_ids=['local:alice'],
                title='Reviewed scene', format='flac', stems=False)
    if language is not None:
        args['language'] = language
    original = copy.deepcopy(args)
    if language is None:
        # A low-level execution call cannot bypass the review that freezes the
        # implicit parser language. Reordering the catalogue after review must
        # not change the stored defaults.
        with pytest.raises(ValueError, match='explicit language'):
            run(production, args)
        assert registry.calls == 0
    approved = production.review_audio_choices(args, max_bytes=BUDGET, render=False)
    registry.languages = ('en', 'uk')
    result = run(production, approved)
    assert registry.calls == (1 if language is None else 0)
    assert args == original and result['rendered'] is False
    expected = dict(voice='local:alice', language=language or 'uk')
    assert result['studio_defaults'] == expected
    reviewed = ProductionPlan.from_dict(result['production_plan'])
    assert reviewed.original_script == source
    assert reviewed.roles[0].voice == 'explicit:narrator'
    assert reviewed.roles[1].voice == 'local:alice'
    # Same parser and output-option reconstruction used by Audio Studio.
    restored = parse_script(source, title=reviewed.title, **result['studio_defaults'])
    restored = replace(restored, output_format=reviewed.output_format,
        sample_rate=reviewed.sample_rate, export_stems=reviewed.export_stems,
        disk_budget_bytes=reviewed.disk_budget_bytes)
    assert restored == reviewed == production.plan(approved, max_bytes=BUDGET)
    assert registry.calls == (1 if language is None else 0)
    wrong = parse_script(source, title=reviewed.title, voice=reviewed.roles[0].voice,
                         language=reviewed.roles[0].language)
    assert wrong.roles != reviewed.roles
    changed = parse_script(source + line_ending + 'Alice: Edited', title=reviewed.title, **expected)
    assert changed.original_script != reviewed.original_script
    assert reviewed.original_script == source


def test_structured_input_does_not_invent_missing_defaults(tmp_path):
    registry = Registry()
    production = LocalProduction(tmp_path, registry=registry)
    plan = parse_script(SCRIPT, voice='local:alice', language='uk')
    result = run(production, {'script': plan.to_dict()})
    assert 'studio_defaults' not in result
    assert ProductionPlan.from_dict(result['production_plan']).roles == plan.roles
    assert registry.calls == 0


def test_older_custom_adapter_keeps_previous_contract():
    plan = parse_script(SCRIPT, voice='local:alice', language='uk')
    calls = []
    class Older:
        def plan(self, args, *, max_bytes, cancelled):
            calls.append(max_bytes)
            return plan
    result = run(Older(), {'text': SCRIPT, 'input_kind': 'script'})
    assert 'studio_defaults' not in result and result['rendered'] is False
    assert calls == [BUDGET]
    assert ProductionPlan.from_dict(result['production_plan']) == plan


def test_cancelled_plan_not_serialized():
    stopped = False
    class Plan:
        def to_dict(self):
            pytest.fail('A cancelled plan must not be serialized.')
    class Older:
        def plan(self, args, *, max_bytes, cancelled):
            nonlocal stopped
            stopped = True
            return Plan()
    with pytest.raises(InterruptedError):
        run(Older(), {'text': SCRIPT}, cancelled=lambda: stopped)


def test_parser_defaults_count_toward_existing_result_budget():
    class Plan:
        def to_dict(self):
            return {'text': 'x' * 50}
    class Producer:
        def plan(self, args, *, max_bytes, cancelled):
            return Plan()
        def plan_for_studio(self, args, *, max_bytes, cancelled):
            return Plan(), {'voice': 'x' * 500, 'language': 'uk'}
    with pytest.raises(ValueError, match='byte budget'):
        run(Producer(), {'text': 'Hi'}, max_bytes=200)

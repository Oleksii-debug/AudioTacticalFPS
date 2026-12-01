"""Component tests: typed effect-result handoff, with controlled parser/editor."""
from hashlib import sha256
from types import ModuleType, SimpleNamespace
import sys
import pytest
from carr_library.assistant import local_tools
from carr_library.assistant.models import Scope, Step


@pytest.fixture
def route(monkeypatch):
    calls = []
    source = 'Narrator: Привіт!\n[pause 1]\nNarrator: Hello.'
    edited = '[effect Narrator gain gain_db=-3]\n' + source
    def edit(args):
        calls.append(('edit', args['script']))
        return edited
    def parse(script, *, voice, language):
        calls.append(('parse', script, voice, language))
        return SimpleNamespace(to_dict=lambda: {'original_script': script,
                               'voice': voice, 'language': language})
    module = ModuleType('carr_library.audio.production')
    module.parse_script = parse
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(local_tools, '_edit_effects', edit)
    return source, edited, calls, module


def run(source, *, scope=None, cancelled=lambda: False, **kwargs):
    arguments = dict(script=source, target='Narrator', effects=[])
    arguments.update(kwargs)
    step = Step('audio.effects', arguments)
    return local_tools.execute(None, step, scope or Scope(), workspace=None, cancelled=cancelled)


@pytest.mark.parametrize('voice,language', [('custom:voice','uk'), ('custom:other','pl'), ('sapi5:default','en')])
def test_exact_studio_plan(route, voice, language):
    source, edited, calls, _ = route
    result = run(source, voice=voice, language=language)
    assert result['production_plan'] == {'original_script': edited, 'voice': voice, 'language': language}
    assert result['studio_defaults'] == {'voice': voice, 'language': language}
    assert calls == [('edit', source), ('parse', edited, voice, language)]
    assert result['script'] == edited
    assert result['original_sha256'] == sha256(source.encode()).hexdigest()
    assert result['target'] == 'Narrator'
    assert result['draft_modified'] is False and result['rendered'] is False


def test_defaults(route):
    source, edited, calls, _ = route
    assert run(source)['production_plan']['voice'] == 'sapi5:default'
    assert calls[-1] == ('parse', edited, 'sapi5:default', 'en')


def test_master_target(route):
    source, edited, calls, _ = route
    result = run(source, target=None, master_mix=.5)
    assert result['target'] is None
    assert result['production_plan']['original_script'] == edited


def test_cancel_after_edit_never_parses(route):
    source, _, calls, _ = route
    with pytest.raises(InterruptedError):
        run(source, cancelled=lambda: bool(calls))
    assert calls == [('edit', source)]


def test_cancel_after_parse_never_serializes(route):
    source, _, calls, module = route
    def parse(script, *, voice, language):
        calls.append(('parse', script, voice, language))
        return SimpleNamespace(to_dict=lambda: pytest.fail('cancelled plan serialized'))
    module.parse_script = parse
    with pytest.raises(InterruptedError):
        run(source, cancelled=lambda: len(calls) >= 2)
    assert len(calls) == 2


def test_cancel_at_entry(route):
    source, _, calls, _ = route
    with pytest.raises(InterruptedError):
        run(source, cancelled=lambda: True)
    assert calls == []


def test_parser_rejection_not_silently_returned(route):
    source, _, calls, module = route
    def fail(*args, **kwargs):
        raise ValueError('invalid reconstructed plan')
    module.parse_script = fail
    with pytest.raises(ValueError, match='invalid reconstructed plan'):
        run(source)


def test_serialized_plan_counts_toward_result_budget(route):
    source, _, calls, module = route
    module.parse_script = lambda *a, **k: SimpleNamespace(to_dict=lambda: {'large': 'x' * 4096})
    with pytest.raises(ValueError, match='byte budget'):
        run(source, scope=Scope(max_bytes=1024))

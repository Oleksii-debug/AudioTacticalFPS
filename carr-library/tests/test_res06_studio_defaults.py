"""Exercise the exact reconstruction method with a controlled parser/controller."""
from dataclasses import dataclass, replace
from types import ModuleType, SimpleNamespace
import sys
import pytest
from carr_library.ui.audio_studio import StudioController


@dataclass(frozen=True)
class Plan:
    original_script: str
    roles: tuple
    title: str = 'Audio project'
    input_kind: str = 'script'
    output_format: str = 'wav'
    export_stems: bool = False
    sample_rate: int = 48000
    disk_budget_bytes: int = 1024**3


class Controller(StudioController):
    def __init__(self, *, private_root):
        self.private_root = private_root
        self.output_options = {}

    def new(self, script, *, title, input_kind):
        self.script, self.title, self.input_kind = script, title, input_kind

    def configure(self, *, voice=None, language=None, output_options=None):
        if voice is not None:
            self.voice = voice
        if language is not None:
            self.language = language
        if output_options is not None:
            self.output_options = output_options.copy()

    def plan(self):
        # Narrator explicitly overrides the defaults; Alice inherits them.
        roles = (SimpleNamespace(name='Narrator', voice='explicit:narrator', language='en'),
                 SimpleNamespace(name='Alice', voice=self.voice, language=self.language))
        return replace(Plan(self.script, roles, title=self.title, input_kind=self.input_kind),
                       **self.output_options)


@pytest.fixture
def candidate(monkeypatch):
    module = ModuleType('carr_library.audio.models')
    module.ProductionPlan = Plan
    monkeypatch.setitem(sys.modules, module.__name__, module)
    controller = Controller(private_root='private')
    controller.new('[role Narrator voice=explicit:narrator language=en]\nAlice: Привіт',
                   title='Audio project', input_kind='script')
    controller.configure(voice='local:alice', language='uk', output_options={'sample_rate': 44100})
    return controller.plan()


def test_original_defaults_reconstruct_inherited_role(candidate):
    restored = Controller.from_production_plan('private', candidate,
                    studio_defaults={'voice': 'local:alice', 'language': 'uk'})
    assert restored.plan() == candidate
    assert restored.voice == 'local:alice' and restored.language == 'uk'
    assert restored.output_options == {'sample_rate': 44100}
    restored.script += '\nAlice: Edited'
    assert restored.plan() != candidate
    assert not candidate.original_script.endswith('Edited')


def test_legacy_defaults_keep_exact_equality(candidate):
    with pytest.raises(ValueError, match='does not reconstruct'):
        Controller.from_production_plan('private', candidate)
    roles = tuple(replace_role(r) for r in candidate.roles)
    compatible = replace(candidate, roles=roles)
    assert Controller.from_production_plan('private', compatible).plan() == compatible


def replace_role(role):
    return SimpleNamespace(name=role.name, voice='explicit:narrator', language='en')


@pytest.mark.parametrize('bad', [{}, {'voice': 'local:alice'},
    {'voice': 'local:alice', 'language': 'uk', 'output_root': 'forbidden'},
    {'voice': None, 'language': 'uk'}, {'voice': 'local:alice', 'language': ''},
    ['local:alice', 'uk']])
def test_malformed_hints_refused(candidate, bad):
    with pytest.raises(ValueError):
        Controller.from_production_plan('private', candidate, studio_defaults=bad)


def test_valid_but_wrong_hint_still_refused(candidate):
    with pytest.raises(ValueError, match='does not reconstruct'):
        Controller.from_production_plan('private', candidate,
                         studio_defaults={'voice': 'wrong:voice', 'language': 'uk'})

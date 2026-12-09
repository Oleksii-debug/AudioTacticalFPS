"""Exercise editable Studio reconstruction with the actual parser and controller.

Keep real typed-plan equality, including the legacy one-retry contract. No
mocked model class, shadow controller, synthetic voice engine or rendering.
"""
from dataclasses import replace

import pytest

from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


SCRIPT = ('[role Narrator voice=explicit:narrator language=en]\n'
          'Narrator: Hello.\n[pause 1.5]\nAlice: Привіт.\n'
          '[role Bob pan=left]\nBob: Test.')
DEFAULTS = {'voice': 'local:alice', 'language': 'uk'}


@pytest.fixture
def candidate():
    return replace(parse_script(SCRIPT, **DEFAULTS), sample_rate=44100)


@pytest.fixture
def private_root(tmp_path):
    root = tmp_path / 'private'
    root.mkdir()
    return root


def test_original_defaults_reconstruct_inherited_role(private_root, candidate):
    original = candidate.to_dict()
    restored = StudioController.from_production_plan(
        private_root, candidate, studio_defaults=DEFAULTS)
    assert restored.plan() == candidate
    assert (restored.voice, restored.language) == ('local:alice', 'uk')
    assert restored.output_settings == {'sample_rate': 44100}
    assert restored.edit_script(restored.script + '\nAlice: Edited.')
    assert restored.plan() != candidate
    assert candidate.to_dict() == original
    assert restored.registry is None
    assert restored.result is None


def test_legacy_defaults_keep_exact_equality(private_root, candidate):
    # The current shared reconstruction gate supports one verified retry
    # for omitted defaults; the old fixture predated this contract.
    restored = StudioController.from_production_plan(private_root, candidate)
    assert restored.plan() == candidate
    assert (restored.voice, restored.language) == ('local:alice', 'uk')
    compatible = replace(parse_script(SCRIPT, voice='explicit:narrator',
                                     language='en'), sample_rate=44100)
    assert StudioController.from_production_plan(private_root, compatible).plan() == compatible


@pytest.mark.parametrize('bad', [{}, {'voice': 'local:alice'},
    {'voice': 'local:alice', 'language': 'uk', 'output_root': 'forbidden'},
    {'voice': None, 'language': 'uk'}, {'voice': 'local:alice', 'language': ''},
    ['local:alice', 'uk']])
def test_malformed_hints_refused(private_root, candidate, bad):
    original = candidate.to_dict()
    with pytest.raises(ValueError):
        StudioController.from_production_plan(private_root, candidate, studio_defaults=bad)
    assert candidate.to_dict() == original
    assert list(private_root.iterdir()) == []


def test_valid_but_wrong_hint_still_refused(private_root, candidate):
    original = candidate.to_dict()
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(private_root, candidate,
            studio_defaults={'voice': 'wrong:voice', 'language': 'uk'})
    assert candidate.to_dict() == original
    assert list(private_root.iterdir()) == []


@pytest.mark.parametrize('defaults', [None, DEFAULTS])
def test_unrepresented_role_edit_refused(private_root, candidate, defaults):
    changed = replace(candidate, roles=tuple(
        replace(role, pan=0.25) if role.name == 'Alice' else role
        for role in candidate.roles))
    original = changed.to_dict()
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(private_root, changed, studio_defaults=defaults)
    assert changed.to_dict() == original


def test_ambiguous_legacy_defaults_refused(private_root, candidate):
    changed = replace(candidate, roles=tuple(
        replace(role, voice='different:voice') if role.name == 'Bob' else role
        for role in candidate.roles))
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(private_root, changed)


@pytest.mark.parametrize('defaults', [None, DEFAULTS])
def test_reopen_detached_plan_preserves_exact_source(private_root, tmp_path, candidate, defaults):
    original = candidate.to_dict()
    restored = StudioController.from_production_plan(private_root, candidate, studio_defaults=defaults)
    path = tmp_path / 'reviewed-studio.json'
    restored.save(path)
    saved = path.read_bytes()
    reopened = StudioController(private_root=private_root).open(path)
    assert reopened.plan() == candidate
    assert reopened.script == SCRIPT
    assert reopened.edit_script(reopened.script + '\nAlice: Another take.')
    assert reopened.plan() != candidate
    assert candidate.to_dict() == original
    assert path.read_bytes() == saved
    assert reopened.result is None
    assert reopened.registry is None

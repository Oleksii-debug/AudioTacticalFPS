"""Exercise exact reconstruction with the actual parser and editable controller."""
from dataclasses import replace

import pytest
from carr_library.audio.production import parse_script
from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def candidate():
    # Narrator explicitly overrides the defaults; Alice inherits them.
    plan = parse_script('[role Narrator voice=explicit:narrator language=en]\nAlice: Привіт',
                        title='Audio project', voice='local:alice', language='uk')
    return replace(plan, sample_rate=44100)


def test_original_defaults_reconstruct_inherited_role(candidate, tmp_path):
    before = candidate.to_dict()
    restored = StudioController.from_production_plan(tmp_path, candidate,
                    studio_defaults={'voice': 'local:alice', 'language': 'uk'})
    assert restored.plan() == candidate
    assert restored.voice == 'local:alice' and restored.language == 'uk'
    assert restored.output_settings == {'sample_rate': 44100}
    assert restored.edit_script(restored.script + '\nAlice: Edited')
    assert restored.plan() != candidate
    assert not candidate.original_script.endswith('Edited')
    assert candidate.to_dict() == before


def test_legacy_defaults_keep_exact_equality(candidate, tmp_path):
    # Legacy results may infer one set of defaults, but must reconstruct the
    # entire typed plan exactly, including its non-default output settings.
    restored = StudioController.from_production_plan(tmp_path, candidate)
    assert restored.plan() == candidate
    assert (restored.voice, restored.language) == ('local:alice', 'uk')
    roles = tuple(replace(role, voice='explicit:narrator', language='en')
                  for role in candidate.roles)
    compatible = replace(candidate, roles=roles)
    assert StudioController.from_production_plan(tmp_path, compatible).plan() == compatible


@pytest.mark.parametrize('changes', [{'voice': 'tampered:narrator'}, {'pan': 0.5}])
def test_legacy_typed_role_edits_still_require_exact_reconstruction(candidate, tmp_path, changes):
    roles = tuple(replace(role, **changes) if role.name == 'Narrator' else role
                  for role in candidate.roles)
    changed = replace(candidate, roles=roles)
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, changed)


@pytest.mark.parametrize('bad', [{}, {'voice': 'local:alice'},
    {'voice': 'local:alice', 'language': 'uk', 'output_root': 'forbidden'},
    {'voice': None, 'language': 'uk'}, {'voice': 'local:alice', 'language': ''},
    ['local:alice', 'uk']])
def test_malformed_hints_refused(candidate, bad, tmp_path):
    with pytest.raises(ValueError):
        StudioController.from_production_plan(tmp_path, candidate, studio_defaults=bad)


def test_valid_but_wrong_hint_still_refused(candidate, tmp_path):
    with pytest.raises(ValueError, match='does not reconstruct'):
        StudioController.from_production_plan(tmp_path, candidate,
                         studio_defaults={'voice': 'wrong:voice', 'language': 'uk'})

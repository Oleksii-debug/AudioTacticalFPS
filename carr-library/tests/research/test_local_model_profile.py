"""The research preset is explicit and uses the normal provider contract."""
from dataclasses import replace

import pytest

from carr_library.providers import ProviderError, ProviderProfile
from carr_library.research import local_model_profile as research


def test_profile_builder_uses_fixed_research_route_and_no_credentials():
    profile = research.build_profile()
    assert isinstance(profile, ProviderProfile)
    assert profile.id == 'local-research-qwen3'
    assert profile.name == 'Local research (Qwen3)'
    assert profile.provider == 'openai-compatible' and profile.local is True
    assert profile.endpoint == 'http://127.0.0.1:18089/v1'
    assert profile.model == 'qwen3-4b-instruct-2507-q8_0'
    assert profile.capabilities == ('llm',) and profile.credential_ref is None
    assert research.matches_profile(profile)


def test_profile_matching_preserves_user_selected_name_and_id():
    named = research.build_profile(name='Мій локальний дослідник')
    renamed = replace(named, id='my-research-2', name='My research model')
    assert research.matches_profile(named) and research.matches_profile(renamed)
    assert renamed.id == 'my-research-2' and named.name == 'Мій локальний дослідник'


@pytest.mark.parametrize('changes', [
    {'model': 'qwen2.5-7b-instruct-q4_k_m'},
    {'endpoint': 'http://127.0.0.1:18090/v1'},
    {'capabilities': ('transcription',)},
    {'local': False, 'endpoint': 'https://example.invalid/v1'},
])
def test_other_valid_profiles_do_not_match_the_research_preset(changes):
    profile = replace(research.build_profile(), **changes)
    assert not research.matches_profile(profile)
    assert not research.matches_profile(None)


def test_profile_name_uses_existing_provider_validation():
    with pytest.raises(ProviderError):
        research.build_profile(name='bad\nname')

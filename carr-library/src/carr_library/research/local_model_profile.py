"""Inert identity of the explicitly configured local research model.

The preset selects an API route. Publisher-byte authentication belongs to the
separate owned setup controller; a matching server alias is not attestation.
"""
from ..providers import ProviderProfile

MODEL = 'qwen3-4b-instruct-2507-q8_0'
ENDPOINT = 'http://127.0.0.1:18089/v1'
PROFILE_ID = 'local-research-qwen3'
SOURCE_LOCK_SHA256 = '1211721f33f9621485fb8c2de164ff0d96484889e926138c42b90354abac9c10'


def build_profile(name='Local research (Qwen3)'):
    """Build a normal profile without saving it or contacting a provider."""
    return ProviderProfile(id=PROFILE_ID, name=name, provider='openai-compatible',
        endpoint=ENDPOINT, model=MODEL, capabilities=('llm',), local=True)


def matches_profile(profile):
    """Recognize this fixed route while preserving a user's name and id."""
    return (isinstance(profile, ProviderProfile)
            and profile.provider == 'openai-compatible'
            and profile.endpoint == ENDPOINT and profile.model == MODEL
            and profile.capabilities == ('llm',) and profile.local is True)

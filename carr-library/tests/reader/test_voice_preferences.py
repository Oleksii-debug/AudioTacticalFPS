"""Explicit voice preferences reuse the live cursor store and never activate an engine."""
from dataclasses import replace
import json

import pytest

from carr_library.audio.engines import Voice
from carr_library.reader import live_speech
from carr_library.reader.live_speech import (SpeechPositionStore, SpeechSettings, VoicePreferences,
                                            decode_positions)


VOICE = Voice('fixture:one', 'Reviewed voice', ('en-US', 'uk'), 'fixture', revision='r1')


def test_unused_preferences_keep_the_legacy_wire_and_position_bytes(tmp_path):
    store = SpeechPositionStore(tmp_path)
    assert store.preferences() == VoicePreferences()
    assert not store.path.exists()
    row = store.remember('Original source 😀.', 4, SpeechSettings(VOICE.id, 'en'))
    before = store.path.read_bytes()
    assert set(json.loads(before)) == {'schema', 'positions'}
    assert json.loads(before)['schema'] == 'carr-live-reading/1'
    assert store.preferences() == VoicePreferences()
    assert store.path.read_bytes() == before
    assert decode_positions(before)[row['key']] == row


def test_explicit_preferences_and_cursor_share_one_atomic_record(tmp_path):
    store = SpeechPositionStore(tmp_path)
    row = store.remember('Original source.', 2, SpeechSettings(VOICE.id, 'en'))
    preferences = VoicePreferences().favorite(VOICE.id).for_language('EN_us', VOICE)
    store.save_preferences(preferences, expected=VoicePreferences())
    raw = json.loads(store.path.read_bytes())
    assert raw['schema'] == 'carr-live-reading/2'
    assert raw['positions'] == [row]
    assert store.preferences() == preferences
    assert preferences.defaults[0][0] == 'en-us'
    assert preferences.selected('en-US', [VOICE]) == VOICE
    store.remember('Original source.', 6, SpeechSettings(VOICE.id, 'en'))
    assert store.preferences() == preferences
    assert store.load('Original source.')['cursor'] == 6
    cleared = preferences.favorite(VOICE.id, False).for_language('en-US', None)
    store.save_preferences(cleared, expected=preferences)
    assert store.preferences() == VoicePreferences()
    assert store.load('Original source.')['cursor'] == 6


@pytest.mark.parametrize('voices', [
    [], [replace(VOICE, available=False)], [replace(VOICE, revision='r2')],
    [replace(VOICE, engine='other')], [replace(VOICE, controls=('volume',))],
    [replace(VOICE, languages=('en',))], [VOICE, VOICE],
    [replace(VOICE, id='fixture:substitute')],
])
def test_missing_ambiguous_or_changed_default_never_chooses_a_fallback(voices):
    saved = VoicePreferences().for_language('en', VOICE)
    assert saved.selected('en', voices) is None
    assert saved.selected('fr', [VOICE]) is None
    assert saved.defaults == VoicePreferences().for_language('en', VOICE).defaults


@pytest.mark.parametrize('value', [
    {'favorites': [], 'defaults': [], 'command': 'run'},
    {'favorites': ['fixture:one', 'fixture:one'], 'defaults': []},
    {'favorites': ['relative-path'], 'defaults': []},
    {'favorites': [], 'defaults': [{'language': 'EN', 'voice': 'fixture:one', 'signature': '0'*64}]},
    {'favorites': [], 'defaults': [{'language': 'en', 'voice': 'fixture:one', 'signature': 'bad'}]},
    {'favorites': [], 'defaults': [{'language': 'en', 'voice': 'fixture:one'}]},
])
def test_untrusted_preference_records_are_strict_before_state_is_accepted(value):
    raw = json.dumps({'schema': 'carr-live-reading/2', 'positions': [], 'voice_preferences': value}).encode()
    with pytest.raises(ValueError):
        decode_positions(raw)


def test_language_default_requires_the_reviewed_available_voice_and_declared_language():
    with pytest.raises(ValueError, match='declare'):
        VoicePreferences().for_language('fr', VOICE)
    with pytest.raises(ValueError, match='available'):
        VoicePreferences().for_language('en', replace(VOICE, available=False))
    assert VoicePreferences().favorite(VOICE.id).selected('en', [VOICE]) is None
    assert VoicePreferences().for_language('uk', VOICE).selected('en', [VOICE]) is None


def test_stale_preference_save_preserves_other_window_choice_and_source_cursor(tmp_path):
    store = SpeechPositionStore(tmp_path)
    row = store.remember('Still original.', 3, SpeechSettings(VOICE.id, 'en'))
    first = VoicePreferences().favorite(VOICE.id)
    store.save_preferences(first, expected=VoicePreferences())
    before = store.path.read_bytes()
    with pytest.raises(ValueError, match='changed'):
        store.save_preferences(VoicePreferences().for_language('en', VOICE), expected=VoicePreferences())
    assert store.path.read_bytes() == before
    assert store.load('Still original.') == row


def test_cancelled_preference_commit_never_changes_the_current_file(tmp_path):
    store = SpeechPositionStore(tmp_path)
    store.remember('Still original.', 3, SpeechSettings(VOICE.id, 'en'))
    before = store.path.read_bytes()
    calls = []
    error = InterruptedError('Exact owner cancellation')
    def guard():
        calls.append(True)
        if len(calls) == 2:
            raise error
    with pytest.raises(InterruptedError) as caught:
        store.save_preferences(VoicePreferences().favorite(VOICE.id), guard=guard)
    assert caught.value is error
    assert len(calls) == 2
    assert store.path.read_bytes() == before


def test_preference_reads_and_resolution_do_not_discover_or_synthesize(tmp_path, monkeypatch):
    import carr_library.runtime_settings as runtime_settings
    monkeypatch.setattr(runtime_settings, 'configured_voice_registry',
                        lambda *a, **k: pytest.fail('Saved preference activated a registry.'))
    store = SpeechPositionStore(tmp_path)
    preferences = VoicePreferences().favorite(VOICE.id).for_language('en', VOICE)
    store.save_preferences(preferences)
    assert store.preferences().selected('en', [VOICE]) == VOICE
    assert store.preferences().selected('en', []) is None
    assert store.path.exists() and not list(tmp_path.glob('*.wav'))

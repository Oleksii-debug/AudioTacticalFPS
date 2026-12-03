"""Retain exact passive voice choices without implicit engine activation."""
from dataclasses import asdict
import json

import pytest

from carr_library.audio.engines import Voice
from carr_library.reader import voice_preferences as preferences


def voices():
    return (Voice('sapi5:first', 'Installed English', ('en-US',), 'sapi5'),
            Voice('piper:ukrainian', 'Reviewed Ukrainian', ('uk-UA',), 'piper'))


def selected():
    return preferences.VoicePreferences('sapi5:first', 'en-GB', (('piper:ukrainian', 'uk-UA'),))


def test_reopen_retains_exact_requested_locale_routes_and_never_chooses_a_substitute(tmp_path):
    empty = preferences.load_preferences(tmp_path)
    assert empty.preferences.voice is None and empty.token is None
    assert not (tmp_path / 'state').exists()
    saved = preferences.save_preferences(tmp_path, selected(), expected_token=empty.token)
    reopened = preferences.load_preferences(tmp_path)
    assert reopened == saved and reopened.preferences == selected()
    assert reopened.preferences.current_index(tuple(reversed(voices()))) == 1
    with pytest.raises(ValueError, match='no substitute'):
        reopened.preferences.current_index((Voice('sapi5:other', 'Another English', ('en',), 'sapi5'), voices()[1]))
    with pytest.raises(ValueError, match='no substitute'):
        reopened.preferences.current_index((voices()[0],))
    with pytest.raises(ValueError, match='no substitute'):
        reopened.preferences.current_index((Voice('sapi5:first', 'Changed language', ('de',), 'sapi5'), voices()[1]))


def test_saved_automatic_routes_require_the_exact_currently_advertised_locale():
    selected().current_index(voices())
    with pytest.raises(ValueError, match='no substitute'):
        selected().current_index((voices()[0], Voice(
            'piper:ukrainian', 'Changed locale', ('uk',), 'piper')))


def test_concurrent_window_cannot_replace_newer_choices_or_invalid_retained_state(tmp_path):
    older = preferences.load_preferences(tmp_path)
    saved = preferences.save_preferences(tmp_path, selected(), expected_token=older.token)
    path = tmp_path / preferences.FILENAME
    original = path.read_bytes()
    with pytest.raises(ValueError, match='Another window'):
        preferences.save_preferences(tmp_path, preferences.VoicePreferences('sapi5:second', 'en'),
                                     expected_token=older.token)
    assert path.read_bytes() == original
    path.write_text('{"schema":1,"schema":1,"preferences":{}}')
    malformed = path.read_bytes()
    with pytest.raises(ValueError):
        preferences.load_preferences(tmp_path)
    with pytest.raises(ValueError):
        preferences.save_preferences(tmp_path, selected(), expected_token=saved.token)
    assert path.read_bytes() == malformed


@pytest.mark.parametrize('change', [
    {'voice': '../executable'}, {'voice': 'sapi5:bad\0name'}, {'language': ''},
    {'language_voices': (('piper:one', 'uk'), ('piper:two', 'uk-UA'))},
    {'language_voices': (('piper:one',),)}, {'voice': None},
], ids=['not-voice-id', 'control-character', 'empty-language', 'duplicate-language', 'invalid-route', 'partial-empty'])
def test_invalid_saved_choices_are_not_admitted(change):
    values = asdict(selected())
    values.update(change)
    with pytest.raises(ValueError):
        preferences.VoicePreferences(**values)


def test_hash_bound_file_cannot_be_replaced_by_a_link(tmp_path):
    preferences.save_preferences(tmp_path, selected(), expected_token=None)
    path = tmp_path / preferences.FILENAME
    outside = tmp_path / 'unrelated.json'
    outside.write_bytes(path.read_bytes())
    path.unlink()
    path.hardlink_to(outside)
    with pytest.raises(ValueError):
        preferences.load_preferences(tmp_path)
    with pytest.raises(ValueError):
        preferences.save_preferences(tmp_path, selected(), expected_token=None)
    assert outside.read_bytes() == path.read_bytes()


def test_exact_committed_preferences_survive_sync_warning(tmp_path, monkeypatch):
    write = preferences.atomic_json
    def committed(path, value):
        write(path, value)
        raise OSError('synthetic directory sync failure')
    monkeypatch.setattr(preferences, 'atomic_json', committed)
    saved = preferences.save_preferences(tmp_path, selected(), expected_token=None)
    assert preferences.load_preferences(tmp_path).preferences == selected()
    assert 'were saved' in saved.warning


def test_complete_backup_restores_preferences_as_passive_exact_bytes(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup
    root = tmp_path / 'original'
    app = LibraryApp(root)
    workspace = app.create_workspace('Remembered reader')
    app.add_text(workspace, 'Original', 'The original remains unchanged.')
    preferences.save_preferences(root, selected(), expected_token=None)
    raw = (root / preferences.FILENAME).read_bytes()
    checksum = app.backup(tmp_path / 'backup')
    restore_backup(tmp_path / 'backup', tmp_path / 'restored', expected_manifest_sha256=checksum)
    restored = tmp_path / 'restored'
    assert (restored / preferences.FILENAME).read_bytes() == raw
    loaded = preferences.load_preferences(restored)
    assert loaded.preferences == selected()
    with pytest.raises(ValueError, match='no substitute'):
        loaded.preferences.current_index(())
    assert not (restored / 'state/ui' / preferences.LOCK_NAME).exists()


@pytest.mark.parametrize('field,value', [('schema', True), ('schema', 2), ('command', 'run')])
def test_unknown_or_ambiguous_backup_schema_is_rejected(field, value):
    payload = {'schema': 1, 'preferences': asdict(selected())}
    payload[field] = value
    with pytest.raises(ValueError):
        preferences.validate_preferences(json.dumps(payload).encode())


def test_saved_file_has_a_fixed_byte_budget():
    with pytest.raises(ValueError, match='byte limit'):
        preferences.validate_preferences(b' ' * (preferences.MAX_BYTES + 1))

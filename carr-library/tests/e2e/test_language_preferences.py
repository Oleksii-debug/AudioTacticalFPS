"""Remember only passive language choices in the existing machine-local store."""
import json
from pathlib import Path

import pytest

from carr_library import preferences


def test_complete_choices_survive_reopen_without_discovering_or_executing_components(tmp_path, monkeypatch):
    from carr_library.reader import language_setup, ukrainian_stress
    settings = tmp_path / 'machine' / 'settings.json'
    root = tmp_path / 'not-mounted-component'
    preferences.remember_language_component('uk-stress', root, settings)
    preferences.remember_language_component('uk-dictionary', root / 'uk', settings)
    monkeypatch.setattr(language_setup, 'verify_component',
        lambda *a, **k: pytest.fail('Loading a preference must not discover a component.'))
    monkeypatch.setattr(ukrainian_stress, '_run',
        lambda *a, **k: pytest.fail('Loading a preference must not execute an engine.'))
    before = settings.read_bytes()
    assert preferences.selected_ukrainian_stress_root(settings) == root
    assert preferences.selected_spelling_dictionary(settings) == root / 'uk' / 'uk_UA.aff'
    assert not root.exists() and settings.read_bytes() == before
    assert json.loads(before)['version'] == 2


def test_optional_language_choices_keep_old_defaults_and_all_existing_preferences(tmp_path):
    settings = tmp_path / 'settings.json'
    assert preferences.selected_ukrainian_stress_root(settings) is None
    assert preferences.selected_spelling_dictionary(settings) is None
    assert not settings.exists()
    original = {'version': 2, 'active_data_dir': str(tmp_path / 'library'),
                'ui_language': 'uk', 'audio_runtime': str(tmp_path / 'audio'), 'live_reader': None}
    settings.write_text(json.dumps(original), encoding='utf-8')
    preferences.remember_language_component('uk-stress', tmp_path / 'stress', settings)
    preferences.remember_language_component('en-dictionary', tmp_path / 'english', settings)
    value = json.loads(settings.read_text(encoding='utf-8'))
    assert {key: value[key] for key in original} == original
    assert value['ukrainian_stress_root'] == str(tmp_path / 'stress')
    assert value['spelling_dictionary'] == str(tmp_path / 'english' / 'en_US.aff')


@pytest.mark.parametrize('field, invalid', [
    ('ukrainian_stress_root', '../relative'),
    ('ukrainian_stress_root', '//server/share'),
    ('ukrainian_stress_root', '\\\\server\\share'),
    ('ukrainian_stress_root', 'PARENT_ESCAPE'),
    ('ukrainian_stress_root', 'NUL'),
    ('ukrainian_stress_root', 'x' * 32768),
    ('ukrainian_stress_root', True),
    ('spelling_dictionary', 'WRONG_SUFFIX'),
], ids=['relative', 'unc-forward', 'unc-backslash', 'parent-escape',
        'embedded-nul', 'overlong', 'boolean', 'wrong-suffix'])
def test_malformed_language_choice_is_rejected_passively_without_rewriting(tmp_path, field, invalid):
    settings = tmp_path / 'settings.json'
    if invalid == 'PARENT_ESCAPE':
        invalid = str(tmp_path / '..' / 'escape')
    elif invalid == 'NUL':
        invalid = str(tmp_path) + '/bad\x00path'
    elif invalid == 'WRONG_SUFFIX':
        invalid = str(tmp_path / 'module.py')
    value = {'version': 2, 'active_data_dir': None, 'ui_language': 'en', 'audio_runtime': None,
             field: invalid}
    before = json.dumps(value).encode('utf-8')
    settings.write_bytes(before)
    selected = (preferences.selected_spelling_dictionary if field == 'spelling_dictionary'
                else preferences.selected_ukrainian_stress_root)
    with pytest.raises(ValueError, match='absolute local path'):
        selected(settings)
    assert settings.read_bytes() == before


def test_language_paths_do_not_enter_the_portable_library_backup(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    library = LibraryApp(tmp_path / 'library')
    library.create_workspace('An independent portable library')
    settings = tmp_path / 'machine-preferences' / 'settings.json'
    runtime = tmp_path / 'component-unique-machine-location'
    preferences.remember_language_component('uk-stress', runtime, settings)
    preferences.remember_language_component('en-dictionary', runtime / 'dict', settings)
    before = settings.read_bytes()
    snapshot = tmp_path / 'snapshot'
    digest = create_backup(library, snapshot)
    verify_backup(snapshot, digest)
    restored = restore_backup(snapshot, tmp_path / 'restored', digest)
    assert settings.read_bytes() == before
    assert not (Path(restored) / 'settings.json').exists()
    assert not (Path(restored) / 'machine-preferences').exists()
    assert all(runtime.name.encode() not in path.read_bytes()
               for path in Path(restored).rglob('*') if path.is_file())

"""Remember the explicitly opened library without risking existing settings."""
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.preferences import (remember_directory, selected_directory,
                                      remember_interface_language, selected_interface_language)


def test_remembered_folder_reopens_the_same_unicode_library(tmp_path):
    settings = tmp_path / 'settings' / 'settings.json'
    app = LibraryApp(tmp_path / 'Дослідження Україна')
    workspace = app.create_workspace('Persistent research')
    app.add_text(workspace, 'Source', 'A persistent original quotation.')
    assert selected_directory(settings) is None
    remember_directory(app.root, settings)
    reopened = LibraryApp(selected_directory(settings))
    assert reopened.workspaces()[0].id == workspace
    assert reopened.search(workspace, 'original quotation')[0].verified


def test_incomplete_restore_cannot_replace_previous_folder(tmp_path):
    settings = tmp_path / 'settings.json'
    original = LibraryApp(tmp_path / 'original')
    remember_directory(original.root, settings)
    previous = settings.read_bytes()
    incomplete = LibraryApp(tmp_path / 'incomplete')
    (incomplete.root / '.restore-incomplete').write_text('Restore not published')
    with pytest.raises(ValueError, match='complete library'):
        remember_directory(incomplete.root, settings)
    assert settings.read_bytes() == previous
    assert selected_directory(settings) == original.root


def test_failed_settings_publish_keeps_previous_location(tmp_path, monkeypatch):
    settings = tmp_path / 'settings.json'
    first = LibraryApp(tmp_path / 'first')
    second = LibraryApp(tmp_path / 'second')
    remember_directory(first.root, settings)

    def failed_replace(*args):
        raise OSError('Synthetic disk failure')

    monkeypatch.setattr('carr_library.preferences.os.replace', failed_replace)
    with pytest.raises(OSError, match='disk failure'):
        remember_directory(second.root, settings)
    assert selected_directory(settings) == first.root
    assert list(tmp_path.glob('settings-*.tmp')) == []


@pytest.mark.parametrize('content', ['{broken', json.dumps({'version': 1, 'active_data_dir': '../relative'})])
def test_invalid_settings_are_rejected_without_rewriting(tmp_path, content):
    settings = tmp_path / 'settings.json'
    settings.write_text(content, encoding='utf-8')
    with pytest.raises(ValueError):
        selected_directory(settings)
    assert settings.read_text(encoding='utf-8') == content


def test_language_is_durable_before_the_first_library_and_survives_location_changes(tmp_path):
    settings = tmp_path / 'preferences' / 'settings.json'
    assert selected_interface_language(settings) == 'en'
    assert not settings.exists()
    remember_interface_language('uk', settings)
    assert selected_interface_language(settings) == 'uk'
    assert selected_directory(settings) is None
    first, second = LibraryApp(tmp_path / 'перша'), LibraryApp(tmp_path / 'друга')
    remember_directory(first.root, settings)
    remember_directory(second.root, settings)
    assert selected_directory(settings) == second.root
    assert selected_interface_language(settings) == 'uk'
    remember_interface_language('en', settings)
    assert selected_directory(settings) == second.root
    assert selected_interface_language(settings) == 'en'


def test_existing_v1_location_is_preserved_when_language_is_first_saved(tmp_path):
    app = LibraryApp(tmp_path / 'existing library')
    settings = tmp_path / 'settings.json'
    original = json.dumps({'version': 1, 'active_data_dir': str(app.root)}).encode('utf-8')
    settings.write_bytes(original)
    assert selected_interface_language(settings) == 'en'
    assert selected_directory(settings) == app.root
    assert settings.read_bytes() == original  # Reading does not migrate anything.
    remember_interface_language('uk', settings)
    assert selected_directory(settings) == app.root
    assert selected_interface_language(settings) == 'uk'


def test_failed_language_publish_keeps_both_previous_preferences(tmp_path, monkeypatch):
    settings = tmp_path / 'settings.json'
    app = LibraryApp(tmp_path / 'library')
    remember_directory(app.root, settings)
    before = settings.read_bytes()
    def failed(*args):
        raise OSError('Synthetic disk failure')
    monkeypatch.setattr('carr_library.preferences.os.replace', failed)
    with pytest.raises(OSError, match='disk failure'):
        remember_interface_language('uk', settings)
    assert settings.read_bytes() == before
    assert selected_directory(settings) == app.root
    assert selected_interface_language(settings) == 'en'
    assert not list(tmp_path.glob('settings-*.tmp'))


@pytest.mark.parametrize('content', [
    '{broken',
    '{"version":2,"active_data_dir":null,"ui_language":"en","ui_language":"uk","audio_runtime":null}',
    '{"version":true,"active_data_dir":null}',
    '{"version":2,"active_data_dir":null,"ui_language":"unknown","audio_runtime":null}',
    '{"version":3,"active_data_dir":null,"ui_language":"en"}',
])
def test_malformed_or_future_settings_are_not_overwritten_by_language_choice(tmp_path, content):
    settings = tmp_path / 'settings.json'
    settings.write_text(content, encoding='utf-8')
    with pytest.raises(ValueError):
        selected_interface_language(settings)
    with pytest.raises(ValueError):
        remember_interface_language('uk', settings)
    assert settings.read_text(encoding='utf-8') == content


@pytest.mark.parametrize('language', ['de', '', None, True, 1, ['uk']])
def test_invalid_language_never_creates_settings(tmp_path, language):
    settings = tmp_path / 'settings.json'
    with pytest.raises(ValueError):
        remember_interface_language(language, settings)
    assert not settings.exists()


def test_busy_settings_writer_does_not_drop_either_preference(tmp_path):
    from filelock import FileLock
    settings = tmp_path / 'settings.json'
    remember_interface_language('en', settings)
    before = settings.read_bytes()
    with FileLock(str(settings) + '.lock'):
        with pytest.raises(RuntimeError, match='another window'):
            remember_interface_language('uk', settings)
    assert settings.read_bytes() == before
    remember_interface_language('uk', settings)
    assert selected_interface_language(settings) == 'uk'

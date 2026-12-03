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
    assert selected_interface_language(settings) == 'uk'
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
    assert selected_interface_language(settings) == 'uk'
    assert selected_directory(settings) == app.root
    assert settings.read_bytes() == original  # Reading does not migrate anything.
    remember_interface_language('en', settings)
    assert selected_directory(settings) == app.root
    assert selected_interface_language(settings) == 'en'


def test_failed_language_publish_keeps_both_previous_preferences(tmp_path, monkeypatch):
    settings = tmp_path / 'settings.json'
    app = LibraryApp(tmp_path / 'library')
    remember_directory(app.root, settings)
    before = settings.read_bytes()
    def failed(*args):
        raise OSError('Synthetic disk failure')
    monkeypatch.setattr('carr_library.preferences.os.replace', failed)
    with pytest.raises(OSError, match='disk failure'):
        remember_interface_language('en', settings)
    assert settings.read_bytes() == before
    assert selected_directory(settings) == app.root
    assert selected_interface_language(settings) == 'uk'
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


def _capture_desktop_dispatch(monkeypatch, settings):
    """Observe real CLI/preference dispatch without claiming native wx coverage."""
    import sys
    from types import ModuleType, SimpleNamespace
    from carr_library import __main__ as entrypoint, preferences
    captured = []
    native = ModuleType('wx')
    native.App = lambda redirect: SimpleNamespace(MainLoop=lambda: None)
    desktop = ModuleType('carr_library.ui.desktop_app')
    class Frame:
        def __init__(self, library, **choices):
            self.observed = dict(choices, library=library, notices=[])
            captured.append(self.observed)
        def report(self, message):
            self.observed['notices'].append(message)
        def Show(self):
            self.observed['shown'] = True
    desktop.DesktopFrame = Frame
    monkeypatch.setitem(sys.modules, 'wx', native)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app', desktop)
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    return entrypoint, captured


def test_first_ukrainian_launch_then_saved_english_survives_real_cli_dispatch(tmp_path, monkeypatch):
    settings = tmp_path / 'preferences' / 'settings.json'
    entrypoint, captured = _capture_desktop_dispatch(monkeypatch, settings)
    arguments = ['--data-dir', str(tmp_path / 'library')]
    assert entrypoint.main(arguments) == 0
    assert captured[-1]['shown'] and captured[-1]['ui_language'] == 'uk'
    assert not settings.exists()
    captured[-1]['remember_ui_language']('en')
    previous = settings.read_bytes()
    assert entrypoint.main(arguments) == 0
    assert captured[-1]['ui_language'] == 'en'
    assert settings.read_bytes() == previous


@pytest.mark.parametrize('saved, override', [('en', 'uk'), ('uk', 'en')])
def test_explicit_language_override_is_one_launch_and_never_rewrites_saved_choice(
        tmp_path, monkeypatch, saved, override):
    settings = tmp_path / 'settings.json'
    remember_interface_language(saved, settings)
    previous = settings.read_bytes()
    entrypoint, captured = _capture_desktop_dispatch(monkeypatch, settings)
    arguments = ['--data-dir', str(tmp_path / 'library')]
    assert entrypoint.main([*arguments, '--ui-language', override]) == 0
    assert captured[-1]['ui_language'] == override
    assert settings.read_bytes() == previous
    assert entrypoint.main(arguments) == 0
    assert captured[-1]['ui_language'] == saved
    assert settings.read_bytes() == previous


def test_unreadable_language_uses_ukrainian_for_session_without_repairing_settings(tmp_path, monkeypatch):
    settings = tmp_path / 'settings.json'
    settings.write_bytes(b'{"broken":')
    entrypoint, captured = _capture_desktop_dispatch(monkeypatch, settings)
    assert entrypoint.main(['--data-dir', str(tmp_path / 'library')]) == 0
    assert captured[-1]['ui_language'] == 'uk'
    assert len(captured[-1]['notices']) == 1
    assert settings.read_bytes() == b'{"broken":'

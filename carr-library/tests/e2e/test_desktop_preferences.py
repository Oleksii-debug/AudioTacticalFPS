"""Remember the explicitly opened library without risking existing settings."""
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.preferences import remember_directory, selected_directory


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



def test_fresh_interface_settings_parent_is_normal_absence(tmp_path):
    from carr_library.preferences import selected_interface_language
    settings = tmp_path / 'new config' / 'new app' / 'interface-language.json'
    assert selected_interface_language(settings) is None
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_language_roundtrip_preserves_the_historical_library_setting(tmp_path, monkeypatch, language):
    from carr_library import preferences
    settings = tmp_path / 'Налаштування' / 'settings.json'
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    app = LibraryApp(tmp_path / 'Дані бібліотеки')
    preferences.remember_directory(app.root)
    original = settings.read_bytes()
    assert preferences.selected_interface_language() is None
    assert preferences.remember_interface_language(language) is False
    assert preferences.selected_interface_language() == language
    assert settings.read_bytes() == original
    assert preferences.selected_directory() == app.root
    assert json.loads(preferences.interface_preference_file().read_bytes()) == {
        'version': 1, 'ui_language': language}


@pytest.mark.parametrize('content', [
    b'{broken', b'{"version":1,"ui_language":"uk","ui_language":"en"}',
    b'{"version":true,"ui_language":"uk"}',
    b'{"version":2,"ui_language":"uk"}',
    b'{"version":1,"ui_language":"fr"}',
    b'{"version":1,"ui_language":"uk","active_data_dir":"foreign"}',
    b'null', b'[]', b'\xff', b' ' * 4097,
], ids=['broken', 'duplicate', 'boolean-version', 'future-version', 'unknown-language',
        'extra-key', 'null', 'array', 'invalid-utf8', 'oversized'])
def test_invalid_language_file_is_read_only_until_explicit_new_choice(tmp_path, content):
    from carr_library.preferences import selected_interface_language, remember_interface_language
    settings = tmp_path / 'interface-language.json'
    legacy = tmp_path / 'settings.json'
    legacy.write_bytes(b'Untouched historical library-location bytes.')
    settings.write_bytes(content)
    with pytest.raises(ValueError):
        selected_interface_language(settings)
    assert settings.read_bytes() == content
    assert remember_interface_language('uk', settings) is False
    assert selected_interface_language(settings) == 'uk'
    assert legacy.read_bytes() == b'Untouched historical library-location bytes.'


@pytest.mark.parametrize('language', [None, 'fr', 'UK', True, 1, ['uk']])
def test_invalid_explicit_language_preserves_previous_choice(tmp_path, language):
    from carr_library.preferences import selected_interface_language, remember_interface_language
    settings = tmp_path / 'interface-language.json'
    remember_interface_language('en', settings)
    before = settings.read_bytes()
    with pytest.raises(ValueError):
        remember_interface_language(language, settings)
    assert settings.read_bytes() == before
    assert selected_interface_language(settings) == 'en'


def test_same_saved_language_does_not_write_or_claim_a_write_warning(tmp_path, monkeypatch):
    from carr_library import preferences
    from carr_library.audio import jobs
    settings = tmp_path / 'interface-language.json'
    preferences.remember_interface_language('en', settings)
    before = settings.read_bytes()
    identity = settings.stat()
    def unexpected_write(*args, **kwargs):
        raise AssertionError('The unchanged valid language must not be rewritten.')
    monkeypatch.setattr(jobs, 'atomic_json', unexpected_write)
    assert preferences.remember_interface_language('en', settings) is False
    assert settings.read_bytes() == before
    assert (settings.stat().st_ino, settings.stat().st_mtime_ns) == (
        identity.st_ino, identity.st_mtime_ns)


def test_language_failure_before_publication_preserves_previous_choice(tmp_path, monkeypatch):
    from carr_library import preferences
    from carr_library.audio import jobs
    settings = tmp_path / 'interface-language.json'
    preferences.remember_interface_language('en', settings)
    before = settings.read_bytes()
    error = OSError('Synthetic pre-publication failure')
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(jobs, 'replace_json_file', fail)
    with pytest.raises(OSError) as raised:
        preferences.remember_interface_language('uk', settings)
    assert raised.value is error
    assert settings.read_bytes() == before
    assert preferences.selected_interface_language(settings) == 'en'
    assert list(tmp_path.glob('.checkpoint-*')) == []


def test_language_readback_observes_value_after_directory_sync_error(tmp_path, monkeypatch):
    from carr_library import preferences
    from carr_library.audio import jobs
    settings = tmp_path / 'interface-language.json'
    preferences.remember_interface_language('en', settings)
    def fail(*args):
        raise OSError('Synthetic post-publication directory sync failure')
    monkeypatch.setattr(jobs, '_sync_directory', fail)
    assert preferences.remember_interface_language('uk', settings) is True
    assert preferences.selected_interface_language(settings) == 'uk'
    assert list(tmp_path.glob('.checkpoint-*')) == []


def test_failed_readback_preserves_the_original_write_error(tmp_path, monkeypatch):
    from carr_library import preferences
    from carr_library.audio import jobs
    settings = tmp_path / 'interface-language.json'
    settings.write_bytes(b'{broken')
    error = OSError('The primary write error')
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(jobs, 'atomic_json', fail)
    with pytest.raises(OSError) as raised:
        preferences.remember_interface_language('uk', settings)
    assert raised.value is error
    assert settings.read_bytes() == b'{broken'


def test_hardlinked_language_settings_are_never_replaced(tmp_path):
    import os
    from carr_library import preferences
    settings = tmp_path / 'interface-language.json'
    preferences.remember_interface_language('en', settings)
    alias = tmp_path / 'separate-data.json'
    os.link(settings, alias)
    before = settings.read_bytes()
    with pytest.raises(ValueError, match='link|alias'):
        preferences.selected_interface_language(settings)
    with pytest.raises(ValueError, match='link|alias'):
        preferences.remember_interface_language('uk', settings)
    assert settings.read_bytes() == alias.read_bytes() == before


def _run_desktop_entrypoint(monkeypatch, arguments):
    """Exercise real main/preferences/LibraryApp; replace only GUI rendering."""
    import sys
    from types import ModuleType
    from carr_library import __main__
    seen = {}
    class App:
        def __init__(self, redirect):
            assert redirect is False
        def MainLoop(self):
            seen['main_loop'] = True
    class Frame:
        def __init__(self, library, **options):
            assert isinstance(library, LibraryApp)
            seen['library'] = library
            seen['notice'] = library.semantic_notice
            seen['options'] = options
        def Show(self):
            seen['shown'] = True
    wx = ModuleType('wx')
    wx.App = App
    desktop = ModuleType('carr_library.ui.desktop_app')
    desktop.DesktopFrame = Frame
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app', desktop)
    assert __main__.main(arguments) == 0
    assert seen['main_loop'] and seen['shown']
    return seen


@pytest.mark.parametrize('saved,override,expected', [
    (None, None, 'en'), ('uk', None, 'uk'), ('en', 'uk', 'uk'),
    ('uk', 'en', 'en'), ('uk', 'uk', 'uk'),
])
def test_real_entrypoint_reuses_saved_language_and_cli_override_is_for_one_launch(
        tmp_path, monkeypatch, saved, override, expected):
    from carr_library import preferences
    settings = tmp_path / 'config' / 'settings.json'
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    if saved is not None:
        preferences.remember_interface_language(saved)
    preference = preferences.interface_preference_file()
    before = preference.read_bytes() if preference.exists() else None
    arguments = ['--data-dir', str(tmp_path / 'library')]
    if override is not None:
        arguments.extend(['--ui-language', override])
    seen = _run_desktop_entrypoint(monkeypatch, arguments)
    assert seen['options']['ui_language'] == expected
    assert seen['options']['remember_ui_language'] is preferences.remember_interface_language
    assert 'interface language' not in seen['notice']
    assert (preference.read_bytes() if preference.exists() else None) == before


def test_language_warning_retains_unavailable_library_notice_and_does_not_rewrite(
        tmp_path, monkeypatch):
    import platformdirs
    from carr_library import preferences
    settings = tmp_path / 'settings.json'
    settings.write_bytes(b'{broken-library-location')
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    language_file = preferences.interface_preference_file()
    language_file.write_bytes(b'{broken-language')
    fallback = tmp_path / 'fallback-library'
    monkeypatch.setattr(platformdirs, 'user_data_path', lambda *args, **kwargs: fallback)
    seen = _run_desktop_entrypoint(monkeypatch, [])
    assert seen['options']['ui_language'] == 'en'
    assert seen['library'].root == fallback
    assert 'last library location' in seen['notice']
    assert 'interface language' in seen['notice']
    assert settings.read_bytes() == b'{broken-library-location'
    assert language_file.read_bytes() == b'{broken-language'


def test_non_desktop_entrypoint_does_not_read_interface_preferences(tmp_path, monkeypatch, capsys):
    from carr_library import __main__, preferences
    def unexpected_read(*args, **kwargs):
        raise AssertionError('A non-desktop command must not read interface preferences.')
    monkeypatch.setattr(preferences, 'selected_interface_language', unexpected_read)
    assert __main__.main(['--list-libraries', '--data-dir', str(tmp_path / 'library')]) == 0
    assert json.loads(capsys.readouterr().out) == []


@pytest.mark.parametrize('saved,override,language', [
    ('uk', None, 'uk'), ('en', 'uk', 'uk'), ('uk', 'en', 'en'),
])
@pytest.mark.parametrize('problem', ['missing', 'damaged', 'unreadable'])
def test_desktop_library_recovery_notice_uses_launch_language_without_rewriting_settings(
        tmp_path, monkeypatch, saved, override, language, problem):
    import platformdirs
    from carr_library import preferences
    settings = tmp_path / 'settings.json'
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    selected = LibraryApp(tmp_path / 'Selected library')
    preferences.remember_directory(selected.root)
    preferences.remember_interface_language(saved)
    if problem == 'missing':
        selected.root.rename(tmp_path / 'Disconnected library')
    elif problem == 'damaged':
        settings.write_bytes(b'{damaged-library-location')
    else:
        def unavailable():
            raise OSError('Synthetic read failure — дані збережено')
        monkeypatch.setattr(preferences, 'selected_directory', unavailable)
    settings_before = settings.read_bytes()
    language_before = preferences.interface_preference_file().read_bytes()
    fallback = tmp_path / 'Fallback library'
    monkeypatch.setattr(platformdirs, 'user_data_path', lambda *args, **kwargs: fallback)
    arguments = [] if override is None else ['--ui-language', override]

    seen = _run_desktop_entrypoint(monkeypatch, arguments)

    assert seen['options']['ui_language'] == language
    assert seen['library'].root == fallback
    if language == 'uk':
        assert '«Бібліотека»' in seen['notice']
        assert '«Відкрити папку наявної бібліотеки»' in seen['notice']
        assert 'The last library' not in seen['notice']
        assert 'Could not read the last' not in seen['notice']
    else:
        assert 'Library, Open existing library folder' in seen['notice']
    if problem == 'unreadable':
        assert 'Synthetic read failure — дані збережено' in seen['notice']
    assert settings.read_bytes() == settings_before
    assert preferences.interface_preference_file().read_bytes() == language_before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_invalid_local_model_notice_is_localized_and_literal_search_remains_available(
        tmp_path, monkeypatch, language):
    manifest = tmp_path / 'Invalid model manifest.json'
    manifest.write_text('{"unapproved": true}', encoding='utf-8')
    seen = _run_desktop_entrypoint(monkeypatch, [
        '--data-dir', str(tmp_path / 'Library'), '--ui-language', language,
        '--model-dir', str(tmp_path / 'Absent model'), '--model-manifest', str(manifest),
    ])
    expected = ('Локальна семантична модель недоступна:' if language == 'uk'
                else 'Local semantic model unavailable:')
    assert expected in seen['notice']
    assert 'not the approved MiniLM revision' in seen['notice']
    app = seen['library']
    workspace = app.create_workspace('Retained literal search')
    imported = app.add_text(workspace, 'Original', 'Exact source remains searchable.')
    assert imported['state'] == 'complete'
    hit, = app.search(workspace, 'source remains')
    assert hit.quote == 'source remains' and hit.verified
    assert not (tmp_path / 'Absent model').exists()

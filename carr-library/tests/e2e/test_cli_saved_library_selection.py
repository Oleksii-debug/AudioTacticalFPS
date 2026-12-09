"""Headless commands must never substitute an empty library for a saved one."""
import json

import pytest

from carr_library import __main__, preferences
from carr_library.application import LibraryApp
from carr_library.library_backup import restore_backup


@pytest.fixture
def locations(tmp_path, monkeypatch):
    import platformdirs

    settings = tmp_path / 'settings.json'
    fallback = tmp_path / 'default library'
    monkeypatch.setattr(preferences, 'preference_file', lambda: settings)
    monkeypatch.setattr(platformdirs, 'user_data_path', lambda *args, **kwargs: fallback)
    return settings, fallback


def retained_library(path):
    app = LibraryApp(path)
    workspace = app.create_workspace('Бібліотека — exact selected source')
    text = 'Збережений оригінал. Exact quotation survives recovery.'
    assert app.add_text(workspace, 'Original source', text)['state'] == 'complete'
    return app, workspace, text


@pytest.mark.parametrize('operation', ['backup', 'list', 'search'])
@pytest.mark.parametrize('problem', ['missing', 'invalid-settings', 'unreadable-settings'])
def test_unavailable_saved_location_refuses_without_creating_fallback_or_backup(
        tmp_path, locations, monkeypatch, capsys, operation, problem):
    settings, fallback = locations
    app, workspace, _ = retained_library(tmp_path / 'selected library')
    preferences.remember_directory(app.root)
    if problem == 'missing':
        app.root.rename(tmp_path / 'disconnected original')
    elif problem == 'invalid-settings':
        settings.write_bytes(b'{damaged-saved-location')
    else:
        def unavailable(*args, **kwargs):
            raise OSError('settings temporarily unavailable')
        monkeypatch.setattr(preferences, 'selected_directory', unavailable)
    before = settings.read_bytes()
    backup = tmp_path / 'backup'
    arguments = {'backup': ['--backup', str(backup)],
                 'list': ['--list-libraries'],
                 'search': ['--search', 'Exact quotation', '--workspace', workspace]}[operation]

    assert __main__.main(arguments) == 1
    output = capsys.readouterr()
    assert output.out == ''
    assert '--data-dir' in output.err
    assert 'Traceback' not in output.err
    assert not fallback.exists()
    assert not backup.exists()
    assert settings.read_bytes() == before


@pytest.mark.parametrize('explicit', [False, True])
def test_backup_does_not_create_an_empty_source_library(tmp_path, locations, capsys, explicit):
    settings, fallback = locations
    source = tmp_path / 'explicit missing library' if explicit else fallback
    backup = tmp_path / 'backup'
    arguments = ['--backup', str(backup)]
    if explicit:
        arguments.extend(['--data-dir', str(source)])
    assert __main__.main(arguments) == 1
    output = capsys.readouterr()
    assert output.out == '' and 'backup source library' in output.err
    assert not source.exists()
    assert not backup.exists()
    assert not settings.exists()


@pytest.mark.parametrize('explicit', [False, True])
def test_backup_preserves_selected_original_and_exact_restorable_data(
        tmp_path, locations, capsys, explicit):
    settings, fallback = locations
    app, workspace, original_text = retained_library(tmp_path / 'Дані бібліотеки')
    if explicit:
        settings.write_bytes(b'{unavailable-saved-location')
    else:
        preferences.remember_directory(app.root)
    settings_before = settings.read_bytes()
    original_bytes = {p.name: p.read_bytes() for p in app.assets_dir.iterdir() if p.is_file()}
    backup = tmp_path / 'Резервна копія'
    arguments = ['--backup', str(backup)]
    if explicit:
        arguments.extend(['--data-dir', str(app.root)])

    assert __main__.main(arguments) == 0
    output = capsys.readouterr()
    assert output.err == ''
    checksum = output.out.strip().rsplit(' ', 1)[1]
    restored = tmp_path / 'Відновлено'
    restore_backup(backup, restored, expected_manifest_sha256=checksum)
    recovered = LibraryApp(restored)
    assert [row.id for row in recovered.workspaces()] == [workspace]
    hit, = recovered.search(workspace, 'Exact quotation')
    assert hit.quote == 'Exact quotation'
    assert original_text.encode() in original_bytes.values()
    assert {p.name: p.read_bytes() for p in recovered.assets_dir.iterdir() if p.is_file()} == original_bytes
    assert settings.read_bytes() == settings_before
    assert not fallback.exists()


def test_explicit_list_uses_intended_library_even_when_saved_location_is_invalid(
        tmp_path, locations, capsys):
    settings, fallback = locations
    settings.write_bytes(b'{invalid-settings')
    app, workspace, _ = retained_library(tmp_path / 'explicit library')
    assert __main__.main(['--list-libraries', '--data-dir', str(app.root)]) == 0
    output = capsys.readouterr()
    assert output.err == ''
    assert [row['id'] for row in json.loads(output.out)] == [workspace]
    assert settings.read_bytes() == b'{invalid-settings'
    assert not fallback.exists()

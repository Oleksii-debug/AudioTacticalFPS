"""Headless commands must never substitute an empty library for a saved one."""
import json
import os
from pathlib import Path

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


def _fallback_arguments(operation, fallback, backup):
    app, workspace, _ = retained_library(fallback)
    return {
        'backup': ['--backup', str(backup)],
        'list': ['--list-libraries'],
        'search': ['--search', 'Exact quotation', '--workspace', workspace],
    }[operation]


def _assert_location_refused(capsys, backup):
    output = capsys.readouterr()
    assert output.out == ''
    assert '--data-dir' in output.err
    assert 'Traceback' not in output.err
    assert not backup.exists()


@pytest.mark.skipif(os.name == 'nt', reason='Real POSIX dangling symlink; Windows symlink creation may require privilege.')
@pytest.mark.parametrize('operation', ['backup', 'list', 'search'])
def test_dangling_saved_location_refuses_existing_unrelated_fallback(
        tmp_path, locations, capsys, operation):
    settings, fallback = locations
    backup = tmp_path / 'must not publish'
    arguments = _fallback_arguments(operation, fallback, backup)
    target = tmp_path / 'disconnected preferences.json'
    settings.symlink_to(target)
    assert settings.is_symlink() and not settings.exists()
    assert __main__.main(arguments) == 1
    _assert_location_refused(capsys, backup)
    assert settings.is_symlink() and settings.readlink() == target
    assert not target.exists()
    assert (fallback / 'library.sqlite').is_file()


@pytest.mark.parametrize('operation', ['backup', 'list', 'search'])
def test_saved_location_lookup_denied_refuses_existing_unrelated_fallback(
        tmp_path, locations, monkeypatch, capsys, operation):
    settings, fallback = locations
    backup = tmp_path / 'must not publish'
    arguments = _fallback_arguments(operation, fallback, backup)
    original_lstat = Path.lstat

    def denied(path, *args, **kwargs):
        if path == settings:
            raise PermissionError('synthetic denied settings lookup')
        return original_lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'lstat', denied)
        assert __main__.main(arguments) == 1
    _assert_location_refused(capsys, backup)
    assert not settings.exists()
    assert (fallback / 'library.sqlite').is_file()


def test_genuinely_absent_saved_location_retains_valid_default_backup(
        tmp_path, locations, capsys):
    settings, fallback = locations
    _, workspace, _ = retained_library(fallback)
    backup = tmp_path / 'default backup'
    assert not settings.exists()
    assert __main__.main(['--backup', str(backup)]) == 0
    output = capsys.readouterr()
    assert output.err == ''
    restored = tmp_path / 'restored default'
    restore_backup(backup, restored, expected_manifest_sha256=output.out.strip().rsplit(' ', 1)[1])
    recovered = LibraryApp(restored)
    assert [row.id for row in recovered.workspaces()] == [workspace]
    assert not settings.exists()


@pytest.mark.parametrize('operation', ['backup', 'list', 'search'])
@pytest.mark.parametrize('problem', ['boolean-version', 'float-version',
                                     'duplicate-version', 'duplicate-location'])
def test_ambiguous_saved_location_refuses_all_implicit_commands(
        tmp_path, locations, capsys, operation, problem):
    settings, fallback = locations
    other, _, _ = retained_library(fallback)
    selected, workspace, _ = retained_library(tmp_path / 'Обрана бібліотека')
    a = json.dumps(str(selected.root), ensure_ascii=False)
    b = json.dumps(str(other.root), ensure_ascii=False)
    raw = {
        'boolean-version': f'{{"version":true,"active_data_dir":{a}}}',
        'float-version': f'{{"version":1.0,"active_data_dir":{a}}}',
        'duplicate-version': f'{{"version":1,"version":1,"active_data_dir":{a}}}',
        'duplicate-location': f'{{"version":1,"active_data_dir":{b},"active_data_dir":{a}}}',
    }[problem].encode('utf-8')
    settings.write_bytes(raw)
    backup = tmp_path / 'must not publish'
    args = {'backup': ['--backup', str(backup)],
            'list': ['--list-libraries'],
            'search': ['--search', 'Exact quotation', '--workspace', workspace]}[operation]
    originals = {app.root: {p.name: p.read_bytes() for p in app.assets_dir.iterdir()
                            if p.is_file()} for app in (other, selected)}

    assert __main__.main(args) == 1
    _assert_location_refused(capsys, backup)
    assert settings.read_bytes() == raw
    for app in (other, selected):
        assert {p.name: p.read_bytes() for p in app.assets_dir.iterdir()
                if p.is_file()} == originals[app.root]
    # The explicit intended selection still works and does not rewrite settings.
    assert __main__.main(['--list-libraries', '--data-dir', str(selected.root)]) == 0
    output = capsys.readouterr()
    assert output.err == ''
    assert [row['id'] for row in json.loads(output.out)] == [workspace]
    assert settings.read_bytes() == raw

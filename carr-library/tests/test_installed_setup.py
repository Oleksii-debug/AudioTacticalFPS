"""Real file/lease admission for the fixed shipped setup; no helper executes."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import installed_setup as setup
from carr_library.installation_lease import installation_lease


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / 'Resonance' / 'app'
    environment = root / '.venv'
    executable = environment / 'Scripts/python.exe'
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b'Synthetic interpreter identity; never executed.')
    (environment / '.installation-complete').touch()
    module = environment / 'Lib/site-packages/carr_library/installed_setup.py'
    module.parent.mkdir(parents=True)
    module.write_bytes(b'Synthetic installed origin; never imported.')
    (root / 'runtime').mkdir()
    files = {}
    for name in sorted(set(setup.REQUIRED) | {setup.SETUP_DIRECTORY + '/runtime-notices/LICENSE.txt'}):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = ('Synthetic unexecuted setup asset: ' + name).encode('utf-8')
        path.write_bytes(data)
        files[name] = sha256(data).hexdigest()
    manifest = dict(schema=1, target='Windows x64 / CPython 3.11', bundled_python=True,
                    bundled_model=False, bundled_ocr=False, files=files)
    (root / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32', prefix=str(environment),
        base_prefix=str(root / 'runtime'), executable=str(executable)))
    monkeypatch.setattr(setup, '__file__', str(module))
    return root


def managed(root):
    (root.parent / 'managed-install.ini').write_text('[installation]\nstate=complete\n', encoding='utf-8')
    (root.parent / 'installation.lease').touch()


def test_fixed_launcher_is_dispatched_with_the_actual_application_lease_held(installed):
    managed(installed)
    before = {path: path.read_bytes() for path in installed.rglob('*') if path.is_file()}
    calls = []

    def open_native(path):
        assert path == str(installed / setup.LAUNCHER)
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with installation_lease(installed.parent, exclusive=True):
                pytest.fail('A maintenance writer overlapped the setup handoff.')
        calls.append(path)
        return True

    assert setup.open_ukrainian_voice_setup(open_native) == installed / setup.LAUNCHER
    assert calls == [str(installed / setup.LAUNCHER)]
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(installed.parent, exclusive=True):
        pass  # The handoff did not leak a new lease after returning.


def test_existing_maintenance_owner_prevents_setup_dispatch(installed):
    managed(installed)
    opened = Mock(return_value=True)
    with installation_lease(installed.parent, exclusive=True):
        with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
            setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


@pytest.mark.parametrize('executable_name', ['python.exe', 'pythonw.exe'])
def test_portable_installed_copy_keeps_the_existing_launcher_path(installed, executable_name):
    executable = installed / '.venv/Scripts' / executable_name
    if not executable.exists():
        executable.write_bytes(b'Synthetic windowed interpreter identity; never executed.')
    setup.sys.executable = str(executable)
    opened = Mock(return_value=True)
    setup.open_ukrainian_voice_setup(opened)
    opened.assert_called_once_with(str(installed / setup.LAUNCHER))


@pytest.mark.parametrize('changed', ['launcher', 'helper', 'unlisted', 'linked'])
def test_changed_setup_is_never_opened(installed, tmp_path, changed):
    helper = installed / setup.SETUP_DIRECTORY / 'setup_ukrainian_voices.py'
    if changed == 'launcher':
        (installed / setup.LAUNCHER).write_text('Changed command.', encoding='utf-8')
    elif changed == 'helper':
        helper.write_text('Changed setup.', encoding='utf-8')
    elif changed == 'unlisted':
        (helper.parent / 'unlisted.py').write_text('Unlisted source.', encoding='utf-8')
    else:
        (tmp_path / 'linked-setup.py').hardlink_to(helper)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


@pytest.mark.parametrize('missing', ['setup_ukrainian_voices.py', 'prepare_piper_voice.py',
                                    'piper-windows.lock.json'])
def test_absent_shipped_helper_is_reported_as_not_installed(installed, missing):
    path = installed / 'bundle-manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    del manifest['files'][setup.SETUP_DIRECTORY + '/' + missing]
    path.write_text(json.dumps(manifest), encoding='utf-8')
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='not installed'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


@pytest.mark.parametrize('wrong', ['source', 'interpreter', 'base_runtime', 'platform', 'incomplete'])
def test_only_the_completed_running_windows_installation_can_supply_setup(installed, monkeypatch, wrong):
    if wrong == 'source':
        monkeypatch.setattr(setup, '__file__', str(installed.parent / 'source/installed_setup.py'))
    elif wrong == 'interpreter':
        setup.sys.executable = str(installed.parent / 'another/python.exe')
    elif wrong == 'base_runtime':
        setup.sys.base_prefix = str(installed.parent / 'another/runtime')
    elif wrong == 'platform':
        setup.sys.platform = 'linux'
    else:
        (installed / '.venv/.installation-complete').unlink()
    # Neither a plausible CWD nor a configured data-protection root authorizes
    # another installation's executable files.
    monkeypatch.chdir(installed)
    monkeypatch.setenv('CARR_PROGRAM_DIR', str(installed))
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()


def test_rejected_native_open_does_not_report_setup_as_started(installed):
    opened = Mock(return_value=False)
    with pytest.raises(setup.SetupUnavailable, match='Windows could not open'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_called_once_with(str(installed / setup.LAUNCHER))


def test_fixed_setup_byte_budget_is_checked_before_payload_read(installed, monkeypatch):
    launcher = installed / setup.LAUNCHER
    monkeypatch.setattr(setup, 'MAX_SETUP_BYTES', launcher.stat().st_size - 1)
    read, opened_paths = setup.verified_reader, []
    def observe(path):
        opened_paths.append(path)
        return read(path)
    monkeypatch.setattr(setup, 'verified_reader', observe)
    opened = Mock(return_value=True)
    with pytest.raises(setup.SetupUnavailable, match='could not be verified'):
        setup.open_ukrainian_voice_setup(opened)
    opened.assert_not_called()
    assert opened_paths == [installed / 'bundle-manifest.json']

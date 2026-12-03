"""First-use setup handoff reuses exact core admission and the offline installer.

All executable payloads here are inert fixtures. Windows creation/readback of
the actual shortcut and the shipped CMD are required in the owner workflow.
"""
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from tests.packaging.test_local_native_copy import core, inventory, seal, setup, sha


@pytest.fixture
def prepared(core, tmp_path, monkeypatch):
    output = tmp_path / "Встановлена програма Ω 'quoted'"
    shutil.copytree(core, output)
    native = output / 'native-runtime'
    (native / 'bin').mkdir(parents=True)
    for name in ('bin/msvcp140.dll', 'bin/msvcp140_1.dll', 'native-manifest.json'):
        (native / name).write_bytes(b'PUBLIC INERT NATIVE FIXTURE')
    seal(output, bundled_native_runtime=True)
    report = dict(status='PREPARED_NOT_INSTALLED', bundle=str(output),
                  install_command=str(output / 'Install.cmd'),
                  source_manifest_sha256=sha(core / 'bundle-manifest.json'),
                  manifest_sha256=sha(output / 'bundle-manifest.json'))
    events = []
    @contextmanager
    def application(_):
        yield SimpleNamespace(SOURCE_LOCK_SHA256=setup.NATIVE_LOCK_SHA256, HOST_DLLS={},
                              verify_native_runtime=lambda path: events.append(('native', path)))
    monkeypatch.setattr(setup, '_application', application)
    monkeypatch.setattr(setup, '_require_windows', lambda path: None)
    shortcut = tmp_path / 'Резонанс.lnk'

    def install(command, **options):
        events.append(('install', command, options))
        assert command == [output / 'runtime/python.exe', '-I', '-B', '-X', 'utf8',
                           output / 'install_windows.py']
        assert options['cwd'] == output
        options['log'].write_bytes(b'PUBLIC SYNTHETIC INSTALLER DIAGNOSTICS')
        scripts = output / '.venv' / 'Scripts'
        scripts.mkdir(parents=True)
        (scripts / 'python.exe').write_bytes(b'PUBLIC INERT INSTALLED INTERPRETER')
        (output / '.venv/.installation-complete').write_bytes(b'')

    def link(target, value, work):
        events.append(('shortcut', target, value))
        shortcut.write_bytes(b'PUBLIC SYNTHETIC SHORTCUT')
        return shortcut

    # New entrypoints deliberately remain absent on the failing baseline.
    monkeypatch.setattr(setup, '_run_owned', install, raising=False)
    monkeypatch.setattr(setup, '_shortcut', link, raising=False)
    return SimpleNamespace(core=core, output=output, report=report, events=events,
                           shortcut=shortcut, install=install)


def test_complete_handoff_retains_core_and_payload_and_only_then_advertises_start_menu(prepared):
    case = prepared
    before = inventory(case.core)
    local = json.loads((case.output / 'bundle-manifest.json').read_bytes())
    result = setup._install_prepared(case.core, case.report)
    assert result['status'] == 'INSTALLED' and result['offline_install'] == 'PASS'
    assert result['shortcut_target_integrity'] == 'PASS'
    assert result['shortcut'] == str(case.shortcut)
    assert result['launcher'] == str(case.output / 'ResearchLibrary.cmd')
    assert inventory(case.core) == before
    assert all(sha(case.output / name) == digest for name, digest in local['files'].items())
    assert [event[0] for event in case.events] == ['native', 'install', 'native', 'shortcut']


@pytest.mark.parametrize('damage', ['source-receipt', 'local-receipt', 'status', 'changed-payload',
                                    'changed-profile', 'existing-environment'])
def test_unbound_prepared_folder_never_runs_installer_or_creates_shortcut(prepared, damage):
    case = prepared
    if damage == 'source-receipt':
        case.report['source_manifest_sha256'] = '0' * 64
    elif damage == 'local-receipt':
        case.report['manifest_sha256'] = '0' * 64
    elif damage == 'status':
        case.report['status'] = 'INSTALLED'
    elif damage == 'changed-payload':
        (case.output / 'runtime/python.exe').write_bytes(b'CHANGED BOOTSTRAP')
    elif damage == 'changed-profile':
        seal(case.output, bundled_native_runtime=True, source_commit='c' * 40)
        case.report['manifest_sha256'] = sha(case.output / 'bundle-manifest.json')
    else:
        (case.output / '.venv').mkdir()
    before = inventory(case.core), inventory(case.output)
    with pytest.raises((ValueError, OSError)):
        setup._install_prepared(case.core, case.report)
    assert not any(event[0] in ('install', 'shortcut') for event in case.events)
    assert not case.shortcut.exists()
    assert (inventory(case.core), inventory(case.output)) == before


@pytest.mark.parametrize('failure', ['installer', 'missing-marker', 'nonempty-marker',
                                    'changed-manifest', 'changed-source', 'shortcut'])
def test_failure_retains_owned_files_and_never_claims_complete_handoff(prepared, monkeypatch, failure):
    case = prepared
    original = inventory(case.core)
    def install(command, **options):
        case.events.append(('install-attempt', command))
        if failure == 'installer':
            raise subprocess.CalledProcessError(17, command)
        case.install(command, **options)
        marker = case.output / '.venv/.installation-complete'
        if failure == 'missing-marker':
            marker.unlink()
        elif failure == 'nonempty-marker':
            marker.write_bytes(b'NOT A COMPLETION MARKER')
        elif failure == 'changed-manifest':
            path = case.output / 'bundle-manifest.json'
            path.write_bytes(path.read_bytes() + b'\n')
        elif failure == 'changed-source':
            path = case.core / 'bundle-manifest.json'
            path.write_bytes(path.read_bytes() + b'\n')
    monkeypatch.setattr(setup, '_run_owned', install)
    if failure == 'shortcut':
        monkeypatch.setattr(setup, '_shortcut', lambda *args: None)
    with pytest.raises((ValueError, OSError, RuntimeError, subprocess.CalledProcessError)) as error:
        setup._install_prepared(case.core, case.report)
    assert any(event[0] == 'install-attempt' for event in case.events)
    if failure == 'installer':
        assert isinstance(error.value, subprocess.CalledProcessError) and error.value.returncode == 17
    assert case.output.is_dir() and not case.shortcut.exists()
    if failure != 'changed-source':
        assert inventory(case.core) == original
    assert not any(event[0] == 'shortcut' for event in case.events)


def test_prepare_only_cli_remains_prepare_only(prepared, monkeypatch, capsys):
    case = prepared
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: case.report)
    monkeypatch.setattr(setup, '_install_prepared',
                        lambda *args: pytest.fail('Prepare-only API must never install.'), raising=False)
    assert setup.main(['--bundle', str(case.core), '--output', str(case.output), '--download', '--ui-language', 'en']) == 0
    assert not (case.output / '.venv').exists()
    assert case.report['install_command'] in capsys.readouterr().out


def test_interactive_handoff_requests_install_consent_and_finishes_with_start_menu(prepared, monkeypatch, capsys):
    case = prepared
    prompts = []
    def consent(prompt):
        prompts.append(prompt)
        assert 'installed offline and added to the Start menu' in capsys.readouterr().out
        return 'YES'
    monkeypatch.setattr('builtins.input', consent)
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: case.report)
    monkeypatch.setattr(setup, '_launch_installed', lambda *args: pytest.fail('Opening the app is a separate explicit action.'))
    assert setup.main(['--bundle', str(case.core), '--output', str(case.output),
                       '--interactive', '--install', '--ui-language', 'en']) == 0
    assert prompts == ['Type YES to prepare and install: ']
    output = capsys.readouterr().out
    assert 'Press the Windows key and search for Resonance' in output
    assert json.loads(output.splitlines()[-1])['status'] == 'INSTALLED'


@pytest.mark.parametrize('answer', ['', 'NO', 'yes'])
def test_install_action_still_requires_exact_consent_before_any_preparation(core, tmp_path, monkeypatch, answer):
    monkeypatch.setattr('builtins.input', lambda prompt: answer)
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: pytest.fail('Declined setup must not prepare.'))
    output = tmp_path / 'absent'
    assert setup.main(['--bundle', str(core), '--output', str(output), '--interactive', '--install']) == 0
    assert not output.exists() and not (core / '.venv').exists()


def test_launch_requires_explicit_install_before_any_preparation(monkeypatch):
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: pytest.fail('Invalid action must not prepare.'))
    assert setup.main(['--launch', '--download']) == 1


def test_installer_failure_propagates_through_cli_without_success_or_launch(prepared, monkeypatch, capsys):
    case = prepared
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: case.report)
    def failure(*args):
        raise subprocess.CalledProcessError(17, ['existing-installer'])
    monkeypatch.setattr(setup, '_install_prepared', failure, raising=False)
    monkeypatch.setattr(setup, '_launch_installed', lambda *args: pytest.fail('A failed install must not launch.'), raising=False)
    assert setup.main(['--bundle', str(case.core), '--output', str(case.output),
                       '--download', '--install', '--launch']) == 1
    output = capsys.readouterr()
    assert '17' in output.err and 'Installation complete' not in output.out


def test_shipped_cmd_selects_install_and_retains_errorlevel():
    command = (setup.HERE / 'SetupLocalNative.cmd').read_text()
    assert '--interactive --install' in command
    assert '%ERRORLEVEL%' in command and 'exit /b %CARR_NATIVE_SETUP_EXIT%' in command


@pytest.fixture
def shortcut_case(tmp_path, monkeypatch):
    """Synthetic process doubles; actual .lnk creation is a Windows release gate."""
    target = tmp_path / "Резонанс local Ω 'quoted'"
    target.mkdir()
    (target / 'ResearchLibrary.cmd').write_bytes(b'PUBLIC NONEXECUTABLE COMMAND SENTINEL')
    roaming = tmp_path / 'Профіль Ω'
    folder = roaming / 'Microsoft/Windows/Start Menu/Programs'
    folder.mkdir(parents=True)
    windows = tmp_path / 'Windows'
    windows.mkdir()
    work = tmp_path / 'work'
    work.mkdir()
    monkeypatch.setenv('APPDATA', str(roaming))
    monkeypatch.setenv('SystemRoot', str(windows))
    value = dict(source_commit='a' * 40)
    final = folder / ('Резонанс — Resonance (' + 'a' * 12 + ').lnk')
    return SimpleNamespace(target=target, folder=folder, windows=windows,
                           work=work, value=value, final=final)


def test_shortcut_passes_exact_unicode_and_quotes_to_native_creator(shortcut_case, monkeypatch):
    case = shortcut_case
    # A stray native launcher is not selected unless the sealed profile declares it.
    (case.target / 'ResearchLibrary.exe').write_bytes(b'UNDECLARED INERT LAUNCHER')
    calls = []

    def run(command, **options):
        calls.append(command)
        assert command[-2] == '-EncodedCommand' and command[-1].isascii()
        assert '-Sta' in command
        script = base64.b64decode(command[-1], validate=True).decode('utf-16-le')
        assert str(case.target).replace("'", "''") in script
        assert str(case.target / 'ResearchLibrary.cmd').replace("'", "''") in script
        assert 'ResearchLibrary.exe' not in script
        assert options['cwd'] == case.target
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        temporary.write_bytes(b'PUBLIC SYNTHETIC SHORTCUT SENTINEL')

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) == case.final
    assert case.final.read_bytes() == b'PUBLIC SYNTHETIC SHORTCUT SENTINEL'
    assert len(calls) == 1
    assert list(case.folder.iterdir()) == [case.final]


@pytest.mark.parametrize('moment', ['before', 'during'])
def test_shortcut_retains_a_foreign_destination(shortcut_case, monkeypatch, moment):
    case = shortcut_case
    if moment == 'before':
        case.final.write_bytes(b'FOREIGN LINK MUST REMAIN')

    def run(command, **options):
        if moment == 'before':
            pytest.fail('An existing shortcut must be refused before native execution.')
        case.final.write_bytes(b'FOREIGN LINK MUST REMAIN')
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        temporary.write_bytes(b'PUBLIC SYNTHETIC SHORTCUT SENTINEL')

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    assert case.final.read_bytes() == b'FOREIGN LINK MUST REMAIN'
    assert list(case.folder.iterdir()) == [case.final]


@pytest.mark.parametrize('failure', ['process', 'empty', 'overlarge', 'symlink'])
def test_failed_shortcut_does_not_publish_a_placeholder(shortcut_case, monkeypatch, failure):
    case = shortcut_case
    foreign = case.work / 'foreign.txt'
    foreign.write_bytes(b'FOREIGN BYTES MUST REMAIN')

    def run(command, **options):
        temporary, = case.folder.glob('.resonance-shortcut-*.lnk')
        if failure == 'process':
            raise RuntimeError('Synthetic native readback refused a different target.')
        if failure == 'overlarge':
            temporary.write_bytes(b'x' * (1024 * 1024 + 1))
        if failure == 'symlink':
            temporary.unlink()
            temporary.symlink_to(foreign)
        # The empty case retains mkstemp's zero-byte placeholder.

    monkeypatch.setattr(setup, '_run_owned', run)
    assert setup._shortcut(case.target, case.value, case.work) is None
    assert not case.final.exists()
    assert list(case.folder.iterdir()) == []
    assert foreign.read_bytes() == b'FOREIGN BYTES MUST REMAIN'


@pytest.mark.parametrize('returncode', [0, 17])
def test_owned_install_process_cleans_shell_environment_and_preserves_failure(tmp_path, monkeypatch, returncode):
    from carr_library.audio import windows_job
    events = []
    monkeypatch.setenv('PSModulePath', 'incompatible-parent-PowerShell-modules')
    monkeypatch.setenv('PYTHONPATH', 'unrelated-source')
    monkeypatch.setenv('CARR_FFMPEG', 'unrelated-runtime')
    class Child:
        def __init__(self, command, **options):
            events.append('started')
            assert not any(name.casefold() == 'psmodulepath' for name in options['env'])
            assert 'PYTHONPATH' not in options['env'] and 'CARR_FFMPEG' not in options['env']
            assert options['env']['PIP_NO_INDEX'] == '1'
            assert options['env']['HF_HUB_OFFLINE'] == '1'
            assert options['stdin_pipe'] is False
        def poll(self):
            return returncode
        def close(self):
            events.append('closed')
            return True
    monkeypatch.setattr(windows_job, 'JobProcess', Child)
    options = dict(cwd=tmp_path, log=tmp_path / 'install.txt')
    if returncode:
        with pytest.raises(subprocess.CalledProcessError) as error:
            setup._run_owned(['public-synthetic-command'], **options)
        assert error.value.returncode == returncode
    else:
        setup._run_owned(['public-synthetic-command'], **options)
    assert events == ['started', 'closed']


def test_optional_launch_reuses_model_ocr_and_saved_language_contract(prepared, monkeypatch):
    case = prepared
    for name in ('models/minilm-manifest.json', 'ocr/ocr-manifest.json'):
        path = case.output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'PUBLIC SYNTHETIC LAUNCH INPUT')
    monkeypatch.setenv('CARR_FFMPEG', 'unrelated-runtime')
    calls = []
    def run(command, **options):
        calls.append((command, options))
        return 13
    monkeypatch.setattr(setup.subprocess, 'call', run)
    assert setup._launch_installed(case.report) == 13
    command, options = calls[0]
    assert command == [str(case.output / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                       '-m', 'carr_library', '--model-dir', str(case.output / 'models/minilm'),
                       '--model-manifest', str(case.output / 'models/minilm-manifest.json')]
    assert options['cwd'] == case.output
    assert options['env']['CARR_PROGRAM_DIR'] == str(case.output)
    assert options['env']['CARR_OCR_DIR'] == str(case.output / 'ocr')
    assert options['env']['HF_HUB_OFFLINE'] == '1' and 'CARR_FFMPEG' not in options['env']
    assert '--ui-language' not in command

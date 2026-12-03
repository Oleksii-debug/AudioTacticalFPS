"""Portable admission checks for the native first-run probe; not Windows execution."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load(relative):
    spec = importlib.util.spec_from_file_location('first_run_' + Path(relative).stem, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


launcher = load('packaging/native-launcher/probe_installed_windows.py')
desktop = load('scripts/windows_installed_desktop_smoke.py')


def test_private_profile_uses_actual_platform_directory_overrides_without_changing_parent(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', 'parent-local')
    monkeypatch.setenv('WIN_PD_OVERRIDE_LOCAL_APPDATA', 'parent-platform-local')
    environment = launcher.profile_environment(tmp_path)
    assert environment['LOCALAPPDATA'] == environment['WIN_PD_OVERRIDE_LOCAL_APPDATA'] == str(tmp_path / 'local')
    assert environment['APPDATA'] == environment['WIN_PD_OVERRIDE_APPDATA'] == str(tmp_path / 'roaming')
    assert (tmp_path / 'local').is_dir() and (tmp_path / 'roaming').is_dir()
    import os
    assert os.environ['LOCALAPPDATA'] == 'parent-local'
    assert os.environ['WIN_PD_OVERRIDE_LOCAL_APPDATA'] == 'parent-platform-local'


@pytest.mark.parametrize('bundled', [False, True])
def test_ordinary_argument_admission_preserves_model_selection_and_saved_language(tmp_path, bundled):
    if bundled:
        (tmp_path / 'models').mkdir()
        (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    arguments = [str(tmp_path / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8', '-m', 'carr_library']
    if bundled:
        arguments.extend(['--model-dir', str(tmp_path / 'models/minilm'), '--model-manifest',
                          str(tmp_path / 'models/minilm-manifest.json')])
    launcher.validate_arguments(arguments, tmp_path)
    with pytest.raises(RuntimeError, match='unexpected application arguments'):
        launcher.validate_arguments([*arguments, '--ui-language', 'en'], tmp_path)


@pytest.mark.parametrize('mutation', ['missing-model', 'foreign-model', 'missing-isolation', 'diagnostic'])
def test_observed_launcher_arguments_cannot_hide_a_different_launch(tmp_path, mutation):
    (tmp_path / 'models').mkdir()
    (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    arguments = launcher.expected_arguments(tmp_path)
    if mutation == 'missing-model':
        arguments = arguments[:7]
    elif mutation == 'foreign-model':
        arguments[8] = str(tmp_path / 'another-model')
    elif mutation == 'missing-isolation':
        arguments.remove('-I')
    else:
        arguments.append('--self-test')
    with pytest.raises(RuntimeError, match='unexpected application arguments'):
        launcher.validate_arguments(arguments, tmp_path)


@pytest.mark.parametrize('runtime', [False, True])
def test_venv_redirector_and_base_runtime_preserve_the_same_model_arguments(tmp_path, runtime):
    (tmp_path / 'models').mkdir()
    (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    arguments = launcher.expected_arguments(tmp_path)
    executable = tmp_path / ('runtime/python.exe' if runtime else '.venv/Scripts/python.exe')
    arguments[0] = str(executable)
    row = dict(ProcessId=102, ParentProcessId=101, ExecutablePath=str(executable))
    identity = launcher.validate_child(row, arguments, tmp_path, 101, runtime=runtime)
    assert identity == dict(pid=102, parent_pid=101, executable=str(executable), arguments=arguments)
    assert identity['arguments'][1:] == launcher.expected_arguments(tmp_path)[1:]


@pytest.mark.parametrize('mutation', ['unrelated-parent', 'foreign-executable', 'invalid-pid',
                                     'wrong-argv-program', 'missing-model', 'forced-language'])
def test_runtime_child_cannot_bypass_chain_model_or_language_admission(tmp_path, mutation):
    (tmp_path / 'models').mkdir()
    (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    arguments = launcher.expected_arguments(tmp_path)
    arguments[0] = str(tmp_path / 'runtime/python.exe')
    row = dict(ProcessId=102, ParentProcessId=101, ExecutablePath=arguments[0])
    if mutation == 'unrelated-parent':
        row['ParentProcessId'] = 999
    elif mutation == 'foreign-executable':
        row['ExecutablePath'] = str(tmp_path / 'external/python.exe')
    elif mutation == 'invalid-pid':
        row['ProcessId'] = True
    elif mutation == 'wrong-argv-program':
        arguments[0] = str(tmp_path / '.venv/Scripts/python.exe')
    elif mutation == 'missing-model':
        arguments = arguments[:7]
    else:
        arguments.extend(['--ui-language', 'uk'])
    with pytest.raises(RuntimeError):
        launcher.validate_child(row, arguments, tmp_path, 101, runtime=True)


def test_model_free_desktop_is_explicitly_not_semantic_acceptance(tmp_path):
    report = {'checks': []}
    desktop.selected_model(SimpleNamespace(library=SimpleNamespace(semantic_ranker=None)), tmp_path, report)
    assert report == {'checks': [], 'semantic_inference': 'NOT_INCLUDED'}


@pytest.mark.parametrize('ranker', [None, object()])
def test_missing_or_substitute_ranker_cannot_qualify_the_visible_desktop(tmp_path, ranker):
    (tmp_path / 'models').mkdir()
    (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    report = {'checks': []}
    with pytest.raises(AssertionError, match='fell back'):
        desktop.selected_model(SimpleNamespace(library=SimpleNamespace(semantic_ranker=ranker)),
                               tmp_path, report)
    assert 'semantic_inference' not in report


def test_another_selected_model_cannot_qualify_the_bundled_model(tmp_path):
    from carr_library.semantic import OfflineSemanticRanker
    (tmp_path / 'models/minilm').mkdir(parents=True)
    (tmp_path / 'models/minilm-manifest.json').write_text('{}')
    # No inference is substituted: admission must reject this uninitialized
    # foreign-path object before any runtime/tokenizer access can occur.
    ranker = object.__new__(OfflineSemanticRanker)
    ranker.directory = tmp_path / 'foreign-model'
    with pytest.raises(AssertionError, match='another directory'):
        desktop.selected_model(SimpleNamespace(library=SimpleNamespace(semantic_ranker=ranker)),
                               tmp_path, {'checks': []})


def test_cim_child_observation_uses_system_modules_without_changing_parent(tmp_path, monkeypatch):
    import json

    row = dict(ProcessId=102, ParentProcessId=101, ExecutablePath='selected/python.exe',
               CommandLine='original command line')
    for key in ('PSModulePath', 'PSMODULEPATH', 'psmodulepath'):
        inherited = {'SystemRoot': str(tmp_path / 'synthetic Windows'),
                     key: 'incompatible pwsh modules', 'APPDATA': 'parent profile'}
        before, calls = dict(inherited), []
        monkeypatch.setattr(launcher, 'os', SimpleNamespace(environ=inherited))

        def checked(command, **options):
            calls.append((command, options))
            return json.dumps(row).encode('utf-8-sig')

        monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(check_output=checked))
        assert launcher._native_children(101) == [row]
        assert len(calls) == 1
        command, options = calls[0]
        assert command[:4] == [str(Path(inherited['SystemRoot']) /
            'System32/WindowsPowerShell/v1.0/powershell.exe'),
            '-NoProfile', '-NonInteractive', '-Command']
        assert "ParentProcessId = 101 AND Name = 'python.exe'" in command[4]
        assert 'ProcessId,ParentProcessId,ExecutablePath,CommandLine' in command[4]
        assert options['timeout'] == 10
        assert not any(name.upper() == 'PSMODULEPATH' for name in options['env'])
        assert options['env']['APPDATA'] == 'parent profile'
        assert inherited == before


def test_cim_child_observation_keeps_inventory_and_byte_limits(monkeypatch):
    monkeypatch.setattr(launcher, 'os', SimpleNamespace(environ={'SystemRoot': 'Windows'}))
    for raw, message in ((b'X' * 65537, 'fixed bound'), (b'[{},{}]', 'unexpected child inventory')):
        monkeypatch.setattr(launcher, 'subprocess',
                            SimpleNamespace(check_output=lambda *args, _raw=raw, **kwargs: _raw))
        with pytest.raises(RuntimeError, match=message):
            launcher._native_children(101)
    for raw in (b'', b' \n', b'null', b'[]'):
        monkeypatch.setattr(launcher, 'subprocess',
                            SimpleNamespace(check_output=lambda *args, _raw=raw, **kwargs: _raw))
        assert launcher._native_children(101) == []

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


@pytest.mark.parametrize('foreign_profile', [False, True], ids=['owned-alias', 'foreign-profile'])
def test_parent_canonicalizes_owned_temporary_root_without_accepting_foreign_preferences(
        tmp_path, monkeypatch, foreign_profile):
    import json
    from hashlib import sha256

    # This existing '..' alias exercises the same lexical/canonical distinction
    # as a Windows short-name temporary path, without requiring symlink privilege.
    root = tmp_path.resolve(strict=True)
    (root / 'segment').mkdir()
    (root / 'owned').mkdir()
    temporary = root / 'segment' / '..' / 'owned'
    settings = (root / ('foreign' if foreign_profile else 'owned') /
                'local' / 'Universal Research Library' / 'settings.json')
    bundle = root / 'bundle'
    bundle.mkdir()
    (bundle / 'bundle-manifest.json').write_text('{"bundled_launcher": true}', encoding='utf-8')
    report_file = root / 'report.json'
    launches = []

    class OwnedTemporary:
        def __enter__(self):
            return str(temporary)

        def __exit__(self, *unused):
            return False

    def completed_child(command, **unused):
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_bytes(b'{"ui_language": "uk"}\n')
        child_report = Path(command[command.index('--report') + 1])
        child_report.write_text(json.dumps({
            'status': 'PASS', 'checks': [], 'settings_path': str(settings),
            'settings_sha256': sha256(settings.read_bytes()).hexdigest(),
        }), encoding='utf-8')
        return SimpleNamespace(returncode=0)

    def ordinary_launch(actual_bundle, **options):
        launches.append((actual_bundle, options['language']))
        return {'status': 'PASS'}

    original_subprocess = desktop.subprocess
    monkeypatch.setattr(desktop, 'sys', SimpleNamespace(
        platform='win32', executable=str(root / 'controller-python.exe')))
    monkeypatch.setattr(desktop, 'admit', lambda args: (bundle, 'fixture-manifest'))
    monkeypatch.setattr(desktop, 'TemporaryDirectory', lambda **unused: OwnedTemporary())
    monkeypatch.setattr(desktop, 'subprocess', SimpleNamespace(
        run=completed_child, DEVNULL=original_subprocess.DEVNULL,
        STDOUT=original_subprocess.STDOUT))
    monkeypatch.setattr(desktop, 'load_script', lambda name: SimpleNamespace(
        profile_environment=launcher.profile_environment,
        observe_ordinary_launch=ordinary_launch))

    exit_code = desktop.main(['--bundle', str(bundle), '--source-commit', 'fixture',
                              '--report', str(report_file)])
    report = json.loads(report_file.read_bytes())
    if foreign_profile:
        assert exit_code == 1 and report['status'] == 'FAIL'
        assert report['error'] == 'The accepted language belongs to an external preference profile.'
        assert launches == []
    else:
        assert exit_code == 0 and report['status'] == 'PASS'
        assert launches == [(bundle, 'uk')]
        assert report['ordinary_launch'] == {'status': 'PASS'}
        assert report['settings_sha256'] == sha256(settings.read_bytes()).hexdigest()


def test_process_inventory_timeout_is_not_identity_and_can_be_reobserved_within_deadline(
        tmp_path, monkeypatch):
    import io
    import json

    original_subprocess = launcher.subprocess
    calls = []
    clock = [100.0]
    row = dict(ProcessId=102, ParentProcessId=101,
               ExecutablePath=str(tmp_path / '.venv/Scripts/python.exe'), CommandLine='observed')

    def query(arguments, *, timeout):
        calls.append((arguments, timeout))
        if len(calls) == 1:
            clock[0] += timeout
            raise original_subprocess.TimeoutExpired(arguments, timeout)
        return json.dumps(row).encode('utf-8')

    monkeypatch.setattr(launcher, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(
        check_output=query, TimeoutExpired=original_subprocess.TimeoutExpired))
    log = io.BytesIO()
    assert launcher.query_python_children('powershell.exe', 101, deadline=175, log=log) == []
    assert json.loads(log.getvalue()) == {
        'event': 'ordinary-process-query-timeout', 'parent_pid': 101, 'timeout_seconds': 10}
    assert launcher.query_python_children('powershell.exe', 101, deadline=175, log=log) == [row]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert calls[0][0][:4] == ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command']
    assert "ParentProcessId = 101 AND Name = 'python.exe'" in calls[0][0][4]
    # A returned inventory still has to pass the unchanged chain/argument guard.
    with pytest.raises(RuntimeError, match='another process chain'):
        launcher.validate_child(row, launcher.expected_arguments(tmp_path), tmp_path, 999)


@pytest.mark.parametrize('now', [175.0, 176.0], ids=['at-deadline', 'after-deadline'])
def test_process_inventory_does_not_start_another_query_after_launch_deadline(monkeypatch, now):
    import io

    def forbidden_query(*args, **kwargs):
        raise AssertionError('An exhausted ordinary-launch deadline cannot start a query.')

    monkeypatch.setattr(launcher, 'time', SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(check_output=forbidden_query))
    log = io.BytesIO()
    assert launcher.query_python_children('powershell.exe', 101, deadline=175, log=log) == []
    assert log.getvalue() == b''


def test_process_inventory_last_attempt_is_capped_by_remaining_launch_budget(monkeypatch):
    import io

    original_subprocess = launcher.subprocess
    timeouts = []

    def query(arguments, *, timeout):
        timeouts.append(timeout)
        raise original_subprocess.TimeoutExpired(arguments, timeout)

    monkeypatch.setattr(launcher, 'time', SimpleNamespace(monotonic=lambda: 172.5))
    monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(
        check_output=query, TimeoutExpired=original_subprocess.TimeoutExpired))
    assert launcher.query_python_children('powershell.exe', 101, deadline=175, log=io.BytesIO()) == []
    assert timeouts == [2.5]


def test_process_inventory_non_timeout_failure_is_not_retried_or_accepted(monkeypatch):
    import io

    original_subprocess = launcher.subprocess
    error = original_subprocess.CalledProcessError(1, ['powershell.exe'])

    def query(*args, **kwargs):
        raise error

    monkeypatch.setattr(launcher, 'time', SimpleNamespace(monotonic=lambda: 100))
    monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(
        check_output=query, TimeoutExpired=original_subprocess.TimeoutExpired))
    log = io.BytesIO()
    with pytest.raises(original_subprocess.CalledProcessError) as caught:
        launcher.query_python_children('powershell.exe', 101, deadline=175, log=log)
    assert caught.value is error and log.getvalue() == b''


@pytest.mark.parametrize('payload,error', [
    (b'{invalid', ValueError),
    (b'[{},{}]', RuntimeError),
    (b' ' * 65537, RuntimeError),
], ids=['malformed-json', 'ambiguous-inventory', 'oversized-inventory'])
def test_process_inventory_malformed_or_ambiguous_results_remain_failures(monkeypatch, payload, error):
    import io

    original_subprocess = launcher.subprocess
    monkeypatch.setattr(launcher, 'time', SimpleNamespace(monotonic=lambda: 100))
    monkeypatch.setattr(launcher, 'subprocess', SimpleNamespace(
        check_output=lambda *args, **kwargs: payload, TimeoutExpired=original_subprocess.TimeoutExpired))
    with pytest.raises(error):
        launcher.query_python_children('powershell.exe', 101, deadline=175, log=io.BytesIO())

"""Decline only: exercise the sealed helper with two new external folders."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

import carr_library
from carr_library.audio import capture_process


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'retrieval_launcher_probe', ROOT / 'scripts/windows_installer_launchers_smoke.py')
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    # Synthetic installed origin only; the CMD, helper and pinned closure are real.
    folder = tmp_path / 'Перевірка пошуку'
    manifest = {}
    for name in smoke.RETRIEVAL_FILES:
        if name.startswith('tools/p8-setup/'):
            source = ROOT / name.removeprefix('tools/p8-setup/')
        else:
            source = ROOT / ('docs' if name.endswith('.txt') else 'packaging') / name
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = source.read_bytes()
        target.write_bytes(raw)
        manifest[name] = sha256(raw).hexdigest()
    assert len(manifest) == 16
    (folder / 'bundle-manifest.json').write_text(json.dumps({'files': manifest}), encoding='utf-8')
    runtime = folder / 'runtime'
    runtime.mkdir()
    venv = folder / '.venv'
    exe = venv / 'Scripts/python.exe'
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b'Synthetic interpreter path only')
    (venv / '.installation-complete').write_bytes(b'Synthetic marker\n')
    installed = venv / 'Lib/site-packages/carr_library/__init__.py'
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b'# Synthetic installed module origin\n')
    monkeypatch.setattr(carr_library, '__file__', str(installed))
    monkeypatch.setattr(smoke, 'sys', SimpleNamespace(
        prefix=str(venv), executable=str(exe), base_prefix=str(runtime), platform='win32'))
    return folder


def test_owned_decline_runs_actual_sealed_helper_with_both_utf8_selections(bundle, monkeypatch):
    cmd = Path(os.environ.get('SystemRoot', '/')) / 'System32/cmd.exe'
    if os.name == 'nt':
        # Only a disposable real interpreter; not an installed product qualification.
        (bundle / '.venv/Scripts/python.exe').unlink()
        subprocess.run([str(Path(sys.executable).resolve(strict=True)), '-I', '-B',
                        '-m', 'venv', '--without-pip', str(bundle / '.venv')],
                       check=True, capture_output=True, timeout=30)
    original = capture_process.start_owned_process
    stopped = capture_process.stop_owned_process
    children, finished = [], []

    def launch(command, **options):
        assert command == [str(cmd), '/d', '/c', '.\\SetupRetrievalResource.cmd']
        assert options['cwd'] == bundle
        stream = options['stdin_file']
        assert stream.readable() and not stream.writable()
        incoming = Path(stream.name).read_text(encoding='utf-8').splitlines()
        assert incoming[2:] == ['NO', '']
        for choice in map(Path, incoming[:2]):
            assert choice.is_absolute() and not choice.is_relative_to(bundle)
            assert ' ' in choice.name and not choice.name.isascii() and not choice.exists()
        if os.name != 'nt':
            # POSIX has no CMD. Keep real owned stdin/cleanup and the isolated helper.
            command = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8',
                       str(bundle / 'tools/p8-setup/packaging/prepare_p8_windows.py'), 'interactive']
        child = original(command, **options)
        children.append(child)
        return child

    def stop(child):
        result = stopped(child)
        finished.append(result)
        return result

    monkeypatch.setattr(capture_process, 'start_owned_process', launch)
    monkeypatch.setattr(capture_process, 'stop_owned_process', stop)
    checks = smoke._retrieval_resource_decline(cmd, bundle)
    assert len(checks) == 1 and 'SetupRetrievalResource.cmd' in checks[0]
    assert len(children) == 1 and children[0].poll() == 0 and finished == [True]


@pytest.mark.parametrize('failure', ['resources', 'evidence', 'marker', 'other-file', 'extra-directory',
                                     'resource-suffix', 'evidence-suffix',
                                     'missed-choice', 'no-consent', 'no-cancel', 'continued', 'exit'])
def test_gate_rejects_mutation_or_incomplete_decline(bundle, monkeypatch, failure):
    def run(cmd, folder, name, answers, environment, root):
        resources, evidence, answer, pause = answers.splitlines()
        assert answer == 'NO' and not pause
        if failure in ('resources', 'evidence'):
            Path(resources if failure == 'resources' else evidence).mkdir()
        if failure == 'marker':
            (folder / '.venv/.installation-complete').write_bytes(b'changed')
        if failure == 'other-file':
            (folder / '.venv/Scripts/python.exe').write_bytes(b'changed')
        if failure == 'extra-directory':
            (folder / 'unintended').mkdir()
        transcript = ['New external resource folder;', 'New external evidence and license folder;',
                      'Resources: ' + resources, 'Evidence and licenses: ' + evidence,
                      'Accept Apache-2.0 and prepare? Enter YES:', 'Скасовано / Cancelled.']
        if failure == 'missed-choice':
            transcript[3] = 'Evidence and licenses: ' + resources
        if failure in ('resource-suffix', 'evidence-suffix'):
            transcript[2 if failure == 'resource-suffix' else 3] += '-other'
        if failure == 'no-consent':
            del transcript[4]
        if failure == 'no-cancel':
            transcript.pop()
        if failure == 'continued':
            transcript.append('{"execution_status": "COMPLETE"}')
        return int(failure == 'exit'), '\r\n'.join(transcript)

    monkeypatch.setattr(smoke, '_run_model_decline', run)
    with pytest.raises(AssertionError, match='Retrieval'):
        smoke._retrieval_resource_decline(Path('cmd.exe'), bundle)


@pytest.mark.parametrize('case', ['foreign-wheel', 'changed-closure'])
def test_gate_refuses_foreign_origin_or_tampered_source_before_launch(bundle, monkeypatch, case):
    if case == 'foreign-wheel':
        monkeypatch.setattr(carr_library, '__file__', __file__)
    else:
        (bundle / 'tools/p8-setup/src/carr_library/installation_lease.py').write_bytes(b'changed')
    monkeypatch.setattr(smoke, '_run_model_decline', lambda *args: pytest.fail('Unexpected launch'))
    with pytest.raises(AssertionError, match='installed bundled interpreter|sealed installation'):
        smoke._retrieval_resource_decline(Path('cmd.exe'), bundle)


@pytest.mark.parametrize('research', [False, True])
@pytest.mark.parametrize('enabled', [False, True])
def test_retrieval_decline_cli_is_opt_in_and_distinct_from_inference(bundle, monkeypatch, capsys, enabled, research):
    options = {}
    def exercise(path, **flags):
        assert path == bundle
        options.update(flags)
        return ['synthetic gate']
    monkeypatch.setattr(smoke, 'exercise', exercise)
    args = ['--bundle', str(bundle), '--local-model-helpers']
    if research:
        args.append('--local-research-helpers')
    if enabled:
        args.append('--retrieval-resource-helper')
    assert smoke.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert options['local_research_helpers'] is research
    assert report['local_research_helpers'] == ('DECLINE_CHECKED' if research else 'NOT_RUN')
    assert options['retrieval_resource_helper'] is enabled
    assert options['local_model_helpers'] and not options['cpu_voice_helper']
    assert report['retrieval_resource_helper'] == ('DECLINE_CHECKED' if enabled else 'NOT_RUN')
    assert report['model_inference'] == report['nvda'] == 'NOT_RUN'

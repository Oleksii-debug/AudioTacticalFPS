"""Research consent smoke boundaries; installed native execution is a separate gate."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import carr_library


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROBE = load('research_launcher_smoke', ROOT / 'scripts/windows_installer_launchers_smoke.py')
SETUP = load('research_launcher_controller', ROOT / 'packaging/setup_local_research_model.py')


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    root = tmp_path / 'Installed research program'
    files = {}
    for relative in PROBE.RESEARCH_MODEL_FILES:
        target = root / relative
        name = target.name
        source = ROOT / 'packaging' / name
        if not source.is_file():
            source = ROOT / 'packaging/research-model-setup' / name
        raw = source.read_bytes()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        files[relative] = sha256(raw).hexdigest()
    (root / 'bundle-manifest.json').write_text(json.dumps(dict(files=files)), encoding='utf-8')
    installed = root / '.venv'
    (installed / 'Scripts').mkdir(parents=True)
    (installed / 'Scripts/python.exe').write_bytes(b'Synthetic interpreter; never executed.')
    (installed / '.installation-complete').write_bytes(b'Synthetic completion marker.\n')
    monkeypatch.setattr(PROBE.sys, 'prefix', str(installed))
    monkeypatch.setattr(PROBE.sys, 'base_prefix', str(root / 'runtime'))
    monkeypatch.setattr(PROBE.sys, 'executable', str(installed / 'Scripts/python.exe'))
    monkeypatch.setattr(carr_library, '__file__', str(installed / 'Lib/site-packages/carr_library/__init__.py'))
    return root


def test_decline_inputs_reach_both_real_controller_prompts_without_actions(bundle, monkeypatch):
    helpers = bundle / 'tools/research-model-setup'
    monkeypatch.setattr(SETUP, 'HERE', helpers)
    monkeypatch.setattr(SETUP, 'SUPPORT', helpers)
    calls = []

    def run_controller(cmd, actual_bundle, name, answers, environment, temporary):
        assert actual_bundle == bundle
        lines = iter(answers.splitlines())
        consumed = []

        def answer(prompt):
            print(prompt, end='')
            value = next(lines)
            consumed.append(value)
            return value

        output = io.StringIO()
        flag = '--interactive' if name == 'SetupLocalResearchModel.cmd' else '--start-interactive'
        with patch.dict(os.environ, environment, clear=True), patch('builtins.input', answer), \
                patch.object(SETUP, 'prepare', side_effect=AssertionError('Decline prepared a model')), \
                patch.object(SETUP, 'run', side_effect=AssertionError('Decline started a model')), \
                redirect_stdout(output), redirect_stderr(output):
            # This source contract deliberately excludes the installed-lease/native CMD gate.
            code = SETUP.main.__wrapped__([flag])
        assert consumed == answers.splitlines()[:2]
        assert consumed[1] == 'NO'
        calls.append(name)
        return code, output.getvalue()

    monkeypatch.setattr(PROBE, '_run_model_decline', run_controller)
    checks = PROBE._research_declines(Path('native-cmd-required-by-installed-gate'), bundle)
    assert calls == ['SetupLocalResearchModel.cmd', 'StartLocalResearchModel.cmd']
    assert len(checks) == 2


@pytest.mark.parametrize('fault,message', [
    ('exit', 'did not complete its installed consent decline'),
    ('prompt', 'did not complete its installed consent decline'),
    ('post-consent', 'continued past the declined research-model consent'),
    ('fixture', 'changed its private decline fixture'),
    ('helper', 'differs from the sealed installation'),
    ('marker', 'changed the sealed installation after decline'),
])
def test_decline_gate_rejects_failed_prompt_action_or_changed_files(bundle, monkeypatch, fault, message):
    def changed(cmd, actual_bundle, name, answers, environment, temporary):
        prompt = 'Accept licenses and download? Enter YES:'
        if fault == 'exit':
            return 1, prompt
        if fault == 'prompt':
            return 0, 'Unrelated help screen.'
        if fault == 'post-consent':
            return 0, prompt + '\nVerifying files and starting'
        if fault == 'fixture':
            (Path(temporary) / 'keep.bin').write_bytes(b'changed')
        elif fault == 'helper':
            (bundle / 'StartLocalResearchModel.cmd').write_bytes(b'changed')
        elif fault == 'marker':
            (bundle / '.venv/.installation-complete').write_bytes(b'changed')
        return 0, prompt

    monkeypatch.setattr(PROBE, '_run_model_decline', changed)
    with pytest.raises(AssertionError, match=message):
        PROBE._research_declines(Path('native-cmd-required-by-installed-gate'), bundle)


def test_research_gate_refuses_a_source_interpreter_before_launch(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('A source interpreter reached an installed launcher.')

    monkeypatch.setattr(PROBE, '_run_model_decline', unexpected)
    with pytest.raises(AssertionError, match='installed bundled interpreter and wheel'):
        PROBE._research_declines(Path('unused'), tmp_path)


@pytest.mark.parametrize('opt_in', [False, True])
def test_cli_keeps_original_fourteen_checks_and_separate_research_status(
        bundle, tmp_path, monkeypatch, capsys, opt_in):
    cmd = tmp_path / 'Synthetic Windows/System32/cmd.exe'
    cmd.parent.mkdir(parents=True)
    cmd.write_bytes(b'Synthetic native boundary; never executed.')
    monkeypatch.setenv('SystemRoot', str(cmd.parent.parent))
    for name in PROBE.LAUNCHERS:
        (bundle / name).write_bytes(b'Synthetic native boundary; never executed.')
    calls, declines = [], []

    def run_launcher(command, folder, name, *arguments, **options):
        assert command == cmd
        calls.append((folder == bundle, name, arguments))
        if folder != bundle:
            return SimpleNamespace(returncode=1, stdout=PROBE.INCOMPLETE, stderr='')
        if arguments and arguments[-1] == '--help':
            output = dict(PROBE.COMMAND_HELP)[arguments[:-1]]
        else:
            assert (name, arguments) in [('ResearchLibrary.cmd', ('--self-test',)),
                                        ('CheckInstallation.cmd', ())]
            output = json.dumps(dict(status='PASS', checks=1, windows_execution='PASS'))
        return SimpleNamespace(returncode=0, stdout=output, stderr='')

    def research_declines(command, folder):
        assert command == cmd and folder == bundle
        declines.append(True)
        return ['Setup research consent declined', 'Start research consent declined']

    monkeypatch.setattr(PROBE, '_run_launcher', run_launcher)
    monkeypatch.setattr(PROBE, '_research_declines', research_declines)
    monkeypatch.setattr(PROBE.sys, 'platform', 'win32')
    arguments = ['--bundle', str(bundle)] + (['--local-research-helpers'] if opt_in else [])
    assert PROBE.main(arguments) == 0
    assert len(calls) == 14 and sum(complete for complete, _, _ in calls) == 12
    assert declines == ([True] if opt_in else [])
    report = json.loads(capsys.readouterr().out)
    assert report['checks'] == (16 if opt_in else 14)
    assert report['local_research_helpers'] == ('DECLINE_CHECKED' if opt_in else 'NOT_RUN')
    assert report['model_inference'] == report['nvda'] == 'NOT_RUN'

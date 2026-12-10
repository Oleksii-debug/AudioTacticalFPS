"""Real owned CMD stdin qualification; no installation, model or download."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

import pytest

from carr_library.audio import capture_process as process, windows_job


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'installer_launcher_streams_probe', ROOT / 'scripts/windows_installer_launchers_smoke.py')
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


def test_original_owned_input_guard_still_refuses_writable_file():
    with TemporaryFile() as incoming, TemporaryFile() as output:
        incoming.write(b'NO\n')
        incoming.seek(0)
        with pytest.raises(ValueError, match='input stream must be read-only'):
            process.start_owned_process(
                [str(Path(sys.executable).resolve(strict=True)), '-I', '-B', '-c',
                 'raise SystemExit("A writable stdin must never launch this child.")'],
                stdin_file=incoming, stdout=output, stderr=output)
        assert not incoming.closed and not output.closed


@pytest.mark.skipif(os.name != 'nt', reason='Actual native CMD and JobProcess require Windows')
@pytest.mark.parametrize('line_end', ['\n', '\r\n'], ids=['LF', 'CRLF'])
@pytest.mark.parametrize('name,flag,exit_code,helper_path', [
    ('SetupLocalModel.cmd', '--interactive', 0, 'qwen-setup/setup_local_model.py'),
    ('StartLocalModel.cmd', '--start-interactive', 7, 'qwen-setup/setup_local_model.py'),
    ('SetupLocalResearchModel.cmd', '--interactive', 0, 'research-model-setup/setup_local_research_model.py'),
    ('StartLocalResearchModel.cmd', '--start-interactive', 7, 'research-model-setup/setup_local_research_model.py'),
], ids=['original-setup-cmd', 'original-start-cmd', 'research-setup-cmd', 'research-start-cmd'])
def test_launcher_helper_uses_readonly_input_through_real_owned_cleanup(
        tmp_path, monkeypatch, name, flag, exit_code, helper_path, line_end):
    cmd = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
    assert cmd.is_file()
    folder = tmp_path / 'Native launcher input Україна'
    folder.mkdir()
    environment = folder / '.venv'
    # This is a disposable real interpreter, not an installed product or model.
    # Keep the shipped CMD bytes and its original -I -B -X utf8 invocation.
    subprocess.run([str(Path(sys.executable).resolve(strict=True)), '-I', '-B',
                    '-m', 'venv', '--without-pip', str(environment)],
                   check=True, capture_output=True, timeout=30)
    (environment / '.installation-complete').write_bytes(b'Synthetic test marker only.\n')
    script = folder / name
    script.write_bytes((ROOT / 'packaging' / name).read_bytes())
    helper = folder / 'tools' / helper_path
    helper.parent.mkdir(parents=True)
    helper.write_text(
        'import json, sys\n'
        'assert sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode\n'
        f'assert sys.argv[1:] == [{flag!r}]\n'
        'first = input()\n'
        'second = input()\n'
        'print(json.dumps({"first": first, "second": second, '
        '"arguments": sys.argv[1:], "isolated": sys.flags.isolated, '
        '"dont_write_bytecode": sys.dont_write_bytecode, "utf8_mode": sys.flags.utf8_mode}), flush=True)\n'
        f'raise SystemExit({exit_code})\n', encoding='utf-8')
    answers = line_end.join(('Selected model', 'NO', '', ''))
    original_tree = {p.relative_to(tmp_path).as_posix():
                     None if p.is_dir() else p.read_bytes()
                     for p in tmp_path.rglob('*')}
    actual_start = process.start_owned_process
    actual_stop = process.stop_owned_process
    streams, children, stopped = [], [], []

    def observe_start(command, **options):
        assert command == [str(cmd), '/d', '/c', '.\\' + name]
        assert options['cwd'] == folder
        incoming = options['stdin_file']
        assert incoming.readable() and not incoming.writable()
        assert not options.get('stdin_pipe', False)
        # Observe through a separate reader; never move the inherited file offset.
        assert Path(incoming.name).read_bytes() == answers.encode('utf-8')
        streams.extend((incoming, options['stdout'], options['stderr']))
        child = actual_start(command, **options)
        children.append(child)
        return child

    def observe_stop(child):
        assert streams and all(not stream.closed for stream in streams)
        result = actual_stop(child)
        stopped.append(result)
        assert result is True and child._carr_family_quiescent is True
        assert all(not stream.closed for stream in streams)
        return result

    monkeypatch.setattr(process, 'start_owned_process', observe_start)
    monkeypatch.setattr(process, 'stop_owned_process', observe_stop)
    try:
        code, output = PROBE._run_model_decline(
            cmd, folder, name, answers, dict(os.environ), tmp_path)
        assert code == exit_code
        records = [json.loads(line) for line in output.splitlines() if line.startswith('{')]
        assert records == [{'first': 'Selected model', 'second': 'NO',
                            'arguments': [flag], 'isolated': 1,
                            'dont_write_bytecode': True, 'utf8_mode': 1}]
        assert len(children) == 1 and type(children[0]) is windows_job.JobProcess
        assert children[0].pid > 0 and children[0].poll() == exit_code
        assert children[0]._carr_family_quiescent is True and stopped == [True]
        assert streams and all(stream.closed for stream in streams)
        assert {p.relative_to(tmp_path).as_posix():
                None if p.is_dir() else p.read_bytes()
                for p in tmp_path.rglob('*')} == original_tree
    finally:
        for child in children:
            actual_stop(child)

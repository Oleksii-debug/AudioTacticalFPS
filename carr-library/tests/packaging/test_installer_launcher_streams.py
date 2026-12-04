"""Real owned CMD stdin qualification; no installation, model or download."""
import importlib.util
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
@pytest.mark.parametrize('exit_code', [0, 7], ids=['ordinary-exit', 'nonzero-exit'])
def test_launcher_helper_uses_readonly_input_through_real_owned_cleanup(
        tmp_path, monkeypatch, exit_code):
    cmd = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
    assert cmd.is_file()
    folder = tmp_path / 'Native launcher input Україна'
    folder.mkdir()
    script = folder / 'fixture.cmd'
    script.write_bytes((
        '@echo off\r\n'
        'setlocal\r\n'
        'set /p first=\r\n'
        'set /p second=\r\n'
        'echo FIRST:%first%\r\n'
        'echo SECOND:%second%\r\n'
        f'exit /b {exit_code}\r\n'
    ).encode('ascii'))
    original_tree = {p.relative_to(tmp_path).as_posix():
                     None if p.is_dir() else p.read_bytes()
                     for p in tmp_path.rglob('*')}
    actual_start = process.start_owned_process
    actual_stop = process.stop_owned_process
    streams, children, stopped = [], [], []

    def observe_start(command, **options):
        assert command == [str(cmd), '/d', '/c', r'.\fixture.cmd']
        assert options['cwd'] == folder
        incoming = options['stdin_file']
        assert incoming.readable() and not incoming.writable()
        assert not options.get('stdin_pipe', False)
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
            cmd, folder, 'fixture.cmd', 'Selected model\nNO\n\n',
            dict(os.environ), tmp_path)
        assert code == exit_code
        assert output.replace('\r\n', '\n') == 'FIRST:Selected model\nSECOND:NO\n'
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

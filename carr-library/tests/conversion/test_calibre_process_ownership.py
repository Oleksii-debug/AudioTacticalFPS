"""Real child processes prove the adapter inherits the existing native family.

The executables here are Python fixtures. This does not qualify any Calibre
installation or document format; that is the separate acceptance script.
"""
import ctypes
import errno
import os
from pathlib import Path
import sys

import pytest

from carr_library.audio.capture_process import run_process, wait_for_cleanup
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending


def _alive(pid):
    if os.name == 'nt':
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            error = ctypes.get_last_error()
            if error == 87:  # No such process.
                return False
            raise ctypes.WinError(error)
        try:
            result = kernel.WaitForSingleObject(handle, 0)
            if result not in (0, 258):
                raise ctypes.WinError(ctypes.get_last_error())
            return result == 258
        finally:
            assert kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    status = Path('/proc') / str(pid) / 'stat'
    if status.is_file():
        try:
            text = status.read_text()
        except (FileNotFoundError, ProcessLookupError):
            # procfs may report ESRCH after open when the process just exited.
            return False
        return text.rsplit(')', 1)[1].split()[0] not in ('Z', 'X')
    # The process may have exited between the first signal probe and stat.
    # An unavailable procfs alone is not evidence that a live PID disappeared.
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize('mode', ['completed-leader', 'diagnostic-cap', 'adapter-timeout'])
def test_inner_converter_keeps_descendant_in_existing_outer_owner(tmp_path, mode):
    import carr_library
    package_root = str(Path(carr_library.__file__).resolve().parent.parent)
    ready = tmp_path / 'descendant.pid'
    child = (
        "import pathlib,subprocess,sys,time\n"
        "p=subprocess.Popen([sys.executable,'-I','-B','-c','import time; time.sleep(12)'])\n"
        "pathlib.Path(sys.argv[1]).write_text(str(p.pid))\n"
        "mode=sys.argv[2]\n"
        "if mode=='diagnostic-cap':\n"
        " sys.stdout.buffer.write(b'x'*300000);sys.stdout.buffer.flush();time.sleep(8)\n"
        "elif mode=='adapter-timeout': time.sleep(8)\n"
    )
    outer = (
        "import pathlib,sys,time\n"
        "sys.path.insert(0,sys.argv[1])\n"
        "from carr_library.conversion.calibre import _run,_environment\n"
        "stage=pathlib.Path(sys.argv[2]);mode=sys.argv[3]\n"
        "real=time.monotonic;deadline=real()+5\n"
        "if mode=='adapter-timeout':\n"
        " time.monotonic=lambda: deadline if (stage/'descendant.pid').is_file() else real()\n"
        "try:\n"
        " _run([sys.executable,'-I','-B','-c',sys.argv[4],str(stage/'descendant.pid'),mode],"
        "stage,deadline,"
        "environment=_environment(stage,stage))\n"
        "except (ValueError,TimeoutError):\n"
        " assert mode!='completed-leader'\n"
        "else: assert mode=='completed-leader'\n"
        "assert (stage/'descendant.pid').is_file()\n"
        "print('adapter settled')\n"
    )
    args = [str(Path(sys.executable).resolve()), '-I', '-B', '-c', outer,
            package_root, str(tmp_path), mode, child]
    try:
        result = run_process(args, owned_tree=True, cwd=tmp_path, watch=(tmp_path,),
            budget=AudioBudget(timeout=15, max_log_bytes=1024 * 1024,
                               max_output_bytes=2 * 1024 * 1024))
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise
    assert 'adapter settled' in result.stdout.decode('utf-8')
    pid = int(ready.read_text())
    assert not _alive(pid), 'An inner Calibre-style child escaped the existing native family.'


@pytest.mark.parametrize('error_type, code, absent', [
    (FileNotFoundError, errno.ENOENT, True),
    (ProcessLookupError, errno.ESRCH, True),
    (PermissionError, errno.EACCES, False),
    (OSError, errno.EIO, False),
], ids=['gone-before-open', 'gone-during-read', 'permission-denied', 'io-failure'])
def test_process_observation_race_does_not_hide_other_read_errors(
        tmp_path, monkeypatch, error_type, code, absent):
    from types import SimpleNamespace

    pid = 12345
    status = tmp_path / str(pid) / 'stat'
    status.parent.mkdir()
    status.write_text(f'{pid} (observed process) S 0\n', encoding='utf-8')
    signals = []

    def observe(process, signal):
        assert (process, signal) == (pid, 0)
        signals.append((process, signal))

    # Exercise the POSIX observation branch on both CI platforms without
    # changing the process-wide os.name or sending a signal to an unrelated PID.
    monkeypatch.setitem(_alive.__globals__, 'os',
                        SimpleNamespace(name='posix', kill=observe))
    monkeypatch.setitem(_alive.__globals__, 'Path',
                        lambda name: tmp_path if name == '/proc' else pytest.fail(name))
    real_read = type(status).read_text
    failure = error_type(code, 'injected procfs observation boundary')

    def read_after_exit(path, *args, **kwargs):
        if path != status:
            return real_read(path, *args, **kwargs)
        assert signals == [(pid, 0)] and path.is_file()
        if absent:
            path.unlink()
        raise failure

    monkeypatch.setattr(type(status), 'read_text', read_after_exit)
    if absent:
        assert _alive(pid) is False
        assert not status.exists()
    else:
        with pytest.raises(error_type) as observed:
            _alive(pid)
        assert observed.value is failure
        assert status.is_file()
    assert signals == [(pid, 0)]


@pytest.mark.parametrize('proc_present, error_type, code, expected', [
    (True, ProcessLookupError, errno.ESRCH, False),
    (True, None, None, True),
    (False, None, None, True),
    (True, PermissionError, errno.EACCES, None),
], ids=['exit-before-stat', 'live-pid-without-stat', 'no-procfs-live-pid', 'denied-recheck'])
def test_missing_proc_stat_rechecks_the_same_pid_without_assuming_exit(
        tmp_path, monkeypatch, proc_present, error_type, code, expected):
    from types import SimpleNamespace

    pid = 12345
    proc = tmp_path / 'proc'
    status = proc / str(pid) / 'stat'
    if proc_present:
        status.parent.mkdir(parents=True)
        status.write_text(f'{pid} (observed process) S 0\n', encoding='utf-8')
    calls = []
    failure = error_type(code, 'injected second signal observation') if error_type else None

    def observe(process, signal):
        assert (process, signal) == (pid, 0)
        calls.append((process, signal))
        if len(calls) == 1 and proc_present:
            # The first signal observation succeeds, then the proc entry
            # disappears before the helper can inspect its state.
            status.unlink()
        elif len(calls) == 2 and failure is not None:
            raise failure

    monkeypatch.setitem(_alive.__globals__, 'os',
                        SimpleNamespace(name='posix', kill=observe))
    monkeypatch.setitem(_alive.__globals__, 'Path',
                        lambda name: proc if name == '/proc' else pytest.fail(name))
    if error_type is PermissionError:
        with pytest.raises(PermissionError) as observed:
            _alive(pid)
        assert observed.value is failure
    else:
        assert _alive(pid) is expected
    assert calls == [(pid, 0), (pid, 0)]


# These controls exercise actual native file sharing and existing process
# ownership. Synthetic bytes are not evidence of a valid or qualified CHM.
_NATIVE_READER = r"""
import ctypes, hashlib, json, os, pathlib, sys
path = pathlib.Path(sys.argv[1])
if os.name == 'nt':
    from ctypes import wintypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                      ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
    handle = create(str(path), 0x80000000, 0, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        sys.stdout.buffer.write(json.dumps({'winerror': error}).encode('ascii'))
        raise SystemExit(3)
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    with os.fdopen(descriptor, 'rb') as stream:
        data = stream.read()
else:
    data = path.read_bytes()
sys.stdout.buffer.write(json.dumps({
    'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
    'native_exclusive_read': os.name == 'nt', 'pid': os.getpid(),
}).encode('ascii'))
"""


def _exclusive_reader(path, *, allow_failure=False):
    import json
    try:
        result = run_process(
            [str(Path(sys.executable).resolve()), '-I', '-B', '-c', _NATIVE_READER, str(path)],
            owned_tree=True, cwd=path.parent, watch=(path.parent,), allow_failure=allow_failure,
            budget=AudioBudget(timeout=15, max_log_bytes=64 * 1024,
                               max_output_bytes=2 * 1024 * 1024))
    except AudioCleanupPending as pending:
        wait_for_cleanup(pending)
        raise
    return result, json.loads(result.stdout)


def _private_input(tmp_path):
    from hashlib import sha256
    from carr_library.audio.jobs import file_identity, regular_file
    source = tmp_path / 'source.chm'
    raw = b'ITSF' + b'Synthetic native file-sharing control.\n' * 4
    source.write_bytes(raw)
    options = dict(expected_identity=file_identity(regular_file(source)),
                   expected_sha256=sha256(raw).hexdigest(), maximum_bytes=len(raw))
    return source, raw, options


def _native_access(path, access, *, denied):
    """Observe actual Windows access without changing the selected file."""
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                      ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
    handle = create(str(path), access, 7, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        assert denied is True and error == 32, error
    else:
        try:
            assert denied is False, 'A retained data-reader lease admitted write/delete access.'
        finally:
            assert close(handle)


def test_private_input_admits_actual_exclusive_native_read_and_rechecks_unchanged_bytes(tmp_path):
    from carr_library.audio.jobs import verified_reader
    from carr_library.conversion.calibre import private_input_lease
    source, raw, options = _private_input(tmp_path)
    if os.name == 'nt':
        with verified_reader(source, expected_identity=options['expected_identity']):
            failed, evidence = _exclusive_reader(source, allow_failure=True)
        assert failed.returncode == 3 and evidence == {'winerror': 32}
    with private_input_lease(source, **options):
        result, evidence = _exclusive_reader(source)
        assert result.returncode == 0 and evidence['bytes'] == len(raw)
        assert evidence['sha256'] == options['expected_sha256']
        assert evidence['native_exclusive_read'] is (os.name == 'nt')
        assert not _alive(evidence['pid'])
        if os.name == 'nt':
            # Metadata-only access is outside Windows read/write/delete sharing checks.
            _native_access(source, 0x40000000, denied=False)  # GENERIC_WRITE
            _native_access(source, 0x00010000, denied=False)  # DELETE
    assert source.read_bytes() == raw
    with source.open('r+b') as stream:
        assert stream.read() == raw  # No handle is retained after the guard closes.


@pytest.mark.parametrize('mutation', ['write-and-restore', 'same-bytes-replacement'])
def test_private_input_refuses_real_same_bytes_mutation_while_held(
        tmp_path, mutation):
    from carr_library.audio.jobs import file_identity, regular_file
    from carr_library.conversion.calibre import private_input_lease
    from carr_library.conversion.models import ConversionError
    source, raw, options = _private_input(tmp_path)
    original = source.stat()
    replacement = source.with_name('replacement.chm')
    replacement.write_bytes(raw)
    attempts = []
    native_denial = []

    def change():
        if mutation == 'write-and-restore':
            with source.open('r+b') as stream:
                stream.write(b'X' * len(raw))
                stream.flush()
                os.fsync(stream.fileno())
                stream.seek(0)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
        else:
            try:
                os.replace(replacement, source)
            except PermissionError as error:
                # Classic Windows replacement may reject an open target independently
                # of the read/write/delete sharing-access algorithm.
                assert os.name == 'nt' and error.errno == errno.EACCES
                assert getattr(error, 'winerror', None) == 5
                native_denial.append(error)
                raise
        attempts.append('changed')

    with pytest.raises((ConversionError, PermissionError)) as error:
        with private_input_lease(source, **options):
            change()
    if native_denial:
        assert mutation == 'same-bytes-replacement' and attempts == []
        assert error.value is native_denial[0]
        assert file_identity(regular_file(source)) == options['expected_identity']
        assert replacement.read_bytes() == raw
        with private_input_lease(source, **options):
            assert source.read_bytes() == raw
    else:
        assert attempts == ['changed']
        assert isinstance(error.value, ConversionError)
        assert 'private Calibre input changed' in str(error.value)
    assert source.read_bytes() == raw
    replacement.unlink(missing_ok=True)
    with source.open('r+b') as stream:
        assert stream.read() == raw


@pytest.mark.parametrize('fault', ['hash', 'size', 'identity', 'hardlink', 'directory'])
def test_private_input_rejects_unbound_or_aliased_actual_files_before_yield(tmp_path, fault):
    from carr_library.audio.jobs import file_identity, regular_file
    from carr_library.conversion.calibre import private_input_lease
    source, raw, options = _private_input(tmp_path)
    alias = tmp_path / 'alias.chm'
    if fault == 'hash':
        options['expected_sha256'] = 'f' * 64
    elif fault == 'size':
        options['maximum_bytes'] = len(raw) - 1
    elif fault == 'identity':
        alias.write_bytes(raw)
        os.replace(alias, source)
    elif fault == 'hardlink':
        os.link(source, alias)
        options['expected_identity'] = file_identity(regular_file(source))
    else:
        source.unlink()
        source.mkdir()
    yielded = []
    with pytest.raises((ValueError, RuntimeError)):
        with private_input_lease(source, **options):
            yielded.append(True)
    assert yielded == []
    if source.is_file():
        assert source.read_bytes() == raw
    if alias.exists():
        assert alias.read_bytes() == raw and source.stat().st_nlink == 2


@pytest.mark.parametrize('stop', ['true', 'original-exception'])
def test_private_input_preserves_final_cancellation_and_releases_real_handles(tmp_path, stop):
    from carr_library.conversion.calibre import private_input_lease
    source, raw, options = _private_input(tmp_path)
    completed = []
    original = InterruptedError('Original caller cancellation object')

    def cancelled():
        if completed:
            if stop == 'original-exception':
                raise original
            return True
        return False

    with pytest.raises(InterruptedError) as error:
        with private_input_lease(source, **options, cancelled=cancelled):
            completed.append(True)
    if stop == 'original-exception':
        assert error.value is original
    else:
        assert 'Selected book conversion cancelled' in str(error.value)
    assert completed == [True] and source.read_bytes() == raw
    with source.open('r+b') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def test_actual_service_holds_private_native_guard_until_existing_owner_returns(tmp_path, monkeypatch):
    from hashlib import sha256
    from carr_library.audio.jobs import file_identity, regular_file
    from carr_library.conversion import ConversionError, ConversionService, service
    from tests.conversion.test_calibre_selection import installed, header
    executable = installed(tmp_path)
    original = tmp_path / 'original.chm'
    raw = header('.chm')
    original.write_bytes(raw)
    output = tmp_path / 'reading'
    output.mkdir()
    observations = []
    mode = ['worker-failure']

    def actual_native_probe(message, **kwargs):
        private = Path(message['source'])
        assert private != original and message['sha256'] == sha256(raw).hexdigest()
        result, evidence = _exclusive_reader(private)
        assert result.returncode == 0 and evidence['sha256'] == message['sha256']
        assert not _alive(evidence['pid'])
        if os.name == 'nt':
            _native_access(private, 0x40000000, denied=False)
            _native_access(executable, 0x40000000, denied=True)
            _native_access(executable, 0x00010000, denied=True)
        observations.append((private, evidence['pid'], mode[0]))
        # This controlled worker tests sharing/ownership only, never document fidelity.
        if mode[0] == 'worker-failure':
            return {'state': 'failed', 'message': 'Synthetic native sharing control finished.'}
        before = regular_file(private)
        with private.open('r+b') as stream:
            stream.write(b'X' * len(raw))
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.utime(private, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert private.read_bytes() == raw and private.stat().st_mtime_ns == before.st_mtime_ns
        return {'state': 'complete'}  # The private guard must refuse before result/provenance handling.

    monkeypatch.setattr(service, '_invoke', actual_native_probe)
    for selected, message in (
            ('worker-failure', 'Synthetic native sharing control finished'),
            ('private-write-restore', 'private Calibre input changed')):
        mode[0] = selected
        with pytest.raises(ConversionError, match=message):
            ConversionService(output, input_roots=(original,), calibre=executable).extract(original, 'copy.txt')
        assert original.read_bytes() == raw and list(output.iterdir()) == []
        with executable.open('r+b') as stream:
            assert stream.read()
    assert len(observations) == 2
    assert [row[2] for row in observations] == ['worker-failure', 'private-write-restore']
    assert all(not private.exists() and not _alive(pid) for private, pid, _ in observations)


@pytest.mark.parametrize('boundary', [
    'live-directory', 'live-output', 'live-permission', 'strict-after-exit',
])
def test_calibre_live_observation_and_strict_leader_exit_use_actual_files_and_child(
        tmp_path, monkeypatch, boundary):
    import subprocess
    import time
    from types import SimpleNamespace
    from carr_library.audio import jobs
    from carr_library.conversion import calibre, office

    stage = tmp_path / 'owned-live-stage'
    stage.mkdir()
    source, output = stage / 'source', stage / 'calibre-reading.txt'
    source.write_bytes(b'Unchanged retained source.')
    output.write_bytes(b'Controlled derivative.')
    transient, final_transient = stage / 'transient', stage / 'final-transient'
    transient.mkdir()
    release = stage / 'release'
    original_root = stage.stat().st_dev, stage.stat().st_ino
    children, streams, phases, released, changes, actual_errors = [], [], [], [], [], []
    permission = PermissionError(errno.EACCES, 'Original live metadata refusal')
    real_popen, real_usage = subprocess.Popen, office._stage_usage
    real_checked, real_regular = office.checked_directory, office.regular_file
    real_descriptor = jobs._windows_descriptor
    code = (
        'from pathlib import Path; import sys,time\n'
        'release=Path(sys.argv[1]); deadline=time.monotonic()+15\n'
        'while not release.exists():\n'
        ' if time.monotonic()>=deadline: raise RuntimeError("Parent did not finish live observation")\n'
        ' time.sleep(.005)\n'
        "sys.stdout.buffer.write(b'released\\n')\n"
    )

    def spawn(*args, **options):
        child = real_popen(*args, **options)
        children.append(child)
        streams.extend(options[name] for name in ('stdout', 'stderr'))
        assert options['stdin'] == subprocess.DEVNULL
        return child

    def checked(path, **options):
        selected = Path(path).absolute()
        if children and children[0].poll() is None and selected == transient:
            if boundary == 'live-permission':
                raise permission
            if boundary == 'live-directory' and not changes:
                transient.rmdir()
                changes.append('directory')
        if (boundary == 'strict-after-exit' and released
                and selected == final_transient and not changes):
            final_transient.rmdir()
            changes.append('final-directory')
        try:
            return real_checked(path, **options)
        except ValueError as error:
            if selected in (transient, final_transient):
                actual_errors.append(error)
            raise

    def remove_output(path):
        text = str(path)
        if text.startswith('\\\\?\\'):
            text = text[4:]
        if (boundary == 'live-output' and children and children[0].poll() is None
                and Path(text).absolute() == output and not changes):
            output.unlink()
            changes.append('output')

    def regular(path):
        remove_output(path)
        return real_regular(path)

    def descriptor(path, access, **options):
        remove_output(path)
        return real_descriptor(path, access, **options)

    def usage(root, maximum, deadline, *, live=False):
        phases.append(dict(live=live, started=bool(children),
                           exited=bool(children) and children[0].poll() is not None))
        result = real_usage(root, maximum, deadline, live=live)
        if children and not released:
            release.write_bytes(b'Parent completed the real live observation.')
            assert children[0].wait(timeout=10) == 0
            released.append(True)
            if boundary == 'strict-after-exit':
                final_transient.mkdir()
        return result

    # Preserve the real global Popen class and any cached Windows subclass bases.
    monkeypatch.setattr(calibre, 'subprocess', SimpleNamespace(**{
        **vars(subprocess), 'Popen': spawn}))
    monkeypatch.setattr(office, '_stage_usage', usage)
    monkeypatch.setattr(office, 'checked_directory', checked)
    monkeypatch.setattr(office, 'regular_file', regular)
    monkeypatch.setattr(calibre, 'regular_file', regular)
    monkeypatch.setattr(jobs, '_windows_descriptor', descriptor)
    try:
        args = [str(Path(sys.executable).resolve()), '-I', '-B', '-c', code, str(release)]
        options = dict(environment=calibre._environment(stage, Path(sys.executable).resolve().parent),
                       output=output, output_limit=1024, stage_limit=4096)
        if boundary == 'live-permission':
            with pytest.raises(PermissionError) as caught:
                calibre._run(args, stage, time.monotonic() + 20, **options)
            assert caught.value is permission and released == []
        elif boundary == 'strict-after-exit':
            with pytest.raises(ValueError) as caught:
                calibre._run(args, stage, time.monotonic() + 20, **options)
            assert caught.value is actual_errors[-1]
            assert caught.value.args == ('The project directory does not exist.',)
            assert changes == ['final-directory'] and released == [True]
            assert phases[-1] == dict(live=False, started=True, exited=True)
        else:
            raw, warnings = calibre._run(args, stage, time.monotonic() + 20, **options)
            assert raw == b'released\n' and warnings is False
            assert changes == [boundary.removeprefix('live-')] and released == [True]
            assert phases[-1] == dict(live=False, started=True, exited=True)
            if boundary == 'live-directory':
                assert actual_errors and not transient.exists()
            else:
                assert not output.exists()
        assert phases[0] == dict(live=False, started=False, exited=False)
        assert any(row['live'] and row['started'] for row in phases)
        assert len(children) == 1 and children[0].poll() is not None
        assert not _alive(children[0].pid)
        assert len(streams) == 2 and all(stream.closed for stream in streams)
        assert source.read_bytes() == b'Unchanged retained source.'
        assert (stage.stat().st_dev, stage.stat().st_ino) == original_root
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait()

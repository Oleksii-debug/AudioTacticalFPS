"""Prepare a NEW private Windows bundle through the existing native builders.

The transferred core stays unchanged. The default is a read-only plan; explicit
consent permits the two pinned setup downloads. The default prepares only;
explicit --install also runs the existing offline installer and adds a checked
Start-menu shortcut. The shipped CMD selects this complete installation route.
The optional decompressor runs in an owned child, so its Windows DLL is unloaded
before temporary setup files are removed. Runtime and transfer gates are reused.
"""
from __future__ import annotations

import argparse
import base64
import codecs
from contextlib import contextmanager
from datetime import datetime
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types
import urllib.parse
import urllib.request
from uuid import uuid4
from zipfile import ZipFile


HERE = Path(__file__).absolute().parent
TOOLKIT = 'tools/native-setup/'
SUPPORT = ('setup_local_native.py', 'prepare_native_runtime.py',
           'add_native_runtime.py', 'install_windows.py', 'setup-dependencies.json',
           'native-runtime/source-lock.json', 'native-runtime/pe-compatibility.json',
           'native-runtime/README.txt')
NATIVE_LOCK_SHA256 = '3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad'
ZSTANDARD_SHA256 = 'daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2'
ZSTANDARD_WHEEL = 'zstandard-0.25.0-cp311-cp311-win_amd64.whl'
ZSTANDARD_BYTES = 506183
MAX_METADATA = 8 * 1024 * 1024
MAX_WHEEL = 128 * 1024 * 1024
MAX_LOG = 4 * 1024 * 1024
SHORTCUT_LOG_TAIL = 16 * 1024
RESERVE_BYTES = 64 * 1024 * 1024
DOWNLOAD_SECONDS = 180
WORKER_SECONDS = 600
DOWNLOAD_HOSTS = frozenset(('conda.anaconda.org', 'files.pythonhosted.org'))


def _unique(items):
    value = {}
    for key, item in items:
        if key in value:
            raise ValueError('Duplicate setup metadata field.')
        value[key] = item
    return value


def _absolute(value):
    path = Path(value).absolute()
    if '..' in path.parts or path.drive.startswith('\\\\'):
        raise ValueError('Choose an ordinary local path without parent traversal.')
    return path


def _ordinary(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError('Setup paths must be ordinary files and directories.')
    return info


def _parents(path):
    for item in reversed((path, *path.parents)):
        _ordinary(item, directory=True)


def _read(path, limit, expected=None, *, owned_identity=None):
    """Capture bounded ordinary bytes before executing or parsing them."""
    path = _absolute(path)
    _parents(path.parent)
    before = _ordinary(path)
    if not 0 <= before.st_size <= limit:
        raise ValueError('A setup input exceeds its byte limit.')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if owned_identity is not None and (opened.st_dev, opened.st_ino) != owned_identity:
            raise ValueError('The owned setup log was replaced before reading.')
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                                  value.st_mtime_ns, value.st_ctime_ns, value.st_nlink)
        if identity(opened) != identity(before):
            raise ValueError('A setup input changed before reading.')
        raw = stream.read(before.st_size + 1)
        if (len(raw) != before.st_size or identity(os.fstat(stream.fileno())) != identity(before)
                or identity(_ordinary(path)) != identity(before)):
            raise ValueError('A setup input changed while reading.')
    if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('A setup input checksum differs: ' + path.name)
    return raw


def _json(raw):
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError('Setup metadata nesting exceeds its limit.') from None
    if type(value) is not dict:
        raise ValueError('Setup metadata must be an object.')
    return value


def _module(name, path, raw):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def _inputs(directory=HERE):
    native_raw = _read(directory / 'native-runtime/source-lock.json', MAX_METADATA,
                       NATIVE_LOCK_SHA256)
    native = _json(native_raw)['package']
    setup = _json(_read(directory / 'setup-dependencies.json', 65536))
    wheel = setup.get('wheel')
    if (setup.get('schema') != 1 or type(setup.get('schema')) is not int
            or setup.get('name') != 'zstandard' or setup.get('version') != '0.25.0'
            or setup.get('runtime_dependency') is not False or type(wheel) is not dict
            or wheel.get('name') != ZSTANDARD_WHEEL
            or wheel.get('sha256') != ZSTANDARD_SHA256
            or type(wheel.get('bytes')) is not int or wheel['bytes'] != ZSTANDARD_BYTES):
        raise ValueError('The temporary setup dependency differs from the reviewed wheel.')
    package = {'name': Path(urllib.parse.urlsplit(native['url']).path).name,
               'url': native['url'], 'bytes': native['size'], 'sha256': native['sha256']}
    for record in (package, wheel):
        _url(record['url'])
    return {'native': package, 'zstandard': dict(wheel)}


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment or parsed.query):
        raise ValueError('Only the reviewed HTTPS setup hosts are allowed.')
    return value


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        _url(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def _opener():
    # Do not inherit credentials, proxy authentication or an ambient URL opener.
    # create_default_context also honors SSLKEYLOGFILE; setup must not create
    # an ambient diagnostics file outside its owned workspace.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirect(),
                                      urllib.request.HTTPSHandler(context=context))


def _acquire(record, folder, existing=None):
    target = folder / record['name']
    if existing is not None:
        raw = _read(existing, record['bytes'], record['sha256'])
        if len(raw) != record['bytes']:
            raise ValueError('The selected setup archive has a different size.')
        with target.open('xb') as stream:
            stream.write(raw)
        return target
    started = time.monotonic()
    digest, count = hashlib.sha256(), 0
    request = urllib.request.Request(_url(record['url']),
                                     headers={'User-Agent': 'Resonance-Explicit-Local-Setup/1'})
    with _opener().open(request, timeout=15) as response, target.open('xb') as stream:
        _url(response.geturl())
        if response.status != 200:
            raise ValueError('The setup server did not return the exact archive.')
        while True:
            if time.monotonic() - started >= DOWNLOAD_SECONDS:
                raise TimeoutError('The setup download exceeded its time limit.')
            block = response.read1(min(65536, record['bytes'] - count + 1))
            if not block:
                break
            count += len(block)
            if count > record['bytes']:
                raise ValueError('The setup download exceeds its pinned size.')
            digest.update(block)
            stream.write(block)
    if count != record['bytes'] or digest.hexdigest() != record['sha256']:
        raise ValueError('The downloaded setup archive differs from its pinned size or checksum.')
    return target


def _verify_bundle(bundle):
    """Admit the bootstrap verifier itself, then use its complete sealed check."""
    bundle = _absolute(bundle)
    _parents(bundle)
    raw = _read(bundle / 'bundle-manifest.json', MAX_METADATA)
    manifest = _json(raw)
    files = manifest.get('files')
    if type(files) is not dict or not re.fullmatch('[0-9a-f]{64}', str(files.get('install_windows.py', ''))):
        raise ValueError('The sealed core has no trusted bootstrap verifier.')
    installer_raw = _read(bundle / 'install_windows.py', 1024 * 1024, files['install_windows.py'])
    verifier = _module('_resonance_setup_verifier', bundle / 'install_windows.py', installer_raw)
    verifier.verify(bundle, manifest_bytes=raw)
    manifest = verifier._manifest(bundle, raw)
    if manifest.get('bundled_python') is not True:
        raise ValueError('The transferred core must include its pinned Python runtime.')
    if (manifest.get('bundled_native_runtime', False) is not False
            or any(name.split('/', 1)[0].casefold() == 'native-runtime' for name in files)):
        raise ValueError('Choose a source bundle without a native runtime supplement.')
    required = {TOOLKIT + name for name in SUPPORT} | {'SetupLocalNative.cmd', 'LOCAL_NATIVE_SETUP.txt'}
    if not required.issubset(files):
        raise ValueError('The transferred core does not include the complete local setup toolkit.')
    if files[TOOLKIT + 'install_windows.py'] != files['install_windows.py']:
        raise ValueError('The local setup toolkit has a different bootstrap verifier.')
    apps = [name for name in files if name.startswith('wheelhouse/universal_research_library-')
            and name.endswith('-py3-none-any.whl')]
    if len(apps) != 1:
        raise ValueError('Exactly one sealed pure-Python application wheel is required.')
    return verifier, manifest, raw, apps[0]


def _require_windows(bundle):
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 11) or struct.calcsize('P') != 8:
        raise ValueError('Run SetupLocalNative.cmd with the bundled Windows x64 Python 3.11.')
    if not Path(sys.executable).samefile(bundle / 'runtime/python.exe'):
        raise ValueError('Use this core bundle\'s own runtime/python.exe for local setup.')


def _output(bundle, value):
    target = _absolute(value)
    if target.is_relative_to(bundle) or bundle.is_relative_to(target):
        raise ValueError('Choose a NEW output folder outside the transferred core.')
    if os.path.lexists(target):
        raise FileExistsError('The selected output already exists; choose a new folder.')
    ancestor = target.parent
    while not os.path.lexists(ancestor):
        ancestor = ancestor.parent
    _parents(ancestor)
    return target, ancestor


@contextmanager
def _application(wheel):
    # This is a standalone pre-install process. Never reuse an installed or
    # caller-loaded copy in place of the sealed application wheel.
    if any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules):
        raise ValueError('Local setup requires a fresh bootstrap process.')
    previous_path, previous_bytecode = list(sys.path), sys.dont_write_bytecode
    sys.path.insert(0, str(wheel))
    sys.dont_write_bytecode = True
    try:
        native = importlib.import_module('carr_library.native_runtime')
        if not str(native.__file__).startswith(str(wheel) + os.sep):
            raise ValueError('The application was not loaded from the sealed setup snapshot.')
        yield native
    finally:
        for name in tuple(sys.modules):
            if name == 'carr_library' or name.startswith('carr_library.'):
                del sys.modules[name]
        sys.path[:] = previous_path
        sys.dont_write_bytecode = previous_bytecode


def _host(native, bundle):
    if native.SOURCE_LOCK_SHA256 != NATIVE_LOCK_SHA256:
        raise ValueError('The application and local setup select different native runtime locks.')
    for name, checksum in native.HOST_DLLS.items():
        _read(bundle / 'runtime' / name, 4 * 1024 * 1024, checksum)


def _snapshot(bundle, verifier, manifest, app, work):
    helpers = work / 'helpers'
    helpers.mkdir()
    for relative in SUPPORT:
        target = helpers / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        name = TOOLKIT + relative
        raw = verifier._read_metadata(bundle, bundle / name, MAX_METADATA,
                                      expected=manifest['files'][name])
        target.write_bytes(raw)
    wheel = work / Path(app).name
    wheel.write_bytes(verifier._read_metadata(bundle, bundle / app, MAX_WHEEL,
                                             expected=manifest['files'][app]))
    return helpers, wheel


def _worker_process(bundle, helpers, config, work):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1',
                       PIP_CONFIG_FILE=os.devnull,
                       HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    command = [str(bundle / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
               str(helpers / 'setup_local_native.py'), '--worker', str(config)]
    with (work / 'setup-worker.txt').open('w+b') as output:
        child = start_owned_process(command, cwd=work, env=environment,
                                    stdout=output, stderr=output)
        deadline = time.monotonic() + WORKER_SECONDS
        try:
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError('Local native preparation exceeded its time limit.')
                if os.fstat(output.fileno()).st_size > MAX_LOG:
                    raise ValueError('Local setup diagnostics exceed their byte limit.')
                try:
                    child.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            stop_owned_process(child)
        output.seek(0)
        diagnostics = output.read(MAX_LOG + 1)
        if len(diagnostics) > MAX_LOG:
            raise ValueError('Local setup diagnostics exceed their byte limit.')
        if child.returncode:
            raise RuntimeError('Local setup worker failed: ' + diagnostics[-8192:].decode('utf-8', 'replace'))


def _verify_setup_install(wheel, target):
    """Pip must retain the exact code, native extension and license bytes."""
    with ZipFile(wheel) as archive:
        for member in archive.infolist():
            if member.is_dir() or member.filename.endswith('.dist-info/RECORD'):
                continue
            if member.filename.startswith('/') or '..' in Path(member.filename).parts:
                raise ValueError('Invalid setup wheel path.')
            expected = archive.read(member)
            if _read(target / member.filename, len(expected)) != expected:
                raise ValueError('The installed setup dependency differs from its exact wheel.')


def _worker(config_path):
    """Internal offline worker; the parent owns its process family and stage."""
    config = _json(_read(config_path, 65536))
    if set(config) != {'bundle', 'output', 'manifest_sha256', 'app', 'package', 'wheel'}:
        raise ValueError('Invalid local setup worker request.')
    bundle, output = _absolute(config['bundle']), _absolute(config['output'])
    verifier, manifest, raw, app = _verify_bundle(bundle)
    if hashlib.sha256(raw).hexdigest() != config['manifest_sha256']:
        raise ValueError('The transferred core changed after confirmation.')
    _require_windows(bundle)
    _output(bundle, output)
    for relative in SUPPORT:
        _read(HERE / relative, MAX_METADATA, manifest['files'][TOOLKIT + relative])
    application = _absolute(config['app'])
    _read(application, MAX_WHEEL, manifest['files'][app])
    inputs = _inputs(HERE)
    package, wheel = _absolute(config['package']), _absolute(config['wheel'])
    _read(package, inputs['native']['bytes'], inputs['native']['sha256'])
    _read(wheel, inputs['zstandard']['bytes'], inputs['zstandard']['sha256'])
    with _application(application) as native:
        _host(native, bundle)
        dependency = HERE.parent / 'setup-python'
        if os.path.lexists(dependency):
            raise FileExistsError('The temporary setup dependency directory already exists.')
        environment = {key: value for key, value in os.environ.items()
                       if not key.upper().startswith(('PYTHON', 'PIP_'))}
        environment.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX='1',
                           PIP_DISABLE_PIP_VERSION_CHECK='1')
        # This child already belongs to the parent's native Job. Pip never
        # resolves or downloads dependencies and cannot change the user Python.
        subprocess.run([sys.executable, '-I', '-B', '-m', 'pip', '--isolated',
                        '--disable-pip-version-check', 'install', '--no-index', '--no-deps',
                        '--no-compile', '--no-cache-dir', '--target', str(dependency), str(wheel)],
                       cwd=HERE.parent, env=environment, stdin=subprocess.DEVNULL,
                       check=True, timeout=180)
        _verify_setup_install(wheel, dependency)
        sys.path.insert(0, str(dependency))
        os.environ['PYTHON_ZSTANDARD_IMPORT_POLICY'] = 'cext'
        preparer = _module('_resonance_native_prepare', HERE / 'prepare_native_runtime.py',
                           _read(HERE / 'prepare_native_runtime.py', MAX_METADATA,
                                 manifest['files'][TOOLKIT + 'prepare_native_runtime.py']))
        if not str(sys.modules['zstandard'].__file__).startswith(str(dependency) + os.sep):
            raise ValueError('The decompressor was not loaded from the verified setup dependency.')
        runtime = HERE.parent / 'native-prepared'
        preparer.prepare(package, runtime)
        attachment = _module('_resonance_native_attach', HERE / 'add_native_runtime.py',
                             _read(HERE / 'add_native_runtime.py', MAX_METADATA,
                                   manifest['files'][TOOLKIT + 'add_native_runtime.py']))
        attachment.attach_runtime(bundle, runtime, output)
    return 0


def prepare(bundle, output, inputs, *, package=None, wheel=None):
    bundle = _absolute(bundle)
    verifier, manifest, raw, app = _verify_bundle(bundle)
    _require_windows(bundle)
    output, ancestor = _output(bundle, output)
    if inputs != _inputs(bundle / TOOLKIT):
        raise ValueError('The local setup plan changed after confirmation.')
    needed = sum((bundle / name).stat().st_size for name in manifest['files']) + 4 * MAX_WHEEL + RESERVE_BYTES
    if shutil.disk_usage(ancestor).free < needed:
        raise OSError('Not enough free space for the new independent bundle and setup workspace.')
    output.parent.mkdir(parents=True, exist_ok=True)
    _parents(output.parent)
    work = Path(tempfile.mkdtemp(prefix='resonance-native-setup-', dir=output.parent))
    try:
        helpers, application = _snapshot(bundle, verifier, manifest, app, work)
        with _application(application) as native:
            _host(native, bundle)
            acquired_package = _acquire(inputs['native'], work, package)
            acquired_wheel = _acquire(inputs['zstandard'], work, wheel)
            config = {'bundle': str(bundle), 'output': str(output),
                      'manifest_sha256': hashlib.sha256(raw).hexdigest(),
                      'app': str(application), 'package': str(acquired_package),
                      'wheel': str(acquired_wheel)}
            config_path = work / 'worker.json'
            config_path.write_text(json.dumps(config), encoding='utf-8')
            _worker_process(bundle, helpers, config_path, work)
            verifier.verify(output)
            prepared = verifier._manifest(output)
            if (prepared.get('bundled_native_runtime') is not True
                    or any(prepared['files'].get(name) != checksum
                           for name, checksum in manifest['files'].items())):
                raise ValueError('The prepared bundle does not retain the exact transferred core.')
            native.verify_native_runtime(output / 'native-runtime')
            # Setup does not install .venv, execute the application or make a
            # new transfer archive. The original source is verified once more.
            verifier.verify(bundle, manifest_bytes=raw)
            return {'status': 'PREPARED_NOT_INSTALLED', 'bundle': str(output),
                    'install_command': str(output / 'Install.cmd'),
                    'source_manifest_sha256': hashlib.sha256(raw).hexdigest(),
                    'manifest_sha256': hashlib.sha256(_read(output / 'bundle-manifest.json', MAX_METADATA)).hexdigest()}
    finally:
        try:
            shutil.rmtree(work)
        except OSError:
            # A cleanup failure never erases a successfully published bundle
            # or hides the primary failure. All inputs are public setup files.
            print('Temporary setup files remain at: ' + str(work), file=sys.stderr)


def _wait_cleanup(owner):
    interrupted = None
    while not owner.quiescent_event.is_set():
        try:
            owner.close()
            owner.quiescent_event.wait(.25)
        except (KeyboardInterrupt, SystemExit) as error:
            interrupted = interrupted or error
    if interrupted is not None:
        raise interrupted


def _run_owned(command, *, cwd, log, timeout=1800, on_log_open=None):
    """Retain the existing Windows Job owner until every descendant is gone."""
    from carr_library.audio.windows_job import JobProcess
    from carr_library.audio.capture_types import AudioCleanupPending
    from carr_library.audio.cleanup import pending_cleanup
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_', 'CARR_'))
                   and key.casefold() != 'psmodulepath'}
    environment.update(PIP_NO_INDEX='1', PIP_CONFIG_FILE=os.devnull,
                       ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    with log.open('xb') as output:
        if on_log_open is not None:
            info = os.fstat(output.fileno())
            on_log_open((info.st_dev, info.st_ino))
        try:
            child = JobProcess([str(item) for item in command], cwd=cwd, env=environment,
                               stdin_pipe=False, stdout=output, stderr=output)
        except AudioCleanupPending as error:
            _wait_cleanup(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
            with log.open('rb') as reader:
                while True:
                    block = reader.read(16384)
                    if block:
                        print(decoder.decode(block), end='', flush=True)
                    if reader.tell() > MAX_LOG:
                        raise ValueError('The owned setup process exceeded its log budget.')
                    result = child.poll()
                    if result is not None and not block:
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The owned setup process exceeded its time limit.')
                    time.sleep(.05)
                print(decoder.decode(b'', final=True), end='', flush=True)
            if result:
                raise subprocess.CalledProcessError(result, command)
        finally:
            try:
                if child.close() is False:
                    raise RuntimeError('Owned setup process cleanup is not confirmed.')
            except BaseException as error:
                pending = pending_cleanup(child.close, message='Waiting for the owned setup processes to stop.')
                _wait_cleanup(pending.cleanup_owner)
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    raise

# The standard installer probe uses this same explicitly Unicode Shell-link
# interface. WScript.Shell.TargetPath can silently pass through the ANSI code
# page, even when PowerShell received an exact Unicode EncodedCommand.
# https://learn.microsoft.com/windows/win32/api/shobjidl_core/nn-shobjidl_core-ishelllinkw
UNICODE_SHORTCUT_CREATOR = r'''$ErrorActionPreference='Stop'
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
class ResonanceShellLink {}

[ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ResonanceUnicodeShellLink {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path,
                 int characters, IntPtr findData, uint flags);
    void GetIDList(out IntPtr pidl);
    void SetIDList(IntPtr pidl);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int characters);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string value);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int characters);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string value);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int characters);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string value);
    void GetHotkey(out short value);
    void SetHotkey(short value);
    void GetShowCmd(out int value);
    void SetShowCmd(int value);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value,
                         int characters, out int index);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string value, int index);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string value, uint reserved);
    void Resolve(IntPtr window, uint flags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string value);
}

public static class ResonanceShortcut {
    public static void Create(string filename, string target, string directory) {
        object link = new ResonanceShellLink();
        try {
            var shell = (ResonanceUnicodeShellLink)link;
            shell.SetPath(target);
            shell.SetWorkingDirectory(directory);
            shell.SetDescription("Resonance");
            ((IPersistFile)link).Save(filename, true);
        } finally {
            Marshal.FinalReleaseComObject(link);
        }
        // Read the saved file through a fresh object before publishing it.
        // Resolve is deliberately never called: a different target is failure.
        object saved = new ResonanceShellLink();
        try {
            ((IPersistFile)saved).Load(filename, 0);
            var shell = (ResonanceUnicodeShellLink)saved;
            var path = new StringBuilder(32768);
            var work = new StringBuilder(32768);
            shell.GetPath(path, path.Capacity, IntPtr.Zero, 4);
            shell.GetWorkingDirectory(work, work.Capacity);
            if (!String.Equals(path.ToString(), target, StringComparison.OrdinalIgnoreCase)
                || !String.Equals(work.ToString(), directory, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The saved shortcut differs from its Unicode target.");
        } finally {
            Marshal.FinalReleaseComObject(saved);
        }
    }
}
'@
'''


def _shortcut_failure(error, *, stage, work, work_identity, log_identity, started):
    """Observe only this owned log; reporting never changes shortcut refusal."""
    try:
        report = {
            'schema': 'res14-shortcut-failure/1', 'status': 'FAIL',
            'stage': stage, 'exception_type': type(error).__name__,
            'elapsed_seconds': round(time.monotonic() - started, 6),
            'log': {'status': 'NOT_CAPTURED', 'relative_path': 'shortcut.log'},
        }
        for key in ('returncode', 'errno', 'winerror'):
            value = getattr(error, key, None)
            if type(value) is int:
                report[key] = value
        # Never stringify the exception: CalledProcessError carries the complete
        # EncodedCommand argv. Keep the real process output as bounded raw bytes.
        if work_identity is not None and len(log_identity) == 1:
            try:
                directory = _ordinary(work, directory=True)
                if (directory.st_dev, directory.st_ino) != work_identity:
                    raise ValueError('The owned shortcut log directory was replaced.')
                path = work / 'shortcut.log'
                raw = _read(path, MAX_LOG, owned_identity=log_identity[0])
                directory = _ordinary(work, directory=True)
                if (directory.st_dev, directory.st_ino) != work_identity:
                    raise ValueError('The owned shortcut log directory changed while reading.')
                tail = raw[-SHORTCUT_LOG_TAIL:]
                report['log'] = {
                    'status': 'CAPTURED', 'path': str(path),
                    'relative_path': 'shortcut.log', 'bytes': len(raw),
                    'sha256': hashlib.sha256(raw).hexdigest(),
                    'tail_bytes': len(tail), 'tail_truncated': len(tail) != len(raw),
                    'tail_base64': base64.b64encode(tail).decode('ascii'),
                }
            except Exception as diagnostic_error:
                report['log'] = {
                    'status': 'UNAVAILABLE', 'relative_path': 'shortcut.log',
                    'exception_type': type(diagnostic_error).__name__,
                }
        print(json.dumps(report, ensure_ascii=True, sort_keys=True),
              file=sys.stderr, flush=True)
    except Exception:
        # Even a replaced/unreadable log or broken stderr must preserve None.
        pass


def _shortcut(target, value, work):
    """Create a fresh, versioned per-user shortcut; never replace another link."""
    appdata, windows = os.environ.get('APPDATA'), os.environ.get('SystemRoot')
    if not appdata or not windows:
        return None
    folder = _absolute(Path(appdata) / 'Microsoft/Windows/Start Menu/Programs')
    existing = folder
    while not existing.exists():
        existing = existing.parent
    _parents(existing)
    folder.mkdir(parents=True, exist_ok=True)
    _parents(folder)
    path = folder / ('Резонанс — Resonance (' + value['source_commit'][:12] + ').lnk')
    if os.path.lexists(path):
        return None
    executable = target / ('ResearchLibrary.exe' if value.get('bundled_launcher') is True
                           else 'ResearchLibrary.cmd')
    quote = lambda item: "'" + str(item).replace("'", "''") + "'"
    descriptor, temporary_name = tempfile.mkstemp(prefix='.resonance-shortcut-', suffix='.lnk', dir=folder)
    os.close(descriptor)
    temporary = Path(temporary_name)
    script = (UNICODE_SHORTCUT_CREATOR + '[ResonanceShortcut]::Create('
              + quote(temporary) + ', ' + quote(executable) + ', ' + quote(target) + ')')
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
    started, stage, log_identity, work_identity = time.monotonic(), 'native-creator', [], None
    try:
        directory = _ordinary(work, directory=True)
        work_identity = (directory.st_dev, directory.st_ino)
    except Exception:
        pass  # The existing owned process still decides whether this path works.
    try:
        _run_owned([Path(windows) / 'System32/WindowsPowerShell/v1.0/powershell.exe',
                    '-NoProfile', '-NonInteractive', '-Sta', '-EncodedCommand', encoded],
                   cwd=target, log=work / 'shortcut.log', timeout=30,
                   on_log_open=log_identity.append)
        stage = 'native-file-admission'
        info = temporary.lstat()
        if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not 0 < info.st_size <= 1024 * 1024):
            raise ValueError('The native shortcut was not saved as a bounded regular file.')
        # Windows rename refuses an existing destination. Keep a foreign link
        # created after the initial admission, including a concurrent installer.
        stage = 'publish-no-replace'
        if os.name == 'nt':
            os.rename(temporary, path)
        else:
            os.link(temporary, path)
    except Exception as error:
        _shortcut_failure(error, stage=stage, work=work, work_identity=work_identity,
                          log_identity=log_identity, started=started)
        return None
    finally:
        if temporary.is_file() or temporary.is_symlink():
            temporary.unlink(missing_ok=True)
    return path


def _install_prepared(bundle, prepared):
    """Finish only this exact prepared copy through the existing offline installer."""
    bundle = _absolute(bundle)
    verifier, original, source_raw, app = _verify_bundle(bundle)
    _require_windows(bundle)
    if (type(prepared) is not dict or prepared.get('status') != 'PREPARED_NOT_INSTALLED'
            or prepared.get('source_manifest_sha256') != hashlib.sha256(source_raw).hexdigest()
            or not re.fullmatch('[0-9a-f]{64}', str(prepared.get('manifest_sha256', '')))
            or not re.fullmatch('[0-9a-f]{40}', str(original.get('source_commit', '')))):
        raise ValueError('The prepared installation receipt differs from this exact core.')
    output = _absolute(prepared['bundle'])
    _parents(output)
    if output.is_relative_to(bundle) or bundle.is_relative_to(output):
        raise ValueError('Install only the separate prepared local copy.')
    local_raw = _read(output / 'bundle-manifest.json', MAX_METADATA,
                      prepared['manifest_sha256'])
    local = verifier._manifest(output, local_raw)
    omitted = {'files', 'bundled_native_runtime'}
    if (local.get('bundled_native_runtime') is not True
            or {k: v for k, v in local.items() if k not in omitted}
                != {k: v for k, v in original.items() if k not in omitted}
            or {name: checksum for name, checksum in local['files'].items()
                if not name.startswith('native-runtime/')} != original['files']):
        raise ValueError('The prepared folder is not an exact native extension of this core.')
    verifier.verify(output, manifest_bytes=local_raw)
    if os.path.lexists(output / '.venv'):
        raise FileExistsError('The prepared installation environment already exists; its files are retained.')
    # Keep owned diagnostics after success or failure. No library is touched.
    work = Path(tempfile.mkdtemp(prefix='resonance-install-', dir=output.parent))
    print('Журнал встановлення / Installation log: ' + str(work), flush=True)
    _, application = _snapshot(bundle, verifier, original, app, work)
    with _application(application) as native:
        _host(native, bundle)
        native.verify_native_runtime(output / 'native-runtime')
        print('Установлюємо програму з локального комплекту. Зачекайте... / Installing offline...', flush=True)
        # This is the same bootstrap command as Install.cmd, without its pause.
        _run_owned([output / 'runtime/python.exe', '-I', '-B', '-X', 'utf8',
                    output / 'install_windows.py'],
                   cwd=output, log=work / 'offline-install.txt')
        verifier.verify(output, manifest_bytes=local_raw)
        if _read(output / 'bundle-manifest.json', MAX_METADATA) != local_raw:
            raise ValueError('The installed manifest changed during installation.')
        marker = verifier._file_info(output, output / '.venv/.installation-complete')
        if marker.st_size:
            raise ValueError('The installation completion marker is invalid.')
        verifier._file_info(output, output / '.venv/Scripts/python.exe')
        native.verify_native_runtime(output / 'native-runtime')
        verifier.verify(bundle, manifest_bytes=source_raw)
        if _read(bundle / 'bundle-manifest.json', MAX_METADATA) != source_raw:
            raise ValueError('The original core manifest changed during installation.')
        shortcut = _shortcut(output, original, work)
        if shortcut is None:
            raise RuntimeError('The application is installed, but its Start-menu shortcut was not created. '
                               'Existing files and installation logs were retained.')
    return {**prepared, 'status': 'INSTALLED', 'offline_install': 'PASS',
            'installed_payload_integrity': 'PASS', 'shortcut_target_integrity': 'PASS',
            'shortcut': str(shortcut), 'launcher': str(output / 'ResearchLibrary.cmd'),
            'installation_log': str(work / 'offline-install.txt')}


def _launch_installed(installed):
    """Use the existing launcher arguments, including the bundled MiniLM model."""
    target = _absolute(installed['bundle'])
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_', 'CARR_'))}
    environment.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1',
                       DO_NOT_TRACK='1', CARR_PROGRAM_DIR=str(target))
    if (target / 'ocr/ocr-manifest.json').is_file():
        environment['CARR_OCR_DIR'] = str(target / 'ocr')
    model = (['--model-dir', str(target / 'models/minilm'), '--model-manifest',
              str(target / 'models/minilm-manifest.json')]
             if (target / 'models/minilm-manifest.json').is_file() else [])
    return subprocess.call([str(target / '.venv/Scripts/python.exe'), '-I', '-B', '-X', 'utf8',
                            '-m', 'carr_library', *model], cwd=target, env=environment)


def _default_bundle():
    return HERE.parent.parent if HERE.name == 'native-setup' and HERE.parent.name == 'tools' else HERE.parent


def _default_output():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        return None
    return Path(base) / 'Resonance' / 'prepared' / ('Resonance-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, help='Transferred sealed core folder.')
    parser.add_argument('--output', type=Path, help='NEW private bundle outside the transferred core.')
    parser.add_argument('--package', type=Path, help='Existing exact vc14_runtime .conda archive.')
    parser.add_argument('--zstandard-wheel', type=Path, help='Existing exact setup-only Windows wheel.')
    parser.add_argument('--ui-language', choices=('uk', 'en'), default='uk')
    parser.add_argument('--install', action='store_true',
                        help='Also run the existing offline installer and create a Start-menu shortcut.')
    parser.add_argument('--launch', action='store_true',
                        help='Open the installed application; requires --install.')
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true', help='Require YES before preparation.')
    consent.add_argument('--download', action='store_true', help='Explicitly prepare; download missing pinned inputs.')
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    uk = args.ui_language == 'uk'
    try:
        if args.worker is not None:
            return _worker(args.worker)
        if args.launch and not args.install:
            raise ValueError('--launch requires the explicit --install action.')
        bundle = _absolute(args.bundle or _default_bundle())
        output = args.output or _default_output()
        inputs = _inputs(HERE)
        print('Резонанс: локальна підготовка Windows' if uk else 'Resonance: local Windows preparation')
        print(('Початкова папка: ' if uk else 'Transferred core: ') + str(bundle))
        print(('Нова папка: ' if uk else 'New private folder: ') + (str(output) if output else
              ('задайте --output' if uk else 'select --output')))
        for key, existing in (('native', args.package), ('zstandard', args.zstandard_wheel)):
            record = inputs[key]
            print(('Локальний файл: ' if uk else 'Local file: ') + str(existing) if existing else
                  ('Буде завантажено: ' if uk else 'Will download: ') + record['url'] + ' (' + str(record['bytes']) + ' bytes)')
        if args.install:
            print('Після підготовки програму буде встановлено без мережі та додано ярлик у меню Пуск.' if uk else
                  'After preparation, the application will be installed offline and added to the Start menu.')
            if args.launch:
                print('Після встановлення програму буде відкрито.' if uk else
                      'The installed application will then open.')
        else:
            print('Програму ще не буде встановлено. Початкова папка залишиться без змін.' if uk else
                  'The application will not be installed. The transferred core stays unchanged.')
        if not args.download:
            if not args.interactive:
                print('Лише план: без завантажень і запису файлів. Для запуску додайте --interactive.' if uk else
                      'Plan only: no downloads or writes. Add --interactive to proceed.')
                return 0
            prompt = (('Введіть YES для підготовки й встановлення: ' if uk else 'Type YES to prepare and install: ')
                      if args.install else ('Введіть YES для підготовки: ' if uk else 'Type YES to prepare: '))
            if input(prompt).strip() != 'YES':
                print('Скасовано.' if uk else 'Cancelled.')
                return 0
        if output is None:
            raise ValueError('LOCALAPPDATA is unavailable. Select a new folder with --output.')
        report = prepare(bundle, output, inputs, package=args.package, wheel=args.zstandard_wheel)
        if args.install:
            installed = _install_prepared(bundle, report)
            print('Встановлення завершено. Натисніть клавішу Windows і введіть Резонанс.' if uk else
                  'Installation complete. Press the Windows key and search for Resonance.')
            print('Меню Пуск / Start menu: ' + Path(installed['shortcut']).stem)
            print(json.dumps(installed, ensure_ascii=True))
            return _launch_installed(installed) if args.launch else 0
        print('Підготовлено. Для встановлення відкрийте:' if uk else 'Prepared. To install, open:')
        print(report['install_command'])
        print('Ця підготовлена папка призначена для вашого локального використання.' if uk else
              'This prepared folder is for your local use.')
        return 0
    except EOFError:
        print('Скасовано: підтвердження не отримано.' if uk else 'Cancelled: no confirmation received.')
        return 0
    except KeyboardInterrupt:
        print('Перервано. Збережіть підготовлені файли, якщо нова папка вже існує.' if uk else
              'Interrupted. Retain the prepared files if the new folder already exists.', file=sys.stderr)
        return 130
    except Exception as error:
        print(('Підготовку не завершено: ' if uk else 'Setup did not complete: ') + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Prepare a NEW private Windows bundle through the existing native builders.

The transferred core stays unchanged. The default is a read-only plan; explicit
consent permits only the two pinned setup downloads. --install continues through
the verified offline installer. Optional audio setup keeps its own explicit YES.
The decompressor and installer use owned children; every family settles before
temporary files are removed or the installed foreground process starts. The original
core stays unchanged. Runtime, publication and transfer gates are reused.
"""
from __future__ import annotations

import argparse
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
RESERVE_BYTES = 64 * 1024 * 1024
DOWNLOAD_SECONDS = 180
WORKER_SECONDS = 600
INSTALL_SECONDS = 900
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


def _read(path, limit, expected=None):
    """Capture bounded ordinary bytes before executing or parsing them."""
    path = _absolute(path)
    _parents(path.parent)
    before = _ordinary(path)
    if not 0 <= before.st_size <= limit:
        raise ValueError('A setup input exceeds its byte limit.')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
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


def _prepared(bundle, report):
    """Bind the new local installation to the exact approved preparation."""
    verifier, source, source_raw, app = _verify_bundle(bundle)
    if hashlib.sha256(source_raw).hexdigest() != report.get('source_manifest_sha256'):
        raise ValueError('The transferred core changed after preparation.')
    target = _absolute(report['bundle'])
    _parents(target)
    raw = _read(target / 'bundle-manifest.json', MAX_METADATA,
                report.get('manifest_sha256'))
    verifier.verify(target, manifest_bytes=raw)
    manifest = verifier._manifest(target, raw)
    if (manifest.get('bundled_native_runtime') is not True
            or any(manifest['files'].get(name) != checksum
                   for name, checksum in source['files'].items())):
        raise ValueError('The local installation does not retain the exact transferred core.')
    return verifier, manifest, raw, app, target


def _installer_process(target, work):
    """Wait for the complete installer family before reading its diagnostics."""
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1',
                       PIP_CONFIG_FILE=os.devnull, ORT_DISABLE_TELEMETRY='1',
                       HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                       TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    command = [str(target / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
               str(target / 'install_windows.py')]
    with (work / 'installation.txt').open('w+b') as output:
        child = start_owned_process(command, cwd=target, env=environment,
                                    stdout=output, stderr=output)
        deadline = time.monotonic() + INSTALL_SECONDS
        try:
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError('Offline installation exceeded its time limit.')
                if os.fstat(output.fileno()).st_size > MAX_LOG:
                    raise ValueError('Installation diagnostics exceed their byte limit.')
                try:
                    child.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            stop_owned_process(child)
        output.seek(0)
        diagnostics = output.read(MAX_LOG + 1)
        if len(diagnostics) > MAX_LOG:
            raise ValueError('Installation diagnostics exceed their byte limit.')
        print(diagnostics.decode('utf-8', 'replace'), end='', flush=True)
        if child.returncode:
            raise RuntimeError('Offline installation did not complete. The prepared folder is retained.')


def install(bundle, report):
    """Install only into the freshly prepared, revalidated independent bundle."""
    bundle = _absolute(bundle)
    _require_windows(bundle)
    verifier, manifest, raw, app, target = _prepared(bundle, report)
    if os.path.lexists(target / '.venv'):
        raise FileExistsError('The prepared folder already contains an environment; it was not replaced.')
    work = Path(tempfile.mkdtemp(prefix='resonance-native-install-', dir=target.parent))
    try:
        application = work / Path(app).name
        application.write_bytes(verifier._read_metadata(target, target / app, MAX_WHEEL,
                                                        expected=manifest['files'][app]))
        with _application(application) as native:
            _host(native, target)
            native.verify_native_runtime(target / 'native-runtime')
            # No input, source file or output environment is replaced in place.
            _prepared(bundle, report)
            _installer_process(target, work)
            _read(target / '.venv/.installation-complete', 0)
            _ordinary(target / '.venv/Scripts/python.exe')
            _prepared(bundle, report)
        return dict(report, status='INSTALLED', installation_complete=True)
    finally:
        try:
            shutil.rmtree(work)
        except OSError:
            print('Temporary installation files remain at: ' + str(work), file=sys.stderr)


def _finish_installation(args):
    """Continue in the real installed interpreter with its normal console.

    No native preparation owner or temporary dependency is still active here.
    Calling the verified audio helper directly preserves its own prompt,
    preference snapshot, cancellation and atomic activation contract.
    """
    target = _absolute(args.bundle)
    _parents(target)
    if not re.fullmatch('[0-9a-f]{64}', args.expected_manifest_sha256 or ''):
        raise ValueError('The completed installation requires its exact manifest identity.')
    raw = _read(target / 'bundle-manifest.json', MAX_METADATA,
                args.expected_manifest_sha256)
    value = _json(raw)
    files = value.get('files', {})
    installer_raw = _read(target / 'install_windows.py', 1024 * 1024,
                          files.get('install_windows.py', 'invalid'))
    verifier = _module('_resonance_completion_verifier',
                       target / 'install_windows.py', installer_raw)
    verifier.verify(target, manifest_bytes=raw)
    manifest = verifier._manifest(target, raw)
    if manifest.get('bundled_native_runtime') is not True:
        raise ValueError('The completed local installation has no reviewed native runtime.')
    _read(target / '.venv/.installation-complete', 0)
    if (sys.platform != 'win32' or sys.version_info[:2] != (3, 11)
            or struct.calcsize('P') != 8
            or not Path(sys.executable).samefile(target / '.venv/Scripts/python.exe')):
        raise ValueError('Continue with this completed installation\'s own Python.')
    audio_status = 'NOT_REQUESTED'
    if args.setup_audio:
        relative = 'tools/audio-setup/setup_local_audio.py'
        audio_raw = _read(target / relative, MAX_METADATA, manifest['files'].get(relative, 'invalid'))
        helper = _module('_resonance_recipient_audio', target / relative, audio_raw)
        arguments = ['--interactive', '--activate']
        if args.audio_archive is not None:
            arguments += ['--archive', str(args.audio_archive)]
        if args.audio_output is not None:
            arguments += ['--output', str(args.audio_output)]
        result = helper.main(arguments)
        if result != 0:
            print('The application is installed. Local audio setup needs attention; '
                  'open Tools, Local engine profiles, Local audio component.', file=sys.stderr)
            return result
        from carr_library.audio.local_runtime import LocalRuntimeStore
        try:
            audio_status = 'SELECTED_VERIFIED' if LocalRuntimeStore().resolve() is not None else 'NOT_CONFIGURED'
        except (OSError, ValueError, RuntimeError) as error:
            # Declining an optional setup must not block independent SAPI.
            # Keep the saved choice intact and report its failure explicitly;
            # the reader's existing resolver remains fail-closed for FFmpeg.
            audio_status = 'NEEDS_REVIEW'
            print('The saved local audio component needs review: ' + str(error), file=sys.stderr)
            print('Basic SAPI reading remains available. Open Tools, Local engine profiles, '
                  'Local audio component to review or forget this choice.', file=sys.stderr)
        if audio_status == 'NOT_CONFIGURED':
            print('Basic SAPI reading is available without FFmpeg. For adjusted playback or '
                  'audio export, open SetupLocalAudio.cmd or Tools, Local engine profiles, '
                  'Local audio component.', flush=True)
    verifier.verify(target, manifest_bytes=raw)
    print(json.dumps({'status': 'INSTALLED', 'bundle': str(target),
                      'manifest_sha256': args.expected_manifest_sha256,
                      'installation_complete': True, 'local_audio': audio_status,
                      'desktop_execution': 'STARTING' if args.launch else 'NOT_RUN'},
                     ensure_ascii=False), flush=True)
    if args.launch:
        arguments = ['--ui-language', args.ui_language]
        if manifest.get('bundled_model'):
            arguments += ['--model-dir', str(target / 'models/minilm'),
                          '--model-manifest', str(target / 'models/minilm-manifest.json')]
        if manifest.get('bundled_ocr'):
            os.environ['CARR_OCR_DIR'] = str(target / 'ocr')
        from carr_library.__main__ import main as desktop_main
        return desktop_main(arguments)
    return 0



def _continue_installed(report, args):
    """Wait for an explicit installed foreground session after setup settles.

    This user-facing process inherits the console so the existing audio helper
    can read its own YES response. It is not a capture worker: no temporary
    setup files, preparation owner or native decompressor remain active.
    """
    target = _absolute(report['bundle'])
    executable = target / '.venv/Scripts/python.exe'
    command = [str(executable), '-I', '-B', '-X', 'utf8',
               str(target / TOOLKIT / 'setup_local_native.py'),
               '--finish', '--bundle', str(target),
               '--expected-manifest-sha256', report['manifest_sha256'],
               '--ui-language', args.ui_language]
    if args.setup_audio:
        command.append('--setup-audio')
    if args.launch:
        command.append('--launch')
    for flag, value in (('--audio-archive', args.audio_archive),
                        ('--audio-output', args.audio_output)):
        if value is not None:
            command += [flag, str(_absolute(value))]
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
                       HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    child = subprocess.Popen(command, cwd=target, env=environment, shell=False)
    try:
        return child.wait()
    finally:
        if child.poll() is None:
            # Give the foreground process its own Ctrl+C/close cleanup first.
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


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
                        help='Continue through the verified offline installer.')
    parser.add_argument('--setup-audio', action='store_true',
                        help='Offer the existing explicit local audio setup after installation.')
    parser.add_argument('--audio-archive', type=Path, help='Existing exact FFmpeg FULL archive for the audio prompt.')
    parser.add_argument('--audio-output', type=Path, help='New separate local audio runtime directory.')
    parser.add_argument('--launch', action='store_true',
                        help='Open the installed desktop after all selected steps finish.')
    parser.add_argument('--finish', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--expected-manifest-sha256', help=argparse.SUPPRESS)
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument('--interactive', action='store_true', help='Require YES before preparation.')
    consent.add_argument('--download', action='store_true', help='Explicitly prepare; download missing pinned inputs.')
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    uk = args.ui_language == 'uk'
    try:
        if args.worker is not None:
            return _worker(args.worker)
        if (args.setup_audio or args.launch) and not (args.install or args.finish):
            raise ValueError('Audio setup and launch require --install.')
        if (args.audio_archive is not None or args.audio_output is not None) and not args.setup_audio:
            raise ValueError('Audio input options require --setup-audio.')
        if args.finish:
            if args.bundle is None or args.install or args.download or args.interactive:
                raise ValueError('Invalid completed-installation continuation.')
            return _finish_installation(args)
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
            print('Після підготовки програму буде встановлено в нову папку. Початковий комплект не зміниться.' if uk else
                  'After preparation, the application will be installed in the new folder. The transferred core stays unchanged.')
            if args.setup_audio:
                print('Після встановлення можна окремо підтвердити аудіокомпонент для всіх вікон.' if uk else
                      'After installation, a separate prompt offers the shared local audio component.')
            if args.launch:
                print('Після завершення відкриється програма.' if uk else 'The application opens after completion.')
        else:
            print('Програму ще не буде встановлено. Початкова папка залишиться без змін.' if uk else
                  'The application will not be installed. The transferred core stays unchanged.')
        if not args.download:
            if not args.interactive:
                print('Лише план: без завантажень і запису файлів. Для запуску додайте --interactive.' if uk else
                      'Plan only: no downloads or writes. Add --interactive to proceed.')
                return 0
            if input('Введіть YES для підготовки: ' if uk else 'Type YES to prepare: ').strip() != 'YES':
                print('Скасовано.' if uk else 'Cancelled.')
                return 0
        if output is None:
            raise ValueError('LOCALAPPDATA is unavailable. Select a new folder with --output.')
        report = prepare(bundle, output, inputs, package=args.package, wheel=args.zstandard_wheel)
        if args.install:
            print('Підготовлено. Встановлюємо й перевіряємо програму без мережі.' if uk else
                  'Prepared. Installing and checking the application offline.', flush=True)
            report = install(bundle, report)
            print('Програму встановлено й перевірено. Папка:' if uk else
                  'The application is installed and checked. Folder:', flush=True)
            print(report['bundle'], flush=True)
            return _continue_installed(report, args)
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

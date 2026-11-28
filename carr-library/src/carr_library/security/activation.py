"""Explicit transfer from the installed Update view to an independent host.

The app keeps its shared installation lease until it really exits. A reviewed
external host acknowledges both live native process identities, waits for the
app AND launcher to exit, and only then calls the current maintenance owner.
This is same-user coordination; it does not provision publisher trust or anchors.
"""
from contextlib import ExitStack
from dataclasses import dataclass, field
from hashlib import sha256
import os
from pathlib import Path
import secrets
import subprocess
import threading
import sys
import tempfile
import time

from ._files import TrustError, directory, file_info, json_bytes, json_value, read_bytes, sync_directory
from .anchors import WindowsVaultAnchor
from .controller import TrustController, release_text
from .update_configuration import read_configuration
from .updates import require_verified_package, _cancel
from ..managed_installation import digest

MAX_DOCUMENT = 16 * 1024
READY_SECONDS = 30
EXIT_SECONDS = 180
_PLAN = object()


def _path(value, *, folder=False, missing=False):
    if type(value) is not str or not value or len(value) > 4096:
        raise TrustError('Use a bounded absolute local activation path.')
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise TrustError('Activation paths must be absolute without parent aliases.')
    parent = directory(path.parent).resolve(strict=True)
    path = parent / path.name
    if folder:
        if not missing or os.path.lexists(path):
            return directory(path).resolve(strict=True)
    else:
        file_info(path)
    return path


def _separate(first, *others):
    for other in others:
        if first.is_relative_to(other) or other.is_relative_to(first):
            raise TrustError('The independent host, its handoff state and changed directories must be separate.')


def _config(path, expected=None):
    path = _path(str(path))
    raw = read_bytes(path, MAX_DOCUMENT)
    checksum = sha256(raw).hexdigest()
    if expected is not None and checksum != digest(expected):
        raise TrustError('The independently reviewed activation configuration changed.')
    value = json_value(raw, maximum=MAX_DOCUMENT)
    if (type(value) is not dict or set(value) != {'schema', 'python', 'wrapper', 'host_sha256',
            'source', 'program', 'recovery', 'handoff_directory', 'anchor_profile', 'anchor_reference'}
            or value['schema'] != 'carr-installed-activation/1'):
        raise TrustError('Use the exact owner-supplied installed activation configuration.')
    for name in ('python', 'wrapper', 'source'):
        item = value[name]
        if type(item) is not dict or set(item) != {'path', 'sha256'}:
            raise TrustError('The activation host and source require independently reviewed file identities.')
        item['path'] = str(_path(item['path']))
        digest(item['sha256'])
    digest(value['host_sha256'])
    for name in ('anchor_profile', 'anchor_reference'):
        if type(value[name]) is not str or not 0 < len(value[name]) <= 512 or any(ord(c) < 32 for c in value[name]):
            raise TrustError('Use the exact protected anchor reference supplied by the owner.')
    program = _path(value['program'], folder=True)
    recovery = _path(value['recovery'], folder=True, missing=True)
    handoff = _path(value['handoff_directory'], folder=True)
    value.update(program=str(program), recovery=str(recovery), handoff_directory=str(handoff))
    wrapper = _path(value['wrapper']['path'])
    if wrapper.name != 'managed_update.py' or wrapper.parent.name != 'windows_installer' or wrapper.parent.parent.name != 'packaging':
        raise TrustError('Choose the reviewed current external maintenance entry.')
    _separate(program, recovery, handoff, wrapper.parents[2], _path(value['python']['path']))
    _separate(recovery, handoff, wrapper.parents[2], _path(value['python']['path']))
    _separate(handoff, wrapper.parents[2], _path(value['python']['path']).parent)
    for name in ('python', 'wrapper'):
        if sha256(read_bytes(_path(value[name]['path']), 32 * 1024**2)).hexdigest() != value[name]['sha256']:
            raise TrustError('An external host file differs from its independently reviewed digest.')
    _separate(path, program, recovery)
    source = read_configuration(value['source']['path'])
    if source.source_sha256 != value['source']['sha256']:
        raise TrustError('The activation source configuration differs from its reviewed digest.')
    _separate(source.cache, program, recovery, handoff)
    if isinstance(source.repository, Path):
        _separate(source.repository, program, recovery, handoff)
    return path, checksum, value, source


@dataclass(frozen=True)
class ActivationPlan:
    configuration: Path
    configuration_sha256: str
    program: Path
    data: Path
    package_sha256: str
    description: str
    _proof: object = field(default=None, repr=False, compare=False)

    def check(self):
        if self._proof != (_PLAN, self.configuration, self.configuration_sha256,
                           self.program, self.data, self.package_sha256, self.description):
            raise TrustError('Review this activation configuration for the current signed package first.')


def review_activation(path, *, controller, repository, package, data):
    """Run in the existing desktop worker, before the activation consent dialog."""
    from ._activation_windows import application_owners
    if type(controller) is not TrustController:
        raise TrustError('Use the current signed update controller.')
    require_verified_package(package)
    controller._update_release(package.release)
    configuration, checksum, value, source = _config(path)
    program, data = _path(value['program'], folder=True), _path(str(data), folder=True)
    repository = repository if not isinstance(repository, (str, Path)) else Path(repository).absolute()
    if (controller.updates is None or controller.updates.policy != source.policy or controller.target != source.target
            or Path(controller.updates.cache) != source.cache or repository != source.repository):
        raise TrustError('Activation settings must use this exact reviewed publisher, source and transfer cache.')
    _separate(data, program, _path(value['recovery'], folder=True, missing=True),
              _path(value['handoff_directory'], folder=True),
              _path(value['wrapper']['path']).parents[2], _path(value['python']['path']))
    _separate(configuration, data)
    _separate(_path(value['source']['path']), program, data,
              _path(value['recovery'], folder=True, missing=True))
    # Read only. Missing protected state remains a refusal; never provision it.
    WindowsVaultAnchor(value['anchor_reference'], sha256(str(program).encode('utf-8')).hexdigest(),
                       product=source.policy.product, profile_id=value['anchor_profile']).load()
    with application_owners(program):
        pass
    description = '\n'.join((
        'Review activation by the independent maintenance host.',
        release_text(package.release), '',
        f'Installed program: {program}', f'Current research library: {data}',
        f'Independent host: {value["python"]["path"]}',
        f'Host entry: {value["wrapper"]["path"]}', f'Host identity SHA256: {value["host_sha256"]}',
        f'Activation configuration SHA256: {checksum}',
        f'Update source SHA256: {source.source_sha256}',
        f'Recovery directory: {value["recovery"]}',
        f'Protected anchor profile: {value["anchor_profile"]}', '',
        'Activate and close asks the ordinary application to save or close its work.',
        'The host waits for this application and launcher to finish. A refused or unfinished close cannot activate.',
        'It then rechecks signed metadata, takes the existing exclusive installation and library owners,',
        'creates the existing recovery backup and performs the current managed transaction.',
        'Your research location is retained. No licence or publisher authority is changed.',
        'If the host is unavailable or the installation is busy, the running application remains available.'))
    fields = (configuration, checksum, program, data, package.release.sha256, description)
    return ActivationPlan(*fields, (_PLAN, *fields))


def _stamp(path):
    info = directory(path).stat()
    return info.st_dev, info.st_ino


def _fresh(path, value):
    """Create-only, closed and fsynced before the completed record is visible."""
    raw = json_bytes(value)
    if len(raw) > MAX_DOCUMENT:
        raise TrustError('The activation record exceeds its finite byte bound.')
    parent_identity = _stamp(path.parent)
    if os.path.lexists(path):
        raise TrustError('An activation record is already present.')
    temporary = path.with_name('.' + path.name + '.pending')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        stream = os.fdopen(descriptor, 'wb')
    except BaseException:
        os.close(descriptor)
        raise
    try:
        with stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
        if (_stamp(path.parent) != parent_identity
                or (file_info(temporary).st_dev, file_info(temporary).st_ino) != (written.st_dev, written.st_ino)):
            raise TrustError('The private handoff directory or new record changed.')
        # The directory is fresh and privately owned; the Windows rename is
        # create-only. Recheck even on platforms used by the contract tests.
        if os.path.lexists(path):
            raise TrustError('An activation record appeared before publication.')
        if os.name == 'nt':
            os.rename(temporary, path)
        else:
            os.link(temporary, path, follow_symlinks=False)
            temporary.unlink()
        sync_directory(path.parent)
    finally:
        if os.path.lexists(temporary):
            temporary.unlink()


class Handoff:
    """One newly spawned host, owned until explicit close-and-activate transfer."""
    def __init__(self, process, root, request, checksum, configuration):
        self.process, self.root = process, root
        self.request, self.checksum, self.configuration = request, checksum, configuration
        self.identity = _stamp(root)
        self._lock = threading.RLock()
        self.ready = self.transferred = self.closed = False

    def check(self):
        if self.closed or _stamp(self.root) != self.identity:
            raise TrustError('The activation handoff owner or directory is no longer current.')
        raw = read_bytes(self.root / 'request.json', MAX_DOCUMENT)
        if sha256(raw).hexdigest() != self.checksum or json_value(raw) != self.request:
            raise TrustError('The exact activation request changed.')
        _config(self.request['configuration'], self.request['configuration_sha256'])

    def arm(self):
        with self._lock:
            self.check()
            if not self.ready or self.transferred or self.process.poll() is not None:
                raise TrustError('The independent host has not acknowledged this activation.')
            _fresh(self.root / 'activate.json', {'schema': 'carr-activation-consent/1',
                       'request_sha256': self.checksum, 'nonce': self.request['nonce']})
            self.transferred = True

    def abort(self):
        with self._lock:
            # Called only in the still-running app. Before its actual native exit
            # the acknowledged host cannot have entered the maintenance owner.
            if self.closed:
                return
            if self.request['processes'][0]['pid'] != os.getpid():
                raise TrustError('Only the actual launching application can withdraw this handoff.')
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    raise TrustError('The independent host has not confirmed withdrawal; keep the application open.') from None
            self.closed = True
            self.transferred = False
            # Retain exact request/result evidence; never recursively remove a
            # directory an independent host may still own after a failed close.


def prepare_handoff(plan, *, cancelled=lambda: False):
    """Create a read-only ready host; it cannot activate until arm() and real exit."""
    from ._activation_windows import application_owners, pinned_executable
    if type(plan) is not ActivationPlan:
        raise TrustError('Use the exact issued activation review.')
    plan.check()
    _cancel(cancelled)
    _, _, value, _ = _config(plan.configuration, plan.configuration_sha256)
    if _path(value['program'], folder=True) != plan.program:
        raise TrustError('The activation configuration now selects another program.')
    deadline = time.monotonic() + READY_SECONDS
    owner = None
    try:
        with ExitStack() as stack:
            process_owners = stack.enter_context(application_owners(plan.program))
            for name in ('python', 'wrapper'):
                stack.enter_context(pinned_executable(_path(value[name]['path']),
                                    value[name]['sha256'], deadline=deadline))
            _cancel(cancelled)
            root = Path(tempfile.mkdtemp(prefix='resonance-activation-', dir=value['handoff_directory']))
            request = {'schema': 'carr-activation-handoff/1', 'nonce': secrets.token_hex(32),
                       'configuration': str(plan.configuration), 'configuration_sha256': plan.configuration_sha256,
                       'program': str(plan.program), 'data': str(plan.data),
                       'package_sha256': plan.package_sha256,
                       'processes': [item.record for item in process_owners]}
            _fresh(root / 'request.json', request)
            checksum = sha256(read_bytes(root / 'request.json', MAX_DOCUMENT)).hexdigest()
            arguments = [value['python']['path'], '-I', '-B', '-X', 'utf8', value['wrapper']['path'],
                         'apply', '--program', str(plan.program), '--data', str(plan.data),
                         '--recovery', value['recovery'], '--configuration', value['source']['path'],
                         '--configuration-sha256', value['source']['sha256'],
                         '--anchor-profile', value['anchor_profile'], '--anchor-reference', value['anchor_reference'],
                         '--package-sha256', plan.package_sha256,
                         '--application-handoff', str(root / 'request.json'), '--handoff-sha256', checksum]
            owner = Handoff(None, root, request, checksum, value)
            log = open(root / 'host.log', 'xb')
            try:
                _cancel(cancelled)
                process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             close_fds=True, cwd=root, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                owner.process = process
            finally:
                log.close()
            try:
                while time.monotonic() < deadline:
                    _cancel(cancelled)
                    owner.check()
                    if not all(item.alive() for item in process_owners) or process.poll() is not None:
                        raise TrustError('The independent host or actual application exited before readiness.')
                    path = root / 'ready.json'
                    if os.path.lexists(path):
                        ready = json_value(read_bytes(path, MAX_DOCUMENT))
                        if ready != {'schema': 'carr-activation-ready/1', 'request_sha256': checksum,
                                      'nonce': request['nonce'], 'host_sha256': value['host_sha256']}:
                            raise TrustError('The independent host did not acknowledge this exact reviewed request.')
                        owner.ready = True
                        return owner
                    time.sleep(.05)
                raise TimeoutError('The independent host did not become ready within its finite deadline.')
            except BaseException:
                owner.abort()
                raise

    except BaseException:
        if owner is not None and not owner.closed:
            owner.abort()
        raise


def await_application_exit(request_path, expected_sha256, *, options, host_sha256):
    """Called only by the already-bound independent wrapper before any mutation."""
    from ._activation_windows import application_owners, require_spawned_by
    request_path = _path(str(request_path))
    raw = read_bytes(request_path, MAX_DOCUMENT)
    if sha256(raw).hexdigest() != digest(expected_sha256):
        raise TrustError('The activation request differs from the reviewed handoff.')
    request = json_value(raw, maximum=MAX_DOCUMENT)
    if (type(request) is not dict or set(request) != {'schema', 'nonce', 'configuration',
            'configuration_sha256', 'program', 'data', 'package_sha256', 'processes'}
            or request['schema'] != 'carr-activation-handoff/1'
            or request_path.name != 'request.json'):
        raise TrustError('Use the exact installed activation handoff.')
    digest(request['nonce'])
    _, _, value, _ = _config(request['configuration'], request['configuration_sha256'])
    root, root_identity = directory(request_path.parent), _stamp(request_path.parent)
    if root.parent != _path(value['handoff_directory'], folder=True):
        raise TrustError('The handoff is outside its reviewed private parent.')
    expected = dict(action='apply', program=value['program'], data=request['data'],
                    recovery=value['recovery'], configuration=value['source']['path'],
                    configuration_sha256=value['source']['sha256'],
                    anchor_profile=value['anchor_profile'], anchor_reference=value['anchor_reference'],
                    package_sha256=request['package_sha256'])
    if (options != expected or request['program'] != value['program']
            or host_sha256 != value['host_sha256']
            or Path(sys.executable).absolute() != _path(value['python']['path'])):
        raise TrustError('The admitted external host or maintenance operation differs from the review.')
    _separate(_path(request['data'], folder=True), _path(value['program'], folder=True),
              _path(value['recovery'], folder=True, missing=True), root.parent)
    with application_owners(_path(value['program'], folder=True), request['processes']) as owners:
        require_spawned_by(owners[0].record, value['python']['path'])
        def check():
            if _stamp(root) != root_identity or sha256(read_bytes(request_path, MAX_DOCUMENT)).hexdigest() != expected_sha256:
                raise TrustError('The owned handoff directory or request changed.')
        check()
        _fresh(root / 'ready.json', {'schema': 'carr-activation-ready/1',
            'request_sha256': expected_sha256, 'nonce': request['nonce'], 'host_sha256': host_sha256})
        deadline = time.monotonic() + EXIT_SECONDS
        armed = False
        while time.monotonic() < deadline:
            check()
            if not armed and os.path.lexists(root / 'activate.json'):
                consent = json_value(read_bytes(root / 'activate.json', MAX_DOCUMENT))
                if consent != {'schema': 'carr-activation-consent/1',
                               'request_sha256': expected_sha256, 'nonce': request['nonce']}:
                    raise TrustError('The exact close-and-activate consent is unavailable.')
                armed = True
            alive = tuple(item.alive() for item in owners)
            if not all(alive) and not armed:
                raise TrustError('The application exited without an accepted activation handoff.')
            if not any(alive):
                if not all(item.successful_exit() for item in owners):
                    raise TrustError('The application or launcher did not complete an ordinary successful close.')
                check()
                _config(request['configuration'], request['configuration_sha256'])
                return root
            time.sleep(.05)
        raise TimeoutError('The application or launcher remained open; no activation was started.')


def show_handoff_outcome(*, complete, log, report_saved=True):
    """The independent host reports completion after releasing transaction owners."""
    import ctypes
    from ctypes import wintypes as w
    api = ctypes.WinDLL('user32', use_last_error=True)
    api.MessageBoxW.argtypes = (w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT)
    api.MessageBoxW.restype = ctypes.c_int
    message = ('The reviewed update completed. Open Resonance with its usual shortcut.'
               if complete else
               'The update could not be confirmed. Its recovery state and existing research data were retained. '
               'Use the configured owner maintenance procedure if the launcher reports pending recovery.')
    if complete and not report_saved:
        message += '\nThe optional handoff report was not saved; the existing update recovery journal remains authoritative.'
    message += '\n\nActivation log: ' + str(log)
    if not api.MessageBoxW(None, message, 'Resonance update outcome', 0x00010000 | (0x40 if complete else 0x30)):
        raise OSError(ctypes.get_last_error(), 'The update outcome dialog could not be displayed.')

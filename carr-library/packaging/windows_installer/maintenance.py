"""Fixed offline install/repair/uninstall operations called by the Inno wrapper.

No package install logic lives here: the captured, verified bundle's existing
install_windows.py is used at its final absolute path. Every previous tree is
retained on repair; uninstall removes only exactly recorded, unchanged files.
"""
from __future__ import annotations

import argparse
import configparser
from contextlib import contextmanager, nullcontext
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import uuid


HERE = Path(__file__).absolute().parent
PRODUCT = 'Resonance.StandardInstall.v1'
OWNER = 'owned-files.json'
MARKER = 'managed-install.ini'
MAX_MANIFEST = 32 * 1024 * 1024
MAX_FILES = 100000
# The installed environment adds files beyond the sealed payload. Keep the
# bootstrap's two-paths-per-file budget ratio for this larger owned inventory.
MAX_PATHS = 2 * MAX_FILES
MAINTENANCE = ('ResonanceSetup.exe', 'maintenance.py', 'installation_lease.py',
               'bundle_verifier.py', 'windows_job.py', 'cleanup.py', 'capture_types.py',
               'managed_installation.py')
LEGACY_MAINTENANCE = tuple(name for name in MAINTENANCE if name != 'managed_installation.py')


def _module(name, path):
    # The independent managed-update host supplies its captured authority
    # before executing this module. The standalone Inno route is unchanged.
    loader = globals().get('_reviewed_nested_loader')
    if loader is not None:
        return loader(name, path)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lease_source = HERE / 'installation_lease.py'
if not lease_source.exists():
    lease_source = HERE.parent.parent / 'src/carr_library/installation_lease.py'
lease_module = _module('resonance_installation_lease', lease_source)
plain, installation_lease = lease_module.plain, lease_module.installation_lease
verify_source = HERE / 'bundle_verifier.py'
if not verify_source.exists():
    verify_source = HERE.parent / 'install_windows.py'
verifier = _module('resonance_trusted_bundle_verifier', verify_source)
protocol_source = HERE / 'managed_installation.py'
if not protocol_source.exists():
    protocol_source = HERE.parent.parent / 'src/carr_library/managed_installation.py'
upgrade_protocol = _module('resonance_managed_upgrade_protocol', protocol_source)
process_source = HERE / 'windows_job.py'
if not process_source.exists():
    process_source = HERE.parent.parent / 'src/carr_library/audio/windows_job.py'
PROCESS_HELPERS = ('windows_job.py', 'cleanup.py', 'capture_types.py')
HELPERS = {'maintenance.py': HERE / 'maintenance.py', 'installation_lease.py': lease_source,
           'bundle_verifier.py': verify_source, 'managed_installation.py': protocol_source,
           **{name: process_source.parent / name for name in PROCESS_HELPERS}}


def _process_api():
    """Import the existing native owner and its relative imports as one package.

    The three sources are captured unchanged by the setup's exact helper
    inventory. No installed application or optional dependency is imported
    before the offline environment has been created.
    """
    directory = process_source.parent
    reviewed_loader = globals().get('_reviewed_process_loader')
    if reviewed_loader is not None:
        return reviewed_loader(directory)
    for name in PROCESS_HELPERS:
        plain(directory / name)
    identity = hashlib.sha256(str(directory).encode('utf-8')).hexdigest()[:24]
    name = '_resonance_installer_process_' + identity
    package = sys.modules.get(name)
    if package is None:
        package = types.ModuleType(name)
        package.__package__ = name
        package.__path__ = [str(directory)]
        package.__spec__ = importlib.util.spec_from_loader(name, loader=None, is_package=True)
        sys.modules[name] = package
    elif getattr(package, '__path__', None) != [str(directory)]:
        raise RuntimeError('The captured process helper package has another source.')
    return types.SimpleNamespace(
        JobProcess=importlib.import_module(name + '.windows_job').JobProcess,
        pending_cleanup=importlib.import_module(name + '.cleanup').pending_cleanup,
        AudioCleanupPending=importlib.import_module(name + '.capture_types').AudioCleanupPending)


def _wait_for_cleanup(owner):
    """Keep this synchronous helper and its exclusive lease until quiescence."""
    try:
        print('Waiting for the owned installation processes to stop; program files are retained.',
              flush=True)
    except (OSError, UnicodeError):
        # A closed console must not release ownership of a live process tree.
        pass
    interrupted = None
    while True:
        try:
            if owner.quiescent_event.is_set():
                break
            owner.close()
            owner.quiescent_event.wait(.25)
        except (KeyboardInterrupt, SystemExit) as error:
            # Returning early would let Inno or install() roll back a still-live
            # program directory. Deliver the interruption only after shutdown.
            if interrupted is None:
                interrupted = error
    if interrupted is not None:
        raise interrupted


def _close_owned_process(child, process_api):
    try:
        closed = child.close()
        if closed is False:
            raise RuntimeError('Owned process cleanup is not confirmed.')
    except (Exception, KeyboardInterrupt, SystemExit) as error:
        pending = process_api.pending_cleanup(child.close,
            message='Installation process cleanup is still pending.')
        _wait_for_cleanup(pending.cleanup_owner)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate installation manifest field.')
        result[key] = value
    return result


def digest(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Invalid installation checksum.')
    return value


def relative(value):
    # This captured verifier is also the bootstrap and delivery authority.
    # Preserve the spelling used by receipts while sharing its UTF-16 limits,
    # directory depth, control-character and Windows device-name admission.
    return verifier._relative_path(value)


def _snapshot_identity(info):
    birth = getattr(info, 'st_birthtime_ns', info.st_ctime_ns) if os.name == 'nt' else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, birth,
            info.st_nlink, getattr(info, 'st_file_attributes', 0))


@contextmanager
def _snapshot_reader(path, before):
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    if os.name == 'nt':
        import ctypes
        import msvcrt

        api, _ = lease_module._windows()
        # Share reads only. Hold the authenticated bytes against writes and
        # replacements while Windows reports creation time consistently.
        handle = api.CreateFileW(str(path), 0x80000000, 0x1, None, 3, 0x00200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            descriptor = msvcrt.open_osfhandle(handle, flags)
        except BaseException:
            api.CloseHandle(handle)
            raise
    else:
        descriptor = os.open(path, flags)
    try:
        stream = os.fdopen(descriptor, 'rb')
    except BaseException:
        os.close(descriptor)
        raise
    expected = _snapshot_identity(before)
    with stream:
        if _snapshot_identity(os.fstat(stream.fileno())) != expected:
            raise ValueError('Installation file changed before verification.')
        yield stream
        if (_snapshot_identity(os.fstat(stream.fileno())) != expected
                or _snapshot_identity(plain(path)) != expected):
            raise ValueError('Installation file changed during verification.')


def read(path, limit=MAX_MANIFEST):
    before = plain(path)
    if before.st_size > limit:
        raise ValueError('Installation metadata exceeds its budget.')
    with _snapshot_reader(path, before) as stream:
        raw = stream.read(limit + 1)
    if len(raw) != before.st_size:
        raise ValueError('Installation file changed during reading.')
    return raw


def sha(path):
    with _snapshot_reader(path, plain(path)) as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, raw):
    plain(path.parent, directory=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if os.path.lexists(path):
            plain(path)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def inventory(root, *, exclude_top=()):
    plain(root, directory=True)
    files, directories, folded = {}, [], set()
    for directory, dirs, names in os.walk(root, followlinks=False):
        if Path(directory) == root:
            for name in exclude_top:
                if name in dirs:
                    plain(root / name, directory=True)
                    dirs.remove(name)
        for name in sorted(dirs):
            child = Path(directory) / name
            plain(child, directory=True)
            text = child.relative_to(root).as_posix()
            relative(text)
            key = verifier._path_key(text)
            if key in folded:
                raise ValueError('Ambiguous installation paths.')
            if len(folded) >= MAX_PATHS:
                raise ValueError('Installation inventory exceeds its path budget.')
            folded.add(key)
            directories.append(text)
        for name in sorted(names):
            child = Path(directory) / name
            text = child.relative_to(root).as_posix()
            relative(text)
            key = verifier._path_key(text)
            if key in folded:
                raise ValueError('Ambiguous installation paths.')
            if len(folded) >= MAX_PATHS:
                raise ValueError('Installation inventory exceeds its path budget.')
            folded.add(key)
            if len(files) >= MAX_FILES:
                raise ValueError('Installation inventory exceeds its entry budget.')
            files[text] = sha(child)
    return files, sorted(directories)


def bundle(root, expected, *, allow_installed=False):
    raw = read(root / 'bundle-manifest.json')
    if hashlib.sha256(raw).hexdigest() != digest(expected):
        raise ValueError('The bundle differs from this installer identity.')
    document = verifier._manifest(root, raw)
    if document.get('bundled_python') is not True or document.get('bundled_launcher') is not True:
        raise ValueError('Standard installation requires the existing complete Python/native launcher bundle.')
    if not re.fullmatch('[0-9a-f]{40}', str(document.get('source_commit', ''))):
        raise ValueError('Standard installation requires an exact source commit.')
    expected_files = dict(document['files'], **{'bundle-manifest.json': expected})
    for name, checksum in expected_files.items():
        relative(name)
        digest(checksum)
    actual, _ = inventory(root, exclude_top=('.venv',) if allow_installed else ())
    if actual != expected_files:
        raise ValueError('The pristine bundle contains missing, changed, or undeclared files.')
    verifier.verify(root, manifest_bytes=raw)
    return document


def marker(root):
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.read_string(read(root / MARKER, 8192).decode('utf-8'))
    if parser.sections() != ['installation'] or parser.defaults():
        raise ValueError('Invalid managed installation identity.')
    values = dict(parser['installation'])
    if set(values) != {'schema', 'product', 'state', 'bundle_sha256', 'setup_sha256', 'owner_sha256'} or values['schema'] != '1' or values['product'] != PRODUCT or values['state'] not in ('preparing', 'complete', 'updating', 'uninstalled'):
        raise ValueError('Invalid managed installation identity.')
    for name in ('bundle_sha256', 'setup_sha256', 'owner_sha256'):
        digest(values[name])
    return values


def set_marker(root, state, bundle_hash, setup_hash, owner_hash='0' * 64):
    text = '[installation]\n' + ''.join(f'{key}={value}\n' for key, value in dict(schema='1', product=PRODUCT, state=state, bundle_sha256=digest(bundle_hash), setup_sha256=digest(setup_hash), owner_sha256=digest(owner_hash)).items())
    write(root / MARKER, text.encode('utf-8'))


def _owned_document(raw, expected):
    value = verifier._decode_metadata(raw)
    if (type(value) is not dict
            or set(value) != {'schema', 'product', 'bundle_sha256', 'files', 'directories', 'maintenance'}
            or type(value['schema']) is not int or value['schema'] != 1
            or value['product'] != PRODUCT or value['bundle_sha256'] != expected):
        raise ValueError('Invalid owned-file manifest.')
    if type(value['files']) is not dict or not value['files'] or len(value['files']) > MAX_FILES or type(value['directories']) is not list or type(value['maintenance']) is not dict:
        raise ValueError('Invalid owned-file inventory.')
    if len(value['files']) + len(value['directories']) > MAX_PATHS:
        raise ValueError('Owned-file inventory exceeds its path budget.')
    seen, prefixes = set(), {}
    for name in (*value['files'], *value['directories']):
        path = relative(name)
        key = verifier._path_key(name)
        if key in seen:
            raise ValueError('Ambiguous owned-file inventory.')
        seen.add(key)
        # A missing explicit directory cannot hide an alias in a file's parent,
        # or allow that same parent to be selected as an owned regular file.
        for index in range(1, len(path.parts) + 1):
            spelling = '/'.join(path.parts[:index])
            entry = (spelling, name in value['files'] and index == len(path.parts))
            folded = verifier._path_key(spelling)
            if folded not in prefixes and len(prefixes) >= MAX_PATHS:
                raise ValueError('Owned-file inventory exceeds its path budget.')
            if prefixes.setdefault(folded, entry) != entry:
                raise ValueError('Ambiguous owned-file parent or file/directory collision.')
    # inventory() has always emitted the complete sorted directory list. Keep
    # that existing receipt contract, including empty directories and the owned
    # bundle-manifest.json file, before repair/uninstall/recovery can move bytes.
    required_directories = {spelling for spelling, is_file in prefixes.values() if not is_file}
    if (set(value['directories']) != required_directories
            or value['directories'] != sorted(value['directories'])):
        raise ValueError('Owned-file directory inventory is incomplete or unordered.')
    for checksum in value['files'].values():
        digest(checksum)
    # The wrapper has a fixed set of files; supplied JSON cannot own arbitrary
    # files elsewhere in the program folder or in a research-data directory.
    if set(value['maintenance']) not in (set(MAINTENANCE), set(LEGACY_MAINTENANCE)):
        raise ValueError('Invalid installer maintenance inventory.')
    for checksum in value['maintenance'].values():
        digest(checksum)
    return value


def owned(root, expected, setup_hash, *, allow_updating=False):
    info = marker(root)
    if info['bundle_sha256'] != digest(expected) or info['setup_sha256'] != digest(setup_hash):
        raise ValueError('Use the matching setup for this installation; this is not an upgrade service.')
    if info['state'] != 'complete' and not (allow_updating and info['state'] == 'updating'):
        raise ValueError('The installation has not completed; retain it and run the matching setup for recovery.')
    raw = read(root / OWNER)
    if hashlib.sha256(raw).hexdigest() != info['owner_sha256']:
        raise ValueError('The owned-file manifest changed. No files were removed.')
    value = _owned_document(raw, expected)
    for name, checksum in value['maintenance'].items():
        if sha(root / 'maintenance' / name) != digest(checksum):
            raise ValueError('The maintenance tools changed. Use the original verified setup.')
    if value['maintenance']['ResonanceSetup.exe'] != setup_hash:
        raise ValueError('The cached setup identity changed.')
    return value


def location(root):
    root = Path(root).absolute()
    if '..' in root.parts or root == Path(root.anchor) or root.name in ('.', '..'):
        raise ValueError('Choose a new local program folder.')
    if os.name == 'nt' and (not root.drive or root.drive.startswith('\\')):
        raise ValueError('Use a local per-user Windows drive folder.')
    parent = root.parent
    while not os.path.lexists(parent):
        parent = parent.parent
    plain(parent, directory=True)
    local = os.environ.get('LOCALAPPDATA')
    if local:
        data = (Path(local) / 'Universal Research Library').absolute()
        if root == data or root in data.parents or data in root.parents:
            raise ValueError('The program and research-data directories must be separate.')
    return root


def preflight(root, expected, setup_hash):
    """Reserve only a fresh folder; an existing folder needs our exact receipt."""
    root = location(root)
    if not root.exists():
        root.mkdir(parents=True)
    plain(root, directory=True)
    if not os.path.lexists(root / MARKER):
        if any(root.iterdir()):
            raise ValueError('This folder contains unowned files. Choose a new program folder.')
        # Atomic exclusive creation prevents two first installs claiming a
        # preexisting directory. The persistent file is never replaced/deleted.
        with (root / lease_module.LEASE).open('xb'):
            pass
        set_marker(root, 'preparing', expected, setup_hash)
    else:
        info = marker(root)
        if info['bundle_sha256'] != digest(expected) or info['setup_sha256'] != digest(setup_hash):
            raise ValueError('This program folder belongs to a different installation identity.')
        plain(root / lease_module.LEASE)
    return root


def _bootstrap(program):
    if os.name != 'nt':
        raise RuntimeError('Actual offline installation requires Windows; source tests use an explicit synthetic runner.')
    environment = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'PIP_'))}
    environment.update(PIP_NO_INDEX='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    # These unchanged helpers use one private Job from native process creation,
    # including pip/ensurepip descendants and constructor failures.
    process_api = _process_api()
    command = [str(program / 'runtime/python.exe'), '-I', '-B', '-X', 'utf8',
               str(program / 'install_windows.py')]
    # Never leave PIPE output unread while waiting for a verbose offline pip
    # process. The shared owner duplicates this writable regular binary file.
    with tempfile.TemporaryFile(mode='w+b') as output:
        try:
            child = process_api.JobProcess(command, cwd=program, env=environment,
                stdin_pipe=False, stdout=output, stderr=output)
        except process_api.AudioCleanupPending as error:
            _wait_for_cleanup(error.cleanup_owner)
            raise
        try:
            result = child.wait(timeout=1800)
            if result:
                raise subprocess.CalledProcessError(result, command)
        finally:
            # This can wait through native cleanup failures. No rollback,
            # rename or exclusive lease release is safe before it finishes.
            _close_owned_process(child, process_api)


def check(root, expected, setup_hash, *, owner=None):
    root = location(root)
    with installation_lease(root, exclusive=True, owner=owner):
        info = marker(root)
        if info['bundle_sha256'] != expected or info['setup_sha256'] != setup_hash:
            raise ValueError('This folder belongs to a different installation identity.')
        if info['state'] == 'complete':
            owned(root, expected, setup_hash)
        else:
            allowed = {MARKER, lease_module.LEASE, 'maintenance', 'unins000.exe', 'unins000.dat', 'unins000.msg'}
            if any(p.name not in allowed for p in root.iterdir()):
                raise ValueError('Unowned or incomplete files were retained. Choose a new program folder.')
            maintenance = root / 'maintenance'
            if maintenance.exists():
                for path in maintenance.iterdir():
                    if path.name == 'ResonanceSetup.exe':
                        expected_file = setup_hash
                    elif path.name in HELPERS:
                        expected_file = sha(HELPERS[path.name])
                    else:
                        raise ValueError('The maintenance folder contains an unowned file.')
                    if sha(path) != expected_file:
                        raise ValueError('A retained maintenance file changed; it will not be overwritten.')
    return {'status': 'PASS', 'operation': 'check'}


def install(payload, root, expected, setup_hash, *, owner=None, runner=_bootstrap, setup_source=None):
    bundle(payload, expected)
    root = preflight(root, expected, setup_hash)
    with installation_lease(root, exclusive=True, owner=owner):
        info = marker(root)
        if info['state'] == 'complete':
            owned(root, expected, setup_hash)  # Metadata must be trustworthy; changed app files are retained.
        elif any(p.name not in {MARKER, lease_module.LEASE, 'maintenance', 'unins000.exe', 'unins000.dat', 'unins000.msg'} for p in root.iterdir()):
            raise ValueError('An incomplete installation contains retained files. Preserve it and choose a new program folder.')
        if setup_source is not None:
            sources = dict(HELPERS, **{'ResonanceSetup.exe': Path(setup_source)})
            source_hashes = {name: sha(source) for name, source in sources.items()}
            if source_hashes['ResonanceSetup.exe'] != setup_hash:
                raise ValueError('The setup source changed before caching.')
            tools = root / 'maintenance'
            tools.mkdir(exist_ok=True)
            plain(tools, directory=True)
            if any(path.name not in sources for path in tools.iterdir()):
                raise ValueError('The maintenance folder contains an unowned file.')
            for name, source in sources.items():
                source_hash = source_hashes[name]
                destination = tools / name
                if os.path.lexists(destination):
                    if sha(destination) != source_hash:
                        raise ValueError('An existing maintenance file will not be overwritten.')
                else:
                    with source.open('rb') as incoming, destination.open('xb') as outgoing:
                        shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
                        outgoing.flush()
                        os.fsync(outgoing.fileno())
                    if sha(destination) != source_hash:
                        raise ValueError('A cached maintenance file changed during copying.')
        program = root / 'app'
        stage = root / ('staging-' + uuid.uuid4().hex)
        recovery = None
        previous_receipts = {}
        previous_moved = new_published = False
        shutil.copytree(payload, stage, symlinks=False)
        bundle(stage, expected)
        if os.path.lexists(program):
            plain(program, directory=True)
            for name in (OWNER, MARKER):
                if os.path.lexists(root / name):
                    previous_receipts[name] = read(root / name)
        try:
            if os.path.lexists(program):
                recovery = root.parent / (root.name + '-recovery-' + uuid.uuid4().hex)
                recovery.mkdir(exist_ok=False)
                # Allocate recovery receipts while the original application is
                # still in place. A failed copy must not depend on moving it
                # back, or allocating replacement metadata, to stay usable.
                for name in previous_receipts:
                    shutil.copyfile(root / name, recovery / name)
                # All unknown/modified files travel with this directory, never
                # into a delete list. Later failures restore the whole tree.
                program.rename(recovery / 'app')
                previous_moved = True
            stage.rename(program)
            new_published = True
            runner(program)
            if not (program / '.venv/.installation-complete').is_file():
                raise ValueError('The existing offline installer did not publish completion.')
            verifier.verify(program)
            files, directories = inventory(program)
            maintenance = {name: sha(root / 'maintenance' / name) for name in MAINTENANCE}
            if maintenance['ResonanceSetup.exe'] != setup_hash:
                raise ValueError('Cached setup changed before completion.')
            record = dict(schema=1, product=PRODUCT, bundle_sha256=expected, files=files,
                          directories=directories, maintenance=maintenance)
            raw = (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')
            if len(raw) > MAX_MANIFEST:
                raise ValueError('Owned-file receipt exceeds its budget.')
            write(root / OWNER, raw)
            set_marker(root, 'complete', expected, setup_hash, hashlib.sha256(raw).hexdigest())
        except BaseException:
            if new_published and program.exists():
                failed = root.parent / (root.name + '-incomplete-' + uuid.uuid4().hex)
                program.rename(failed)
            if previous_moved:
                (recovery / 'app').rename(program)
                for name, original in previous_receipts.items():
                    current = root / name
                    # Pre-bootstrap errors never changed these files. Avoid a
                    # needless new write when the original failure was ENOSPC.
                    if os.path.lexists(current) and read(current) == original:
                        continue
                    retained = recovery / name
                    if os.path.lexists(retained) and read(retained) == original:
                        if os.path.lexists(current):
                            plain(current)
                        os.replace(retained, current)
                    else:
                        write(current, original)
            raise
        return {'status': 'PASS', 'operation': 'repair' if recovery else 'install',
                'bundle_sha256': expected, 'retained_previous': recovery.name if recovery else None,
                'user_data_modified': False}


def uninstall(root, expected, setup_hash, *, owner=None):
    root = location(root)
    with installation_lease(root, exclusive=True, owner=owner):
        record = owned(root, expected, setup_hash)
        program = root / 'app'
        current, directories = inventory(program)
        if current != record['files'] or directories != record['directories']:
            raise ValueError('Program files were changed or unowned files were added. Run Repair to retain them before uninstalling.')
        for name, checksum in record['files'].items():
            path = program.joinpath(*relative(name).parts)
            if sha(path) != checksum:
                raise ValueError('An owned file changed before removal; remaining files were retained.')
            path.unlink()
        for name in sorted(record['directories'], key=lambda s: (s.count('/'), s), reverse=True):
            program.joinpath(*relative(name).parts).rmdir()
        program.rmdir()
        # Only fixed metadata that was verified above is changed. Inno removes
        # its own checked maintenance files, shortcuts and uninstall record.
        (root / OWNER).unlink()
        set_marker(root, 'uninstalled', expected, setup_hash)
        return {'status': 'PASS', 'operation': 'uninstall', 'bundle_sha256': expected,
                'user_data_modified': False, 'coordination_receipt_retained': True}


def _upgrade_proof(root, expected, setup_hash, proof_file, proof_sha256):
    root = location(root)
    raw = read(Path(proof_file), upgrade_protocol.MAX_PROOF)
    proof = upgrade_protocol.decode_proof(raw, proof_sha256)
    upgrade_protocol.require_binding(proof, root, expected, setup_hash)
    previous = upgrade_protocol.previous_path(proof)
    plain(previous, directory=True)
    if Path(proof_file).absolute() != previous / upgrade_protocol.PROOF_FILE:
        raise ValueError('The captured upgrade proof is outside its retained transaction.')
    old = marker(previous)
    if old['state'] != 'complete' or any(old[key] != value for key, value in proof['old'].items()):
        raise ValueError('The retained original installation differs from the upgrade approval.')
    if sha(previous / OWNER) != old['owner_sha256']:
        raise ValueError('The retained original ownership receipt changed.')
    return root, proof, previous


def upgrade_check(payload, root, expected, setup_hash, *, proof_file, proof_sha256,
                  owner, setup_source):
    if owner is None:
        raise ValueError('A managed update requires its actual exclusive maintenance lease.')
    root, proof, previous = _upgrade_proof(root, expected, setup_hash, proof_file, proof_sha256)
    with installation_lease(root, exclusive=True, owner=owner):
        current = marker(root)
        if current['state'] != 'complete' or any(current[key] != value for key, value in proof['old'].items()):
            raise ValueError('The installation changed after the reviewed update selection.')
        old = owned(root, current['bundle_sha256'], current['setup_sha256'])
        if inventory(root / 'app') != (old['files'], old['directories']):
            raise ValueError('Changed or foreign program files need reviewed Repair before updating.')
        document = bundle(payload, expected)
        if document['source_commit'] != proof['new']['source_commit'] or sha(Path(setup_source)) != setup_hash:
            raise ValueError('The proposed setup or source differs from the captured update.')
        if any(os.path.lexists(previous / name) for name in ('app', 'maintenance')):
            raise ValueError('Recover the already started managed update before another attempt.')
    return {'status': 'PASS', 'operation': 'upgrade-check'}


def upgrade(payload, root, expected, setup_hash, *, proof_file, proof_sha256, owner,
            setup_source, runner=_bootstrap):
    """Fixed Setup-B operation; the trusted outer transaction owns recovery.

    Ordinary install/repair still require the same setup identity. This path
    never commits the protected update anchor or clears the pending marker.
    The outer owner retains the exact native lease through Inno registration,
    health verification and commit, and can restore the complete original.
    """
    root, proof, previous = _upgrade_proof(root, expected, setup_hash, proof_file, proof_sha256)
    with installation_lease(root, exclusive=True, owner=owner):
        upgrade_check(payload, root, expected, setup_hash, proof_file=proof_file,
            proof_sha256=proof_sha256, owner=owner, setup_source=setup_source)
        stage = root / ('staging-upgrade-' + proof['transaction'])
        if os.path.lexists(stage):
            raise ValueError('Managed update staging already exists; recover it explicitly.')
        shutil.copytree(payload, stage, symlinks=False)
        bundle(stage, expected)
        # Until the outer protected commit, even a complete B environment is
        # deliberately unavailable to normal application entrypoints.
        set_marker(root, 'updating', expected, setup_hash)
        (root / 'app').rename(previous / 'app')
        (root / 'maintenance').rename(previous / 'maintenance')
        tools = root / 'maintenance'
        tools.mkdir()
        sources = dict(HELPERS, **{'ResonanceSetup.exe': Path(setup_source)})
        hashes = {name: sha(path) for name, path in sources.items()}
        if hashes['ResonanceSetup.exe'] != setup_hash:
            raise ValueError('The authenticated setup changed before caching.')
        for name, source in sources.items():
            with source.open('rb') as incoming, (tools / name).open('xb') as output:
                shutil.copyfileobj(incoming, output, 1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            if sha(tools / name) != hashes[name]:
                raise ValueError('A managed update helper changed during caching.')
        stage.rename(root / 'app')
        runner(root / 'app')
        if not (root / 'app/.venv/.installation-complete').is_file():
            raise ValueError('The new offline environment did not publish completion.')
        verifier.verify(root / 'app')
        files, directories = inventory(root / 'app')
        actual_helpers = {name: sha(tools / name) for name in MAINTENANCE}
        if actual_helpers != hashes:
            raise ValueError('Managed update helpers changed during bootstrap.')
        record = dict(schema=1, product=PRODUCT, bundle_sha256=expected,
                      files=files, directories=directories, maintenance=actual_helpers)
        raw = (json.dumps(record, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':')) + '\n').encode('utf-8')
        if len(raw) > MAX_MANIFEST:
            raise ValueError('New managed ownership receipt exceeds its byte budget.')
        write(root / OWNER, raw)
        set_marker(root, 'updating', expected, setup_hash, hashlib.sha256(raw).hexdigest())
    return {'status': 'PASS', 'operation': 'upgrade-staged', 'transaction': proof['transaction'],
            'bundle_sha256': expected, 'protected_commit': False, 'user_data_modified': False}


def finish_upgrade(root, *, proof_file, proof_sha256, owner):
    if owner is None:
        raise ValueError('Managed recovery requires its actual exclusive maintenance lease.')
    raw = read(Path(proof_file), upgrade_protocol.MAX_PROOF)
    proof = upgrade_protocol.decode_proof(raw, proof_sha256)
    root, proof, _ = _upgrade_proof(root, proof['new']['bundle_sha256'],
        proof['new']['setup_sha256'], proof_file, proof_sha256)
    with installation_lease(root, exclusive=True, owner=owner):
        current = marker(root)
        record = owned(root, proof['new']['bundle_sha256'], proof['new']['setup_sha256'], allow_updating=True)
        if inventory(root / 'app') != (record['files'], record['directories']):
            raise ValueError('The new installed program changed before update commit.')
        set_marker(root, 'complete', current['bundle_sha256'], current['setup_sha256'], current['owner_sha256'])


def restore_upgrade(root, *, proof_file, proof_sha256, owner, restore_wrapper):
    """Restore A's exact files and wrapper before permitting ordinary launches."""
    if owner is None:
        raise ValueError('Managed recovery requires its actual exclusive maintenance lease.')
    raw = read(Path(proof_file), upgrade_protocol.MAX_PROOF)
    proof = upgrade_protocol.decode_proof(raw, proof_sha256)
    root, proof, previous = _upgrade_proof(root, proof['new']['bundle_sha256'],
        proof['new']['setup_sha256'], proof_file, proof_sha256)
    failed = upgrade_protocol.failed_path(proof)
    with installation_lease(root, exclusive=True, owner=owner):
        # Reject malformed retained ownership before moving either application.
        # Recovery and ordinary maintenance share the same receipt contract.
        old_owner = read(previous / OWNER)
        if hashlib.sha256(old_owner).hexdigest() != proof['old']['owner_sha256']:
            raise ValueError('The retained original ownership receipt changed.')
        old = _owned_document(old_owner, proof['old']['bundle_sha256'])
        # Keep all replaced or partial B files; never recursively delete them.
        for name in ('app', 'maintenance'):
            retained = previous / name
            if os.path.lexists(retained):
                plain(retained, directory=True)
                if os.path.lexists(root / name):
                    plain(root / name, directory=True)
                    failed.mkdir(exist_ok=True)
                    plain(failed, directory=True)
                    if os.path.lexists(failed / name):
                        raise ValueError('Managed update recovery destination already exists.')
                    (root / name).rename(failed / name)
                retained.rename(root / name)
        if inventory(root / 'app') != (old['files'], old['directories']):
            raise ValueError('The retained original application changed; automatic recovery stopped.')
        for name, checksum in old['maintenance'].items():
            if sha(root / 'maintenance' / name) != checksum:
                raise ValueError('The retained original setup tools changed; automatic recovery stopped.')
        write(root / OWNER, old_owner)
        restore_wrapper()
        # Marker is last: failed wrapper restoration must leave launches blocked.
        write(root / MARKER, read(previous / MARKER, 8192))


class _PrivateSetupParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'Invalid setup arguments. Use --help for the supported options.\n')


def main(argv=None):
    parser = _PrivateSetupParser(prog='resonance-setup', description=__doc__)
    parser.add_argument('operation', choices=('preflight', 'check', 'install', 'uninstall', 'upgrade-check', 'upgrade'))
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--bundle-sha256', required=True)
    parser.add_argument('--setup-sha256', required=True)
    parser.add_argument('--payload', type=Path)
    parser.add_argument('--setup-source', type=Path)
    parser.add_argument('--lease-owner', nargs=2, type=int)
    parser.add_argument('--upgrade-proof', type=Path)
    parser.add_argument('--upgrade-proof-sha256')
    args = parser.parse_args(argv)
    if args.operation in ('upgrade-check', 'upgrade'):
        if any(value is None for value in (args.payload, args.setup_source,
                args.upgrade_proof, args.upgrade_proof_sha256, args.lease_owner)):
            parser.error('Managed upgrade requires its complete captured identity and live lease.')
        callback = upgrade_check if args.operation == 'upgrade-check' else upgrade
        result = callback(args.payload, args.root, args.bundle_sha256, args.setup_sha256,
            proof_file=args.upgrade_proof, proof_sha256=args.upgrade_proof_sha256,
            owner=args.lease_owner, setup_source=args.setup_source)
    elif args.operation == 'preflight':
        preflight(args.root, args.bundle_sha256, args.setup_sha256)
        result = {'status': 'PASS', 'operation': 'preflight'}
    elif args.operation == 'install':
        if args.payload is None:
            parser.error('Install requires its captured payload.')
        result = install(args.payload, args.root, args.bundle_sha256, args.setup_sha256,
                         owner=args.lease_owner, setup_source=args.setup_source)
    elif args.operation == 'check':
        result = check(args.root, args.bundle_sha256, args.setup_sha256, owner=args.lease_owner)
    else:
        result = uninstall(args.root, args.bundle_sha256, args.setup_sha256, owner=args.lease_owner)
    print(json.dumps(result, sort_keys=True))
    return 0


# Only exact, reviewed public recovery advice may cross the CLI boundary.
# Never render arbitrary exception arguments, notes, paths or commands.
_CLI_PUBLIC_DIAGNOSTICS = frozenset((
    'Use the matching setup for this installation; this is not an upgrade service.',
    'The installation has not completed; retain it and run the matching setup for recovery.',
    'The owned-file manifest changed. No files were removed.',
    'The maintenance tools changed. Use the original verified setup.',
    'Choose a new local program folder.',
    'Use a local per-user Windows drive folder.',
    'The program and research-data directories must be separate.',
    'This folder contains unowned files. Choose a new program folder.',
    'Unowned or incomplete files were retained. Choose a new program folder.',
    'An incomplete installation contains retained files. Preserve it and choose a new program folder.',
    'Program files were changed or unowned files were added. Run Repair to retain them before uninstalling.',
    'Changed or foreign program files need reviewed Repair before updating.',
    'Recover the already started managed update before another attempt.',
    'Managed update staging already exists; recover it explicitly.',
    'The retained original application changed; automatic recovery stopped.',
    'The retained original setup tools changed; automatic recovery stopped.',
    'Installation is incomplete. Run Repair from the Resonance setup.',
    'Close Resonance and its running jobs before repairing or uninstalling.',
    'The managed installation has pending maintenance. Finish its reviewed recovery before opening the application.',
))


def _cli(argv=None):
    """Publish only fixed diagnostics; underlying exceptions stay local to the operation."""
    try:
        return main(argv)
    except KeyboardInterrupt:
        print('Resonance setup: Operation interrupted.', file=sys.stderr)
        return 130
    except Exception as error:
        if (type(error) in (ValueError, RuntimeError) and len(error.args) == 1
                and type(error.args[0]) is str and error.args[0] in _CLI_PUBLIC_DIAGNOSTICS):
            message = error.args[0]
        elif isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
            message = 'Operation timed out.'
        elif isinstance(error, PermissionError):
            message = 'Access denied.'
        elif isinstance(error, FileExistsError):
            message = 'Destination already exists.'
        elif isinstance(error, FileNotFoundError):
            message = 'Required file not found.'
        elif isinstance(error, subprocess.SubprocessError):
            message = 'Setup subprocess failed.'
        elif isinstance(error, OSError):
            message = 'File or system operation failed.'
        elif isinstance(error, ValueError):
            message = 'Setup input or integrity check failed.'
        else:
            message = 'Setup operation failed.'
        print('Resonance setup: ' + message, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(_cli())

"""Fixed dordiai native-child admission for an owned local worker family.

The selected installation is trusted software. This Python audit policy is
not a network sandbox for native DLLs or executables. The caller keeps the
existing owned process family and verifies the complete installation before
and after synthesis; native egress qualification uses the OS firewall.
"""
from __future__ import annotations

from pathlib import Path

from .model_manifest import ModelManifestError


def native_russian_policy(manifest, runtime, language, *, profile_asset=None):
    """Permit only the supplied worker's fixed PocketTTS pipe command."""
    if language not in {'en', 'ru'}:
        return None
    runtime = Path(runtime)
    executable = runtime / 'models/PocketTTS/ru/pocket-ru.exe'
    config = executable.parent / 'config.yaml'
    profiles = runtime / 'models/voices/native_profiles'
    names = tuple(path.relative_to(manifest.root).as_posix() for path in (executable, config))
    inventory = dict(manifest.files)
    if not all(name in inventory for name in names):
        if language == 'ru':
            raise ModelManifestError('The native Russian executable and configuration must be included in the reviewed installation.')
        return None
    for name in names:
        manifest.asset(name)
    result = {'executable_sha256': inventory[names[0]], 'config_sha256': inventory[names[1]]}
    if profile_asset is not None:
        from .dordiai_discovery import NATIVE_PROFILE_PROTOCOL, parse_native_profile
        import json
        # Use the same path grammar as the separately executed metadata helper.
        parse_native_profile(json.dumps({'protocol': NATIVE_PROFILE_PROTOCOL,
            'profile': 'path-validation', 'asset': profile_asset}).encode('utf-8'))
        selected = runtime.joinpath(*profile_asset.split('/'))
        name = selected.relative_to(manifest.root).as_posix()
        manifest.asset(name)
        profiles = selected.parent
        result.update(profile_asset=profile_asset, profile_sha256=inventory[name])
    manifest.directory(profiles.relative_to(manifest.root).as_posix())
    return result


# The installed dordiai interpreter does not import the host application. Pass
# this fixed source with -I -B; the only optional input is two manifest hashes.
# Worker/model/profile paths and the child argument vector are derived here,
# never supplied by a book, transcript, voice name, scene or model response.
OFFLINE_BOOTSTRAP = r'''
import hashlib, json, os, pathlib, re, runpy, stat, subprocess, sys
native = None
if len(sys.argv) > 1 and sys.argv[1] == '--carr-native-russian':
    native = json.loads(sys.argv[2])
    del sys.argv[1:3]
    required = {'executable_sha256', 'config_sha256'}
    managed = {'profile_asset', 'profile_sha256'}
    if (type(native) is not dict or set(native) not in (required, required | managed)
            or any(type(native[key]) is not str or re.fullmatch('[0-9a-f]{64}', native[key]) is None
                   for key in required | ({'profile_sha256'} if managed <= set(native) else set()))):
        raise PermissionError('Invalid native voice admission.')
    if 'profile_asset' in native:
        asset = native['profile_asset']
        if type(asset) is not str or not asset or len(asset) > 4096:
            raise PermissionError('Invalid selected native voice resource.')
        relative = pathlib.PurePosixPath(asset)
        if (relative.is_absolute() or len(relative.parts) < 3
                or relative.parts[:2] != ('models', 'voices')
                or '..' in relative.parts or '\\' in asset or ':' in asset
                or relative.as_posix() != asset or any(ord(char) < 32 for char in asset)):
            raise PermissionError('Invalid selected native voice resource.')
worker = pathlib.Path(sys.argv[1])
if not worker.is_absolute() or worker.resolve(strict=True) != worker:
    raise PermissionError('Choose an ordinary absolute local worker.')
runtime = worker.parent
model = runtime / 'models/PocketTTS/ru'
executable = model / 'pocket-ru.exe'
config = model / 'config.yaml'
profile_asset = (runtime.joinpath(*native['profile_asset'].split('/'))
                 if native is not None and 'profile_asset' in native else None)
profiles = profile_asset.parent if profile_asset is not None else runtime / 'models/voices/native_profiles'
command = [str(executable), 'serve-pipe', '--config', str(config), '--profiles', str(profiles)]

def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)

def ordinary(path, directory=False):
    for current in (path, *path.parents):
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise PermissionError('Redirected native voice resource.')
    info = path.lstat()
    wanted = stat.S_ISDIR if directory else stat.S_ISREG
    if (not wanted(info.st_mode) or (not directory and info.st_nlink != 1)
            or path.resolve(strict=True) != path):
        raise PermissionError('Invalid native voice resource identity.')
    return info

def checked_hash(path, expected, budget):
    before = ordinary(path)
    if before.st_size > budget:
        raise PermissionError('Native voice resource exceeds its byte budget.')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, 'rb') as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise PermissionError('Native voice resource changed before reading.')
        digest = hashlib.sha256()
        total = 0
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > budget:
                raise PermissionError('Native voice resource exceeded its byte budget.')
            digest.update(block)
        after = os.fstat(stream.fileno())
    if (identity(after) != identity(before) or identity(path.lstat()) != identity(before)
            or total != before.st_size or digest.hexdigest() != expected):
        raise PermissionError('Native voice resource checksum or identity changed.')

def allow_native(args):
    if native is None or len(args) != 4:
        return False
    selected, arguments, cwd, environment = args
    if selected not in (None, str(executable)) or environment is not None:
        return False
    if cwd is None or os.fspath(cwd) != str(model):
        return False
    if os.name == 'nt':
        if type(arguments) is not str or arguments != subprocess.list2cmdline(command):
            return False
    elif type(arguments) not in (list, tuple) or list(arguments) != command:
        return False
    ordinary(model, directory=True)
    ordinary(profiles, directory=True)
    checked_hash(executable, native['executable_sha256'], 512 * 1024 * 1024)
    checked_hash(config, native['config_sha256'], 4 * 1024 * 1024)
    if profile_asset is not None:
        checked_hash(profile_asset, native['profile_sha256'], 256 * 1024 * 1024)
    return True

def offline_audit(event, args):
    if event == 'subprocess.Popen':
        if allow_native(args):
            return
        raise PermissionError('Only the exact reviewed native voice pipe command is allowed.')
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'socket.sendmsg', 'urllib.Request', 'os.system',
                 'os.posix_spawn', 'os.exec', 'os.spawn', 'os.startfile', 'os.startfile/2'}:
        raise PermissionError('The local dordiai-voices worker denies network and unrelated process execution.')
sys.addaudithook(offline_audit)
sys.path.insert(0, str(worker.parent))
sys.argv = sys.argv[1:]
runpy.run_path(str(worker), run_name='__main__')
'''

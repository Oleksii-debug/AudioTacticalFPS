"""Fixed client for the selected runtime's public, data-only package API.

The optional installed runtime supplies voice_packages/voice_assets/voice_policy.
Its complete local-model manifest is admitted by the parent before and after
this owned child. This file contains no acoustic implementation or model fetch.
"""
from __future__ import annotations

from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import stat
import sys
import zipfile

PROTOCOL = 'carr.dordiai-packages.v1'
MAX_REQUEST_BYTES = 1024 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_PACKAGE_BYTES = 512 * 1024 * 1024
MAX_PACKAGE_FILES = 4096
ENGINES = frozenset(('holos', 'openvoice', 'omnivoice'))
HELPERS = ('voice_policy.py', 'voice_packages.py', 'voice_assets.py')


def _unique(items):
    value = {}
    for key, item in items:
        if key in value:
            raise ValueError('Duplicate package request field.')
        value[key] = item
    return value


def _decode(raw):
    def invalid(value):
        raise ValueError('Nonfinite package request number.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                      parse_constant=invalid)


def _path(value, *, directory=False, exists=True):
    if type(value) is not str or not value or '\x00' in value:
        raise ValueError('Expected an absolute local package path.')
    path = Path(value)
    if not path.is_absolute() or str(path).startswith(('\\\\', '//')):
        raise ValueError('Package paths must be absolute and local.')
    if any(part in ('.', '..') or ':' in part for part in path.parts[1:]):
        raise ValueError('Package paths cannot change meaning.')
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if item == path and not exists:
                continue
            raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Package paths cannot contain links or reparse points.')
    if path.resolve(strict=exists) != path:
        raise ValueError('Use the canonical local package path.')
    if exists:
        info = path.stat()
        if directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError('Expected a package directory.')
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Expected one ordinary package file.')
    return path


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _bounded_manifest(api, document):
    api.validate_manifest(document, max_bytes=MAX_PACKAGE_BYTES)
    if len(document['files']) > MAX_PACKAGE_FILES:
        raise ValueError('The prepared voice exceeds the package file allowance.')
    if document['engine'] != {'id': document['engine'].get('id'),
                              'compatibility_version': 1}:
        raise ValueError('Use the observed version-one voice adapter.')
    if document['engine']['id'] not in ENGINES:
        raise ValueError('Unsupported prepared-voice adapter.')
    return document



def _inspect(api, package):
    """Strictly admit the same public manifest before the upstream decoder."""
    before = _identity(package.stat())
    with package.open('rb') as incoming:
        if _identity(os.fstat(incoming.fileno())) != before:
            raise ValueError('The selected voice package changed before reading.')
        with zipfile.ZipFile(incoming) as archive:
            members = api.inspect_zip_members(archive, max_bytes=MAX_PACKAGE_BYTES)
            if len(members) > MAX_PACKAGE_FILES + 1:
                raise ValueError('The selected package exceeds its file allowance.')
            entry = members.get(api.MANIFEST_NAME)
            if entry is None or not 1 <= entry.file_size <= MAX_RESPONSE_BYTES:
                raise ValueError('Missing or oversized voice package manifest.')
            with archive.open(entry) as stream:
                raw = stream.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) != entry.file_size or len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError('The voice package manifest exceeds its allowance.')
            strict = _decode(raw)
            fields = {'format', 'format_version', 'id', 'name', 'version', 'engine',
                      'languages', 'styles', 'provenance', 'requires', 'files'}
            if type(strict) is not dict or set(strict) != fields:
                raise ValueError('Unsupported voice package manifest fields.')
            _bounded_manifest(api, strict)
            if (type(strict['provenance']) is not dict
                    or set(strict['provenance']) != {'source', 'license'}
                    or len(strict['languages']) > 135 or len(strict['styles']) > 16
                    or len(strict['requires']) > 64
                    or any(type(item) is not dict or set(item) != {'id', 'version'}
                           for item in strict['requires'])
                    or any(type(item) is not dict or set(item) != {'role', 'sha256', 'size_bytes'}
                           for item in strict['files'].values())):
                raise ValueError('Invalid strict voice package inventory.')
        if _identity(os.fstat(incoming.fileno())) != before:
            raise ValueError('The selected voice package changed while reading.')
    # The parent holds its private snapshot against writers for this call.
    actual = api.inspect_package(package, max_bytes=MAX_PACKAGE_BYTES)
    if actual != strict or _identity(package.stat()) != before:
        raise ValueError('The public package API returned a different manifest.')
    return strict


def _modules(runtime):
    runtime = _path(runtime, directory=True)
    sys.path.insert(0, str(runtime))
    result = {}
    for filename in HELPERS:
        name = filename[:-3]
        module = importlib.import_module(name)
        if Path(module.__file__).resolve(strict=True) != runtime / filename:
            raise ValueError('Package helper resolved outside the reviewed runtime.')
        result[name] = module
    return result['voice_packages'], result['voice_assets']


def dispatch(request):
    if (type(request) is not dict or set(request) !=
            {'protocol', 'operation', 'runtime', 'arguments'} or
            request['protocol'] != PROTOCOL or type(request['arguments']) is not dict):
        raise ValueError('Unsupported installed package request.')
    api, assets = _modules(request['runtime'])
    operation, arguments = request['operation'], request['arguments']
    expected = {
        'inspect': {'package'},
        'prepare': {'source', 'recipe', 'output'},
        'install': {'package', 'references', 'engine'},
        'activate': {'references', 'voice', 'version', 'engine'},
        'revoke': {'references', 'voice'},
        'delete': {'references', 'voice'},
    }
    if operation not in expected or set(arguments) != expected[operation]:
        raise ValueError('Unsupported installed package operation or arguments.')
    if operation == 'inspect':
        package = _path(arguments['package'])
        if package.stat().st_size > MAX_PACKAGE_BYTES:
            raise ValueError('The selected package exceeds its byte allowance.')
        document = _inspect(api, package)
        assets.validate_adapter(document)
        return {'protocol': PROTOCOL, 'operation': operation, 'manifest': document}
    if operation == 'prepare':
        source = _path(arguments['source'], directory=True)
        output = _path(arguments['output'], exists=False)
        if os.path.lexists(output):
            raise FileExistsError('The prepared package destination already exists.')
        recipe = arguments['recipe']
        fields = {'id', 'name', 'version', 'engine', 'languages', 'styles',
                  'provenance', 'requires', 'roles'}
        if type(recipe) is not dict or set(recipe) != fields or type(recipe['roles']) is not dict:
            raise ValueError('Use the fixed prepared-asset recipe.')
        if not 1 <= len(recipe['roles']) <= MAX_PACKAGE_FILES:
            raise ValueError('The prepared-asset inventory exceeds its allowance.')
        files, total = {}, 0
        for name, role in sorted(recipe['roles'].items()):
            api.validate_member_path(name)
            path = _path(str(source.joinpath(*name.split('/'))))
            if not path.is_relative_to(source):
                raise ValueError('The prepared asset left its source directory.')
            before = path.stat()
            digest, count = sha256(), 0
            with path.open('rb') as stream:
                held = os.fstat(stream.fileno())
                if (held.st_dev, held.st_ino) != (before.st_dev, before.st_ino):
                    raise ValueError('A prepared asset changed before reading.')
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    count += len(block)
                    total += len(block)
                    if total > MAX_PACKAGE_BYTES:
                        raise ValueError('Prepared assets exceed their byte allowance.')
                    digest.update(block)
                if _identity(os.fstat(stream.fileno())) != _identity(held):
                    raise ValueError('A prepared asset changed during reading.')
            if count != before.st_size or _identity(path.stat()) != _identity(before):
                raise ValueError('A prepared asset changed during preparation.')
            files[name] = {'role': role, 'sha256': digest.hexdigest(), 'size_bytes': count}
        document = _bounded_manifest(api, {
            'format': api.FORMAT, 'format_version': api.FORMAT_VERSION,
            **{key: recipe[key] for key in fields - {'roles'}}, 'files': files,
        })
        assets.validate_adapter(document)
        api.create_package(source, document, output)
        if _inspect(api, output) != document:
            raise ValueError('The prepared package differs from its recipe.')
        return {'protocol': PROTOCOL, 'operation': operation, 'manifest': document}
    references = _path(arguments['references'], directory=True)
    if operation in {'install', 'activate'}:
        engine = arguments['engine']
        if engine not in ENGINES:
            raise ValueError('Use an observed installed engine adapter.')
        if operation == 'install':
            package = _path(arguments['package'])
            if package.stat().st_size > MAX_PACKAGE_BYTES:
                raise ValueError('The selected package exceeds its byte allowance.')
            document = _inspect(api, package)
            assets.validate_adapter(document)
            if document['engine']['id'] != engine:
                raise ValueError('The selected package belongs to another adapter.')
            assets.install_voice_package(package, references, engine_id=engine)
        else:
            assets.activate_voice_version(references, arguments['voice'],
                                          arguments['version'], engine_id=engine)
            inventory = assets.discover_voices(references, engine_id=engine)
            document = inventory[arguments['voice']]
            document = {key: value for key, value in document.items() if key != 'directory'}
            _bounded_manifest(api, document)
        return {'protocol': PROTOCOL, 'operation': operation, 'manifest': document}
    voice = arguments['voice']
    api.require_voice_allowed(voice)
    if operation == 'revoke':
        api.uninstall_package(assets.package_root(references), voice, keep_files=True)
        assets.clear_cache()
    else:
        assets.uninstall_voice_package(references, voice)
    return {'protocol': PROTOCOL, 'operation': operation, 'voice': voice}


def _offline(event, arguments):
    if event in {'socket.__new__', 'socket.connect', 'socket.connect_ex',
                 'socket.bind', 'socket.getaddrinfo', 'socket.sendto',
                 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Voice package operations are local and data-only.')


def main():
    if len(sys.argv) != 3:
        raise ValueError('Choose one fixed package request and its reviewed digest.')
    request_path = _path(sys.argv[1])
    expected = sys.argv[2]
    if len(expected) != 64 or any(char not in '0123456789abcdef' for char in expected):
        raise ValueError('A package request requires an exact SHA-256.')
    before = _identity(request_path.stat())
    if before[2] > MAX_REQUEST_BYTES:
        raise ValueError('The package request exceeds its byte allowance.')
    with request_path.open('rb') as stream:
        if _identity(os.fstat(stream.fileno())) != before:
            raise ValueError('The package request changed before reading.')
        raw = stream.read(MAX_REQUEST_BYTES + 1)
        if _identity(os.fstat(stream.fileno())) != before:
            raise ValueError('The package request changed during reading.')
    if (len(raw) != before[2] or len(raw) > MAX_REQUEST_BYTES
            or sha256(raw).hexdigest() != expected
            or _identity(request_path.stat()) != before):
        raise ValueError('The package request differs from its reviewed bytes.')
    sys.addaudithook(_offline)
    result = dispatch(_decode(raw))
    encoded = json.dumps(result, ensure_ascii=True, sort_keys=True,
                         separators=(',', ':')).encode('ascii')
    if len(encoded) > MAX_RESPONSE_BYTES:
        raise ValueError('The package response exceeds its byte allowance.')
    sys.stdout.buffer.write(encoded)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Private paths, sample names and upstream diagnostics remain local.
        print('Voice package operation failed: ' + type(error).__name__, file=sys.stderr)
        raise SystemExit(1)

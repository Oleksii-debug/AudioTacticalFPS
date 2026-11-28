"""Fixed client for the reviewed, separately installed voice-package owner.

No model is loaded and no owner code or voice asset is distributed here. The
selected runtime executes its own pinned public package-maintenance functions.
This helper receives paths/identities only; a transfer passphrase never enters
the child. The host retains runtime/consent and process-family ownership.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
from pathlib import Path
import stat
import sys

PROTOCOL = 'carr-prepared-voice-maintenance/1'
MAX_REQUEST = 2 * 1024 * 1024
MAX_RESPONSE = 4 * 1024 * 1024
MAX_PACKAGE = 8 * 1024**3
OWNER_FILES = {
    'voice_packages.py': '9af25b73977fd91b8147fcb9abf90d6897122d77458e57131e2c1ece95794a20',
    'voice_assets.py': '27e8da00fbe4bc55314ff93e8362a9add21be0701d506f46fe2340e15ec6d153',
    'voice_policy.py': 'a4440452751b66ed7500b23031fc4590c57dc74e76bcc95fc452d4a79382887f',
}


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def _object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('Duplicate maintenance request field.')
        result[name] = value
    return result


def _local(value, *, directory=False, absent=False):
    if type(value) is not str or not value or len(value) > 4096:
        raise ValueError('A bounded explicit local path is required.')
    path = Path(value).absolute()
    if (str(path).startswith(('\\\\', '//')) or '\x00' in str(path)
            or any(':' in part for part in path.parts[1:])):
        raise ValueError('Network paths and alternate streams are refused.')
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Linked maintenance paths are refused.')
    if absent:
        if os.path.lexists(path):
            raise FileExistsError('The private package output already exists.')
        if not path.parent.is_dir():
            raise ValueError('The private output directory does not exist.')
    else:
        info = path.stat()
        if directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError('Expected a local directory.')
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Expected one ordinary local file.')
    return path.resolve(strict=not absent)


def _digest(path):
    result = hashlib.sha256()
    before = path.stat()
    if before.st_size > MAX_PACKAGE + MAX_REQUEST:
        raise ValueError('A selected file exceeds its byte budget.')
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    after = path.stat()
    if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
        raise ValueError('A selected owner module changed.')
    return result.hexdigest()


def _identity(document):
    return {'engine': document['engine']['id'], 'id': document['id'],
            'version': document['version'],
            'manifest_sha256': hashlib.sha256(_json_bytes(document)).hexdigest()}


def _owner(runtime):
    # The containing interpreter and complete installation are admitted by the
    # host; these exact public API bytes are additionally fixed by this client.
    for name, digest in OWNER_FILES.items():
        path = _local(str(runtime / name))
        if _digest(path) != digest:
            raise ValueError('The installed package API requires explicit compatibility review.')
    sys.path.insert(0, str(runtime))
    modules = {}
    for name in ('voice_policy', 'voice_packages', 'voice_assets'):
        module = importlib.import_module(name)
        if Path(module.__file__).resolve() != runtime / (name + '.py'):
            raise ValueError('A package API was imported from another installation.')
        modules[name] = module
    if modules['voice_assets']._packages is not modules['voice_packages']:
        raise ValueError('The asset adapter does not use the selected package owner.')
    return modules['voice_packages'], modules['voice_assets']


def perform(runtime, references, request):
    if type(request) is not dict or request.get('schema') != PROTOCOL:
        raise ValueError('Unsupported maintenance request.')
    action = request.get('action')
    fields = {
        'inspect': {'source'},
        'list': set(),
        'install': {'source', 'package'},
        'activate': {'package'},
        'deactivate': {'package'},
        'delete': {'package'},
        'export': {'package', 'output'},
    }
    if action not in fields or set(request) != {'schema', 'action'} | fields[action]:
        raise ValueError('Unknown maintenance operation or request field.')
    packages, assets = _owner(runtime)
    root = assets.package_root(references)
    if root != references / 'packages':
        raise ValueError('The selected owner uses an unexpected package store.')
    selected = request.get('package')
    if selected is not None:
        if (type(selected) is not dict
                or set(selected) != {'engine', 'id', 'version', 'manifest_sha256'}
                or selected['engine'] != 'holos'
                or type(selected['id']) is not str or not packages.IDENTIFIER.fullmatch(selected['id'])
                or type(selected['version']) is not str or not packages.VERSION.fullmatch(selected['version'])
                or type(selected['manifest_sha256']) is not str
                or not packages.DIGEST.fullmatch(selected['manifest_sha256'])):
            raise ValueError('Choose one exact prepared Holos package identity.')

    def checked(document):
        assets.validate_adapter(document)
        if document['engine']['id'] != 'holos' or len(document['files']) > 64:
            raise ValueError('This CARR route admits only prepared Holos profiles with at most 64 assets.')
        if selected is not None and _identity(document) != selected:
            raise ValueError('The prepared package changed after review.')
        return document

    def installed():
        # Read the selected version through the actual owner's public validator.
        directory = root / selected['id'] / selected['version']
        document = checked(packages.load_manifest(directory / packages.MANIFEST_NAME))
        packages.verify_assets(directory, document)
        return directory, document

    if action == 'inspect':
        document = checked(packages.inspect_package(_local(request['source']), max_bytes=MAX_PACKAGE))
        result = {'package': _identity(document), 'name': document['name'],
                  'languages': document['languages'], 'styles': document.get('styles', ['neutral'])}
    elif action == 'list':
        rows = packages.list_installed_packages(root) if root.exists() else []
        if len(rows) > 4096:
            raise ValueError('The installed package count exceeds the client budget.')
        result = {'packages': []}
        for row in rows:
            versions = packages.installed_versions(root, row['id'])
            if len(versions) > 4096:
                raise ValueError('The installed version count exceeds the client budget.')
            result['packages'].append({
                'id': row['id'], 'version': row['version'], 'name': row['name'],
                'state': row['status'], 'active': row['active'],
                'versions': [_identity(document) for document in versions],
            })
    elif action == 'install':
        source = _local(request['source'])
        checked(packages.inspect_package(source, max_bytes=MAX_PACKAGE))
        assets.install_voice_package(source, references, engine_id='holos')
        _, document = installed()
        result = {'package': _identity(document)}
    elif action == 'activate':
        installed()
        assets.activate_voice_version(references, selected['id'], selected['version'], engine_id='holos')
        result = {'package': selected}
    elif action in {'deactivate', 'delete'}:
        # Partial deletion deliberately remains retryable through the owner's
        # inactive index. No attempt is made to invent an asset reconstruction.
        index = packages._load_index(root)
        version = index['active'].get(selected['id'], index.get('inactive', {}).get(selected['id']))
        if version != selected['version']:
            raise ValueError('Cleanup no longer addresses the selected owned version.')
        packages.uninstall_package(root, selected['id'], keep_files=action == 'deactivate')
        result = {'package': selected}
    else:
        directory, document = installed()
        output = _local(request['output'], absent=True)
        packages.create_package(directory, document, output)
        checked(packages.inspect_package(output, max_bytes=MAX_PACKAGE))
        result = {'package': selected, 'archive_sha256': _digest(output), 'archive_bytes': output.stat().st_size}
    return {'schema': PROTOCOL, 'action': action, **result}


def main(argv):
    if len(argv) != 2:
        raise ValueError('Choose the exact installed owner and reference directory.')
    runtime = _local(argv[0], directory=True)
    references = _local(argv[1], directory=True)
    if references != runtime / 'models' / 'voices':
        raise ValueError('The reference directory does not belong to the selected owner.')
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise ValueError('Maintenance request exceeds its byte budget.')
    request = json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
    def offline(event, args):
        if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                     'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
            raise PermissionError('Package maintenance denies network and child-process execution.')
    sys.addaudithook(offline)
    response = _json_bytes(perform(runtime, references, request))
    if len(response) > MAX_RESPONSE:
        raise ValueError('Maintenance response exceeds its byte budget.')
    sys.stdout.buffer.write(response)
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception:
        # Private paths, labels and runtime diagnostics are not a public log.
        sys.stderr.write('Prepared voice maintenance failed; the host retains its disabled review state.\n')
        raise SystemExit(1)

"""Explicit local installation for the existing stress and spelling adapters.

Only fixed upstream files are downloaded after a reviewed plan is approved.
No package installer, downloaded code, dictionary or interpreter is executed.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import ssl
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request

from ..assistant.translation_setup import wheel_inventory
from ..audio.jobs import (atomic_json, checked_directory, publish_noreplace,
                          regular_file, verified_reader, _replacement_identity)
from ..audio.model_manifest import digest_file, local_path
from ..data_paths import guard_data_directory
from ..operations import ResourceBroker, ResourceRequest
from .language_assets import COMPONENTS

SCHEMA = 'carr-language-component/1'
MANIFEST = 'language-component.json'
HOSTS = frozenset(('www.python.org', 'files.pythonhosted.org', 'raw.githubusercontent.com'))
MAX_FILES = 1024


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('Language component setup was cancelled.')


def _component(kind):
    if type(kind) is not str or kind not in COMPONENTS:
        raise ValueError('Choose Ukrainian stress, Ukrainian spelling or English spelling.')
    return deepcopy(COMPONENTS[kind])


def plan(kind):
    component = _component(kind)
    if kind == 'uk-stress' and (sys.platform != 'win32'
            or platform.machine().casefold() not in ('amd64', 'x86_64')):
        raise ValueError('The reviewed Ukrainian stress runtime requires Windows x64.')
    files = component['files']
    return {'schema': SCHEMA, 'component': kind, 'label': component['label'],
            'licenses': component['licenses'], 'files': files,
            'download_budget_bytes': sum(row['max_bytes'] for row in files),
            'disk_allowance_bytes': sum(row['max_bytes'] + row.get('max_unpacked_bytes', 0)
                                        for row in files) + 1024 ** 2,
            'executes_downloaded_code': False}


def _url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None or parsed.fragment):
        raise ValueError('The component download redirected outside its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, target, *, cancelled, progress):
    _stop(cancelled)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_url(row['url']), headers={
        'User-Agent': 'Resonance-explicit-language-setup/1', 'Accept-Encoding': 'identity'})
    checked_directory(target.parent, create=True)
    deadline, checksum, count = time.monotonic() + 300, hashlib.sha256(), 0
    with target.open('xb') as output, opener.open(request, timeout=10) as response:
        _url(response.geturl())
        if response.status != 200 or response.headers.get('Content-Encoding') not in (None, 'identity'):
            raise ValueError('The component server did not return a complete unencoded file.')
        while True:
            _stop(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError('The language component download exceeded its time budget.')
            block = response.read1(min(1024 * 1024, row['max_bytes'] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row['max_bytes']:
                raise ValueError('The component download exceeded its byte allowance.')
            if shutil.disk_usage(target.parent).free < len(block) + 256 * 1024 ** 2:
                raise OSError('Language setup stopped to preserve free disk space.')
            checksum.update(block)
            output.write(block)
            progress(row['path'], count, row['max_bytes'])
        _stop(cancelled)
        if (not count or ('bytes' in row and count != row['bytes'])
                or checksum.hexdigest() != row['sha256']):
            raise ValueError('A component file differs from its fixed upstream identity.')
        output.flush()
        os.fsync(output.fileno())


def _file(path, *, maximum, cancelled):
    info = regular_file(local_path(path))
    if info.st_nlink != 1 or not 0 <= info.st_size <= maximum:
        raise ValueError('A language component file is linked or exceeds its byte allowance.')
    return info, digest_file(path, max_bytes=maximum, cancelled=cancelled)


def _archive(path, row, *, cancelled, extract=None):
    # The pinned digest, envelope and extraction share one held reader. The
    # reviewed source archive is never reopened between those operations.
    inventory = wheel_inventory(path, cancelled=cancelled, extract=extract,
        expected_sha256=row['sha256'], max_archive_bytes=row['max_bytes'],
        max_entries=512, max_unpacked=row['max_unpacked_bytes'])
    return {row['extract'] + '/' + name.removeprefix('site/'): value
            for name, value in inventory.items()}


def _expected_files(root, kind, *, cancelled, extract=False):
    expected = {}
    for row in _component(kind)['files']:
        _stop(cancelled)
        path = root / row['path']
        info, checksum = _file(path, maximum=row['max_bytes'], cancelled=cancelled)
        if (checksum != row['sha256'] or ('bytes' in row and info.st_size != row['bytes'])):
            raise ValueError('The language component differs from its pinned upstream input.')
        expected[row['path']] = checksum
        if 'extract' in row:
            entries = _archive(path, row, cancelled=cancelled,
                               extract=root / row['extract'] if extract else None)
            if set(expected) & set(entries):
                raise ValueError('Language component archives contain overlapping files.')
            expected.update(entries)
    if kind == 'uk-stress':
        from .ukrainian_stress import FILES, PACKAGE, NATIVE, NATIVE_SHA256
        prefix = '.venv-host/Lib/site-packages/'
        admitted = {prefix + PACKAGE + '/' + name: digest for name, digest in FILES.items()}
        admitted[prefix + NATIVE] = NATIVE_SHA256
        if any(expected.get(name) != digest for name, digest in admitted.items()):
            raise ValueError('The supplied stress packages do not match the existing KX-47 adapter.')
        if '.venv-host/Scripts/python.exe' not in expected:
            raise ValueError('The official stress interpreter is missing from its archive.')
    return expected


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('A language component manifest contains duplicate fields.')
        value[key] = item
    return value


def verify_component(root, kind, *, cancelled=lambda: False):
    """Derive authority from pinned archives/files, never from a local sidecar."""
    root = checked_directory(local_path(root))
    expected = _expected_files(root, kind, cancelled=cancelled)
    wanted = {'schema': SCHEMA, 'component': kind, 'files': expected}
    manifest = root / MANIFEST
    info, manifest_sha256 = _file(manifest, maximum=256 * 1024, cancelled=cancelled)
    with verified_reader(manifest) as stream:
        raw = stream.read(256 * 1024 + 1)
    if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise ValueError('The language component manifest changed during review.')
    if json.loads(raw, object_pairs_hook=_unique) != wanted:
        raise ValueError('The language component manifest differs from the fixed upstream contents.')
    observed, entries, total = set(), 0, 0
    for directory, names, files in os.walk(root, followlinks=False):
        _stop(cancelled)
        checked_directory(directory)
        entries += len(names) + len(files)
        if entries > MAX_FILES:
            raise ValueError('The language component exceeds its directory allowance.')
        for name in names:
            checked_directory(Path(directory) / name)
        for name in files:
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            if relative not in expected and relative != MANIFEST:
                raise ValueError('The language component contains an unlisted file.')
            actual, checksum = _file(path, maximum=64 * 1024 ** 2, cancelled=cancelled)
            if checksum != (manifest_sha256 if relative == MANIFEST else expected[relative]):
                raise ValueError('A language component file changed after setup.')
            observed.add(relative)
            total += actual.st_size
    if observed != set(expected) | {MANIFEST}:
        raise ValueError('The language component inventory is incomplete.')
    return {'component': kind, 'root': str(root), 'files': len(observed), 'bytes': total,
            'manifest_sha256': manifest_sha256}


def _library_guard(root, identity):
    checked_directory(root)
    current = regular_file(root / 'library.sqlite')
    if ((current.st_dev, current.st_ino) != identity or current.st_nlink != 1
            or os.path.lexists(root / '.restore-incomplete')):
        raise ValueError('The selected library changed during language component setup.')


def install(library_root, destination, approved_plan, *, approved=False,
            cancelled=lambda: False, progress=lambda *_: None):
    if approved is not True:
        raise PermissionError('Approve the selected language component and its fixed downloads first.')
    if type(approved_plan) is not dict or approved_plan != plan(approved_plan.get('component')):
        raise ValueError('The selected language component plan changed.')
    kind = approved_plan['component']
    _stop(cancelled)
    library = checked_directory(guard_data_directory(Path(library_root)))
    database = regular_file(library / 'library.sqlite')
    identity = database.st_dev, database.st_ino
    _library_guard(library, identity)
    output = local_path(destination, must_exist=False)
    products = [Path(__file__).absolute().parents[2]]
    from ..native_runtime import _discover, _bundle_admission
    bundle = _discover()
    if bundle is not None:
        _, digest = _bundle_admission(bundle)
        if digest is not None:
            products.append(bundle)
    if (output.is_relative_to(library) or library.is_relative_to(output)
            or any(output.is_relative_to(product) or product.is_relative_to(output) for product in products)):
        raise ValueError('Choose a new component folder outside the library and application.')
    if os.path.lexists(output):
        raise FileExistsError('Choose a new component folder; existing files are never replaced.')
    parent = checked_directory(output.parent)
    parent_stat = parent.stat()
    parent_identity = parent_stat.st_dev, parent_stat.st_ino
    broker = ResourceBroker.for_app(library, cancelled=cancelled)
    request = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024 ** 2,
                              disk_bytes=approved_plan['disk_allowance_bytes'], disk_path=parent)
    with broker.reserve(request, operation_id='language-setup', cancelled=cancelled, timeout=0):
        stage = Path(tempfile.mkdtemp(prefix='.language-', dir=parent))
        owner = stage.stat()
        try:
            for row in approved_plan['files']:
                _download(row, stage / row['path'], cancelled=cancelled, progress=progress)
            files = _expected_files(stage, kind, cancelled=cancelled, extract=True)
            atomic_json(stage / MANIFEST, {'schema': SCHEMA, 'component': kind, 'files': files})
            verify_component(stage, kind, cancelled=cancelled)
            _library_guard(library, identity)
            _stop(cancelled)
            publish_noreplace(stage, output, cancelled=cancelled,
                expected_stage_identity=_replacement_identity(stage.stat()),
                expected_parent_identity=parent_identity)
            # Publication is complete. A later settings-write failure must not
            # remove these verified files or pretend that download failed.
            from ..preferences import remember_language_component
            try:
                remember_language_component(kind, output)
            except (OSError, ValueError, RuntimeError) as exc:
                raise RuntimeError(
                    f'The verified language component is installed at {output}. '
                    f'Its selection could not be saved; choose this path manually. {exc}') from exc
            return output
        finally:
            if os.path.lexists(stage):
                current, current_parent = stage.lstat(), checked_directory(parent).stat()
                if ((current.st_dev, current.st_ino) == (owner.st_dev, owner.st_ino)
                        and (current_parent.st_dev, current_parent.st_ino) == parent_identity
                        and stat.S_ISDIR(current.st_mode)):
                    shutil.rmtree(stage)

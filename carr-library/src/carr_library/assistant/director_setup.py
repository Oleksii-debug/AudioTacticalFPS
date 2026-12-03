"""Explicit, cancellable setup of the already qualified Qwen model on Windows.

Reuses the existing manifest, publication, resource and fixed-download contracts.
No installer, package manager, downloaded Python or model code is executed.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import ssl
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request
import zipfile

from ..audio.jobs import (checked_directory, publish_noreplace, _replacement_identity,
                          atomic_json, verified_reader)
from ..audio.model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path
from ..audio.paths import filename_component
from ..operations import ResourceBroker, ResourceRequest
from .director_assets import (MODEL_ID, MODEL_REPOSITORY, MODEL_REVISION, MODEL_FILES,
                              RUNTIME_REVISION, RUNTIME, NOTICE)

ENGINE = 'qwen-local'
DEFAULT_PORT = 18089
GIB = 1024 ** 3
MEMORY_BYTES = 8 * GIB
MAX_UNPACKED = 256 * 1024 ** 2
MAX_ARCHIVE_ENTRIES = 512
HOSTS = frozenset((
    'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
    'huggingface.co', 'cdn-lfs.huggingface.co', 'cdn-lfs.hf.co',
    'cdn-lfs-us-1.hf.co', 'cas-bridge.xethub.hf.co', 'us.aws.cdn.hf.co', 'eu.aws.cdn.hf.co',
))


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('Local director setup was cancelled.')


def _port(value):
    if type(value) is not int or not 1024 <= value <= 65535:
        raise ValueError('Choose a local director port from 1024 to 65535.')
    return value


def plan(port=DEFAULT_PORT):
    if sys.platform != 'win32' or platform.machine().casefold() not in ('amd64', 'x86_64'):
        raise ValueError('This reviewed local director runtime requires Windows x64.')
    files = [dict(RUNTIME)]
    files += [{'path': 'models/' + name, 'bytes': size, 'sha256': checksum,
               'url': 'https://huggingface.co/' + MODEL_REPOSITORY + '/resolve/' + MODEL_REVISION + '/' + name}
              for name, size, checksum in MODEL_FILES]
    return {'schema': 'carr-director-setup/1', 'model': MODEL_ID,
            'revision': MODEL_REVISION, 'runtime_revision': RUNTIME_REVISION,
            'license': 'Qwen: Apache-2.0; llama.cpp: MIT', 'port': _port(port),
            'download_bytes': sum(row['bytes'] for row in files),
            'disk_allowance_bytes': sum(row['bytes'] for row in files) + MAX_UNPACKED + 32 * 1024 ** 2,
            'memory_allowance_bytes': MEMORY_BYTES, 'files': files}


def _url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None or parsed.fragment):
        raise ValueError('The fixed model download redirected outside its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _download(record, destination, *, cancelled, progress):
    _stop(cancelled)
    _url(record['url'])
    destination = Path(destination)
    checked_directory(destination.parent, create=True)
    request = urllib.request.Request(record['url'],
        headers={'User-Agent': 'Resonance-owner-local-director/1', 'Accept-Encoding': 'identity'})
    deadline, count, checksum = time.monotonic() + 3600, 0, hashlib.sha256()
    with destination.open('xb') as output:
        with _opener().open(request, timeout=10) as response:
            _url(response.geturl())
            if response.status != 200 or response.headers.get('Content-Encoding') not in (None, 'identity'):
                raise ValueError('The model server did not return a complete unencoded file.')
            while True:
                _stop(cancelled)
                if time.monotonic() >= deadline:
                    raise TimeoutError('The local director download exceeded its time budget.')
                block = response.read1(min(1024 * 1024, record['bytes'] - count + 1))
                if not block:
                    break
                count += len(block)
                if count > record['bytes']:
                    raise ValueError('A model download exceeded its pinned byte count.')
                if shutil.disk_usage(destination.parent).free < len(block) + 256 * 1024 ** 2:
                    raise OSError('Local director setup stopped to preserve free disk space.')
                output.write(block)
                checksum.update(block)
                progress(record['path'], count, record['bytes'])
        _stop(cancelled)
        if count != record['bytes'] or checksum.hexdigest() != record['sha256']:
            raise ValueError('A local director download failed its exact size or SHA-256 check.')
        output.flush()
        os.fsync(output.fileno())


def archive_inventory(archive, *, extract=None, cancelled=lambda: False):
    """Retain every original ZIP file; reject aliases, links and unsafe names."""
    expected = RUNTIME
    files, seen, directories, total = {}, set(), set(), 0
    with ExitStack() as stack:
        source = stack.enter_context(verified_reader(archive))
        if os.fstat(source.fileno()).st_size != expected['bytes']:
            raise ValueError('The local director archive has another size.')
        checksum, count = hashlib.sha256(), 0
        while True:
            _stop(cancelled)
            block = source.read(min(1024 * 1024, expected['bytes'] - count + 1))
            if not block:
                break
            count += len(block)
            if count > expected['bytes']:
                raise ValueError('The local director archive changed beyond its byte budget.')
            checksum.update(block)
        if count != expected['bytes'] or checksum.hexdigest() != expected['sha256']:
            raise ValueError('The local director archive has another SHA-256.')
        source.seek(0)
        bundle = stack.enter_context(zipfile.ZipFile(source))
        rows = bundle.infolist()
        if not rows or len(rows) > MAX_ARCHIVE_ENTRIES:
            raise ValueError('The local director archive exceeds its entry budget.')
        normalized = []
        for row in rows:
            _stop(cancelled)
            name = row.orig_filename
            if (type(name) is not str or not name or '\\' in name or '\x00' in name
                    or name.startswith('/') or row.flag_bits & 1
                    or row.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError('The local director archive contains an unsupported member.')
            relative = PurePosixPath(name.rstrip('/'))
            if relative.as_posix() != name.rstrip('/') or not relative.parts:
                raise ValueError('The local director archive contains an ambiguous path.')
            for part in relative.parts:
                filename_component(part)
            key = relative.as_posix().casefold()
            if key in seen:
                raise ValueError('The local director archive repeats a Windows path.')
            seen.add(key)
            kind = stat.S_IFMT(row.external_attr >> 16)
            if row.is_dir():
                if kind not in (0, stat.S_IFDIR) or row.file_size != 0:
                    raise ValueError('The local director archive contains an invalid directory.')
                directories.add(key)
            elif kind not in (0, stat.S_IFREG) or row.file_size < 0:
                raise ValueError('The local director archive contains a link or special file.')
            else:
                total += row.file_size
                if total > MAX_UNPACKED:
                    raise ValueError('The local director archive exceeds its extracted byte budget.')
            normalized.append((row, relative, key))
        file_keys = {key for row, _, key in normalized if not row.is_dir()}
        for _, relative, _ in normalized:
            if any(parent.as_posix().casefold() in file_keys
                   for parent in relative.parents if parent != PurePosixPath('.')):
                raise ValueError('A local director file shadows another archive directory.')
        for row, relative, _ in normalized:
            if row.is_dir():
                continue
            target = None
            if extract is not None:
                target = Path(extract).joinpath(*relative.parts)
                checked_directory(target.parent, create=True)
            checksum, count = hashlib.sha256(), 0
            output = None
            try:
                if target is not None:
                    output = target.open('xb')
                with bundle.open(row) as stream:
                    while True:
                        _stop(cancelled)
                        block = stream.read(min(1024 * 1024, row.file_size - count + 1))
                        if not block:
                            break
                        count += len(block)
                        if count > row.file_size:
                            raise ValueError('The local director archive member exceeds its declared size.')
                        checksum.update(block)
                        if output is not None:
                            output.write(block)
                if count != row.file_size:
                    raise ValueError('The local director archive member is incomplete.')
                if output is not None:
                    output.flush()
                    os.fsync(output.fileno())
            finally:
                if output is not None:
                    output.close()
            files['runtime/' + relative.as_posix()] = checksum.hexdigest()
    servers = [name for name in files if PurePosixPath(name).name.casefold() == 'llama-server.exe']
    if len(servers) != 1:
        raise ValueError('The reviewed native archive must contain exactly one llama-server.exe.')
    return files, servers[0]


def review_parameters(manifest, *, cancelled=lambda: False):
    if sys.platform != 'win32' or platform.machine().casefold() not in ('amd64', 'x86_64'):
        raise ModelManifestError('This reviewed local director runtime requires Windows x64.')
    if (manifest.engine != ENGINE or manifest.model_id != MODEL_ID
            or manifest.revision != MODEL_REVISION or not manifest.trusted_weights):
        raise ModelManifestError('Choose the reviewed local Qwen director and exact model revision.')
    settings = manifest.settings
    if (set(settings) != {'protocol', 'port', 'server', 'runtime_revision'}
            or settings['protocol'] != 'carr-managed-director/1'
            or settings['runtime_revision'] != RUNTIME_REVISION):
        raise ModelManifestError('The local director settings differ from the reviewed native runtime.')
    _port(settings['port'])
    expected, server = archive_inventory(manifest.asset(RUNTIME['path']), cancelled=cancelled)
    expected[RUNTIME['path']] = RUNTIME['sha256']
    expected.update({'models/' + name: checksum for name, _, checksum in MODEL_FILES})
    expected['NOTICE.txt'] = hashlib.sha256(NOTICE.encode('utf-8')).hexdigest()
    if dict(manifest.files) != expected or settings['server'] != server:
        raise ModelManifestError('The local director inventory differs from its pinned inputs.')
    for name, size, _ in MODEL_FILES:
        if manifest.asset('models/' + name).stat().st_size != size:
            raise ModelManifestError('A local director model shard has another size.')
    _stop(cancelled)
    return {'port': settings['port'], 'server': str(manifest.asset(server)),
            'model': str(manifest.asset('models/' + MODEL_FILES[0][0]))}


def install(library_root, destination, approved_plan, *, approved=False,
            cancelled=lambda: False, progress=lambda *_: None):
    if approved is not True:
        raise PermissionError('Review and approve the local director download and license terms first.')
    if type(approved_plan) is not dict or approved_plan != plan(approved_plan.get('port')):
        raise ValueError('The local director download plan changed; review it again.')
    _stop(cancelled)
    library_root = checked_directory(library_root)
    output = local_path(destination, must_exist=False)
    products = [Path(__file__).absolute().parents[2]]
    from ..native_runtime import _discover, _bundle_admission
    bundle = _discover()
    if bundle is not None:
        _, outer_digest = _bundle_admission(bundle)
        if outer_digest is not None:
            products.append(bundle)
    if (output.is_relative_to(library_root) or library_root.is_relative_to(output)
            or any(output.is_relative_to(product) or product.is_relative_to(output)
                   for product in products)):
        raise ValueError('Choose a new model folder outside the library and application.')
    if os.path.lexists(output):
        raise FileExistsError('Choose a new model folder; existing files are never replaced.')
    parent = checked_directory(output.parent)
    parent_info = parent.stat()
    parent_identity = parent_info.st_dev, parent_info.st_ino
    broker = ResourceBroker.for_app(library_root, cancelled=cancelled)
    request = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024 ** 2,
                              disk_bytes=approved_plan['disk_allowance_bytes'], disk_path=parent)
    with broker.reserve(request, operation_id='director-setup', cancelled=cancelled, timeout=0):
        stage = Path(tempfile.mkdtemp(prefix='.director-', dir=parent))
        owner = stage.stat()
        try:
            for record in approved_plan['files']:
                _download(record, stage / record['path'], cancelled=cancelled, progress=progress)
            archive_inventory(stage / RUNTIME['path'], extract=stage / 'runtime', cancelled=cancelled)
            with (stage / 'NOTICE.txt').open('xb') as output_file:
                output_file.write(NOTICE.encode('utf-8'))
                output_file.flush()
                os.fsync(output_file.fileno())
            files = {}
            for path in stage.rglob('*'):
                _stop(cancelled)
                if path.is_file():
                    files[path.relative_to(stage).as_posix()] = digest_file(path, cancelled=cancelled)
            server = next(name for name in files if PurePosixPath(name).name.casefold() == 'llama-server.exe')
            atomic_json(stage / 'manifest.json', {
                'schema_version': 1, 'engine': ENGINE, 'model_id': MODEL_ID,
                'revision': MODEL_REVISION, 'license': 'Qwen: Apache-2.0; llama.cpp: MIT',
                'license_accepted': True, 'trusted_weights': True,
                'personal_noncommercial': False, 'files': files,
                'settings': {'port': approved_plan['port'], 'server': server,
                             'runtime_revision': RUNTIME_REVISION,
                             'protocol': 'carr-managed-director/1'}})
            manifest = LocalModelManifest.load(stage / 'manifest.json', engine=ENGINE)
            manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
            review_parameters(manifest, cancelled=cancelled)
            _stop(cancelled)
            publish_noreplace(stage, output, cancelled=cancelled,
                expected_stage_identity=_replacement_identity(stage.stat()), expected_parent_identity=parent_identity)
            return output / 'manifest.json'
        finally:
            if os.path.lexists(stage):
                current, current_parent = stage.lstat(), checked_directory(parent).stat()
                if ((current.st_dev, current.st_ino) == (owner.st_dev, owner.st_ino)
                        and (current_parent.st_dev, current_parent.st_ino) == parent_identity
                        and stat.S_ISDIR(current.st_mode)):
                    shutil.rmtree(stage)

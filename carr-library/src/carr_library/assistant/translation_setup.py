"""Explicit owner-local setup over the existing reviewed model manifest.

There is no network or execution at import time. Model and wheel downloads are
fixed by source, size and SHA-256; the full local inventory remains outside the
application and portable library. No package installer or model code is run.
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
import sysconfig
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request
import zipfile

from ..audio.jobs import (checked_directory, regular_file, publish_noreplace,
                          _replacement_identity, atomic_json, verified_reader)
from ..audio.model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path
from ..audio.paths import filename_component
from ..operations import ResourceBroker, ResourceRequest
from .translation_assets import MODEL_FILES, MODEL_REPOSITORY, MODEL_REVISION, WHEELS

ENGINE = 'madlad-local'
DEFAULT_PORT = 5091
GIB = 1024 ** 3
MEMORY_BYTES = 6 * GIB
MAX_UNPACKED = 600 * 1024 ** 2
MAX_WHEEL_ENTRIES = 16000
HOSTS = frozenset(('huggingface.co', 'cdn-lfs.huggingface.co', 'cdn-lfs.hf.co',
                  'cdn-lfs-us-1.hf.co', 'cas-bridge.xethub.hf.co',
                  'us.aws.cdn.hf.co', 'eu.aws.cdn.hf.co', 'files.pythonhosted.org'))
_HERE = Path(__file__).absolute().parent
PRODUCT_FILES = {
    'worker.py': _HERE / 'translation_worker.py',
    'madlad_core.py': _HERE / 'madlad_core.py',
    'native_runtime.py': _HERE.parent / 'native_runtime.py',
    'native_file_metadata.py': _HERE.parent / 'native_file_metadata.py',
}


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('Local translation setup was cancelled.')


def _port(value):
    if type(value) is not int or not 1024 <= value <= 65535:
        raise ValueError('Choose a local translator port from 1024 to 65535.')
    return value


def wheel_key():
    host = {'win32': 'windows', 'linux': 'linux'}.get(sys.platform)
    if (host is None or platform.machine().casefold() not in ('amd64', 'x86_64')
            or sys.implementation.name != 'cpython' or sysconfig.get_config_var('Py_GIL_DISABLED')):
        raise ValueError('This local translator setup supports standard Windows/Linux x64 CPython only.')
    key = host + '-cp' + str(sys.version_info.major) + str(sys.version_info.minor)
    if key not in WHEELS:
        raise ValueError('This local translator needs the reviewed Python 3.11, 3.12 or 3.13 runtime.')
    return key


def plan(port=DEFAULT_PORT):
    key = wheel_key()
    files = [{'path': 'model/' + name, 'bytes': size, 'sha256': checksum,
              'url': 'https://huggingface.co/' + MODEL_REPOSITORY + '/resolve/' + MODEL_REVISION + '/' + name}
             for name, size, checksum in MODEL_FILES]
    files += [{'path': 'wheels/' + name, 'bytes': size, 'sha256': checksum, 'url': url}
              for name, size, checksum, url in WHEELS[key]]
    return {'schema': 'carr-translation-setup/1', 'model': MODEL_REPOSITORY,
            'revision': MODEL_REVISION, 'license': 'Apache-2.0', 'wheel_profile': key,
            'port': _port(port), 'download_bytes': sum(item['bytes'] for item in files),
            'disk_allowance_bytes': sum(item['bytes'] for item in files) + MAX_UNPACKED + 32 * 1024 ** 2,
            'memory_allowance_bytes': MEMORY_BYTES, 'files': files,
            'quality': 'professional-quality-failed', 'distribution': 'owner-local-not-cleared'}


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
        headers={'User-Agent': 'Resonance-owner-local-translation/1', 'Accept-Encoding': 'identity'})
    deadline, count, checksum = time.monotonic() + 3600, 0, hashlib.sha256()
    with destination.open('xb') as output:
        with _opener().open(request, timeout=10) as response:
            _url(response.geturl())
            if response.status != 200 or response.headers.get('Content-Encoding') not in (None, 'identity'):
                raise ValueError('The model server did not return a complete unencoded file.')
            while True:
                _stop(cancelled)
                if time.monotonic() >= deadline:
                    raise TimeoutError('The local translation download exceeded its time budget.')
                block = response.read1(min(1024 * 1024, record['bytes'] - count + 1))
                if not block:
                    break
                count += len(block)
                if count > record['bytes']:
                    raise ValueError('A model download exceeded its pinned byte count.')
                if shutil.disk_usage(destination.parent).free < len(block) + 256 * 1024 ** 2:
                    raise OSError('Local translation setup stopped to preserve free disk space.')
                output.write(block)
                checksum.update(block)
                progress(record['path'], count, record['bytes'])
        _stop(cancelled)
        if count != record['bytes'] or checksum.hexdigest() != record['sha256']:
            raise ValueError('A local translation download failed its exact size or SHA-256 check.')
        output.flush()
        os.fsync(output.fileno())


def wheel_inventory(archive, *, cancelled=lambda: False, extract=None,
                    expected_sha256=None, max_entries=MAX_WHEEL_ENTRIES,
                    max_unpacked=MAX_UNPACKED, max_archive_bytes=None):
    """Verify bounded wheel members; .pth files are retained but never executed.

    Wheels are unpacked as importable packages, not installed with pip. These
    pinned packages need no .data relocation or generated command entrypoints.
    """
    result, seen, total = {}, set(), 0
    if (type(max_entries) is not int or not 0 < max_entries <= MAX_WHEEL_ENTRIES
            or type(max_unpacked) is not int or not 0 < max_unpacked <= MAX_UNPACKED
            or (max_archive_bytes is not None and
                (type(max_archive_bytes) is not int or max_archive_bytes <= 0))):
        raise ValueError('Invalid bounded package inventory allowance.')
    if expected_sha256 is not None and (type(expected_sha256) is not str
            or len(expected_sha256) != 64
            or any(char not in '0123456789abcdef' for char in expected_sha256)):
        raise ValueError('An exact upstream archive SHA-256 is required.')
    with verified_reader(archive) as stream:
        if expected_sha256 is not None or max_archive_bytes is not None:
            checksum, size = hashlib.sha256(), 0
            while block := stream.read(1024 * 1024):
                _stop(cancelled)
                size += len(block)
                if max_archive_bytes is not None and size > max_archive_bytes:
                    raise ValueError('The component archive exceeds its download allowance.')
                checksum.update(block)
            if expected_sha256 is not None and checksum.hexdigest() != expected_sha256:
                raise ValueError('The component archive differs from its fixed upstream SHA-256.')
            stream.seek(0)
        with zipfile.ZipFile(stream) as wheel:
            members = wheel.infolist()
            if len(members) > max_entries:
                raise ValueError('The inference wheel exceeds its entry allowance.')
            for item in members:
                _stop(cancelled)
                name = item.orig_filename.rstrip('/') if item.is_dir() else item.orig_filename
                parts = PurePosixPath(name).parts
                if (not parts or PurePosixPath(name).is_absolute() or '\\' in name or ':' in name
                        or any(part in ('', '.', '..') for part in name.split('/'))
                        or any(part.endswith('.data') for part in parts)):
                    raise ValueError('Unsupported inference wheel layout.')
                for part in parts:
                    filename_component(part)
                folded = name.casefold()
                mode = item.external_attr >> 16
                if (folded in seen or item.flag_bits & 1 or stat.S_ISLNK(mode)
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ValueError('Aliased or unsupported inference wheel member.')
                seen.add(folded)
                if item.is_dir():
                    continue
                total += item.file_size
                if item.file_size > 256 * 1024 ** 2 or total > max_unpacked:
                    raise ValueError('The inference wheel exceeds its unpacked allowance.')
                target = Path(extract).joinpath(*parts) if extract is not None else None
                checksum, count = hashlib.sha256(), 0
                with ExitStack() as stack:
                    incoming = stack.enter_context(wheel.open(item))
                    if target is not None:
                        checked_directory(target.parent, create=True)
                        output = stack.enter_context(target.open('xb'))
                    while True:
                        _stop(cancelled)
                        block = incoming.read(1024 * 1024)
                        if not block:
                            break
                        count += len(block)
                        if count > item.file_size:
                            raise ValueError('An inference wheel member exceeded its declared size.')
                        checksum.update(block)
                        if target is not None:
                            output.write(block)
                    if count != item.file_size:
                        raise ValueError('An inference wheel member was incomplete.')
                    if target is not None:
                        output.flush()
                        os.fsync(output.fileno())
                result['site/' + name] = checksum.hexdigest()
    return result


def _product_hashes():
    return {target: digest_file(source) for target, source in PRODUCT_FILES.items()}


def interpreter_path():
    # Bind the executable already running the application. A venv's symlink is
    # resolved here; user-supplied executable paths are never accepted.
    return Path(sys.executable).resolve(strict=True)


def worker_interpreter_path():
    # Windows venv python.exe is a redirector process. Use the base executable
    # already identified by the running CPython so the owned PID is the worker.
    # Both this executable and the application's interpreter remain hash-bound.
    executable = getattr(sys, '_base_executable', None)
    if not isinstance(executable, str) or not executable:
        raise ModelManifestError('The running Python has no explicit base interpreter.')
    return Path(executable).resolve(strict=True)


def review_parameters(manifest, *, cancelled=lambda: False):
    """Called by the existing registry after full manifest byte verification."""
    if manifest.engine != ENGINE or manifest.model_id != MODEL_REPOSITORY or manifest.revision != MODEL_REVISION:
        raise ModelManifestError('Choose the exact reviewed MADLAD local model.')
    settings = manifest.settings
    if (set(settings) != {'port', 'wheel_profile', 'interpreter', 'interpreter_sha256',
                         'worker_interpreter', 'worker_interpreter_sha256', 'protocol'}
            or settings['protocol'] != 'carr-managed-translator/1' or manifest.license != 'Apache-2.0'):
        raise ModelManifestError('The managed local translator settings are invalid.')
    _port(settings['port'])
    if (settings['wheel_profile'] != wheel_key()
            or settings['interpreter'] != str(interpreter_path())
            or settings['interpreter_sha256'] != digest_file(interpreter_path(), cancelled=cancelled)
            or settings['worker_interpreter'] != str(worker_interpreter_path())
            or settings['worker_interpreter_sha256'] != digest_file(worker_interpreter_path(), cancelled=cancelled)):
        raise ModelManifestError('The local translator belongs to another Python installation; set it up with this application.')
    expected = {'model/' + name: checksum for name, _, checksum in MODEL_FILES}
    expected.update(_product_hashes())
    listed = dict(manifest.files)
    for name, _, checksum, _ in WHEELS[settings['wheel_profile']]:
        relative = 'wheels/' + name
        if listed.get(relative) != checksum:
            raise ModelManifestError('The local translator wheel identity is not reviewed.')
        expected[relative] = checksum
        entries = wheel_inventory(manifest.asset(relative), cancelled=cancelled)
        if set(entries) & set(expected):
            raise ModelManifestError('Inference wheels have overlapping files.')
        expected.update(entries)
    if listed != expected:
        raise ModelManifestError('The installed translator differs from the pinned model, worker or wheel contents.')
    return settings


def install(library_root, destination, approved_plan, *, approved=False,
            cancelled=lambda: False, progress=lambda *_: None):
    """Download and atomically publish a new owner-local runtime after consent."""
    if approved is not True:
        raise PermissionError('Review and explicitly approve the local model download and licenses first.')
    if type(approved_plan) is not dict or approved_plan != plan(approved_plan.get('port')):
        raise ValueError('The local model download plan changed; review it again.')
    _stop(cancelled)
    library_root = checked_directory(library_root)
    output = local_path(destination, must_exist=False)
    products = [Path(__file__).absolute().parents[2]]
    # Keep the source-package boundary even when a checkout runs through a
    # bundled interpreter, and also protect that interpreter's whole bundle.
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
    with broker.reserve(request, operation_id='translation-setup', cancelled=cancelled, timeout=0):
        stage = Path(tempfile.mkdtemp(prefix='.translation-', dir=parent))
        owner = stage.stat()
        try:
            for record in approved_plan['files']:
                _download(record, stage / record['path'], cancelled=cancelled, progress=progress)
            for name, _, _, _ in WHEELS[approved_plan['wheel_profile']]:
                wheel_inventory(stage / 'wheels' / name, cancelled=cancelled, extract=stage / 'site')
            for target, source in PRODUCT_FILES.items():
                with verified_reader(source) as incoming, (stage / target).open('xb') as output_file:
                    shutil.copyfileobj(incoming, output_file)
                    output_file.flush()
                    os.fsync(output_file.fileno())
            files = {}
            for path in stage.rglob('*'):
                _stop(cancelled)
                if path.is_file():
                    files[path.relative_to(stage).as_posix()] = digest_file(path, cancelled=cancelled)
            atomic_json(stage / 'manifest.json', {
                'schema_version': 1, 'engine': ENGINE, 'model_id': MODEL_REPOSITORY,
                'revision': MODEL_REVISION, 'license': 'Apache-2.0', 'license_accepted': True,
                'trusted_weights': True, 'personal_noncommercial': False, 'files': files,
                'settings': {'port': approved_plan['port'], 'wheel_profile': approved_plan['wheel_profile'],
                             'interpreter': str(interpreter_path()),
                             'interpreter_sha256': digest_file(interpreter_path(), cancelled=cancelled),
                             'worker_interpreter': str(worker_interpreter_path()),
                             'worker_interpreter_sha256': digest_file(worker_interpreter_path(), cancelled=cancelled),
                             'protocol': 'carr-managed-translator/1'}})
            manifest = LocalModelManifest.load(stage / 'manifest.json', engine=ENGINE)
            manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
            review_parameters(manifest, cancelled=cancelled)
            _stop(cancelled)
            publish_noreplace(stage, output, cancelled=cancelled,
                expected_stage_identity=_replacement_identity(stage.stat()), expected_parent_identity=parent_identity)
            return output / 'manifest.json'
        finally:
            # A committed runtime is retained even if later registration fails.
            if os.path.lexists(stage):
                current, current_parent = stage.lstat(), checked_directory(parent).stat()
                if ((current.st_dev, current.st_ino) == (owner.st_dev, owner.st_ino)
                        and (current_parent.st_dev, current_parent.st_ino) == parent_identity
                        and stat.S_ISDIR(current.st_mode)):
                    shutil.rmtree(stage)

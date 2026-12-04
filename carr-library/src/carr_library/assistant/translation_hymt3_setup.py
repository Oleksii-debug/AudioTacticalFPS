"""Explicit automatic preparation and registration of the fixed local Hy3 draft model.

Only the installed fixed source lock selects URLs, files and runtime arguments.
Preparation never starts a native program. A second-store failure retains the
prepared files and actual first registration for explicit local recovery.
"""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import shutil
import ssl
import stat
import tempfile
from time import monotonic
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import translation_hymt3 as hy
from . import translation_hymt3_assets as assets
from . import translation_hymt3_runtime as runtime
from .models import canonical
from ..audio.jobs import _sync_directory, file_identity
from ..audio.model_manifest import LocalModelManifest, local_path
from ..file_publication import publish_directory_no_replace
from ..ingest.writer_guard import exclusive_writer
from ..installation_lease import application_lease
from ..providers import ProfileStore, ProviderProfile
from ..runtime_settings import EngineProfileStore, _label

TOTAL_SECONDS = 14400
HTTP_SECONDS = 30
RESERVE_BYTES = 256 * 1024**2
CHUNK_BYTES = 1024**2
DOWNLOAD_HOSTS = frozenset(('github.com', 'release-assets.githubusercontent.com',
    'objects.githubusercontent.com', 'huggingface.co', 'us.aws.cdn.hf.co',
    'cas-bridge.xethub.hf.co'))


@contextmanager
def _preserving(scope, label, check=None):
    """Close an entered owner once; a later close cannot replace its body error."""
    entered, primary, value = False, None, None
    try:
        value = scope.__enter__()
        entered = True
        yield value
    except BaseException as exc:
        primary = exc
    finally:
        if entered:
            try:
                scope.__exit__(None, None, None)
            except BaseException as exc:
                primary = assets.retain(primary, exc, label)
        if check is not None:
            try:
                check()
            except BaseException as exc:
                primary = assets.retain(primary, exc, label + ' checkpoint')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def _policy(root):
    policy = assets.ResourceBroker.for_app(root).limits
    if policy.memory_bytes < assets.MIN_MEMORY_BYTES or policy.cpu_slots < assets.CPU_SLOTS:
        raise assets.ResourceUnavailable(
            'Open Tasks and resources and explicitly configure at least 9 GiB of memory '
            'and two CPU slots for Hy3, then try again. The setting does not measure free RAM.')
    return policy


def _external(value, library, application, *, prepared):
    supplied = Path(value)
    if not supplied.is_absolute() or '..' in supplied.parts:
        raise ValueError('Choose an absolute local Hy3 folder without parent traversal.')
    target = local_path(supplied, must_exist=prepared)
    for excluded in (library, application):
        if target.is_relative_to(excluded) or excluded.is_relative_to(target):
            raise ValueError('Choose a Hy3 folder separate from the library and application.')
    parent, identity = assets.directory_identity(target.parent)
    if prepared:
        assets.checked_directory(target)
    elif os.path.lexists(target):
        raise FileExistsError('The selected Hy3 folder already exists. Choose a new folder name.')
    return target, parent, identity


class _Guard:
    def __init__(self, library, application, environment, target, parent, parent_identity,
                 *, prepared, cancelled, started):
        self.library, self.library_identity = assets.directory_identity(library)
        self.application, self.application_identity = assets.directory_identity(application)
        self.environment, self.environment_identity = assets.directory_identity(environment)
        self.target, self.parent, self.parent_identity = target, parent, parent_identity
        self.target_identity = assets.directory_identity(target)[1] if prepared else None
        self.stage, self.stage_identity = None, None
        self.registered_profile = None
        self.cancelled, self.deadline = cancelled, started + TOTAL_SECONDS

    def __call__(self):
        assets.checkpoint(self.cancelled)
        if monotonic() >= self.deadline:
            raise TimeoutError('Hy3 preparation exceeded its four-hour allowance.')
        assets.require_directory(self.library, self.library_identity)
        assets.require_directory(self.application, self.application_identity)
        assets.require_directory(self.environment, self.environment_identity)
        assets.require_directory(self.parent, self.parent_identity)
        if self.target_identity is None:
            if os.path.lexists(self.target):
                raise FileExistsError('The selected Hy3 folder appeared during preparation.')
        else:
            assets.require_directory(self.target, self.target_identity)
        if self.stage is not None:
            assets.require_directory(self.stage, self.stage_identity)
        return False

    def remaining(self):
        self()
        left = self.deadline - monotonic()
        if left <= 0:
            raise TimeoutError('Hy3 preparation exceeded its four-hour allowance.')
        return min(HTTP_SECONDS, left)


@contextmanager
def _operation(output, library_root, name, accept_licenses, cancelled, *, prepared):
    started = monotonic()
    if accept_licenses is not True:
        raise ValueError('Read and accept the licences and the machine-draft review requirement before preparation.')
    if not callable(cancelled):
        raise TypeError('Use the current setup cancellation callback.')
    chosen_name = _label(name)
    library = assets.checked_directory(library_root)
    application, environment = runtime.installed_origin()
    package = environment / 'Lib/site-packages/carr_library'
    if not Path(__file__).absolute().is_relative_to(package):
        raise ValueError('Open Hy3 setup from the installed application.')
    target, parent, parent_identity = _external(output, library, application, prepared=prepared)
    guard = _Guard(library, application, environment, target, parent, parent_identity,
                   prepared=prepared, cancelled=cancelled, started=started)
    with _preserving(application_lease(prefix=environment), 'Application lease close', guard):
        guard()
        _policy(library)  # Refuse the unchanged default 4 GiB before model I/O.
        yield guard, chosen_name


def plan(library_root):
    """Small local plan; do not reserve memory, create paths or download anything."""
    library = assets.checked_directory(library_root)
    with _preserving(assets.bundled_inputs(), 'Setup notice reader close') as inputs:
        lock, _, _, _ = inputs
        notice = assets.checked_directory(assets.DATA / 'originals')
        output = local_path(library.parent / 'Hy3-machine-drafts', must_exist=False)
        return dict(model=lock['model']['repository'],
            runtime='llama.cpp ' + lock['runtime']['release'] + ' / Windows x64 CPU',
            license='Hy-MT3: Apache-2.0; llama.cpp: MIT; original dependency notices included',
            download_bytes=lock['runtime']['archive']['bytes'] + sum(
                row['bytes'] for row in lock['model']['files'].values()),
            min_memory_bytes=assets.MIN_MEMORY_BYTES, cpu_slots=assets.CPU_SLOTS,
            notice_directory=str(notice), default_output=str(output))


def _url(value):
    if (type(value) is not str or not 1 <= len(value) <= 32768
            or any(ord(char) < 33 or ord(char) > 126 for char in value) or '\\' in value):
        raise ValueError('The fixed download URL is invalid.')
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The fixed download left its reviewed HTTPS hosts.')
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 4, 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def _headers(response, row):
    if response.status != 200:
        raise ValueError('The fixed download did not return a complete response.')
    _url(response.geturl())
    lengths = response.headers.get_all('Content-Length', [])
    encodings = response.headers.get_all('Content-Encoding', [])
    transfers = response.headers.get_all('Transfer-Encoding', [])
    if (len(lengths) > 1 or len(encodings) > 1 or len(transfers) > 1
            or encodings and encodings != ['identity']
            or transfers and transfers != ['chunked']
            or lengths and transfers):
        raise ValueError('The fixed download has ambiguous or encoded response headers.')
    if lengths and (not lengths[0].isascii() or not lengths[0].isdecimal()
                    or int(lengths[0]) != row['bytes']):
        raise ValueError('The fixed download byte declaration changed.')


def _write_stream(source, path, row, check, *, progress, base=0, total=0):
    """Bound a new file by its original row, checking final EOF and owned close."""
    parent, parent_identity = assets.directory_identity(path.parent)
    writer, primary, written_identity = None, None, None
    count, digest = 0, sha256()
    try:
        check()
        writer = path.open('xb')
        assets.require_directory(parent, parent_identity)
        while True:
            check()
            block = source.read1(min(CHUNK_BYTES, row['bytes'] - count + 1))
            check()
            if not block:
                break
            if type(block) is not bytes or count + len(block) > row['bytes']:
                raise ValueError('A fixed downloaded or unpacked file exceeded its exact byte count.')
            if shutil.disk_usage(parent).free < RESERVE_BYTES:
                raise OSError('There is not enough free disk space to finish Hy3 preparation.')
            if writer.write(block) != len(block):
                raise OSError('A fixed Hy3 input was only partially written.')
            digest.update(block)
            count += len(block)
            progress(base + count, total, 'Downloading and checking fixed Hy3 files')
        if count != row['bytes'] or digest.hexdigest() != row['sha256']:
            raise ValueError('A fixed Hy3 input failed its exact byte and SHA-256 check.')
        check()
        writer.flush()
        os.fsync(writer.fileno())
        written_identity = file_identity(os.fstat(writer.fileno()))
    except BaseException as exc:
        primary = exc
    finally:
        if writer is not None:
            try:
                writer.close()
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'Fixed-input writer close')
        try:
            assets.require_directory(parent, parent_identity)
            if (written_identity is not None
                    and file_identity(assets.plain_file(path, row['bytes'])) != written_identity):
                raise ValueError('A fixed input changed at its final local path.')
            check()
        except BaseException as exc:
            primary = assets.retain(primary, exc, 'Fixed-input final identity')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return written_identity


def _download(row, path, guard, *, progress, base, total, check=None):
    check = guard if check is None else check
    response, primary, result = None, None, None
    try:
        request = urllib.request.Request(_url(row['url']), headers={
            'Accept-Encoding': 'identity', 'User-Agent': 'Resonance-explicit-Hy3-setup/1'})
        check()
        response = _opener().open(request, timeout=guard.remaining())
        check()
        _headers(response, row)
        result = _write_stream(response, path, row, check, progress=progress, base=base, total=total)
    except BaseException as exc:
        primary = exc
        if response is None and isinstance(exc, urllib.error.HTTPError):
            response = exc
    finally:
        if response is not None:
            try:
                response.close()
            except BaseException as exc:
                primary = assets.retain(primary, exc, 'HTTPS response close')
        try:
            check()
        except BaseException as exc:
            primary = assets.retain(primary, exc, 'HTTPS final deadline')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


def _unpack(archive, destination, lock, check):
    row, rows = lock['runtime']['archive'], lock['runtime']['files']
    assets.plain_file(archive, row['bytes'])
    with _preserving(assets.verified_reader(archive), 'Runtime ZIP reader close', check) as stream:
        assets.hash_reader(stream, row, cancelled=check)
        with _preserving(zipfile.ZipFile(stream), 'Runtime ZIP close', check) as zipped:
            entries = zipped.infolist()
            names = [item.filename for item in entries]
            if (len(entries) != len(rows) or len(set(names)) != len(names)
                    or len({name.casefold() for name in names}) != len(names) or set(names) != set(rows)):
                raise ValueError('The complete fixed runtime ZIP inventory changed.')
            for info in entries:
                check()
                expected = rows[info.filename]
                mode = info.external_attr >> 16
                if (info.is_dir() or '/' in info.filename or '\\' in info.filename
                        or ':' in info.filename or info.filename in ('', '.', '..')
                        or info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                        or info.file_size != expected['bytes']):
                    raise ValueError('The fixed runtime ZIP has an unaccepted member.')
                with _preserving(zipped.open(info), 'Runtime ZIP member close', check) as member:
                    _write_stream(member, destination / info.filename, expected, check,
                                  progress=lambda *args: None)
        assets.hash_reader(stream, row, cancelled=check)


def _payload_identity(root, rows, manifest):
    assets.inventory(root, rows, extra=(assets.MANIFEST_NAME,))
    all_rows = dict(rows)
    all_rows[assets.MANIFEST_NAME] = {'bytes': assets.plain_file(manifest.path).st_size,
                                    'sha256': manifest.manifest_sha256}
    return {name: file_identity(assets.plain_file(root / name, row['bytes']))
            for name, row in all_rows.items()}


def _mark_prepared(error, guard, profile=None):
    """Expose an explicit recovery location without replacing the first error."""
    try:
        profile = guard.registered_profile if profile is None else profile
        if guard.target_identity is not None:
            error.hymt3_prepared_output = str(guard.target)
            if profile is not None or not hasattr(error, 'hymt3_runtime_profile_id'):
                error.hymt3_runtime_profile_id = None if profile is None else profile.id
            error.add_note('Prepared Hy3 files were retained. Use Register prepared folder '
                           'to verify and finish registration without downloading again.')
        elif guard.stage is not None:
            error.hymt3_retained_stage = str(guard.stage)
            error.add_note('Incomplete Hy3 files were retained in the local staging folder.')
    except BaseException:
        pass


def _register_pair(guard, name, inputs, *, progress):
    lock, raw, recipe, _ = inputs
    profile = None
    try:
        guard()
        manifest = LocalModelManifest.load(guard.target / assets.MANIFEST_NAME, engine=hy.ENGINE,
                                          max_bytes=assets.MAX_SMALL)
        rows = assets.require_manifest(manifest, lock, raw, recipe, library_root=guard.library)
        before = _payload_identity(guard.target, rows, manifest)
        progress(0, 0, 'Checking prepared Hy3 files and registration')
        engines = EngineProfileStore(guard.library)
        # register owns its own full-pool verification reservation. The copy/
        # download reservation has already closed; no nested reservation occurs.
        profile = engines.register(manifest.path, name=name, expected_sha256=manifest.manifest_sha256,
                                   enabled=True, cancelled=guard)
        guard.registered_profile = profile
        guard()
        if (profile.engine != hy.ENGINE or profile.name != name or profile.enabled is not True
                or profile.manifest_path != str(manifest.path)
                or profile.manifest_sha256 != manifest.manifest_sha256
                or engines.snapshot().profile(profile.id) != profile
                or _payload_identity(guard.target, rows, manifest) != before):
            raise ValueError('The verified Hy3 registration or its prepared inputs changed.')
        expected = ProviderProfile(profile.id, name, hy.PROVIDER, hy.ORIGIN, hy.MODEL,
                                   ('translation',), None, True)
        providers = ProfileStore(guard.library / 'api-connections.json')
        # Use the same existing writer and save implementation, inspecting the
        # chosen ID while locked so a foreign connection is never overwritten.
        with _preserving(exclusive_writer(providers.path.parent, timeout=10),
                         'Connection writer close', guard):
            old = {row.id: row for row in providers.profiles()}
            if expected.id in old and old[expected.id] != expected:
                raise ValueError('The matching connection ID is already used by different settings.')
            guard()
            saved = providers._save_locked(expected, secret=None)
            actual = {row.id: row for row in providers.profiles()}
            if (saved != expected or actual.get(expected.id) != expected
                    or {key: row for key, row in actual.items() if key != expected.id}
                       != {key: row for key, row in old.items() if key != expected.id}):
                raise ValueError('Both Hy3 registrations could not be read back exactly.')
            if providers.warning:
                raise OSError(providers.warning)
        guard()
        LocalModelManifest.load(manifest.path, engine=hy.ENGINE,
                                expected_sha256=manifest.manifest_sha256, max_bytes=assets.MAX_SMALL)
        if (engines.snapshot().profile(profile.id) != profile
                or {row.id: row for row in providers.profiles()}.get(profile.id) != expected
                or _payload_identity(guard.target, rows, manifest) != before):
            raise ValueError('The paired Hy3 registration changed before completion.')
        return dict(runtime_profile_id=profile.id, provider_profile_id=profile.id,
                    manifest_path=str(manifest.path), manifest_sha256=manifest.manifest_sha256,
                    name=name, quality=assets.QUALITY)
    except BaseException as exc:
        _mark_prepared(exc, guard, profile)
        raise


def _prepare_files(guard, inputs, *, progress):
    lock, raw, recipe, originals = inputs
    rows = assets.expected_files(lock, raw, recipe)
    disk_bytes = (sum(row['bytes'] for row in rows.values())
                  + lock['runtime']['archive']['bytes'] + assets.MAX_SMALL + RESERVE_BYTES)
    downloaded = 0
    download_bytes = lock['runtime']['archive']['bytes'] + sum(
        row['bytes'] for row in lock['model']['files'].values())
    with _preserving(assets.reservation(guard.library, cancelled=guard, disk_bytes=disk_bytes,
            disk_path=guard.parent, label='setup'), 'Setup reservation close', guard) as reserved:
        lease_check, _ = reserved
        def check():
            guard()
            lease_check()
            return False
        check()
        guard.stage = Path(tempfile.mkdtemp(prefix='.hymt3-prepare-', dir=guard.parent)).resolve(strict=True)
        guard.stage, guard.stage_identity = assets.directory_identity(guard.stage)
        for name in ('native', 'models', 'originals'):
            (guard.stage / name).mkdir()
        for name, value in originals.items():
            check()
            target = guard.stage / 'originals' / name
            assets.checked_directory(target.parent, create=True)
            assets.write_original(target, value)
        assets.write_original(guard.stage / 'source-lock.json', raw)
        assets.write_original(guard.stage / 'evaluation-recipes.json', recipe)
        archive = guard.stage / 'runtime-download.zip'
        archive_row = lock['runtime']['archive']
        archive_identity = _download(archive_row, archive, guard, progress=progress,
                                     base=downloaded, total=download_bytes, check=check)
        downloaded += archive_row['bytes']
        check()
        _unpack(archive, guard.stage / 'native', lock, check)
        if file_identity(assets.plain_file(archive, archive_row['bytes'])) != archive_identity:
            raise ValueError('The owned runtime ZIP changed before removal.')
        archive.unlink()
        check()
        for name, row in lock['model']['files'].items():
            _download(row, guard.stage / 'models' / name, guard, progress=progress,
                      base=downloaded, total=download_bytes, check=check)
            downloaded += row['bytes']
            check()
        manifest_raw = (canonical(assets.manifest_value(lock, raw, recipe)) + '\n').encode('utf-8')
        assets.write_original(guard.stage / assets.MANIFEST_NAME, manifest_raw)
        all_rows = {**rows, assets.MANIFEST_NAME: {
            'bytes': len(manifest_raw), 'sha256': sha256(manifest_raw).hexdigest()}}
        with _preserving(assets.held_files(guard.stage, all_rows, cancelled=check),
                         'Prepared input reader close', check):
            check()
        # Readers and completed hashes precede the same-filesystem exclusive
        # rename. A later fsync failure leaves the actual committed directory.
        check()
        stage_identity = guard.stage_identity
        publish_directory_no_replace(guard.stage, guard.target)
        guard.target_identity = stage_identity
        guard.stage, guard.stage_identity = None, None
        check()
        _sync_directory(guard.parent)
        check()



def prepare(output, *, library_root, name, accept_licenses,
            cancelled=lambda: False, progress=lambda *args: None):
    """Download fixed inputs once into a new external folder, then register."""
    if not callable(progress):
        raise TypeError('Use the current setup progress callback.')
    guard = None
    try:
        with _operation(output, library_root, name, accept_licenses, cancelled,
                        prepared=False) as (guard, chosen):
            with _preserving(assets.bundled_inputs(cancelled=guard),
                             'Bundled notice reader close', guard) as inputs:
                _prepare_files(guard, inputs, progress=progress)
                return _register_pair(guard, chosen, inputs, progress=progress)
    except BaseException as exc:
        if guard is not None:
            _mark_prepared(exc, guard)
        raise


def register_prepared(output, *, library_root, name, accept_licenses,
                      cancelled=lambda: False, progress=lambda *args: None):
    """Explicit recovery: recheck existing exact files and both local stores.

    No download or native program is started. Existing partial registrations and
    files remain visible if verification or the second store fails again.
    """
    if not callable(progress):
        raise TypeError('Use the current setup progress callback.')
    guard = None
    try:
        with _operation(output, library_root, name, accept_licenses, cancelled,
                        prepared=True) as (guard, chosen):
            with _preserving(assets.bundled_inputs(cancelled=guard),
                             'Bundled notice reader close', guard) as inputs:
                return _register_pair(guard, chosen, inputs, progress=progress)
    except BaseException as exc:
        if guard is not None:
            _mark_prepared(exc, guard)
        raise

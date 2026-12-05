"""Fixed Hy3 input identity, retained readers and cooperative admission.

The public model/runtime pins and notices are copied verbatim from the reviewed
qualification input lock. Registration never runs native code. Nine GiB is an
explicit saved planning floor, not measured RSS or a host-memory guarantee.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from .models import canonical
from . import translation_hymt3 as hy
from ..audio.jobs import checked_directory, regular_file, verified_reader, file_identity
from ..audio.model_manifest import LocalModelManifest
from ..operations.broker import ResourceBroker
from ..operations.models import ResourceRequest, ResourceUnavailable, ResourceCancelled

DATA = Path(__file__).with_name('hymt3_data')
LOCK_SHA256 = '286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135'
RECIPE_SHA256 = '478e6e23fcdd996c607e9f48e1fbeb57da32a9964037541708936e9005da227f'
MIN_MEMORY_BYTES = 9 * 1024**3
CPU_SLOTS = 2
TOTAL_SECONDS = 14400
MAX_SMALL = 128 * 1024
MODEL_NAME = 'Hy-MT3-7B-Q8_0.gguf'
MANIFEST_NAME = 'runtime.json'
QUALITY = 'MACHINE_DRAFT_REQUIRES_REVIEW'
RESOURCE_EXPLANATION = ('Configured cooperative planning floor: 9 GiB, including 612.87 MiB '
    'above the retained 8603.13 MiB native buffer declarations. Not measured peak RSS, '
    'free host memory, or a hard operating-system limit.')


def retain(primary, later, label):
    if primary is None:
        return later
    if primary is not later:
        try:
            note = label + ': ' + type(later).__name__
            notes = getattr(primary, '__notes__', ())
            if isinstance(notes, (list, tuple)) and note not in notes and len(notes) < 32:
                primary.add_note(note)
        except BaseException:
            pass
    return primary


def checkpoint(cancelled):
    if cancelled():
        raise InterruptedError('Local machine-draft work stopped; retained originals are not replayed.')


def decode(raw):
    def unique(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ValueError('Duplicate fixed-input JSON field.')
            result[key] = value
        return result
    result = json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite fixed-input JSON.')))
    canonical(result).encode('utf-8', errors='strict')
    return result


def plain_file(path, expected_bytes=None):
    info = regular_file(path)
    if info.st_nlink != 1:
        raise ValueError('Local translation inputs cannot have hard-link aliases.')
    if expected_bytes is not None and info.st_size != expected_bytes:
        raise ValueError('A fixed local translation input changed its byte count.')
    return info


def directory_identity(path):
    path = checked_directory(path)
    info = path.stat()
    return path, (info.st_dev, info.st_ino)


def require_directory(path, identity):
    current, actual = directory_identity(path)
    if actual != identity:
        raise ValueError('A selected local translation directory was replaced.')
    return current


def read_small(path, *, maximum=MAX_SMALL):
    primary, held, stream, raw = None, None, None, None
    try:
        info = plain_file(path)
        if not 0 < info.st_size <= maximum:
            raise ValueError('A fixed translation declaration exceeds its byte allowance.')
        held = verified_reader(path)
        stream = held.__enter__()
        raw = stream.read(maximum + 1)
        if len(raw) != info.st_size:
            raise ValueError('A fixed translation declaration changed while reading.')
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                held.__exit__(None, None, None)
            except BaseException as exc:
                primary = retain(primary, exc, 'Declaration reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def fixed_lock():
    raw = read_small(DATA / 'source-lock.json')
    if sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError('The installed Hy3 source lock differs from the reviewed original.')
    lock = decode(raw)
    if (lock.get('schema') != 'res09-hymt3-public-source-lock/1'
            or lock.get('family') != hy.MODEL or lock.get('quality') != 'NOT_ACCEPTED'):
        raise ValueError('The installed Hy3 source declaration belongs to another family.')
    return lock, raw


def fixed_settings():
    return {'protocol': hy.wire.PROTOCOL, 'recipe': hy.wire.BASELINE_RECIPE,
            'origin': hy.ORIGIN, 'model_file': 'models/' + MODEL_NAME,
            'runtime_entry': 'native/llama-server.exe', 'source_lock_sha256': LOCK_SHA256,
            'recipe_input_sha256': RECIPE_SHA256, 'minimum_memory_bytes': MIN_MEMORY_BYTES,
            'cpu_slots': CPU_SLOTS, 'gpu_layers': 0, 'quality': QUALITY,
            'resource_measurement': 'declared cooperative planning, not measured RSS or host capacity'}


def expected_files(lock, lock_raw, recipe_raw):
    if sha256(lock_raw).hexdigest() != LOCK_SHA256 or sha256(recipe_raw).hexdigest() != RECIPE_SHA256:
        raise ValueError('The installed immutable Hy3 data changed.')
    recipe = decode(recipe_raw)
    # The protocol owns the one recipe; the retained original is additional
    # identity evidence rather than an editable source of sampling parameters.
    if hy.wire.BASELINE_RECIPE not in canonical(recipe):
        raise ValueError('The fixed recipe original does not name the selected protocol.')
    return {
        **{'models/' + name: {'bytes': row['bytes'], 'sha256': row['sha256']}
           for name, row in lock['model']['files'].items()},
        **{'native/' + name: {'bytes': row['bytes'], 'sha256': row['sha256']}
           for name, row in lock['runtime']['files'].items()},
        **{'originals/' + name: {'bytes': row['bytes'], 'sha256': row['sha256']}
           for name, row in lock['originals'].items()},
        'source-lock.json': {'bytes': len(lock_raw), 'sha256': LOCK_SHA256},
        'evaluation-recipes.json': {'bytes': len(recipe_raw), 'sha256': RECIPE_SHA256},
    }


def inventory(root, names, *, extra=()):
    root = checked_directory(root)
    expected = set(names) | set(extra)
    allowed_directories = {parent.as_posix() for name in expected
        for parent in Path(name).parents if parent.as_posix() != '.'}
    observed, count = set(), 0
    for folder, directories, files in os.walk(root, followlinks=False):
        count += len(directories) + len(files)
        if count > len(expected) + len(allowed_directories):
            raise ValueError('The local translation input inventory grew.')
        for name in directories:
            path = checked_directory(Path(folder) / name)
            if path.relative_to(root).as_posix() not in allowed_directories:
                raise ValueError('An unlisted directory appeared in the fixed translation runtime.')
        for name in files:
            path = Path(folder) / name
            plain_file(path)
            observed.add(path.relative_to(root).as_posix())
    if observed != expected:
        raise ValueError('The complete local translation file inventory changed.')


def hash_reader(stream, row, *, cancelled=lambda: False, progress=lambda *args: None):
    checkpoint(cancelled)
    stream.seek(0)
    digest, total = sha256(), 0
    while True:
        checkpoint(cancelled)
        block = stream.read(min(1024**2, row['bytes'] - total + 1))
        checkpoint(cancelled)  # final data and EOF also consume the same allowance
        if not block:
            break
        total += len(block)
        if total > row['bytes']:
            raise ValueError('A retained local translation asset grew.')
        digest.update(block)
        if total % (256 * 1024**2) == 0:
            progress(total, row['bytes'], 'Checking exact local machine-draft inputs')
    if total != row['bytes'] or digest.hexdigest() != row['sha256']:
        raise ValueError('A retained local translation asset failed its exact digest.')
    stream.seek(0)
    checkpoint(cancelled)


@contextmanager
def held_files(root, rows, *, extra=(), cancelled=lambda: False, progress=lambda *args: None):
    """Hold original descriptors until the caller has settled every native family."""
    root, identity = directory_identity(root)
    held, streams, primary = [], {}, None
    try:
        inventory(root, rows, extra=extra)
        for name, row in rows.items():
            checkpoint(cancelled)
            path = root / name
            plain_file(path, row['bytes'])
            scope = verified_reader(path)
            stream = scope.__enter__()
            held.append(scope)
            streams[name] = stream
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise ValueError('A retained local translation input has hard-link aliases.')
            hash_reader(stream, row, cancelled=cancelled, progress=progress)
        require_directory(root, identity)
        yield streams
    except BaseException as exc:
        primary = exc
    finally:
        try:
            require_directory(root, identity)
            inventory(root, rows, extra=extra)
        except BaseException as exc:
            primary = retain(primary, exc, 'Final fixed-input inventory')
        for name, stream in streams.items():
            try:
                hash_reader(stream, rows[name], cancelled=cancelled)
            except BaseException as exc:
                primary = retain(primary, exc, 'Final held input ' + name)
        for scope in reversed(held):
            try:
                scope.__exit__(None, None, None)
            except BaseException as exc:
                primary = retain(primary, exc, 'Fixed-input reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


@contextmanager
def bundled_inputs(*, cancelled=lambda: False):
    lock, raw = fixed_lock()
    recipe = read_small(DATA / 'evaluation-recipes.json')
    rows = {
        'source-lock.json': {'bytes': len(raw), 'sha256': LOCK_SHA256},
        'evaluation-recipes.json': {'bytes': len(recipe), 'sha256': RECIPE_SHA256},
        **{'originals/' + name: {'bytes': row['bytes'], 'sha256': row['sha256']}
           for name, row in lock['originals'].items()},
    }
    with held_files(DATA, rows, cancelled=cancelled) as streams:
        originals = {name: streams['originals/' + name].read(MAX_SMALL + 1)
                     for name in lock['originals']}
        for name, value in originals.items():
            row = lock['originals'][name]
            if len(value) != row['bytes'] or sha256(value).hexdigest() != row['sha256']:
                raise ValueError('An original model notice or metadata file changed.')
        yield lock, raw, recipe, originals


def manifest_value(lock, lock_raw, recipe_raw):
    rows = expected_files(lock, lock_raw, recipe_raw)
    return {'schema_version': 1, 'engine': hy.ENGINE, 'model_id': hy.MODEL,
            'revision': lock['model']['revision'], 'license': lock['model']['license'],
            'files': {name: row['sha256'] for name, row in rows.items()},
            'settings': fixed_settings(), 'license_accepted': True, 'trusted_weights': True,
            'personal_noncommercial': False}


def require_manifest(manifest, lock, lock_raw, recipe_raw, *, library_root):
    if not isinstance(manifest, LocalModelManifest):
        raise TypeError('Use the existing typed local-model manifest.')
    expected = manifest_value(lock, lock_raw, recipe_raw)
    if (manifest.engine != hy.ENGINE or manifest.model_id != hy.MODEL
            or manifest.revision != expected['revision'] or manifest.license != expected['license']
            or manifest.files != tuple(sorted(expected['files'].items()))
            or canonical(manifest.settings) != canonical(expected['settings'])
            or manifest.license_accepted is not True or manifest.trusted_weights is not True
            or manifest.personal_noncommercial is not False or manifest.path.name != MANIFEST_NAME):
        raise ValueError('The registered translation inputs differ from the fixed model/runtime recipe.')
    root = checked_directory(manifest.root)
    library = checked_directory(library_root)
    if root == library or root.is_relative_to(library) or library.is_relative_to(root):
        raise ValueError('Keep the selected translation runtime separate from the library.')
    return expected_files(lock, lock_raw, recipe_raw)


@contextmanager
def reservation(library_root, *, cancelled=lambda: False, disk_bytes=0, disk_path=None, label='runtime'):
    """Retain the full configured memory pool until all owned work is closed."""
    broker = ResourceBroker.for_app(library_root, cancelled=cancelled)
    limits = broker.limits
    if limits.memory_bytes < MIN_MEMORY_BYTES or limits.cpu_slots < CPU_SLOTS:
        raise ResourceUnavailable('This local draft runtime requires an explicitly configured cooperative '
            'pool of at least 9 GiB and two CPU slots. The current policy was not changed.')
    request = ResourceRequest(cpu_slots=CPU_SLOTS, memory_bytes=limits.memory_bytes,
        disk_bytes=disk_bytes, disk_path=disk_path)
    scope, lease, primary = None, None, None
    try:
        scope = broker.reserve(request, operation_id='hymt3-' + label + '-' + uuid4().hex,
            cancelled=cancelled, timeout=60, run_timeout=TOTAL_SECONDS)
        lease = scope.__enter__()
        original_record = canonical(lease.record)
        def check(*, allow_stopped=False):
            try:
                lease.checkpoint()
            except ResourceCancelled:
                if not allow_stopped:
                    raise
            if canonical(lease.record) != original_record or lease.request != request:
                raise ResourceUnavailable('The retained full-pool translation reservation or policy changed.')
            current_limits = broker.limits
            if (current_limits.memory_bytes != request.memory_bytes
                    or current_limits.cpu_slots < CPU_SLOTS):
                raise ResourceUnavailable('The retained full-pool translation reservation or policy changed.')
            return False
        check()
        yield check, {'id': lease.id, 'operation_id': lease.operation_id,
            'request': request.to_dict(), 'planning_floor_bytes': MIN_MEMORY_BYTES,
            'measurement': RESOURCE_EXPLANATION}
    except BaseException as exc:
        primary = exc
    finally:
        if lease is not None:
            try:
                scope.__exit__(None, None, None)
            except BaseException as exc:
                primary = retain(primary, exc, 'Cooperative reservation close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def write_original(path, raw, *, maximum=MAX_SMALL):
    """Create one bounded owned original; a failed partial file is retained."""
    if type(raw) is not bytes or not 0 < len(raw) <= maximum:
        raise ValueError('The owned original exceeds its declared byte allowance.')
    path = Path(path)
    parent, identity = directory_identity(path.parent)
    stream, primary, written_identity = None, None, None
    try:
        stream = path.open('xb')
        require_directory(parent, identity)
        if stream.write(raw) != len(raw):
            raise OSError('The owned original was only partially written.')
        stream.flush()
        os.fsync(stream.fileno())
        written_identity = file_identity(os.fstat(stream.fileno()))
    except BaseException as exc:
        primary = exc
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                primary = retain(primary, exc, 'Owned original writer close')
        try:
            require_directory(parent, identity)
            if written_identity is not None and file_identity(plain_file(path, len(raw))) != written_identity:
                raise ValueError('The owned original path changed before publication finished.')
        except BaseException as exc:
            primary = retain(primary, exc, 'Owned original parent identity')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return {'bytes': len(raw), 'sha256': sha256(raw).hexdigest(), 'file_identity': written_identity}

"""Prepare a private copy of an already installed supplied Whisper runtime.

The supplied worker is admitted only at its exact reviewed source identity.
No dependencies, model, private source or recognition substitute are acquired.
The copied interpreter is checked for local dependency locations; inference is
an explicit later operation through the existing transcription service.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import ModuleType
from uuid import uuid4

from .audio import jobs
from .audio.model_manifest import (
    LocalModelManifest, MAX_MODEL_FILES, _complete_inventory, _digest_snapshot,
    local_path, offline_environment,
)
from .audio.paths import filename_component
from .operations import ResourceBroker, ResourceRequest
from .transcription_receipt import DEFAULT_SETTINGS, PROTOCOL, WHISPER_LANGUAGE_NAMES
from .transcription_service import review_runtime


SOURCE_BYTES = 37_974
SOURCE_SHA256 = '1df2a1694b35bdf69dab614f91f1e8dea99716dfb039182ef5b83ca5ccb46ec9'
PREPARED_SHA256 = '992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08'
HELPERS = {
    'prepare_supplied_asr.py': 'ab8f6cc55e78d88dc16a66ce749d543e2d7c12b6bd096cb040c6f140cddce344',
    'supplied_asr_v43_bridge.py': '6dbcef69ae4b274a4a30ef9e23b299a0a1c253c6de62f71f08eb424eb8f409ac',
}
MAX_BYTES = 64 * 1024**3
MANIFEST = 'local-model.json'
RECEIPT = 'transcription-setup.json'


@dataclass(frozen=True)
class SetupReview:
    source: Path
    source_identity: tuple
    installation: Path
    library: Path
    inventory: tuple
    interpreters: tuple[str, ...]
    models: tuple[str, ...]
    bytes: int


class PublishedSetupError(OSError):
    """A complete new output was moved but final directory sync failed."""
    def __init__(self, destination):
        self.destination = Path(destination)
        super().__init__('The prepared folder was published but its final directory sync failed. '
                         'Keep it for review; do not overwrite or automatically register it: ' + str(destination))


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Local transcription setup cancelled.')


def _directory_identity(path):
    info = jobs.checked_directory(path).stat()
    return info.st_dev, info.st_ino


def _independent(path):
    info = jobs.regular_file(path)
    if info.st_nlink != 1:
        raise ValueError('Local setup requires independent files without hard links.')
    return info


def _helper_bytes(name):
    module_path = Path(__file__).resolve()
    if module_path.parent.parent.name == 'src':
        candidates = [module_path.parents[2] / 'scripts' / name]
    else:
        environment = Path(sys.prefix)
        if not environment.is_absolute() or environment.name != '.venv':
            raise ValueError('This installation is missing its sealed transcription setup helpers.')
        candidates = [environment.parent / 'tools/transcription-setup' / name]
    for candidate in candidates:
        if not os.path.lexists(candidate):
            continue
        path = local_path(candidate)
        identity = jobs.file_identity(_independent(path))
        with jobs.verified_reader(path, expected_identity=identity) as stream:
            raw = stream.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024 or sha256(raw).hexdigest() != HELPERS[name]:
            raise ValueError('The first-party transcription setup helper differs from its reviewed identity.')
        return raw
    raise ValueError('This installation is missing its sealed transcription setup helpers.')


def _preparer():
    raw = _helper_bytes('prepare_supplied_asr.py')
    module = ModuleType('_reviewed_supplied_asr_preparer')
    module.__file__ = '<reviewed first-party transcription preparer>'
    exec(compile(raw, module.__file__, 'exec'), module.__dict__)
    return module


def _prepared_source(source, expected_identity=None):
    source = local_path(source)
    identity = jobs.file_identity(_independent(source))
    if expected_identity is not None and identity != expected_identity:
        raise ValueError('The original supplied source changed after review.')
    helper = _preparer()
    raw = helper._read_source(source)
    if len(raw) != SOURCE_BYTES or sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError('Choose the exact reviewed original Whisper Transcribe V4.3 source file.')
    prepared = helper.prepare(raw)
    if sha256(prepared).hexdigest() != PREPARED_SHA256:
        raise ValueError('The prepared supplied source differs from its reviewed identity.')
    compile(prepared, '<private prepared supplied source>', 'exec')
    if jobs.file_identity(_independent(source)) != identity:
        raise ValueError('The supplied source changed during preparation.')
    return prepared, identity


def _inventory(root, cancelled):
    names = _complete_inventory(root, None, cancelled=cancelled)
    if not names or len(names) > MAX_MODEL_FILES - 3:
        raise ValueError('Choose a bounded complete standalone runtime installation.')
    if any(Path(name).name.casefold() == 'pyvenv.cfg' for name in names):
        raise ValueError('A copied virtual environment is not a portable standalone installation.')
    rows, total = [], 0
    for name in sorted(names):
        _check(cancelled)
        path = root / name
        identity = jobs.file_identity(_independent(path))
        digest, size = _digest_snapshot(path, cancelled=cancelled, max_bytes=MAX_BYTES - total,
            expected_root=root, require_unlinked=True)
        if jobs.file_identity(_independent(path)) != identity:
            raise ValueError('The selected installation changed during its inventory review.')
        rows.append((name, digest, size, identity))
        total += size
    return tuple(rows), total


def _python_paths(root, names):
    for name in names:
        if Path(name).suffix.casefold() not in ('.pth', '._pth'):
            continue
        path = root / name
        with jobs.verified_reader(path) as stream:
            raw = stream.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError('A Python path configuration exceeds the review budget.')
        for line in raw.decode('utf-8-sig').splitlines():
            value = line.strip()
            if not value or value.startswith('#'):
                continue
            if path.suffix.casefold() == '._pth' and value == 'import site':
                continue
            if value.startswith(('import ', 'import\t')):
                raise ValueError('Executable Python .pth startup hooks are not supported by this copy route.')
            relative = Path(value)
            if (relative.is_absolute() or ':' in value or value.startswith(('/', '\\'))
                    or not (path.parent / relative).resolve().is_relative_to(root)):
                raise ValueError('The Python path configuration refers outside the standalone installation.')


def inspect_installation(source, installation, library_root, *, cancelled=lambda: False):
    """Read and discover choices without running user code or writing output."""
    _check(cancelled)
    source = local_path(source)
    installation = jobs.checked_directory(local_path(installation))
    library = jobs.checked_directory(local_path(library_root))
    if installation.is_relative_to(library) or library.is_relative_to(installation):
        raise ValueError('Select a standalone runtime outside the current library.')
    _, source_identity = _prepared_source(source)
    _helper_bytes('supplied_asr_v43_bridge.py')
    inventory, amount = _inventory(installation, cancelled)
    names = {row[0] for row in inventory}
    _python_paths(installation, names)
    preferred = ('python.exe', 'python/python.exe', 'runtime/python.exe',
                 'python/install/python.exe', 'bin/python3', 'bin/python')
    interpreters = tuple(name for name in preferred if name in names)
    if not interpreters:
        interpreters = tuple(name for name in sorted(names)
            if Path(name).name.casefold() in ('python.exe', 'python3', 'python')
            and 'venv' not in tuple(part.casefold() for part in Path(name).parts))
    if not 1 <= len(interpreters) <= 32:
        raise ValueError('Select a standalone installation with a discoverable Python interpreter.')
    models = tuple(sorted({Path(name).parent.as_posix() for name in names
        if Path(name).name == 'model.bin' and Path(name).parent.as_posix() != '.'
        and all((Path(name).parent / required).as_posix() in names
                for required in ('config.json', 'tokenizer.json'))}))
    if not 1 <= len(models) <= 200:
        raise ValueError('The standalone installation needs a complete local Whisper model directory.')
    _check(cancelled)
    return SetupReview(source, source_identity, installation, library, inventory,
                       interpreters, models, amount)


_PROBE = r'''
import importlib.metadata, importlib.util, json, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
def inside(value, *, must_exist=True):
    return pathlib.Path(value).resolve(strict=must_exist).relative_to(root).as_posix()
result = dict(executable=inside(sys.executable), prefix=inside(sys.prefix),
              base_prefix=inside(sys.base_prefix), version=sys.version.split()[0],
              paths=[inside(value, must_exist=False) for value in sys.path if value], packages={})
for name, distribution in (('faster_whisper', 'faster-whisper'),
        ('ctranslate2', 'ctranslate2'), ('av', 'av'), ('onnxruntime', 'onnxruntime'),
        ('numpy', 'numpy'), ('tokenizers', 'tokenizers'), ('huggingface_hub', 'huggingface-hub')):
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.origin:
        raise ValueError('Missing supplied runtime dependency')
    package = importlib.metadata.distribution(distribution)
    result['packages'][name] = dict(origin=inside(spec.origin), version=package.version,
                                    distribution_root=inside(package.locate_file('')))
print(json.dumps(result, ensure_ascii=True, separators=(',', ':')))
'''


def _probe(installation, interpreter, cancelled):
    from .audio.engines import _run
    environment = offline_environment()
    environment.update(PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1')
    raw = _run([str(installation / interpreter), '-I', '-B', '-X', 'utf8', '-c',
                _PROBE, str(installation)], cancelled=cancelled, timeout=60,
               env=environment, cwd=installation)
    if len(raw) > 64 * 1024:
        raise ValueError('The supplied interpreter returned an oversized location probe.')
    value = json.loads(raw)
    packages = {'faster_whisper', 'ctranslate2', 'av', 'onnxruntime',
                'numpy', 'tokenizers', 'huggingface_hub'}
    if (type(value) is not dict or set(value) != {'executable', 'prefix', 'base_prefix', 'version', 'paths', 'packages'}
            or value['executable'] != interpreter or type(value['packages']) is not dict
            or set(value['packages']) != packages or type(value['paths']) is not list
            or len(value['paths']) > 64 or type(value['version']) is not str
            or not 1 <= len(value['version']) <= 64):
        raise ValueError('The supplied interpreter did not return a complete local dependency location probe.')
    paths = [value['executable'], value['prefix'], value['base_prefix'], *value['paths']]
    for package in value['packages'].values():
        if (type(package) is not dict or set(package) != {'origin', 'version', 'distribution_root'}
                or type(package['version']) is not str or not 1 <= len(package['version']) <= 64):
            raise ValueError('The supplied interpreter returned incomplete dependency metadata.')
        paths.extend((package['origin'], package['distribution_root']))
    for name in paths:
        if (type(name) is not str or not 1 <= len(name) <= 2048 or '\\' in name or ':' in name
                or Path(name).is_absolute() or not (installation / name).resolve().is_relative_to(installation)):
            raise ValueError('The supplied interpreter depends on a path outside its copied installation.')
    return value


def _write(path, raw):
    jobs.checked_directory(path.parent, create=True)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _copy(source, target, row, cancelled):
    _, digest, amount, identity = row
    _independent(source)
    jobs.checked_directory(target.parent, create=True)
    actual, count = sha256(), 0
    with jobs.verified_reader(source, expected_identity=identity) as incoming, target.open('xb') as outgoing:
        while True:
            _check(cancelled)
            block = incoming.read(min(1024 * 1024, amount - count + 1))
            if not block:
                break
            count += len(block)
            if count > amount:
                raise ValueError('A reviewed runtime file grew during copying.')
            actual.update(block)
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    if count != amount or actual.hexdigest() != digest:
        raise ValueError('A reviewed runtime file changed during copying.')
    os.chmod(target, _independent(source).st_mode & 0o777)


def prepare_installation(review, destination, *, interpreter, model, name, languages,
                         rights, consent=False, cancelled=lambda: False):
    """Publish one new private installation; success does not imply inference."""
    if type(review) is not SetupReview or consent is not True:
        raise ValueError('Review the selected local installation and explicitly confirm authorized use.')
    if (type(name) is not str or not name.strip() or len(name) > 128
            or type(rights) is not str or not rights.strip() or len(rights) > 512):
        raise ValueError('Enter a bounded model name and the local-use rights provenance.')
    if (type(languages) not in (tuple, list) or not 1 <= len(languages) <= 200
            or any(type(value) is not str or value not in WHISPER_LANGUAGE_NAMES for value in languages)
            or len(set(languages)) != len(languages)):
        raise ValueError('Choose the explicitly supported languages for this local model.')
    if interpreter not in review.interpreters or model not in review.models:
        raise ValueError('Select an interpreter and model from this reviewed installation.')
    filename_component(Path(model).name)
    _check(cancelled)
    destination = local_path(destination, must_exist=False)
    parent = jobs.checked_directory(destination.parent)
    parent_identity = _directory_identity(parent)
    for root in (review.installation, review.library):
        if destination.is_relative_to(root) or root.is_relative_to(destination):
            raise ValueError('The new private folder must not overlap the source installation or library.')
    if review.source.is_relative_to(destination):
        raise ValueError('The new private folder must not contain the original supplied source.')
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    prepared, _ = _prepared_source(review.source, review.source_identity)
    bridge = _helper_bytes('supplied_asr_v43_bridge.py')
    if _complete_inventory(review.installation, None, cancelled=cancelled) != {row[0] for row in review.inventory}:
        raise ValueError('The standalone runtime inventory changed after review.')
    request = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024**2,
        disk_path=parent, disk_bytes=review.bytes + 32 * 1024**2)
    broker = ResourceBroker.for_app(review.library, cancelled=cancelled)
    stage, stage_identity, published = None, None, False
    with broker.reserve(request, operation_id='document:' + uuid4().hex,
                        cancelled=cancelled, timeout=60) as lease:
        def stopping():
            _check(cancelled)
            lease.checkpoint()
            if _directory_identity(parent) != parent_identity:
                raise ValueError('The selected output parent changed during setup.')
            if stage is not None and _directory_identity(stage) != stage_identity:
                raise ValueError('The owned setup stage changed before publication.')
            return False
        try:
            stopping()
            stage = Path(tempfile.mkdtemp(prefix='.transcription-setup-', dir=parent))
            stage_identity = _directory_identity(stage)
            installation = stage / 'installation'
            files = {}
            for row in review.inventory:
                stopping()
                relative = 'payload/' + row[0]
                _copy(review.installation / row[0], installation / relative, row, stopping)
                files[relative] = row[1]
            for filename, raw in (('supplied_v43.py', prepared), ('supplied_asr_v43_bridge.py', bridge)):
                _write(installation / filename, raw)
                files[filename] = sha256(raw).hexdigest()
            settings = dict(protocol=PROTOCOL, interpreter='payload/' + interpreter,
                worker='supplied_asr_v43_bridge.py',
                models_dir=(Path('payload') / Path(model).parent).as_posix(),
                model=Path(model).name, languages=list(languages), devices=['cpu'],
                compute_types=['int8'], tasks=['transcribe'])
            inventory_sha256 = sha256(jobs._json_bytes(files)).hexdigest()
            manifest = dict(schema_version=1, engine='supplied-whisper', model_id=name.strip(),
                revision=inventory_sha256, license=rights, files=files, settings=settings,
                license_accepted=True, trusted_weights=True, personal_noncommercial=True)
            _write(installation / MANIFEST, jobs._json_bytes(manifest))
            runtime = review_runtime(installation / MANIFEST, dict(DEFAULT_SETTINGS,
                model=Path(model).name, language=languages[0], device='cpu', compute_type='int8',
                task='transcribe'), cancelled=stopping)
            _python_paths(installation / 'payload', (row[0] for row in review.inventory))
            probe = _probe(installation / 'payload', interpreter, stopping)
            runtime.manifest.verify(cancelled=stopping, require_complete=True, require_unlinked=True)
            receipt = dict(schema=1, status='PREPARED_NOT_EXECUTED', inference='NOT_RUN',
                native_model_quality='NOT_RUN', protocol=PROTOCOL, source_sha256=SOURCE_SHA256,
                prepared_sha256=PREPARED_SHA256, helpers=HELPERS, inventory_sha256=inventory_sha256,
                manifest_sha256=runtime.manifest.manifest_sha256, model_sha256=runtime.model_sha256,
                manifest='installation/' + MANIFEST, source_files=len(review.inventory),
                source_bytes=review.bytes, rights=rights, consent=True, personal_noncommercial=True,
                declared_languages=list(languages), probe=probe)
            _write(stage / RECEIPT, jobs._json_bytes(receipt))
            def commit_check():
                stopping()
                runtime.manifest.verify(cancelled=stopping, require_complete=True, require_unlinked=True)
                if (jobs.read_json(stage / RECEIPT, limit=128 * 1024) != receipt
                        or {item.name for item in stage.iterdir()} != {'installation', RECEIPT}):
                    raise ValueError('The prepared receipt or stage changed before publication.')
                return False
            try:
                jobs.publish_noreplace(stage, destination, cancelled=commit_check,
                                       expected_parent_identity=parent_identity)
                published = True
            except BaseException as error:
                if not os.path.lexists(stage) and os.path.lexists(destination):
                    if _directory_identity(destination) == stage_identity:
                        published = True
                        raise PublishedSetupError(destination) from error
                raise
            return dict(status='PREPARED_NOT_EXECUTED', manifest=str(destination / 'installation' / MANIFEST),
                manifest_sha256=runtime.manifest.manifest_sha256, receipt=str(destination / RECEIPT),
                model=Path(model).name, name=name.strip())
        finally:
            if (not published and stage is not None and os.path.lexists(stage)
                    and _directory_identity(stage) == stage_identity):
                shutil.rmtree(stage)

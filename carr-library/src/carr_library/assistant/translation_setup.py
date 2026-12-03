"""Current-library setup using the shipped owner-local translation helper."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import ModuleType
from uuid import uuid4

from ..audio.capture_process import start_owned_process, stop_owned_process
from ..audio.jobs import checked_directory, verified_reader
from ..audio.model_manifest import LocalModelManifest, local_path, offline_environment
from ..file_publication import publish_directory_no_replace
from ..runtime_settings import EngineProfileStore
from .translation_runtime import PROFILE_PREFIX, validate_runtime

MAX_LOG_BYTES = 4 * 1024**2
SETUP_SECONDS = 1800
HELPER = 'tools/translation-setup/setup_local_translation.py'
MODELS = 'tools/translation-setup/opus/models'
EVIDENCE = 'tools/translation-setup/opus/evidence'


@dataclass(frozen=True)
class SetupReview:
    program: Path
    library: Path
    output: Path
    bundle_sha256: str
    helper_sha256: str
    notice: str
    inputs: dict


class PreparedTranslationError(RuntimeError):
    def __init__(self, manifest, checksum, message):
        self.manifest, self.manifest_sha256 = Path(manifest), checksum
        super().__init__(message + ' Prepared manifest: ' + str(manifest) + '; SHA-256: ' + checksum)


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Local translation setup cancelled.')


def _program():
    environment = local_path(Path(sys.prefix))
    module = local_path(__file__)
    if (sys.platform != 'win32' or environment.name.casefold() != '.venv'
            or not module.is_relative_to(environment)):
        raise ValueError('Local translation setup requires the installed Windows application.')
    program = checked_directory(environment.parent)
    if not (environment / '.installation-complete').is_file():
        raise ValueError('Finish the application installation before preparing translation.')
    return program


def available():
    try:
        root = _program()
        return all((root / name).is_file() for name in (
            HELPER, MODELS + '/en-uk/model.bin', MODELS + '/uk-en/model.bin',
            EVIDENCE + '/en-uk-model-notice.md', EVIDENCE + '/uk-en-model-notice.md'))
    except (OSError, ValueError):
        return False


def _bytes(path, maximum):
    path = local_path(path)
    if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > maximum:
        raise ValueError('Choose the complete independent installed translation setup.')
    with verified_reader(path) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('A translation setup input exceeds its byte allowance.')
    return raw


def _capture(library, output, cancelled):
    _check(cancelled)
    program, library = _program(), checked_directory(local_path(library))
    output = local_path(output, must_exist=False)
    if (os.path.lexists(output) or any(output.is_relative_to(parent) or parent.is_relative_to(output)
                                     for parent in (program, library))):
        raise ValueError('Choose a new translation runtime outside the application and library.')
    raw = _bytes(program / 'bundle-manifest.json', 8 * 1024**2)
    from .translation_worker import unique
    manifest = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    helper_raw = _bytes(program / HELPER, 512 * 1024)
    helper_hash = hashlib.sha256(helper_raw).hexdigest()
    if (type(manifest) is not dict or type(manifest.get('files')) is not dict
            or manifest['files'].get(HELPER) != helper_hash):
        raise ValueError('The local translation preparer differs from the sealed installation.')
    helper = ModuleType('resonance_reviewed_translation_setup')
    helper.__file__ = str(program / HELPER)
    exec(compile(helper_raw, helper.__file__, 'exec'), helper.__dict__)
    snapshot = helper._bundle_snapshot()
    if snapshot is None or snapshot['root'] != program or snapshot['raw'] != raw:
        raise ValueError('The translation preparation belongs to another installation.')
    inputs = helper.inspect_qualified_inputs(program / MODELS, program / EVIDENCE)
    notices = []
    for pair in ('en-uk', 'uk-en'):
        content = _bytes(program / EVIDENCE / (pair + '-model-notice.md'), 64 * 1024)
        notices.append(pair + '\n' + content.decode('utf-8'))
    plan = helper.plan()
    notice = (plan['runtime'] + '\n' + plan['model_license'] + ': ' + plan['license_url']
              + '\n\n' + '\n\n'.join(notices))
    _check(cancelled)
    return (SetupReview(program, library, output, hashlib.sha256(raw).hexdigest(),
                        helper_hash, notice, inputs), helper, snapshot, helper_raw)


def review(library_root, *, cancelled=lambda: False):
    base = os.environ.get('LOCALAPPDATA')
    if not base or not Path(base).is_absolute():
        raise ValueError('Windows did not provide an absolute local application-data directory.')
    output = Path(base) / 'Resonance/runtimes' / ('opus-en-uk-' + uuid4().hex)
    return _capture(library_root, output, cancelled)[0]


_BOOTSTRAP = (
    'import hashlib,pathlib,sys; '
    'original,snapshot,expected=sys.argv[1:4]; '
    'raw=pathlib.Path(snapshot).read_bytes(); '
    'assert len(raw)<=512*1024 and hashlib.sha256(raw).hexdigest()==expected; '
    'sys.argv=[original]+sys.argv[4:]; '
    'exec(compile(raw,original,"exec"),{"__name__":"__main__","__file__":original})'
)


def _run_helper(reviewed, raw, work, candidate, cancelled):
    captured = work / 'admitted-setup.py'
    with captured.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    environment = offline_environment()
    for name in tuple(environment):
        if name.upper() == 'HIP_PATH' or name.upper().startswith(('PYTHON', 'LD_', 'DYLD_')):
            environment.pop(name)
    environment.update(TMPDIR=str(work), TEMP=str(work), TMP=str(work),
                       OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    command = [str(Path(sys.executable).resolve()), '-I', '-B', '-X', 'utf8', '-c', _BOOTSTRAP,
               str(reviewed.program / HELPER), str(captured), reviewed.helper_sha256,
               '--download', '--accept-licenses', '--output', str(candidate)]
    with tempfile.TemporaryFile(dir=work) as output, tempfile.TemporaryFile(dir=work) as errors:
        process = start_owned_process(command, cwd=work, env=environment, stdout=output, stderr=errors)
        try:
            deadline = time.monotonic() + SETUP_SECONDS
            while process.poll() is None:
                _check(cancelled)
                if any(os.fstat(stream.fileno()).st_size > MAX_LOG_BYTES for stream in (output, errors)):
                    raise ValueError('The translation preparer exceeded its diagnostic allowance.')
                if time.monotonic() >= deadline:
                    raise TimeoutError('The local translation preparation exceeded its time budget.')
                time.sleep(.05)
            _check(cancelled)
            if any(os.fstat(stream.fileno()).st_size > MAX_LOG_BYTES for stream in (output, errors)):
                raise ValueError('The translation preparer exceeded its diagnostic allowance.')
            if process.returncode != 0:
                raise RuntimeError('The local translation preparer did not finish successfully.')
        finally:
            # Keep private scratch and the resource lease until the whole
            # family is quiet, including pip/native helper descendants.
            stop_owned_process(process)


def prepare(reviewed, *, consent=False, cancelled=lambda: False, broker=None):
    if type(reviewed) is not SetupReview or consent is not True:
        raise PermissionError('Review and explicitly approve this local translation setup.')
    _check(cancelled)
    program = _program()
    library = checked_directory(local_path(reviewed.library))
    output = local_path(reviewed.output, must_exist=False)
    if (program != reviewed.program or library != reviewed.library or output != reviewed.output
            or os.path.lexists(output)
            or any(output.is_relative_to(parent) or parent.is_relative_to(output)
                   for parent in (program, library))):
        raise ValueError('The translation setup scope changed before preparation.')
    from ..operations import ResourceBroker, ResourceRequest
    coordinator = broker or ResourceBroker.for_app(reviewed.library, cancelled=cancelled)
    if (coordinator.root != reviewed.library / 'runtime/resources'
            or coordinator.policy_path != reviewed.library / 'state/operations/resources.json'):
        raise ValueError('The setup resource coordinator belongs to another library.')
    # All temporary interpreter/model data live under this owned workspace;
    # cancellation cannot leave an untracked helper staging directory.
    reviewed.output.parent.mkdir(parents=True, exist_ok=True)
    checked_directory(reviewed.output.parent)
    with tempfile.TemporaryDirectory(prefix='.translation-setup-', dir=reviewed.output.parent) as temporary:
        work = Path(temporary)
        request = ResourceRequest(cpu_slots=1, memory_bytes=512 * 1024**2,
                                  disk_bytes=2 * 1024**3, disk_path=work,
                                  devices=('translation-setup',))
        with coordinator.reserve(request, operation_id='translation-setup:' + uuid4().hex,
                                 cancelled=cancelled, timeout=60):
            current, helper, snapshot, raw = _capture(reviewed.library, reviewed.output, cancelled)
            if current != reviewed:
                raise ValueError('The reviewed translation setup changed while waiting for resources.')
            candidate = work / 'runtime'
            _run_helper(reviewed, raw, work, candidate, cancelled)
            manifest = LocalModelManifest.load(candidate / 'opus-manifest.json', engine='opus-mt')
            manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
            validate_runtime(manifest)
            listed = dict(manifest.files)
            for pair, inventory in reviewed.inputs.items():
                for name, record in inventory.items():
                    if listed.get('opus/models/' + pair + '/' + name) != record['sha256']:
                        raise ValueError('Prepared translation models differ from the approved bundled inputs.')
            helper._same_bundle(snapshot)
            _check(cancelled)
            expected = manifest.manifest_sha256
            publish_directory_no_replace(candidate, reviewed.output)
    path = reviewed.output / 'opus-manifest.json'
    try:
        _check(cancelled)
        manifest = LocalModelManifest.load(path, engine='opus-mt', expected_sha256=expected)
        manifest.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
        registration = EngineProfileStore(reviewed.library).register(
            path, expected_sha256=expected, name='Англійська ↔ українська, OPUS-MT', cancelled=cancelled)
        # The setup consent includes this text-free local startup/language check.
        # It uses its own normal resource lease after preparation has released.
        from .translation import TranslationService, language_approval
        service = TranslationService(reviewed.library)
        profile_id = PROFILE_PREFIX + registration.id
        profile = next(item for item in service.available_profiles() if item.id == profile_id)
        service.refresh_languages(profile, approval=language_approval(profile), cancelled=cancelled)
        _check(cancelled)
    except (Exception, KeyboardInterrupt) as error:
        raise PreparedTranslationError(path, expected,
            'The local runtime was prepared, but registration or its local startup check did not finish.') from error
    return dict(status='REGISTERED', profile_id=profile_id, manifest=str(path), manifest_sha256=expected)

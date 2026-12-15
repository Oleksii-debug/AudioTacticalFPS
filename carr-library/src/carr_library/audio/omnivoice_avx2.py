"""Explicit saved-profile integration for the separate AVX2/FMA runtime.

Fixed file bytes establish toolkit identity. Neither a caller-created manifest
nor an older voice can authorize this DLL. Native work borrows the actual
current speech reservation; it never creates a nested resource lease.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import omnivoice_avx2_contract as contract
from .capture_process import run_process, wait_for_cleanup
from .capture_types import AudioBudget, AudioCleanupPending
from .engines import EngineUnavailable, _apply_pcm16_gain, _cancelled, _number, _output, _wave_info
from .jobs import (_json_bytes, _replacement_identity, atomic_json, checked_directory,
                   file_identity, publish_noreplace, regular_file, sha256_file, verified_reader)
from .kx47_voice_profile import _copy_input
from .model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path
from .models import digest, text
from ..native_file_metadata import stream_change_time
from ..progress import without_progress_observers

ENGINE = 'kx47-omnivoice'
PROFILE_FIELDS = {'profile_format', 'toolkit_root', 'owner_authorized', 'device',
                  'languages', 'interpreter_sha256', 'runtime', 'runtime_family',
                  'toolkit_manifest_sha256'}
WORKER = Path(__file__).with_name('omnivoice_avx2_worker.py')
WAV, TRANSCRIPT = 'sample.wav', 'sample.txt'
MAX_REFERENCE_BYTES = 2 * 1024**2


def runtime_id():
    return digest(contract.runtime_identity())


def _retain(first, later, label):
    return contract.retain(first, later, label)


@contextmanager
def _private_stage(parent, prefix):
    temporary = TemporaryDirectory(prefix=prefix, dir=parent)
    first = None
    try:
        yield Path(temporary.name)
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            temporary.cleanup()
        except BaseException as error:
            if first is None:
                raise
            # The cleanup exception may name a private reference or stage path.
            # Keep the initiating failure and report only a fixed diagnostic.
            try:
                first.add_note('Private voice stage cleanup also failed; local cleanup is still required.')
            except BaseException:
                pass


def _toolkit(manifest):
    expected = {name: row['sha256'] for name, row in contract.ASSETS.items()}
    if (manifest.engine != ENGINE or manifest.model_id != contract.FAMILY
            or dict(manifest.files) != expected or manifest.settings != contract.TOOLKIT_SETTINGS
            or manifest.revision != digest({'files': expected, 'settings': contract.TOOLKIT_SETTINGS})
            or manifest.license != contract.LICENSE or not manifest.license_accepted
            or not manifest.trusted_weights or not manifest.personal_noncommercial):
        raise ModelManifestError('Choose the exact separate OmniVoice AVX2/FMA toolkit.')
    return manifest


@contextmanager
def runtime(root, cancelled=lambda: False, *, interpreter_sha=None, manifest_sha=None):
    """Retain every fixed toolkit input and the actual application interpreter."""
    _cancelled(cancelled)
    root = checked_directory(local_path(root))
    selected = _toolkit(LocalModelManifest.load(root / contract.TOOLKIT_MANIFEST,
                        engine=ENGINE, expected_sha256=manifest_sha))
    selected.verify(require_complete=True, require_unlinked=True, cancelled=cancelled)
    python = local_path(sys.executable)
    first, stack = None, ExitStack()
    rows = []
    try:
        for path, expected, maximum in [
                (selected.path, selected.manifest_sha256, 65536),
                *[(selected.asset(name), row['sha256'], row['bytes'])
                  for name, row in contract.ASSETS.items()]]:
            before = regular_file(path)
            if before.st_nlink != 1 or (path != selected.path and before.st_size != maximum):
                raise ModelManifestError('The fixed toolkit file has another size or link identity.')
            stack.enter_context(verified_reader(path, expected_identity=file_identity(before)))
            if digest_file(path, cancelled=cancelled, max_bytes=maximum) != expected:
                raise ModelManifestError('A retained OmniVoice toolkit input changed.')
            rows.append((path, expected, maximum))
        stack.enter_context(verified_reader(python))
        actual_python = digest_file(python, cancelled=cancelled)
        if interpreter_sha is not None and actual_python != interpreter_sha:
            raise ModelManifestError('The registered application Python executable changed.')
        _cancelled(cancelled)
        yield root, python, actual_python, contract.LANGUAGES
    except BaseException as error:
        first = error
    finally:
        for path, expected, maximum in rows:
            try:
                if digest_file(path, max_bytes=maximum) != expected:
                    raise ModelManifestError('A toolkit input changed before complete worker settlement.')
            except BaseException as error:
                first = _retain(first, error, 'Retained toolkit readback also failed')
        try:
            stack.close()
        except BaseException as error:
            first = _retain(first, error, 'Retained toolkit reader close also failed')
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def profile_parameters(manifest, *, cancelled=lambda: False):
    from .kx47_omnivoice import _languages, _reference

    cfg = manifest.settings
    if (manifest.engine != ENGINE or set(dict(manifest.files)) != {WAV, TRANSCRIPT}
            or set(cfg) != PROFILE_FIELDS or type(cfg['profile_format']) is not int
            or cfg['profile_format'] != 2 or cfg['runtime_family'] != contract.FAMILY
            or cfg['runtime'] != runtime_id() or cfg['device'] != 'CPU'
            or cfg['owner_authorized'] is not True or not manifest.personal_noncommercial
            or not manifest.trusted_weights or not manifest.license_accepted
            or type(cfg['toolkit_root']) is not str or not Path(cfg['toolkit_root']).is_absolute()
            or any(type(cfg[key]) is not str or len(cfg[key]) != 64
                   or any(c not in '0123456789abcdef' for c in cfg[key])
                   for key in ('interpreter_sha256', 'toolkit_manifest_sha256'))
            or manifest.revision != digest({'files': dict(manifest.files), 'settings': cfg})):
        raise ModelManifestError('Choose an explicitly prepared OmniVoice AVX2/FMA voice revision.')
    _reference(manifest.asset(WAV), cancelled=cancelled)
    with verified_reader(manifest.asset(TRANSCRIPT)) as stream:
        raw = stream.read(16001)
    if len(raw) > 16000:
        raise ModelManifestError('The OmniVoice transcript exceeds its byte budget.')
    text(raw.decode('utf-8'), 'Exact reference transcript', maximum=4000)
    languages = _languages(cfg['languages'], frozenset(contract.LANGUAGES))
    _cancelled(cancelled)
    return languages


def prepare_profile(recording, transcript, toolkit, destination, *, name, languages,
                    authorized, cancelled=lambda: False, return_manifest_sha=False):
    from .kx47_omnivoice import _languages, _reference

    _cancelled(cancelled)
    if type(return_manifest_sha) is not bool:
        raise ValueError('Choose an explicit manifest receipt mode.')
    if authorized is not True:
        raise PermissionError('Confirm permission to use this reference and the personal OmniVoice weights.')
    name = text(name, 'OmniVoice profile name', maximum=128).strip()
    transcript = text(transcript, 'Exact reference transcript', maximum=4000).strip()
    chosen = _languages(languages, frozenset(contract.LANGUAGES))
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent).stat()
    with _private_stage(destination.parent, '.omnivoice-avx2-profile-') as temporary:
        stage = temporary / 'profile'
        stage.mkdir()
        with runtime(toolkit, cancelled) as (root, python, python_sha, _):
            toolkit_manifest = _toolkit(LocalModelManifest.load(root / contract.TOOLKIT_MANIFEST, engine=ENGINE))
            settings = {'profile_format': 2, 'toolkit_root': str(root), 'owner_authorized': True,
                        'device': 'CPU', 'languages': list(chosen), 'interpreter_sha256': python_sha,
                        'runtime': runtime_id(), 'runtime_family': contract.FAMILY,
                        'toolkit_manifest_sha256': toolkit_manifest.manifest_sha256}
            _, wav_sha = _copy_input(local_path(recording), stage / WAV,
                                    maximum=MAX_REFERENCE_BYTES, cancelled=cancelled)
            _reference(stage / WAV, cancelled=cancelled)
            raw = transcript.encode('utf-8')
            (stage / TRANSCRIPT).write_bytes(raw)
            files = {WAV: wav_sha, TRANSCRIPT: sha256(raw).hexdigest()}
            value = dict(schema_version=1, engine=ENGINE, model_id=name,
                         revision=digest({'files': files, 'settings': settings}),
                         files=files, settings=settings, license=contract.LICENSE,
                         trusted_weights=True, license_accepted=True, personal_noncommercial=True)
            manifest_sha = sha256(_json_bytes(value)).hexdigest()
            atomic_json(stage / 'manifest.json', value)
        prepared = LocalModelManifest.load(stage / 'manifest.json', engine=ENGINE,
                                           expected_sha256=manifest_sha)
        prepared.verify(require_complete=True, require_unlinked=True,
                        max_asset_bytes=MAX_REFERENCE_BYTES + 16000, cancelled=cancelled)
        profile_parameters(prepared, cancelled=cancelled)
        stage_identity = _replacement_identity(checked_directory(stage).lstat())
        _cancelled(cancelled)
        if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
            raise ModelManifestError('The selected profile directory changed during preparation.')

        def publication_cancelled():
            # The shared publisher observes Stop both before admission and
            # after flushing. A callback can rewrite a staged file without
            # changing the directory identity, or replace a reviewed model
            # after the original runtime context has closed. Re-admit the
            # exact runtime and bounded private bytes after each observation,
            # without re-entering the caller during this final authority check.
            _cancelled(cancelled)
            # Progress observers may execute synchronously; do not invoke
            # them between the final hashes and publication.
            with without_progress_observers():
                toolkit_manifest.verify(require_complete=True, require_unlinked=True,
                                        max_asset_bytes=sum(row['bytes'] for row in contract.ASSETS.values()))
                if digest_file(python) != python_sha:
                    raise ModelManifestError('The registered application Python executable changed.')
                prepared.verify(require_complete=True, require_unlinked=True,
                                max_asset_bytes=MAX_REFERENCE_BYTES + 16000)
            return False

        publish_noreplace(stage, destination, cancelled=publication_cancelled,
            expected_stage_identity=stage_identity,
            expected_parent_identity=(parent.st_dev, parent.st_ino))
    path = destination / 'manifest.json'
    return (path, manifest_sha) if return_manifest_sha else path


def borrowed_lease(store, lease, cancelled):
    from ..operations import ResourceBroker, ResourceLease, ResourceUnavailable

    if type(lease) is not ResourceLease:
        raise ResourceUnavailable('This OmniVoice family requires the current admitted speech resource lease.')
    lease.checkpoint()
    root = local_path(store.library_root)
    if (not isinstance(lease.broker, ResourceBroker)
            or lease.broker.root != root / 'runtime' / 'resources'
            or lease.broker.policy_path != root / 'state' / 'operations' / 'resources.json'
            or lease.request.cpu_slots < 2 or lease.request.memory_bytes <= 0):
        raise ResourceUnavailable('Reserve at least two CPU slots and positive memory in this library before synthesis.')

    # A constructed object is not enough: native slot ownership must appear
    # in the real broker inventory with this exact published request.
    broker, request = lease.broker, lease.request
    record = deepcopy(lease.record)
    snapshot = broker.snapshot(cancelled=cancelled)
    actual = [row for row in snapshot['leases'] if row['id'] == lease.id]
    if (actual != [record] or record['owner_pid'] != os.getpid()
            or record['request'] != request.to_dict()):
        raise ResourceUnavailable('The current resource reservation does not match its live broker record.')
    memory_pool = snapshot['limits']['memory_bytes']
    if type(memory_pool) is not int or memory_pool <= 0 or request.memory_bytes != memory_pool:
        raise ResourceUnavailable('Reserve the whole declared memory pool from the live library broker before synthesis.')

    def stopped():
        _cancelled(cancelled)
        lease.checkpoint()
        if lease.broker is not broker or lease.request != request or lease.record != record:
            raise ResourceUnavailable('The admitted speech resource request changed.')
        # Re-read the small typed policy at checkpoints, without rescanning all
        # lease records for every input/hash block. The actual slot stays held.
        # This is cooperative pool exclusion, not a measured RSS/physical cap.
        if broker.limits.memory_bytes != memory_pool:
            raise ResourceUnavailable('The declared memory pool changed after speech admission.')
        return False

    stopped()
    return stopped


def owned_call(command, *, budget, cancelled, cwd, env, watch=()):
    """A pending cleanup cannot release the borrowed lease or any input."""
    try:
        return run_process([str(value) for value in command], budget=budget,
                           cancelled=cancelled, cwd=cwd, env=env, watch=watch,
                           owned_tree=True)
    except AudioCleanupPending as pending:
        first = pending.__cause__ or pending
        owner = pending.cleanup_owner
        while True:
            try:
                if owner.quiescent_event.is_set():
                    break
                wait_for_cleanup(pending)
            except BaseException as error:
                first = _retain(first, error, 'Owned native family settlement also failed')
        raise first.with_traceback(first.__traceback__)


def _worker_result(raw, manifest, language, spoken, rendered):
    """Process success still needs one exact complete native result."""
    if type(raw) is not bytes or len(raw) > 2 * 1024**2:
        raise ModelManifestError('The OmniVoice worker returned an invalid diagnostic stream.')
    prefix = b'OMNIVOICE_AVX2_RESULT '
    rows = [line[len(prefix):] for line in raw.splitlines() if line.startswith(prefix)]
    if len(rows) != 1 or len(rows[0]) > 65536:
        raise ModelManifestError('The complete OmniVoice worker result is absent or repeated.')
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ModelManifestError('The OmniVoice result has duplicate fields.')
            out[key] = value
        return out
    def nonfinite(value):
        raise ModelManifestError('The native result contains a nonfinite number.')
    value = json.loads(rows[0].decode('ascii'), object_pairs_hook=unique, parse_constant=nonfinite)
    if (type(value) is not dict or value.get('schema') != 1 or type(value.get('schema')) is not int
            or value.get('status') != 'GENERATED' or value.get('family') != contract.FAMILY
            or value.get('runtime') != runtime_id() or value.get('language') != language
            or value.get('text_sha256') != sha256(spoken.encode('utf-8')).hexdigest()
            or value.get('transcript_sha256') != dict(manifest.files)[TRANSCRIPT]
            or value.get('reference_sha256') != dict(manifest.files)[WAV]
            or value.get('parameters') != {'steps': 8, 'guidance': 2.0, 'seed': 19, 'cpu_slots': 2}
            or value.get('native_threads') != 2 or type(value.get('native_threads')) is not int
            or value.get('native_version') != contract.VERSION
            or type(value.get('native_language_catalog')) is not dict
            or type(value['native_language_catalog'].get('count')) is not int
            or value.get('native_language_catalog') != contract.catalog.inventory_identity()
            or value.get('inputs_after') != value.get('inputs_before')
            or value.get('cpu_after') != value.get('cpu_before')):
        raise ModelManifestError('The native result differs from the saved OmniVoice request.')
    expected = {name: dict(row) for name, row in contract.ASSETS.items()}
    if value.get('inputs_before') != expected:
        raise ModelManifestError('The native worker used another toolkit inventory.')
    cpu = value.get('cpu_before')
    if (type(cpu) is not dict or cpu.get('slots') != 2 or cpu.get('expected_native_threads') != 2
            or type(cpu.get('selected_mask')) is not int or cpu['selected_mask'].bit_count() != 2
            or cpu.get('observed_mask') != cpu['selected_mask']):
        raise ModelManifestError('The native worker did not retain its two-CPU allowance.')
    capability = contract.validate_capabilities(value.get('capability'),
                                               expected_process_mask=cpu['selected_mask'])
    if capability['system_mask'] != cpu.get('system_mask'):
        raise ModelManifestError('The capability belongs to another native system mask.')
    output = value.get('output')
    if (type(output) is not dict or set(output) != {'bytes', 'sha256', 'frames', 'sample_rate', 'channels'}
            or type(output['bytes']) is not int or output['bytes'] != regular_file(rendered).st_size
            or output['sha256'] != digest_file(rendered, max_bytes=contract.MAX_SAMPLES * 2 + 4096)
            or output['sample_rate'] != contract.RATE or output['channels'] != 1
            or type(output['frames']) is not int or not 1 <= output['frames'] <= contract.MAX_SAMPLES):
        raise ModelManifestError('The native result does not bind the actual output WAV.')
    return value


def synthesize(engine, manifest, languages, spoken, output, *, voice, language, volume,
               cancelled, resource_lease):
    from .model_manifest import offline_environment

    stopped = borrowed_lease(engine.store, resource_lease, cancelled)
    if language not in languages or language not in contract.LANGUAGES:
        raise EngineUnavailable('Choose a language declared by this saved OmniVoice profile and its pinned backend.')
    if not 1 <= len(spoken) <= 400:
        raise ValueError('OmniVoice renders at most 400 characters per segment.')
    volume = _number(volume, 0, 1, 'Speech volume')
    output = _output(output)
    parent = checked_directory(output.parent).stat()
    cfg = manifest.settings
    with _private_stage(output.parent, '.omnivoice-avx2-render-') as stage:
        files = dict(manifest.files)
        for name in (WAV, TRANSCRIPT):
            _, actual = _copy_input(manifest.asset(name), stage / name,
                                    maximum=MAX_REFERENCE_BYTES, cancelled=stopped)
            if actual != files[name]:
                raise ModelManifestError('The approved OmniVoice reference changed.')
        request = {'schema': 1, 'family': contract.FAMILY, 'text': spoken, 'language': language,
                   'reference_sha256': files[WAV], 'transcript_sha256': files[TRANSCRIPT],
                   'toolkit_manifest_sha256': cfg['toolkit_manifest_sha256'],
                   'interpreter_sha256': cfg['interpreter_sha256']}
        incoming, ready = stage / 'request.json', stage / 'speech.wav'
        atomic_json(incoming, request)
        expected_request = sha256(_json_bytes(request)).hexdigest()
        env = offline_environment()
        env.update(TEMP=str(stage), TMP=str(stage), OMP_NUM_THREADS='2',
                   OPENBLAS_NUM_THREADS='2', MKL_NUM_THREADS='2')
        with runtime(cfg['toolkit_root'], stopped, interpreter_sha=cfg['interpreter_sha256'],
                     manifest_sha=cfg['toolkit_manifest_sha256']) as (root, python, _, _):
            # Keep the admitted manifest snapshot; publication must verify its
            # bytes before parsing anything from a potentially changed file.
            toolkit_manifest = _toolkit(LocalModelManifest.load(
                root / contract.TOOLKIT_MANIFEST, engine=ENGINE,
                expected_sha256=cfg['toolkit_manifest_sha256']))
            with ExitStack() as held:
                for path, expected, maximum in [
                        *[(stage / name, files[name], MAX_REFERENCE_BYTES) for name in (WAV, TRANSCRIPT)],
                        (incoming, expected_request, 32768)]:
                    held.enter_context(verified_reader(path))
                    if digest_file(path, cancelled=stopped, max_bytes=maximum) != expected:
                        raise ModelManifestError('A staged OmniVoice input changed before launch.')
                for path in (WORKER, Path(contract.__file__).resolve(),
                             Path(contract.catalog.__file__).resolve(), Path(__file__).resolve()):
                    held.enter_context(verified_reader(path))
                result = owned_call([python, '-I', '-B', '-X', 'utf8', WORKER,
                                     root, incoming, expected_request, ready],
                    budget=AudioBudget(timeout=600, max_output_bytes=8 * 1024**2,
                                       max_log_bytes=2 * 1024**2, threads=2),
                    cancelled=stopped, cwd=stage, env=env, watch=(ready,))
                stopped()
                for name in (WAV, TRANSCRIPT):
                    if digest_file(stage / name, cancelled=stopped,
                                   max_bytes=MAX_REFERENCE_BYTES) != files[name]:
                        raise ModelManifestError('A staged reference changed during synthesis.')
                if digest_file(incoming, cancelled=stopped, max_bytes=32768) != expected_request:
                    raise ModelManifestError('The exact request changed during synthesis.')
            with ExitStack() as held:
                raw_stat = regular_file(ready)
                output_reader = held.enter_context(verified_reader(ready, expected_identity=file_identity(raw_stat)))
                output_change_time = stream_change_time(output_reader)
                receipt = _worker_result(result.stdout, manifest, language, spoken, ready)
                info = _wave_info(ready, cancelled=stopped)
                if ((info['sample_rate'], info['channels'], info['frames']) !=
                        (contract.RATE, 1, receipt['output']['frames'])):
                    raise ModelManifestError('The PCM geometry differs from its native receipt.')
                output_identity = _replacement_identity(raw_stat)
                if volume < 1:
                    adjusted = stage / 'gain.wav'
                    _apply_pcm16_gain(ready, adjusted, volume, stopped)
                    adjusted_stat = regular_file(adjusted)
                    output_reader = held.enter_context(verified_reader(adjusted, expected_identity=file_identity(adjusted_stat)))
                    output_change_time = stream_change_time(output_reader)
                    if _wave_info(adjusted, cancelled=stopped) != info:
                        raise ModelManifestError('OmniVoice gain changed output geometry.')
                    ready, output_identity = adjusted, _replacement_identity(adjusted_stat)
                output_sha256 = sha256_file(ready, cancelled=stopped,
                                            expected_identity=output_identity[:5])
                current, _ = engine._selected(voice, stopped)
                if current.manifest_sha256 != manifest.manifest_sha256:
                    raise ModelManifestError('The registration changed during local synthesis.')
        # Preserve the admitted PCM after readers close for the writable flush.
        def publication_cancelled():
            stopped()
            # Progress observers may execute synchronously; do not invoke
            # them between the final hashes and publication.
            with without_progress_observers():
                engine._current_registration(manifest)
                # No caller callback may run between the final input checks
                # and PCM admission. The native context has already closed;
                # registration identity alone does not pin the files on disk.
                toolkit_manifest.verify(require_complete=True, require_unlinked=True,
                                        max_asset_bytes=sum(row['bytes'] for row in contract.ASSETS.values()))
                if digest_file(python) != cfg['interpreter_sha256']:
                    raise ModelManifestError('The registered application Python executable changed.')
                manifest.verify(require_complete=True, require_unlinked=True,
                                max_asset_bytes=MAX_REFERENCE_BYTES + 16000)
                engine._current_registration(manifest)
                if _replacement_identity(regular_file(ready)) != output_identity:
                    raise ModelManifestError('Publication stage changed before admission.')
                with verified_reader(ready, expected_identity=output_identity[:5]) as stream:
                    if stream_change_time(stream) != output_change_time:
                        raise ModelManifestError('OmniVoice output changed after validation.')
                    if sha256_file(ready, expected_identity=output_identity[:5]) != output_sha256:
                        raise ModelManifestError('OmniVoice output changed after validation.')
            return False

        publication_cancelled()
        if not os.path.samestat(parent, checked_directory(output.parent).stat()):
            raise ModelManifestError('The output folder changed during local synthesis.')
        publish_noreplace(ready, output, cancelled=publication_cancelled,
                          expected_stage_identity=output_identity,
                          expected_parent_identity=(parent.st_dev, parent.st_ino))
    return output

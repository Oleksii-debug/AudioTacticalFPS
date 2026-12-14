"""Local OpenVoice enrollment and timbre transfer using the reviewed KX-47 toolkit."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import wave
from zipfile import BadZipFile, ZipFile, ZIP_STORED, ZIP_DEFLATED
from zlib import error as ZlibError

from .cleanup import AudioCleanupPending, PrivateScratchDirectory, retain_failed_private_stage
from .engines import _run as run_engine
from .jobs import (RenderCancelled, _replacement_identity, checked_directory, file_identity,
                   publish_noreplace, regular_file, sha256_file, verified_reader)
from ..native_file_metadata import stream_change_time
from .model_manifest import _digest_snapshot, digest_file, local_path


@contextmanager
def _retained_stage(*, prefix, directory):
    """Keep private scratch until its existing native owner confirms shutdown."""
    stage = PrivateScratchDirectory(prefix=prefix, dir=directory)
    retained = False
    primary = None
    try:
        yield stage.name
    except AudioCleanupPending as exc:
        retained = True
        exc.cleanup_owner.retain_private_stage(stage)
        raise
    except BaseException as exc:
        primary = exc
        raise
    finally:
        if not retained:
            try:
                stage.cleanup()
            except BaseException as cleanup_error:
                retain_failed_private_stage(stage)
                if not isinstance(cleanup_error, Exception) or primary is None:
                    raise
                # Never turn a failed or cancelled voice operation into a
                # different failure merely because private scratch remains.
                primary.add_note('KX-47 private scratch cleanup failed; local cleanup is still required.')


SCRIPT_SHA256 = '5361c999a885995d56ac49725a7ae3f81a8785ead0e4a65db0821c0ded96fd55'
MAX_INPUT_BYTES = 256 * 1024**2
MAX_PROFILE_BYTES = 16 * 1024**2
MAX_MODEL_BYTES = 512 * 1024**2
MAX_REFERENCES = 8
_ENCODER = 'tone_ref_encoder_q8.onnx'
_CONVERTERS = ('tone_converter.deterministic.onnx', 'tone_converter.fp32.onnx', 'tone_converter_q8.onnx')
_OPTIMIZED = 'offline-optimized'


_WORKER = r'''
from hashlib import sha256
from pathlib import Path
import sys
from types import ModuleType
import wave

script, expected, action, output, models, *sources = sys.argv[1:]
script, output, models = map(Path, (script, output, models))
with script.open('rb') as stream:
    source = stream.read(512 * 1024 + 1)
if len(source) > 512 * 1024 or sha256(source).hexdigest() != expected:
    raise RuntimeError('The reviewed KX-47 script changed before launch.')

def offline(event, args):
    if event in ('socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'):
        raise PermissionError('KX-47 enrollment and transfer use local files only.')

sys.addaudithook(offline)
# Execute exactly the bytes that passed verification, not a second path read.
module = ModuleType('<run_path>')
module.__file__ = str(script)
module.__package__ = ''
module.__cached__ = None
sys.modules[module.__name__] = module
original_argv0 = sys.argv[0]
try:
    sys.argv[0] = str(script)
    exec(compile(source, str(script), 'exec', dont_inherit=True), module.__dict__)
finally:
    sys.argv[0] = original_argv0
toolkit = module.__dict__
engine = toolkit['CrossLanguageVoice'](threads=1)
engine.engine.models = models
if action == 'enroll':
    toolkit['save_profile'](output, engine.enroll(list(map(Path, sources))))
    toolkit['load_profile'](output)
else:
    recording, profile = map(Path, sources)
    signal = engine.convert((toolkit['decode_audio'](recording, 600),),
                            toolkit['load_profile'](profile))
    import numpy as np
    if (not isinstance(signal, np.ndarray) or signal.ndim != 1 or not signal.size
            or signal.dtype.kind != 'f' or not np.isfinite(signal).all()):
        raise ValueError('OpenVoice returned invalid PCM.')
    # Saturate instead of wrapping at the signed PCM16 boundary. Promote
    # float16 before multiplication so 32767 cannot round to 32768.
    signal = np.clip(signal, -1, 1).astype(np.result_type(signal.dtype, np.float32), copy=False)
    pcm = (signal * 32767).round().astype('<i2')
    if not pcm.any():
        raise ValueError('OpenVoice returned silent PCM.')
    pcm = pcm.tobytes()
    with wave.open(str(output), 'wb') as stream:
        stream.setparams((1, 2, toolkit['RATE'], 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
'''


def _stopped(cancelled):
    if cancelled():
        raise InterruptedError('KX-47 voice operation cancelled.')


def _read_wav(path, *, minimum=0, maximum=None, cancelled=lambda: False, fingerprint=False,
              transfer_result=False):
    _stopped(cancelled)
    try:
        with verified_reader(path) as source, wave.open(source, 'rb') as stream:
            rate, frames = stream.getframerate(), stream.getnframes()
            if (not 8000 <= rate <= 192000 or frames == 0 or frames < minimum * rate
                    or stream.getnchannels() not in (1, 2)
                    or stream.getsampwidth() not in (1, 2, 3, 4)):
                raise ValueError('Choose a PCM WAV recording of sufficient length.')
            if maximum is not None and frames > maximum * rate:
                raise ValueError(f'Choose a PCM WAV recording up to {maximum} seconds to retain the full selection.')
            start = source.tell()
            frame_bytes = stream.getnchannels() * stream.getsampwidth()
            stream.setpos(frames - 1)
            if len(stream.readframes(2)) != frame_bytes:
                raise ValueError('The selected WAV recording is incomplete.')
            # wave.getnframes() rounds down a partial declared PCM frame.
            # Check the data header even if that incomplete tail is absent.
            source.seek(start - 8)
            header = source.read(8)
            if (len(header) != 8 or header[:4] != b'data'
                    or int.from_bytes(header[4:], 'little') != frames * frame_bytes):
                raise ValueError('The selected WAV recording is incomplete.')
            # Bind the Python wave view to the same complete-container rules
            # used by Studio/FFmpeg, including chunks after the first data.
            from .ffmpeg import wav_info
            container = wav_info(path, expected_identity=file_identity(os.fstat(source.fileno())),
                                 allowed_sample_widths=(1, 2, 3, 4))
            if (container.rate, container.channels, container.frames, container.data_size) != (
                    rate, stream.getnchannels(), frames, frames * frame_bytes):
                raise ValueError('The selected WAV recording has inconsistent PCM geometry.')
            # Integer PCM8 is unsigned; the other supported widths are signed.
            # Inspect audio only, not nonzero RIFF headers or metadata. Bound
            # memory and allow cancellation even for a long silent recording.
            stream.rewind()
            silence = b'\x80' if stream.getsampwidth() == 1 else b'\x00'
            remaining = frames
            # Enrollment distinguishes recordings by PCM geometry and content,
            # not by arbitrary RIFF metadata. Transfer keeps its early exit.
            checksum = sha256() if fingerprint else None
            has_signal = False
            while remaining:
                _stopped(cancelled)
                count = min(remaining, 65536)
                block = stream.readframes(count)
                _stopped(cancelled)
                if len(block) != count * frame_bytes:
                    raise ValueError('The selected WAV recording is incomplete.')
                remaining -= count
                if not has_signal and block.strip(silence):
                    has_signal = True
                if checksum is not None:
                    checksum.update(block)
                elif has_signal:
                    break
            if not has_signal:
                raise ValueError('The selected WAV recording is silent.')
            _stopped(cancelled)
            # The pinned transfer worker writes mono PCM16, not the broad
            # integer PCM geometry admitted for user-selected references.
            if transfer_result and (stream.getnchannels(), stream.getsampwidth()) != (1, 2):
                raise ValueError('OpenVoice transfer output must be mono PCM16.')
            if checksum is not None:
                return (rate, stream.getnchannels(), stream.getsampwidth(), frames, checksum.hexdigest())
    except (EOFError, wave.Error) as exc:
        raise ValueError('Choose a readable PCM WAV recording.') from exc


def _copy_input(source, destination, *, maximum, cancelled):
    _stopped(cancelled)
    before = regular_file(source)
    if not 0 < before.st_size <= maximum:
        raise ValueError('The selected KX-47 input exceeds its byte allowance.')
    size, checksum = 0, sha256()
    with verified_reader(source, expected_identity=file_identity(before)) as incoming:
        _stopped(cancelled)
        with destination.open('xb') as outgoing:
            while block := incoming.read(1024**2):
                _stopped(cancelled)
                size += len(block)
                if size > maximum:
                    raise ValueError('The selected KX-47 input exceeds its byte allowance.')
                checksum.update(block)
                outgoing.write(block)
    _stopped(cancelled)
    if size != before.st_size:
        raise ValueError('A selected recording or profile changed during preparation.')
    return size, checksum.hexdigest()


def _check_profile(path, *, generated=False):
    limit = 8192 if generated else MAX_PROFILE_BYTES
    if not 0 < regular_file(path).st_size <= limit:
        raise ValueError('KX-47 did not produce a bounded OpenVoice profile.' if generated else
                         'Use a valid, bounded KX-47 OpenVoice profile.')
    try:
        with ZipFile(path) as archive:
            needed = {'version.npy', 'speaker.npy'}
            members = [item for item in archive.infolist() if item.filename in needed]
            if (len(members) != 2 or {item.filename for item in members} != needed
                    or any(not 0 < item.file_size <= 4096 or item.flag_bits & 1
                           or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for item in members)
                    or (generated and len(archive.infolist()) != 2)):
                raise ValueError('Use a valid, bounded KX-47 OpenVoice profile.')
            for item in members:
                with archive.open(item) as stream:
                    if len(stream.read(4097)) != item.file_size:
                        raise ValueError('Use a valid, bounded KX-47 OpenVoice profile.')
    except (BadZipFile, EOFError, NotImplementedError, RuntimeError, ZlibError) as exc:
        raise ValueError('Use a valid, bounded KX-47 OpenVoice profile.') from exc


def _model_selection(root, action):
    source = checked_directory(root / 'Моделі' / 'OpenVoiceV2')
    names = [_ENCODER]
    if action == 'transfer':
        converter = next((name for name in _CONVERTERS if os.path.lexists(source / name)), None)
        if converter is None:
            raise ValueError('The selected KX-47 installation has no OpenVoice V2 tone converter.')
        names.append(converter)
    marker = os.path.lexists(source / _OPTIMIZED)
    if marker:
        regular_file(source / _OPTIMIZED)
    return source, names, marker


def _runtime_files(root, python, cancelled):
    root = checked_directory(local_path(root))
    script = local_path(root / 'Інструменти' / 'перенести_голос.py')
    executable = local_path(python or root / '.venv-host' / 'Scripts' / 'python.exe')
    if digest_file(script, cancelled=cancelled, max_bytes=512 * 1024) != SCRIPT_SHA256:
        raise ValueError('Choose the KX-47 installation with the reviewed OpenVoice script.')
    return root, script, executable, digest_file(executable, cancelled=cancelled)


def openvoice_transfer_identity(root, *, python=None, cancelled=lambda: False):
    """Review the local script, interpreter and selected converter for future reuse."""
    root, _, _, interpreter = _runtime_files(root, python, cancelled)
    directory, names, optimized = _model_selection(root, 'transfer')
    weights, total = {}, 0
    for name in names:
        checksum, size = _digest_snapshot(directory / name, max_bytes=MAX_MODEL_BYTES - total,
                                          cancelled=cancelled)
        if size == 0:
            raise ValueError('The selected KX-47 model is empty.')
        weights[name] = checksum
        total += size
    return {'script_sha256': SCRIPT_SHA256, 'interpreter_sha256': interpreter,
            'weights': weights, 'offline_optimized': optimized}


def _capture_models(root, stage, action, cancelled):
    source, names, optimized = _model_selection(root, action)
    models = checked_directory(stage / 'models', create=True)
    selected = checked_directory(models / 'OpenVoiceV2', create=True)
    files, total = {}, 0
    for name in names:
        count, files[name] = _copy_input(source / name, selected / name, maximum=MAX_MODEL_BYTES - total,
                                         cancelled=cancelled)
        total += count
    if optimized:
        # This upstream toggle selects ONNX optimization settings by existence.
        (selected / _OPTIMIZED).touch()
    return models, dict(weights=files, offline_optimized=optimized)


def _staged_model_paths(models, identity):
    """Check that the worker can select only the captured model inventory."""
    directory = checked_directory(checked_directory(models) / 'OpenVoiceV2')
    expected = dict(identity['weights'])
    if identity['offline_optimized']:
        expected[_OPTIMIZED] = sha256(b'').hexdigest()
    if {entry.name for entry in directory.iterdir()} != set(expected):
        raise ValueError('The staged OpenVoice model inventory changed.')
    return [(directory / name, checksum) for name, checksum in expected.items()]


def _run(root, paths, output, *, action, python, cancelled, progress,
         expected_runtime=None, expected_profile_sha256=None):
    _stopped(cancelled)
    # The named-profile route already uses this semantic NPZ admission. Import
    # locally because the validator shares MAX_PROFILE_BYTES with this module.
    from .openvoice_npz import check_embedding
    root, script, executable, interpreter = _runtime_files(root, python, cancelled)
    output = local_path(output, must_exist=False)
    suffix = '.npz' if action == 'enroll' else '.wav'
    if output.suffix.casefold() != suffix:
        raise ValueError(f'Choose a {suffix} output filename.')
    checked_directory(output.parent)
    if os.path.lexists(output):
        raise FileExistsError('The voice output already exists. Choose a new name.')
    parent = output.parent.stat()
    with _retained_stage(prefix='.kx47-', directory=output.parent) as temp:
        stage = Path(temp)
        ready, identities, size = [], [], 0
        pcm_identities = set()
        if progress:
            progress('Preparing exact local KX-47 inputs')
        for index, source in enumerate(paths):
            profile = action == 'transfer' and index == 1
            extension = '.npz' if profile else '.wav'
            candidate = stage / (str(index + 1) + extension)
            count, identity = _copy_input(source, candidate, maximum=min(MAX_INPUT_BYTES - size,
                MAX_PROFILE_BYTES if profile else MAX_INPUT_BYTES), cancelled=cancelled)
            size += count
            if profile:
                if expected_profile_sha256 is not None and identity != expected_profile_sha256:
                    raise ValueError('The selected voice embedding changed before use.')
                _check_profile(candidate)
                check_embedding(candidate, identity, cancelled=cancelled)
            else:
                pcm_identity = _read_wav(candidate, minimum=1.5 if action == 'enroll' else .5,
                          maximum=60 if action == 'enroll' else 600, cancelled=cancelled,
                          fingerprint=action == 'enroll')
                if action == 'enroll':
                    if identity in identities:
                        raise ValueError('Select each distinct WAV reference once; duplicate recording bytes add no evidence.')
                    if pcm_identity in pcm_identities:
                        raise ValueError('Select distinct WAV references; identical PCM audio adds no evidence even with different metadata.')
                    pcm_identities.add(pcm_identity)
            ready.append(candidate)
            identities.append(identity)
        models, model_identity = _capture_models(root, stage, action, cancelled)
        runtime_identity = dict(model_identity, script_sha256=SCRIPT_SHA256, interpreter_sha256=interpreter)
        if expected_runtime is not None and runtime_identity != expected_runtime:
            raise ValueError('The local OpenVoice runtime changed. Review and register its new version.')
        result = stage / ('result' + suffix)
        env = {key: os.environ[key] for key in ('SystemRoot', 'SYSTEMDRIVE', 'WINDIR', 'PATH', 'LANG')
               if key in os.environ}
        env.update(TEMP=str(stage), TMP=str(stage), TMPDIR=str(stage), HF_HUB_OFFLINE='1',
                   HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1',
                   ORT_DISABLE_TELEMETRY='1',
                   OMP_NUM_THREADS='1', OMP_THREAD_LIMIT='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
        if progress:
            progress('Creating the local OpenVoice timbre profile' if action == 'enroll'
                     else 'Transferring the selected timbre to local speech')
        try:
            # Re-admit the copied inputs after progress callbacks and keep
            # their reader fences active until the child finishes. A changed
            # stage must not produce an output with the original input receipt.
            with ExitStack() as guard:
                for candidate, expected in zip(ready, identities):
                    _stopped(cancelled)
                    guard.enter_context(verified_reader(candidate))
                    if digest_file(candidate, cancelled=cancelled, max_bytes=MAX_INPUT_BYTES) != expected:
                        raise ValueError('A staged KX-47 input changed before launch.')
                # The converter selects a model and optimization mode by
                # filename. The copied weights and marker are also inputs to
                # the child, not merely metadata for the returned receipt.
                for model, expected in _staged_model_paths(models, model_identity):
                    _stopped(cancelled)
                    guard.enter_context(verified_reader(model))
                    if digest_file(model, cancelled=cancelled, max_bytes=MAX_MODEL_BYTES) != expected:
                        raise ValueError('A staged OpenVoice model changed before launch.')
                _staged_model_paths(models, model_identity)
                # The interpreter is a trusted executable, not just receipt metadata.
                # Re-admit both entry files after all preparation callbacks and
                # hold the existing reader fences across the child lifetime.
                for entry, expected, limit in ((script, SCRIPT_SHA256, 512 * 1024),
                                               (executable, interpreter, None)):
                    _stopped(cancelled)
                    guard.enter_context(verified_reader(entry))
                    if digest_file(entry, cancelled=cancelled, max_bytes=limit) != expected:
                        raise ValueError('The KX-47 entry files changed before launch.')
                run_engine([executable, '-I', '-B', '-c', _WORKER, script, SCRIPT_SHA256,
                            action, result, models, *ready], cwd=stage, env=env, output=result,
                           timeout=600, cancelled=cancelled)
                _stopped(cancelled)
                _staged_model_paths(models, model_identity)
            # Bind structure, signal and semantic review to the same output
            # bytes as the final receipt. Release readers before Windows rename.
            result_stat = regular_file(result)
            result_identity = file_identity(result_stat)
            publication_identity = _replacement_identity(result_stat)
            with verified_reader(result, expected_identity=result_identity) as result_reader:
                result_change_time = stream_change_time(result_reader)
                if action == 'enroll':
                    _check_profile(result, generated=True)
                else:
                    _read_wav(result, cancelled=cancelled, transfer_result=True)
                if (digest_file(script, cancelled=cancelled, max_bytes=512 * 1024) != SCRIPT_SHA256
                        or digest_file(executable, cancelled=cancelled) != interpreter):
                    raise ValueError('The KX-47 entry files changed during the operation.')
                if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                    raise ValueError('The selected output directory changed during the operation.')
                identity = digest_file(result, cancelled=cancelled)
                if action == 'enroll':
                    # Validate the exact output receipt, not only the ZIP structure
                    # or a successful child exit, before exposing a reusable profile.
                    check_embedding(result, identity, cancelled=cancelled)
            if file_identity(regular_file(result)) != result_identity:
                raise RuntimeError('The staged KX-47 result changed before publication.')
            # The first publication cancellation probe may run after the
            # reviewed reader closes. Keep the original stage and parent
            # identities, rather than admitting whichever bytes exist then.
            def publication_cancelled():
                _stopped(cancelled)
                # Windows ordinary stat uses creation time. A same-size edit
                # with restored mtime can otherwise retain the original receipt.
                if _replacement_identity(regular_file(result)) != publication_identity:
                    raise ValueError('Publication stage changed before admission.')
                if sha256_file(result, expected_identity=result_identity,
                               expected_change_time=result_change_time) != identity:
                    raise ValueError('The staged KX-47 result digest changed before publication.')
                return False

            publish_noreplace(result, output, cancelled=publication_cancelled,
                              expected_stage_identity=publication_identity,
                              expected_parent_identity=(parent.st_dev, parent.st_ino))
        except RenderCancelled as exc:
            raise InterruptedError('KX-47 voice operation cancelled.') from exc
    return {'output': str(output), 'sha256': identity, 'inputs_sha256': identities, 'runtime_model': model_identity,
            'runtime_script_sha256': SCRIPT_SHA256, 'operation': action, 'engine': 'KX-47 OpenVoice V2'}


def create_voice_profile(root, recordings, output, *, python=None, cancelled=lambda: False, progress=None,
                         expected_runtime=None):
    """Create a reusable OpenVoice embedding from explicit same-speaker PCM references."""
    _stopped(cancelled)
    if not isinstance(recordings, (list, tuple)) or not 1 <= len(recordings) <= MAX_REFERENCES:
        raise ValueError(f'Choose one to {MAX_REFERENCES} local WAV recordings of the same speaker.')
    sources = []
    for path in recordings:
        _stopped(cancelled)
        sources.append(local_path(path))
    _stopped(cancelled)
    if len(set(sources)) != len(sources) or any(path.suffix.casefold() != '.wav' for path in sources):
        raise ValueError('Select each local WAV reference once.')
    return _run(root, sources, output, action='enroll', python=python, cancelled=cancelled, progress=progress,
                expected_runtime=expected_runtime)


def transfer_voice_profile(root, recording, profile, output, *, python=None, cancelled=lambda: False, progress=None,
                           expected_runtime=None, expected_profile_sha256=None):
    """Apply a reviewed OpenVoice profile to one existing local speech recording."""
    _stopped(cancelled)
    recording = local_path(recording)
    _stopped(cancelled)
    profile = local_path(profile)
    _stopped(cancelled)
    if recording.suffix.casefold() != '.wav' or profile.suffix.casefold() != '.npz':
        raise ValueError('Choose a local speech WAV and an OpenVoice NPZ profile.')
    return _run(root, (recording, profile), output, action='transfer', python=python,
                cancelled=cancelled, progress=progress, expected_runtime=expected_runtime,
                expected_profile_sha256=expected_profile_sha256)

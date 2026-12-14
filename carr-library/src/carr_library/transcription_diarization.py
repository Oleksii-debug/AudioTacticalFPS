"""Apply one reviewed, local native diarization pass to an exact recording.

The retained ASR job and the caller's subtitle project are never changed. Native
speaker IDs describe this recording only, not a person's identity. There is no
download, qualification-script dependency, remote fallback, or chunk relabelling.
"""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, replace
from hashlib import sha256
import math
import os
from pathlib import Path
import platform
import re
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from .audio import capture_process, media_worker
from .audio.capture_types import AudioBudget, AudioCancelled, AudioCleanupPending
from .audio.ffmpeg import wav_info
from .audio.jobs import (RenderCancelled, atomic_json, checked_directory, file_identity, publish_new,
                         verified_reader)
from .audio.model_manifest import LocalModelManifest, digest_file, local_path, offline_environment
from .operations import ResourceBroker, ResourceCancelled, ResourceRequest, ResourceStateError
from . import transcription_subtitles as subtitles
from .transcription_state import MAX_JOB_BYTES, check_cancelled, content_hash, regular

PROTOCOL = 'nemo-speech-diarize/1'
ENGINE = 'nemo-diarization'
MODEL_ID = 'nvidia/Nemotron-3-Diarization'
MAX_RTTM_BYTES = 16 * 1024**2
MAX_SPEAKERS = 8
LOG_BYTES = 64 * 1024
_TIME = re.compile(r'[0-9]{1,6}(?:\.[0-9]{1,3})?\Z')


AUDIO_STREAM_ERROR = 'The recording has multiple audio tracks. Extract the intended track and transcribe it before speaker detection.'


class AmbiguousDiarizationAudio(ValueError):
    """A subtitle source without an unambiguous audio stream."""


@dataclass(frozen=True)
class ReviewedDiarizationRuntime:
    manifest: LocalModelManifest
    executable: Path
    model: Path
    libraries: Path | None
    platform: str
    # An application admission limit, not a measured model quality guarantee.
    max_duration_ms: int = subtitles.MAX_DURATION_MS


def inspect_runtime(manifest, *, expected_sha256=None, cancelled=lambda: False):
    """Verify an explicitly selected complete pack without executing its code."""
    check_cancelled(cancelled)
    value = LocalModelManifest.load(manifest, engine=ENGINE, expected_sha256=expected_sha256)
    settings = value.settings
    required = {'protocol', 'executable', 'model', 'platform'}
    if (set(settings) - required - {'libraries'} or not required <= set(settings)
            or settings['protocol'] != PROTOCOL or value.model_id != MODEL_ID
            or settings['platform'] not in ('windows-x86_64', 'linux-x86_64')):
        raise ValueError('Choose a reviewed Nemotron 3 native diarization pack for this protocol.')
    value.verify(cancelled=cancelled, require_complete=True, require_unlinked=True)
    executable, model = value.asset(settings['executable']), value.asset(settings['model'])
    expected_name = 'nemo-speech.exe' if settings['platform'] == 'windows-x86_64' else 'nemo-speech'
    if executable.name != expected_name or model.suffix.lower() != '.gguf':
        raise ValueError('The reviewed pack must name its native executable and local GGUF model.')
    libraries = value.directory(settings['libraries']) if 'libraries' in settings else None
    check_cancelled(cancelled)
    return ReviewedDiarizationRuntime(value, executable, model, libraries, settings['platform'])


def _host_platform():
    if platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('This reviewed native diarization profile requires an x86-64 host.')
    if os.name == 'nt':
        return 'windows-x86_64'
    if platform.system() == 'Linux':
        return 'linux-x86_64'
    raise ValueError('Select a supported local Windows or Linux diarization runtime.')


def _require_avx_features(query):
    # Microsoft IsProcessorFeaturePresent: PF_XSAVE_ENABLED=17,
    # PF_AVX_INSTRUCTIONS_AVAILABLE=39, PF_AVX2_INSTRUCTIONS_AVAILABLE=40.
    # Unknown features fail closed. This is not a full x86-64-v3 certificate.
    if not all(bool(query(feature)) for feature in (17, 39, 40)):
        raise ValueError('The local native diarization runtime requires available XSAVE, AVX and AVX2 support.')


def _cpu_preflight(host):
    if host == 'windows-x86_64':
        import ctypes
        from ctypes import wintypes
        query = ctypes.WinDLL('kernel32', use_last_error=True).IsProcessorFeaturePresent
        query.argtypes, query.restype = [wintypes.DWORD], wintypes.BOOL
        _require_avx_features(query)
        return
    # Read the kernel's advertised usable features, not a vendor/model name.
    # The bounded read also refuses an unavailable or incomplete capability view.
    try:
        with Path('/proc/cpuinfo').open('rb') as stream:
            raw = stream.read(8 * 1024**2 + 1)
    except OSError as error:
        raise ValueError('Cannot confirm native AVX/AVX2 support on this Linux host.') from error
    if len(raw) > 8 * 1024**2:
        raise ValueError('The Linux CPU capability view exceeds its read bound.')
    flags = [set(line.split(b':', 1)[1].split()) for line in raw.splitlines()
             if line.split(b':', 1)[0].strip() == b'flags' and b':' in line]
    if not flags or any(not {b'xsave', b'avx', b'avx2'} <= row for row in flags):
        raise ValueError('The local native diarization runtime requires available XSAVE, AVX and AVX2 support.')


def _milliseconds(token):
    if not _TIME.fullmatch(token):
        raise ValueError('Native RTTM requires bounded nonnegative millisecond timings.')
    whole, _, fraction = token.partition('.')
    return int(whole) * 1000 + int(fraction.ljust(3, '0') or '0')


def _observation(raw, project, recording_id, *, cancelled):
    """Admit exact standard RTTM, including a successful empty speech result."""
    if len(raw) > MAX_RTTM_BYTES:
        raise ValueError('The native speaker output exceeds 16 MiB.')
    rows, speakers = [], set()
    offset = 0
    while offset < len(raw):
        check_cancelled(cancelled)
        # Four UTF-8 bytes per character, plus an optional CRLF. Search a
        # bounded row instead of decoding and splitting the entire output.
        end = raw.find(b'\n', offset, offset + 4098)
        terminated = end != -1
        if not terminated:
            end = len(raw)
            if end - offset > 4096:
                raise ValueError('Invalid bounded native RTTM row.')
        chunk = raw[offset:end]
        offset = end + 1
        if terminated and chunk.endswith(b'\r'):
            chunk = chunk[:-1]
        try:
            line = chunk.decode('utf-8')
        except UnicodeError as error:
            raise ValueError('The native speaker output is not UTF-8.') from error
        if len(line) > 1024 or any(c not in ' \t' and not c.isprintable() for c in line):
            raise ValueError('Invalid bounded native RTTM row.')
        if not line.strip(' \t'):
            continue
        fields = re.split(r'[ \t]+', line.strip(' \t'))
        if (len(fields) != 10 or fields[:3] != ['SPEAKER', recording_id, '1']
                or fields[5:7] != ['<NA>', '<NA>'] or fields[8:] != ['<NA>', '<NA>']):
            raise ValueError('Native RTTM does not belong to the selected single recording.')
        speaker = subtitles._text(fields[7], 128)
        if speaker == '<NA>' or ';' in speaker or any(c.isspace() for c in speaker):
            raise ValueError('Invalid native speaker label.')
        start, length = _milliseconds(fields[3]), _milliseconds(fields[4])
        if not 0 <= start < start + length <= project['duration_ms']:
            raise ValueError('Native speaker timing exceeds the exact recording duration.')
        speakers.add(speaker)
        if len(rows) >= subtitles.MAX_CUES or len(speakers) > MAX_SPEAKERS:
            raise ValueError('Native speaker output exceeds the interval or eight-speaker limit.')
        rows.append(dict(speaker=speaker, start_ms=start, end_ms=start + length))
    check_cancelled(cancelled)
    return dict(schema='res07-observation-v1', role='hypothesis', origin='observed_output',
        media_sha256=project['source']['input_sha256'], duration_ms=project['duration_ms'],
        text=None, cues=None, speakers=rows)


def _run(args, **kwargs):
    try:
        return capture_process.run_process([str(arg) for arg in args], owned_tree=True, **kwargs)
    except AudioCleanupPending as error:
        # Do not release the stage, read leases or resource reservation early.
        capture_process.wait_for_cleanup(error)
        raise
    except AudioCancelled as error:
        raise InterruptedError('Local speaker detection cancelled; the project was not changed.') from error


def _pcm(source, stage, *, cancelled, budget, progress, ffmpeg=None):
    """Reuse the admitted local decoder for containers the native CLI cannot read."""
    try:
        info = wav_info(source)
    except ValueError:
        info = None
    if info is not None and info.rate <= 96000:
        return source, info
    if progress is not None:
        progress('decoding')
    target = stage / 'decoded.wav'
    with media_worker.processors(selected=ffmpeg, cancelled=cancelled) as (binary, probe, _):
        container, _, streams = media_worker.probe_media(probe, source, cancelled=cancelled, budget=budget)
        # The subtitle source binds the container hash, not an audio stream.
        # Equal-duration tracks can contain different speakers; never guess one.
        if len(streams) != 1:
            raise AmbiguousDiarizationAudio(AUDIO_STREAM_ERROR)
        with verified_reader(source) as incoming:
            media_worker.check_declared_extent(incoming, container, cancelled=cancelled)
            if container == 'ogg':
                media_worker.check_ogg_extent(incoming, cancelled=cancelled)
            elif container == 'mp3':
                media_worker.check_mp3_extent(incoming, cancelled=cancelled)
            command = [binary, '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
                '-max_alloc', str(budget.max_alloc_bytes), '-threads', str(budget.threads),
                *media_worker.input_options(container), '-i', source,
                '-map', '0:' + str(streams[0].index), '-vn', '-sn', '-dn',
                '-map_metadata', '-1', '-map_chapters', '-1', '-threads', str(budget.threads),
                '-c:a', 'pcm_s16le', '-ar', '16000', '-ac', '1', '-f', 'wav', '-rf64', 'auto', target]
            _run(command, cancelled=cancelled, budget=budget, watch=(stage,))
    info = wav_info(target)
    if info.rate != 16000 or info.channels != 1:
        raise ValueError('Decoded diarization input differs from the selected PCM profile.')
    return target, info


def _environment(runtime, stage, threads):
    environment = offline_environment()
    for key in tuple(environment):
        if key.upper() in {'LD_PRELOAD', 'LD_AUDIT', 'LD_LIBRARY_PATH', 'PYTHONPATH', 'PYTHONHOME'} \
                or key.upper().startswith('DYLD_'):
            environment.pop(key, None)
    directories = [str(runtime.executable.parent)]
    if runtime.libraries is not None:
        directories.append(str(runtime.libraries))
        if runtime.platform == 'linux-x86_64':
            environment['LD_LIBRARY_PATH'] = str(runtime.libraries)
    environment.update(PATH=os.pathsep.join(directories),
        NEMO_SPEECH_MODEL_DIR=str(stage / 'cache'),
        TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage),
        XDG_CACHE_HOME=str(stage / 'cache'),
        OMP_NUM_THREADS=str(threads), MKL_NUM_THREADS=str(threads),
        OPENBLAS_NUM_THREADS=str(threads), NO_COLOR='1')
    return environment


def _inference_options(mode, duration_ms):
    """Bound the opt-in full-attention path to the measured short-clip range."""
    if type(mode) is not str or mode not in ('streaming', 'full-attention'):
        raise ValueError('Choose a supported local speaker detection mode.')
    if mode == 'full-attention':
        if type(duration_ms) is not int or not 1 <= duration_ms <= subtitles.MAX_FULL_ATTENTION_MS:
            raise ValueError('Full-attention speaker detection is limited to 30-second recordings.')
        return ['--offline']
    return ['--preset', 'v3-offline']


def diarize_project(project, media, manifest, *, expected_manifest_sha256, private_root,
                    cancelled=lambda: False, timeout=3600, progress=None, broker=None, ffmpeg=None,
                    inference_mode='streaming'):
    """Return a complete revised project, or leave the input untouched on failure.

    The selected original file must match the subtitle source hash. Decoded
    duration must round to that exact source duration; no clipping or time warp
    repairs a mismatch. The default remains one stateful full-file pass.
    Explicit full-attention is limited to the currently measured short-clip range.
    An explicitly selected FFmpeg executable is used only when decoding is needed.
    """
    if type(timeout) not in (int, float) or not 1 <= timeout <= 604800:
        raise ValueError('Choose a speaker detection deadline between one second and seven days.')
    content_hash(expected_manifest_sha256)
    started = time.monotonic()
    def stopped():
        if time.monotonic() - started >= timeout:
            raise TimeoutError('Local speaker detection exceeded its selected time allowance.')
        return cancelled()
    check_cancelled(stopped)
    subtitles.validate_project(project, cancelled=stopped)
    original_project = subtitles._bytes(project, cancelled=stopped)
    snapshot = deepcopy(project)
    if not 0 < snapshot['duration_ms'] <= subtitles.MAX_DURATION_MS:
        raise ValueError('Choose a recording with a positive bounded duration for speaker detection.')
    inference_options = _inference_options(inference_mode, snapshot['duration_ms'])
    root = checked_directory(private_root)
    root_info = root.stat()
    root_identity = (root_info.st_dev, root_info.st_ino)
    def current():
        check_cancelled(stopped)
        info = checked_directory(root).stat()
        if (info.st_dev, info.st_ino) != root_identity:
            raise ValueError('The selected library changed during speaker detection.')
    if progress is not None:
        progress('verifying')
    runtime = inspect_runtime(manifest, expected_sha256=expected_manifest_sha256, cancelled=stopped)
    host = _host_platform()
    if runtime.platform != host:
        raise ValueError('The selected diarization runtime belongs to another operating system.')
    _cpu_preflight(host)
    media = local_path(media)
    source_info = regular(media)
    if not 0 < source_info.st_size <= MAX_JOB_BYTES:
        raise ValueError('Choose a nonempty original recording within the transcription input byte limit.')
    current()
    work_root = checked_directory(root / 'runtime', create=True)
    if work_root.is_relative_to(runtime.manifest.root):
        raise ValueError('Keep the reviewed diarization pack separate from writable library runtime data.')
    try:
        coordinator = broker or ResourceBroker.for_app(root, cancelled=stopped)
        if (coordinator.root != root / 'runtime/resources'
                or coordinator.policy_path != root / 'state/operations/resources.json'):
            raise ResourceStateError('The resource coordinator belongs to a different library.')
        limits = coordinator.limits
        if limits.memory_bytes <= 0:
            raise ValueError('Configure a positive shared memory allowance before speaker detection.')
        # Input capture, decoded mono PCM, bounded RTTM/observation and free reserve.
        disk = 2 * source_info.st_size + math.ceil(snapshot['duration_ms'] / 1000 * 32000) + 64 * 1024**2
        request = ResourceRequest(cpu_slots=limits.cpu_slots, memory_bytes=limits.memory_bytes,
            disk_bytes=disk, disk_path=work_root)
        with coordinator.reserve(request, operation_id='diarization:' + uuid4().hex,
                cancelled=stopped, timeout=min(60, timeout)) as lease:
            def running_cancelled():
                return stopped() or lease.cancelled()
            check_cancelled(running_cancelled)
            current()
            with TemporaryDirectory(prefix='diarization-', dir=work_root) as temporary:
                stage = Path(temporary)
                # The native CLI sees this name only after its bytes validate as
                # WAV. FFprobe identifies other captures by their content.
                captured = stage / 'recording.wav'
                with ExitStack() as readers:
                    readers.enter_context(verified_reader(media, expected_identity=file_identity(source_info)))
                    # Keep every reviewed runtime asset's change-time identity
                    # through native settlement, including auxiliary DLL/SO and
                    # configuration files. A changed file restored byte-for-byte
                    # must not evade the independent pre/post checksum checks.
                    readers.enter_context(verified_reader(runtime.manifest.path))
                    for name, _ in runtime.manifest.files:
                        check_cancelled(running_cancelled)
                        readers.enter_context(verified_reader(runtime.manifest.asset(name)))
                    publish_new(media, captured, cancelled=running_cancelled,
                                expected_identity=file_identity(source_info))
                    # Bind the captured container before the decoding observer and
                    # keep its identity through the decoder and native settlement.
                    readers.enter_context(verified_reader(captured))
                    checksum = digest_file(captured, cancelled=running_cancelled, max_bytes=source_info.st_size)
                    if checksum != snapshot['source']['input_sha256']:
                        raise ValueError('The selected media differs from the subtitle project original recording.')
                    remaining = max(.05, timeout - (time.monotonic() - started))
                    budget = AudioBudget(timeout=remaining, max_output_bytes=disk,
                        max_log_bytes=LOG_BYTES, max_staging_files=16,
                        threads=max(1, min(2, limits.cpu_slots)))
                    try:
                        pcm, info = _pcm(captured, stage, cancelled=running_cancelled, budget=budget,
                                         progress=progress, ffmpeg=ffmpeg)
                    except InterruptedError as error:
                        if not running_cancelled():
                            raise
                        raise InterruptedError('Local speaker detection cancelled; the project was not changed.') from error
                    duration_ms = (info.frames * 1000 * 2 + info.rate) // (2 * info.rate)
                    if duration_ms != snapshot['duration_ms']:
                        raise ValueError('The decoded recording duration does not match the subtitle project.')
                    pcm_hash = digest_file(pcm, cancelled=running_cancelled, max_bytes=disk)
                    if pcm != captured:
                        readers.enter_context(verified_reader(pcm))
                    recording_id = 'recording_' + snapshot['source']['input_sha256'][:32]
                    native_stage = checked_directory(stage / 'native', create=True)
                    output = native_stage / 'speakers.rttm'
                    if progress is not None:
                        progress('detecting_speakers')
                    runtime.manifest.verify(cancelled=running_cancelled,
                        require_complete=True, require_unlinked=True)
                    _run([runtime.executable, 'diarize', pcm, '--model', runtime.model,
                        '--backend', 'cpu', *inference_options, '--no-batching',
                        '--format', 'rttm', '--recording-id', recording_id, '--output', output],
                        cancelled=running_cancelled,
                        budget=replace(budget, max_output_bytes=MAX_RTTM_BYTES),
                        watch=(native_stage,), cwd=native_stage,
                        env=_environment(runtime, native_stage, budget.threads))
                    check_cancelled(running_cancelled)
                    # Bind the actual child output before any synchronous progress
                    # observer can change it. Retain its identity through settlement.
                    readers.enter_context(verified_reader(output))
                    raw = subtitles._read(output, running_cancelled)
                    if progress is not None:
                        progress('validating_speakers')
                    observation = _observation(raw, snapshot, recording_id, cancelled=running_cancelled)
                    if digest_file(pcm, cancelled=running_cancelled, max_bytes=disk) != pcm_hash:
                        raise ValueError('The decoded recording changed during speaker detection.')
                    if digest_file(captured, cancelled=running_cancelled,
                            max_bytes=source_info.st_size) != checksum:
                        raise ValueError('The captured recording changed during speaker detection.')
                    runtime.manifest.verify(cancelled=running_cancelled,
                        require_complete=True, require_unlinked=True)
                    if digest_file(media, cancelled=running_cancelled,
                            max_bytes=source_info.st_size) != checksum:
                        raise ValueError('The original recording changed during speaker detection.')
                    annotation = stage / 'observation.json'
                    subtitles._bytes(observation, cancelled=running_cancelled)
                    atomic_json(annotation, observation, limit=subtitles.MAX_BYTES,
                                guard=lambda: check_cancelled(running_cancelled))
                    result = subtitles.import_speakers(snapshot, annotation, cancelled=running_cancelled)
                    inventory = dict(runtime.manifest.files)
                    result['speaker_annotation'] = dict(mode='native_intervals',
                        scope='observed_intervals', media_sha256=checksum,
                        sha256=subtitles._observation_digest(observation, cancelled=running_cancelled),
                        observation=observation,
                        runtime=dict(engine=ENGINE, protocol=PROTOCOL,
                            model_id=runtime.manifest.model_id, model_revision=runtime.manifest.revision,
                            manifest_sha256=runtime.manifest.manifest_sha256,
                            executable_sha256=inventory[runtime.manifest.settings['executable']],
                            model_sha256=inventory[runtime.manifest.settings['model']],
                            decoded_sha256=pcm_hash, rttm_sha256=sha256(raw).hexdigest()))
                    if inference_mode == 'full-attention':
                        result['speaker_annotation']['runtime']['inference_mode'] = inference_mode
                    subtitles.validate_project(result, cancelled=running_cancelled)
                # All native processes and input read leases settled before acceptance.
                check_cancelled(running_cancelled)
                current()
                if subtitles._bytes(project, cancelled=running_cancelled) != original_project:
                    raise ValueError('The subtitle project changed during speaker detection; run it again.')
                return result
    except (ResourceCancelled, RenderCancelled, AudioCancelled) as error:
        raise InterruptedError('Local speaker detection cancelled; the project was not changed.') from error

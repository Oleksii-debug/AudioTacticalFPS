"""Explicit local microphone capture through the configured FFmpeg runtime.

DirectShow discovery does not record. A capture needs a device from the current
inventory and a separate caller action. Completed PCM and its relative receipt
live in ordinary private state, so existing backups retain them without another
archive format. No microphone, model, driver or network fallback is selected.

Upstream device contract: https://ffmpeg.org/ffmpeg-devices.html#dshow
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp
import threading
import time
import wave
from uuid import uuid4
from types import SimpleNamespace

from .recording_process import (CaptureBudget as AudioBudget, AudioCancelled,
                                AudioError, AudioUnavailable, integer, run_process)
from .cleanup import AudioCleanupPending, pending_cleanup
from .jobs import (publish_new as publish_file, publish_noreplace, sha256_file, verified_reader,
                   file_identity, checked_directory, project_lock)
from .runtime import resolve_ffmpeg
from .managed import ManagedProjects
from ..ingest.writer_guard import exclusive_writer
from ..durable_state import atomic_json, local_path, read_json, regular

_CAPTURE = threading.Lock()
_ID = re.compile(r'[0-9a-f]{32}')
_HASH = re.compile(r'[0-9a-f]{64}')
MAX_CAPTURE_PARTS = 128
MAX_RECORDING_SEGMENTS = MAX_CAPTURE_PARTS
MAX_PAUSED_SECONDS = 24 * 3600
_SEGMENT = re.compile(r'segment-(?:00[0-9]|0[1-9][0-9]|1[01][0-9]|12[0-7])\.wav\Z')
_FRAME_NOTICE = 'Retained PCM frames only; paused wall time is omitted. Review joins before use.'


def is_recording_stage_name(name):
    return type(name) is str and (name in ('capture.wav', 'part.wav') or _SEGMENT.fullmatch(name) is not None)


def _text(value, label, maximum=512):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 for char in value)):
        raise ValueError(f'Invalid {label}.')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError(f'Invalid Unicode in {label}.') from exc
    return value


def _digest(path, cancelled=lambda: False):
    # The same source reader used by production rejects replacement and denies
    # Windows writes/deletes while the exact selected bytes are being hashed.
    return sha256_file(path, cancelled=cancelled,
                       expected_identity=file_identity(regular(path)))


@dataclass(frozen=True)
class RecordingDevice:
    id: str
    name: str
    alternative: str

    def __post_init__(self):
        _text(self.name, 'microphone name')
        _text(self.alternative, 'DirectShow device identity', 2048)
        if (not self.alternative.startswith('@device_')
                or any(char in self.alternative for char in ':=\"\'')
                or self.id != sha256(self.alternative.encode('utf-8')).hexdigest()):
            raise ValueError('The microphone needs an unambiguous DirectShow alternative identity.')


def parse_devices(raw):
    if not isinstance(raw, bytes) or len(raw) > 512 * 1024:
        raise ValueError('Microphone discovery exceeded its diagnostic allowance.')
    found, selected, section = {}, None, None
    for line in raw.decode('utf-8', errors='strict').splitlines():
        if 'DirectShow audio devices' in line:
            section = 'audio'
        elif 'DirectShow video devices' in line:
            section = 'video'
        match = re.search(r'"([^"\r\n]+)"\s*\((audio|video)\)\s*$', line)
        legacy = re.search(r'\]\s+"([^"\r\n]+)"\s*$', line)
        if match is not None:
            selected = match[1] if match[2] == 'audio' else None
        elif 'Alternative name' in line:
            alternative = re.search(r'Alternative name\s+"([^"\r\n]+)"\s*$', line)
            if selected is not None:
                if alternative is None:
                    raise ValueError('The microphone inventory has an invalid alternative identity.')
                value = alternative[1]
                device = RecordingDevice(sha256(value.encode('utf-8')).hexdigest(), selected, value)
                if device.id in found:
                    raise ValueError('The microphone inventory repeats a device identity.')
                found[device.id] = device
                if len(found) > 128:
                    raise ValueError('The microphone inventory exceeds its device allowance.')
            selected = None
        elif legacy is not None:
            selected = legacy[1] if section == 'audio' else None
    return tuple(found.values())


@dataclass(frozen=True)
class RecordingOptions:
    max_seconds: int = 600
    sample_rate: int = 48000
    channels: int = 1
    max_bytes: int = 512 * 1024 * 1024

    def __post_init__(self):
        integer(self.max_seconds, 'Recording duration limit', 1, 21600)
        if type(self.sample_rate) is not int or self.sample_rate not in (16000, 24000, 44100, 48000):
            raise ValueError('Choose a supported recording sample rate.')
        integer(self.channels, 'Recording channels', 1, 2)
        integer(self.max_bytes, 'Recording byte allowance', 4096, 2 * 1024**3)
        if self.max_seconds * self.sample_rate * self.channels * 2 + 4096 > self.max_bytes:
            raise ValueError('The selected recording duration exceeds its PCM byte allowance.')


def _validate_current_recording_receipt(value, *, recording_id=None):
    """Validate a saved recording declaration without opening files or devices."""
    identity = value.get('id') if type(value) is dict else None
    if (type(identity) is not str or _ID.fullmatch(identity) is None
            or (recording_id is not None and recording_id != identity)):
        raise ValueError('Invalid recording receipt identity.')
    fields = {'schema', 'id', 'filename', 'title', 'created',
              'source', 'ffmpeg_sha256', 'audio', 'limits', 'completion'}
    schema = value.get('schema')
    if schema in ('carr-recording/2', 'carr-recording/3'):
        fields.add('retake')
    if schema == 'carr-recording/3':
        fields.add('capture')
    if (set(value) != fields
            or schema not in ('carr-recording/1', 'carr-recording/2', 'carr-recording/3')
            or value['filename'] != identity + '.wav'
            or type(value['limits']) is not dict
            or set(value['limits']) != {'max_seconds', 'sample_rate', 'channels', 'max_bytes'}
            or type(value['ffmpeg_sha256']) is not str
            or _HASH.fullmatch(value['ffmpeg_sha256']) is None
            or value['completion'] not in (('stopped', 'duration-limit', 'device-ended',
                'segment-limit', 'pause-timeout') if schema == 'carr-recording/3'
                else ('stopped', 'duration-limit', 'device-ended'))):
        raise ValueError('Invalid recording receipt.')
    _text(value['title'], 'recording title')
    source = value['source']
    if (type(source) is not dict or set(source) != {'kind', 'backend', 'device_id', 'name'}
            or source['kind'] != 'microphone' or source['backend'] != 'dshow'
            or type(source['device_id']) is not str or _HASH.fullmatch(source['device_id']) is None):
        raise ValueError('Invalid recording source receipt.')
    _text(source['name'], 'recording device name')
    options = RecordingOptions(**value['limits'])
    _text(value['created'], 'recording timestamp', 100)
    try:
        created = datetime.fromisoformat(value['created'])
    except ValueError:
        raise ValueError('Invalid recording timestamp.') from None
    if created.utcoffset() is None or created.utcoffset().total_seconds() != 0:
        raise ValueError('The recording timestamp must identify UTC.')
    audio = value['audio']
    if (type(audio) is not dict or set(audio) != {'sha256', 'size_bytes', 'sample_rate',
            'channels', 'frames', 'sample_width', 'duration_seconds'}
            or type(audio['sha256']) is not str or _HASH.fullmatch(audio['sha256']) is None
            or any(type(audio[key]) is not int for key in ('size_bytes', 'sample_rate', 'channels', 'frames', 'sample_width'))
            or not 44 <= audio['size_bytes'] <= options.max_bytes
            or audio['sample_rate'] != options.sample_rate or audio['channels'] != options.channels
            or audio['sample_width'] != 2 or not 0 < audio['frames'] <= options.max_seconds * options.sample_rate
            or audio['size_bytes'] < 44 + audio['frames'] * audio['channels'] * audio['sample_width']
            or type(audio['duration_seconds']) not in (int, float)
            or audio['duration_seconds'] != audio['frames'] / options.sample_rate):
        raise ValueError('Invalid recording audio receipt.')
    if schema == 'carr-recording/2' or (schema == 'carr-recording/3' and value['retake'] is not None):
        retake = value['retake']
        if (type(retake) is not dict or set(retake) != {'origin_id', 'previous_id', 'previous_sha256'}
                or any(type(retake[key]) is not str or _ID.fullmatch(retake[key]) is None
                       or retake[key] == identity for key in ('origin_id', 'previous_id'))
                or type(retake['previous_sha256']) is not str
                or _HASH.fullmatch(retake['previous_sha256']) is None):
            raise ValueError('Invalid recording retake receipt.')
    if schema == 'carr-recording/3':
        capture = value['capture']
        if (type(capture) is not dict or set(capture) != {'parts', 'pause_count', 'pcm_sha256'}
                or type(capture['parts']) is not list
                or not 1 <= len(capture['parts']) <= MAX_CAPTURE_PARTS
                or type(capture['pause_count']) is not int
                or not 0 <= capture['pause_count'] <= MAX_CAPTURE_PARTS + 1
                or type(capture['pcm_sha256']) is not str
                or _HASH.fullmatch(capture['pcm_sha256']) is None):
            raise ValueError('Invalid paused recording receipt.')
        frames = 0
        for part in capture['parts']:
            if (type(part) is not dict or set(part) != {'frames', 'pcm_sha256'}
                    or type(part['frames']) is not int or not 0 < part['frames'] <= audio['frames']
                    or type(part['pcm_sha256']) is not str
                    or _HASH.fullmatch(part['pcm_sha256']) is None):
                raise ValueError('Invalid paused recording part.')
            frames += part['frames']
        if frames != audio['frames']:
            raise ValueError('Paused recording parts do not cover the retained PCM.')
    return value



def validate_recording_receipt(value, *, recording_id=None):
    """Decode the two exact historical v2 shapes without translating receipts."""
    segmented_fields = {'schema', 'id', 'filename', 'title', 'created', 'source',
        'ffmpeg_sha256', 'audio', 'limits', 'completion', 'segments', 'monitoring', 'timeline'}
    if (type(value) is not dict or value.get('schema') != 'carr-recording/2'
            or set(value) != segmented_fields):
        return _validate_current_recording_receipt(value, recording_id=recording_id)
    # The common v1 fields have identical semantics. Only the closed incoming
    # segmented-v2 shape gets this additional passive range/monitor decoder.
    common = {key: item for key, item in value.items() if key not in {'segments', 'monitoring', 'timeline'}}
    common['schema'] = 'carr-recording/1'
    _validate_current_recording_receipt(common, recording_id=recording_id)
    audio = value['audio']
    segments = value['segments']
    if (type(segments) is not list or not 1 <= len(segments) <= MAX_RECORDING_SEGMENTS
            or value['timeline'] != _FRAME_NOTICE):
        raise ValueError('Invalid recording segment receipt.')
    position = 0
    for index, segment in enumerate(segments):
        if (type(segment) is not dict or set(segment) != {'start_frame', 'frames', 'pcm_sha256', 'ended_by'}
                or type(segment['start_frame']) is not int or segment['start_frame'] != position
                or type(segment['frames']) is not int or not 0 < segment['frames'] <= audio['frames'] - position
                or type(segment['pcm_sha256']) is not str or _HASH.fullmatch(segment['pcm_sha256']) is None
                or segment['ended_by'] not in ('paused', 'stopped', 'duration-limit', 'device-ended')
                or index < len(segments) - 1 and segment['ended_by'] != 'paused'):
            raise ValueError('Invalid contiguous recording segment range.')
        position += segment['frames']
    if position != audio['frames']:
        raise ValueError('Recording segments do not cover the retained PCM frames.')
    monitoring = value['monitoring']
    if (type(monitoring) is not dict or set(monitoring) != {
            'enabled', 'output_identity', 'submitted_frames', 'dropped_frames'}
            or type(monitoring['enabled']) is not bool
            or any(type(monitoring[key]) is not int or not 0 <= monitoring[key] <= position
                   for key in ('submitted_frames', 'dropped_frames'))
            or monitoring['submitted_frames'] + monitoring['dropped_frames'] > position
            or monitoring['enabled'] and (type(monitoring['output_identity']) is not str
                or _HASH.fullmatch(monitoring['output_identity']) is None)
            or not monitoring['enabled'] and (monitoring['output_identity'] is not None
                or monitoring['submitted_frames'] or monitoring['dropped_frames'])):
        raise ValueError('Invalid recording monitoring receipt.')
    return value

def verify_recording_segments(path, value, *, cancelled=lambda: False):
    """Validate exact retained PCM ranges without activating a runtime/device."""
    from .ffmpeg import wav_info
    validate_recording_receipt(value)
    if 'segments' not in value:
        RecordingService._verify_capture_parts(path, value, cancelled)
        return
    with verified_reader(path) as stream:
        audio, info = value['audio'], wav_info(path)
        if (info.rate, info.channels, info.frames) != (
                audio['sample_rate'], audio['channels'], audio['frames']):
            raise ValueError('Recording segment format differs from its retained PCM.')
        stream.seek(info.data_offset)
        width = info.channels * 2
        for segment in value['segments']:
            digest, remaining = sha256(), segment['frames']
            while remaining:
                if cancelled():
                    raise AudioCancelled('Recording segment verification cancelled.')
                count = min(remaining, 32768)
                data = stream.read(count * width)
                if len(data) != count * width:
                    raise ValueError('A retained recording segment is truncated.')
                digest.update(data)
                remaining -= count
            if digest.hexdigest() != segment['pcm_sha256']:
                raise ValueError('A retained recording segment differs from its frame hash.')


REFERENCE_KIND = 'microphone-recording'


def recording_reference(value):
    if type(value) is not dict:
        raise ValueError('Invalid recording source receipt.')
    receipt = {key: item for key, item in value.items() if key not in ('path', 'monitor')}
    validate_recording_receipt(receipt)
    return {'kind': REFERENCE_KIND, 'asset': 'recording-' + receipt['id'] + '.wav',
            'receipt': receipt}


def validate_recording_reference(value, *, original_text=None, source_id=None):
    if (type(value) is not dict or set(value) != {'kind', 'asset', 'receipt'}
            or value['kind'] != REFERENCE_KIND):
        raise ValueError('Invalid retained microphone source reference.')
    receipt = validate_recording_receipt(value['receipt'])
    expected = 'recording-' + receipt['id'] + '.wav'
    if value['asset'] != expected:
        raise ValueError('The recording source must use its owned relative WAV asset.')
    if original_text is not None and original_text != '[sound ' + expected + ']\n':
        raise ValueError('The Studio original differs from its retained recording source.')
    expected_source = 'recording:' + receipt['id'] + ':' + receipt['audio']['sha256']
    if source_id is not None and source_id != expected_source:
        raise ValueError('The Studio source identity differs from its recording receipt.')
    return value



def unverified_recording_files(library_root, *, cancelled=lambda: False):
    """List inert final/interrupted originals without decoding or activation."""
    library = local_path(library_root, exists=True)
    root = local_path(library / 'state' / 'studio' / 'recordings', root=library)
    if not os.path.lexists(root):
        return ()
    before = regular(root, directory=True)
    identity = before.st_dev, before.st_ino
    result, count, total = [], 0, 0

    def add(path):
        nonlocal total
        path = local_path(path, root=root, exists=True)
        info = regular(path)
        if info.st_size > 2 * 1024**3:
            raise ValueError('An interrupted recording exceeds its original byte allowance.')
        total += info.st_size
        if total > 32 * 1024**3:
            raise ValueError('The recovery recordings exceed their aggregate byte allowance.')
        result.append(path)

    with os.scandir(root) as entries:
        for entry in entries:
            if cancelled():
                raise AudioCancelled('Recording recovery inventory cancelled.')
            count += 1
            if count > 30000:
                raise ValueError('The recording inventory exceeds its item allowance.')
            if re.fullmatch(r'\.pending-recording-[A-Za-z0-9_-]+', entry.name):
                directory = local_path(entry.path, root=root, exists=True)
                info = regular(directory, directory=True)
                owned = info.st_dev, info.st_ino
                with os.scandir(directory) as children:
                    for index, child in enumerate(children, 1):
                        if cancelled():
                            raise AudioCancelled('Recording recovery inventory cancelled.')
                        count += 1
                        if (count > 30000 or index > MAX_RECORDING_SEGMENTS + 2
                                or not is_recording_stage_name(child.name)):
                            raise ValueError('An interrupted recording contains an unsupported artifact.')
                        add(Path(child.path))
                info = regular(directory, directory=True)
                if (info.st_dev, info.st_ino) != owned:
                    raise ValueError('The interrupted recording directory changed during inventory.')
                continue
            path = Path(entry.path)
            if path.suffix != '.wav' or _ID.fullmatch(path.stem) is None:
                continue
            if os.path.lexists(root / (path.stem + '.json')):
                continue
            add(path)
    after = regular(local_path(root, root=library, exists=True), directory=True)
    if (after.st_dev, after.st_ino) != identity:
        raise ValueError('The selected recording namespace changed during inventory.')
    return tuple(sorted(result))


_PENDING_CAPTURES = set()
_PENDING_CAPTURE_LOCK = threading.Lock()


class _CaptureReservation:
    """Own one existing capture lock and staging until native cleanup is known.

    The cross-thread context is intentional: native cleanup is owned by the
    process runner, and its daemon may release this reservation after the
    submitting executor worker has returned. This is the same recording lock
    path and global admission lock used for ordinary captures.
    """
    def __init__(self, root, progress_hub=None):
        from filelock import FileLock, Timeout
        self.root = local_path(root, exists=True)
        info = regular(self.root, directory=True)
        self.root_identity = (info.st_dev, info.st_ino)
        self.directory = None
        self.directory_identity = None
        self.runtime_context = None
        self.owner = None
        self.identity = uuid4().hex
        self.admission = self.lease = None
        self.deferred = False
        self.closed = False
        self.cleanup_error = None
        self.release_retry_required = False
        self.activity = None
        self._guard = threading.Lock()
        self.lock = None
        # Retry a failed release only for a new explicit capture, never an
        # active reservation whose actual native owner is still running.
        with _PENDING_CAPTURE_LOCK:
            retained = tuple(_PENDING_CAPTURES)
        release_pending = False
        for reservation in retained:
            if reservation.release_retry_required and not reservation.close():
                release_pending = True
        if not _CAPTURE.acquire(blocking=False):
            if release_pending:
                raise RuntimeError('Previous recording cleanup could not release its admission lock. Retry Start; no microphone was opened.')
            raise RuntimeError('Another microphone recording or cleanup is active. Confirm it has stopped first.')
        try:
            path = self.root / '.recording.lock'
            if os.path.lexists(path):
                regular(path)
            self.lock = FileLock(path, timeout=0, mode=0o600, thread_local=False)
            try:
                self.lock.acquire()
            except Timeout:
                raise RuntimeError('Another microphone recording or cleanup owns this library.') from None
        except BaseException:
            _CAPTURE.release()
            raise
        try:
            if progress_hub is not None:
                self.activity = progress_hub.media_activity()
                self.activity.__enter__()
        except BaseException:
            self.lock.release()
            _CAPTURE.release()
            raise
        with _PENDING_CAPTURE_LOCK:
            _PENDING_CAPTURES.add(self)

    def admit(self, context):
        lease = context.__enter__()
        self.admission, self.lease = context, lease
        return lease

    def bind_runtime(self, path):
        if self.runtime_context is not None:
            raise RuntimeError('The capture runtime is already retained.')
        context = verified_reader(path)
        context.__enter__()
        self.runtime_context = context

    def release_runtime(self):
        context, self.runtime_context = self.runtime_context, None
        if context is not None:
            context.__exit__(None, None, None)

    def staging(self):
        if self.directory is None:
            self.directory = Path(mkdtemp(prefix='.pending-recording-', dir=self.root))
            info = regular(self.directory, directory=True)
            self.directory_identity = (info.st_dev, info.st_ino)
        return self.directory

    def retain(self, owner):
        with self._guard:
            self.owner = owner
            self.deferred = True
        # Register only a plain callback. The process runner owns every native
        # termination attempt; neither wx nor the capture executor waits here.
        owner.add_quiescent_callback(self.close)

    def close(self):
        with self._guard:
            if self.closed:
                return True
            if self.owner is not None and not self.owner.quiescent:
                return False
            try:
                self.release_runtime()
            except (OSError, RuntimeError, ValueError) as exc:
                self.cleanup_error = str(exc)
            try:
                if self.directory is not None and os.path.lexists(self.directory):
                    root_info = regular(local_path(self.root, exists=True), directory=True)
                    local_path(self.directory, root=self.root, exists=True)
                    info = regular(self.directory, directory=True)
                    if ((root_info.st_dev, root_info.st_ino) != self.root_identity
                            or (info.st_dev, info.st_ino) != self.directory_identity):
                        self.cleanup_error = 'The private recording stage changed identity; its current path was retained.'
                        self.release_retry_required = True
                        return False
                    children = []
                    with os.scandir(self.directory) as entries:
                        for entry in entries:
                            if not is_recording_stage_name(entry.name) or len(children) >= MAX_RECORDING_SEGMENTS + 2:
                                raise ValueError('The private capture stage contains an unknown file; it was retained.')
                            regular(entry.path)
                            children.append(Path(entry.path))
                    for path in children:
                        path.unlink()
                    self.directory.rmdir()
            except (OSError, ValueError) as exc:
                # Native silence is already established. Leave failed cleanup
                # exact and inert; it must not erase a committed original.
                self.cleanup_error = str(exc)
            if self.admission is not None:
                try:
                    self.admission.__exit__(None, None, None)
                except Exception as exc:
                    # Do not forget an unreleased owned admission context.
                    # A later explicit capture may retry this exact release.
                    self.cleanup_error = str(exc)
                    self.release_retry_required = True
                    return False
                self.admission = self.lease = None
            try:
                self.lock.release()
            except Exception as exc:
                self.cleanup_error = str(exc)
                self.release_retry_required = True
                return False
            self.release_retry_required = False
            self.closed = True
            _CAPTURE.release()
            if self.activity is not None:
                try:
                    self.activity.__exit__(None, None, None)
                except Exception as exc:
                    self.cleanup_error = str(exc)
                self.activity = None
        with _PENDING_CAPTURE_LOCK:
            _PENDING_CAPTURES.discard(self)
        return True


class RecordingService:
    def __init__(self, library_root, *, runtime=None, ffmpeg=None, progress_hub=None, resource_broker=None):
        self.library_root = local_path(library_root, exists=True)
        library_info = regular(self.library_root, directory=True)
        self.root = local_path(self.library_root / 'state' / 'studio' / 'recordings')
        # Namespace creation uses the existing outer backup/publication guard.
        # An already-running backup cannot miss a newly created recording root.
        with exclusive_writer(self.library_root):
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory_info = regular(self.root, directory=True)
        self._roots = ((library_info.st_dev, library_info.st_ino), (directory_info.st_dev, directory_info.st_ino))
        if runtime is not None and ffmpeg is not None:
            raise ValueError('Select one configured FFmpeg runtime.')
        self.runtime, self.ffmpeg = runtime, ffmpeg
        self.progress_hub = progress_hub
        self.resource_broker = resource_broker
        self._devices, self._engine_hash = {}, None
        self._outputs = {}

    def _validate_root(self):
        library = regular(local_path(self.library_root, exists=True), directory=True)
        directory = regular(local_path(self.root, root=self.library_root, exists=True), directory=True)
        if ((library.st_dev, library.st_ino), (directory.st_dev, directory.st_ino)) != self._roots:
            raise ValueError('The recording library changed. Reopen the recording window.')

    def _runtime(self):
        self._validate_root()
        selected = getattr(self.runtime, 'ffmpeg', self.ffmpeg)
        binary = resolve_ffmpeg(selected)
        if binary is None:
            raise AudioUnavailable('Choose an installed local FFmpeg executable before microphone discovery.')
        self.runtime = SimpleNamespace(ffmpeg=str(binary))
        return self.runtime

    def devices(self, *, cancelled=lambda: False):
        self._devices, self._engine_hash = {}, None
        if os.name != 'nt':
            raise AudioUnavailable('Microphone recording currently requires Windows DirectShow and a configured local FFmpeg build.')
        self._runtime()
        identity = _digest(self.runtime.ffmpeg, cancelled)
        result = run_process([self.runtime.ffmpeg, '-hide_banner', '-nostdin', '-list_devices', 'true',
                              '-f', 'dshow', '-i', 'dummy'],
            budget=AudioBudget(timeout=15, max_log_bytes=512 * 1024),
            cancelled=cancelled, allow_failure=True, owned_tree=True)
        if result.returncode not in (0, 1):
            raise AudioUnavailable('The local FFmpeg device inspection failed. Check the configured Windows runtime.')
        devices = parse_devices(result.stderr)
        if not devices:
            raise AudioUnavailable('No identifiable microphone was reported. Check Windows microphone permission and the FFmpeg DirectShow build, then refresh devices.')
        if _digest(self.runtime.ffmpeg, cancelled) != identity:
            raise ValueError('The FFmpeg runtime changed during device discovery. Refresh devices.')
        self._devices, self._engine_hash = {item.id: item for item in devices}, identity
        return devices

    def monitor_devices(self, *, cancelled=lambda: False):
        """Inspect existing outputs; never choose a default or start samples."""
        from .playback import output_devices, PlaybackError
        self._outputs = {}
        if cancelled():
            raise AudioCancelled('Output discovery cancelled.')
        try:
            devices = output_devices()
        except PlaybackError as exc:
            raise AudioUnavailable(str(exc)) from exc
        if cancelled():
            raise AudioCancelled('Output discovery cancelled.')
        self._outputs = {item.id: item for item in devices}
        return devices

    def _new_monitor(self):
        from .playback import PCMPlayer
        return PCMPlayer(progress_hub=self.progress_hub)

    @staticmethod
    def _input_arguments(device):
        return ['-thread_queue_size', '128', '-rtbufsize', '16M', '-f', 'dshow',
                '-i', 'audio=' + device.alternative]

    def capture(self, device_id, *, title='Microphone recording', options=None,
                stop_requested=lambda: False, cancelled=lambda: False, progress=None, retake_of=None,
                monitor=False, monitor_device_id=None, pause_requested=None, state_changed=None):
        options = options or RecordingOptions()
        if not isinstance(options, RecordingOptions):
            raise ValueError('Validated recording options are required.')
        _text(title, 'recording title')
        if not callable(stop_requested) or not callable(cancelled):
            raise ValueError('Recording requires explicit stop and cancel callbacks.')
        if pause_requested is not None and not callable(pause_requested):
            raise ValueError('Pausing requires an explicit callback.')
        if state_changed is not None and not callable(state_changed):
            raise ValueError('Recording state observer must be callable.')
        if type(monitor) is not bool:
            raise ValueError('Choose explicitly whether live monitoring is enabled.')
        output_device = None
        if monitor:
            if type(monitor_device_id) is not int or monitor_device_id not in self._outputs:
                raise ValueError('Refresh outputs and explicitly select a current device for live monitoring.')
            output_device = self._outputs[monitor_device_id]
        elif monitor_device_id is not None:
            raise ValueError('An output device requires explicitly enabled live monitoring.')
        device = self._devices.get(device_id)
        if device is None or self._engine_hash is None:
            raise ValueError('Refresh microphones and explicitly select a current device before Start.')
        if cancelled() or stop_requested():
            raise AudioCancelled('Recording stopped before opening the microphone.')
        if retake_of is not None and (type(retake_of) is not str or _ID.fullmatch(retake_of) is None):
            raise ValueError('Choose an existing saved recording for another take.')
        from ..operations.broker import ResourceBroker
        from ..operations.models import ResourceRequest, ResourceCancelled, ResourceUnavailable
        from .playback import PlaybackError
        self._validate_root()
        reservation = _CaptureReservation(self.root, self.progress_hub)
        admitted, player, saved, pending = False, None, None, None
        try:
            broker = self.resource_broker or ResourceBroker.for_app(self.library_root, cancelled=cancelled)
            if (broker.root != self.library_root / 'runtime' / 'resources'
                    or broker.policy_path != self.library_root / 'state' / 'operations' / 'resources.json'):
                raise ValueError('The recording resource coordinator belongs to another library.')
            if broker.limits.memory_bytes <= 0:
                raise ResourceUnavailable('Configure a positive declared memory allowance before recording.')
            maximum_pcm = options.max_seconds * options.sample_rate * options.channels * 2 + 4096
            devices = ('microphone:' + device.id,)
            if monitor:
                devices += ('winmm-output:' + str(output_device.id),)
            request = ResourceRequest(cpu_slots=1, memory_bytes=256 * 1024**2,
                disk_bytes=maximum_pcm * (2 if pause_requested is not None else 1) + 64 * 1024**2, disk_path=self.root, devices=devices)
            lease = reservation.admit(broker.reserve(request,
                operation_id='capture:' + reservation.identity,
                cancelled=lambda: cancelled() or (not admitted and stop_requested()),
                timeout=60, run_timeout=None))
            admitted = True
            self._validate_root()
            if cancelled() or stop_requested():
                raise AudioCancelled('Recording stopped before opening the microphone.')
            checked_cancelled = lease.cancelled
            previous = self.get(retake_of, cancelled=checked_cancelled) if retake_of is not None else None
            if monitor:
                player = self._new_monitor()
                try:
                    observed = player.start_monitor(sample_rate=options.sample_rate, channels=options.channels,
                        max_frames=options.max_seconds * options.sample_rate, device_id=output_device.id,
                        cancelled=lambda: checked_cancelled() or stop_requested())
                except PlaybackError as exc:
                    if checked_cancelled() or stop_requested():
                        raise AudioCancelled('Recording stopped before opening the microphone.') from exc
                    raise AudioUnavailable(str(exc)) from exc
                if observed.device_name != output_device.name:
                    raise AudioUnavailable('The selected output changed after discovery. Refresh outputs before recording.')
            if checked_cancelled() or stop_requested():
                raise AudioCancelled('Recording stopped before opening the microphone.')
            saved = self._capture(device, title, options, stop_requested, checked_cancelled,
                                  progress, reservation, previous, player, pause_requested, state_changed)
            return saved
        except ResourceCancelled as exc:
            raise AudioCancelled('Recording resource admission was cancelled before opening the microphone.') from exc
        except AudioCleanupPending as exc:
            pending = exc
            raise
        finally:
            owners = [pending.cleanup_owner] if pending is not None else []
            if player is not None:
                try:
                    if saved is not None and not saved['monitor']['error']:
                        player.finish_monitor()
                    else:
                        player.stop()
                except PlaybackError as exc:
                    if saved is not None:
                        saved['monitor']['error'] = str(exc)
                # Reaching an error state is not native quiescence. A timed-out
                # worker or quarantined WinMM handle keeps the exact reservation.
                if not player.monitor_quiescent:
                    delayed = pending_cleanup(player.confirm_monitor_shutdown,
                        message='Live output cleanup is pending; its device reservation remains held.')
                    owners.append(delayed.cleanup_owner)
            if owners:
                owner = owners[0] if len(owners) == 1 else pending_cleanup(
                    lambda: all(item.quiescent for item in owners),
                    message='Capture and live output cleanup are still pending.').cleanup_owner
                reservation.retain(owner)
                if pending is not None and len(owners) == 1:
                    pending.recording_reservation = reservation
                else:
                    pending = AudioCleanupPending(
                        'Recording cleanup is still pending; its devices remain reserved.',
                        cleanup_owner=owner)
                    pending.recording_reservation = reservation
                    if saved is not None:
                        pending.saved_recording = saved
                    raise pending
            if not reservation.deferred:
                reservation.close()

    def _capture(self, device, title, options, stop_requested, cancelled, progress, reservation, previous=None, monitor=None,
                 pause_requested=None, state_changed=None):
        identity = reservation.identity
        output, receipt = self.root / (identity + '.wav'), self.root / (identity + '.json')
        if os.path.lexists(output) or os.path.lexists(receipt):
            raise FileExistsError('The recording identity already exists; no microphone was opened.')
        reservation.bind_runtime(self.runtime.ffmpeg)
        if _digest(self.runtime.ffmpeg, cancelled) != self._engine_hash:
            raise ValueError('The FFmpeg runtime changed. Refresh microphones before recording.')
        budget = AudioBudget(timeout=options.max_seconds + 20, max_output_bytes=options.max_bytes,
                             max_log_bytes=512 * 1024, max_staging_files=4, threads=1)
        if shutil.disk_usage(self.root).free < ((2 if pause_requested is not None else 1)
                * (options.max_seconds * options.sample_rate * options.channels * 2 + 4096)
                + budget.reserve_disk_bytes):
            raise AudioError('There is not enough free space for the selected recording allowance.')

        def report(seconds):
            nonlocal progress
            if progress is not None:
                try:
                    progress(seconds)
                except Exception:
                    progress = None  # An observer cannot destroy captured audio.

        temporary = reservation.staging()
        staged = Path(temporary) / 'capture.wav'
        capture = None
        completion = None
        if pause_requested is not None:
            staged, result, audio, capture, completion = self._capture_sequence(
                device, options, budget, temporary, stop_requested, cancelled, report,
                pause_requested, state_changed, monitor)
        else:
            command = self._capture_command(device, options, budget, staged, options.max_seconds, monitor)
            process_options = {}
            if monitor is not None:
                process_options['pcm'] = lambda data: monitor.feed_pcm(data, cancelled=cancelled)
            result = run_process(command, budget=budget, cancelled=cancelled,
                stop_requested=stop_requested, watch=(staged,), progress=report, cwd=temporary,
                owned_tree=True, **process_options)
            audio = self._audio(staged, options, cancelled)
            if monitor is not None:
                if (result.pcm_bytes != audio['frames'] * options.channels * 2
                        or self._pcm_digest(staged, cancelled) != result.pcm_sha256):
                    raise ValueError('The live PCM stream differs from the retained recording; no result was published.')
        if _digest(self.runtime.ffmpeg, cancelled) != self._engine_hash:
            raise ValueError('The FFmpeg runtime changed during recording; no result was published.')
        value = {'schema': 'carr-recording/1', 'id': identity, 'filename': output.name,
            'title': title, 'created': datetime.now(timezone.utc).isoformat(),
            'source': {'kind': 'microphone', 'backend': 'dshow', 'device_id': device.id, 'name': device.name},
            'ffmpeg_sha256': self._engine_hash, 'audio': audio, 'limits': asdict(options),
            'completion': completion or ('stopped' if result.stopped else 'duration-limit'
                if audio['duration_seconds'] >= options.max_seconds - .1 else 'device-ended')}
        # This is the commit boundary. A late Stop/Cancel cannot erase a
        # validated published original. A receipt failure leaves that WAV
        # available for explicit recovery, never claims successful capture.
        if previous is not None:
            value['schema'] = 'carr-recording/2'
            value['retake'] = {
                'origin_id': (previous.get('retake') or {}).get('origin_id', previous['id']),
                'previous_id': previous['id'], 'previous_sha256': previous['audio']['sha256']}
        if capture is not None:
            value['schema'] = 'carr-recording/3'
            value['capture'] = capture
            value.setdefault('retake', None)
        validate_recording_receipt(value, recording_id=identity)
        verify_recording_segments(staged, value, cancelled=cancelled)
        self._validate_root()
        if cancelled():
            raise AudioCancelled('Recording cancelled before original publication.')
        publish_noreplace(staged, output)
        try:
            # Publication has committed. Verify and hold those exact bytes
            # before acknowledging a receipt; a late Stop cannot remove them.
            with verified_reader(output):
                if self._audio(output, options, lambda: False) != audio:
                    raise ValueError('The recorded original changed during publication.')
                verify_recording_segments(output, value)
                self._validate_root()
                atomic_json(receipt, value)
        except (OSError, ValueError, RuntimeError) as exc:
            raise AudioError(f'The recorded WAV was retained at {output}, but its receipt could not be saved. Preserve the file for recovery.') from exc
        saved = {**value, 'path': str(output)}
        if monitor is not None:
            status = monitor.status()
            saved['monitor'] = {'enabled': True, 'device_id': status.device_id,
                'device_name': status.device_name, 'stream_frames': audio['frames'],
                'pcm_matches_original': True, 'error': result.pcm_error}
        return saved

    def _capture_command(self, device, options, budget, staged, seconds, monitor):
        command = [self.runtime.ffmpeg, '-hide_banner', '-loglevel', 'error', '-n', '-nostats',
            '-max_alloc', str(budget.max_alloc_bytes), '-threads', '1', '-stats_period', '0.1',
            '-progress', 'pipe:2' if monitor is not None else 'pipe:1',
            *self._input_arguments(device), '-map', '0:a:0', '-vn',
            '-c:a', 'pcm_s16le', '-ar', str(options.sample_rate), '-ac', str(options.channels),
            '-t', str(seconds), '-f', 'wav', '-rf64', 'never', str(staged)]
        if monitor is not None:
            command.extend(['-map', '0:a:0', '-vn', '-c:a', 'pcm_s16le',
                '-ar', str(options.sample_rate), '-ac', str(options.channels),
                '-t', str(seconds), '-f', 's16le', 'pipe:1'])
        return command

    def _capture_sequence(self, device, options, budget, temporary, stop_requested, cancelled,
                          progress, pause_requested, state_changed, monitor):
        """Pause closes the existing owned capture tree; resume opens the next part.

        The same reservation and bounded monitor remain owned throughout the
        operation. Only one raw part and the joined PCM are retained at a time.
        Joining copies verified sample bytes; it never decodes/re-encodes audio
        or inserts wall-clock silence. No paused microphone process is retained.
        """
        from dataclasses import replace
        from .ffmpeg import wav_info
        from .recording_process import ProcessResult
        staged, part_path = Path(temporary) / 'capture.wav', Path(temporary) / 'part.wav'
        total_frames = options.max_seconds * options.sample_rate
        parts, frames, pauses, launches = [], 0, 0, 0
        digest, monitor_error, elapsed = sha256(), None, 0.0
        completion = 'device-ended'
        # The original plus the current part can coexist during streaming copy.
        # Admission and disk checks both reserve this same maximum.
        budget = replace(budget, max_output_bytes=2 * (total_frames * options.channels * 2 + 4096))

        def state(value):
            nonlocal state_changed
            if state_changed is not None:
                try:
                    state_changed(value, frames / options.sample_rate)
                except Exception:
                    state_changed = None  # Presentation cannot discard PCM.

        def check_cancel():
            if cancelled():
                raise AudioCancelled('Recording cancelled; unfinished parts discarded.')

        # Exclusive creation in the reservation's private staging directory.
        local_path(temporary, root=self.root, exists=True)
        regular(temporary, directory=True)
        with open(staged, 'xb') as output:
            with wave.open(output, 'wb') as joined:
                joined.setparams((options.channels, 2, options.sample_rate, 0, 'NONE', 'not compressed'))
                while frames < total_frames:
                    check_cancel()
                    if stop_requested():
                        completion = 'stopped'
                        break
                    if pause_requested():
                        if pauses >= MAX_CAPTURE_PARTS + 1:
                            completion = 'segment-limit'
                            break
                        pauses += 1
                        state('paused')
                        paused_at = time.monotonic()
                        while pause_requested() and not stop_requested():
                            check_cancel()
                            if time.monotonic() - paused_at >= MAX_PAUSED_SECONDS:
                                completion = 'pause-timeout'
                                break
                            time.sleep(.05)
                        check_cancel()
                        if stop_requested():
                            completion = 'stopped'
                            break
                        if completion == 'pause-timeout':
                            break
                    if launches >= MAX_CAPTURE_PARTS:
                        completion = 'segment-limit'
                        break
                    check_cancel()
                    if _digest(self.runtime.ffmpeg, cancelled) != self._engine_hash:
                        raise ValueError('The FFmpeg runtime changed before resume. Refresh microphones.')
                    remaining = total_frames - frames
                    seconds = format(remaining / options.sample_rate, '.9f')
                    part_budget = replace(budget, timeout=remaining / options.sample_rate + 20)
                    command = self._capture_command(device, options, part_budget, part_path, seconds, monitor)
                    pause_latched = False

                    def stop_part():
                        nonlocal pause_latched
                        if pause_requested():
                            pause_latched = True
                        return stop_requested() or pause_latched

                    def report_part(seconds):
                        progress(min(total_frames, frames + seconds * options.sample_rate) / options.sample_rate)

                    process_options = {}
                    if monitor is not None:
                        process_options['pcm'] = lambda data: monitor.feed_pcm(data, cancelled=cancelled)
                    state('recording')
                    check_cancel()
                    # A pause arriving during the state callback still must not
                    # open a device just to close it again.
                    if pause_requested():
                        continue
                    result = run_process(command, budget=part_budget, cancelled=cancelled,
                        stop_requested=stop_part, watch=(Path(temporary),), progress=report_part,
                        cwd=temporary, owned_tree=True, **process_options)
                    launches += 1
                    elapsed += result.elapsed
                    # run_process returns only after its exact process tree has
                    # confirmed native quiescence. A pending cleanup escapes and
                    # the original reservation retains ownership instead.
                    check_cancel()
                    if _digest(self.runtime.ffmpeg, cancelled) != self._engine_hash:
                        raise ValueError('The FFmpeg runtime changed during recording; no result was published.')
                    with verified_reader(part_path) as source:
                        info = wav_info(part_path, allow_empty=True)
                        audio = self._audio(part_path, options, cancelled, allow_empty=True)
                        if frames + audio['frames'] > total_frames:
                            raise ValueError('Recorded parts exceed the selected duration allowance.')
                        expected_pcm = self._pcm_digest(part_path, cancelled, allow_empty=True)
                        if monitor is not None and (result.pcm_bytes != info.data_size
                                or result.pcm_sha256 != expected_pcm):
                            raise ValueError('The live PCM stream differs from its retained recording part.')
                        source.seek(info.data_offset)
                        remaining_bytes, part_digest = info.data_size, sha256()
                        while remaining_bytes:
                            check_cancel()
                            if shutil.disk_usage(temporary).free < budget.reserve_disk_bytes:
                                raise AudioError('Recording assembly stopped to preserve its free disk reserve.')
                            block = source.read(min(remaining_bytes, 1024 * 1024))
                            if not block:
                                raise ValueError('A recorded PCM part was truncated during assembly.')
                            joined.writeframesraw(block)
                            digest.update(block)
                            part_digest.update(block)
                            remaining_bytes -= len(block)
                        if part_digest.hexdigest() != expected_pcm:
                            raise ValueError('A recorded PCM part changed during assembly.')
                    # Only the current owned, quiescent input is removed. Every
                    # previously published recording remains outside staging.
                    part_path.unlink()
                    if audio['frames']:
                        parts.append({'frames': audio['frames'], 'pcm_sha256': expected_pcm})
                        frames += audio['frames']
                        progress(frames / options.sample_rate)
                    monitor_error = result.pcm_error
                    if stop_requested() or monitor_error:
                        completion = 'stopped'
                        break
                    if frames >= total_frames:
                        completion = 'duration-limit'
                        break
                    if pause_latched:
                        # If Resume already arrived, the next iteration starts
                        # another part without inventing an acknowledged pause.
                        if not pause_requested():
                            pauses += 1
                        continue
                    completion = 'device-ended'
                    break
                state('finalizing')
            output.flush()
            os.fsync(output.fileno())
        check_cancel()
        if frames == 0:
            raise AudioCancelled('No audio was captured before the recording stopped.')
        audio = self._audio(staged, options, cancelled)
        capture = {'parts': parts, 'pause_count': pauses, 'pcm_sha256': digest.hexdigest()}
        self._verify_capture_parts(staged, {'schema': 'carr-recording/3',
            'capture': capture, 'audio': audio}, cancelled)
        result = ProcessResult(b'', b'', elapsed, 0, completion == 'stopped',
            frames * options.channels * 2 if monitor is not None else 0,
            digest.hexdigest() if monitor is not None else None, monitor_error)
        return staged, result, audio, capture, completion

    @staticmethod
    def _verify_capture_parts(path, value, cancelled):
        if value['schema'] != 'carr-recording/3':
            return
        from .ffmpeg import wav_info
        with verified_reader(path) as stream:
            info = wav_info(path)
            stream.seek(info.data_offset)
            whole, count = sha256(), 0
            for part in value['capture']['parts']:
                remaining, digest = part['frames'] * info.channels * 2, sha256()
                while remaining:
                    if cancelled():
                        raise AudioCancelled('Paused recording verification cancelled.')
                    block = stream.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise ValueError('The retained paused recording is truncated.')
                    digest.update(block)
                    whole.update(block)
                    remaining -= len(block)
                    count += len(block)
                if digest.hexdigest() != part['pcm_sha256']:
                    raise ValueError('A paused recording part differs from its retained PCM.')
            if count != info.data_size or whole.hexdigest() != value['capture']['pcm_sha256']:
                raise ValueError('Paused recording parts differ from the retained PCM.')

    @staticmethod
    def _pcm_digest(path, cancelled, *, allow_empty=False):
        from .ffmpeg import wav_info
        with verified_reader(path) as stream:
            info = wav_info(path, allow_empty=allow_empty)
            stream.seek(info.data_offset)
            remaining, digest = info.data_size, sha256()
            while remaining:
                if cancelled():
                    raise AudioCancelled('Live PCM verification cancelled.')
                block = stream.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError('The retained PCM is truncated.')
                digest.update(block)
                remaining -= len(block)
            return digest.hexdigest()

    @staticmethod
    def _audio(path, options, cancelled, *, allow_empty=False):
        from .ffmpeg import wav_info
        if cancelled():
            raise AudioCancelled('Recording PCM verification cancelled.')
        # Keep a shared verified handle through header validation and hashing.
        # In particular, Windows cannot substitute bytes between those reads.
        with verified_reader(path) as stream:
            info = os.fstat(stream.fileno())
            if info.st_size > options.max_bytes:
                raise ValueError('The recording exceeds its byte allowance.')
            audio = wav_info(path, allow_empty=allow_empty)
            if (audio.rate != options.sample_rate or audio.channels != options.channels
                    or audio.frames > options.max_seconds * audio.rate):
                raise ValueError('The recorded PCM does not match the selected format or duration allowance.')
            return {'sha256': _digest(path, cancelled), 'size_bytes': info.st_size,
                    'sample_rate': audio.rate, 'channels': audio.channels, 'frames': audio.frames,
                    'sample_width': 2, 'duration_seconds': audio.frames / audio.rate}

    def _receipt(self, identity):
        self._validate_root()
        if not isinstance(identity, str) or _ID.fullmatch(identity) is None:
            raise ValueError('Invalid recording identity.')
        path = local_path(self.root / (identity + '.json'), root=self.root, exists=True)
        if regular(path).st_size > 64 * 1024:
            raise ValueError('The recording receipt exceeds its metadata allowance.')
        return validate_recording_receipt(read_json(path), recording_id=identity)

    def _lineage(self, value):
        seen = {value['id']}
        current = value
        while current.get('retake') is not None:
            relation = current['retake']
            previous = self._receipt(relation['previous_id'])
            if previous['id'] in seen or len(seen) >= 10000:
                raise ValueError('Recording retakes contain a cycle or exceed their allowance.')
            seen.add(previous['id'])
            origin = (previous.get('retake') or {}).get('origin_id', previous['id'])
            if (relation['previous_sha256'] != previous['audio']['sha256']
                    or relation['origin_id'] != origin):
                raise ValueError('Recording retake changed its retained original identity.')
            current = previous

    def get(self, identity, *, cancelled=lambda: False):
        value = self._receipt(identity)
        self._lineage(value)
        options = RecordingOptions(**value['limits'])
        output = self.root / value['filename']
        if self._audio(output, options, cancelled) != value['audio']:
            raise ValueError('The retained recording differs from its verified receipt.')
        verify_recording_segments(output, value, cancelled=cancelled)
        return {**value, 'path': str(output)}

    def list(self, *, cancelled=lambda: False):
        self._validate_root()
        paths = []
        for count, path in enumerate(self.root.iterdir()):
            if count >= 20000:
                raise ValueError('The recording list exceeds its item allowance.')
            if path.suffix == '.json':
                if len(paths) >= 10000:
                    raise ValueError('The recording list exceeds its item allowance.')
                paths.append(path)
        records = []
        for path in sorted(paths):
            if cancelled():
                raise AudioCancelled('Recording list cancelled.')
            value = self._receipt(path.stem)
            # Listing receipts does not rehash hours of audio. Opening or
            # attaching a selected recording uses get() and verifies its bytes.
            records.append({**value, 'path': str(self.root / value['filename'])})
        return tuple(records)

    def retain(self, identity, project_id, *, cancelled=lambda: False):
        """Attach verified bytes to the current managed Sound asset namespace."""
        value = self.get(identity, cancelled=cancelled)
        source = Path(value['path'])
        managed = ManagedProjects(self.library_root)
        root, document, audio = managed.paths(project_id)
        # Do not create an unrelated project merely from an opaque caller ID.
        regular(local_path(document, root=self.library_root, exists=True))
        name = value['audio']['sha256'] + '.wav'
        with managed.writer(project_id):
            with project_lock(audio):
                assets = checked_directory(audio / 'assets', create=True)
                target = assets / name
                if os.path.lexists(target):
                    if _digest(target, cancelled) != value['audio']['sha256']:
                        raise ValueError('The managed recording asset differs from its content identity.')
                else:
                    staged = assets / ('.recording-' + uuid4().hex)
                    try:
                        publish_file(source, staged, cancelled=cancelled,
                                     expected_identity=file_identity(regular(source)),
                                     expected_sha256=value['audio']['sha256'])
                        if _digest(staged, cancelled) != value['audio']['sha256']:
                            raise ValueError('The selected recording changed before retention.')
                        if cancelled():
                            raise AudioCancelled('Recording retention cancelled before publication.')
                        publish_noreplace(staged, target)
                    finally:
                        staged.unlink(missing_ok=True)
                if _digest(target, cancelled) != value['audio']['sha256']:
                    raise ValueError('The retained recording asset differs from its receipt.')
        return {'asset': name, 'sha256': value['audio']['sha256'],
                'recording_id': value['id'], 'project_id': project_id}

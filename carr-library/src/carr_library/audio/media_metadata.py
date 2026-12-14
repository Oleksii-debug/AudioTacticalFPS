"""Reviewed tags and still cover art on the current media conversion owner.

Pure field, cover and stream-checksum parsing is adapted from the released
metadata profile. Process execution, processor identity, resource admission,
local paths and create-only publication use the current canonical owners.
A new export folder contains the tagged audio and its exact receipt together.
Existing audio, Studio plans and completed render identities are unchanged.

FFmpeg contracts: https://ffmpeg.org/ffmpeg.html
https://ffmpeg.org/ffmpeg-formats.html#streamhash
"""
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from ..backup_files import local_path, optional_present, regular
from ..research.export_file import ExportDestination, capture_export_destination, _filename
from .capture_types import AudioBudget, AudioCancelled, AudioCleanupPending, AudioError
from .jobs import (atomic_json, checked_directory, file_identity, publish_noreplace,
                   verified_reader)
from . import media_worker

TAG_FIELDS = ('title', 'artist', 'album', 'album_artist', 'composer', 'genre',
              'date', 'track', 'disc', 'comment', 'copyright')
FORMATS = {'.mp3': ('mp3', 'mp3'), '.flac': ('flac', 'flac'),
           '.m4a': ('mov', 'ipod'), '.m4b': ('mov', 'ipod')}
MAX_COVER_BYTES = 8 * 1024**2
MAX_COVER_PIXELS = 16_000_000
MAX_METADATA_BYTES = 256 * 1024
_SYSTEM_TAGS = {'encoder', 'major_brand', 'minor_version', 'compatible_brands'}
_DIGEST = re.compile(r'[0-9a-f]{64}\Z')


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       allow_nan=False, separators=(',', ':')) + '\n').encode('utf-8')


def _check(cancelled):
    if cancelled():
        raise AudioCancelled('Audio metadata work cancelled; incomplete exports are discarded.')


def _text(value, name, maximum=4096):
    if (type(value) is not str or len(value) > maximum
            or any(ord(char) < 32 and char not in '\r\n\t' for char in value)):
        raise ValueError(f'Use bounded text without control characters for {name}.')
    value.encode('utf-8', 'strict')
    return value


@dataclass(frozen=True)
class MetadataChanges:
    """Only listed keys change; an empty value explicitly removes that tag."""
    tags: tuple[tuple[str, str], ...] = ()
    cover_mode: str = 'keep'
    cover_path: str | None = None

    def __post_init__(self):
        if not isinstance(self.tags, (tuple, list, dict)):
            raise ValueError('Choose explicit portable metadata fields.')
        rows = tuple(self.tags.items()) if isinstance(self.tags, dict) else tuple(self.tags)
        if len(rows) > len(TAG_FIELDS):
            raise ValueError('Too many portable metadata fields.')
        found = set()
        for row in rows:
            if not isinstance(row, (tuple, list)) or len(row) != 2:
                raise ValueError('Each metadata edit needs a field and text value.')
            name, value = row
            if name not in TAG_FIELDS or name in found:
                raise ValueError('Unknown or duplicate portable metadata field.')
            _text(value, name)
            if name in ('track', 'disc') and value and not re.fullmatch(r'[1-9][0-9]{0,3}(?:/[1-9][0-9]{0,3})?', value):
                raise ValueError('Track and disc use a positive number, optionally followed by /total.')
            if name in ('track', 'disc') and '/' in value:
                first, total = map(int, value.split('/'))
                if first > total:
                    raise ValueError('A track or disc number cannot exceed its total.')
            found.add(name)
        if self.cover_mode not in ('keep', 'replace', 'remove'):
            raise ValueError('Choose keep, replace or remove for the cover.')
        if (self.cover_mode == 'replace') != (self.cover_path is not None):
            raise ValueError('Choose a local PNG or JPEG only when replacing the cover.')
        if self.cover_path is not None and (not isinstance(self.cover_path, (str, os.PathLike))
                                           or not os.fspath(self.cover_path)):
            raise ValueError('Choose an explicit local cover file.')
        object.__setattr__(self, 'tags', tuple(sorted(tuple(row) for row in rows)))
        if self.cover_path is not None:
            object.__setattr__(self, 'cover_path', os.fspath(self.cover_path))


@dataclass(frozen=True)
class BoundFile:
    path: Path
    sha256: str
    size: int
    identity: tuple = ()


@dataclass(frozen=True)
class CoverInfo:
    codec: str
    width: int
    height: int
    sha256: str
    size: int


@dataclass(frozen=True)
class Chapter:
    start: Fraction
    end: Fraction
    tags: tuple[tuple[str, str], ...]

    def to_dict(self):
        return {'start': str(self.start), 'end': str(self.end), 'tags': dict(self.tags)}


@dataclass(frozen=True)
class MetadataAudio:
    path: Path
    format: str
    codec: str
    sample_rate: int
    channels: int
    duration: float
    sha256: str


@dataclass(frozen=True)
class MetadataSnapshot:
    source: BoundFile
    audio: MetadataAudio
    tags: tuple[tuple[str, str], ...]
    chapters: tuple[Chapter, ...]
    cover: CoverInfo | None


@dataclass(frozen=True)
class MetadataPlan:
    library: Path
    library_identity: tuple[int, int]
    processor: tuple[str, str]
    budget: AudioBudget
    snapshot: MetadataSnapshot
    destination: ExportDestination
    changes: MetadataChanges
    cover_source: BoundFile | None
    replacement_cover: CoverInfo | None


@dataclass(frozen=True)
class MetadataResult:
    output: Path
    receipt_path: Path
    receipt: dict
    warning: str = ''


def _budget(value):
    if value is None:
        return AudioBudget()
    if type(value) is not AudioBudget:
        raise ValueError('Choose the current typed local audio resource allowance.')
    return value


def _service(value):
    from .media_conversion import MediaConversionService
    if type(value) is not MediaConversionService:
        raise TypeError('Use the current media conversion service and its shared resources.')
    value._current()
    return value


class _Context:
    """Borrowed arguments for one admitted operation; no executor or process owner."""
    def __init__(self, service, binary, probe, checksums, budget, deadline):
        self.service, self.ffmpeg, self.ffprobe = service, binary, probe
        self.processor, self.budget, self.deadline = checksums, budget, deadline
        self.publication_complete = False
        self.tools = tuple(BoundFile(Path(path), digest, regular(Path(path)).st_size,
                                     file_identity(regular(Path(path))))
                           for path, digest in zip((binary, probe), checksums))

    def current(self):
        self.service._current()
        if monotonic() >= self.deadline:
            raise TimeoutError('Audio metadata exceeded its selected time allowance.')

    def _input(self, path):
        self.current()
        selected = local_path(path, exists=True)
        regular(selected)
        return selected

    def _base_args(self):
        self.current()
        return [self.ffmpeg, '-hide_banner', '-v', 'error', '-nostdin', '-n',
                '-max_alloc', str(self.budget.max_alloc_bytes),
                '-threads', str(self.budget.threads)]

    def _input_args(self, path):
        family = FORMATS.get(Path(path).suffix.casefold())
        if family is None:
            raise ValueError('This metadata profile admits MP3, FLAC and M4A/M4B only.')
        return [*media_worker.input_options(family[0]), '-i', str(path)]

    def run(self, command, *, cancelled, budget=None, watch=(), progress=None):
        self.current()
        selected = self.budget if budget is None else budget
        remaining = self.deadline - monotonic()
        if remaining < .05:
            raise TimeoutError('Audio metadata exceeded its selected time allowance.')
        selected = replace(selected, timeout=min(selected.timeout, remaining))
        # This is the current owned-family runner. It waits for any retained
        # cleanup owner before the caller's reader, stage or admission can exit.
        result = media_worker._run(command, cancelled=cancelled, budget=selected,
                                   watch=watch, progress=progress)
        self.current()
        return result


def _file(context, path, maximum, cancelled, *, expected=None, copy_to=None):
    path = context._input(path)
    before = regular(path)
    if not 0 < before.st_size <= maximum:
        raise ValueError('The selected audio or cover exceeds its byte allowance.')
    digest, count, output = sha256(), 0, None
    try:
        with verified_reader(path, expected_identity=file_identity(before)) as stream:
            if copy_to is not None:
                output = Path(copy_to).open('xb')
            while block := stream.read(64 * 1024):
                context.current()
                _check(cancelled)
                count += len(block)
                if count > maximum or count > before.st_size:
                    raise AudioError('A selected input grew during review.')
                digest.update(block)
                if output is not None:
                    output.write(block)
            # EOF is an observed read result too, even when no bytes arrive.
            context.current()
            _check(cancelled)
        context.current()
        _check(cancelled)
        if output is not None:
            output.flush()
            os.fsync(output.fileno())
    finally:
        if output is not None:
            output.close()
    context.current()
    _check(cancelled)
    if count != before.st_size:
        raise AudioError('A selected input changed during review.')
    observed = file_identity(regular(path))
    context.current()
    _check(cancelled)
    # The final caller checkpoint may itself change the observed input.
    if observed != file_identity(before) or file_identity(regular(path)) != observed:
        raise AudioError('A selected input changed during review.')
    value = BoundFile(path, digest.hexdigest(), count, file_identity(before))
    if expected is not None and ((value.path, value.sha256, value.size) !=
            (expected.path, expected.sha256, expected.size)
            or expected.identity and value.identity != expected.identity):
        raise AudioError('The selected audio or cover changed after review. Review it again.')
    return value


def _verify_files(bindings, *, context=None):
    """Rehash a finite group with every actual reader held until the last check.

    This helper invokes no caller cancellation/progress callback. The last
    caller check must precede it; existing owned readers protect original and
    processor paths throughout publication. Staged files close before rename.
    """
    if not 1 <= len(bindings) <= 6:
        raise ValueError('A metadata proof needs at most six exact files.')
    rows = []
    with ExitStack() as held:
        for binding in bindings:
            path = local_path(binding.path, exists=True)
            info = regular(path)
            stamp = file_identity(info)
            if (path != binding.path or info.st_size != binding.size
                    or binding.identity and stamp != binding.identity):
                raise AudioError('A reviewed metadata file changed identity or size.')
            stream = held.enter_context(verified_reader(path, expected_identity=stamp))
            rows.append((binding, stream, stamp))
        for binding, stream, stamp in rows:
            hashed, count = sha256(), 0
            while block := stream.read(64 * 1024):
                if context is not None:
                    context.current()
                count += len(block)
                if count > binding.size:
                    raise AudioError('A metadata proof file grew.')
                hashed.update(block)
            if count != binding.size or hashed.hexdigest() != binding.sha256:
                raise AudioError('A reviewed metadata file changed bytes.')
        for binding, stream, stamp in rows:
            if (file_identity(os.fstat(stream.fileno())) != stamp
                    or file_identity(regular(binding.path)) != stamp):
                raise AudioError('A metadata proof file changed during final validation.')
        if context is not None:
            context.current()


def _json(context, args, cancelled):
    result = context.run([context.ffprobe, '-v', 'error',
        '-max_alloc', str(context.budget.max_alloc_bytes), *args, '-of', 'json'],
        budget=replace(context.budget, timeout=min(30, context.budget.timeout),
                       max_log_bytes=2 * 1024**2), cancelled=cancelled)
    # The current media decoder rejects duplicate keys, nonfinite values and
    # unbounded replies before any field can become review authority.
    value = media_worker._decode(result.stdout)
    if type(value) is not dict:
        raise AudioError('FFprobe did not return a complete metadata inspection.')
    return value


def _tags(value):
    if type(value) is not dict or len(value) > 128:
        raise AudioError('The source has too many metadata fields for this profile.')
    rows = {}
    for key, content in value.items():
        _text(key, 'metadata field', 128); _text(content, 'metadata value', 65536)
        key = key.casefold()
        if key in rows:
            raise AudioError('The source has ambiguous duplicate metadata fields.')
        if key not in _SYSTEM_TAGS:
            rows[key] = content
    if len(encode(rows)) > MAX_METADATA_BYTES:
        raise AudioError('The source metadata exceeds its byte allowance.')
    return tuple(sorted(rows.items()))


def _picture(codec, width, height, raw):
    if (codec not in ('png', 'mjpeg') or type(width) is not int or type(height) is not int
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or width * height > MAX_COVER_PIXELS or not 0 < len(raw) <= MAX_COVER_BYTES):
        raise ValueError('Use one PNG/JPEG cover within 8 MiB, 8192 pixels per side and 16 million pixels.')
    signature = b'\x89PNG\r\n\x1a\n' if codec == 'png' else b'\xff\xd8\xff'
    if not raw.startswith(signature):
        raise AudioError('Cover bytes do not match the inspected image format.')
    if codec == 'png':
        # Forced png_pipe deliberately ignores APNG animation chunks. Inspect
        # their actual bounded chunk headers rather than mistaking that first
        # decoded frame for a still-image proof, or matching payload text.
        offset = 8
        while offset + 12 <= len(raw):
            length = int.from_bytes(raw[offset:offset + 4], 'big')
            kind = raw[offset + 4:offset + 8]
            end = offset + 12 + length
            if end > len(raw):
                raise AudioError('The PNG cover has an incomplete chunk.')
            if kind in (b'acTL', b'fcTL', b'fdAT'):
                raise ValueError('Animated PNG covers are not supported. Select one still PNG or JPEG.')
            if kind == b'IEND':
                if length != 0 or end != len(raw):
                    raise AudioError('Use one complete PNG cover without trailing image data.')
                break
            offset = end
        else:
            raise AudioError('The PNG cover has no complete end marker.')
    return CoverInfo(codec, width, height, sha256(raw).hexdigest(), len(raw))


def _cover(context, path, cancelled):
    bound = _file(context, path, MAX_COVER_BYTES, cancelled)
    with verified_reader(bound.path) as stream:
        signature = stream.read(8)
    demuxer = 'png_pipe' if signature == b'\x89PNG\r\n\x1a\n' else 'jpeg_pipe' if signature.startswith(b'\xff\xd8\xff') else None
    if demuxer is None:
        raise ValueError('Choose a PNG or JPEG cover; other image formats are not admitted.')
    value = _json(context, ['-protocol_whitelist', 'file', '-f', demuxer, '-count_packets',
        '-show_entries', 'stream=codec_name,width,height,nb_read_packets', str(bound.path)], cancelled)
    try:
        row, = value['streams']
        if row.get('nb_read_packets') != '1':
            raise ValueError('Use one still image, not an image sequence.')
        with verified_reader(bound.path) as stream:
            raw = stream.read(MAX_COVER_BYTES + 1)
        picture = _picture(row['codec_name'], row['width'], row['height'], raw)
    except (KeyError, TypeError) as exc:
        raise AudioError('The selected cover has no complete PNG/JPEG image.') from exc
    _file(context, bound.path, MAX_COVER_BYTES, cancelled, expected=bound)
    if (picture.sha256, picture.size) != (bound.sha256, bound.size):
        raise AudioError('The cover changed during inspection.')
    # A header alone is not proof of a complete image. Decode the one bounded
    # still frame in the existing owned worker, with errors made fatal.
    context.run([*context._base_args(), '-xerror', '-err_detect', 'explode',
        '-protocol_whitelist', 'file', '-f', demuxer, '-i', str(bound.path),
        '-map', '0:v:0', '-frames:v', '1', '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'null', '-'],
        budget=replace(context.budget, timeout=min(30, context.budget.timeout)), cancelled=cancelled)
    _file(context, bound.path, MAX_COVER_BYTES, cancelled, expected=bound)
    return bound, picture


def _inspect(context, source, cancelled):
    source = context._input(source)
    family = FORMATS.get(source.suffix.casefold())
    if family is None:
        raise ValueError('This metadata profile supports MP3, FLAC and M4A/M4B only.')
    with verified_reader(source):
        bound = _file(context, source, context.budget.max_output_bytes, cancelled)
        container, _, streams = media_worker.probe_media(context.ffprobe, source,
            cancelled=cancelled,
            budget=replace(context.budget, timeout=min(30, context.budget.timeout)))
        if container != family[0] or len(streams) != 1:
            raise ValueError('Choose one audio stream in its actual supported container.')
        voice, = streams
        if voice.duration_seconds is None or voice.duration_seconds <= 0:
            raise ValueError('A finite positive source audio duration is required.')
        audio = MetadataAudio(source, container, voice.codec, voice.sample_rate,
                              voice.channels, voice.duration_seconds, bound.sha256)
        value = _json(context, ['-protocol_whitelist', 'file',
            '-format_whitelist', 'mp3,flac,mov', '-max_streams', '4',
            '-enable_drefs', '0', '-use_absolute_path', '0', '-show_chapters',
            '-show_entries',
            'stream=index,codec_type,codec_name,sample_rate,channels,width,height:stream_disposition=attached_pic:format_tags',
            str(source)], cancelled)
        rows, chapter_rows = value.get('streams'), value.get('chapters')
        if (type(rows) is not list or not 1 <= len(rows) <= 4
                or any(type(row) is not dict for row in rows)
                or type(chapter_rows) is not list or len(chapter_rows) > 10000):
            raise AudioError('Unsupported source stream or chapter inventory.')
        voices = [row for row in rows if row.get('codec_type') == 'audio']
        pictures = [row for row in rows if row.get('codec_type') == 'video']
        data = [row for row in rows if row.get('codec_type') == 'data']
        if (len(voices) != 1 or len(pictures) > 1
                or len(data) > int(bool(chapter_rows) and family[0] == 'mov')
                or len(voices) + len(pictures) + len(data) != len(rows)
                or any(row.get('codec_name') != 'bin_data' for row in data)
                or any(type(row.get('disposition')) is not dict
                       or row['disposition'].get('attached_pic') != 1 for row in pictures)):
            raise ValueError('Use one audio stream and at most one PNG/JPEG cover; extra tracks are not silently dropped.')
        current, = voices
        if (current.get('codec_name') != audio.codec
                or media_worker._integer(current.get('sample_rate'), 'sample rate') != audio.sample_rate
                or current.get('channels') != audio.channels):
            raise AudioError('Source audio properties changed during inspection.')
        chapters, previous = [], Fraction(0)
        for row in chapter_rows:
            context.current()
            _check(cancelled)
            try:
                base = Fraction(row['time_base'])
                start, end = int(row['start']) * base, int(row['end']) * base
                if not previous <= start < end <= Fraction(str(audio.duration)) + Fraction(15, 100):
                    raise ValueError('Invalid or overlapping chapter interval.')
                chapters.append(Chapter(start, end, _tags(row.get('tags', {}))))
                previous = end
            except (KeyError, ValueError, TypeError, ZeroDivisionError) as error:
                raise AudioError('The source has an invalid bounded chapter timeline.') from error
        picture = None
        if pictures:
            row, = pictures
            actual = context.run([*context._base_args(), *context._input_args(source),
                '-map', '0:v:0', '-c:v', 'copy', '-frames:v', '1', '-f', 'image2pipe', 'pipe:1'],
                budget=replace(context.budget, max_log_bytes=MAX_COVER_BYTES + 1,
                               timeout=min(30, context.budget.timeout)), cancelled=cancelled)
            picture = _picture(row.get('codec_name'), row.get('width'), row.get('height'), actual.stdout)
        tags = _tags(value.get('format', {}).get('tags', {}))
        _file(context, source, context.budget.max_output_bytes, cancelled, expected=bound)
    return MetadataSnapshot(bound, audio, tags, tuple(chapters), picture)


@contextmanager
def _operation(service, budget, cancelled, *, disk=0, disk_path=None, expected=None):
    service = _service(service)
    budget = _budget(budget)
    if not callable(cancelled):
        raise ValueError('A cancellation callback is required.')
    deadline = monotonic() + budget.timeout
    context = None
    def admitted_check():
        # Current processor cleanup also polls this callback after its readers
        # close. A fully verified atomic publication has already crossed its
        # cancellation boundary; do not invoke arbitrary caller code again.
        if context is not None and context.publication_complete:
            return False
        service._current()
        if monotonic() >= deadline:
            raise TimeoutError('Audio metadata exceeded its selected time allowance.')
        return bool(cancelled())
    with service._admission('media:metadata:' + uuid4().hex, cancelled=admitted_check,
                            disk=disk, disk_path=disk_path) as lease:
        def stopping():
            lease.checkpoint()
            return admitted_check()
        _check(stopping)
        with media_worker.processors(service.ffmpeg, expected=expected, cancelled=stopping) as tools:
            context = _Context(service, *tools, budget, deadline)
            yield context, stopping


def inspect_metadata(service, source, *, budget=None, cancelled=lambda: False):
    """Inspect on the caller's current worker and current resource coordinator."""
    with _operation(service, budget, cancelled) as (context, stopping):
        return _inspect(context, source, stopping)


def _destination(service, destination):
    approval = capture_export_destination(destination, private_root=service.library_root)
    if not approval.require_absent or approval.state is not None:
        raise FileExistsError('Choose a new export folder; existing files and folders are never replaced.')
    _filename(approval.target.name)
    return approval


def _scope(context, plan):
    context.current()
    service = context.service
    if (service.library_root != plan.library
            or service._library_identity != plan.library_identity
            or type(plan.destination) is not ExportDestination
            or _destination(service, plan.destination.requested) != plan.destination):
        raise ValueError('The reviewed library or export destination changed. Review again.')


def review_metadata(service, source, destination, changes, *, budget=None,
                    cancelled=lambda: False):
    """Capture exact source, still cover, processor, resources and new folder."""
    service = _service(service)
    if type(changes) is not MetadataChanges:
        raise ValueError('Review typed metadata and cover choices first.')
    selected = _budget(budget)
    approval = _destination(service, destination)
    with _operation(service, selected, cancelled) as (context, stopping):
        snapshot = _inspect(context, source, stopping)
        _filename(snapshot.source.path.name)
        if len(snapshot.source.path.name.encode('utf-8')) > 220:
            raise ValueError('Use an audio filename of at most 220 encoded bytes.')
        cover_source = picture = None
        if changes.cover_mode == 'replace':
            cover_source, picture = _cover(context, changes.cover_path, stopping)
        plan = MetadataPlan(service.library_root, service._library_identity, context.processor,
                            selected, snapshot, approval, changes, cover_source, picture)
        _check(stopping)
        # The final supplied callback precedes fresh full-byte review. In the
        # absence of further user callbacks even deferred Windows timestamps
        # cannot hide a same-size source or cover change.
        bindings = [snapshot.source, *context.tools]
        if cover_source is not None:
            bindings.append(cover_source)
        _verify_files(bindings, context=context)
        _scope(context, plan)
    return plan


def _parse_stream_hash(raw):
    """Accept only one mapped audio packet digest in supported FFmpeg formats.

    FFmpeg 9.1 emits the version-2 stream-checksum header. Both layouts attest
    the same encoded packet bytes because this caller explicitly uses -c:a copy.
    Extradata declarations are checked as syntax but are not substituted for
    the packet hash stored in the existing audio_packet_sha256 receipt field.
    """
    error = 'FFmpeg did not attest the encoded audio stream.'
    if type(raw) is not bytes or not 0 < len(raw) <= 65536:
        raise AudioError(error)
    try:
        value = raw.decode('ascii', 'strict').strip()
    except UnicodeDecodeError:
        raise AudioError(error) from None
    prefix = '0,a,SHA256='
    if value.startswith(prefix) and _DIGEST.fullmatch(value[len(prefix):]):
        return value[len(prefix):]
    lines = value.splitlines()
    if (not 8 <= len(lines) <= 16 or any(not line or len(line) > 1024 for line in lines)
            or lines[:3] != ['#format: stream checksums', '#version: 2', '#hash: SHA256']
            or lines[-2] != '#stream#, size, hash'):
        raise AudioError(error)
    patterns = {
        'extradata': r'#extradata 0, *[0-9]{1,10}, [0-9a-f]{64}',
        'software': r'#software: Lavf[0-9]+\.[0-9]+\.[0-9]+',
        'timebase': r'#tb 0: [1-9][0-9]{0,9}/[1-9][0-9]{0,9}',
        'media': r'#media_type 0: audio',
        'codec': r'#codec_id 0: [a-z0-9_]{1,80}',
        'rate': r'#sample_rate 0: [1-9][0-9]{0,8}',
        'layout': r'#channel_layout_name 0: [ -~]{1,256}',
    }
    observed = set()
    for line in lines[3:-2]:
        matches = [name for name, pattern in patterns.items() if re.fullmatch(pattern, line)]
        if len(matches) != 1 or matches[0] in observed:
            raise AudioError(error)
        observed.add(matches[0])
    if not {'software', 'timebase', 'media', 'codec', 'rate', 'layout'} <= observed:
        raise AudioError(error)
    result = re.fullmatch(r'0, *[1-9][0-9]{0,19}, ([0-9a-f]{64})', lines[-1])
    if result is None:
        raise AudioError(error)
    return result[1]


def _stream_hash(context, path, cancelled):
    result = context.run([*context._base_args(), *context._input_args(path), '-map', '0:a:0',
        '-c:a', 'copy', '-f', 'streamhash', '-hash', 'sha256', 'pipe:1'],
        budget=context.budget, cancelled=cancelled)
    return _parse_stream_hash(result.stdout)


def metadata_disk_bytes(plan):
    if type(plan) is not MetadataPlan:
        raise ValueError('Review the metadata plan before reserving its work.')
    cover = (plan.snapshot.cover if plan.changes.cover_mode == 'keep'
             else plan.replacement_cover if plan.changes.cover_mode == 'replace' else None)
    return plan.snapshot.source.size * 2 + 3 * (cover.size if cover else 0) + MAX_METADATA_BYTES


def _expected(plan):
    tags = dict(plan.snapshot.tags)
    for key, value in plan.changes.tags:
        if value:
            tags[key] = value
        else:
            tags.pop(key, None)
    cover = (plan.snapshot.cover if plan.changes.cover_mode == 'keep'
             else plan.replacement_cover if plan.changes.cover_mode == 'replace' else None)
    return tags, cover


def _result_bytes(directory, owner, result, approval):
    """Prove this exact moved directory, never adopt a byte-equal foreign one."""
    selected_parent = local_path(approval.requested.parent, exists=True)
    parent = regular(selected_parent, directory=True)
    if (selected_parent != approval.target.parent
            or (parent.st_dev, parent.st_ino) != approval.parent_identity):
        raise AudioError('The approved metadata export parent changed.')
    current = regular(local_path(directory, exists=True), directory=True)
    if (current.st_dev, current.st_ino) != owner:
        raise AudioError('The completed metadata export directory was replaced.')
    expected = {result.output.name, result.receipt_path.name}
    if set(os.listdir(directory)) != expected:
        raise AudioError('The completed metadata export contains changed files.')
    _verify_files((
        BoundFile(result.output, result.receipt['output']['sha256'], result.receipt['output']['size']),
        BoundFile(result.receipt_path, sha256(encode(result.receipt)).hexdigest(), len(encode(result.receipt))),
    ))
    after = regular(local_path(directory, exists=True), directory=True)
    if (after.st_dev, after.st_ino) != owner:
        raise AudioError('The completed metadata export directory changed during verification.')


def _plan_shape(plan):
    if (type(plan) is not MetadataPlan or type(plan.changes) is not MetadataChanges
            or type(plan.snapshot) is not MetadataSnapshot
            or type(plan.snapshot.source) is not BoundFile
            or type(plan.destination) is not ExportDestination):
        raise ValueError('Review an exact typed metadata plan before exporting.')
    _budget(plan.budget)
    if plan.changes.cover_mode == 'replace':
        if (type(plan.cover_source) is not BoundFile
                or type(plan.replacement_cover) is not CoverInfo
                or local_path(plan.changes.cover_path, exists=True) != plan.cover_source.path):
            raise ValueError('The reviewed replacement cover is inconsistent.')
    elif plan.cover_source is not None or plan.replacement_cover is not None:
        raise ValueError('Keep/remove cover choices cannot carry another cover source.')


@contextmanager
def _completed_export(state, plan):
    try:
        yield
    except BaseException as error:
        result = state['result']
        if result is None:
            raise
        try:
            _result_bytes(plan.destination.target, state['owner'], result, plan.destination)
        except BaseException as uncertain:
            uncertain.publication_directory = plan.destination.target
            raise
        if not isinstance(error, Exception) or isinstance(error, AudioCleanupPending):
            error.publication_result = result
            raise
        state['result'] = replace(result, warning=(result.warning
            + ' The export is committed; private cleanup reported '
            + type(error).__name__ + '. Do not repeat over its folder.').strip())


def _publish(context, plan, stopping, progress):
    _scope(context, plan)
    target = plan.destination.target
    parent = checked_directory(target.parent)
    expected_tags, expected_cover = _expected(plan)
    required = metadata_disk_bytes(plan)
    if (required > context.budget.max_output_bytes
            or shutil.disk_usage(parent).free < required + context.budget.reserve_disk_bytes):
        raise AudioError('The selected work allowance or free disk cannot hold the verified tagged copy.')
    original_paths = [plan.snapshot.source]
    if plan.cover_source is not None:
        original_paths.append(plan.cover_source)
    completed = {'result': None, 'owner': None}
    with _completed_export(completed, plan), ExitStack() as originals:
        for selected in original_paths:
            originals.enter_context(verified_reader(selected.path,
                expected_identity=selected.identity or None))
        with TemporaryDirectory(prefix='.media-metadata-', dir=parent) as temporary:
            stage = checked_directory(temporary)
            source = stage / ('source' + plan.snapshot.source.path.suffix)
            _file(context, plan.snapshot.source.path, context.budget.max_output_bytes, stopping,
                  expected=plan.snapshot.source, copy_to=source)
            cover_path = None
            if plan.cover_source is not None:
                cover_path = stage / ('cover.png' if expected_cover.codec == 'png' else 'cover.jpg')
                _file(context, plan.cover_source.path, MAX_COVER_BYTES, stopping,
                      expected=plan.cover_source, copy_to=cover_path)
            encoded = stage / ('tagged' + source.suffix)
            command = [*context._base_args(), *context._input_args(source)]
            if cover_path is not None:
                demuxer = 'png_pipe' if expected_cover.codec == 'png' else 'jpeg_pipe'
                command += ['-protocol_whitelist', 'file', '-f', demuxer, '-i', str(cover_path)]
            command += ['-map', '0:a:0']
            if expected_cover is not None:
                command += ['-map', '1:v:0' if cover_path is not None else '0:v:0']
            command += ['-map_metadata', '0', '-map_chapters', '0', '-c', 'copy']
            if expected_cover is not None:
                command += ['-disposition:v:0', 'attached_pic']
                if cover_path is not None:
                    command += ['-metadata:s:v:0', 'title=Cover',
                                '-metadata:s:v:0', 'comment=Cover (front)']
            for key, value in plan.changes.tags:
                command += ['-metadata', key + '=' + value]
            if source.suffix.casefold() == '.mp3':
                command += ['-id3v2_version', '4']
            if progress is not None:
                command += ['-stats_period', '1', '-progress', 'pipe:1']
            command += ['-f', FORMATS[source.suffix.casefold()][1], str(encoded)]
            context.run(command, cancelled=stopping, watch=(stage,), progress=progress)
            observed = _inspect(context, encoded, stopping)
            original = plan.snapshot.audio
            if (dict(observed.tags) != expected_tags or observed.cover != expected_cover
                    or observed.audio.codec != original.codec
                    or observed.audio.sample_rate != original.sample_rate
                    or observed.audio.channels != original.channels
                    or abs(observed.audio.duration - original.duration) > .15
                    or len(observed.chapters) != len(plan.snapshot.chapters)):
                raise AudioError('The tagged copy differs from the reviewed metadata or audio properties.')
            for actual, expected in zip(observed.chapters, plan.snapshot.chapters):
                if (actual.tags != expected.tags or abs(actual.start - expected.start) > Fraction(1, 1000)
                        or abs(actual.end - expected.end) > Fraction(1, 1000)):
                    raise AudioError('Metadata export changed a measured chapter.')
            packet_hash = _stream_hash(context, source, stopping)
            if _stream_hash(context, encoded, stopping) != packet_hash:
                raise AudioError('Metadata export changed the encoded audio packets.')
            published = stage / 'publication'
            published.mkdir(mode=0o700)
            filename = plan.snapshot.source.path.name
            audio_path = published / filename
            publish_noreplace(encoded, audio_path, cancelled=stopping)
            receipt = {'schema': 'carr-media-metadata-export/1',
                'source': {'name': filename, 'sha256': plan.snapshot.source.sha256,
                           'size': plan.snapshot.source.size},
                'output': {'name': filename, 'sha256': observed.source.sha256, 'size': observed.source.size},
                'processor': list(plan.processor), 'tags': expected_tags,
                'cover': asdict(expected_cover) if expected_cover else None,
                'chapters': [row.to_dict() for row in observed.chapters],
                'audio_packet_sha256': packet_hash, 'audio_reencoded': False,
                'sample_rate': observed.audio.sample_rate, 'channels': observed.audio.channels,
                'codec': observed.audio.codec,
                'cover_rights': 'User-selected input; no automatic rights grant.'}
            if len(encode(receipt)) > MAX_METADATA_BYTES:
                raise AudioError('The metadata receipt exceeds its finite byte allowance.')
            # Exact canonical receipt bytes are also the post-move file proof.
            receipt_path = published / 'metadata.json'
            with receipt_path.open('xb') as stream:
                stream.write(encode(receipt))
                stream.flush()
                os.fsync(stream.fileno())
            owner_info = regular(published, directory=True)
            owner = owner_info.st_dev, owner_info.st_ino
            result = MetadataResult(target / filename, target / 'metadata.json', receipt)

            def before_publish():
                _check(stopping)
                # All user callbacks have returned before these fresh full
                # hashes. Held current readers keep Windows writes/renames
                # denied throughout; POSIX changes are checked by the hashes
                # and the held-reader identity checks before returning.
                _verify_files((*original_paths, *context.tools,
                    BoundFile(audio_path, observed.source.sha256, observed.source.size),
                    BoundFile(receipt_path, sha256(encode(receipt)).hexdigest(), len(encode(receipt)))),
                    context=context)
                _scope(context, plan)
                return False

            try:
                publish_noreplace(published, target, cancelled=before_publish)
            except BaseException as error:
                # A directory fsync can fail after the atomic move. A foreign
                # byte-equal folder is never adopted; prove our exact inode.
                if optional_present(published) or not optional_present(target):
                    raise
                current = regular(target, directory=True)
                if (current.st_dev, current.st_ino) != owner:
                    raise
                completed.update(result=result, owner=owner)
                _result_bytes(target, owner, result, plan.destination)
                if not isinstance(error, Exception):
                    error.publication_result = result
                    raise
                result = replace(result, warning='The export was committed and verified; final publication reported '
                                 + type(error).__name__ + '. Do not repeat over the saved folder.')
            completed.update(result=result, owner=owner)
            _result_bytes(target, owner, result, plan.destination)
    result, owner = completed['result'], completed['owner']
    try:
        _result_bytes(target, owner, result, plan.destination)
    except BaseException as uncertain:
        uncertain.publication_directory = target
        raise
    return result, owner


def publish_metadata(service, plan, *, cancelled=lambda: False, progress=None):
    """Use current media admission and publish one new complete folder atomically."""
    service = _service(service)
    _plan_shape(plan)
    if progress is not None and not callable(progress):
        raise ValueError('A callable progress observer is required.')
    result = owner = None
    try:
        with _operation(service, plan.budget, cancelled,
                        disk=metadata_disk_bytes(plan), disk_path=plan.destination.target.parent,
                        expected=plan.processor) as (context, stopping):
            _scope(context, plan)
            # Reinspect genuine current media instead of trusting a fabricated
            # plan's stream/cover/metadata description.
            if _inspect(context, plan.snapshot.source.path, stopping) != plan.snapshot:
                raise AudioError('The reviewed source changed; inspect and review again.')
            if plan.cover_source is not None:
                if _cover(context, plan.cover_source.path, stopping) != (plan.cover_source, plan.replacement_cover):
                    raise AudioError('The reviewed cover changed; inspect and review again.')
            result, owner = _publish(context, plan, stopping, progress)
            context.publication_complete = True
    except BaseException as error:
        if result is None:
            raise
        _result_bytes(plan.destination.target, owner, result, plan.destination)
        if not isinstance(error, Exception) or isinstance(error, AudioCleanupPending):
            error.publication_result = result
            raise
        result = replace(result, warning=(result.warning + ' The export is saved; resource cleanup reported '
                         + type(error).__name__ + '. Do not repeat over the saved folder.').strip())
    _result_bytes(plan.destination.target, owner, result, plan.destination)
    return result

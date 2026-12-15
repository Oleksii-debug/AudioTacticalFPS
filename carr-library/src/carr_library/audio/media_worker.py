"""Fixed local-media demux/encode operations on the existing owned FFmpeg runner.

No URL, playlist, external reference, user filter, executable argument or shell
is admitted. Full decoded output is checked before a result can be published.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time

from ..backup_files import local_path, regular
from .capture_process import run_process, wait_for_cleanup
from .capture_types import AudioBudget, AudioCleanupPending, AudioError
from .ffmpeg import exact_resample_filters, short_voice_resample_frames, wav_info
from .jobs import file_identity, verified_reader
from .mp3_gapless import correct_ffmpeg_mp3_delay
from .media_types import (AudioStream, CONTAINERS, ConversionPreset, MediaInspection,
                          MAX_SNAPSHOT_BYTES, output_name)
from .runtime import resolve_ffmpeg
from .capture_types import AudioUnavailable

WHITELIST = ','.join(CONTAINERS)
OUTPUT_CONTAINERS = {'wav': 'wav', 'flac': 'flac', 'mp3': 'mp3', 'ogg': 'ogg',
                     'opus': 'ogg', 'm4a': 'mov', 'm4b': 'mov', 'aiff': 'aiff',
                     'aac': 'aac', 'wma': 'asf'}


def check(cancelled):
    if cancelled():
        raise InterruptedError('Media conversion stopped; completed results are retained.')


def _restore_reader_position(stream, position, *, primary, cancelled):
    """Restore a media reader cursor without hiding failures or a late Stop."""
    cleanup = None
    try:
        stream.seek(position)
    except Exception as failure:
        cleanup = failure
    except BaseException as control:
        if isinstance(primary, (KeyboardInterrupt, SystemExit, GeneratorExit)):
            if control is not primary:
                primary.add_note(
                    'Media reader position restoration also failed: '
                    + type(control).__name__
                )
            return
        if primary is not None and control is not primary:
            control.add_note(
                'Media reader operation also failed: '
                + type(primary).__name__
            )
        raise

    # Stop can arrive while seek() is running. Do not let an ordinary parser
    # failure hide that later cancellation, whether restoration succeeded or
    # failed. A process-control or already-cancelled primary stays authoritative.
    if primary is None or not isinstance(
            primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)):
        try:
            check(cancelled)
        except BaseException as cancellation:
            if cleanup is not None and cancellation is not cleanup:
                cancellation.add_note(
                    'Media reader position restoration also failed: '
                    + type(cleanup).__name__
                )
            if primary is not None and cancellation is not primary:
                cancellation.add_note(
                    'Media reader operation also failed: '
                    + type(primary).__name__
                )
            raise

    if cleanup is not None:
        if primary is None:
            raise cleanup
        if cleanup is not primary:
            primary.add_note(
                'Media reader position restoration also failed: '
                + type(cleanup).__name__
            )


def stream_hash(stream, cancelled):
    check(cancelled)
    checksum = sha256()
    remaining = os.fstat(stream.fileno()).st_size
    if not 1 <= remaining <= MAX_SNAPSHOT_BYTES:
        check(cancelled)
        raise ValueError('The selected media exceeds the supported local file budget.')
    while remaining:
        check(cancelled)
        part = stream.read(min(1024**2, remaining))
        if not part:
            # A successful but empty read may coincide with Stop.
            check(cancelled)
            raise ValueError('The selected media was truncated while verifying it.')
        checksum.update(part)
        remaining -= len(part)
    check(cancelled)
    return checksum.hexdigest()


@contextmanager
def processors(selected=None, *, expected=None, cancelled=lambda: False):
    check(cancelled)
    resolved = resolve_ffmpeg(selected)
    check(cancelled)
    if resolved is None:
        raise AudioUnavailable('Install or select a local FFmpeg runtime with FFprobe to inspect or resume media.')
    binary = local_path(resolved, exists=True)
    check(cancelled)
    try:
        probe = local_path(binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe'),
                           exists=True)
    except FileNotFoundError as error:
        raise AudioUnavailable('The selected FFmpeg runtime is missing its companion FFprobe.') from error
    check(cancelled)
    # Both tools are from the same explicitly selected/installed runtime.
    # The existing bundled resolver verifies its pinned complete runtime first.
    with ExitStack() as stack:
        checksums = []
        for path in (binary, probe):
            check(cancelled)
            regular(path)
            stream = stack.enter_context(verified_reader(path))
            checksums.append(stream_hash(stream, cancelled))
        check(cancelled)
        values = tuple(checksums)
        if expected is not None and values != tuple(expected):
            raise ValueError('The installed media processor changed; prepare a new reviewed job.')
        yield binary, probe, values
    # Reader validation completes before callers publish a derived result.
    check(cancelled)


def _run(command, *, cancelled, budget, watch=(), progress=None):
    try:
        return run_process([str(value) for value in command], cancelled=cancelled,
                           budget=budget, watch=watch, progress=progress, owned_tree=True)
    except AudioCleanupPending as error:
        # Keep input/read handles, private stages and resource admission alive
        # until the exact Windows Job/POSIX family has confirmed quiescence.
        wait_for_cleanup(error)
        raise


def _decode(raw):
    if len(raw) > 1024**2:
        raise ValueError('The media stream inventory exceeds its metadata budget.')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate media inventory field.')
            result[key] = value
        return result
    def constant(value):
        raise ValueError('Nonfinite media inventory number.')
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=constant)
    except (UnicodeError, RecursionError) as error:
        raise ValueError('Invalid bounded media inventory.') from error


def _integer(value, label):
    if type(value) is int:
        return value
    if type(value) is str and re.fullmatch('[0-9]{1,12}', value):
        return int(value)
    raise ValueError('Invalid reported ' + label + '.')


def _verify_output_metadata(value, preset):
    """Verify selected tags in the actual muxer scope, not the requested command."""
    audio = [row for row in value['streams'] if row.get('codec_type') == 'audio']
    if len(audio) != 1:
        raise ValueError('The encoded output differs from the selected audio profile.')
    names = ('title', 'artist', 'album')
    scopes = []
    for raw in (value['format'].get('tags', {}), audio[0].get('tags', {})):
        if type(raw) is not dict:
            raise ValueError('Invalid encoded audio metadata.')
        tags = {}
        for key, tag in raw.items():
            name = key.casefold()
            if name in names:
                if name in tags or type(tag) is not str:
                    raise ValueError('Invalid or ambiguous encoded audio metadata: ' + name + '.')
                tags[name] = tag
        scopes.append(tags)
    # Vorbis/Opus comments are stream tags; other supported muxers expose
    # the selected tags at container level. Do not normalize the user's text.
    primary = 1 if preset.format in ('ogg', 'opus') else 0
    for name in names:
        expected = getattr(preset, name)
        if (scopes[primary].get(name, '') != expected
                or scopes[1 - primary].get(name, '') not in ('', expected)):
            raise ValueError('The encoded output differs from the selected audio metadata: ' + name + '.')


def probe_media(probe, source, *, cancelled, budget, expected_preset=None):
    check(cancelled)
    # The MOV options forbid reading an external data reference. Other admitted
    # demuxers contain their audio bytes; playlist/concat/network demuxers and
    # protocols are absent. FFprobe accepts these explicit demuxer options.
    entries = 'format=format_name,duration:stream=index,codec_type,codec_name,sample_rate,channels,duration,bits_per_sample,bits_per_raw_sample:stream_tags=language,title'
    if expected_preset is not None:
        entries += ',artist,album:format_tags=title,artist,album'
    command = [probe, '-v', 'error', '-max_alloc', str(budget.max_alloc_bytes),
        '-protocol_whitelist', 'file', '-format_whitelist', WHITELIST,
        '-enable_drefs', '0', '-use_absolute_path', '0', '-max_streams', '64',
        '-probesize', str(16 * 1024**2), '-analyzeduration', '10000000',
        '-show_entries', entries,
        '-of', 'json', source]
    raw = _run(command, cancelled=cancelled, budget=budget).stdout
    check(cancelled)
    value = _decode(raw)
    if (type(value) is not dict or type(value.get('format')) is not dict
            or type(value.get('streams')) is not list or not 1 <= len(value['streams']) <= 64):
        raise ValueError('Choose a local media file with a bounded stream inventory.')
    formats = value['format'].get('format_name')
    if type(formats) is not str or len(formats) > 256:
        raise ValueError('The media container has no supported identity.')
    names = formats.split(',')
    container = next((name for name in CONTAINERS if name in names), None)
    if container is None:
        raise ValueError('This local container is not supported by the media converter.')
    streams, has_video, indexes = [], False, set()
    for row in value['streams']:
        check(cancelled)
        if type(row) is not dict:
            raise ValueError('Invalid reported media stream.')
        index = _integer(row.get('index'), 'stream index')
        if not 0 <= index <= 65535 or index in indexes:
            raise ValueError('Media stream identities must be distinct and bounded.')
        indexes.add(index)
        if row.get('codec_type') == 'video':
            has_video = True
        if row.get('codec_type') != 'audio':
            continue
        tags = row.get('tags', {})
        if type(tags) is not dict:
            raise ValueError('Invalid bounded audio tags.')
        # Container duration is not stream duration (different track lengths,
        # offsets, video, or subtitles). Missing per-stream evidence stays unknown.
        duration = row.get('duration')
        if duration is None or duration == 'N/A':
            duration = None
        else:
            if type(duration) not in (str, int, float):
                raise ValueError('Invalid reported audio duration.')
            try:
                duration = float(duration)
            except (ValueError, OverflowError) as error:
                raise ValueError('Invalid reported audio duration.') from error
        bits = row.get('bits_per_raw_sample', row.get('bits_per_sample', 0))
        if bits in (None, 'N/A'):
            bits = 0
        streams.append(AudioStream(index, row.get('codec_name'),
            _integer(row.get('sample_rate'), 'sample rate'), _integer(row.get('channels'), 'channel count'),
            duration, tags.get('language', ''), tags.get('title', ''), _integer(bits, 'bit depth')))
    if not streams:
        raise ValueError('The selected file has no supported audio stream to convert.')
    if expected_preset is not None:
        _verify_output_metadata(value, expected_preset)
    check(cancelled)
    return container, has_video, tuple(streams)


def inspect_file(path, selected=None, *, cancelled=lambda: False):
    path = local_path(path, exists=True)
    before = regular(path)
    budget = AudioBudget(timeout=30, max_log_bytes=1024**2, max_output_bytes=4096,
                         threads=1, max_alloc_bytes=64 * 1024**2)
    with processors(selected, cancelled=cancelled) as (_, probe, checksums):
        with verified_reader(path, expected_identity=file_identity(before)) as stream:
            checksum = stream_hash(stream, cancelled)
            container, video, streams = probe_media(probe, path, cancelled=cancelled, budget=budget)
        result = MediaInspection(str(path), before.st_size, checksum, file_identity(before),
                                 container, video, streams, checksums)
    return result


def input_options(container):
    values = ['-protocol_whitelist', 'file', '-format_whitelist', WHITELIST,
              '-max_streams', '64', '-probesize', str(16 * 1024**2),
              '-analyzeduration', '10000000', '-f', container]
    if container == 'mov':
        values += ['-enable_drefs', '0', '-use_absolute_path', '0']
    elif container == 'flac':
        # FLAC can decode altered samples at the correct frame count unless
        # checksum validation is enabled and decoder errors are fatal.
        values += ['-err_detect', 'crccheck+explode']
    return values


def encoding_options(preset):
    if type(preset) is not ConversionPreset:
        raise ValueError('A typed media encoding preset is required.')
    preset.validate_encoder()
    codecs = {'wav': 'pcm_s%dle' % preset.pcm_bits, 'aiff': 'pcm_s%dbe' % preset.pcm_bits,
              'flac': 'flac', 'mp3': 'libmp3lame', 'ogg': 'libvorbis', 'opus': 'libopus',
              'm4a': 'aac', 'm4b': 'aac', 'aac': 'aac', 'wma': 'wmav2'}
    options = ['-c:a', codecs[preset.format], '-ar', str(preset.sample_rate), '-ac', str(preset.channels)]
    if preset.format == 'flac':
        # A normal fixed FLAC block avoids FFmpeg 9.1 deriving its initial
        # block size from a tiny first frame. SMALL_LAST_FRAME retains the
        # exact final samples; no fixed-frame flag or PCM padding is added.
        options += ['-sample_fmt', 's16' if preset.pcm_bits == 16 else 's32',
                    '-bits_per_raw_sample', str(preset.pcm_bits), '-frame_size:a', '4096']
    if preset.format not in ('wav', 'aiff', 'flac'):
        options += ['-b:a', str(preset.bitrate_kbps) + 'k']
    for name in ('title', 'artist', 'album'):
        if getattr(preset, name):
            options += ['-metadata', name + '=' + getattr(preset, name)]
    if preset.format == 'ogg':
        # Short Ogg pages preserve Vorbis granule positions at decode boundaries.
        options += ['-page_duration', '1000']
    if preset.format == 'wav':
        options += ['-rf64', 'auto']
    if preset.format == 'aiff' and any((preset.title, preset.artist, preset.album)):
        # AIFF native chunks do not retain all three reviewed tags.
        options += ['-write_id3v2', '1']
    if preset.format == 'aac' and any((preset.title, preset.artist, preset.album)):
        # Raw ADTS has no ordinary container tags; FFmpeg writes ID3v2 explicitly.
        options += ['-write_id3v2', '1']
    if preset.format in ('m4a', 'm4b'):
        # Avoid millisecond edit-list rounding of the AAC presentation duration.
        options += ['-movie_timescale', str(preset.sample_rate)]
    muxer = {'m4a': 'ipod', 'm4b': 'ipod', 'opus': 'opus', 'aac': 'adts', 'wma': 'asf'}.get(preset.format, preset.format)
    return options + ['-f', muxer]


def preflight_vorbis(binary, preset, *, cancelled, budget):
    """Ask the selected encoder, not a guessed cross-build bitrate table."""
    if type(preset) is not ConversionPreset:
        raise ValueError('A typed media encoding preset is required.')
    check(cancelled)
    if preset.format != 'ogg':
        return
    layout = 'mono' if preset.channels == 1 else 'stereo'
    # Fixed internal silence only: no user expression, source path or output file.
    command = [binary, '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
               '-max_alloc', str(budget.max_alloc_bytes), '-threads', '1',
               '-filter_threads', '1', '-protocol_whitelist', 'file',
               '-f', 'lavfi', '-i', f'anullsrc=r={preset.sample_rate}:cl={layout}',
               '-t', '0.1', '-map', '0:a:0', '-threads', '1',
               *encoding_options(preset), 'pipe:1']
    try:
        result = _run(command, cancelled=cancelled, budget=budget)
    except AudioError as error:
        if type(error) is not AudioError:
            raise
        raise AudioError(f'Vorbis preflight failed for {preset.sample_rate} Hz, '
                         f'{preset.channels} channel(s), {preset.bitrate_kbps} kbit/s: {error}') from error
    check(cancelled)
    if not result.stdout.startswith(b'OggS'):
        raise AudioError('Vorbis preflight produced no Ogg stream.')


def preflight_vorbis_choices(choices, selected=None, *, cancelled):
    """Check distinct encoder geometries before retaining any source media."""
    check(cancelled)
    presets = {}
    for choice in choices:
        check(cancelled)
        preset = choice.preset
        if preset.format == 'ogg':
            key = (preset.sample_rate, preset.channels, preset.bitrate_kbps)
            presets.setdefault(key, preset)
    if not presets:
        return
    budget = AudioBudget(timeout=30, max_log_bytes=1024**2, max_output_bytes=4096,
                         threads=1, max_alloc_bytes=64 * 1024**2)
    with processors(selected, expected=choices[0].source.processor, cancelled=cancelled) as (binary, _, __):
        for preset in presets.values():
            preflight_vorbis(binary, preset, cancelled=cancelled, budget=budget)
    check(cancelled)


def _check_riff_wave_data_extent(stream, end, byteorder, *, cancelled):
    """Check the first finite WAVE data extent without decoding its payload.

    The generic converter also admits non-PCM WAV, so the strict Studio PCM
    parser cannot be required here. Unknown streaming data sizes retain the
    existing decoder policy. A final odd-byte payload need not have padding.
    """
    stream.seek(12)
    for _ in range(1024):
        check(cancelled)
        if stream.tell() == end:
            return  # No data chunk: leave format admission to the decoder.
        if end - stream.tell() < 8:
            return  # No complete data header; keep existing decoder admission.
        header = stream.read(8)
        check(cancelled)
        if len(header) != 8:
            return
        name, size = header[:4], int.from_bytes(header[4:], byteorder)
        if name == b'data' and size in (0, 0xffffffff):
            return
        payload_end = stream.tell() + size
        if payload_end > end:
            raise AudioError('Local audio worker failed: declared WAVE chunk is truncated.')
        if name == b'data':
            return
        stream.seek(payload_end + (size & 1))
    raise AudioError('Local audio worker failed: too many WAVE chunks before audio data.')


def _check_rf64_wave_data_extent(stream, end, ds64_size, data_size, sample_count, *, cancelled):
    """Check the first finite RF64/BW64 audio extent without reading payload.

    An extended-size non-data chunk requires the optional ds64 table; leave
    that layout to the decoder rather than guessing its extent.
    """
    stream.seek(20 + ds64_size + (ds64_size & 1))
    pcm_align = None
    fmt_seen = False
    for _ in range(1024):
        check(cancelled)
        if end - stream.tell() < 8:
            return
        header = stream.read(8)
        check(cancelled)
        if len(header) != 8:
            return
        name, size = header[:4], int.from_bytes(header[4:], 'little')
        if name == b'data':
            # FFmpeg uses ds64 even when the 32-bit data header is finite.
            # Neither finite declaration may exceed the retained file extent.
            raw_extent = 0 if size == 0xffffffff else size
            ds_extent = 0 if data_size == 0xffffffffffffffff else data_size
            if stream.tell() + max(raw_extent, ds_extent) > end:
                raise AudioError('Local audio worker failed: declared WAVE chunk is truncated.')
            if (pcm_align is not None and ds_extent
                    and sample_count not in (0, 0xffffffffffffffff)
                    and sample_count * pcm_align > ds_extent):
                raise AudioError('Local audio worker failed: RF64 PCM payload is shorter than its declared sample count.')
            return
        if size == 0xffffffff:
            return  # Optional extended-size table is not interpreted here.
        payload_end = stream.tell() + size
        if payload_end > end:
            raise AudioError('Local audio worker failed: declared WAVE chunk is truncated.')
        # Fixed-width integer or IEEE float PCM, including exact extensible
        # subtypes, provide independent frame counts with valid geometry.
        # Unknown or compressed declarations retain decoder validation.
        if name == b'fmt ' and not fmt_seen:
            fmt_seen = True
            if (size >= 16 and data_size not in (0, 0xffffffffffffffff)
                    and sample_count not in (0, 0xffffffffffffffff)):
                fmt = stream.read(16)
                check(cancelled)
                if len(fmt) == 16:
                    tag = int.from_bytes(fmt[:2], 'little')
                    bits = int.from_bytes(fmt[14:16], 'little')
                    integer_pcm = tag == 1
                    float_pcm = tag == 3
                    if tag == 0xfffe and size >= 40:
                        extra = stream.read(24)
                        check(cancelled)
                        if (len(extra) == 24
                                and 22 <= int.from_bytes(extra[:2], 'little') <= size - 18):
                            valid_bits = int.from_bytes(extra[2:4], 'little')
                            integer_pcm = (1 <= valid_bits <= bits
                                and extra[8:24] == bytes.fromhex('0100000000001000800000aa00389b71'))
                            float_pcm = (valid_bits == bits
                                and extra[8:24] == bytes.fromhex('0300000000001000800000aa00389b71'))
                    channels = int.from_bytes(fmt[2:4], 'little')
                    align = int.from_bytes(fmt[12:14], 'little')
                    fixed_width = ((integer_pcm and bits in (8, 16, 24, 32))
                                   or (float_pcm and bits in (32, 64)))
                    if fixed_width and channels and align == channels * (bits // 8):
                        pcm_align = align
        stream.seek(payload_end + (size & 1))
    raise AudioError('Local audio worker failed: too many WAVE chunks before audio data.')


def _check_aiff_sound_extent(stream, end, form_type, *, cancelled):
    """Receive the AIFF portion of #652/#664 without replacing WAVE guards.

    Finite SSND extent is independent of FORM length and decoder duration.
    For linear PCM, also retain the COMM frame count and SSND offset contract.
    Unknown streaming sizes and compressed AIFC frame geometry stay unqualified.
    Read only chunk headers and the bounded COMM/SSND prefixes.
    """
    stream.seek(12)
    pcm_bytes = None
    common_size = 22 if form_type == b'AIFC' else 18
    for _ in range(1024):
        check(cancelled)
        if end - stream.tell() < 8:
            return
        chunk = stream.read(8)
        check(cancelled)
        if len(chunk) != 8:
            return
        name, size = chunk[:4], int.from_bytes(chunk[4:], 'big')
        if name == b'SSND' and size in (0, 0xffffffff):
            return
        payload_end = stream.tell() + size
        if payload_end > end:
            raise AudioError('Local audio worker failed: declared media audio chunk is truncated.')
        if name == b'COMM' and size >= common_size:
            common = stream.read(common_size)
            if len(common) == common_size:
                channels = int.from_bytes(common[:2], 'big')
                frames = int.from_bytes(common[2:6], 'big')
                bits = int.from_bytes(common[6:8], 'big')
                encoding = common[18:22]
                integer_pcm = ((form_type == b'AIFF' or encoding in (b'NONE', b'sowt'))
                               and 1 <= bits <= 32)
                float_pcm = (form_type == b'AIFC' and
                             ((encoding in (b'fl32', b'FL32') and bits == 32)
                              or (encoding in (b'fl64', b'FL64') and bits == 64)))
                # These AIFC tags have explicit fixed-width PCM encodings.
                # Only trust exact storage-width declarations.
                tagged_pcm = (form_type == b'AIFC' and
                              (encoding, bits) in ((b'raw ', 8), (b'twos', 16),
                                                   (b'in24', 24), (b'in32', 32)))
                if channels and frames and (integer_pcm or float_pcm or tagged_pcm):
                    pcm_bytes = channels * frames * ((bits + 7) // 8)
        if name == b'SSND':
            sound_header = stream.read(8) if size >= 8 else b''
            check(cancelled)
            if len(sound_header) != 8:
                raise AudioError('Local audio worker failed: incomplete AIFF sound header.')
            offset = int.from_bytes(sound_header[:4], 'big')
            if offset > size - 8:
                raise AudioError('Local audio worker failed: invalid AIFF sound offset.')
            if pcm_bytes is not None and pcm_bytes > size - 8 - offset:
                raise AudioError('Local audio worker failed: AIFF PCM payload is shorter than its declared frame count.')
            check(cancelled)
            return
        stream.seek(payload_end + (size & 1))
    raise AudioError('Local audio worker failed: too many AIFF chunks before audio data.')


def check_declared_extent(stream, container, *, cancelled=lambda: False):
    """Reject truncated declared RIFF/RF64/AVI/AIFF/ASF; return native FLAC extent.

    A decoder may accept a complete prefix at an audio-frame boundary even
    with -xerror. Check the original header on the retained read lease, not
    FFprobe's potentially shortened duration. Unknown streaming lengths and
    other container families remain subject to normal decoding validation.
    A native FLAC STREAMINFO with a nonzero sample count supplies an exact
    rate/frame contract; an unknown count must not be invented.
    """
    check(cancelled)
    if container == 'asf':
        check_asf_extent(stream, cancelled=cancelled)
        return
    if container not in ('wav', 'aiff', 'flac', 'avi'):
        return
    position = stream.tell()
    primary = None
    try:
        stream.seek(0)
        head = stream.read(48)
        total = os.fstat(stream.fileno()).st_size
        check(cancelled)
        if container == 'flac':
            if head[:4] != b'fLaC':
                return None  # Non-native prefixes remain decoder-validated.
            if len(head) < 42 or head[4] & 0x7f or int.from_bytes(head[5:8], 'big') != 34:
                raise AudioError('Local audio worker failed: incomplete FLAC STREAMINFO.')
            packed = int.from_bytes(head[18:26], 'big')
            rate, frames = packed >> 44, packed & ((1 << 36) - 1)
            if not frames:
                return None
            if not 1 <= rate <= 768000:
                raise AudioError('Local audio worker failed: invalid FLAC sample rate.')
            return rate, frames
        if len(head) < 12:
            return  # The decoder rejects an unrecognizable header.
        declared = None
        rf64_data_size = None
        if container == 'wav' and head[8:12] == b'WAVE':
            if head[:4] in (b'RIFF', b'RIFX'):
                value = int.from_bytes(head[4:8], 'little' if head[:4] == b'RIFF' else 'big')
                if value not in (0, 0xffffffff):
                    declared = value
            elif (head[:4] in (b'RF64', b'BW64') and len(head) >= 48 and head[12:16] == b'ds64'
                    and int.from_bytes(head[16:20], 'little') >= 28):
                rf64_data_size = int.from_bytes(head[28:36], 'little')
                value = int.from_bytes(head[20:28], 'little')
                if value not in (0, 0xffffffffffffffff):
                    declared = value
        elif container == 'avi' and head[:4] == b'RIFF' and head[8:12] == b'AVI ':
            # A complete AVI audio chunk is not proof that the declared RIFF
            # finished. Later OpenDML AVIX chunks remain decoder-validated.
            value = int.from_bytes(head[4:8], 'little')
            if value not in (0, 0xffffffff):
                declared = value
        elif container == 'aiff' and head[:4] == b'FORM' and head[8:12] in (b'AIFF', b'AIFC'):
            value = int.from_bytes(head[4:8], 'big')
            if value not in (0, 0xffffffff):
                declared = value
        if declared is not None and declared + 8 > total:
            raise AudioError('Local audio worker failed: declared media container is truncated.')
        if (container == 'wav' and head[:4] in (b'RIFF', b'RIFX')
                and head[8:12] == b'WAVE'):
            # Unknown outer size does not erase a finite data chunk extent.
            _check_riff_wave_data_extent(stream, total if declared is None else declared + 8,
                'little' if head[:4] == b'RIFF' else 'big', cancelled=cancelled)
        if rf64_data_size is not None:
            ds64_size = int.from_bytes(head[16:20], 'little')
            table_entries = int.from_bytes(head[44:48], 'little')
            end = total if declared is None else declared + 8
            # The fixed prefix and optional 12-byte entries must fit the
            # declared ds64 payload, even when the outer size is unknown.
            if 20 + ds64_size > end or 28 + 12 * table_entries > ds64_size:
                raise AudioError('Local audio worker failed: declared ds64 chunk or table is truncated.')
            # Unknown outer and ds64 sizes do not erase a finite 32-bit data
            # declaration. The bounded walk also preserves unknown data sizes.
            _check_rf64_wave_data_extent(stream, end, ds64_size, rf64_data_size,
                int.from_bytes(head[36:44], 'little'), cancelled=cancelled)
        if (container == 'aiff' and head[:4] == b'FORM'
                and head[8:12] in (b'AIFF', b'AIFC')):
            _check_aiff_sound_extent(stream, total if declared is None else declared + 8,
                head[8:12], cancelled=cancelled)
    except BaseException as error:
        primary = error
        raise
    finally:
        cleanup = None
        try:
            stream.seek(position)
        except Exception as failure:
            cleanup = failure

        # A Stop arriving during restoration must not be hidden by an earlier
        # ordinary read/parse failure. Existing process-control and cancellation
        # exceptions remain authoritative.
        if primary is None or not isinstance(
                primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)):
            try:
                check(cancelled)
            except BaseException as cancellation:
                if cleanup is not None and cancellation is not cleanup:
                    cancellation.add_note(
                        'Media reader position restoration also failed: '
                        + type(cleanup).__name__
                    )
                if primary is not None and cancellation is not primary:
                    cancellation.add_note(
                        'Media reader operation also failed: '
                        + type(primary).__name__
                    )
                raise

        if cleanup is not None:
            if primary is None:
                raise cleanup
            if cleanup is not primary:
                primary.add_note(
                    'Media reader position restoration also failed: '
                    + type(cleanup).__name__
                )


def probe_aiff_extent(probe, source, stream_index, *, cancelled, budget):
    """Ask the admitted demuxer for an exact, integer AIFF sample extent.

    Floating-point duration is not a frame authority. An integral duration
    in a one-sample time base is only a candidate until decoding verifies it.
    Keep the existing bounded process, parser, protocol and demuxer guards.
    """
    check(cancelled)
    command = [probe, '-v', 'error', '-max_alloc', str(budget.max_alloc_bytes),
        *input_options('aiff'), '-select_streams', str(stream_index),
        '-show_entries', 'stream=index,sample_rate,time_base,duration_ts', '-of', 'json', source]
    value = _decode(_run(command, cancelled=cancelled, budget=budget).stdout)
    check(cancelled)
    if (type(value) is not dict or type(value.get('streams')) is not list
            or len(value['streams']) != 1 or type(value['streams'][0]) is not dict):
        raise ValueError('The selected AIFF stream has no bounded sample inventory.')
    stream = value['streams'][0]
    if _integer(stream.get('index'), 'AIFF stream index') != stream_index:
        raise ValueError('The AIFF sample inventory differs from the selected stream.')
    rate = _integer(stream.get('sample_rate'), 'AIFF sample rate')
    if not 1000 <= rate <= 768000:
        raise ValueError('Invalid reported AIFF sample rate.')
    duration = stream.get('duration_ts')
    if stream.get('time_base') != f'1/{rate}' or duration in (None, 'N/A'):
        return None
    frames = _integer(duration, 'AIFF sample count')
    if frames < 0:
        raise ValueError('Invalid reported AIFF sample count.')
    return (rate, frames) if frames else None


def verify_flac_extent(common, source, stream_index, extent, *, cancelled, budget):
    return verify_lossless_extent(common, source, stream_index, extent, container='flac',
                                  cancelled=cancelled, budget=budget)


def verify_lossless_extent(common, source, stream_index, extent, *, container, cancelled, budget):
    """Count the actual decoded prefix without retaining a second PCM file."""
    if container not in ('flac', 'aiff'):
        raise ValueError('An admitted lossless source container is required.')
    if extent is None:
        return
    check(cancelled)
    rate, frames = extent
    last = [None]
    if '-xerror' not in common:
        common = [*common, '-xerror']
    def observed(seconds):
        last[0] = seconds
    # Force contiguous sample timestamps. The existing runner streams only
    # the latest microsecond progress value; no per-frame log or audio file.
    # At the admitted rates (< 1 MHz), nearest-frame rounding is unambiguous.
    command = [*common, *input_options(container), '-i', source, '-map', '0:' + str(stream_index),
        '-vn', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
        '-threads', str(budget.threads), '-af', 'asettb=expr=1/sr,asetpts=N',
        '-c:a', 'pcm_s16le', '-ar', str(rate), '-progress', 'pipe:1', '-nostats', '-f', 'null', '-']
    _run(command, cancelled=cancelled, budget=budget, progress=observed)
    check(cancelled)
    if last[0] is None or round(last[0] * rate) != frames:
        raise AudioError('Local audio worker failed: decoded ' + container.upper()
                         + ' differs from its declared frame count.')



def check_ogg_extent(stream, *, cancelled):
    """Check Ogg page bounds, CRC, packet continuity and logical end markers without decoding.

    This is a structural integrity check, not an audio-quality
    guarantee. Support chained and multiplexed logical streams.
    """
    from zlib import crc32

    # Ogg uses the non-reflected 0x04c11db7 polynomial, initial zero and
    # no final XOR. Reverse bits around the standard reflected CRC32.
    reverse_bits = bytes(int(f'{value:08b}'[::-1], 2) for value in range(256))
    position = stream.tell()
    error = 'Local audio worker failed: incomplete Ogg logical stream or page.'
    active = {}
    saw_page = False
    primary = None
    try:
        stream.seek(0)
        total = os.fstat(stream.fileno()).st_size
        while stream.tell() < total:
            check(cancelled)
            head = stream.read(27)
            check(cancelled)
            if len(head) != 27 or head[:5] != b'OggS\x00' or head[5] & ~7:
                raise AudioError(error)
            flags = head[5]
            serial = int.from_bytes(head[14:18], 'little')
            sequence = int.from_bytes(head[18:22], 'little')
            segment_count = head[26]
            check(cancelled)
            lacing = stream.read(segment_count)
            check(cancelled)
            if len(lacing) != segment_count:
                raise AudioError(error)
            payload_size = sum(lacing)
            check(cancelled)
            if stream.tell() + payload_size > total:
                raise AudioError(error)
            if flags & 2:
                if serial in active or sequence != 0 or len(active) >= 64:
                    raise AudioError(error)
                active[serial] = (0, False)
            if serial not in active or active[serial][0] != sequence:
                raise AudioError(error)
            pending = active[serial][1]
            # A 255 lacing value requires another segment, even if the
            # terminating segment has zero bytes (RFC 3533). Track this per
            # logical stream, including pages interleaved with other streams.
            if bool(flags & 1) != (pending and bool(lacing)):
                raise AudioError(error + ' Ogg packet continuation mismatch.')
            pending = (lacing[-1] == 255) if lacing else pending
            if flags & 4:
                if pending:
                    raise AudioError(error + ' Ogg packet incomplete at end of stream.')
                del active[serial]
            else:
                active[serial] = ((sequence + 1) & 0xffffffff, pending)
            payload = stream.read(payload_size)
            check(cancelled)
            if len(payload) != sum(lacing):
                raise AudioError(error)
            page = head[:22] + bytes(4) + head[26:] + lacing + payload
            reflected = crc32(page.translate(reverse_bits), 0xffffffff) ^ 0xffffffff
            actual = int.from_bytes(reflected.to_bytes(4, 'little').translate(reverse_bits), 'big')
            if actual != int.from_bytes(head[22:26], 'little'):
                raise AudioError(error + ' Ogg page CRC mismatch.')
            saw_page = True
        check(cancelled)
        if not saw_page or active:
            raise AudioError(error)
    except BaseException as failure:
        primary = failure
        raise
    finally:
        _restore_reader_position(
            stream, position, primary=primary, cancelled=cancelled
        )


def _mp3_frame_size(value):
    """Return a conventional MPEG Layer III frame size, not a sync guess."""
    version, layer = (value >> 19) & 3, (value >> 17) & 3
    bitrate, frequency = (value >> 12) & 15, (value >> 10) & 3
    if (value >> 21 != 0x7ff or version == 1 or layer != 1
            or bitrate in (0, 15) or frequency == 3):
        return None
    rate = (44100, 48000, 32000)[frequency] // (1 if version == 3 else 2 if version == 2 else 4)
    kbps = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
            if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))[bitrate]
    return (144000 if version == 3 else 72000) * kbps // rate + ((value >> 9) & 1)


# Poll the full resource/identity/Stop callback at bounded frame intervals.
# Retain eager checks for the first block, including short scans; each header
# is still validated. The callback may perform filesystem I/O.
_MP3_CHECKPOINT_FRAMES = 32


def _mp3_id3v1_boundary(stream, start, end, *, cancelled):
    """Confirm TAG starts at a frame boundary; payload bytes may spell TAG.

    Scan headers only, and only for the ambiguous overlap between the declared
    audio extent and a possible ID3v1 trailer. Unknown/free-format geometry is
    not sufficient proof to subtract bytes from the physical size.
    """
    offset = start
    scanned = 0
    while offset < end:
        if scanned < _MP3_CHECKPOINT_FRAMES or scanned % _MP3_CHECKPOINT_FRAMES == 0:
            check(cancelled)
        stream.seek(offset)
        head = stream.read(4)
        if len(head) != 4:
            check(cancelled)
            return False
        size = _mp3_frame_size(int.from_bytes(head, 'big'))
        if size is None or size > end - offset:
            check(cancelled)
            return False
        offset += size
        scanned += 1
    check(cancelled)
    return offset == end and end > start


def _mp3_check_frame_count(stream, start, end, count, *, cancelled):
    """Check conventional frame extents, with an optional Xing/Info count.

    An unindexed stream has no independent total count, but its recognized
    frame headers still declare a finite payload size. Unknown/free-format
    framing and unknown trailers remain decoder-validated. Seek over payloads.
    """
    offset = start
    scanned = 0
    error = ('Local audio worker failed: declared MP3 frame extent is truncated.'
             if count is None else 'Local audio worker failed: declared MP3 frame count is truncated.')
    while count is None or count:
        if scanned < _MP3_CHECKPOINT_FRAMES or scanned % _MP3_CHECKPOINT_FRAMES == 0:
            check(cancelled)
        if offset == end:
            check(cancelled)
            if count is None:
                return
            raise AudioError(error)
        stream.seek(offset)
        head = stream.read(4)
        if end - offset == 128 and head[:3] == b'TAG':
            check(cancelled)
            if count is None:
                return
            raise AudioError(error)
        if len(head) != 4:
            check(cancelled)
            return  # Unrecognized tail; no exact frame-count conclusion.
        size = _mp3_frame_size(int.from_bytes(head, 'big'))
        if size is None:
            check(cancelled)
            return
        if size > end - offset:
            check(cancelled)
            raise AudioError(error)
        offset += size
        scanned += 1
        if count is not None:
            count -= 1
    check(cancelled)


def check_mp3_extent(stream, *, cancelled):
    """Reject a physically truncated conventional MPEG Layer III extent.

    Inspect the first frame after a conventional ID3v2 tag; when a possible
    ID3v1 trailer overlaps the declared extent, confirm its frame boundary.
    A missing or unsupported header does not prove completeness; the decoder
    still checks the payload. This is not a full MPEG frame/CRC validator.
    """
    position = stream.tell()
    error = 'Local audio worker failed: declared MP3 byte extent is truncated.'
    try:
        check(cancelled)
        total = os.fstat(stream.fileno()).st_size
        stream.seek(0)
        tag = stream.read(10)
        start = 0
        if tag[:3] == b'ID3':
            if len(tag) != 10 or tag[3] not in (2, 3, 4) or any(b & 128 for b in tag[6:10]):
                return
            size = 0
            for b in tag[6:10]:
                size = (size << 7) | b
            start = 10 + size + (10 if tag[3] == 4 and tag[5] & 16 else 0)
            if start > total:
                raise AudioError(error)
        stream.seek(start)
        head = stream.read(4)
        if len(head) != 4:
            return
        value = int.from_bytes(head, 'big')
        version, mode = (value >> 19) & 3, (value >> 6) & 3
        frame_size = _mp3_frame_size(value)
        if frame_size is None:
            return
        # Conventional unprotected MPEG-1/2/2.5 Layer III side information.
        side = (17 if mode == 3 else 32) if version == 3 else (9 if mode == 3 else 17)
        offset = 4 + side
        marker = b''
        if value & 0x10000 and offset + 8 <= frame_size:
            stream.seek(start + offset)
            marker = stream.read(8)
        if len(marker) != 8 or marker[:4] not in (b'Xing', b'Info'):
            _mp3_check_frame_count(stream, start, total, None, cancelled=cancelled)
            return
        flags = int.from_bytes(marker[4:8], 'big')
        if flags & ~15 or not flags & 3:
            _mp3_check_frame_count(stream, start, total, None, cancelled=cancelled)
            return
        offset += 8
        fields = 4 * (bool(flags & 1) + bool(flags & 2))
        if offset + fields > frame_size:
            _mp3_check_frame_count(stream, start, total, None, cancelled=cancelled)
            return
        stream.seek(start + offset)
        lengths = stream.read(fields)
        if len(lengths) != fields:
            raise AudioError(error)
        count = int.from_bytes(lengths[:4], 'big') if flags & 1 else 0
        declared = int.from_bytes(lengths[-4:], 'big') if flags & 2 else 0
        if declared >= frame_size:
            declared_end = start + declared
            if declared_end > total:
                raise AudioError(error)
            # Xing/Info counts MPEG bytes, not a trailing 128-byte ID3v1 tag.
            # A missing short frame may be concealed by that tag's length.
            tail = total - 128
            if start + frame_size <= tail < declared_end:
                stream.seek(tail)
                if (stream.read(3) == b'TAG' and
                        _mp3_id3v1_boundary(stream, start, tail, cancelled=cancelled)):
                    raise AudioError(error)
        if count:
            _mp3_check_frame_count(stream, start + frame_size, total, count,
                                   cancelled=cancelled)
        else:
            _mp3_check_frame_count(stream, start, total, None, cancelled=cancelled)
        check(cancelled)
    finally:
        stream.seek(position)


def lossless_pcm_recipe(source, row, preset, *, cancelled, verified_source_extent=None):
    """Return exact expected frames and a fixed internal filter, when qualified.

    Reuse the studio's short-interval resampling contract for strict integer
    WAV/RF64 and supplied lossless extents already verified by decoding.
    An unchanged rate preserves frames; very short rate-changing inputs need
    a bounded zero-tail flush. Longer resampling, unknown source geometry and
    lossy targets retain existing validation. Filters preserve input precision.
    """
    if row['stream_index'] != 0 or preset.format not in ('wav', 'aiff', 'flac'):
        return None, ()
    check(cancelled)
    if row['container'] == 'wav':
        try:
            info = wav_info(source, allowed_sample_widths=(1, 2, 3, 4))
        except ValueError:
            check(cancelled)
            return None, ()
        rate, count = info.rate, info.frames
    elif row['container'] in ('flac', 'aiff') and verified_source_extent is not None:
        # The caller must verify this exact rate/frame contract against the
        # actual decoded source while retaining its immutable read lease.
        rate, count = verified_source_extent
    else:
        return None, ()
    check(cancelled)
    if rate == preset.sample_rate:
        return count, ()
    frames = short_voice_resample_frames(rate, count, preset.sample_rate)
    if frames is None:
        return None, ()
    graph = exact_resample_filters(rate, count, preset.sample_rate, frames)
    return frames, ('-af', ','.join(graph))


def check_matroska_extent(stream, *, cancelled):
    """Check finite document-level EBML extents without decoding block data.

    FFmpeg can return success for a finite Segment cut at a complete Cluster
    boundary, even with -xerror. Sizes exclude their ID/size headers; IDs keep
    their VINT marker and sizes use the remaining bits (RFC 8794, RFC 9559).
    Seek over finite payloads, including Segments containing unknown-sized
    Clusters. An unknown-sized Segment has no independent EOF authority: leave
    its body to ordinary decoding rather than inventing a completeness claim.
    Global elements and concatenated finite documents remain supported.
    """
    position = stream.tell()
    error = 'Local audio worker failed: declared Matroska element is truncated or invalid.'
    primary = None

    def integer(max_width, *, identifier=False):
        check(cancelled)
        first = stream.read(1)
        check(cancelled)
        if not first:
            raise AudioError(error)
        width = 9 - first[0].bit_length()
        if width > max_width:
            raise AudioError(error)
        check(cancelled)
        tail = stream.read(width - 1)
        check(cancelled)
        if len(tail) != width - 1:
            raise AudioError(error)
        value = int.from_bytes(first + tail, 'big')
        mask = (1 << (7 * width)) - 1
        return (value if identifier else value & mask), mask

    try:
        check(cancelled)
        total = os.fstat(stream.fileno()).st_size
        offset = 0
        while offset < total:
            check(cancelled)
            stream.seek(offset)
            identity, _ = integer(4, identifier=True)
            size, unknown = integer(8)
            if size == unknown:
                if identity != 0x18538067:  # Only Segment may be unknown at this level.
                    raise AudioError(error)
                check(cancelled)
                return
            offset = stream.tell() + size
            if offset > total:
                raise AudioError(error)
        check(cancelled)
    except BaseException as failure:
        primary = failure
        raise
    finally:
        _restore_reader_position(
            stream, position, primary=primary, cancelled=cancelled
        )


def check_mov_extent(stream, *, cancelled):
    """Validate declared top-level ISO BMFF/QuickTime box extents.

    Fast-start and fragmented files can decode a shortened complete packet
    prefix successfully. A zero-sized box explicitly extends to EOF and
    provides no independent evidence of completeness. Seek over payloads;
    never load an entire mdat, moov or user-defined box into memory.
    """
    position = stream.tell()
    error = 'Local audio worker failed: declared MOV box is truncated or invalid.'
    primary = None
    try:
        check(cancelled)
        total = os.fstat(stream.fileno()).st_size
        offset = 0
        while offset < total:
            check(cancelled)
            stream.seek(offset)
            check(cancelled)
            head = stream.read(8)
            check(cancelled)
            if len(head) != 8:
                raise AudioError(error)
            size = int.from_bytes(head[:4], 'big')
            header_size = 8
            if size == 1:
                check(cancelled)
                extended = stream.read(8)
                check(cancelled)
                if len(extended) != 8:
                    raise AudioError(error)
                size = int.from_bytes(extended, 'big')
                header_size += 8
            elif size == 0:
                size = total - offset
            if head[4:] == b'uuid':
                header_size += 16
            if size < header_size or size > total - offset:
                raise AudioError(error)
            offset += size
        check(cancelled)
    except BaseException as failure:
        primary = failure
        raise
    finally:
        _restore_reader_position(
            stream, position, primary=primary, cancelled=cancelled
        )


def check_adts_extent(stream, *, cancelled):
    """Reject an incomplete declared ADTS frame, not an unknown duration.

    ADTS has no total frame count. A prefix ending on a complete frame
    remains indistinguishable from a shorter recording. Recognize ID3v2
    tags at frame boundaries; leave other framing to the existing decoder.
    """
    position = stream.tell()
    error = 'Local audio worker failed: declared ADTS frame or tag is truncated or invalid.'
    primary = None
    try:
        check(cancelled)
        total = os.fstat(stream.fileno()).st_size
        offset = 0
        seen_frame = False
        while offset < total:
            check(cancelled)
            stream.seek(offset)
            head = stream.read(10)
            check(cancelled)
            if head[:3] == b'ID3':
                if len(head) != 10:
                    raise AudioError(error)
                if (head[3] not in (2, 3, 4)
                        or any(b & 128 for b in head[6:10])):
                    return
                size = 0
                for b in head[6:10]:
                    size = (size << 7) | b
                size += 10 + (10 if head[3] == 4 and head[5] & 16 else 0)
            elif head[:1] == b'\xff':
                if len(head) == 1:
                    if seen_frame:
                        raise AudioError(error)
                    return
                if head[1] & 0xf6 != 0xf0:
                    return
                if len(head) < 7:
                    raise AudioError(error)
                if ((head[2] >> 2) & 15) >= 13:
                    return  # Reserved frequency indexes are not qualified here.
                header_size = 7 if head[1] & 1 else 9
                size = ((head[3] & 3) << 11) | (head[4] << 3) | (head[5] >> 5)
                if size < header_size:
                    raise AudioError(error)
                seen_frame = True
            else:
                return  # No trustworthy frame boundary for another framing.
            if size > total - offset:
                raise AudioError(error)
            offset += size
        check(cancelled)
    except BaseException as failure:
        primary = failure
        raise
    finally:
        cleanup = None
        try:
            stream.seek(position)
        except Exception as failure:
            cleanup = failure

        # A Stop arriving during restoration must not be hidden by an earlier
        # ordinary read/parse failure. Existing process-control and cancellation
        # exceptions remain authoritative.
        if primary is None or not isinstance(
                primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)):
            try:
                check(cancelled)
            except BaseException as cancellation:
                if cleanup is not None and cancellation is not cleanup:
                    cancellation.add_note(
                        'Media reader position restoration also failed: '
                        + type(cleanup).__name__
                    )
                if primary is not None and cancellation is not primary:
                    cancellation.add_note(
                        'Media reader operation also failed: '
                        + type(primary).__name__
                    )
                raise

        if cleanup is not None:
            if primary is None:
                raise cleanup
            if cleanup is not primary:
                primary.add_note(
                    'Media reader position restoration also failed: '
                    + type(cleanup).__name__
                )


def check_asf_extent(stream, *, cancelled):
    """Check finalized ASF extents without interpreting compressed timestamps.

    File Properties and the Data Object repeat the packet count. For fixed
    packet sizes they also supply an exact independent payload byte count.
    Broadcast metadata is explicitly provisional; it cannot establish a
    complete recording. Seek across header objects, never read audio packets.
    """
    header_id = bytes.fromhex('3026b2758e66cf11a6d900aa0062ce6c')
    properties_id = bytes.fromhex('a1dcab8c47a9cf118ee400c00c205365')
    data_id = bytes.fromhex('3626b2758e66cf11a6d900aa0062ce6c')
    position = stream.tell()
    def fail():
        raise AudioError('Local audio worker failed: inconsistent or truncated declared ASF extent.')
    def number(data, start, length=8):
        return int.from_bytes(data[start:start + length], 'little')
    primary = None
    try:
        check(cancelled)
        total = os.fstat(stream.fileno()).st_size
        stream.seek(0)
        header = stream.read(30)
        check(cancelled)
        if header[:16] != header_id:
            return  # Unrecognized prefixes remain decoder-validated.
        if len(header) != 30:
            fail()
        end = number(header, 16)
        count = number(header, 24, 4)
        if not 30 <= end <= total or count > (end - 30) // 24:
            fail()
        offset, properties = 30, None
        for _ in range(count):
            check(cancelled)
            if offset + 24 > end:
                fail()
            stream.seek(offset)
            obj = stream.read(24)
            check(cancelled)
            size = number(obj, 16)
            if len(obj) != 24 or not 24 <= size <= end - offset:
                fail()
            if obj[:16] == properties_id:
                if size < 104 or properties is not None:
                    fail()
                properties = stream.read(80)
                check(cancelled)
                if len(properties) != 80:
                    fail()
            offset += size
        if offset != end or properties is None:
            fail()
        check(cancelled)
        stream.seek(end)
        data = stream.read(50)
        check(cancelled)
        if len(data) != 50 or data[:16] != data_id or data[24:40] != properties[:16]:
            fail()
        if number(properties, 64, 4) & 1:
            return  # Broadcast flags make size/count fields provisional.
        file_size = number(properties, 16)
        data_size = number(data, 16)
        packets = number(properties, 32)
        data_packets = number(data, 40)
        minimum = number(properties, 68, 4)
        maximum = number(properties, 72, 4)
        if (file_size > total or not 50 <= data_size <= total - end
                or (file_size and end + data_size > file_size)
                or packets != data_packets):
            fail()
        if minimum and maximum and minimum > maximum:
            fail()
        if minimum and maximum == minimum and packets * minimum != data_size - 50:
            fail()
        check(cancelled)
    except BaseException as failure:
        primary = failure
        raise
    finally:
        cleanup = None
        try:
            stream.seek(position)
        except Exception as failure:
            cleanup = failure

        # A Stop arriving during restoration must not be hidden by an earlier
        # ordinary read/parse failure. Existing process-control and cancellation
        # exceptions remain authoritative.
        if primary is None or not isinstance(
                primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError)):
            try:
                check(cancelled)
            except BaseException as cancellation:
                if cleanup is not None and cancellation is not cleanup:
                    cancellation.add_note(
                        'Media reader position restoration also failed: '
                        + type(cleanup).__name__
                    )
                if primary is not None and cancellation is not primary:
                    cancellation.add_note(
                        'Media reader operation also failed: '
                        + type(primary).__name__
                    )
                raise

        if cleanup is not None:
            if primary is None:
                raise cleanup
            if cleanup is not primary:
                primary.add_note(
                    'Media reader position restoration also failed: '
                    + type(cleanup).__name__
                )


def convert_item(job, definition, row, stage, selected=None, *, cancelled, budget, progress=None):
    started = time.perf_counter_ns()
    duration_ns = int(budget.timeout * 1_000_000_000)
    outer_cancelled = cancelled
    def bounded_cancelled():
        if time.perf_counter_ns() - started >= duration_ns:
            raise TimeoutError('The media item exceeded its selected time allowance.')
        return outer_cancelled()
    cancelled = bounded_cancelled
    check(cancelled)
    source = job / row['retained']
    before = regular(source)
    if before.st_size != row['bytes']:
        raise ValueError('A retained media source changed size.')
    expected = tuple(definition['processor'][name] for name in ('ffmpeg_sha256', 'ffprobe_sha256'))
    preset = ConversionPreset.from_dict(row['preset'])
    target = stage / output_name(row)
    verified = stage / 'verification.wav'
    with processors(selected, expected=expected, cancelled=cancelled) as (binary, probe, _):
        if preset.format == 'ogg':
            preflight_vorbis(binary, preset, cancelled=cancelled, budget=budget)
        with verified_reader(source, expected_identity=file_identity(before)) as incoming:
            if stream_hash(incoming, cancelled) != row['sha256']:
                raise ValueError('A retained media source differs from its reviewed bytes.')
            source_extent = check_declared_extent(incoming, row['container'], cancelled=cancelled)
            if row['container'] == 'matroska':
                check_matroska_extent(incoming, cancelled=cancelled)
            elif row['container'] == 'mov':
                check_mov_extent(incoming, cancelled=cancelled)
            elif row['container'] == 'aac':
                check_adts_extent(incoming, cancelled=cancelled)
            elif row['container'] == 'ogg':
                check_ogg_extent(incoming, cancelled=cancelled)
            elif row['container'] == 'mp3':
                check_mp3_extent(incoming, cancelled=cancelled)
            # FFmpeg can otherwise return success after reporting corrupt packets,
            # publishing a shortened output as a verified complete conversion.
            # Apply fail-fast decoding to both the source and the verification PCM.
            common = [binary, '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
                      '-max_alloc', str(budget.max_alloc_bytes), '-threads', str(budget.threads)]
            verified_source_extent = None
            if row['container'] == 'flac':
                verify_flac_extent(common, source, row['stream_index'], source_extent,
                                   cancelled=cancelled, budget=budget)
                verified_source_extent = source_extent
            elif row['container'] == 'aiff' and preset.format in ('wav', 'aiff', 'flac'):
                candidate_extent = probe_aiff_extent(probe, source, row['stream_index'],
                                                     cancelled=cancelled, budget=budget)
                verify_lossless_extent(common, source, row['stream_index'], candidate_extent,
                                       container='aiff', cancelled=cancelled, budget=budget)
                verified_source_extent = candidate_extent
            expected_frames, resample_options = lossless_pcm_recipe(source, row, preset,
                cancelled=cancelled, verified_source_extent=verified_source_extent)
            command = [*common, *input_options(row['container']), '-i', source,
                '-map', '0:' + str(row['stream_index']), '-vn', '-sn', '-dn',
                '-map_metadata', '-1', '-map_chapters', '-1', '-threads', str(budget.threads),
                *resample_options, *encoding_options(preset),
                '-progress', 'pipe:1', '-nostats', target]
            _run(command, cancelled=cancelled, budget=budget, watch=(stage,), progress=progress)
            if preset.format == 'mp3':
                correct_ffmpeg_mp3_delay(target, expected_rate=preset.sample_rate,
                    expected_channels=preset.channels, check=lambda: check(cancelled))
            # The result is closed and the complete owned family is gone before
            # another reader or validation process can inspect it.
            with target.open('r+b') as output:
                os.fsync(output.fileno())
            with verified_reader(target) as output:
                output_extent = check_declared_extent(output, OUTPUT_CONTAINERS[preset.format], cancelled=cancelled)
                if OUTPUT_CONTAINERS[preset.format] == 'mov':
                    check_mov_extent(output, cancelled=cancelled)
                elif OUTPUT_CONTAINERS[preset.format] == 'aac':
                    check_adts_extent(output, cancelled=cancelled)
                elif OUTPUT_CONTAINERS[preset.format] == 'ogg':
                    check_ogg_extent(output, cancelled=cancelled)
                elif OUTPUT_CONTAINERS[preset.format] == 'mp3':
                    check_mp3_extent(output, cancelled=cancelled)
                container, video, streams = probe_media(probe, target, cancelled=cancelled, budget=budget,
                                                        expected_preset=preset)
                if (video or len(streams) != 1 or container != OUTPUT_CONTAINERS[preset.format]
                        or streams[0].sample_rate != preset.sample_rate or streams[0].channels != preset.channels):
                    raise ValueError('The encoded output differs from the selected audio profile.')
                # Decode every sample, not only the media header. The temporary
                # verification PCM shares the declared job disk/time allowance.
                command = [*common, *input_options(container), '-i', target, '-map', '0:' + str(streams[0].index),
                    '-vn', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
                    '-c:a', 'pcm_s16le', '-f', 'wav', '-rf64', 'auto', verified]
                _run(command, cancelled=cancelled, budget=budget, watch=(stage,))
                pcm = wav_info(verified)
                if pcm.rate != preset.sample_rate or pcm.channels != preset.channels:
                    raise ValueError('Decoded audio does not match the selected sample format.')
                if expected_frames is not None and pcm.frames != expected_frames:
                    raise ValueError('Decoded lossless audio differs from the expected PCM frame count.')
                if output_extent is not None and (pcm.rate, pcm.frames) != output_extent:
                    raise AudioError('Local audio worker failed: decoded FLAC differs from its declared frame count.')
                result = {'path': target.name, 'bytes': os.fstat(output.fileno()).st_size,
                    'sha256': stream_hash(output, cancelled), 'codec': streams[0].codec,
                    'sample_rate': pcm.rate, 'channels': pcm.channels,
                    'pcm_bits': streams[0].pcm_bits if preset.format in ('wav', 'aiff', 'flac') else 0,
                    'decoded_frames': pcm.frames}
            verified.unlink()
    # Both source and executable read leases have validated before publication.
    check(cancelled)
    return result

"""Repair the split encoder-delay tag in newly encoded local FFmpeg MP3s.

FFmpeg 9.1 splits libmp3lame's 1105 initial samples across two 576-sample
packets. Its MP3 muxer retains only the first packet's skip count, writing a
47-sample LAME delay instead of 576. The encoded audio and terminal padding
are correct; only the first-frame delay and its tag CRC need correction.
This helper is for private encoder outputs, never imported audio or masters.
Direct same-rate PCM export can also repair the bounded long-stream terminal
padding clamp, using the authoritative source extent.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat

from ..native_file_metadata import stream_change_time
from .jobs import file_identity, regular_file, verified_reader


def _crc16(data):
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xA001 if value & 1 else 0)
    return value


def _tag_crc(frame, crc_offset):
    # FFmpeg hashes 190 bytes of its zero-padded first-frame buffer, including
    # a zero CRC field when a mono/low-rate header places it before byte 190.
    prefix = bytearray(frame[:190]).ljust(190, b'\0')
    for index in range(crc_offset, min(crc_offset + 2, len(prefix))):
        prefix[index] = 0
    return _crc16(prefix)


def _correction(stream, total, *, expected_rate, expected_channels, expected_frames,
                exact_long_tail=False):
    error = 'The encoded MP3 has an inconsistent gapless header.'
    tag = stream.read(10)
    start = 0
    if tag[:3] == b'ID3':
        if (len(tag) != 10 or tag[3] not in (2, 3, 4)
                or any(value & 128 for value in tag[6:10])):
            raise ValueError(error)
        size = 0
        for value in tag[6:10]:
            size = (size << 7) | value
        start = 10 + size + (10 if tag[3] == 4 and tag[5] & 16 else 0)
    if start + 4 > total:
        raise ValueError(error)
    stream.seek(start)
    raw = stream.read(4)
    if len(raw) != 4:
        raise ValueError(error)
    header = int.from_bytes(raw, 'big')
    version, layer = (header >> 19) & 3, (header >> 17) & 3
    bitrate, frequency, mode = (header >> 12) & 15, (header >> 10) & 3, (header >> 6) & 3
    if (header >> 21 != 0x7ff or version == 1 or layer != 1
            or bitrate in (0, 15) or frequency == 3):
        raise ValueError(error)
    if version == 3:
        return None  # MPEG-1's 1152-sample first packet retains the full delay.
    if not header & 0x10000:
        raise ValueError(error)
    rate = (44100, 48000, 32000)[frequency] // (2 if version == 2 else 4)
    channels = 1 if mode == 3 else 2
    kbps = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)[bitrate]
    frame_size = 72000 * kbps // rate + ((header >> 9) & 1)
    xing = 4 + (9 if channels == 1 else 17)
    if xing + 156 > frame_size or start + frame_size > total:
        raise ValueError(error)
    stream.seek(start)
    frame = stream.read(frame_size)  # At most 1441 bytes; never scan the payload.
    if (len(frame) != frame_size or frame[xing:xing + 4] not in (b'Xing', b'Info')
            or int.from_bytes(frame[xing + 4:xing + 8], 'big') != 15
            or frame[xing + 120:xing + 124] not in (b'Lavc', b'Lavf')):
        raise ValueError(error)
    packed_offset, crc_offset = xing + 141, xing + 154
    packed = int.from_bytes(frame[packed_offset:packed_offset + 3], 'big')
    delay, padding = packed >> 12, packed & 4095
    if delay not in (47, 576):
        return None
    count = int.from_bytes(frame[xing + 8:xing + 12], 'big')
    declared_bytes = int.from_bytes(frame[xing + 12:xing + 16], 'big')
    corrected_frames = count * 576 - 576 - padding
    # libmp3lame/FFmpeg can clamp terminal padding to 1105 at a low-rate
    # frame boundary. Only direct same-rate PCM export supplies the exact
    # original extent. Short streams (<=576 frames) need the existing policy:
    # some decoders cannot discard a whole terminal packet in those streams.
    tail_extra = 0
    if (exact_long_tail and type(expected_frames) is int and expected_frames > 576
            and expected_rate == rate and expected_channels == channels
            and padding == 1105 and 0 < corrected_frames - expected_frames <= 46):
        tail_extra = corrected_frames - expected_frames
    if delay != 47 and not tail_extra:
        return None  # Preserve unaffected/corrected encoders byte for byte.
    if (declared_bytes != total - start or declared_bytes <= frame_size or count == 0
            or corrected_frames <= 0
            or (expected_rate is not None and rate != expected_rate)
            or (expected_channels is not None and channels != expected_channels)
            or (expected_frames is not None and not 0 <= corrected_frames - expected_frames <= 46)
            or int.from_bytes(frame[crc_offset:crc_offset + 2], 'big') != _tag_crc(frame, crc_offset)):
        raise ValueError(error)
    repaired = bytearray(frame)
    repaired[packed_offset:packed_offset + 3] = ((576 << 12) | (padding + tail_extra)).to_bytes(3, 'big')
    repaired[crc_offset:crc_offset + 2] = _tag_crc(repaired, crc_offset).to_bytes(2, 'big')
    return start, frame, repaired, packed_offset, crc_offset


def correct_ffmpeg_mp3_delay(path, *, expected_rate=None, expected_channels=None,
                             expected_frames=None, exact_long_tail=False, check=lambda: None):
    """Correct only the proven low-rate tag shape, before output publication.

The caller owns this new staging file. Keep byte-preserving no-op paths and
validate one retained writable descriptor before touching the two fields.
"""
    path = Path(path)
    check()
    before = regular_file(path)
    if before.st_nlink != 1:
        raise ValueError('An encoded MP3 cannot have hard-link aliases.')
    expected_identity = file_identity(before)
    with verified_reader(path, expected_identity=expected_identity) as stream:
        change_time = stream_change_time(stream)
        correction = _correction(stream, before.st_size, expected_rate=expected_rate,
            expected_channels=expected_channels, expected_frames=expected_frames,
            exact_long_tail=exact_long_tail)
        check()
    if correction is None:
        check()
        return False
    start, original, repaired, packed_offset, crc_offset = correction
    check()
    if file_identity(regular_file(path)) != expected_identity:
        raise RuntimeError('The encoded MP3 changed before its gapless correction.')
    flags = (os.O_RDWR | getattr(os, 'O_NONBLOCK', 0)
             | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    descriptor = os.open(path, flags)
    try:
        opened = os.fstat(descriptor)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or getattr(opened, 'st_file_attributes', 0) & 0x400
                or file_identity(opened) != expected_identity):
            raise RuntimeError('The encoded MP3 changed while opening its gapless correction.')
        with os.fdopen(descriptor, 'r+b', buffering=0) as stream:
            descriptor = None
            check()
            stream.seek(start)
            selected = regular_file(path)
            if (stream.read(len(original)) != original
                    or selected.st_nlink != 1
                    or os.fstat(stream.fileno()).st_nlink != 1
                    or file_identity(os.fstat(stream.fileno())) != expected_identity
                    or stream_change_time(stream) != change_time
                    or file_identity(selected) != expected_identity):
                raise RuntimeError('The encoded MP3 changed before its gapless correction.')
            # Preserve metadata, audio packets and file size; only update the tag.
            for offset, length in ((packed_offset, 3), (crc_offset, 2)):
                stream.seek(start + offset)
                if stream.write(repaired[offset:offset + length]) != length:
                    raise OSError('Incomplete MP3 gapless header write.')
            os.fsync(stream.fileno())
            stream.seek(start)
            after = os.fstat(stream.fileno())
            if (stream.read(len(repaired)) != repaired or after.st_size != before.st_size
                    or after.st_nlink != 1
                    or file_identity(regular_file(path)) != file_identity(after)):
                raise RuntimeError('The encoded MP3 changed during its gapless correction.')
            check()
    finally:
        if descriptor is not None:
            os.close(descriptor)
    check()
    return True

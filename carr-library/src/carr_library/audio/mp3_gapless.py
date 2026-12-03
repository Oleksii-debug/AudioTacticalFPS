"""Repair proven gapless tag defects in newly encoded local FFmpeg MP3s.

FFmpeg 9.1 can split libmp3lame's initial skip across low-rate packets and
retain only the first packet's skip count, writing delay 47 instead of 576.
Older muxers replace trailing padding with the last packet's discard count,
losing 1..46 samples when padding spans two packets. An exact caller-owned
PCM geometry permits correction of that capped tag, never arbitrary audio.
This helper changes only the first-frame delay/padding fields and tag CRC
in private encoder outputs, never imported audio or masters.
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


def _correction(stream, total, *, expected_rate, expected_channels, expected_frames):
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
    exact_geometry = (type(expected_rate) is int and expected_rate > 0
        and type(expected_channels) is int and expected_channels in (1, 2)
        and type(expected_frames) is int and expected_frames > 0)
    if version == 3 and not exact_geometry:
        return None  # MPEG-1 needs no initial-delay repair.
    if not header & 0x10000:
        raise ValueError(error)
    samples_per_frame = 1152 if version == 3 else 576
    rate = (44100, 48000, 32000)[frequency] // (1 if version == 3 else 2 if version == 2 else 4)
    channels = 1 if mode == 3 else 2
    bitrates = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
                if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
    frame_size = (144000 if version == 3 else 72000) * bitrates[bitrate] // rate + ((header >> 9) & 1)
    xing = 4 + ((17 if channels == 1 else 32) if version == 3 else (9 if channels == 1 else 17))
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
    split_delay = version != 3 and delay == 47
    capped_padding = (exact_geometry and delay == 576
                      and padding == samples_per_frame + 529)
    if not split_delay and not capped_padding:
        return None  # Preserve unrecognized or already-correct encoders.
    count = int.from_bytes(frame[xing + 8:xing + 12], 'big')
    declared_bytes = int.from_bytes(frame[xing + 12:xing + 16], 'big')
    corrected_frames = count * samples_per_frame - 576 - padding
    if (declared_bytes != total - start or declared_bytes <= frame_size or count == 0
            or corrected_frames <= 0
            or (expected_rate is not None and rate != expected_rate)
            or (expected_channels is not None and channels != expected_channels)
            or (expected_frames is not None and not 0 <= corrected_frames - expected_frames <= 46)
            or int.from_bytes(frame[crc_offset:crc_offset + 2], 'big') != _tag_crc(frame, crc_offset)):
        raise ValueError(error)
    if capped_padding:
        excess = corrected_frames - expected_frames
        if excess == 0:
            return None
        if version != 3 and expected_frames < 47:
            # Three-packet legacy streams overlap initial skip and tail
            # discard. Old decoders reset the pending 529-sample skip when
            # the second packet receives tail side data. Preserve the
            # established 0..46 extra-sample contract byte for byte here.
            return None
        # The validated 1..46 excess is precisely the discard count lost from
        # the penultimate packet. No PCM or encoded audio packet is changed.
        padding += excess
    repaired = bytearray(frame)
    repaired[packed_offset:packed_offset + 3] = ((576 << 12) | padding).to_bytes(3, 'big')
    repaired[crc_offset:crc_offset + 2] = _tag_crc(repaired, crc_offset).to_bytes(2, 'big')
    return start, frame, repaired, packed_offset, crc_offset


def correct_ffmpeg_mp3_delay(path, *, expected_rate=None, expected_channels=None,
                             expected_frames=None, check=lambda: None):
    """Correct only proven encoder tag shapes, before output publication.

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
            expected_channels=expected_channels, expected_frames=expected_frames)
        check()
    if correction is None:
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
            # Keep metadata, audio packets and file size intact.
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
    return True

"""Verify an observation's media hash and duration for ordinary RIFF PCM WAV.

Qualification only: not a decoder for compressed, RF64 or extensible WAV, and
not evidence of recognition accuracy, annotation origin or OS isolation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct

from observation_file import ordinary, open_observation

MAX_MEDIA = 32 * 1024**3
MAX_CHUNKS = 100_000


def _check(cancelled):
    if cancelled():
        raise InterruptedError('PCM qualification cancelled.')


def _identity(info):
    # ctime can have differing representations in lstat and fstat on Windows.
    # Compare ctime within each API only, and the remaining identity across APIs.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _read(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError('Truncated RIFF structure.')
    return data


def _pcm_structure(stream, size, cancelled):
    kind, length, form = struct.unpack('<4sI4s', _read(stream, 12))
    if kind != b'RIFF' or form != b'WAVE' or length + 8 != size:
        raise ValueError('Expected an exact ordinary RIFF/WAVE container.')
    fmt = data_size = None
    count = 0
    while stream.tell() < size:
        _check(cancelled)
        count += 1
        if count > MAX_CHUNKS:
            raise ValueError('Too many RIFF chunks.')
        tag, length = struct.unpack('<4sI', _read(stream, 8))
        start = stream.tell()
        end = start + length + (length & 1)
        if end > size:
            raise ValueError('RIFF chunk extends beyond file.')
        if tag == b'fmt ':
            if fmt is not None or data_size is not None or length not in (16, 18):
                raise ValueError('Expected one ordinary PCM format before data.')
            raw = _read(stream, length)
            code, channels, rate, byte_rate, align, bits = struct.unpack('<HHIIHH', raw[:16])
            if (code != 1 or not 1 <= channels <= 64 or not 1 <= rate <= 768000
                    or bits not in (8, 16, 24, 32) or align != channels * (bits // 8)
                    or byte_rate != rate * align or (length == 18 and raw[16:] != b'\0\0')):
                raise ValueError('Unsupported or inconsistent PCM format.')
            fmt = channels, rate, align, bits
        elif tag == b'data':
            if fmt is None or data_size is not None or not length or length % fmt[2]:
                raise ValueError('Expected one nonempty, frame-aligned PCM data chunk.')
            data_size = length
        stream.seek(end)
    if fmt is None or data_size is None:
        raise ValueError('Missing PCM format or audio data.')
    channels, rate, align, bits = fmt
    frames = data_size // align
    # Round exact sample duration to the nearest integer millisecond, half up.
    duration_ms = (frames * 2000 + rate) // (2 * rate)
    return dict(channels=channels, sample_rate_hz=rate, bits_per_sample=bits,
                frames=frames, duration_ms=duration_ms)


def verify_pcm_observation(media, expected_sha256, expected_duration_ms, *, cancelled=lambda: False):
    """Return measured sample duration, or reject a hash/structure/duration mismatch."""
    _check(cancelled)
    if (type(expected_sha256) is not str or not re.fullmatch('[0-9a-f]{64}', expected_sha256)
            or type(expected_duration_ms) is not int or not 1 <= expected_duration_ms <= 7 * 86400 * 1000):
        raise ValueError('Expected a SHA-256 and a positive integer duration up to seven days.')
    path = Path(media)
    info = path.lstat()
    if not ordinary(info) or info.st_size > MAX_MEDIA:
        raise ValueError('Expected a bounded ordinary media file.')
    digest = hashlib.sha256()
    with open_observation(path) as stream:
        opened = os.fstat(stream.fileno())
        if not ordinary(opened) or _identity(opened) != _identity(info):
            raise ValueError('Media changed before reading.')
        result = _pcm_structure(stream, info.st_size, cancelled)
        stream.seek(0)
        remaining = info.st_size
        while remaining:
            _check(cancelled)
            chunk = _read(stream, min(remaining, 1024**2))
            digest.update(chunk)
            remaining -= len(chunk)
        extra = stream.read(1)
        current, after = os.fstat(stream.fileno()), path.lstat()
        if (extra or _identity(current) != _identity(info)
                or not ordinary(current) or not ordinary(after)
                or _identity(after) != _identity(info)
                or current.st_ctime_ns != opened.st_ctime_ns
                or after.st_ctime_ns != info.st_ctime_ns):
            raise ValueError('Media changed during reading.')
    _check(cancelled)
    if digest.hexdigest() != expected_sha256:
        raise ValueError('Media SHA-256 mismatch.')
    if result['duration_ms'] != expected_duration_ms:
        raise ValueError('Observation duration differs from PCM sample duration.')
    return dict(schema='res07-pcm-observation-v1', media_sha256=expected_sha256,
                **result, verification='PCM_STRUCTURE_HASH_DURATION', acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('sha256')
    parser.add_argument('duration_ms', type=int)
    args = parser.parse_args()
    print(json.dumps(verify_pcm_observation(args.media, args.sha256, args.duration_ms), indent=2))


if __name__ == '__main__':
    main()

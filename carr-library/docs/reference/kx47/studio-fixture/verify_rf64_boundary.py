"""Source-only large PCM assembly: exact RIFF/RF64 transition, no voice inference."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time

from carr_library.audio.ffmpeg import concatenate, wav_info
from carr_library.audio.jobs import RenderCancelled

RATE = 48000
ALIGN = 4
RIFF_MAX = (0xffffffff - 36) // ALIGN


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def make_input(path, frames, first, last):
    # Independent canonical PCM16 RIFF input; sparse zero payload saves disk,
    # but production concatenate must really copy and publish every PCM byte.
    size = frames * ALIGN
    fmt = struct.pack('<HHIIHH', 1, 2, RATE, RATE * ALIGN, ALIGN, 16)
    header = (b'RIFF' + struct.pack('<I', size + 36) + b'WAVEfmt '
              + struct.pack('<I', 16) + fmt + b'data' + struct.pack('<I', size))
    with path.open('xb') as stream:
        stream.write(header)
        stream.write(first)
        stream.seek(44 + size - ALIGN)
        stream.write(last)
    return path


def payload_hash(paths):
    h = hashlib.sha256()
    for path in paths:
        info = wav_info(path)
        with path.open('rb') as stream:
            stream.seek(info.data_offset)
            remaining = info.data_size
            while remaining:
                chunk = stream.read(min(4 * 1024**2, remaining))
                require(bool(chunk), 'Unexpected EOF while hashing PCM')
                h.update(chunk)
                remaining -= len(chunk)
    return h.hexdigest()


def native_probe(ffprobe, path, frames):
    result = subprocess.run(
        [str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
         '-show_entries', 'stream=sample_rate,channels,time_base,duration_ts',
         '-of', 'json', str(path)], capture_output=True, text=True,
        check=True, timeout=60)
    streams = json.loads(result.stdout)['streams']
    require(len(streams) == 1, 'Expected one PCM stream')
    stream = streams[0]
    require((int(stream['sample_rate']), stream['channels'], stream['time_base'],
             int(stream['duration_ts'])) == (RATE, 2, '1/48000', frames),
            'Native duration or format mismatch: ' + str(stream))


def native_decode(ffmpeg, path, expected_hash):
    # Decode the actual assembled file, not a separately manufactured header.
    # Hash in FFmpeg to avoid storing another 4 GiB PCM copy.
    result = subprocess.run(
        [str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
         '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'hash', '-hash', 'sha256', '-'],
        capture_output=True, text=True, check=True, timeout=300)
    require(result.stdout.strip() == 'SHA256=' + expected_hash,
            'Native decoded PCM hash mismatch')


def validate(output, frames, kind, expected_hash, markers, ffprobe, ffmpeg):
    info = wav_info(output)
    offset = 44 if kind == 'RIFF' else 80
    size = frames * ALIGN
    require((info.rate, info.channels, info.frames, info.data_offset, info.data_size)
            == (RATE, 2, frames, offset, size), 'PCM geometry mismatch')
    require(output.stat().st_size == offset + size, 'Physical file size mismatch')
    with output.open('rb') as stream:
        header = stream.read(offset)
        require(header[:4] == kind.encode('ascii'), 'Wrong container selected')
        if kind == 'RF64':
            require(header[4:8] == b'\xff'*4 and header[76:80] == b'\xff'*4,
                    'RF64 sentinels missing')
            require(struct.unpack('<QQQI', header[20:48]) ==
                    (size + 72, size, frames, 0), 'RF64 ds64 mismatch')
        else:
            require(struct.unpack('<I', header[4:8])[0] == size + 36
                    and struct.unpack('<I', header[40:44])[0] == size,
                    'RIFF size mismatch')
        for frame, expected in markers:
            stream.seek(offset + frame * ALIGN)
            require(stream.read(ALIGN) == expected, 'PCM marker mismatch')
    require(payload_hash([output]) == expected_hash, 'Complete PCM payload changed')
    native_probe(ffprobe, output, frames)
    native_decode(ffmpeg, output, expected_hash)
    return {'container': kind, 'frames': frames, 'bytes': output.stat().st_size,
            'pcm_sha256': expected_hash, 'ffprobe_geometry': 'PASS',
            'full_native_decode': 'PASS'}


def main():
    if len(sys.argv) not in (4, 5):
        raise SystemExit('usage: verify_rf64_boundary.py ROOT FFPROBE SOURCE_SHA [FFMPEG]')
    root, ffprobe = (Path(value).resolve() for value in sys.argv[1:3])
    ffmpeg = Path(sys.argv[4]).resolve() if len(sys.argv) == 5 else ffprobe.with_name('ffmpeg')
    root.mkdir(exist_ok=False)
    require(shutil.disk_usage(root).free >= 16 * 1024**3,
            'Need 16 GiB free for real large PCM assembly')
    start = time.monotonic()
    left_frames = RIFF_MAX // 2
    right_frames = RIFF_MAX - left_frames
    a, b, c, d, e = (struct.pack('<hh', i, -i) for i in range(1, 6))
    left = make_input(root / 'left.wav', left_frames, a, b)
    right = make_input(root / 'right.wav', right_frames, c, d)
    tail = make_input(root / 'tail.wav', 1, e, e)
    identities = [p.stat().st_size for p in (left, right, tail)]
    markers = [(0, a), (left_frames - 1, b), (left_frames, c), (RIFF_MAX - 1, d)]
    expected_riff = payload_hash([left, right])
    expected_rf64 = payload_hash([left, right, tail])
    interrupted = root / 'interrupted.wav'
    checks = 0

    def stop():
        nonlocal checks
        checks += 1
        return checks >= 16

    try:
        concatenate([left, right, tail], interrupted, cancelled=stop)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Expected cancellation during large assembly')
    require(not interrupted.exists() and not list(root.glob('.assemble-*')),
            'Cancelled assembly leaked a published or staged file')
    riff = root / 'last-riff.wav'
    concatenate([left, right], riff)
    riff_result = validate(riff, RIFF_MAX, 'RIFF', expected_riff, markers, ffprobe, ffmpeg)
    riff.unlink()
    rf64 = root / 'first-rf64.wav'
    concatenate([left, right, tail], rf64)
    rf64_result = validate(rf64, RIFF_MAX + 1, 'RF64', expected_rf64,
                           markers + [(RIFF_MAX, e)], ffprobe, ffmpeg)
    try:
        concatenate([tail], rf64)
    except FileExistsError:
        pass
    else:
        raise AssertionError('Existing publication was overwritten')
    require(payload_hash([rf64]) == expected_rf64, 'Existing publication changed')
    # Structural negative case: actual sparse file with intact ds64 header
    # but one missing physical PCM frame.
    truncated = root / 'truncated.wav'
    with rf64.open('rb') as original, truncated.open('xb') as dest:
        dest.write(original.read(80))
        dest.truncate(rf64.stat().st_size - ALIGN)
    try:
        wav_info(truncated)
    except ValueError:
        pass
    else:
        raise AssertionError('Truncated RF64 accepted')
    require([p.stat().st_size for p in (left, right, tail)] == identities
            and payload_hash([left, right, tail]) == expected_rf64,
            'Source PCM changed')
    receipt = {'source_sha': sys.argv[3], 'status': 'PASS',
               'scope': 'actual concatenate, generated PCM only',
               'riff': riff_result, 'rf64': rf64_result,
               'cancelled_checks': checks, 'cancel_cleanup': 'PASS',
               'no_replace': 'PASS', 'truncated_rf64': 'REJECTED',
               'source_unchanged': 'PASS', 'seconds': time.monotonic() - start,
               'full_native_decode': 'PASS', 'full_production': 'NOT_RUN',
               'real_voice': 'NOT_RUN', 'NVDA': 'NOT_RUN'}
    (root / 'rf64-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n',
                                           encoding='utf-8')
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()

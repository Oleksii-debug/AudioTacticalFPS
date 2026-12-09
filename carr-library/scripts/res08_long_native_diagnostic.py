#!/usr/bin/env python3
"""Independent 10-minute local codec diagnostic, not a product acceptance gate.

Uses the reviewed converter's encoder settings for five selected profiles, but
not its owned process, queue, publication, or MP3 delay-correction boundaries.
No external assets, final application build, or audio device required.
"""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import wave


RATE = 16000
SECONDS = 600
TAIL = 137
FRAMES = RATE * SECONDS + TAIL
PROFILES = (
    ('wav', 'pcm_s16le', 'wav', RATE),
    ('flac', 'flac', 'flac', RATE),
    ('mp3', 'libmp3lame', 'mp3', RATE),
    ('opus', 'libopus', 'opus', 48000),
    ('m4a', 'aac', 'ipod', RATE),
)


def digest(path):
    with path.open('rb') as stream:
        h = sha256()
        for block in iter(lambda: stream.read(1024**2), b''):
            h.update(block)
        return h.hexdigest()


def pcm_digest(path):
    with wave.open(str(path), 'rb') as stream:
        h = sha256()
        for block in iter(lambda: stream.readframes(65536), b''):
            h.update(block)
        return h.hexdigest()


def run(args):
    return subprocess.run([str(x) for x in args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=180).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', default=shutil.which('ffmpeg'))
    args = parser.parse_args()
    if not args.ffmpeg:
        parser.error('Select a local FFmpeg binary.')
    binary = Path(args.ffmpeg).resolve(strict=True)
    probe = binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe')
    common = [binary, '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
              '-max_alloc', str(64 * 1024**2), '-threads', '2']
    report = {'runtime': run([binary, '-version']).decode('utf-8').splitlines()[0],
              'ffmpeg_sha256': digest(binary), 'ffprobe_sha256': digest(probe),
              'source_rate': RATE, 'source_frames': FRAMES, 'results': []}
    with tempfile.TemporaryDirectory(prefix='res08-long-') as tmp:
        root = Path(tmp)
        source = root / 'Довга Україна Ω.wav'
        with wave.open(str(source), 'wb') as stream:
            stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            for i in range(SECONDS):
                stream.writeframesraw(struct.pack('<h', 1000 if i % 2 == 0 else -1000) * RATE)
            stream.writeframesraw(struct.pack('<h', 12000) * TAIL)
        original = digest(source)
        pcm_original = pcm_digest(source)
        for fmt, codec, muxer, rate in PROFILES:
            start = time.monotonic()
            output = root / ('Результат Ω.' + fmt)
            decoded = root / 'decoded.wav'
            options = ['-c:a', codec, '-ar', str(rate), '-ac', '1']
            if fmt == 'flac':
                options += ['-sample_fmt', 's16', '-bits_per_raw_sample', '16', '-frame_size:a', '4096']
            if fmt not in ('wav', 'flac'):
                options += ['-b:a', '96k']
            if fmt == 'wav':
                options += ['-rf64', 'auto']
            if fmt == 'm4a':
                options += ['-movie_timescale', str(rate)]
            run([*common, '-protocol_whitelist', 'file', '-f', 'wav', '-i', source,
                 '-map', '0:0', '-vn', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
                 '-threads', '2', *options, '-f', muxer, output])
            inventory = json.loads(run([probe, '-v', 'error', '-protocol_whitelist', 'file',
                '-show_entries', 'stream=codec_type,codec_name,channels,sample_rate,duration_ts,time_base',
                '-of', 'json', output]))['streams']
            assert len(inventory) == 1 and inventory[0]['codec_type'] == 'audio'
            stream = inventory[0]
            assert int(stream['sample_rate']) == rate and stream['channels'] == 1
            run([*common, '-protocol_whitelist', 'file', '-i', output, '-map', '0:a:0',
                 '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le', '-f', 'wav', '-rf64', 'auto', decoded])
            with wave.open(str(decoded), 'rb') as pcm:
                count = pcm.getnframes()
                assert pcm.getframerate() == rate and pcm.getnchannels() == 1
                pcm.setpos(max(0, count - rate))
                tail = pcm.readframes(rate)
            peak = max(x[0] for x in struct.iter_unpack('<h', tail))
            expected = FRAMES * rate // RATE
            presentation = (Fraction(stream['duration_ts']) * Fraction(stream['time_base']) * rate
                            if 'duration_ts' in stream else None)
            exact_pcm = pcm_digest(decoded) == pcm_original if fmt in ('wav', 'flac') else None
            assert peak > 6000, (fmt, peak)
            if fmt in ('wav', 'flac'):
                assert count == expected and exact_pcm
            elif fmt == 'opus':
                assert count == expected
            elif fmt == 'mp3':
                # Raw native MP3 without the production correction is diagnostic.
                assert abs(count - expected) <= 2304
            elif fmt == 'm4a':
                assert presentation == expected and 0 <= count - expected <= 1023
            assert digest(source) == original
            report['results'].append({'format': fmt, 'decoded_frames': count,
                'expected_frames': expected, 'delta_frames': count - expected,
                'presentation_frames': str(presentation) if presentation is not None else None,
                'rate': rate, 'channels': 1, 'tail_peak': peak, 'lossless_pcm_identical': exact_pcm,
                'source_unchanged': True, 'output_bytes': output.stat().st_size,
                'elapsed_seconds': round(time.monotonic() - start, 3)})
            decoded.unlink()
            output.unlink()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

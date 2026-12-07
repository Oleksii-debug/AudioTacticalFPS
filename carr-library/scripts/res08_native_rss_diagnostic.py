#!/usr/bin/env python3
"""Linux-only isolated codec RSS diagnostic; not product memory qualification."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

RATE = 16000
PROFILES = [('wav', 'pcm_s16le', 'wav', RATE), ('flac', 'flac', 'flac', RATE),
            ('mp3', 'libmp3lame', 'mp3', RATE), ('opus', 'libopus', 'opus', 48000),
            ('m4a', 'aac', 'ipod', RATE)]


def digest(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024**2), b''):
            h.update(block)
        return h.hexdigest()


def measure(command, receipt):
    # GNU time measures maximum resident set of the child, in KiB on Linux.
    # Separate process per operation; no cumulative high-water mark.
    result = subprocess.run(['/usr/bin/time', '-f', '%M', '-o', str(receipt),
                             *map(str, command)], capture_output=True, timeout=180, check=True)
    peak = int(receipt.read_text().strip())
    assert peak > 0
    return peak, result.stdout


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ffmpeg', default=shutil.which('ffmpeg'))
    args = p.parse_args()
    binary = Path(args.ffmpeg).resolve(strict=True)
    probe = binary.with_name('ffprobe')
    report = {'scope': 'isolated Linux codec child RSS; not product process-tree RSS',
              'runtime': subprocess.check_output([binary, '-version']).decode().splitlines()[0],
              'ffmpeg_sha256': digest(binary), 'ffprobe_sha256': digest(probe), 'results': []}
    common = [binary, '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
              '-max_alloc', str(64 * 1024**2), '-threads', '2']
    with tempfile.TemporaryDirectory(prefix='res08-rss-') as tmp:
        root = Path(tmp)
        receipt = root / 'rss.txt'
        for seconds in (60, 600):
            source = root / 'Матеріал Ω.wav'
            with wave.open(str(source), 'wb') as f:
                f.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                for i in range(seconds):
                    f.writeframesraw((b'\xe8\x03' if i % 2 == 0 else b'\x18\xfc') * RATE)
                f.writeframesraw(b'\xe0\x2e' * 137)
            original = digest(source)
            for fmt, codec, muxer, rate in PROFILES:
                output = root / ('Результат Ω.' + fmt)
                opts = ['-c:a', codec, '-ar', str(rate), '-ac', '1']
                if fmt not in ('wav', 'flac'):
                    opts += ['-b:a', '96k']
                if fmt == 'flac':
                    opts += ['-sample_fmt', 's16', '-bits_per_raw_sample', '16', '-frame_size:a', '4096']
                if fmt == 'wav':
                    opts += ['-rf64', 'auto']
                if fmt == 'm4a':
                    opts += ['-movie_timescale', str(rate)]
                encode, _ = measure([*common, '-protocol_whitelist', 'file', '-i', source,
                    '-map', '0:a:0', '-vn', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
                    '-threads', '2', *opts, '-f', muxer, output], receipt)
                inspect, raw = measure([probe, '-v', 'error', '-protocol_whitelist', 'file',
                    '-show_entries', 'stream=codec_type,sample_rate,channels', '-of', 'json', output], receipt)
                assert json.loads(raw)['streams'] == [{'codec_type': 'audio', 'sample_rate': str(rate), 'channels': 1}]
                decode, _ = measure([*common, '-protocol_whitelist', 'file', '-i', output,
                    '-map', '0:a:0', '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le', '-f', 'null', '-'], receipt)
                assert digest(source) == original
                report['results'].append(dict(seconds=seconds, format=fmt, source_bytes=source.stat().st_size,
                    output_bytes=output.stat().st_size, encode_peak_rss_kib=encode,
                    probe_peak_rss_kib=inspect, decode_peak_rss_kib=decode, source_unchanged=True))
                output.unlink()
            source.unlink()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Opt-in MP3 gapless qualification of the existing Studio transcode adapter.

Run from the product's source environment, with explicit FFmpeg/ffprobe paths.
Reports actual decoded PCM lengths, not container duration estimates. A failed
runtime is not a release pass. WAV rates requiring MP3 resampling are excluded.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import inspect
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave
from array import array

from carr_library.audio.ffmpeg import transcode

RATES = (8000, 16000, 22050, 24000, 44100, 48000)


def sha256(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_source_lock(path, ffmpeg, ffprobe):
    """Check both pinned binaries before executing either one."""
    with path.open(encoding='utf-8') as stream:
        lock = json.load(stream)
    for key, binary in (('bin/ffmpeg.exe', ffmpeg), ('bin/ffprobe.exe', ffprobe)):
        expected = lock['original_files'][key]
        if Path(binary).stat().st_size != expected['size_bytes'] or sha256(binary) != expected['sha256']:
            raise ValueError(f'Runtime does not match the source lock: {key}')
    return sha256(path)


def command(args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=60)


def cases():
    for rate, channels in itertools.product(RATES, (1, 2)):
        frame = 1152 if rate >= 32000 else 576
        offsets = (0, 1, 2, 17, 18, 19, 46, 47, 48, 49, 63, 64, 65,
                   frame // 2, frame - 49, frame - 48, frame - 47, frame - 1)
        for offset, chapters in itertools.product(offsets, (False, True)):
            yield rate, channels, 4 * frame + offset, chapters


def qualify(case, ffmpeg, ffprobe):
    rate, channels, frames, chapters = case
    result = dict(rate=rate, channels=channels, frames=frames, chapters=chapters)
    try:
        with tempfile.TemporaryDirectory(prefix='resonance-mp3-probe-') as name:
            root = Path(name)
            source, encoded, decoded = (root / p for p in ('source.wav', 'output.mp3', 'decoded.wav'))
            signal = array('h', ((i * 193 + c * 997) % 12001 - 6000
                                 for i in range(frames) for c in range(channels)))
            if sys.byteorder != 'little':
                signal.byteswap()
            with wave.open(str(source), 'wb') as stream:
                stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
                stream.writeframes(signal.tobytes())
            before = sha256(source)
            metadata = None
            bounds = (0, frames // 2, frames)
            titles = ('Перша глава', 'Second chapter')
            if chapters:
                metadata = root / 'chapters.ffmeta'
                content = [';FFMETADATA1']
                for i, title in enumerate(titles):
                    content += ['[CHAPTER]', f'TIMEBASE=1/{rate}', f'START={bounds[i]}',
                                f'END={bounds[i+1]}', f'title={title}']
                metadata.write_text('\n'.join(content) + '\n', encoding='utf-8')
            transcode(source, encoded, ffmpeg=ffmpeg, format='mp3', metadata=metadata)
            command([ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file',
                     '-f', 'mp3', '-i', str(encoded), '-map', '0:a:0', '-c:a', 'pcm_s16le',
                     '-f', 'wav', '-n', str(decoded)])
            with wave.open(str(decoded), 'rb') as stream:
                result.update(decoded_rate=stream.getframerate(), decoded_channels=stream.getnchannels(),
                              decoded_frames=stream.getnframes())
            result['delta_frames'] = result['decoded_frames'] - frames
            result['source_unchanged'] = sha256(source) == before
            result['pcm_exact'] = (result['decoded_rate'], result['decoded_channels'],
                                   result['decoded_frames']) == (rate, channels, frames)
            result['chapters_ok'] = True
            if chapters:
                data = json.loads(command([ffprobe, '-v', 'error', '-protocol_whitelist', 'file',
                                           '-show_chapters', '-of', 'json', str(encoded)]))['chapters']
                result['chapter_count'] = len(data)
                result['chapter_titles_ok'] = tuple(c.get('tags', {}).get('title') for c in data) == titles
                error = max((abs(float(c[k + '_time']) - bounds[i + end] / rate)
                             for i, c in enumerate(data[:2]) for k, end in (('start', 0), ('end', 1))),
                            default=None)
                result['chapter_max_error_ms'] = None if error is None else error * 1000
                result['chapters_ok'] = (len(data) == 2 and result['chapter_titles_ok'] and
                                         error is not None and error <= 0.000501)
            result['pass'] = result['pcm_exact'] and result['source_unchanged'] and result['chapters_ok']
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError, wave.Error) as exc:
        result.update(error=type(exc).__name__, detail=str(exc)[-1000:], **{'pass': False})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', required=True, type=Path)
    parser.add_argument('--ffprobe', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--source-lock', type=Path, help='Require exact pinned Windows binary hashes and sizes')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    ffmpeg, ffprobe = (str(p.resolve(strict=True)) for p in (args.ffmpeg, args.ffprobe))
    if args.report.exists():
        parser.error('Report already exists; choose a fresh path.')
    lock_hash = None
    if args.source_lock is not None:
        try:
            lock_hash = verify_source_lock(args.source_lock, ffmpeg, ffprobe)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(str(exc))
    report = dict(source_lock_sha256=lock_hash, ffmpeg=command([ffmpeg, '-version']).decode(errors='replace').splitlines()[0],
                  ffprobe=command([ffprobe, '-version']).decode(errors='replace').splitlines()[0],
                  ffmpeg_sha256=sha256(ffmpeg), ffprobe_sha256=sha256(ffprobe),
                  adapter_sha256=sha256(inspect.getfile(transcode)),
                  python=sys.version, excluded_rates=[96000])
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda case: qualify(case, ffmpeg, ffprobe), cases()))
    passed = sum(r['pass'] for r in results)
    report.update(total=len(results), passed=passed, failed=len(results)-passed, results=results)
    with args.report.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
        stream.write('\n')
    print(f'MP3 qualification: {passed}/{len(results)} PASS; report: {args.report}')
    return int(passed != len(results))


if __name__ == '__main__':
    raise SystemExit(main())

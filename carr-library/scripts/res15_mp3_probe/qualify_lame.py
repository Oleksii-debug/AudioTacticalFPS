#!/usr/bin/env python3
"""Compare native LAME tag and FFmpeg muxer without editing PCM or MP3 metadata."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

RATES = (8000, 16000, 22050, 24000, 44100, 48000)
OFFSETS = (0, 1, 2, 3, 7, 15, 31, 46, 47, 48, 63, 64, 127, 255, 511, 575, 576, 577)
MODES = ('ffmpeg_direct', 'lame_direct', 'lame_remux_chapter')


def run(*args):
    return subprocess.run(list(map(str, args)), capture_output=True, check=True, timeout=30).stdout


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def case(item):
    rate, channels, frames = item
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        src = d / 'джерело.wav'
        direct, lame, remux = (d / (name + '.mp3') for name in MODES)
        with wave.open(str(src), 'wb') as w:
            w.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
            w.writeframes((b'\x11\x01\x22\xff'*((frames*channels+1)//2))[:frames*channels*2])
        original = sha(src)
        meta = d / 'chapters.txt'
        meta.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART=0\nEND={frames}\ntitle=Synthetic chapter\n')
        bitrate = 64 if rate <= 24000 else 128
        run('ffmpeg', '-v', 'error', '-nostdin', '-i', src, '-map', '0:a:0', '-c:a', 'libmp3lame', '-b:a', f'{bitrate}k', direct)
        run('lame', '--silent', '-T', '-m', 'm' if channels == 1 else 's', '--resample', str(rate/1000), '-b', bitrate, src, lame)
        run('ffmpeg', '-v', 'error', '-nostdin', '-i', lame, '-f', 'ffmetadata', '-i', meta,
            '-map', '0:a:0', '-map_chapters', '1', '-id3v2_version', '3', '-c:a', 'copy', remux)
        results = []
        for mode, output in zip(MODES, (direct, lame, remux)):
            decoded = d / (mode + '.wav')
            run('ffmpeg', '-v', 'error', '-nostdin', '-i', output, '-map', '0:a:0', '-c:a', 'pcm_s16le', decoded)
            with wave.open(str(decoded), 'rb') as w:
                observed = w.getnframes(); actual_rate = w.getframerate(); actual_channels = w.getnchannels()
            probe = json.loads(run('ffprobe', '-v', 'error', '-show_chapters', '-of', 'json', output))
            assert actual_rate == rate and actual_channels == channels
            expected_chapters = int(mode == 'lame_remux_chapter')
            chapters = len(probe.get('chapters', []))
            assert chapters == expected_chapters
            results.append(dict(mode=mode, rate=rate, channels=channels, frames=frames, bitrate=bitrate,
                                decoded_frames=observed, delta=observed-frames, chapters=chapters,
                                source_unchanged=sha(src) == original))
        assert all(r['source_unchanged'] for r in results)
        return results


def main():
    p = argparse.ArgumentParser(); p.add_argument('--output', type=Path, required=True); p.add_argument('--workers', type=int, default=4); a=p.parse_args()
    items = [(r,c,2304+o) for r in RATES for c in (1,2) for o in OFFSETS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        rows = [r for result in pool.map(case, items) for r in result]
    summary = {mode: {str(rate): dict(exact=sum(r['delta']==0 for r in rows if r['mode']==mode and r['rate']==rate),
                                     mismatch=sum(r['delta']!=0 for r in rows if r['mode']==mode and r['rate']==rate),
                                     deltas=sorted(set(r['delta'] for r in rows if r['mode']==mode and r['rate']==rate))) for rate in RATES} for mode in MODES}
    result = dict(versions={binary: run(binary, '--version' if binary=='lame' else '-version').decode().splitlines()[0] for binary in ('ffmpeg','ffprobe','lame')},
                  sha256={binary:sha(shutil.which(binary)) for binary in ('ffmpeg','ffprobe','lame')}, cases=len(rows), source_unchanged=sum(r['source_unchanged'] for r in rows), summary=summary, rows=rows)
    a.output.write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='rows'}, indent=2)); return 1 if any(r['delta']!=0 for r in rows) else 0


if __name__ == '__main__': raise SystemExit(main())

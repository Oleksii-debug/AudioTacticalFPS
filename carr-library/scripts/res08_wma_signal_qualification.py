"""Synthetic WMAv2 boundary qualification, not a production encoder change.
JSON to stdout. Disposable synthetic files only; correlation is not listening.
"""
import argparse
from array import array
from hashlib import sha256
from itertools import product
import json
from math import sqrt
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import wave

RATE = 48000
BLOCK = 2048
WINDOW = 512
MODES = {'baseline': None,
         'leading': 'aresample=48000,adelay=2048S:all=1',
         'both': 'aresample=48000,adelay=2048S:all=1,apad=pad_len=2048'}


def run(binary, *args):
    return subprocess.run([str(binary), '-hide_banner', '-nostdin', '-v', 'error',
                           '-y', '-xerror', *map(str, args)], check=True,
                          capture_output=True, timeout=30)


def write_signal(path, rate, channels, frames):
    rng = random.Random(814)
    state = [0.0] * channels
    data = array('h')
    for _ in range(frames):
        for c in range(channels):
            state[c] = .7 * state[c] + .3 * rng.uniform(-20000, 20000)
            data.append(round(state[c]))
    if sys.byteorder != 'little':
        data.byteswap()
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        out.writeframes(data.tobytes())


def read_signal(path, channels):
    with wave.open(str(path), 'rb') as src:
        if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (RATE, channels, 2):
            raise ValueError('Unexpected decoded sample format')
        data = array('h', src.readframes(src.getnframes()))
    if sys.byteorder != 'little':
        data.byteswap()
    return [data[c::channels] for c in range(channels)]


def score(a, b):
    if not a or len(a) != len(b):
        return None
    norm = sqrt(sum(x*x for x in a) * sum(y*y for y in b))
    return round(sum(x*y for x, y in zip(a, b)) / norm, 6) if norm else None


def measure(source, decoded):
    n, m = len(source[0]), len(decoded[0])
    starts = sorted(set(range(0, max(1, n-WINDOW+1), WINDOW)) | {max(0, n-WINDOW)})
    windows = [score(a[i:min(n, i+WINDOW)], b[i:min(n, i+WINDOW)])
               for a, b in zip(source, decoded) for i in starts]
    shift = min(WINDOW, n-BLOCK, m)
    shifted = [score(a[BLOCK:BLOCK+shift], b[:shift]) for a, b in zip(source, decoded)] if shift > 0 else []
    return dict(reference_frames=n, decoded_frames=m, delta=m-n,
                exact_frames=m == n, first_scores=[score(a[:min(n,WINDOW)], b[:min(n,WINDOW)]) for a,b in zip(source,decoded)],
                last_scores=[score(a[max(0,n-WINDOW):n], b[max(0,n-WINDOW):n]) for a,b in zip(source,decoded)],
                min_window_score=min(windows) if all(x is not None for x in windows) else None,
                shifted_source_2048_scores=shifted,
                all_windows_retained=m >= n and all(x is not None and x >= .75 for x in windows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', type=Path, required=True)
    binary = parser.parse_args().ffmpeg.resolve(strict=True)
    version = subprocess.run([str(binary), '-version'], capture_output=True, check=True, timeout=15).stdout.decode('utf-8', 'replace').splitlines()[0]
    with binary.open('rb') as stream:
        checksum = sha256()
        for chunk in iter(lambda: stream.read(1024**2), b''):
            checksum.update(chunk)
    rows = []
    with tempfile.TemporaryDirectory(prefix='res08-wma-') as name:
        root = Path(name)
        source, reference, encoded, decoded = [root / n for n in ('вхід.wav','еталон.wav','вихід.wma','перевірка.wav')]
        for rate, channels, desired in list(product((48000,), (1,2), (257,1024,2048,2049,4096,16384,44117))) + list(product((8000,44100), (1,2), (2048,16385))):
            frames = max(1, round(desired * rate / RATE))
            write_signal(source, rate, channels, frames)
            run(binary, '-i', source, '-af', 'aresample=48000', '-c:a', 'pcm_s16le', reference)
            expected = read_signal(reference, channels)
            for bitrate, (mode, graph) in product((128,192) if rate == RATE else (192,), MODES.items()):
                options = ['-af', graph] if graph else []
                row = dict(input_rate=rate, input_frames=frames, channels=channels, bitrate=bitrate, mode=mode)
                try:
                    run(binary, '-i', source, *options, '-c:a','wmav2','-b:a',str(bitrate)+'k', '-ac',channels,'-ar',RATE,'-f','asf',encoded)
                    run(binary, '-i', encoded, '-c:a','pcm_s16le','-f','wav', decoded)
                    row.update(measure(expected, read_signal(decoded, channels)))
                except subprocess.CalledProcessError as error:
                    row['error'] = error.stderr.decode('utf-8','replace')[-1000:]
                rows.append(row)
    print(json.dumps(dict(version=version, binary_sha256=checksum.hexdigest(), threshold=.75, rows=rows), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

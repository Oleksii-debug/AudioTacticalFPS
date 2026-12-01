"""Generate synthetic English ASR inputs, not a human reference corpus.

Uses local eSpeak and FFmpeg. Placement windows are clip boundaries, NOT
manually verified speech/word boundaries. No ASR or diarization is executed.
"""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import tempfile
import wave

RATE = 16000


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def read_pcm(path):
    with wave.open(str(path)) as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) == (1, 2, RATE)
        data = array.array('h')
        data.frombytes(stream.readframes(stream.getnframes()))
    import sys
    if sys.byteorder != 'little':
        data.byteswap()
    return list(data)


def write_pcm(path, values):
    data = array.array('h', values)
    import sys
    if sys.byteorder != 'little':
        data.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        stream.writeframes(data.tobytes())


def rms(samples):
    return math.sqrt(sum(v*v for v in samples) / len(samples))


def stats(path):
    values = read_pcm(path)
    return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), frames=len(values),
                duration_ms=len(values)*1000/RATE, sample_rate=RATE, channels=1,
                rms_dbfs=20*math.log10(rms(values)/32768),
                peak_dbfs=20*math.log10(max(map(abs, values))/32768),
                clipped_samples=sum(v in (-32768, 32767) for v in values))


def synth(work, label, voice, words):
    raw, pcm = work / (label+'.wav'), work / (label+'-16k.wav')
    run('espeak', '-v', voice, '-s', '145', '-w', str(raw), words)
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(raw), '-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', str(pcm))
    values = read_pcm(pcm)
    assert values and max(map(abs, values)) > 0
    # Normalize each voice to a controlled peak, then use exact sample placement.
    gain = 10000 / max(map(abs, values))
    return [round(v*gain) for v in values]


def scene(clips):
    length = max(start+len(values) for _, start, values in clips) + RATE//2
    output = [0]*length
    windows = []
    for label, start, values in clips:
        for i, value in enumerate(values):
            output[start+i] += value
        windows.append(dict(speaker=label, start_frame=start, end_frame=start+len(values)))
    assert max(map(abs, output)) < 32767
    return output, windows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='A new directory for synthetic media')
    out = parser.parse_args().destination
    out.mkdir(parents=False, exist_ok=False)
    words_a = 'The library opens at nine. Please bring three books.'
    words_b = 'I will arrive at ten. The second shelf is on the left.'
    with tempfile.TemporaryDirectory() as temp:
        a = synth(Path(temp), 'a', 'en-us+m3', words_a)
        b = synth(Path(temp), 'b', 'en-gb+f3', words_b)
    clean, windows = scene([('A', RATE//2, a), ('B', RATE+len(a), b)])
    overlap, overlap_windows = scene([('A', RATE//2, a), ('B', RATE//2+len(a)//2, b)])
    quiet = [round(x*0.1) for x in clean]
    rng = random.Random(77)
    raw_noise = [rng.gauss(0, 1) for _ in clean]
    gain = rms(clean) / (10**(10/20) * rms(raw_noise))
    noise = [round(v*gain) for v in raw_noise]
    noisy = [a+b for a,b in zip(clean, noise)]
    assert max(map(abs, noisy)) < 32767
    variants = dict(clean=clean, quiet=quiet, noise_10db=noisy, overlap=overlap)
    results = {}
    for name, values in variants.items():
        path = out / (name+'.wav')
        write_pcm(path, values)
        results[path.name] = stats(path)
    video = out / 'video.mkv'
    run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=160x120:r=10',
        '-i', str(out/'clean.wav'), '-map', '0:v', '-map', '1:a', '-c:v', 'ffv1', '-c:a', 'flac', '-shortest', str(video))
    with tempfile.TemporaryDirectory() as temp:
        decoded = Path(temp)/'decoded.wav'
        run('ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(video), '-map', '0:a:0', '-c:a', 'pcm_s16le', str(decoded))
        assert read_pcm(decoded) == clean
    results[video.name] = dict(sha256=hashlib.sha256(video.read_bytes()).hexdigest(), decoded_pcm_exact=True)
    report = dict(schema='res07-synthetic-media-fixture/1', synthetic=True, language='en',
        voices={'A': 'espeak en-us+m3', 'B': 'espeak en-gb+f3'}, reference_words={'A': words_a, 'B': words_b},
        clip_windows={'clean_quiet_noise': windows, 'overlap': overlap_windows},
        clip_windows_are_not_acoustic_annotations=True, measured_snr_db=20*math.log10(rms(clean)/rms(noise)),
        files=results, asr='NOT_RUN', diarization='NOT_RUN')
    (out/'manifest.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

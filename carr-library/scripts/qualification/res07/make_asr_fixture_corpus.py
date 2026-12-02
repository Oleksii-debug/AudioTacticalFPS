"""Generate synthetic ASR acceptance inputs, not recognition or diarization evidence.

Uses explicitly selected installed eSpeak voices and local FFmpeg; no downloads.
Optional Ukrainian voice must be available; never substitute another language.
Placement intervals bound entire synthesized utterances, not exact speech activity.
"""
import argparse
from array import array
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import wave

RATE = 16000
TEXT = {
    "en_a": "The first train arrives at seven. Please open the window.",
    "en_b": "I have three books and a small blue bag. Today is Monday.",
    "uk_a": "Перший потяг прибуває о сьомій. Будь ласка, відчиніть вікно.",
}


def command(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=60).stdout


def decode(path, ffmpeg):
    raw = command(ffmpeg, "-nostdin", "-v", "error", "-i", str(path),
                  "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-")
    values = array("h")
    values.frombytes(raw)
    if sys.byteorder != "little":
        values.byteswap()
    if not values or len(values) > RATE * 60 or not max(map(abs, values)):
        raise ValueError("Invalid synthesized utterance")
    peak = max(map(abs, values))
    return [v / peak * 0.4 for v in values]


def synthesize(engine, ffmpeg, voice, text, directory, name):
    target = directory / (name + ".wav")
    command(engine, "-v", voice, "-s", "145", "-w", str(target), text)
    return decode(target, ffmpeg)


def mix(utterances, *, gain=1.0, snr=None):
    length = max((start + len(samples) for start, samples, *_ in utterances),
                 default=RATE * 3) + RATE // 2
    result = [0.0] * length
    for start, samples, *_ in utterances:
        for i, v in enumerate(samples, start):
            result[i] += v * gain
    if snr is not None:
        rng = random.Random(7281)
        noise = [rng.uniform(-1, 1) for _ in result]
        signal_energy = sum(v*v for v in result)
        noise_energy = sum(v*v for v in noise)
        scale = math.sqrt(signal_energy / noise_energy / 10**(snr/10))
        result = [v + n * scale for v, n in zip(result, noise)]
    peak = max(map(abs, result))
    if peak > 0.98:
        result = [v * 0.98 / peak for v in result]
    return result


def write_wav(path, samples):
    data = array("h", (round(v * 32767) for v in samples))
    if sys.byteorder != "little":
        data.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        out.writeframes(data.tobytes())


def record(path, samples, utterances, *, gain=1.0, snr=None):
    return dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                sample_rate=RATE, source_sample_count=len(samples),
                signal_gain=gain, target_snr_db=snr,
                utterances=[dict(start_sample=start, end_sample=start+len(audio),
                                 speaker=speaker, language=language, text=text)
                            for start, audio, speaker, language, text in utterances])


def generate(destination, engine, ffmpeg, en_a, en_b, uk_voice=None):
    # Refuse reuse of an existing directory: never overwrite evidence or inputs.
    destination.mkdir(parents=True, exist_ok=False)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        a = synthesize(engine, ffmpeg, en_a, TEXT["en_a"], directory, "a")
        b = synthesize(engine, ffmpeg, en_b, TEXT["en_b"], directory, "b")
        ua = (synthesize(engine, ffmpeg, uk_voice, TEXT["uk_a"], directory, "uk")
              if uk_voice else None)
    first = (RATE//2, a, "A", "en", TEXT["en_a"])
    second = (RATE+len(a), b, "B", "en", TEXT["en_b"])
    overlap = (RATE//2+len(a)//2, b, "B", "en", TEXT["en_b"])
    cases = [("en-clean", [first], 1.0, None), ("en-quiet", [first], 0.05, None),
             ("en-noisy", [first], 1.0, 5), ("silence", [], 1.0, None),
             ("en-two", [first, second], 1.0, None),
             ("en-overlap", [first, overlap], 1.0, None)]
    if ua is not None:
        uk = (RATE//2, ua, "C", "uk", TEXT["uk_a"])
        mixed = (RATE+len(a), ua, "C", "uk", TEXT["uk_a"])
        cases += [("uk-clean", [uk], 1.0, None), ("uk-quiet", [uk], 0.05, None),
                  ("uk-noisy", [uk], 1.0, 5), ("en-uk", [first, mixed], 1.0, None)]
    for name, utterances, gain, snr in cases:
        path = destination / (name+".wav")
        samples = mix(utterances, gain=gain, snr=snr)
        write_wav(path, samples)
        rows.append(record(path, samples, utterances, gain=gain, snr=snr))
    video = destination / "en-video.mp4"
    command(ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "color=c=black:s=160x90:r=10", "-i", str(destination/"en-clean.wav"),
            "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(video))
    rows.append(dict(rows[0], file=video.name,
                     sha256=hashlib.sha256(video.read_bytes()).hexdigest(),
                     derived_from="en-clean.wav"))
    report = dict(schema="res07-synthetic-corpus-v1", fixtures=rows,
                  voices=dict(en_a=en_a, en_b=en_b, uk=uk_voice),
                  engine_version=command(engine, "--version").decode("utf-8", "replace").splitlines()[0],
                  ffmpeg_version=command(ffmpeg, "-version").decode("utf-8", "replace").splitlines()[0],
                  ukrainian="GENERATED_UNQUALIFIED" if uk_voice else "NOT_RUN",
                  timing="source placement, not speech activity or word alignment",
                  recognition="NOT_RUN", listening="NOT_RUN", diarization="NOT_RUN")
    (destination/"manifest.json").write_text(json.dumps(report, ensure_ascii=False,
                                                       indent=2)+"\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--engine", default="espeak")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--en-a", default="en-us+m3")
    parser.add_argument("--en-b", default="en-gb+f3")
    parser.add_argument("--uk-voice", help="Explicit installed Ukrainian voice; no fallback")
    args = parser.parse_args()
    generate(args.destination, args.engine, args.ffmpeg, args.en_a, args.en_b, args.uk_voice)


if __name__ == "__main__":
    main()

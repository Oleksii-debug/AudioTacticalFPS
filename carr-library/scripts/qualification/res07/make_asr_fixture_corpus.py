"""Generate synthetic ASR acceptance inputs, not recognition or diarization evidence.

Uses explicitly selected installed eSpeak voices and local FFmpeg; no downloads.
Optional Ukrainian voice must be available; never substitute another language.
Placement intervals bound entire synthesized utterances, not exact speech activity.
Run from the product root with PYTHONPATH=src.
"""
import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import wave

from carr_library.file_publication import publish_directory_no_replace

RATE = 16000
TEXT = {
    "en_a": "The first train arrives at seven. Please open the window.",
    "en_b": "I have three books and a small blue bag. Today is Monday.",
    "uk_a": "Перший потяг прибуває о сьомій. Будь ласка, відчиніть вікно.",
}


def command(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=60).stdout


def parse_voice_inventory(raw):
    """Use the declared primary-language column, never secondary aliases."""
    lines = raw.decode("utf-8", "strict").splitlines()
    if not lines or lines[0].split()[:5] != ["Pty", "Language", "Age/Gender", "VoiceName", "File"]:
        raise ValueError("Unrecognized eSpeak voice inventory")
    rows = []
    for line in lines[1:]:
        if not line.strip():
            continue
        columns = line.split(maxsplit=5)
        if len(columns) < 5 or not columns[0].isdigit():
            raise ValueError("Malformed eSpeak voice inventory")
        rows.append(dict(language=columns[1].casefold(), name=columns[3], file=columns[4]))
    return rows


def admit_voice(rows, variants, selector, language):
    if (type(selector) is not str or not 1 <= len(selector) <= 128
            or any(c.isspace() or not c.isprintable() for c in selector)
            or selector.count("+") > 1):
        raise ValueError("Invalid eSpeak voice selector")
    base, plus, variant = selector.casefold().partition("+")
    if not base or (plus and not variant):
        raise ValueError("Invalid eSpeak voice selector")
    matches = [row for row in rows if base in (row["language"], row["name"].casefold(), row["file"].casefold())]
    if not matches or any(row["language"].split("-", 1)[0] != language for row in matches):
        raise ValueError("Voice is absent, ambiguous, or not declared for " + language + ": " + selector)
    variant_file = None
    if plus:
        files = {row["file"] for row in variants if row["language"] == "variant"
                 and variant in (row["name"].casefold(), row["file"].casefold(), row["file"].rsplit("/", 1)[-1].casefold())}
        if len(files) != 1:
            raise ValueError("Unadvertised or ambiguous eSpeak variant: " + variant)
        variant_file = files.pop()
    return dict(selector=selector, primary_languages=sorted({row["language"] for row in matches}),
                voice_files=sorted({row["file"] for row in matches}), variant_file=variant_file)


def voice_admission(engine, en_a, en_b, uk_voice):
    rows = parse_voice_inventory(command(engine, "--voices"))
    variants = parse_voice_inventory(command(engine, "--voices=variant"))
    a, b = (admit_voice(rows, variants, selector, "en") for selector in (en_a, en_b))
    if a["variant_file"] == b["variant_file"] and set(a["voice_files"]) & set(b["voice_files"]):
        raise ValueError("Select two distinct advertised English voice/variant combinations")
    uk = None if uk_voice is None else admit_voice(rows, variants, uk_voice, "uk")
    return dict(en_a=a, en_b=b, uk=uk, scope="declared inventory only, not acoustic or speaker qualification")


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
    destination = Path(destination).absolute()
    if os.path.lexists(destination):
        raise FileExistsError("Choose a new synthetic corpus directory")
    # Fail before creating any corpus or synthesizing in an incorrect language.
    admission = voice_admission(engine, en_a, en_b, uk_voice)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Preserve the shared exclusive-rename semantics. A failed generation or
    # manifest write cannot publish a partially generated corpus directory.
    with tempfile.TemporaryDirectory(prefix=".res07-fixtures-", dir=destination.parent) as tmp:
        stage = Path(tmp) / "corpus"
        stage.mkdir()
        report = _generate(stage, engine, ffmpeg, en_a, en_b, uk_voice, admission)
        publish_directory_no_replace(stage, destination)
    return report


def _generate(destination, engine, ffmpeg, en_a, en_b, uk_voice, admission):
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
                  voice_admission=admission,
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

"""Local media fixture validation; no ASR or speaker inference is exercised."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import wave
from array import array
import sys
import pytest
from make_asr_fixture_corpus import RATE, generate, mix


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("asr") / "media"
    generate(root, "espeak", "ffmpeg", "en-us+m3", "en-gb+f3")
    return root


def load(root):
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def pcm(path):
    with wave.open(str(path), "rb") as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) == (1, 2, RATE)
        samples = array("h")
        samples.frombytes(stream.readframes(stream.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


@pytest.mark.parametrize("name", ["en-clean", "en-quiet", "en-noisy", "silence", "en-two", "en-overlap"])
def test_wav_identity(corpus, name):
    path = corpus / (name+".wav")
    row = next(r for r in load(corpus)["fixtures"] if r["file"] == path.name)
    audio = pcm(path)
    assert row["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(audio) == row["source_sample_count"]
    assert max(map(abs, audio)) < 32767
    assert all(0 <= u["start_sample"] < u["end_sample"] <= len(audio) for u in row["utterances"])
    assert bool(max(map(abs, audio))) == (name != "silence")


def test_quiet_gain(corpus):
    loud, quiet = (pcm(corpus/(name+".wav")) for name in ("en-clean", "en-quiet"))
    assert len(loud) == len(quiet)
    assert max(abs(q - 0.05*l) for l, q in zip(loud, quiet)) <= 1
    assert max(map(abs, quiet)) < 700


def test_noise_snr(corpus):
    clean, noisy = (pcm(corpus/(name+".wav")) for name in ("en-clean", "en-noisy"))
    assert len(clean) == len(noisy)
    snr = 10*math.log10(sum(v*v for v in clean)/sum((v-w)**2 for v,w in zip(clean,noisy)))
    assert snr == pytest.approx(5, abs=0.01)


@pytest.mark.parametrize("name,overlaps", [("en-two", False), ("en-overlap", True)])
def test_speaker_placement(corpus, name, overlaps):
    rows = next(r for r in load(corpus)["fixtures"] if r["file"] == name+".wav")["utterances"]
    a,b = rows
    assert a["speaker"] != b["speaker"]
    assert a["text"] != b["text"]
    assert (b["start_sample"] < a["end_sample"]) is overlaps
    # Verify the exact gap/overlap construction in the media, not inferred speech labels.
    raw = pcm(corpus/(name+".wav"))
    if not overlaps:
        assert not any(raw[a["end_sample"]:b["start_sample"]])
    else:
        assert any(raw[b["start_sample"]:min(a["end_sample"],b["end_sample"])])


def test_video_actual_decode(corpus):
    file = corpus / "en-video.mp4"
    row = next(r for r in load(corpus)["fixtures"] if r["file"] == file.name)
    assert row["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(file)]))["streams"]
    assert {s["codec_type"] for s in streams} == {"audio", "video"}
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(file), "-vn", "-ar", str(RATE), "-ac", "1", "-f", "s16le", "-"])
    assert abs(len(raw)//2 - row["source_sample_count"]) <= 2048
    assert any(raw)


def test_no_unqualified_language_or_inference_claim(corpus):
    report = load(corpus)
    assert report["ukrainian"] == "NOT_RUN"
    assert report["recognition"] == report["diarization"] == report["listening"] == "NOT_RUN"
    assert all(u["language"] == "en" for row in report["fixtures"] for u in row["utterances"])


def test_no_overwrite(corpus):
    before = (corpus / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        generate(corpus, "espeak", "ffmpeg", "en-us+m3", "en-gb+f3")
    assert (corpus / "manifest.json").read_bytes() == before


def test_unavailable_voice(tmp_path):
    root = tmp_path / "missing"
    with pytest.raises(ValueError, match="not declared for uk: res07-no-such-voice"):
        generate(root, "espeak", "ffmpeg", "en-us+m3", "en-gb+f3", "res07-no-such-voice")
    assert not root.exists()
    assert not (root / "manifest.json").exists()
    assert not list(root.glob("*.wav"))


def test_seeded_noise():
    x = [(0,[0.1, 0.2, 0.3],"A","en","test")]
    assert mix(x,snr=5) == mix(x,snr=5)

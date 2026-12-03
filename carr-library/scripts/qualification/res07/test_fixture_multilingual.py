"""Actual local eSpeak NG media checks, not ASR, listening or diarization gates."""
import hashlib
import json
import math
import os
from pathlib import Path

import pytest

from make_asr_fixture_corpus import RATE, TEXT, generate
from test_fixture_corpus import pcm


@pytest.fixture(scope="module")
def bilingual(tmp_path_factory):
    destination = os.environ.get("RES07_FIXTURE_DESTINATION")
    root = Path(destination) if destination else tmp_path_factory.mktemp("res07-uk") / "корпус"
    generate(root, "espeak-ng", "ffmpeg", "en-us", "en-gb", "uk")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    return root, manifest, {r["file"]: r for r in manifest["fixtures"]}


def test_complete_multilingual_manifest(bilingual):
    root, manifest, rows = bilingual
    expected = {name + ".wav" for name in (
        "en-clean", "en-quiet", "en-noisy", "silence", "en-two", "en-overlap",
        "uk-clean", "uk-quiet", "uk-noisy", "en-uk"
    )} | {"en-video.mp4"}
    assert len(manifest["fixtures"]) == len(expected)
    assert set(rows) == expected
    assert {p.name for p in root.iterdir()} == expected | {"manifest.json"}
    for name, row in rows.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == row["sha256"]
    assert manifest["ukrainian"] == "GENERATED_UNQUALIFIED"
    assert manifest["voice_admission"]["uk"]["primary_languages"] == ["uk"]
    assert manifest["recognition"] == manifest["diarization"] == manifest["listening"] == "NOT_RUN"


@pytest.mark.parametrize("name", ["uk-clean", "uk-quiet", "uk-noisy", "en-uk"])
def test_multilingual_pcm_and_reference(bilingual, name):
    root, _, rows = bilingual
    filename = name + ".wav"
    row = rows[filename]
    samples = pcm(root / filename)
    assert len(samples) == row["source_sample_count"]
    assert row["sample_rate"] == RATE
    assert 0 < max(map(abs, samples)) < 32767
    utterances = row["utterances"]
    assert [u["language"] for u in utterances] == (["en", "uk"] if name == "en-uk" else ["uk"])
    assert [u["text"] for u in utterances] == (
        [TEXT["en_a"], TEXT["uk_a"]] if name == "en-uk" else [TEXT["uk_a"]]
    )
    for u in utterances:
        assert 0 <= u["start_sample"] < u["end_sample"] <= len(samples)
        assert any(samples[u["start_sample"]:u["end_sample"]])


def test_ukrainian_quiet_gain(bilingual):
    root, _, _ = bilingual
    loud, quiet = (pcm(root / (n + ".wav")) for n in ("uk-clean", "uk-quiet"))
    assert len(loud) == len(quiet)
    assert max(abs(q - 0.05*l) for l, q in zip(loud, quiet)) <= 1
    assert max(map(abs, quiet)) < 700


def test_ukrainian_noise_energy(bilingual):
    root, _, _ = bilingual
    clean, noisy = (pcm(root / (n + ".wav")) for n in ("uk-clean", "uk-noisy"))
    assert len(clean) == len(noisy)
    snr = 10*math.log10(sum(v*v for v in clean)/sum((v-w)**2 for v,w in zip(clean,noisy)))
    assert snr == pytest.approx(5, abs=0.01)


def test_mixed_file_contains_exact_independent_language_pcm(bilingual):
    root, _, rows = bilingual
    mixed = pcm(root / "en-uk.wav")
    first, second = rows["en-uk.wav"]["utterances"]
    assert first["speaker"] != second["speaker"]
    assert second["start_sample"] - first["end_sample"] == RATE // 2
    assert not any(mixed[first["end_sample"]:second["start_sample"]])
    for u, name in ((first, "en-clean.wav"), (second, "uk-clean.wav")):
        single = pcm(root / name)
        expected = rows[name]["utterances"][0]
        assert mixed[u["start_sample"]:u["end_sample"]] == single[expected["start_sample"]:expected["end_sample"]]
    assert not any(mixed[:first["start_sample"]])
    assert not any(mixed[second["end_sample"]:])


def test_english_cannot_be_used_as_ukrainian(bilingual, tmp_path):
    target = tmp_path / "неправильна-мова"
    with pytest.raises(ValueError, match="not declared for uk"):
        generate(target, "espeak-ng", "ffmpeg", "en-us", "en-gb", "en-us")
    assert not target.exists()

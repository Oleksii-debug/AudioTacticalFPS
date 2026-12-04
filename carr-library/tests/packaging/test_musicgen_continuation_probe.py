"""Bounded probe contracts; synthetic PCM/child fixtures are not neural evidence."""
from __future__ import annotations

from array import array
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import engines, ffmpeg, music


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "musicgen_continuation_probe", ROOT / "scripts/qualify_musicgen_continuation.py")
probe = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(probe)


def wav(path, frames):
    samples = array("h", range(-16, 16)) * (frames // 32 + 1)
    del samples[frames:]
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, probe.RATE, frames, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())
    return samples.tobytes()


def state_bytes(state):
    return (json.dumps(state, sort_keys=True) + "\n").encode("utf-8")


def checkpoint(tmp_path, *, complete=False):
    output = tmp_path / "authored.wav"
    work = tmp_path / "authored.music-work"
    work.mkdir()
    settings = {
        "version": "procedural-score-1", "engine": "musicgen",
        "frames": probe.FINAL_FRAMES, "sample_rate": probe.RATE,
        "mood": "bright", "tempo": 100.0, "seed": probe.SEED, "gain": .18,
        "ffmpeg_sha256": "1" * 64, "build_sha256": "2" * 64,
        "model": {"scope": "EXPLICIT_SYNTHETIC_CHECKPOINT_FIXTURE"},
        "musicgen_receipt_revision": 2, "musicgen_context_revision": 1}
    state = {"schema_version": 1,
        "settings_sha256": hashlib.sha256(json.dumps(settings, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest(),
        "settings": settings, "chunks": {}}
    payloads = []
    parent = None
    for number, frames in enumerate(
            (probe.FIRST_FRAMES, probe.FINAL_FRAMES - probe.FIRST_FRAMES)
            if complete else (probe.FIRST_FRAMES,)):
        path = work / ("part-%08d.wav" % number)
        payloads.append(wav(path, frames))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        state["chunks"][str(number)] = {
            "frames": frames, "sha256": digest, "parent_sha256": parent}
        parent = digest
    (work / "state.json").write_bytes(state_bytes(state))
    return output, work, state, payloads


@pytest.mark.parametrize("complete", (False, True), ids=("accepted-first", "accepted-parent-and-continuation"))
def test_real_pcm_checkpoint_binds_exact_geometry_and_parent(tmp_path, complete):
    output, work, state, payloads = checkpoint(tmp_path, complete=complete)
    observed, actual = probe.checked_checkpoint(output, ffmpeg, complete=complete)
    assert observed["state"] == state and actual == payloads
    assert observed["chunks"][0]["frames"] == 25 * 48000
    assert observed["chunks"][0]["parent_sha256"] is None
    if complete:
        assert observed["chunks"][1]["frames"] == 5 * 48000
        assert observed["chunks"][1]["parent_sha256"] == observed["chunks"][0]["sha256"]
    assert {path.name for path in work.iterdir()} == {
        "state.json", *("part-%08d.wav" % index for index in range(len(payloads)))}


@pytest.mark.parametrize("change", ("pcm-byte", "rehashed-parent", "rehashed-gain", "geometry", "extra"),
                         ids=("mutated-pcm", "wrong-accepted-parent", "changed-score", "wrong-frame-count", "foreign-workspace-file"))
def test_actual_checkpoint_refuses_changed_boundaries(tmp_path, change):
    output, work, state, _ = checkpoint(tmp_path, complete=True)
    if change == "pcm-byte":
        path = work / "part-00000000.wav"
        raw = bytearray(path.read_bytes())
        raw[-1] ^= 1
        path.write_bytes(raw)
    elif change == "rehashed-parent":
        state["chunks"]["1"]["parent_sha256"] = "f" * 64
    elif change == "rehashed-gain":
        state["settings"]["gain"] = .19
        state["settings_sha256"] = hashlib.sha256(json.dumps(state["settings"], sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    elif change == "geometry":
        path = work / "part-00000001.wav"
        wav(path, probe.FINAL_FRAMES - probe.FIRST_FRAMES - 1)
        state["chunks"]["1"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        state["chunks"]["1"]["frames"] -= 1
    else:
        (work / "foreign.bin").write_bytes(b"preserve me")
    (work / "state.json").write_bytes(state_bytes(state))
    before = {path.name: path.read_bytes() for path in work.iterdir()}
    with pytest.raises(ValueError):
        probe.checked_checkpoint(output, ffmpeg, complete=True)
    assert {path.name: path.read_bytes() for path in work.iterdir()} == before


def test_actual_snapshot_refuses_a_second_hardlink_without_changing_either(tmp_path):
    original = tmp_path / "original.bin"
    alias = tmp_path / "alias.bin"
    original.write_bytes(b"same held bytes")
    os.link(original, alias)
    with pytest.raises(ValueError, match="ordinary file"):
        probe.snapshot(original)
    assert original.read_bytes() == alias.read_bytes() == b"same held bytes"


def test_actual_unbuffered_second_read_detects_same_size_rewrite_with_frozen_metadata(tmp_path, monkeypatch):
    path = tmp_path / "held.bin"
    original = b"first unbuffered bytes"
    replacement = b"other unbuffered bytes"
    assert len(original) == len(replacement)
    path.write_bytes(original)
    held_identity = probe.identity(path.stat())
    real_os = probe.os
    changed = False

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, *args):
            nonlocal changed
            result = self.stream.read(*args)
            if not changed:
                changed = True
                path.write_bytes(replacement)
            return result

    class OS:
        def __getattr__(self, name):
            return getattr(real_os, name)

        def fdopen(self, *args, **kwargs):
            assert kwargs["buffering"] == 0
            return Reader(real_os.fdopen(*args, **kwargs))

    monkeypatch.setattr(probe, "os", OS())
    monkeypatch.setattr(probe, "identity", lambda _info: held_identity)
    with pytest.raises(ValueError, match="bytes changed"):
        probe.snapshot(path)
    assert changed and path.read_bytes() == replacement


@pytest.mark.parametrize("exit_code", (0, 7), ids=("actual-child-success", "actual-child-primary-error"))
def test_observer_delegates_original_owned_path_argv_and_restores(tmp_path, exit_code):
    executable = engines._binary(Path(sys.executable).resolve(strict=True))
    worker = (
        "import json,os,sys\n"
        "request=json.load(sys.stdin)\n"
        "print(json.dumps({'fixture':'NO_MODEL_NO_AUDIO','pid':os.getpid(),'seed':request['seed']}),flush=True)\n"
        "raise SystemExit(" + str(exit_code) + ")\n")
    original_run = engines._run
    original_start, original_stop = engines.start_owned_process, engines._stop
    selected = SimpleNamespace(_run=original_run, _MUSICGEN_WORKER=worker, _prompt=music._prompt)
    report = {"workers": []}
    request = {"root": str(tmp_path), "device": "cpu", "seed": probe.SEED,
        "duration": 25.0, "previous": None, "prompt": music._prompt("bright", 100, None),
        "output": str(tmp_path / "unused.wav")}
    command = [executable, "-I", "-B", "-u", "-c", worker]
    if exit_code:
        with pytest.raises(engines.EngineUnavailable, match="exit code 7"):
            with probe.observe_worker(selected, engines, executable, tmp_path, "first", None, ffmpeg, report):
                selected._run(command, data=json.dumps(request).encode(), timeout=3600, cwd=tmp_path)
    else:
        with probe.observe_worker(selected, engines, executable, tmp_path, "first", None, ffmpeg, report):
            returned = selected._run(command, data=json.dumps(request).encode(), timeout=3600, cwd=tmp_path)
        actual = json.loads(returned)
        assert actual["fixture"] == "NO_MODEL_NO_AUDIO" and actual["seed"] == probe.SEED
        assert actual["pid"] == report["workers"][0]["pid"]
    assert selected._run is original_run
    assert engines.start_owned_process is original_start and engines._stop is original_stop
    assert report["observer_restored"] is True and len(report["workers"]) == 1
    row = report["workers"][0]
    assert row["request"] == request and row["pid"] > 0 and row["exit_code"] == exit_code
    assert row["owned_family_quiescent"] is True and row["streams_closed"] is True
    assert "observation_error" not in row
    assert ("original_error" in row) is bool(exit_code)
    if sys.platform == "win32":
        assert row["owner_class"] == "carr_library.audio.windows_job.JobProcess"
        if not exit_code:
            probe.validate_worker(row)
    assert not (tmp_path / "unused.wav").exists()


def test_scoped_restore_does_not_replace_an_existing_primary_error():
    def run(*args, **kwargs):
        raise AssertionError("No child is selected in this restoration-only contract.")
    selected = SimpleNamespace(_run=run, _MUSICGEN_WORKER="inert", _prompt=music._prompt)
    engine = SimpleNamespace(_run=run, start_owned_process=object(), _stop=object())
    original_start, original_stop = engine.start_owned_process, engine._stop
    report = {"workers": []}
    primary = RuntimeError("keep the original caller failure")
    with pytest.raises(RuntimeError) as raised:
        with probe.observe_worker(selected, engine, Path("unused"), Path("."), "first", None, ffmpeg, report):
            selected._run = object()
            raise primary
    assert raised.value is primary
    assert selected._run is run
    assert engine.start_owned_process is original_start and engine._stop is original_stop
    assert report["observer_restored"] is True and report["observer_error"]

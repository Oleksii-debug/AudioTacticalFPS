"""Actual production guards with real FFmpeg and explicitly synthetic PCM.

The shared fixture executes the supplied passive package APIs. Only the final
Dordiai acoustic producer is replaced by a finite PCM writer. Current registry,
consent/runtime/asset checks, render cache, FFmpeg, publication and native locks
remain real. These tests do not qualify a model, speaker or physical playback.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct

import pytest

from carr_library.audio import ffmpeg as audio, jobs, production
from carr_library.audio import voice_profiles as profiles
from carr_library.audio.engines import DordiaiVoicesEngine, VoiceRegistry

from tests.audio.voice_profile_fixture import environment, tree_bytes, write_pcm


def _render_fixture(tmp_path, monkeypatch):
    ffmpeg = Path(os.environ.get("CARR_FFMPEG") or shutil.which("ffmpeg") or "/missing-ffmpeg")
    assert ffmpeg.is_file(), "This whole requires the explicitly provisioned real FFmpeg executable."
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    registry = VoiceRegistry(profiles.managed_engines(f.library))
    voice, = registry.voices()
    calls = []

    def synthetic_pcm(self, text, destination, *, voice, cancelled, **settings):
        assert type(self) is DordiaiVoicesEngine
        assert voice == "dordiai-voices:fixture-alpha"
        assert settings["language"] == "uk"
        assert cancelled() is False
        with pytest.raises(RuntimeError, match="active owner"):
            with f.store.profile_lock(row["id"], row["version"]):
                pass
        write_pcm(destination, rate=8000, samples=(0, 1200, -1200, 0) * 200)
        calls.append({"text": text, "sha256": sha256(Path(destination).read_bytes()).hexdigest()})
        return Path(destination)

    monkeypatch.setattr(DordiaiVoicesEngine, "synthesize", synthetic_pcm)
    plan = production.parse_script(
        "[output sample_rate=8000 stems=false]\nNarrator: Synthetic guarded production.",
        voice=voice.id, language="uk")
    return f, row, registry, plan, ffmpeg, tmp_path / "Project", calls


def _render(values, **kwargs):
    _, _, registry, plan, ffmpeg, project, _ = values
    return production.render_project(plan, project, engine=registry, ffmpeg=ffmpeg, **kwargs)


def test_real_production_publishes_and_reuses_current_authorized_managed_pcm(tmp_path, monkeypatch):
    values = _render_fixture(tmp_path, monkeypatch)
    f, row, registry, _, ffmpeg, project, calls = values
    first = _render(values)
    output = Path(first["output"])
    assert first["status"] == "complete" and first["frames"] == 800
    info = audio.wav_info(output)
    assert (info.frames, info.rate, info.channels) == (800, 8000, 2)
    assert len(calls) == 1
    complete = json.loads((output.parent / "complete.json").read_bytes())
    assert complete["engines"]["Narrator"] == registry.cache_identity("managed-fixture-alpha:1.0.0")
    assert complete["processor"] == audio.ffmpeg_identity(ffmpeg)
    assert complete["engines"]["Narrator"]["receipt_sha256"] == row["receipt_sha256"]
    retained = tree_bytes(output.parent)
    cached = tree_bytes(project / "cache")
    modified = output.stat().st_mtime_ns
    second = _render(values)
    assert second["output"] == first["output"] and second["run_key"] == first["run_key"]
    assert tree_bytes(output.parent) == retained and tree_bytes(project / "cache") == cached
    assert output.stat().st_mtime_ns == modified and len(calls) == 1
    journal = json.loads((project / "render-journal.json").read_bytes())
    assert journal["state"] == "complete" and journal["run_key"] == first["run_key"]
    assert not list(project.glob(".work-*"))
    with f.store.profile_lock(row["id"], row["version"]), jobs.project_lock(project):
        pass


def test_initial_render_publication_refuses_reference_revocation_by_returning_observer(
        tmp_path, monkeypatch):
    values = _render_fixture(tmp_path, monkeypatch)
    f, row, _, _, _, project, calls = values
    real_publish = production.publish_noreplace
    observed = {"ready": False, "changed": False, "staged": None, "destination": None}

    def observe_actual_move(source, destination, **kwargs):
        assert (source / "complete.json").is_file()
        assert audio.wav_info(source / "master.wav").frames == 800
        observed.update(ready=True, staged=source, destination=destination)
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(production, "publish_noreplace", observe_actual_move)

    def cancelled():
        if observed["ready"] and not observed["changed"]:
            observed["changed"] = True
            f.store.revoke_reference(row["reference_id"], reason="Synthetic final consent withdrawal")
        return False

    with pytest.raises(InterruptedError, match="consent or version changed"):
        _render(values, cancelled=cancelled)
    assert observed["changed"] and len(calls) == 1
    assert not observed["destination"].exists() and not observed["staged"].exists()
    assert not list((project / "renders").iterdir()) and not list(project.glob(".work-*"))
    journal = json.loads((project / "render-journal.json").read_bytes())
    assert journal["state"] == "cancelled"
    assert list((project / "cache").glob("*.wav"))  # Real sealed work remains available, not authorized output.
    assert f.row(row)["state"] == "revoked"
    reference, = f.store.snapshot().references
    assert reference["revoked"] is True
    with f.store.profile_lock(row["id"], row["version"]), jobs.project_lock(project):
        pass


def test_cached_render_refuses_last_returning_observer_asset_substitution(tmp_path, monkeypatch):
    values = _render_fixture(tmp_path, monkeypatch)
    f, row, _, _, _, project, calls = values
    completed = _render(values)
    output = Path(completed["output"])
    retained = tree_bytes(project / "renders")
    cached = tree_bytes(project / "cache")
    journal = (project / "render-journal.json").read_bytes()
    asset = (f.version_dir(row) / "references" / "packages" / row["id"] /
             row["version"] / "target_embedding.npy")
    original_asset = asset.read_bytes()
    before = asset.stat()
    observed = {"verified": False, "changed": False}
    real_verify = profiles.ManagedVoiceGuard.verify_final

    def after_actual_cached_verification(guard):
        result = real_verify(guard)
        observed["verified"] = True
        return result

    monkeypatch.setattr(profiles.ManagedVoiceGuard, "verify_final", after_actual_cached_verification)

    def cancelled():
        if observed["verified"] and not observed["changed"]:
            observed["changed"] = True
            raw = bytearray(asset.read_bytes())
            raw[-4:] = struct.pack("<f", 0.75)
            asset.write_bytes(raw)
            os.utime(asset, ns=(before.st_atime_ns, before.st_mtime_ns))
        return False

    with pytest.raises(ValueError, match="data changed before production publication"):
        _render(values, cancelled=cancelled)
    assert observed == {"verified": True, "changed": True}
    assert asset.read_bytes() != original_asset and asset.stat().st_size == before.st_size
    assert asset.stat().st_mtime_ns == before.st_mtime_ns
    assert tree_bytes(project / "renders") == retained and tree_bytes(project / "cache") == cached
    assert (project / "render-journal.json").read_bytes() == journal and output.is_file()
    assert len(calls) == 1  # The cached route did not synthesize again or publish altered authority.
    assert not list(project.glob(".work-*"))
    with f.store.profile_lock(row["id"], row["version"]), jobs.project_lock(project):
        pass

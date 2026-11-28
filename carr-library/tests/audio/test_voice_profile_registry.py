"""Current managed registry: real package/discovery, passive and fresh authority.

The supplied data APIs and current native owners run. Model-presence markers
only exercise resource availability. One explicitly controlled PCM producer
tests publication/leases; it is not an acoustic engine or physical audio test.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct

import pytest

from carr_library.audio import engines, jobs, voice_profiles as profiles
from carr_library.audio.engines import DordiaiVoicesEngine, EngineUnavailable, Voice, VoiceRegistry
from carr_library.runtime_settings import configured_voice_registry
from carr_library.operations.models import ResourceStateError

from tests.audio.voice_profile_fixture import (
    environment, replace_same_bytes, tree_bytes, write_pcm,
)


@pytest.mark.parametrize("engine,expected", [
    ("holos", ("uk",)), ("openvoice", ("uk", "en")), ("omnivoice", ("uk", "en")),
])
def test_actual_managed_discovery_is_version_bound_and_reports_only_present_resources(
        tmp_path, monkeypatch, engine, expected):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True, engine=engine, languages=("uk", "en", "sk"))
    before = tree_bytes(f.version_dir(row))
    registry = VoiceRegistry(profiles.managed_engines(f.library))
    voices = registry.voices()
    assert len(voices) == 1
    voice = voices[0]
    assert voice.id == "managed-fixture-alpha:1.0.0"
    assert voice.engine == "managed-fixture-alpha" and voice.languages == expected
    assert voice.revision == row["receipt_sha256"] and voice.license == row["license"]
    assert voice.name == "Synthetic Alpha — 1.0.0"
    identity = registry.cache_identity(voice.id)
    assert identity == {
        "adapter": "carr-consented-voice/1", "profile_id": row["id"], "version": row["version"],
        "receipt_sha256": row["receipt_sha256"], "reference_sha256": row["reference_sha256"],
        "runtime_sha256": row["runtime_sha256"], "engine": engine,
    }
    assert str(f.library) not in json.dumps(identity) and "speaker" not in identity
    assert tree_bytes(f.version_dir(row)) == before
    assert len(f.runs) == 3  # Only three data-package operations; discovery has its own real owner.


@pytest.mark.parametrize("missing,expected", [
    ("OpenVoiceV2/tone_converter.fp32.onnx", ()),
    ("OpenVoiceV2/tone_ref_encoder.onnx", ()),
    ("Piper/uk_UA-tetiana-high.onnx", ("en",)),
    ("Piper/en_US-amy-low.onnx.json", ("uk",)),
])
def test_actual_openvoice_resource_absence_never_falls_back_to_another_engine(
        tmp_path, monkeypatch, missing, expected):
    f = environment(tmp_path, monkeypatch)
    (f.runtime / "models" / missing).unlink()
    f.rewrite_manifest()
    # A changed synthetic installation requires a new explicit registration.
    f.runtime_id = f.runtimes.register(f.manifest, name="Explicit missing-resource fixture").id
    row = f.prepared(active=True)
    registry = VoiceRegistry(profiles.managed_engines(f.library))
    voices = registry.voices()
    if expected:
        assert len(voices) == 1 and voices[0].languages == expected
        assert voices[0].engine == "managed-fixture-alpha"
    else:
        assert voices == ()
        assert any(item["engine"] == "managed-fixture-alpha" and item["available"] is False
                   for item in registry.notices)
    assert f.row(row)["state"] == "active"  # Presence refusal does not fabricate a new review.


def test_cached_voice_list_cannot_retarget_after_explicit_version_switch_or_revocation(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    reference = f.reference()
    first = f.prepared(active=True, reference=reference)
    old = VoiceRegistry(profiles.managed_engines(f.library))
    cached = old.voices()
    identity = old.cache_identity(cached[0].id)
    second = f.prepared(active=True, reference=reference, version="2.0.0")
    assert old.voices() == cached  # Presentation is passive; actions reauthorize.
    assert f.row(first)["state"] == "candidate" and f.row(second)["state"] == "active"
    with pytest.raises(ValueError):
        old.cache_identity(cached[0].id)
    with pytest.raises(ValueError):
        old.publication_guard(cached[0].id, identity)
    fresh = VoiceRegistry(profiles.managed_engines(f.library))
    current = fresh.voices()[0]
    assert current.id == "managed-fixture-alpha:2.0.0"
    assert fresh.cache_identity(current.id)["version"] == "2.0.0"
    f.store.revoke(second["id"], second["version"], reason="Synthetic current-version withdrawal")
    assert fresh.voices() == (current,)
    with pytest.raises(ValueError):
        fresh.cache_identity(current.id)
    assert profiles.managed_engines(f.library) == ()


def test_configured_registry_keeps_existing_engine_and_surfaces_damaged_managed_state(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    class ExistingEngine:
        id = "existing-system"
        def voices(self):
            return (Voice("existing-system:kept", "Existing system voice", ("en",), self.id),)
    base = ExistingEngine()
    monkeypatch.setattr(engines, "default_registry", lambda **kwargs: VoiceRegistry((base,)))
    registry = configured_voice_registry(f.library)
    assert registry.engines["existing-system"] is base
    assert "managed-fixture-alpha" in registry.engines
    path = f.store.root / "index.json"
    path.write_text('{"schema":"foreign"}', encoding="utf-8")
    damaged = configured_voice_registry(f.library)
    assert damaged.engines["existing-system"] is base
    assert "managed-fixture-alpha" not in damaged.engines
    assert any(item["engine"] == "managed-voices" and item["available"] is False
               for item in damaged.notices)
    assert f.version_dir(row).exists()


@pytest.mark.parametrize("target", ["index", "runtime", "receipt", "asset", "reference"])
def test_cached_publication_guard_detects_same_bytes_replacements_and_changed_pcm(
        tmp_path, monkeypatch, target):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    identity = engine.cache_identity(engine.voice)
    guard = engine.publication_guard(engine.voice, identity)
    directory = f.version_dir(row)
    selected = {
        "index": f.store.root / "index.json", "runtime": f.runtimes.path,
        "receipt": directory / "profile.json",
        "asset": directory / "references" / "packages" / row["id"] / row["version"] / "target_embedding.npy",
        "reference": f.store.root / "references" / row["reference_id"] / "reference.wav",
    }[target]
    replace_same_bytes(selected)
    with pytest.raises((ValueError, InterruptedError)):
        guard.final_check()
    with f.store.profile_lock(row["id"], row["version"]):
        pass


def test_guard_pcm_checks_do_not_hash_runtime_and_never_call_observer(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    identity = engine.cache_identity(engine.voice)
    calls = []
    guard = engine.publication_guard(engine.voice, identity,
        cancelled=lambda: calls.append("caller") or False)
    before = len(calls)
    with monkeypatch.context() as controls:
        controls.setattr(profiles, "_hash_file",
            lambda *a, **k: pytest.fail("PCM guard must not hash the full depot"))
        controls.setattr(engine.store, "verify_profile",
            lambda *a, **k: pytest.fail("PCM guard must not perform full admission"))
        assert all(guard.check() is False for _ in range(20))
        assert guard.final_check() is False
    assert len(calls) == before
    f.store.revoke(row["id"], row["version"], reason="Withdraw during cached production")
    with pytest.raises(InterruptedError):
        guard.check()


def test_exact_selected_language_refuses_before_any_acoustic_worker(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    output = tmp_path / "not-produced.wav"
    with pytest.raises(EngineUnavailable, match="no compatible installed resources"):
        engine.synthesize("Synthetic text", output, voice=engine.voice, language="sk")
    assert not output.exists()
    assert not list(tmp_path.glob(".managed-speech-*"))
    with f.store.profile_lock(row["id"], row["version"]):
        pass


def test_real_no_replace_publication_holds_version_lease_and_releases_it_afterward(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    output = tmp_path / "published.wav"
    calls = []
    def controlled_pcm(self, text, destination, *, voice, cancelled, **settings):
        assert type(self) is DordiaiVoicesEngine
        assert voice == "dordiai-voices:fixture-alpha" and text == "Synthetic publication control"
        assert cancelled() is False
        with pytest.raises(RuntimeError, match="active owner"):
            with f.store.profile_lock(row["id"], row["version"]):
                pass
        write_pcm(destination)
        calls.append(Path(destination).read_bytes())
        return Path(destination)
    monkeypatch.setattr(DordiaiVoicesEngine, "synthesize", controlled_pcm)
    result = engine.synthesize("Synthetic publication control", output, voice=engine.voice, language="uk")
    assert result == output and output.read_bytes() == calls[0]
    assert not list(tmp_path.glob(".managed-speech-*"))
    with f.store.profile_lock(row["id"], row["version"]):
        pass
    retained = output.read_bytes()
    with pytest.raises(FileExistsError):
        engine.synthesize("Synthetic publication control", output, voice=engine.voice, language="uk")
    assert output.read_bytes() == retained and len(calls) == 1


@pytest.mark.parametrize("mutation", ["revoke", "asset", "runtime"])
def test_returning_observer_at_actual_output_publication_cannot_grant_new_authority(
        tmp_path, monkeypatch, mutation):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    output = tmp_path / "refused.wav"
    state = {"at_publication": False, "changed": False}
    def controlled_pcm(self, text, destination, *, voice, cancelled, **settings):
        assert cancelled() is False
        return write_pcm(destination)
    real_publish = jobs.publish_noreplace
    def publication(staged, target, **kwargs):
        state["at_publication"] = True
        return real_publish(staged, target, **kwargs)
    monkeypatch.setattr(DordiaiVoicesEngine, "synthesize", controlled_pcm)
    monkeypatch.setattr(jobs, "publish_noreplace", publication)
    def cancelled():
        if state["at_publication"] and not state["changed"]:
            state["changed"] = True
            if mutation == "revoke":
                f.store.revoke(row["id"], row["version"], reason="Last-observer withdrawal")
            elif mutation == "runtime":
                replace_same_bytes(f.runtimes.path)
            else:
                asset = f.version_dir(row) / "references" / "packages" / row["id"] / row["version"] / "target_embedding.npy"
                before = asset.stat()
                raw = bytearray(asset.read_bytes())
                raw[-4:] = struct.pack("<f", 0.75)
                asset.write_bytes(raw)
                os.utime(asset, ns=(before.st_atime_ns, before.st_mtime_ns))
        return False
    with pytest.raises((ValueError, InterruptedError)):
        engine.synthesize("Synthetic refusal control", output,
            voice=engine.voice, language="uk", cancelled=cancelled)
    assert state["changed"] and not output.exists()
    assert not list(tmp_path.glob(".managed-speech-*"))
    with f.store.profile_lock(row["id"], row["version"]):
        pass


@pytest.mark.parametrize("outcome", ["stop", "original-error"])
def test_owner_cancellation_retains_original_exception_and_never_publishes(tmp_path, monkeypatch, outcome):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    engine = profiles.managed_engines(f.library)[0]
    error = LookupError("original voice caller failure")
    def cancelled():
        if outcome == "original-error":
            raise error
        return True
    output = tmp_path / "never.wav"
    with pytest.raises(LookupError if outcome == "original-error" else jobs.RenderCancelled) as caught:
        engine.synthesize("Synthetic cancelled input", output,
            voice=engine.voice, language="uk", cancelled=cancelled)
    if outcome == "original-error":
        assert caught.value is error
    assert not output.exists() and not list(tmp_path.glob(".managed-speech-*"))
    with f.store.profile_lock(row["id"], row["version"]):
        pass


def test_actual_library_replacement_is_refused_or_native_lock_denies_the_move(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    # Snapshot durable bytes only while the actual native version lease is free.
    before = tree_bytes(f.store.root)
    moved = tmp_path / "moved-library"
    denied, refused = False, False
    try:
        with f.store.use(row["id"], row["version"]) as use:
            try:
                f.library.rename(moved)
            except PermissionError as error:
                assert os.name == "nt" and getattr(error, "winerror", None) == 5
                denied = True
                assert use.publication_guard() is False
            else:
                f.library.mkdir()
                with pytest.raises((ValueError, InterruptedError)):
                    use.publication_guard()
                raise ValueError("Original selected library was replaced")
    except (ValueError, InterruptedError, ResourceStateError):
        assert not denied and moved.is_dir()
        refused = True
    assert denied != refused
    if denied:
        assert tree_bytes(f.store.root) == before and not moved.exists()
        assert f.library.is_dir() and not moved.exists()
        with f.store.profile_lock(row["id"], row["version"]):
            pass
    else:
        assert tree_bytes(moved / profiles.DIRECTORY) == before
        assert not (f.library / profiles.DIRECTORY).exists()

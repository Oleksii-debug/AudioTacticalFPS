"""RES-01: actual synthetic WAV admission and per-component runtime tamper matrix.

This uses real PCM/container parsing and real file hashing, but substitutes
fixture bytes for the unavailable native binaries. It does not qualify speech,
speaker similarity, noise handling, or native inference.
"""
from array import array
from hashlib import sha256
from pathlib import Path
import random
import sys
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio.ffmpeg import measure_peak
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.voice_profiles import quality_warnings
from carr_library.runtime_settings import EngineProfileStore

RATE = 24000


def write_pcm(path, frames, *, rate=RATE, channels=1, signal="tone"):
    if signal == "noise":
        rng = random.Random(20261203)
        samples = array("h", (rng.randint(-6000, 6000) for _ in range(frames * channels)))
    elif signal == "clipped":
        samples = array("h", [32767, -32768]) * ((frames * channels + 1) // 2)
        del samples[frames * channels:]
    else:
        samples = array("h", [0 if signal == "silent" else 4000]) * (frames * channels)
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as stream:
        stream.setparams((channels, 2, rate, frames, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())
    return path


@pytest.mark.parametrize("frames,rate,channels,accepted", [
    (3 * RATE - 1, RATE, 1, False),
    (3 * RATE, RATE, 1, True),
    (30 * RATE, RATE, 1, True),
    (30 * RATE + 1, RATE, 1, False),
    (3 * 16000, 16000, 1, False),
    (3 * RATE, RATE, 2, False),
], ids=["below-min", "min", "max", "above-max", "wrong-rate", "stereo"])
def test_direct_omnivoice_reference_geometry(tmp_path, frames, rate, channels, accepted):
    ref = write_pcm(tmp_path / "референс.wav", frames, rate=rate, channels=channels)
    if accepted:
        omni._reference(ref)
    else:
        with pytest.raises(ValueError):
            omni._reference(ref)


@pytest.mark.parametrize("signal,warning,accepted", [
    ("silent", "silent_reference", False),
    ("clipped", "clipped_reference", True),
    ("noise", None, True),
])
def test_direct_reference_admission_is_not_acoustic_qualification(tmp_path, signal, warning, accepted):
    ref = write_pcm(tmp_path / "ref.wav", 3 * RATE, signal=signal)
    warnings = quality_warnings(measure_peak(ref))
    assert warnings == (() if warning is None else (warning,))
    # Direct OmniVoice admission is deliberately structural plus non-silence;
    # full-scale peaks and noise are not evidence of usable speech. The
    # separate managed-review route exposes warnings and requires listening.
    if accepted:
        omni._reference(ref)
    else:
        with pytest.raises(ValueError, match="silent"):
            omni._reference(ref)


@pytest.fixture
def local_registration(tmp_path, monkeypatch):
    root, library = tmp_path / "toolkit", tmp_path / "library"
    root.mkdir()
    library.mkdir()
    hashes = {}
    for component in omni._ASSETS:
        asset = root / component
        asset.parent.mkdir(parents=True, exist_ok=True)
        data = (b"language_id\tlanguage_name\nja\tJapanese\npl\tPolish\n"
                if component == omni._CATALOG else component.encode("utf-8"))
        asset.write_bytes(data)
        hashes[component] = sha256(data).hexdigest()
    monkeypatch.setattr(omni, "_ASSETS", hashes)
    monkeypatch.setattr(omni, "_interpreter", lambda root: Path(sys.executable).resolve())
    ref = write_pcm(tmp_path / "reference.wav", 3 * RATE)
    manifest = omni.prepare_profile(
        ref, "Український контрольний текст.", root, tmp_path / "profile",
        name="Synthetic fixture", languages=("ja", "pl"), device="CPU", authorized=True,
    )
    store = EngineProfileStore(library)
    registered = store.register(manifest)
    engine = omni.OmniVoiceEngine(store, registered)
    return root, engine, ref, manifest


@pytest.mark.parametrize("component", tuple(omni._ASSETS), ids=lambda name: Path(name).name)
def test_every_runtime_pin_blocks_cache_and_worker_until_restored(
        local_registration, tmp_path, monkeypatch, component):
    root, engine, ref, manifest = local_registration
    before = engine.cache_identity(engine.voice_id)
    source_bytes = ref.read_bytes()
    manifest_bytes = manifest.read_bytes()
    asset = root / component
    original = asset.read_bytes()
    # Same-size mutation: neither length nor the declared hash is updated.
    asset.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    calls = []

    def unexpected_worker(*args, **kwargs):
        calls.append(True)
        pytest.fail("Changed runtime must not launch its worker")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    with pytest.raises(ModelManifestError, match="file changed"):
        engine.cache_identity(engine.voice_id)
    target = tmp_path / "take.wav"
    with pytest.raises(ModelManifestError, match="file changed"):
        engine.synthesize("今日は。", target, voice=engine.voice_id, language="ja")
    assert not calls and not target.exists()
    assert not list(tmp_path.glob(".omnivoice-render-*"))
    assert ref.read_bytes() == source_bytes
    assert manifest.read_bytes() == manifest_bytes
    assert (manifest.parent / "sample.wav").read_bytes() == source_bytes
    asset.write_bytes(original)
    assert engine.cache_identity(engine.voice_id) == before


@pytest.mark.parametrize("component", tuple(omni._ASSETS), ids=lambda name: Path(name).name)
@pytest.mark.parametrize("fault", ["same-size-change", "missing"])
def test_runtime_fault_refresh_withdraws_voice_and_restores_same_identity(
        local_registration, monkeypatch, component, fault):
    from carr_library.audio.engines import VoiceRegistry

    root, engine, ref, manifest = local_registration
    registry = VoiceRegistry((engine,))
    before = registry.voices(refresh=True)
    assert len(before) == 1
    assert before[0].id == engine.voice_id
    assert before[0].available and before[0].languages == ("ja", "pl")
    cache_identity = registry.cache_identity(engine.voice_id)
    private_bytes = (ref.read_bytes(), manifest.read_bytes(),
                     (manifest.parent / "sample.wav").read_bytes(),
                     (manifest.parent / "sample.txt").read_bytes())
    asset = root / component
    original = asset.read_bytes()

    def unexpected_worker(*args, **kwargs):
        pytest.fail("Voice enumeration must not launch the inference worker")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    if fault == "missing":
        asset.unlink()
    else:
        asset.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    with pytest.raises((ModelManifestError, FileNotFoundError)):
        engine.voices()
    assert registry.voices(refresh=True) == ()
    assert registry.voices() == ()
    assert len(registry.notices) == 1
    assert registry.notices[0]["engine"] == engine.id
    assert registry.notices[0]["available"] is False
    assert not any(row["available"] for row in registry.capabilities()
                   if row["engine"] == engine.id)

    asset.write_bytes(original)
    assert registry.voices(refresh=True) == before
    assert registry.notices == []
    assert registry.cache_identity(engine.voice_id) == cache_identity
    assert (ref.read_bytes(), manifest.read_bytes(),
            (manifest.parent / "sample.wav").read_bytes(),
            (manifest.parent / "sample.txt").read_bytes()) == private_bytes


@pytest.mark.parametrize("transcript,languages,authorized", [
    ("", ("ja", "pl"), True),
    (" \t\n", ("ja", "pl"), True),
    ("word\x00word", ("ja", "pl"), True),
    ("word\x01word", ("ja", "pl"), True),
    ("\ud800", ("ja", "pl"), True),
    ("x" * 4001, ("ja", "pl"), True),
    ("Valid transcript.", (), True),
    ("Valid transcript.", ("ja", "JA"), True),
    ("Valid transcript.", ("ja", "en"), True),
    ("Valid transcript.", ("ja", "auto"), True),
    ("Valid transcript.", ("ja", "я"), True),
    ("Valid transcript.", ("ja",) * 1025, True),
    ("Valid transcript.", ("ja", "pl"), False),
    ("Valid transcript.", ("ja", "pl"), 1),
], ids=["empty", "whitespace", "nul", "control", "surrogate", "too-long",
        "no-languages", "normalized-duplicate", "undeclared", "auto", "non-ascii",
        "language-count", "no-consent", "non-boolean-consent"])
def test_profile_invalid_input_leaves_no_revision(local_registration, tmp_path,
        monkeypatch, transcript, languages, authorized):
    root, engine, reference, existing = local_registration
    destination = tmp_path / "rejected-profile"
    old = (reference.read_bytes(), existing.read_bytes(),
           (existing.parent / "sample.wav").read_bytes(),
           (existing.parent / "sample.txt").read_bytes())
    original_cache = engine.cache_identity(engine.voice_id)

    def unexpected_worker(*args, **kwargs):
        pytest.fail("Reference enrollment must not launch synthesis")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    with pytest.raises(PermissionError if authorized is not True else ValueError):
        omni.prepare_profile(reference, transcript, root, destination,
            name="Rejected synthetic fixture", languages=languages,
            device="CPU", authorized=authorized)
    assert not destination.exists()
    assert not list(tmp_path.glob(".omnivoice-profile-*"))
    assert engine.cache_identity(engine.voice_id) == original_cache
    assert (reference.read_bytes(), existing.read_bytes(),
            (existing.parent / "sample.wav").read_bytes(),
            (existing.parent / "sample.txt").read_bytes()) == old


@pytest.mark.parametrize("transcript", [
    "  Український текст.\nДругий рядок.\t  ",
    "\U0001f600" * 4000,
], ids=["unicode-whitespace-contract", "exact-16000-utf8-bytes"])
def test_profile_transcript_bytes_and_owned_wav_survive_reopen(
        local_registration, tmp_path, monkeypatch, transcript):
    from carr_library.audio.engines import VoiceRegistry

    root, _, _, _ = local_registration
    source = write_pcm(tmp_path / "separate.wav", 3 * RATE)
    original = source.read_bytes()
    destination = tmp_path / "new-profile"
    path, receipt = omni.prepare_profile(source, transcript, root, destination,
        name="Unicode synthetic fixture", languages=("JA", "PL"), device="CPU",
        authorized=True, return_manifest_sha=True)
    assert sha256(path.read_bytes()).hexdigest() == receipt
    expected_text = transcript.strip().encode("utf-8")
    assert (destination / "sample.txt").read_bytes() == expected_text
    assert (destination / "sample.wav").read_bytes() == original
    store = EngineProfileStore(tmp_path / "library")
    profile = store.register(path, expected_sha256=receipt)
    voice = omni.OmniVoiceEngine(store, profile).voice_id
    original_cache = omni.OmniVoiceEngine(store, profile).cache_identity(voice)
    source.unlink()
    reopened = EngineProfileStore(tmp_path / "library")
    selected = reopened.snapshot().profile(profile.id)
    registry = VoiceRegistry((omni.OmniVoiceEngine(reopened, selected),))
    assert registry.voices(refresh=True)[0].languages == ("ja", "pl")
    assert registry.cache_identity(voice) == original_cache
    calls = []

    def synthetic_worker(command, *, data, cwd, output, **kwargs):
        assert (cwd / "sample.txt").read_bytes() == expected_text
        assert (cwd / "sample.wav").read_bytes() == original
        calls.append((command[-3], data.decode("utf-8")))
        write_pcm(output, RATE)

    monkeypatch.setattr(omni, "_run", synthetic_worker)
    for locale, line in (("ja", "今日は。"), ("pl", "Dzień dobry.")):
        target = tmp_path / (locale + "-reopened.wav")
        registry.synthesize(line, target, voice=voice, language=locale)
        assert measure_peak(target)["frames"] == RATE
    assert calls == [("ja", "今日は。"), ("pl", "Dzień dobry.")]
    assert (destination / "sample.txt").read_bytes() == expected_text
    assert (destination / "sample.wav").read_bytes() == original
    assert sha256(path.read_bytes()).hexdigest() == receipt
    assert not list(tmp_path.glob(".omnivoice-render-*"))


@pytest.mark.parametrize("fault", [
    "short", "long", "wrong-rate", "stereo", "silent", "non-wav",
    "truncated", "trailing-bytes", "duplicate-data", "oversize",
])
def test_bad_reference_never_publishes_private_profile(
        local_registration, tmp_path, monkeypatch, fault):
    """Exercise the actual enrollment transaction, not just its PCM validator."""
    from struct import pack

    root, engine, existing_ref, existing_manifest = local_registration
    old_cache = engine.cache_identity(engine.voice_id)
    private = (existing_ref, existing_manifest, existing_manifest.parent / "sample.wav",
               existing_manifest.parent / "sample.txt")
    old_bytes = tuple(p.read_bytes() for p in private)
    source = tmp_path / "rejected.wav"
    destination = tmp_path / "rejected-profile"
    if fault == "short":
        write_pcm(source, 3 * RATE - 1)
    elif fault == "long":
        write_pcm(source, 30 * RATE + 1)
    elif fault == "wrong-rate":
        write_pcm(source, 3 * 16000, rate=16000)
    elif fault == "stereo":
        write_pcm(source, 3 * RATE, channels=2)
    elif fault == "silent":
        write_pcm(source, 3 * RATE, signal="silent")
    elif fault == "non-wav":
        source.write_bytes(b"not a WAV")
    elif fault == "oversize":
        source.write_bytes(b"X" * (omni._REF_BYTES + 1))
    else:
        write_pcm(source, 3 * RATE)
        raw = source.read_bytes()
        if fault == "truncated":
            raw = raw[:-2]
        elif fault == "trailing-bytes":
            raw += b"extra"
        else:
            raw += b"data" + pack("<I", 2) + b"\x00\x00"
            raw = raw[:4] + pack("<I", len(raw) - 8) + raw[8:]
        source.write_bytes(raw)
    source_bytes = source.read_bytes()

    def unexpected_worker(*args, **kwargs):
        pytest.fail("Rejected reference must not start synthesis")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    with pytest.raises(ValueError):
        omni.prepare_profile(source, "Synthetic reference.", root, destination,
                             name="Rejected WAV", languages=("ja", "pl"),
                             device="CPU", authorized=True)
    assert not destination.exists()
    assert not list(tmp_path.glob(".omnivoice-profile-*"))
    assert source.read_bytes() == source_bytes
    assert tuple(p.read_bytes() for p in private) == old_bytes
    assert engine.cache_identity(engine.voice_id) == old_cache


@pytest.mark.parametrize("frames,signal,warning", [
    (3 * RATE, "tone", ()),
    (30 * RATE, "tone", ()),
    (3 * RATE, "noise", ()),
    (3 * RATE, "clipped", ("clipped_reference",)),
], ids=["minimum", "maximum", "noise", "clipped"])
def test_reference_admission_roundtrip_does_not_claim_voice_quality(
        local_registration, tmp_path, monkeypatch, frames, signal, warning):
    """Structural admission and an audible reference do not prove speech quality."""
    root, old_engine, _, _ = local_registration
    old_cache = old_engine.cache_identity(old_engine.voice_id)
    source = write_pcm(tmp_path / "candidate.wav", frames, signal=signal)
    raw = source.read_bytes()
    assert quality_warnings(measure_peak(source)) == warning

    def unexpected_worker(*args, **kwargs):
        pytest.fail("Reference admission must not start synthesis")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    path, receipt = omni.prepare_profile(
        source, "Synthetic reference.", root, tmp_path / "candidate-profile",
        name="Candidate WAV", languages=("ja", "pl"), device="CPU",
        authorized=True, return_manifest_sha=True)
    assert sha256(path.read_bytes()).hexdigest() == receipt
    assert (path.parent / "sample.wav").read_bytes() == raw
    assert source.read_bytes() == raw
    store = EngineProfileStore(tmp_path / "library")
    registered = store.register(path, expected_sha256=receipt)
    candidate = omni.OmniVoiceEngine(store, registered)
    identity = candidate.cache_identity(candidate.voice_id)
    source.unlink()
    reopened = EngineProfileStore(tmp_path / "library")
    engine = omni.OmniVoiceEngine(reopened, reopened.snapshot().profile(registered.id))
    assert engine.voices()[0].languages == ("ja", "pl")
    assert engine.cache_identity(engine.voice_id) == identity
    assert (path.parent / "sample.wav").read_bytes() == raw
    assert old_engine.cache_identity(old_engine.voice_id) == old_cache
    assert not list(tmp_path.glob(".omnivoice-profile-*"))


@pytest.mark.parametrize("filename,fault", [
    ("manifest.json", "same-size-change"),
    ("manifest.json", "missing"),
    ("sample.wav", "same-size-change"),
    ("sample.wav", "missing"),
    ("sample.txt", "same-size-change"),
    ("sample.txt", "missing"),
    ("unexpected.txt", "extra"),
])
def test_private_profile_fault_withdraws_voice_and_blocks_reenable(
        local_registration, tmp_path, monkeypatch, filename, fault):
    """Registry admission is authoritative even after a voice was enumerated."""
    from carr_library.audio.engines import VoiceRegistry

    _, engine, source, manifest = local_registration
    store = EngineProfileStore(tmp_path / "library")
    identity = engine.profile_id
    registry = VoiceRegistry((engine,))
    listed = registry.voices(refresh=True)
    before = registry.cache_identity(engine.voice_id)
    private = tuple(manifest.parent / name for name in
                    ("manifest.json", "sample.wav", "sample.txt"))
    original = {p: p.read_bytes() for p in private}
    source_bytes = source.read_bytes()
    asset = manifest.parent / filename

    def unexpected_worker(*args, **kwargs):
        pytest.fail("A changed private voice must not launch the worker")

    monkeypatch.setattr(omni, "_run", unexpected_worker)
    if fault == "extra":
        asset.write_bytes(b"unexpected private inventory entry")
    elif fault == "missing":
        asset.unlink()
    elif filename == "manifest.json":
        changed = original[asset].replace(b"Synthetic fixture", b"synthetic fixture", 1)
        assert changed != original[asset] and len(changed) == len(original[asset])
        asset.write_bytes(changed)
    else:
        raw = original[asset]
        asset.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))

    # A cached enumeration is not permission to synthesize or reuse a take.
    assert registry.voices() == listed
    target = tmp_path / "rejected-take.wav"
    with pytest.raises((ValueError, OSError)):
        registry.cache_identity(engine.voice_id)
    with pytest.raises((ValueError, OSError)):
        registry.synthesize("今日は。", target, voice=engine.voice_id, language="ja")
    assert not target.exists()
    assert registry.voices(refresh=True) == ()
    assert any(row["engine"] == engine.id and not row["available"]
               for row in registry.notices)

    # Disabling must remain possible without the missing or damaged assets.
    store.set_enabled(identity, False)
    assert not store.snapshot().profile(identity).enabled
    with pytest.raises((ValueError, OSError)):
        store.set_enabled(identity, True)
    assert not EngineProfileStore(tmp_path / "library").snapshot().profile(identity).enabled

    if fault == "extra":
        asset.unlink()
    else:
        asset.write_bytes(original[asset])
    store.set_enabled(identity, True)
    reopened = EngineProfileStore(tmp_path / "library")
    recovered = omni.OmniVoiceEngine(reopened, reopened.snapshot().profile(identity))
    assert registry.voices(refresh=True) == listed
    assert not registry.notices
    assert recovered.voices() == listed
    assert recovered.cache_identity(recovered.voice_id) == before
    assert {p: p.read_bytes() for p in private} == original
    assert source.read_bytes() == source_bytes
    assert not list(tmp_path.glob(".omnivoice-render-*"))


def test_configured_registry_disable_remove_and_restore_exact_voice(
        local_registration, tmp_path, monkeypatch):
    """Exercise the ordinary registry factory, not only direct adapter construction."""
    from carr_library.audio import engines
    from carr_library.runtime_settings import configured_voice_registry

    _, engine, source, manifest = local_registration
    library = tmp_path / "library"
    store = EngineProfileStore(library)
    monkeypatch.setattr(engines, "default_registry",
                        lambda **kwargs: engines.VoiceRegistry())
    old = configured_voice_registry(library)
    voice = engine.voice_id
    expected = next(row for row in old.voices(refresh=True) if row.id == voice)
    identity = old.cache_identity(voice)
    owned = {p: p.read_bytes() for p in manifest.parent.iterdir()}
    source_bytes = source.read_bytes()
    calls = []

    def synthetic_worker(command, *, data, cwd, output, **kwargs):
        assert (cwd / "sample.wav").read_bytes() == owned[manifest.parent / "sample.wav"]
        assert (cwd / "sample.txt").read_bytes() == owned[manifest.parent / "sample.txt"]
        calls.append((command[-3], data.decode("utf-8")))
        write_pcm(output, RATE)

    monkeypatch.setattr(omni, "_run", synthetic_worker)
    store.set_enabled(engine.profile_id, False)
    disabled = configured_voice_registry(library)
    assert not any(row.id == voice for row in disabled.voices(refresh=True))
    for registry in (old, disabled):
        with pytest.raises((ModelManifestError, engines.EngineUnavailable)):
            registry.cache_identity(voice)
        with pytest.raises((ModelManifestError, engines.EngineUnavailable)):
            registry.synthesize("今日は。", tmp_path / "disabled.wav",
                                voice=voice, language="ja")
    assert not calls and not (tmp_path / "disabled.wav").exists()

    store.set_enabled(engine.profile_id, True)
    assert old.cache_identity(voice) == identity
    store.remove(engine.profile_id)
    assert not any(row.id == voice for row in configured_voice_registry(library).voices(refresh=True))
    assert {p: p.read_bytes() for p in manifest.parent.iterdir()} == owned

    restored = store.register(manifest, expected_sha256=sha256(owned[manifest]).hexdigest())
    assert restored.id == engine.profile_id
    fresh = configured_voice_registry(library)
    assert next(row for row in fresh.voices(refresh=True) if row.id == voice) == expected
    assert fresh.cache_identity(voice) == identity
    for language, text in (("ja", "今日は。"), ("pl", "Dzień dobry.")):
        target = tmp_path / (language + "-restored.wav")
        fresh.synthesize(text, target, voice=voice, language=language)
        assert measure_peak(target)["frames"] == RATE
    assert calls == [("ja", "今日は。"), ("pl", "Dzień dobry.")]
    assert {p: p.read_bytes() for p in manifest.parent.iterdir()} == owned
    assert source.read_bytes() == source_bytes
    assert not list(tmp_path.glob(".omnivoice-render-*"))

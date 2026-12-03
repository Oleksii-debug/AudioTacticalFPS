"""Explicit CPU-profile integration over real profile files and owned CPython.

The runtime admission seam is synthetic and does not load a model or DLL. Its
independent host/inventory checks are covered by the CPU-runtime suite. These
cases execute the existing worker owner, profile registry and output publication.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


REFERENCE = "Authorized synthetic reference."
CHILD = r'''
from hashlib import sha256
from pathlib import Path
import sys
import wave
binding, expected, models, native, device, language, slots, output = sys.argv[1:]
assert sys.flags.isolated == 1 and sys.flags.dont_write_bytecode == 1 and sys.flags.utf8_mode == 1
assert sha256(Path(binding).read_bytes()).hexdigest() == expected
assert Path(models).is_dir() and Path(native).is_dir()
assert device == 'CPU' and slots == '1' and language in ('en', 'uk')
assert Path('sample.txt').read_text(encoding='utf-8') == 'Authorized synthetic reference.'
message = sys.stdin.buffer.read(1601).decode('utf-8')
assert message in ('Привіт, світе 🌍.', 'Hello, world.')
with wave.open(output, 'wb') as audio:
    audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
    audio.writeframes(b'\x11\x12' * 24000)
'''


def write_reference(path):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\x11\x12' * 3 * 24000)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root, library = tmp_path / "CPU рушій", tmp_path / "library"
    root.mkdir()
    library.mkdir()
    payloads = {
        "binding/unified_model.py": b"# synthetic admitted binding; never executed\n",
        "catalog/omnivoice_languages.tsv": b"language_id\tlanguage_name\nen\tEnglish\nuk\tUkrainian\n",
        "models/model-marker.bin": b"synthetic model marker",
        "native/native-marker.bin": b"synthetic native marker",
    }
    for name, raw in payloads.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    raw = json.dumps({"synthetic_profile_seam": 1,
                      "files": {name: sha256(value).hexdigest() for name, value in payloads.items()}},
                     sort_keys=True).encode("utf-8") + b"\n"
    (root / "companion-manifest.json").write_bytes(raw)
    checksum = sha256(raw).hexdigest()
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset((checksum,)))
    interpreter = Path(sys.executable).resolve()
    interpreter_sha = sha256(interpreter.read_bytes()).hexdigest()
    state = {"held": 0, "calls": []}

    @contextmanager
    def admitted(selected, *, expected_manifest_sha256=None, cancelled=lambda: False):
        if cancelled():
            raise InterruptedError("Synthetic runtime admission cancelled.")
        selected = Path(selected).resolve()
        observed = sha256((selected / "companion-manifest.json").read_bytes()).hexdigest()
        qualified = cpu.require_qualified(expected_manifest_sha256 or observed)
        if observed != qualified:
            raise ModelManifestError("Synthetic root differs from the selected qualified manifest.")
        for name, value in payloads.items():
            if (selected / name).read_bytes() != value:
                raise ModelManifestError("Synthetic runtime input changed.")
        state["calls"].append((selected, expected_manifest_sha256))
        state["held"] += 1
        try:
            with (selected / "catalog/omnivoice_languages.tsv").open("rb") as catalog:
                languages = omni._catalog(catalog)
            yield {"root": selected, "python": interpreter, "interpreter_sha256": interpreter_sha,
                   "languages": languages, "binding": selected / "binding/unified_model.py",
                   "binding_sha256": sha256(payloads["binding/unified_model.py"]).hexdigest(),
                   "models": selected / "models", "native": selected / "native",
                   "manifest_sha256": qualified, "profile": cpu.PROFILE_ID}
        finally:
            state["held"] -= 1

    monkeypatch.setattr(cpu, "admitted_runtime", admitted)
    wav = tmp_path / "reference.wav"
    write_reference(wav)
    manifest = omni.prepare_cpu_profile(wav, REFERENCE, root, tmp_path / "profile",
        name="Synthetic named voice", languages=("en", "uk"), authorized=True)
    store = EngineProfileStore(library)
    registration = store.register(manifest)
    return SimpleNamespace(root=root, library=library, manifest=manifest, checksum=checksum,
        state=state, wav=wav, store=store, registration=registration,
        registry=configured_voice_registry(library), voice="local-" + registration.id + ":voice",
        interpreter_sha=interpreter_sha)


def test_explicit_cpu_profile_is_bound_to_the_qualified_whole_runtime(prepared):
    p = prepared
    manifest = LocalModelManifest.load(p.manifest, engine=omni.ENGINE)
    assert manifest.verify(require_complete=True)["files"] == 2
    assert manifest.settings["profile_format"] == 3
    assert manifest.settings["runtime_profile"] == cpu.PROFILE_ID
    assert manifest.settings["runtime_manifest_sha256"] == p.checksum
    assert manifest.settings["runtime"] == cpu.runtime_identity(p.checksum)
    assert manifest.settings["device"] == "CPU"
    assert manifest.settings["interpreter_sha256"] == p.interpreter_sha
    assert p.state["held"] == 0
    identity = p.registry.cache_identity(p.voice)
    assert identity["adapter"] == "kx47-omnivoice-cpu-1"
    assert str(p.root) not in str(identity) and REFERENCE not in str(identity)
    assert p.state["calls"][-1] == (p.root.resolve(), p.checksum)


@pytest.mark.parametrize("message,language", [("Привіт, світе 🌍.", "uk"), ("Hello, world.", "en")])
def test_cpu_profile_routes_utf8_to_the_real_owned_child_and_publishes_pcm(prepared, tmp_path, monkeypatch, message, language):
    p = prepared
    monkeypatch.setattr(omni, "_WORKER", CHILD)  # harmless worker, not inference evidence
    original_run = omni._run
    calls = []

    def observed(*args, **kwargs):
        assert p.state["held"] == 1
        result = original_run(*args, **kwargs)
        assert p.state["held"] == 1
        calls.append(True)
        return result

    monkeypatch.setattr(omni, "_run", observed)
    destination = tmp_path / (language + ".wav")
    assert p.registry.synthesize(message, destination, voice=p.voice, language=language) == destination
    with wave.open(str(destination), "rb") as audio:
        assert (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) == (24000, 1, 2, 24000)
        assert any(audio.readframes(24000))
    assert calls == [True] and p.state["held"] == 0
    assert not list(tmp_path.glob(".omnivoice-render-*"))
    assert (p.manifest.parent / "sample.txt").read_text(encoding="utf-8") == REFERENCE


def test_a_cpu_profile_never_uses_the_legacy_asset_set_or_legacy_interpreter(prepared, tmp_path, monkeypatch):
    p = prepared

    def legacy_forbidden(*args, **kwargs):
        raise AssertionError("Explicit CPU profiles cannot fall back to legacy assets.")

    monkeypatch.setattr(omni, "_runtime", legacy_forbidden)
    p.registry.cache_identity(p.voice)
    monkeypatch.setattr(omni, "_WORKER", CHILD)
    p.registry.synthesize("Hello, world.", tmp_path / "cpu.wav", voice=p.voice, language="en")
    assert p.state["held"] == 0


def test_an_unqualified_cpu_runtime_is_refused_before_any_legacy_or_native_launch(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset())
    called = []

    def forbidden(*args, **kwargs):
        called.append(True)
        raise AssertionError("An unqualified profile must not launch.")

    monkeypatch.setattr(omni, "_run", forbidden)
    with pytest.raises((ValueError, RuntimeError)):
        p.registry.synthesize("Hello, world.", tmp_path / "refused.wav", voice=p.voice, language="en")
    assert not called and not (tmp_path / "refused.wav").exists()
    assert p.state["held"] == 0


@pytest.mark.parametrize("change", ["runtime", "profile", "manifest", "device", "interpreter"])
def test_cpu_profile_settings_cannot_change_the_selected_runtime(prepared, tmp_path, change):
    p = prepared
    raw = json.loads(p.manifest.read_text(encoding="utf-8"))
    fields = {"runtime": "runtime", "profile": "runtime_profile", "manifest": "runtime_manifest_sha256",
              "device": "device", "interpreter": "interpreter_sha256"}
    raw["settings"][fields[change]] = "Vulkan0" if change == "device" else "0" * 64
    raw["revision"] = omni.digest({"files": raw["files"], "settings": raw["settings"]})
    path = tmp_path / "mutated-profile"
    shutil.copytree(p.manifest.parent, path)
    (path / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
    manifest = LocalModelManifest.load(path / "manifest.json", engine=omni.ENGINE)
    with pytest.raises((ValueError, RuntimeError)):
        omni.profile_parameters(manifest)
        with omni._profile_runtime(manifest.settings, lambda: False):
            pytest.fail("Changed CPU runtime settings must be refused")
    assert p.state["held"] == 0


def test_changed_cpu_runtime_bytes_are_rejected_when_the_registered_voice_is_used(prepared):
    p = prepared
    (p.root / "binding/unified_model.py").write_bytes(b"changed")
    with pytest.raises(ModelManifestError, match="input changed"):
        p.registry.cache_identity(p.voice)
    assert p.state["held"] == 0


def test_explicit_cpu_profile_is_portable_between_exact_runtime_copies(prepared, tmp_path):
    p = prepared
    moved = shutil.copytree(p.root, tmp_path / "moved-runtime")
    manifest = omni.prepare_cpu_profile(p.wav, REFERENCE, moved, tmp_path / "moved-profile",
        name="Synthetic named voice", languages=("uk", "en"), authorized=True)
    replacement = p.store.register(manifest)
    assert replacement.id == p.registration.id
    assert replacement.manifest_path == str(manifest)
    assert configured_voice_registry(p.library).cache_identity(p.voice)["local_profile_id"] == replacement.id
    assert p.state["held"] == 0


@pytest.mark.parametrize("device", ["Vulkan0", "Vulkan1"])
def test_cpu_profile_rejects_a_gpu_selection_before_creating_a_profile(prepared, tmp_path, device):
    p = prepared
    target = tmp_path / "wrong-device"
    with pytest.raises(ValueError, match="CPU"):
        omni.prepare_profile(p.wav, REFERENCE, p.root, target, name="Voice",
            languages=("uk",), device=device, authorized=True, runtime_profile=cpu.PROFILE_ID)
    assert not target.exists() and p.state["held"] == 0


def test_cpu_enrollment_requires_reference_permission_before_runtime_admission(prepared, tmp_path):
    p = prepared
    count = len(p.state["calls"])
    with pytest.raises(PermissionError):
        omni.prepare_cpu_profile(p.wav, REFERENCE, p.root, tmp_path / "unauthorized",
            name="Voice", languages=("uk",), authorized=False)
    assert len(p.state["calls"]) == count and not (tmp_path / "unauthorized").exists()


def test_default_registration_still_requires_the_original_legacy_runtime(prepared, tmp_path):
    p = prepared
    with pytest.raises((OSError, ValueError)):
        omni.prepare_profile(p.wav, REFERENCE, p.root, tmp_path / "legacy",
            name="Voice", languages=("uk",), device="CPU", authorized=True)
    assert not (tmp_path / "legacy").exists()



@pytest.mark.parametrize("version", [2, 3])
def test_registration_and_review_use_the_explicit_profile_runtime(prepared, tmp_path, monkeypatch, version):
    """Real registry operations retain their selected synthetic admission route."""
    p = prepared
    folder = shutil.copytree(p.manifest.parent, tmp_path / ("registered-v" + str(version)))
    raw = json.loads(p.manifest.read_text(encoding="utf-8"))
    if version == 2:
        raw["settings"]["profile_format"] = 2
        raw["settings"].pop("runtime_profile")
        raw["settings"].pop("runtime_manifest_sha256")
        raw["settings"]["runtime"] = omni.digest(omni._ASSETS)
    raw["revision"] = omni.digest({"files": raw["files"], "settings": raw["settings"]})
    path = folder / "manifest.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    manifest = LocalModelManifest.load(path, engine=omni.ENGINE)
    calls = []
    original_cpu = cpu.admitted_runtime

    @contextmanager
    def cpu_admission(root, *, expected_manifest_sha256=None, cancelled=lambda: False):
        calls.append(("cpu", Path(root).resolve(), expected_manifest_sha256))
        assert version == 3, "A legacy profile must retain legacy runtime admission."
        with original_cpu(root, expected_manifest_sha256=expected_manifest_sha256,
                          cancelled=cancelled) as admitted:
            yield admitted

    @contextmanager
    def legacy_admission(root, cancelled, *, interpreter_sha=None):
        calls.append(("legacy", Path(root).resolve(), interpreter_sha))
        assert version == 2, "An explicit CPU profile cannot use legacy runtime admission."
        assert not cancelled() and interpreter_sha == p.interpreter_sha
        # Declared inert legacy seam: profile files and registry remain real.
        yield Path(root).resolve(), Path(sys.executable).resolve(), p.interpreter_sha, {"en", "uk"}

    monkeypatch.setattr(cpu, "admitted_runtime", cpu_admission)
    monkeypatch.setattr(omni, "_runtime", legacy_admission)
    library = tmp_path / ("registry-v" + str(version))
    library.mkdir()
    store = EngineProfileStore(library)
    registered = store.register(path, expected_sha256=manifest.manifest_sha256)
    reviewed = store.review(registered.id)
    expected = ("cpu", p.root.resolve(), p.checksum) if version == 3 else (
        "legacy", p.root.resolve(), p.interpreter_sha)
    assert calls == [expected, expected]
    assert reviewed.manifest.manifest_sha256 == manifest.manifest_sha256
    assert registered.manifest_path == str(manifest.path)
    expected_id = sha256(("kx47-omnivoice-profile:" + omni.portable_binding(manifest)).encode("ascii")).hexdigest()[:32]
    assert registered.id == expected_id and registered.enabled is True
    assert p.state["held"] == 0

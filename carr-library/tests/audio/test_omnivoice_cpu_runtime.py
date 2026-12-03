"""Actual held files and installed-host binding; no native/model execution claim."""
from hashlib import sha256
import os

import pytest

from carr_library import installed_setup
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.audio.models import digest
from carr_library.installation_lease import installation_lease
from tests.test_local_companion_host import installation, companion, put, seal


def test_original_assets_remain_distinct_from_the_new_cpu_library():
    from carr_library.audio import kx47_omnivoice as legacy
    mapping = {
        cpu.BINDING: legacy._SCRIPT, cpu.CATALOG: legacy._CATALOG,
        "native/libc++.dll": legacy._NATIVE + "/libc++.dll",
        "native/libunwind.dll": legacy._NATIVE + "/libunwind.dll",
        cpu.MODELS[0]: legacy._MODELS + "/omnivoice-base-Q4_K_M.gguf",
        cpu.MODELS[1]: legacy._MODELS + "/omnivoice-tokenizer-Q4_K_M.gguf",
    }
    assert cpu.ORIGINAL_ASSETS == {name: legacy._ASSETS[old] for name, old in mapping.items()}
    assert cpu.NATIVE_DLL not in cpu.ORIGINAL_ASSETS
    assert legacy._ASSETS[legacy._NATIVE + "/libomnivoice.dll"] == (
        "2af9aac5a9047904ca2917724133917e75739dfcfdea5cb7d6a908f8b338abc9")


@pytest.fixture
def package(tmp_path, installation, monkeypatch):
    value = companion(tmp_path, installation, "voice-cpu")
    originals = {
        cpu.BINDING: b"raise AssertionError('binding must remain inert during admission')\n",
        cpu.CATALOG: "language_id\tlanguage_name\nen\tEnglish\nuk\tУкраїнська\n".encode("utf-8"),
        "native/libc++.dll": b"original synthetic libc++, never executed",
        "native/libunwind.dll": b"original synthetic unwind, never executed",
        cpu.MODELS[0]: b"original synthetic base GGUF, never loaded",
        cpu.MODELS[1]: b"original synthetic tokenizer GGUF, never loaded",
    }
    pins = {name: put(value.root, name, raw) for name, raw in originals.items()}
    monkeypatch.setattr(cpu, "ORIGINAL_ASSETS", pins)
    value.manifest["files"].update(pins)
    value.manifest["files"][cpu.NATIVE_DLL] = put(
        value.root, cpu.NATIVE_DLL, b"MZ synthetic newly built CPU library, never loaded")
    monkeypatch.setattr(cpu, "NATIVE_DLL_SHA256", value.manifest["files"][cpu.NATIVE_DLL])
    derivative_pins = {
        name: put(value.root, name, ("Synthetic derivative provenance, never native evidence: " + name).encode("utf-8"))
        for name in cpu.DERIVATIVE_FILES
    }
    monkeypatch.setattr(cpu, "DERIVATIVE_FILES", derivative_pins)
    value.manifest["files"].update(derivative_pins)
    value.manifest["files"]["notices/qualification-scope.txt"] = put(
        value.root, "notices/qualification-scope.txt", b"Synthetic fixture only; not native evidence.\n")
    value.manifest.update({
        "schema": cpu.SCHEMA, "profile": cpu.PROFILE_ID,
        "python_archive_sha256": cpu.PYTHON_ARCHIVE_SHA256,
        "source_commit": cpu.SOURCE_COMMIT, "ggml_commit": cpu.GGML_COMMIT,
        "device": "CPU", "abi_version": 4,
    })
    def qualify_fixture():
        value.checksum = seal(value.root / cpu.MANIFEST, value.manifest)
        monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset((value.checksum,)))
        return value.checksum
    value.qualify_fixture = qualify_fixture
    qualify_fixture()
    value.installation = installation
    return value


def test_complete_runtime_admission_holds_originals_and_the_actual_installed_lease(package):
    value = package
    before = {path: path.read_bytes() for path in value.root.rglob("*") if path.is_file()}
    with cpu.admitted_runtime(value.root, expected_manifest_sha256=value.checksum) as report:
        assert set(report) == {"root", "python", "interpreter_sha256", "languages", "binding",
                               "binding_sha256", "models", "native", "manifest_sha256", "profile"}
        assert report["root"] == value.root and report["profile"] == cpu.PROFILE_ID
        assert report["python"] == value.root / "runtime/python.exe"
        assert report["interpreter_sha256"] == value.manifest["files"]["runtime/python.exe"]
        assert report["binding"] == value.root / cpu.BINDING
        assert report["binding_sha256"] == cpu.ORIGINAL_ASSETS[cpu.BINDING]
        assert report["models"] == value.root / "models" and report["native"] == value.root / "native"
        assert report["languages"] == frozenset(("en", "uk"))
        assert report["manifest_sha256"] == value.checksum
        with pytest.raises(RuntimeError, match="Close Resonance"):
            with installation_lease(value.installation.root.parent, exclusive=True):
                pytest.fail("Maintenance overlapped an admitted CPU runtime.")
    assert {path: path.read_bytes() for path in before} == before
    with installation_lease(value.installation.root.parent, exclusive=True):
        pass


def test_an_observed_manifest_is_only_usable_when_it_is_independently_qualified(package):
    with cpu.admitted_runtime(package.root) as report:
        assert report["manifest_sha256"] == package.checksum
    assert cpu.runtime_identity(package.checksum) == digest({
        "schema": cpu.SCHEMA, "profile": cpu.PROFILE_ID, "manifest_sha256": package.checksum})


@pytest.mark.parametrize("checksum", [None, "", "A" * 64, "a" * 63, "b" * 64, True])
def test_unqualified_identity_cannot_become_a_runtime_profile(package, checksum):
    with pytest.raises(ModelManifestError, match="qualified"):
        cpu.require_qualified(checksum)
    with pytest.raises(ModelManifestError, match="qualified"):
        cpu.runtime_identity(checksum)


def test_empty_qualification_allowlist_rejects_before_host_admission(package, monkeypatch):
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset())
    def forbidden(*args, **kwargs):
        pytest.fail("An unqualified CPU package reached the installed host.")
    monkeypatch.setattr(cpu.host, "admitted_companion_host", forbidden)
    with pytest.raises(ModelManifestError, match="qualified"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("The unqualified package was admitted.")


def test_another_known_pin_cannot_replace_the_selected_complete_manifest(package, monkeypatch):
    other = "d" * 64
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset((package.checksum, other)))
    with pytest.raises(ModelManifestError, match="differs"):
        with cpu.admitted_runtime(package.root, expected_manifest_sha256=other):
            pytest.fail("The wrong selected package was admitted.")


@pytest.mark.parametrize("field,value", [
    ("schema", "resonance-qwen-companion/1"), ("profile", "legacy"),
    ("python_archive_sha256", "0" * 64), ("source_commit", "a" * 40),
    ("ggml_commit", "b" * 40), ("device", "Vulkan0"), ("abi_version", 3),
    ("abi_version", 4.0), ("abi_version", True), ("unexpected", "not admitted"),
])
def test_exact_cpu_profile_fields_remain_required_even_for_a_fixture_pin(package, field, value):
    package.manifest[field] = value
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="CPU ABI4"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("A different CPU profile was admitted.")


@pytest.mark.parametrize("name", [
    cpu.BINDING, cpu.CATALOG, "native/libc++.dll", "native/libunwind.dll",
    cpu.MODELS[0], cpu.MODELS[1],
])
def test_independent_original_asset_pins_survive_a_rehashed_fixture_manifest(package, name):
    package.manifest["files"][name] = put(package.root, name, b"rewritten original")
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="original"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("A changed original asset was admitted.")


def test_new_native_library_must_match_the_qualified_whole_manifest(package):
    (package.root / cpu.NATIVE_DLL).write_bytes(b"changed new CPU binary")
    with pytest.raises(ValueError, match="differs"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("Changed native bytes were admitted.")


def test_rehashing_the_new_cpu_library_does_not_extend_the_independent_allowlist(package):
    package.manifest["files"][cpu.NATIVE_DLL] = put(package.root, cpu.NATIVE_DLL, b"different CPU binary")
    new_pin = seal(package.root / cpu.MANIFEST, package.manifest)
    assert new_pin != package.checksum
    with pytest.raises(ModelManifestError, match="qualified"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("A self-declared replacement was admitted.")


@pytest.mark.parametrize("name", [cpu.NATIVE_DLL, "runtime/Lib/site-packages/numpy/__init__.py",
                                 "notices/qualification-scope.txt"])
def test_native_numpy_and_notices_are_mandatory_in_the_complete_profile(package, name):
    (package.root / name).unlink()
    del package.manifest["files"][name]
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="required"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("An incomplete CPU companion was admitted.")


@pytest.mark.parametrize("name", ["binding/other.py", "catalog/other.tsv",
                                 "models/other.gguf", "native/other.dll"])
def test_fixed_component_subtrees_reject_extra_files_even_in_a_fixture_pin(package, name):
    package.manifest["files"][name] = put(package.root, name, b"unrelated component")
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="unexpected"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("An unexpected component was admitted.")


@pytest.mark.parametrize("name", [".no-manifest", "unlisted.py", "runtime/unlisted.py"])
def test_inverse_inventory_has_no_unlisted_filename_exception(package, name):
    put(package.root, name, b"unlisted input")
    with pytest.raises(ModelManifestError, match="inventory"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("An unlisted payload was admitted.")


@pytest.mark.parametrize("name", [cpu.MANIFEST, cpu.BINDING, cpu.MODELS[0]])
def test_actual_hardlinks_cannot_alias_admitted_runtime_inputs(package, tmp_path, name):
    os.link(package.root / name, tmp_path / "another-owner")
    with pytest.raises(ValueError):
        with cpu.admitted_runtime(package.root):
            pytest.fail("An aliased input was admitted.")


def test_same_profile_cannot_use_a_different_running_python_host(package):
    name = "runtime/Lib/os.py"
    package.manifest["files"][name] = put(package.root, name, b"rewritten standard library")
    package.qualify_fixture()
    with pytest.raises(ValueError, match="standard library"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("An unrelated stdlib was admitted.")


def test_source_checkout_cannot_authorize_the_external_voice_interpreter(package, monkeypatch, tmp_path):
    monkeypatch.setattr(installed_setup, "__file__", str(tmp_path / "source/installed_setup.py"))
    with pytest.raises(installed_setup.SetupUnavailable):
        with cpu.admitted_runtime(package.root):
            pytest.fail("Source imports replaced installed-host authority.")


def test_complete_inventory_is_checked_again_after_use(package):
    with pytest.raises(ModelManifestError, match="inventory"):
        with cpu.admitted_runtime(package.root):
            put(package.root, "unexpected-after-admission", b"must not be silently accepted")
    with installation_lease(package.installation.root.parent, exclusive=True):
        pass


def test_held_model_bytes_are_immutable_or_detected_during_the_context(package):
    path = package.root / cpu.MODELS[0]
    if os.name == "nt":
        with cpu.admitted_runtime(package.root):
            with pytest.raises(PermissionError):
                path.write_bytes(b"changed while held")
    else:
        with pytest.raises(RuntimeError, match="changed"):
            with cpu.admitted_runtime(package.root):
                path.write_bytes(b"changed while held")


def test_cancellation_after_admission_releases_every_retained_reader_and_lease(package):
    stopped = []
    with pytest.raises(InterruptedError):
        with cpu.admitted_runtime(package.root, cancelled=lambda: bool(stopped)):
            stopped.append(True)
    with installation_lease(package.installation.root.parent, exclusive=True):
        pass
    # The immutable reader no longer holds the file against normal replacement.
    target = package.root / cpu.BINDING
    target.write_bytes(b"post-cancellation owner change")


def test_final_inventory_refusal_cannot_replace_an_existing_worker_failure(package):
    original = InterruptedError("actual owned speech operation cancelled")
    with pytest.raises(InterruptedError) as caught:
        with cpu.admitted_runtime(package.root):
            put(package.root, "unlisted-after-worker-failure", b"retain diagnostic input")
            raise original
    assert caught.value is original
    assert any("final verification also failed" in note for note in original.__notes__)
    assert (package.root / "unlisted-after-worker-failure").read_bytes() == b"retain diagnostic input"
    with installation_lease(package.installation.root.parent, exclusive=True):
        pass


def test_payload_budget_is_checked_before_reading_additional_assets(package, monkeypatch):
    monkeypatch.setattr(cpu, "MAX_TOTAL_BYTES", 1)
    with pytest.raises(ValueError, match="byte allowance"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("The payload budget was exceeded.")


@pytest.mark.parametrize("name", [
    cpu.NATIVE_DLL, "provenance/original-native-qualification.json",
    "provenance/native-recovery/ggml-const-load.patch",
    next(name for name in cpu.DERIVATIVE_FILES if "/notices/" in name),
])
def test_rehashed_fixture_cannot_replace_independently_pinned_derivative_or_notice(package, name):
    package.manifest["files"][name] = put(package.root, name, b"caller replacement")
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="derivative provenance"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("A rewritten derivative input was admitted through a rehashed fixture.")


def test_original_native_receipt_cannot_be_omitted_from_a_resealed_candidate(package):
    name = "provenance/original-native-qualification.json"
    (package.root / name).unlink()
    del package.manifest["files"][name]
    package.qualify_fixture()
    with pytest.raises(ModelManifestError, match="derivative provenance"):
        with cpu.admitted_runtime(package.root):
            pytest.fail("A companion with missing original native evidence was admitted.")

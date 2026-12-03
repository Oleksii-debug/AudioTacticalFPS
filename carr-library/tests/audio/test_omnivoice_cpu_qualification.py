"""Real small-file/owned-child contracts for a candidate-only native qualifier.

No model or native library runs here. The reused CPU package fixture supplies
explicit inert original pins while retaining the real installed-host, lease,
held-reader, inverse-inventory and publication-independent admission checks.
"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import engines, kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.installation_lease import installation_lease
from tests.audio.test_omnivoice_cpu_runtime import package
from tests.test_local_companion_host import installation, put, seal

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "omnivoice_cpu_candidate_contract", ROOT / "scripts/windows_omnivoice_cpu_qualification.py")
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)
NATIVE_RECORD = PROBE.native_input_record()
DLL_SHA = NATIVE_RECORD["files"][cpu.NATIVE_DLL]["sha256"]
REFERENCE_SHA = NATIVE_RECORD["native_receipt"]["reference_sha256"]


def prior_receipt():
    # This is a metadata validation fixture, never a raw native qualification.
    # qualify() separately requires the independently retained receipt byte hash.
    inventory = deepcopy(NATIVE_RECORD["files"])
    derivative = deepcopy(NATIVE_RECORD["source_derivative"])
    derivative["product_admission"] = "NOT_ADMITTED"
    return {
        "schema": PROBE.NATIVE_SCHEMA, "status": "PASS", "native_windows": "PASS",
        "application_commit": PROBE.NATIVE_PRODUCT, "upstream_commit": cpu.SOURCE_COMMIT,
        "ggml_commit": cpu.GGML_COMMIT, "profile": PROBE.NATIVE_PROFILE,
        "product_admission": "NOT_ADMITTED", "owner_voice_quality": "NOT_RUN",
        "human_listening": "NOT_RUN", "original_adapter_modified": False,
        "reference_provenance": "SYNTHETIC_WINDOWS_SAPI_NOT_OWNER_RECORDING",
        "same_synthetic_reference": True, "reference_sha256": REFERENCE_SHA,
        "abi_version": 4, "actual_model_inferences": 2, "catalog_is_quality": False,
        "complete_candidate_unchanged": True, "original_model_inputs_unchanged": True,
        "loaded_version": cpu.SOURCE_COMMIT[:7] + "-synthetic-receipt-contract",
        "candidate_files": inventory, "source_derivative": derivative,
        "results": [
            {"language": language, "frames": 24000, "sample_rate": 24000, "peak": 0.2,
             "rms": 0.1, "format": "IEEE_FLOAT32_PRESERVED_WITHOUT_GAIN_OR_CLIPPING",
             "sha256": ("d" if language == "en" else "e") * 64}
            for language in ("en", "uk")
        ],
    }


def validate(value):
    return PROBE.validate_native_receipt(value, dll_sha256=DLL_SHA, reference_sha256=REFERENCE_SHA)


def test_prior_native_receipt_is_retained_as_a_separate_nonproduct_scope():
    value = prior_receipt()
    before = deepcopy(value)
    original = cpu.QUALIFIED_MANIFESTS
    result = validate(value)
    assert result["native_receipt_scope"] == "C_ABI_ONLY_NOT_PRODUCT_ADMISSION"
    assert result["native_dll_sha256"] == DLL_SHA
    assert value == before and cpu.QUALIFIED_MANIFESTS is original


@pytest.mark.parametrize("field,value", [
    ("schema", "invented"), ("status", "FAIL"), ("native_windows", "NOT_RUN"),
    ("application_commit", "a" * 40), ("upstream_commit", "a" * 40),
    ("ggml_commit", "b" * 40), ("profile", "another-cpu"),
    ("abi_version", 4.0), ("abi_version", True), ("actual_model_inferences", True),
    ("actual_model_inferences", 1), ("same_synthetic_reference", False),
    ("original_adapter_modified", True), ("complete_candidate_unchanged", False),
    ("original_model_inputs_unchanged", False), ("product_admission", "PASS"),
    ("human_listening", "PASS"), ("owner_voice_quality", "PASS"),
    ("reference_provenance", "OWNER_RECORDING"), ("reference_sha256", "c" * 64),
    ("loaded_version", "a-different-build"),
])
def test_recovery_receipt_cannot_change_sources_scope_or_actual_evidence(field, value):
    record = prior_receipt()
    record[field] = value
    with pytest.raises(ValueError):
        validate(record)


@pytest.mark.parametrize("change", ["dll", "support", "path", "bytes", "missing-lock", "row-extra"])
def test_native_receipt_requires_complete_exact_original_candidate_rows(change):
    record = prior_receipt()
    files = record["candidate_files"]
    if change == "dll":
        files[cpu.NATIVE_DLL]["sha256"] = "f" * 64
    elif change == "support":
        files["native/libc++.dll"]["sha256"] = "f" * 64
    elif change == "path":
        files["../outside"] = files.pop("native-inputs.json")
    elif change == "bytes":
        files[cpu.NATIVE_DLL]["bytes"] = True
    elif change == "missing-lock":
        del files["native-inputs.json"]
    else:
        files[cpu.NATIVE_DLL]["unexpected"] = 1
    with pytest.raises(ValueError):
        validate(record)


@pytest.mark.parametrize("change", ["missing", "duplicate", "silence", "nan", "format", "frames", "hash"])
def test_prior_receipt_requires_two_real_bilingual_signal_results(change):
    record = prior_receipt()
    if change == "missing":
        record["results"].pop()
    elif change == "duplicate":
        record["results"][1]["language"] = "en"
    else:
        field, value = {
            "silence": ("rms", 0), "nan": ("peak", float("nan")),
            "format": ("format", "PCM16"), "frames": ("frames", True),
            "hash": ("sha256", "not-a-hash"),
        }[change]
        record["results"][0][field] = value
    with pytest.raises(ValueError):
        validate(record)


def test_candidate_admission_holds_real_host_files_without_extending_product_authority(package, monkeypatch):
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset())
    native_sha = package.manifest["files"][cpu.NATIVE_DLL]
    before = {path: path.read_bytes() for path in package.root.rglob("*") if path.is_file()}
    with PROBE.admitted_candidate(package.root, package.checksum, native_sha) as admitted:
        assert admitted["manifest_sha256"] == package.checksum
        assert admitted["binding_sha256"] == cpu.ORIGINAL_ASSETS[cpu.BINDING]
        assert admitted["python"] == package.root / "runtime/python.exe"
        assert admitted["languages"] == ["en", "uk"]
        assert admitted["file_count"] == len(package.manifest["files"])
        with pytest.raises(ModelManifestError, match="qualified"):
            cpu.require_qualified(package.checksum)
        with pytest.raises(RuntimeError, match="Close Resonance"):
            with installation_lease(package.installation.root.parent, exclusive=True):
                pytest.fail("The real installed-host lease was not held.")
    assert {path: path.read_bytes() for path in before} == before
    assert cpu.QUALIFIED_MANIFESTS == frozenset()
    with installation_lease(package.installation.root.parent, exclusive=True):
        pass


@pytest.mark.parametrize("change", ["manifest", "native-pin", "stdlib", "original", "extra"])
def test_candidate_boundary_still_rejects_rewritten_or_incomplete_inputs(package, monkeypatch, change):
    monkeypatch.setattr(cpu, "QUALIFIED_MANIFESTS", frozenset())
    expected, native_sha = package.checksum, package.manifest["files"][cpu.NATIVE_DLL]
    if change == "manifest":
        expected = "0" * 64
    elif change == "native-pin":
        native_sha = "0" * 64
    elif change in ("stdlib", "original"):
        name = "runtime/Lib/os.py" if change == "stdlib" else cpu.BINDING
        package.manifest["files"][name] = put(package.root, name, b"unreviewed replacement")
        expected = seal(package.root / cpu.MANIFEST, package.manifest)
    else:
        put(package.root, "unexpected.py", b"not admitted")
    with pytest.raises((ValueError, RuntimeError)):
        with PROBE.admitted_candidate(package.root, expected, native_sha):
            pytest.fail("A changed candidate became admissible.")
    assert cpu.QUALIFIED_MANIFESTS == frozenset()


@pytest.mark.parametrize("language", ["en", "uk"])
def test_worker_arguments_use_exact_original_source_cpu_and_utf8(package, language):
    admitted = {"python": package.root / "runtime/python.exe",
                "binding": package.root / cpu.BINDING, "binding_sha256": cpu.ORIGINAL_ASSETS[cpu.BINDING],
                "models": package.root / "models", "native": package.root / "native"}
    output = package.root.parent / "private-evidence.wav"
    command = PROBE.worker_command(admitted, language, output)
    assert command[:6] == [admitted["python"], "-I", "-B", "-X", "utf8", "-c"]
    assert command[6] is omni._WORKER
    assert command[7:] == [admitted["binding"], admitted["binding_sha256"], admitted["models"],
                           admitted["native"], "CPU", language, "1", output]


def wav(path, *, channels=1, width=2, rate=24000, payload=b"\x11\x12" * 240):
    with wave.open(str(path), "wb") as audio:
        audio.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        audio.writeframes(payload)


def test_actual_pcm_output_requires_exact_original_worker_geometry_and_nonzero_bytes(tmp_path):
    path = tmp_path / "actual small PCM.wav"
    wav(path)
    before = path.read_bytes()
    result = PROBE.pcm_receipt(path)
    assert result["frames"] == 240 and result["sample_rate"] == 24000
    assert result["channels"] == 1 and result["sample_width"] == 2
    assert result["peak_pcm16"] > 0 and result["rms_pcm16"] > 0
    assert result["sha256"] == sha256(before).hexdigest()
    assert path.read_bytes() == before


@pytest.mark.parametrize("kind", ["channels", "width", "rate", "empty", "silent", "truncated"])
def test_actual_pcm_signal_and_geometry_failures_remain_failures(tmp_path, kind):
    path = tmp_path / "rejected.wav"
    options = {"channels": 2} if kind == "channels" else (
        {"width": 1} if kind == "width" else ({"rate": 16000} if kind == "rate" else {}))
    if kind == "empty":
        options["payload"] = b""
    elif kind == "silent":
        options["payload"] = b"\0" * 480
    wav(path, **options)
    if kind == "truncated":
        path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises((ValueError, wave.Error, EOFError)):
        PROBE.pcm_receipt(path)


@pytest.mark.parametrize("change", ["external-sealed", "external-vc", "unlisted", "wrong-bytes"])
def test_actual_module_origin_and_bytes_cannot_be_substituted(tmp_path, change):
    root, external = tmp_path / "candidate", tmp_path / "elsewhere"
    root.mkdir()
    external.mkdir()
    admitted = root / "native/libomnivoice.dll"
    admitted.parent.mkdir()
    admitted.write_bytes(b"independent inert module bytes")
    files = {"native/libomnivoice.dll": sha256(admitted.read_bytes()).hexdigest()}
    assert PROBE.module_record(admitted, root, files)["in_candidate"] is True
    if change == "external-sealed":
        observed = external / "libomnivoice.dll"
    elif change == "external-vc":
        observed = external / "msvcp140.dll"
    elif change == "unlisted":
        observed = root / "unlisted.dll"
    else:
        observed = admitted
    observed.write_bytes(b"changed or borrowed")
    with pytest.raises(ValueError):
        PROBE.module_record(observed, root, files)


@pytest.mark.parametrize("exit_code", [0, 7])
def test_actual_owned_child_diagnostics_preserve_original_result_and_cleanup(exit_code):
    message = "Оригінальний процес — Ω 🌍\n".encode("utf-8")
    payload = b"x" * (PROBE.MAX_TAIL + 17) + message
    command = [str(Path(sys.executable).resolve()), "-I", "-B", "-X", "utf8", "-c",
               "import sys; sys.stderr.buffer.write(b'x' * " + str(PROBE.MAX_TAIL + 17) + " + " + repr(message) +
               "); sys.stderr.flush(); sys.stdout.buffer.write(b'unchanged-result\\n'); "
               "sys.stdout.flush(); raise SystemExit(" + str(exit_code) + ")"]
    original_start, original_stop = engines.start_owned_process, engines._stop
    with PROBE.observe_original_owner(command) as observed:
        if exit_code:
            with pytest.raises(engines.EngineUnavailable, match="exit code 7"):
                engines._run(command, timeout=10)
        else:
            assert engines._run(command, timeout=10) == b"unchanged-result\n"
    assert engines.start_owned_process is original_start and engines._stop is original_stop
    proof = observed.receipt()
    assert proof["original_start_calls"] == proof["original_stop_calls"] == 1
    assert proof["pid"] > 0 and proof["exit_code"] == exit_code
    assert proof["family_quiescent"] is True and proof["diagnostic_errors"] == []
    tails = proof["diagnostic_tails"]
    assert sum(row["retained_bytes"] for row in tails.values()) <= PROBE.MAX_TAIL
    assert tails["stderr"]["sha256"] == sha256(payload[-PROBE.MAX_TAIL:]).hexdigest()
    assert "Оригінальний процес" in tails["stderr"]["text"]


def test_observer_failure_cannot_replace_an_actual_owned_process_error(monkeypatch):
    command = [str(Path(sys.executable).resolve()), "-I", "-B", "-c", "raise SystemExit(9)"]
    original_start, original_stop = engines.start_owned_process, engines._stop
    with PROBE.observe_original_owner(command) as observed:
        def failed_observer(process):
            raise OSError("The diagnostic-only observer failed.")
        monkeypatch.setattr(observed, "stopped", failed_observer)
        with pytest.raises(engines.EngineUnavailable, match="exit code 9"):
            engines._run(command, timeout=10)
    assert observed.process.poll() == 9 and observed.process._carr_family_quiescent is True
    assert any("diagnostic-only observer failed" in item for item in observed.errors)
    assert engines.start_owned_process is original_start and engines._stop is original_stop


def test_explicit_synthetic_authorization_precedes_any_candidate_io(tmp_path):
    output = tmp_path / "not-created"
    arguments = []
    for name in ("candidate", "native-receipt", "reference", "transcript", "source"):
        arguments += ["--" + name, str(tmp_path / ("missing-" + name))]
    arguments += ["--output", str(output), "--manifest-sha256", "a" * 64,
                  "--native-receipt-sha256", "b" * 64, "--native-dll-sha256", "c" * 64,
                  "--source-commit", "d" * 40, "--source-tree", "e" * 40]
    with pytest.raises(SystemExit) as error:
        PROBE.main(arguments)
    assert error.value.code == 2 and not output.exists()



def test_actual_owned_child_cancellation_keeps_original_cleanup_and_restores_observers():
    command = [str(Path(sys.executable).resolve()), "-I", "-B", "-c",
               "import time; time.sleep(30)"]
    original_start, original_stop = engines.start_owned_process, engines._stop
    with PROBE.observe_original_owner(command) as observed:
        with pytest.raises(InterruptedError):
            engines._run(command, timeout=10, cancelled=lambda: observed.process is not None)
    proof = observed.receipt()
    assert proof["original_start_calls"] == proof["original_stop_calls"] == 1
    assert proof["pid"] > 0 and proof["exit_code"] is not None
    assert proof["family_quiescent"] is True and proof["diagnostic_errors"] == []
    assert engines.start_owned_process is original_start and engines._stop is original_stop


@pytest.mark.parametrize("change", ["missing", "patch", "original", "derived", "legacy", "dirty", "line-type"])
def test_prior_native_receipt_requires_separately_bound_const_patch_provenance(change):
    record = prior_receipt()
    derivative = record["source_derivative"]
    if change == "missing":
        del record["source_derivative"]
    elif change in ("patch", "original", "derived"):
        derivative[change]["sha256"] = "0" * 64
    elif change == "legacy":
        derivative["legacy_binary_identity_claim"] = True
    elif change == "dirty":
        derivative["original_checkouts_clean"] = False
    else:
        derivative["changed_source_lines"] = 2.0
    with pytest.raises(ValueError, match="derivative"):
        validate(record)


@pytest.mark.parametrize("change", ["notice", "extra", "missing"])
def test_prior_native_receipt_cannot_rehash_or_drop_retained_notices(change):
    record = prior_receipt()
    name = next(name for name in record["candidate_files"] if name.startswith("notices/"))
    if change == "notice":
        record["candidate_files"][name]["sha256"] = "0" * 64
    elif change == "extra":
        record["candidate_files"]["unadmitted.txt"] = {"bytes": 1, "sha256": "f" * 64}
    else:
        del record["candidate_files"][name]
    with pytest.raises(ValueError, match="complete retained"):
        validate(record)


def test_held_native_input_authority_rejects_changed_source_bytes(tmp_path, monkeypatch):
    package = tmp_path / "packaging"
    package.mkdir()
    original = ROOT / "packaging/omnivoice-cpu-native-inputs.json"
    target = package / original.name
    target.write_bytes(original.read_bytes())
    monkeypatch.setattr(PROBE, "__file__", str(tmp_path / "scripts/probe.py"))
    assert PROBE.native_input_record() == NATIVE_RECORD
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(ValueError, match="input record changed"):
        PROBE.native_input_record()


@pytest.mark.parametrize("field", ["dll_sha256", "reference_sha256"])
def test_caller_hashes_cannot_authorize_another_derivative_or_synthetic_reference(field):
    arguments = {"dll_sha256": DLL_SHA, "reference_sha256": REFERENCE_SHA}
    arguments[field] = "f" * 64
    with pytest.raises(ValueError, match="actual reviewed derivative"):
        PROBE.validate_native_receipt(prior_receipt(), **arguments)

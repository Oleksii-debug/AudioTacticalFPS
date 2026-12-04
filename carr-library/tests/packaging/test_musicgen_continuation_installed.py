"""Installed-context boundaries with a real application lease and inert identity.

The tiny identity fixture explicitly substitutes native inventory observation;
no installed-app, model, SDK or firewall execution is claimed by these cases.
"""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from carr_library import installation_lease
from carr_library.audio import music

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("musicgen_installed_context_contract",
    ROOT / "scripts/qualify_musicgen_continuation.py")
API = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(API)

IDENTITY = """
from pathlib import Path
from carr_library.installation_lease import installed_entrypoint
from carr_library.audio.jobs import verified_reader
calls = 0
fail_after = False
count = 480
def installed_identity(bundle, product, commit, tree, manifest_sha256):
    global calls
    calls += 1
    if fail_after and calls > 1:
        raise OSError('inert after-inventory refusal')
    return ({'source_commit':commit,'source_tree':tree,'files':{}},
            {'python_files':count,'prefix':str(bundle / '.venv'),
             'bundle_manifest_sha256':manifest_sha256})
def loaded_origins(prefix):
    return {'inert_inventory_fixture': {'path':str(prefix)}}
"""


def fixture(tmp_path, monkeypatch, phase="first"):
    root = tmp_path.resolve(strict=True)
    bundle = root / "managed/app"
    environment = bundle / ".venv"
    environment.mkdir(parents=True)
    (environment / ".installation-complete").write_bytes(b"complete")
    (bundle.parent / "managed-install.ini").write_text("[installation]\nstate = complete\n", encoding="ascii")
    (bundle.parent / "installation.lease").write_bytes(b"")
    work = root / "resonance-musicgen-continuation-123-1"
    (work / "evidence").mkdir(parents=True)
    product = root / "product"
    product.mkdir()
    tools = root / "tools"
    tools.mkdir()
    helper = tools / "qualify_musicgen_continuation.py"
    helper.write_bytes(b"Only the source function filename is redirected to this inert fixture.")
    identity = tools / "res09_installed_hymt3_service.py"
    identity.write_text(IDENTITY, encoding="utf-8")
    monkeypatch.setattr(API, "__file__", str(helper))
    monkeypatch.setattr(API, "IDENTITY_BLOB", API.blob(identity.read_bytes()))
    monkeypatch.setattr(API, "source_snapshot", lambda _product: {"scope": "INERT_SOURCE_IDENTITY"})
    monkeypatch.setattr(sys, "prefix", str(environment))
    monkeypatch.setenv("RUNNER_TEMP", str(root))
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_SHA", "1" * 40)
    args = SimpleNamespace(phase=phase, bundle=bundle, bundle_manifest_sha256="a" * 64,
        product=product, work=work, code_sha256="b" * 64, ffmpeg=work / "audio-bin/ffmpeg.exe")
    return args, identity


def assert_actual_lease_live(args):
    with pytest.raises(RuntimeError, match="Close Resonance"):
        with installation_lease.installation_lease(args.bundle.parent, exclusive=True):
            raise AssertionError("Maintenance entered during the actual application callback.")


def assert_actual_lease_released(args):
    with installation_lease.installation_lease(args.bundle.parent, exclusive=True):
        pass


def test_actual_entrypoint_passes_arguments_holds_real_lease_and_closes_before_installed_receipt(tmp_path, monkeypatch):
    args, identity = fixture(tmp_path, monkeypatch)
    original_identity = identity.read_bytes()
    calls = []
    def inert_original_phase(received):
        assert received is args
        assert_actual_lease_live(args)
        calls.append("original callback")
        API.write_new(args.work / "evidence/continuation-first.json", {
            "status": "CANCELLED_WITH_ACCEPTED_FIRST_CHUNK",
            "execution_context": "INSTALLED_FINAL_CORE"})
        return 130
    monkeypatch.setattr(API, "qualify", inert_original_phase)
    assert API.installed_qualify(args) == 130
    assert calls == ["original callback"]
    report = json.loads((args.work / "evidence/continuation-first-installed.json").read_bytes())
    assert report["status"] == "PASS" and report["returncode"] == 130
    assert report["installed_before"] == report["installed_after"]
    assert report["installed_before"]["python_files"] == 480
    assert report["installed_entrypoint_returned"] is True and report["held_verifier_exited"] is True
    assert report["original_continuation_receipt"]["sha256"] == hashlib.sha256(
        (args.work / "evidence/continuation-first.json").read_bytes()).hexdigest()
    assert identity.read_bytes() == original_identity
    assert_actual_lease_released(args)


def test_original_phase_failure_survives_after_inventory_refusal_and_releases_actual_lease(tmp_path, monkeypatch):
    args, identity = fixture(tmp_path, monkeypatch)
    original_identity = identity.read_bytes()
    def inert_failure(received):
        assert_actual_lease_live(args)
        sys.modules["_musicgen_original_installed_identity"].fail_after = True
        raise ValueError("primary generation error")
    monkeypatch.setattr(API, "qualify", inert_failure)
    with pytest.raises(ValueError, match="primary generation error") as caught:
        API.installed_qualify(args)
    assert any("inert after-inventory refusal" in note for note in caught.value.__notes__)
    report = json.loads((args.work / "evidence/continuation-first-installed.json").read_bytes())
    assert report["status"] == "FAIL" and report["error"]["message"] == "primary generation error"
    assert report["held_verifier_exited"] is True and report["installed_entrypoint_returned"] is False
    assert identity.read_bytes() == original_identity
    assert_actual_lease_released(args)


def test_actual_source_music_module_is_refused_without_inserting_source_path_in_installed_mode(tmp_path, monkeypatch):
    args, _ = fixture(tmp_path, monkeypatch)
    assert Path(music.__file__).is_file()
    # Only this inert context precondition is supplied; the imported source module
    # and shared sys.path below remain real and must be refused unchanged.
    monkeypatch.setattr(API, "sys", SimpleNamespace(platform="win32",
        flags=SimpleNamespace(isolated=True), dont_write_bytecode=True, path=sys.path))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    before = list(sys.path)
    with pytest.raises(ValueError, match="source module shadowed"):
        API.qualify(args)
    assert sys.path == before
    report = json.loads((args.work / "evidence/continuation-first.json").read_bytes())
    assert report["status"] == "FAIL" and report["workers"] == []
    assert not (args.work / "authored/continuation30.wav").exists()


def test_resume_refuses_a_prior_receipt_from_another_received_manifest_before_callback(tmp_path, monkeypatch):
    args, _ = fixture(tmp_path, monkeypatch, phase="resume")
    details = {"python_files":480, "prefix":str(args.bundle / ".venv"),
               "bundle_manifest_sha256":args.bundle_manifest_sha256}
    API.write_new(args.work / "evidence/continuation-first-installed.json", {
        "schema":API.INSTALLED_SCHEMA, "status":"PASS", "phase":"first", "returncode":130,
        "source_commit":API.PRODUCT, "source_tree":API.PRODUCT_TREE, "workflow_commit":"1" * 40,
        "run_id":"123", "run_attempt":"1", "bundle":str(args.bundle),
        "bundle_manifest_sha256":"c" * 64, "installed_entrypoint_returned":True,
        "held_verifier_exited":True, "installed_before":details, "installed_after":details})
    calls = []
    monkeypatch.setattr(API, "qualify", lambda _args: calls.append("must not execute"))
    with pytest.raises(ValueError, match="same installed core"):
        API.installed_qualify(args)
    assert calls == []
    report = json.loads((args.work / "evidence/continuation-resume-installed.json").read_bytes())
    assert report["status"] == "FAIL" and report["held_verifier_exited"] is True
    assert_actual_lease_released(args)


def test_identity_only_mode_uses_actual_entrypoint_without_calling_generation(tmp_path, monkeypatch):
    args, _ = fixture(tmp_path, monkeypatch, phase="check")
    calls = []
    monkeypatch.setattr(API, "qualify", lambda _args: calls.append("must not execute"))
    assert API.installed_qualify(args) == 0
    assert calls == []
    report = json.loads((args.work / "evidence/continuation-check-installed.json").read_bytes())
    assert report["status"] == "PASS" and report["model_inference"] == "NOT_RUN"
    assert report["installed_before"] == report["installed_after"]
    assert report["installed_entrypoint_returned"] is True and report["held_verifier_exited"] is True
    assert_actual_lease_released(args)


def test_prepare_delegates_original_cli_under_real_lease_and_retains_complete_original_result(tmp_path, monkeypatch):
    args, _ = fixture(tmp_path, monkeypatch, phase="prepare")
    (args.work / "code-companion").mkdir()
    code_path = args.work / "code-companion/runtime-code.json"
    code_path.write_bytes(b'{"explicit_source_fixture":true}\n')
    original_code = code_path.read_bytes()
    args.code_sha256 = hashlib.sha256(original_code).hexdigest()
    calls = []
    original_loader = API.load_script
    prepared = {"status":"ORIGINAL_PREPARE_VERIFY_RESULT", "files": {"unchanged":"original"}}
    def delegated(argv):
        assert_actual_lease_live(args)
        calls.append(list(argv))
        return 0
    def loader(name, path, expected):
        if name == "_musicgen_installed_original_model_setup":
            assert path == args.product / "carr-library/packaging/setup_musicgen_models.py"
            assert expected == API.SETUP
            return SimpleNamespace(main=delegated, verify=lambda path: prepared)
        return original_loader(name, path, expected)
    monkeypatch.setattr(API, "load_script", loader)
    assert API.installed_qualify(args) == 0
    assert calls == [["--companion", str(args.work / "code-companion"), "--prepare",
                     "--output", str(args.work / "prepared-musicgen"), "--accept-personal-noncommercial"]]
    report = json.loads((args.work / "evidence/continuation-prepare-installed.json").read_bytes())
    assert report["status"] == "PASS" and report["model_inference"] == "NOT_RUN"
    assert report["model_preparation"] == prepared
    assert report["code_receipt"]["sha256"] == args.code_sha256
    assert code_path.read_bytes() == original_code
    assert_actual_lease_released(args)


def test_resume_refuses_substituted_original_receipt_even_when_installed_envelope_still_matches(tmp_path, monkeypatch):
    args, _ = fixture(tmp_path, monkeypatch, phase="resume")
    original = args.work / "evidence/continuation-first.json"
    original.write_bytes(b'{"same_source_and_run":true,"diagnostic":"one"}\n')
    declaration = {"bytes":original.stat().st_size, "sha256":hashlib.sha256(original.read_bytes()).hexdigest()}
    details = {"python_files":480, "prefix":str(args.bundle / ".venv"),
               "bundle_manifest_sha256":args.bundle_manifest_sha256}
    API.write_new(args.work / "evidence/continuation-first-installed.json", {
        "schema":API.INSTALLED_SCHEMA, "status":"PASS", "phase":"first", "returncode":130,
        "source_commit":API.PRODUCT, "source_tree":API.PRODUCT_TREE, "workflow_commit":"1" * 40,
        "run_id":"123", "run_attempt":"1", "bundle":str(args.bundle),
        "bundle_manifest_sha256":args.bundle_manifest_sha256, "installed_entrypoint_returned":True,
        "held_verifier_exited":True, "installed_before":details, "installed_after":details,
        "original_continuation_receipt":declaration})
    original.write_bytes(b'{"same_source_and_run":true,"diagnostic":"two"}\n')
    assert original.stat().st_size == declaration["bytes"]
    calls = []
    monkeypatch.setattr(API, "qualify", lambda _args: calls.append("must not execute"))
    with pytest.raises(ValueError, match="does not bind these original continuation bytes"):
        API.installed_qualify(args)
    assert calls == []
    assert original.read_bytes() == b'{"same_source_and_run":true,"diagnostic":"two"}\n'
    report = json.loads((args.work / "evidence/continuation-resume-installed.json").read_bytes())
    assert report["status"] == "FAIL" and report["held_verifier_exited"] is True
    assert_actual_lease_released(args)

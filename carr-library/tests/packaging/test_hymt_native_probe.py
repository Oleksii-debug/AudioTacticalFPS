"""Model-free boundaries for the actual Hy-MT3 native package qualifier.

Tiny files and harmless owned CPython children exercise admission and cleanup.
Synthetic tokenizer/provenance records are not native or model evidence.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "scripts/windows_hymt_companion_smoke.py"
spec = importlib.util.spec_from_file_location("tested_hymt_native_qualifier", PATH)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_actual_fixed_product_sources_match_the_declared_native_dependencies():
    for name, expected in probe.PINS.items():
        path = probe.source(ROOT, name)
        assert probe.blob(path.read_bytes()) == expected
    assert probe.PORT == 18090
    assert "provider_requests" not in probe.__dict__


def test_changed_source_is_refused_before_it_can_be_executed(tmp_path):
    name = "scripts/hymt_companion.py"
    path = tmp_path / name
    path.parent.mkdir()
    path.write_bytes(b"raise AssertionError('must never execute')")
    with pytest.raises(RuntimeError, match="qualification source changed"):
        probe.source(tmp_path, name)


def test_ordinary_directory_is_admitted_without_creating_any_file(tmp_path):
    before = list(tmp_path.iterdir())
    assert probe.checked_directory(tmp_path) == tmp_path.resolve(strict=True)
    assert list(tmp_path.iterdir()) == before


def test_regular_file_cannot_substitute_for_an_ordinary_directory(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"original")
    with pytest.raises(RuntimeError, match="directories"):
        probe.checked_directory(path)
    assert path.read_bytes() == b"original"


@pytest.mark.parametrize("location", ["below_companion", "below_product", "above_product"])
def test_evidence_cannot_overlap_a_protected_tree(tmp_path, location):
    companion, product = tmp_path / "companion", tmp_path / "product"
    companion.mkdir()
    product.mkdir()
    paths = {"below_companion": companion / "evidence",
             "below_product": product / "evidence",
             "above_product": tmp_path}
    with pytest.raises((RuntimeError, FileExistsError)):
        probe.checked_evidence(paths[location], (companion, product))
    assert list(companion.iterdir()) == list(product.iterdir()) == []


def test_existing_evidence_is_never_overwritten(tmp_path):
    path = tmp_path / "evidence"
    path.mkdir()
    marker = path / "unrelated"
    marker.write_bytes(b"preserve")
    with pytest.raises(RuntimeError, match="new external"):
        probe.checked_evidence(path, ())
    assert marker.read_bytes() == b"preserve"


def test_absent_evidence_parent_is_not_created(tmp_path):
    path = tmp_path / "missing" / "evidence"
    with pytest.raises(FileNotFoundError):
        probe.checked_evidence(path, ())
    assert not path.parent.exists()


def test_actual_report_is_exclusive_complete_json(tmp_path):
    path = tmp_path / "report.json"
    probe.finish_report(path, {"status": "FAIL", "completion_requests": 0}, None)
    raw = path.read_bytes()
    assert raw.endswith(b"\n")
    assert json.loads(raw) == {"status": "FAIL", "completion_requests": 0}
    with pytest.raises(FileExistsError):
        probe.finish_report(path, {"status": "PASS"}, None)
    assert path.read_bytes() == raw


def test_report_retention_cannot_replace_an_original_failure(tmp_path):
    path = tmp_path / "report.json"
    path.write_bytes(b"earlier evidence")
    primary = ValueError("original native boundary")
    probe.finish_report(path, {"status": "FAIL"}, primary)
    assert path.read_bytes() == b"earlier evidence"
    assert len(primary.__notes__) == 1
    assert "FileExistsError" in primary.__notes__[0]
    assert len(primary.__notes__[0]) < 650


def test_report_storage_failure_without_a_primary_stays_a_failure(tmp_path):
    path = tmp_path / "missing" / "report.json"
    with pytest.raises(FileNotFoundError):
        probe.finish_report(path, {"status": "PASS"}, None)
    assert not path.parent.exists()


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path / "candidate"
    (root / "provenance").mkdir(parents=True)
    controller = (ROOT / "scripts/hymt_companion.py").read_bytes()
    (root / "hymt_companion.py").write_bytes(controller)
    lock = json.loads((ROOT / "packaging/hymt-owner-inputs.json").read_bytes())
    record = {
        "schema": "resonance-hymt3-preparation/1", "status": "PREPARED",
        "controller_git_blob": probe.CONTROLLER_BLOB,
        "launch_profile": "hymt3-b6100-relative-model-path/1",
        "python_archive_sha256": probe.F317,
        "runtime": {"archive_sha256": lock["runtime"]["sha256"], "files": 36},
        "runtime_source_commit": lock["runtime"]["source_commit"],
        "model_repository": lock["model"]["repository"], "model_revision": lock["model"]["revision"],
        "model_license": {"sha256": lock["model"]["license_sha256"], "bytes": lock["model"]["license_bytes"]},
        "native_binary_modification": "NONE", "windows_execution": "NOT_RUN",
        "semantic_acceptance": "NOT_RUN", "distribution": "NOT_CLEARED"}
    path = root / "provenance/preparation.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    pin = "a" * 64
    observed = {"manifest_sha256": pin, "files": 1, "bytes": len(controller)}
    calls = []
    def verified(path, *, expected_sha256):
        assert path == root and expected_sha256 == pin
        calls.append("synthetic already-verified inventory")
        return dict(observed)
    api = SimpleNamespace(verify=verified, input_lock=lambda path: deepcopy(lock),
        LAUNCH_PROFILE=record["launch_profile"], MODEL_LICENSE_SHA256=lock["model"]["license_sha256"],
        _blob=probe.blob)
    return root, path, record, api, pin, observed, calls


def test_provenance_keeps_original_input_authority_separate_from_native_acceptance(prepared):
    root, path, record, api, pin, observed, calls = prepared
    assert probe.candidate_record(root, api, pin) == observed
    assert calls == ["synthetic already-verified inventory"]
    assert json.loads(path.read_bytes())["windows_execution"] == "NOT_RUN"


@pytest.mark.parametrize("field,value", [
    ("controller_git_blob", "f" * 40),
    ("launch_profile", "another-schema"),
    ("python_archive_sha256", "f" * 64),
    ("windows_execution", "PASS"),
    ("native_binary_modification", "REPAIRED"),
    ("distribution", "QUALIFIED"),
])
def test_resealed_provenance_cannot_extend_original_candidate_authority(prepared, field, value):
    root, path, record, api, pin, observed, calls = prepared
    record[field] = value
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(RuntimeError, match="independent input authority"):
        probe.candidate_record(root, api, pin)


def payload(tmp_path, *, wrong_digest=False, escaped=False):
    root = tmp_path / "candidate"
    (root / "model").mkdir(parents=True)
    body = b"tiny original payload"
    target = root / "model/tiny.gguf"
    target.write_bytes(body)
    files = {"../outside": digest(body)} if escaped else {
        "model/tiny.gguf": "f" * 64 if wrong_digest else digest(body)}
    raw = (json.dumps({"files": files}, sort_keys=True) + "\n").encode("utf-8")
    (root / "companion-manifest.json").write_bytes(raw)
    api = SimpleNamespace(MANIFEST="companion-manifest.json", MAX_MANIFEST=4096, MAX_TOTAL=4096)
    return root, target, api, digest(raw), body


def test_actual_remaining_payload_is_held_without_mutation(tmp_path):
    root, target, api, pin, body = payload(tmp_path)
    with probe.held_remaining_payload(root, api, pin) as held:
        assert held == {"files": 1, "bytes": len(body), "scope": "COMPLETE_NON_RUNTIME_PAYLOAD"}
        assert target.read_bytes() == body
    assert target.read_bytes() == body


def test_changed_manifest_refuses_before_remaining_payload_entry(tmp_path):
    root, target, api, pin, body = payload(tmp_path)
    with pytest.raises(RuntimeError, match="held candidate manifest changed"):
        with probe.held_remaining_payload(root, api, "0" * 64):
            pytest.fail("Changed manifest reached payload entry.")


def test_wrong_remaining_payload_digest_refuses_before_yield(tmp_path):
    root, target, api, pin, body = payload(tmp_path, wrong_digest=True)
    with pytest.raises(RuntimeError, match="held candidate payload changed"):
        with probe.held_remaining_payload(root, api, pin):
            pytest.fail("Changed bytes reached native execution.")
    assert target.read_bytes() == body


def test_remaining_manifest_path_cannot_escape_the_original_root(tmp_path):
    root, target, api, pin, body = payload(tmp_path, escaped=True)
    outside = tmp_path / "outside"
    outside.write_bytes(body)
    with pytest.raises(ValueError):
        with probe.held_remaining_payload(root, api, pin):
            pytest.fail("A path escape reached payload entry.")
    assert outside.read_bytes() == body


def test_actual_late_payload_change_is_prevented_or_refused_on_context_exit(tmp_path):
    root, target, api, pin, body = payload(tmp_path)
    prevented = False
    refused = None
    try:
        with probe.held_remaining_payload(root, api, pin):
            try:
                target.write_bytes(b"late changed payload")
            except PermissionError:
                prevented = True
    except (OSError, ValueError, RuntimeError) as error:
        refused = error
    assert prevented or refused is not None
    if prevented:
        assert target.read_bytes() == body
    else:
        assert target.read_bytes() != body


def child_command(source):
    return [sys.executable, "-I", "-B", "-c", source]


def test_actual_owned_child_settles_before_the_surrounding_context_exits(tmp_path):
    seen = []
    process = None
    @contextmanager
    def surrounding():
        try:
            yield
        finally:
            assert process is not None and process.poll() == 0
            assert process._carr_family_quiescent is True
            seen.append("surrounding exited after owned family")
    with surrounding(), (tmp_path / "out").open("xb") as stdout, (tmp_path / "err").open("xb") as stderr:
        with probe.owned_launcher(child_command("print('actual harmless child')"),
                                  cwd=tmp_path, env=dict(os.environ), stdout=stdout, stderr=stderr) as process:
            assert process.wait(timeout=5) == 0
    assert (tmp_path / "out").read_bytes().strip() == b"actual harmless child"
    assert seen == ["surrounding exited after owned family"]


def test_actual_owned_child_body_failure_is_primary_and_settled(tmp_path):
    primary = ValueError("original native observation")
    with (tmp_path / "out").open("xb") as stdout, (tmp_path / "err").open("xb") as stderr:
        with pytest.raises(ValueError) as error:
            with probe.owned_launcher(child_command("import time; time.sleep(30)"),
                                      cwd=tmp_path, env=dict(os.environ), stdout=stdout, stderr=stderr) as process:
                raise primary
        assert error.value is primary
        assert process.poll() is not None and process._carr_family_quiescent is True


def test_actual_stop_then_observation_error_does_not_replace_primary(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    original = capture_process.stop_owned_process
    attempts = []
    def stop_then_fail(process):
        attempts.append(process.pid)
        assert original(process) is True
        raise RuntimeError("synthetic post-stop observation")
    monkeypatch.setattr(capture_process, "stop_owned_process", stop_then_fail)
    primary = ValueError("original body failure")
    with (tmp_path / "out").open("xb") as stdout, (tmp_path / "err").open("xb") as stderr:
        with pytest.raises(ValueError) as error:
            with probe.owned_launcher(child_command("import time; time.sleep(30)"),
                                      cwd=tmp_path, env=dict(os.environ), stdout=stdout, stderr=stderr) as process:
                raise primary
        assert error.value is primary and attempts == [process.pid]
        assert process.poll() is not None and process._carr_family_quiescent is True
        assert "synthetic post-stop observation" in primary.__notes__[0]


def test_actual_token_observer_retains_the_received_value_without_substitution():
    value = {"tokens": [127958, 127962, 127960, 127967]}
    calls = []
    def post(port, route, body, *, timeout):
        calls.append((port, route, deepcopy(body), timeout))
        return 200, value
    result = probe.observe_special_tokens(SimpleNamespace(_post_json=post))
    assert result["response"] is value and result["http_status"] == 200
    assert calls == [(18090, "/tokenize", {
        "content": "<|startoftext|><|extra_0|><|eos|><|extra_5|>",
        "add_special": False, "parse_special": True, "with_pieces": False}, .5)]


@pytest.mark.parametrize("status,value", [
    (503, {"tokens": [127958, 127962, 127960, 127967]}),
    (200, {"tokens": [127958, 127962, 127960]}),
    (200, {"tokens": [127958, 127962, 127960, 1]}),
    (200, {"tokens": [127958, 127962, 127960, True]}),
    (200, {"tokens": "127958"}),
    (200, {"tokens": [127958, 127962, 127960, 127967], "extra": True}),
    (200, []),
])
def test_changed_native_tokens_do_not_become_candidate_readiness(status, value):
    api = SimpleNamespace(_post_json=lambda *args, **kwargs: (status, value))
    with pytest.raises(RuntimeError, match="native token identity"):
        probe.observe_special_tokens(api)


def test_socket_observation_retains_the_exact_strict_received_record():
    compile(probe.EXTERNAL_SOCKET_CODE, "<fixed-socket-source>", "exec")
    observed = {"external_socket": "DENIED", "errno": 10013, "winerror": 10013}
    assert probe.checked_socket_observation(observed) is observed


@pytest.mark.parametrize("observed", [
    {"external_socket": "DENIED", "errno": 10060, "winerror": 10060},
    {"external_socket": "CONNECTED", "errno": 0, "winerror": 10013},
    {"external_socket": "DENIED", "errno": 13, "winerror": None},
    {"external_socket": "DENIED", "errno": 10013, "winerror": 10013, "copied_claim": True},
])
def test_timeout_success_missing_or_extended_socket_records_cannot_prove_native_denial(observed):
    with pytest.raises(RuntimeError, match="actual Windows access-denied"):
        probe.checked_socket_observation(observed)

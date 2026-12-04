"""Owner admission and real owned-process contracts, without Hy-MT3 weights.

These fixtures exercise preparation and supervision only. They do not fake a
Windows native listener, load a model or qualify inference semantics.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

PROJECT = Path(__file__).resolve().parents[2]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

owner = module("tested_hymt_owner", PROJECT / "scripts/hymt_companion.py")
builder = module("tested_hymt_builder", PROJECT / "packaging/build_hymt_companion.py")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_original_release_and_model_pins_remain_exact():
    raw, lock = builder._read_lock()
    assert sha(raw) == owner.INPUT_LOCK_SHA256
    assert lock["runtime"]["sha256"] == "131a55fa81969165bbfef15a7f95466655b6ae4b201a088ee316b52074c60bd2"
    assert lock["runtime"]["bytes"] == 14492758
    assert len(lock["runtime"]["files"]) == 36
    assert lock["runtime"]["files"]["llama-server.exe"] == {
        "bytes": 5722624, "sha256": "90a070af0fe6d65e07ebd02fbe11e2aabd76dd2cd9e9036420594236ed9df73f"}
    assert lock["model"]["revision"] == "4447cb3fa166b0a9b7219fe942a7fa979ac46423"
    assert [pin["bytes"] for pin in lock["model"]["files"].values()] == [5145531232]
    assert lock["native_extra"] == {
        "path": "Library/bin/msvcp140_codecvt_ids.dll",
        "destination": "msvcp140_codecvt_ids.dll", "bytes": 31080,
        "sha256": "695dbb4921cc1536429d238488cbee73581357a2fa05bb5c87b0f6ae48efcaca"}
    assert lock["process_helper_blob"] == owner._blob(
        (PROJECT / "scripts/windows_companion_process.py").read_bytes())
    assert lock["distribution"] == "owner-local-only"


def test_pinned_input_record_cannot_be_rehashed_into_new_authority(tmp_path):
    record = tmp_path / "provenance/hymt-owner-inputs.json"
    record.parent.mkdir()
    value = json.loads(builder.INPUT_LOCK.read_text())
    value["runtime"]["revision"] = "changed"
    record.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="input record changed"):
        owner.input_lock(tmp_path)


def test_server_arguments_keep_the_fixed_cpu_profile_and_translation_ceiling(tmp_path):
    argv = owner.server_command(tmp_path, 18090)
    assert argv == [
        str(tmp_path / "server/llama-server.exe"), "--host", "127.0.0.1", "--port", "18090",
        "--model", "model/" + owner.MODEL_FIRST, "--alias", owner.MODEL_ID,
        "--ctx-size", "8192", "--parallel", "1", "--threads", "2",
        "--n-gpu-layers", "0", "--seed", "42", "--n-predict", "4096",
    ]


def test_ambient_llama_options_and_credentials_do_not_override_owned_startup(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    monkeypatch.setenv("LLAMA_ARG_MODEL_URL", "https://invalid.example/model")
    monkeypatch.setenv("GGML_BACKEND_PATH", "/unreviewed")
    monkeypatch.setenv("LLAMA_API_KEY", "synthetic-unused-test-value")
    monkeypatch.setenv("HTTP_PROXY", "http://invalid.example")
    monkeypatch.setenv("PATH", "/ambient")
    result = owner.server_environment(tmp_path)
    assert not any(k.upper().startswith(("LLAMA_", "GGML_", "GGUF_")) for k in result)
    assert not any(k.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY") for k in result)
    assert result["PATH"] == os.pathsep.join((str(tmp_path / "server"), str(tmp_path / "Windows/System32")))
    assert result["HF_HUB_OFFLINE"] == result["HF_HUB_DISABLE_TELEMETRY"] == "1"


def _catalog():
    return {"object": "list", "data": [{
        "id": owner.MODEL_ID, "object": "model", "owned_by": "llamacpp",
        "meta": {"n_vocab": 1, "n_ctx_train": 8192, "n_embd": 3, "n_params": 4, "size": 5},
    }]}


def test_loading503_is_not_model_readiness(monkeypatch):
    calls = []
    def get(port, route, **options):
        calls.append((port, route))
        return 503, {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}}
    monkeypatch.setattr(owner, "_get_json", get)
    assert owner.readiness(18090) is None
    assert calls == [(18090, "/health")]


def test_loaded_model_requires_health_and_exact_alias(monkeypatch):
    values = iter([(200, {"status": "ok"}), (200, _catalog())])
    routes = []
    def get(port, route, **options):
        routes.append((port, route))
        return next(values)
    monkeypatch.setattr(owner, "_get_json", get)
    tokens = []
    def post(port, route, body, **options):
        tokens.append((port, route, body))
        return 200, {"tokens": list(owner.SPECIAL_TOKENS)}
    monkeypatch.setattr(owner, "_post_json", post)
    assert owner.readiness(18090)["id"] == owner.MODEL_ID
    assert routes == [(18090, "/health"), (18090, "/v1/models")]
    assert tokens == [(18090, "/tokenize", {
        "content": "<|startoftext|><|extra_0|><|eos|><|extra_5|>",
        "add_special": False, "parse_special": True, "with_pieces": False})]


@pytest.mark.parametrize("change", [
    "wrong-model", "null-meta", "zero-meta", "boolean-meta", "wrong-owner",
    "two-models", "no-model", "wrong-object", "status503", "not-object",
])
def test_catalog_disagreement_never_declares_ready(monkeypatch, change):
    catalog = _catalog()
    status = 200
    if change == "wrong-model": catalog["data"][0]["id"] = "other"
    elif change == "null-meta": catalog["data"][0]["meta"] = None
    elif change == "zero-meta": catalog["data"][0]["meta"]["size"] = 0
    elif change == "boolean-meta": catalog["data"][0]["meta"]["size"] = True
    elif change == "wrong-owner": catalog["data"][0]["owned_by"] = "other"
    elif change == "two-models": catalog["data"] *= 2
    elif change == "no-model": catalog["data"] = []
    elif change == "wrong-object": catalog["object"] = "other"
    elif change == "status503": status = 503
    elif change == "not-object": catalog = []
    values = iter([(200, {"status": "ok"}), (status, catalog)])
    monkeypatch.setattr(owner, "_get_json", lambda *a, **k: next(values))
    with pytest.raises(ValueError, match="model"):
        owner.readiness(18090)


@pytest.mark.parametrize("status,value", [
    (200, {"status": "loading"}), (503, {"status": "ok"}),
    (500, {"status": "ok"}), (200, []), (200, {"status": "ok", "other": True}),
])
def test_unrecognized_health_is_not_loading_or_success(monkeypatch, status, value):
    monkeypatch.setattr(owner, "_get_json", lambda *a, **k: (status, value))
    with pytest.raises(ValueError, match="health contract"):
        owner.readiness(18090)


def test_http_observation_is_numeric_loopback_and_bounded(monkeypatch):
    observed = []
    class Reply:
        status = 200
        def read(self, count):
            observed.append(("read", count))
            return b'{"status":"ok"}'
    class Connection:
        def __init__(self, host, port, *, timeout):
            observed.append((host, port, timeout))
        def request(self, method, route): observed.append((method, route))
        def getresponse(self): return Reply()
        def close(self): observed.append("closed")
    monkeypatch.setattr(owner.http.client, "HTTPConnection", Connection)
    assert owner._get_json(18090, "/health") == (200, {"status": "ok"})
    assert observed == [("127.0.0.1", 18090, .5), ("GET", "/health"), ("read", 65537), "closed"]


def test_diagnostics_reach_eof_after_retention_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(owner, "MAX_LOG", 9)
    class Pipe(BytesIO):
        consumed = None
        def close(self):
            self.consumed = self.tell()
            super().close()
    pipe = Pipe(b"x" * 24000)
    session = owner.CompanionSession(tmp_path / "package", tmp_path / "session")
    target = tmp_path / "output.log"
    session._drain(pipe, target)
    assert target.read_bytes() == b"x" * 9
    assert pipe.consumed == 24000 and pipe.closed
    assert session.read_errors == []


@pytest.fixture
def tiny_companion(tmp_path, monkeypatch):
    """Small file-admission fixture; no executable or model is represented as real."""
    from carr_library import native_runtime
    root = tmp_path / "companion"
    root.mkdir()
    source = b"synthetic retained support"
    data = {
        "runtime/python.exe": b"synthetic host",
        "runtime/Lib/os.py": b"synthetic stdlib",
        "hymt_companion.py": b"synthetic owner",
        "windows_companion_process.py": b"synthetic native primitive",
        "StartTranslation.cmd": b"synthetic launcher",
        "notices/llama.cpp-LICENSE.txt": b"synthetic runtime license",
        "notices/Hy-MT3-LICENSE.txt": b"synthetic model license",
        "model/first.gguf": b"synthetic first model shard",
        "server/llama-server.exe": b"synthetic server",
        "server/vcruntime.dll": b"synthetic host dependency",
        "server/msvcp.dll": b"synthetic C++ dependency",
        "server/codecvt.dll": b"synthetic Hy-MT3 dependency",
        "support/carr_library/example.py": source,
    }
    for name, raw in data.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    lock = {
        "model": {"files": {name[6:]: {"sha256": sha(raw), "bytes": len(raw)}
                            for name, raw in data.items() if name.startswith("model/")}},
        "runtime": {"files": {"llama-server.exe": {"sha256": sha(data["server/llama-server.exe"])}}},
        "native_extra": {"destination": "codecvt.dll", "sha256": sha(data["server/codecvt.dll"])},
        "native_source_lock_sha256": "a" * 64,
    }
    manifest = {
        "schema": "resonance-hymt3-companion/1", "product_sha": owner.PRODUCT_SHA,
        "launch_profile": "hymt3-b6100-relative-model-path/1",
        "runtime_revision": "b6100", "model_repository": owner.MODEL_REPOSITORY,
        "model_revision": owner.MODEL_REVISION, "files": {name: sha(raw) for name, raw in data.items()},
        "license_accepted": True, "trusted_runtime": True, "distribution": "owner-local-only",
    }
    def seal():
        (root / owner.MANIFEST).write_text(json.dumps(manifest))
    seal()
    monkeypatch.setattr(owner, "input_lock", lambda selected: deepcopy(lock))
    monkeypatch.setattr(owner, "SUPPORT_BLOBS", {"example.py": owner._blob(source)})
    monkeypatch.setattr(owner, "PROCESS_HELPER_BLOB", owner._blob(data["windows_companion_process.py"]))
    monkeypatch.setattr(owner, "LLAMA_LICENSE_SHA256", sha(data["notices/llama.cpp-LICENSE.txt"]))
    monkeypatch.setattr(owner, "MODEL_LICENSE_SHA256", sha(data["notices/Hy-MT3-LICENSE.txt"]))
    monkeypatch.setattr(native_runtime, "HOST_DLLS", {"vcruntime.dll": sha(data["server/vcruntime.dll"])})
    monkeypatch.setattr(native_runtime, "DLLS", {"msvcp.dll": (len(data["server/msvcp.dll"]), sha(data["server/msvcp.dll"]))})
    monkeypatch.setattr(native_runtime, "verify_native_runtime", lambda selected: {"source_lock_sha256": "a" * 64})
    return root, manifest, seal


def test_complete_companion_admission_binds_manifest_bytes(tiny_companion):
    root, manifest, _ = tiny_companion
    result = owner.verify(root)
    assert result["files"] == len(manifest["files"])
    assert result["launch_profile"] == "hymt3-b6100-relative-model-path/1"
    assert result["manifest_sha256"] == sha((root / owner.MANIFEST).read_bytes())
    with pytest.raises(ValueError, match="manifest changed"):
        owner.verify(root, expected_sha256="0" * 64)


@pytest.mark.parametrize("name,reseal", [
    ("model/first.gguf", False), ("model/first.gguf", True),
    ("server/llama-server.exe", True), ("server/codecvt.dll", True),
    ("support/carr_library/example.py", True), ("windows_companion_process.py", True),
    ("notices/llama.cpp-LICENSE.txt", True), ("notices/Hy-MT3-LICENSE.txt", True),
])
def test_changed_payload_cannot_be_admitted_by_regenerating_manifest(tiny_companion, name, reseal):
    root, manifest, seal = tiny_companion
    path = root / name
    path.write_bytes(path.read_bytes() + b" changed")
    if reseal:
        manifest["files"][name] = sha(path.read_bytes())
        seal()
    with pytest.raises(ValueError):
        owner.verify(root)


@pytest.mark.parametrize("change", ["unlisted", "missing", "extra-server", "extra-model", "hardlink", "consent"])
def test_inverse_inventory_and_explicit_owner_admission(tiny_companion, change):
    root, manifest, seal = tiny_companion
    if change == "unlisted":
        (root / "extra.txt").write_bytes(b"unlisted")
    elif change == "missing":
        (root / "StartTranslation.cmd").unlink()
    elif change in ("extra-server", "extra-model"):
        name = ("server/" if change == "extra-server" else "model/") + "other.bin"
        (root / name).write_bytes(b"other")
        manifest["files"][name] = sha(b"other")
        seal()
    elif change == "hardlink":
        os.link(root / "StartTranslation.cmd", root.parent / "outside-link")
    elif change == "consent":
        manifest["license_accepted"] = 1
        seal()
    with pytest.raises(ValueError):
        owner.verify(root)


def _archive(tmp_path, entries):
    path = tmp_path / "runtime.zip"
    with ZipFile(path, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    contents = path.read_bytes()
    pins = {name.filename if isinstance(name, ZipInfo) else name: {"bytes": len(raw), "sha256": sha(raw)}
            for name, raw in entries}
    return path, {"runtime": {"bytes": len(contents), "sha256": sha(contents), "files": pins}}


def test_server_extraction_preserves_original_member_bytes(tmp_path):
    archive, lock = _archive(tmp_path, [("llama-server.exe", b"synthetic PE"), ("LICENSE", b"notice")])
    target = tmp_path / "output"
    assert builder._stage_server(archive, target, lock)["files"] == 2
    assert (target / "llama-server.exe").read_bytes() == b"synthetic PE"
    assert (target / "LICENSE").read_bytes() == b"notice"


@pytest.mark.parametrize("change", ["hash", "size", "traversal", "subdirectory", "symlink", "case-alias", "duplicate"])
def test_native_archive_is_not_trusted_without_original_identity_and_paths(tmp_path, change):
    entries = [("llama-server.exe", b"synthetic PE")]
    if change == "traversal": entries = [("../escape.exe", b"synthetic PE")]
    elif change == "subdirectory": entries = [("other/llama-server.exe", b"synthetic PE")]
    elif change == "case-alias": entries.append(("LLAMA-SERVER.EXE", b"other"))
    elif change == "duplicate": entries.append(("llama-server.exe", b"other"))
    elif change == "symlink":
        item = ZipInfo("llama-server.exe")
        item.create_system = 3
        item.external_attr = (stat.S_IFLNK | 0o777) << 16
        entries = [(item, b"other")]
    archive, lock = _archive(tmp_path, entries)
    if change == "hash": lock["runtime"]["sha256"] = "0" * 64
    if change == "size": lock["runtime"]["bytes"] -= 1
    with pytest.raises(ValueError):
        builder._stage_server(archive, tmp_path / "output", lock)
    assert not (tmp_path.parent / "escape.exe").exists()


def test_native_helper_wrong_hash_is_refused_before_loading(monkeypatch, tmp_path):
    (tmp_path / "windows_companion_process.py").write_text("raise AssertionError('must not run')")
    monkeypatch.setattr(owner, "__file__", str(tmp_path / "hymt_companion.py"))
    with pytest.raises(ValueError, match="ownership helper changed"):
        owner._ownership()


@pytest.mark.parametrize("mode", ["cancel-after-start", "foreign-owner", "child-exit"])
def test_actual_owned_child_stops_without_touching_unrelated_process(tmp_path, monkeypatch, mode):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    peer = start_owned_process([sys.executable, "-I", "-B", "-c", "import time; time.sleep(30)"])
    session = owner.CompanionSession(tmp_path / "package", tmp_path / "session")
    session.root.mkdir()
    monkeypatch.setattr(owner, "_host", lambda root: None)
    monkeypatch.setattr(owner, "refuse_occupied_port", lambda port: None)
    monkeypatch.setattr(owner, "verify", lambda *a, **k: {"manifest_sha256": "a" * 64})
    monkeypatch.setattr(owner, "server_environment", lambda root: dict(os.environ))
    code = "print('owned diagnostic', flush=True)" if mode == "child-exit" else "import time; print('owned diagnostic', flush=True); time.sleep(30)"
    monkeypatch.setattr(owner, "server_command", lambda root, port: [sys.executable, "-I", "-B", "-c", code])
    monkeypatch.setattr(owner, "listener_owners", lambda port: (
        {("127.0.0.1", peer.pid)} if mode == "foreign-owner" else set()))
    try:
        expected = InterruptedError if mode == "cancel-after-start" else RuntimeError
        with pytest.raises(expected):
            session.start(cancelled=lambda: mode == "cancel-after-start" and session.child is not None)
        assert peer.poll() is None
        stopped = json.loads((session.state / "stopped.json").read_text())
        assert stopped["status"] == "STOPPED" and stopped["family_quiescent"] is True
        assert stopped["pid"] != peer.pid
        assert session.child is None and all(not reader.is_alive() for reader in session.readers)
        assert not (session.state / "ready.json").exists()
        assert session.stop() == stopped
    finally:
        session.stop()
        stop_owned_process(peer)


def test_foreign_port_refusal_precedes_package_or_process_use(tmp_path, monkeypatch):
    session = owner.CompanionSession(tmp_path / "package", tmp_path / "session")
    monkeypatch.setattr(owner, "_host", lambda root: None)
    monkeypatch.setattr(owner, "refuse_occupied_port", lambda port: (_ for _ in ()).throw(OSError("occupied")))
    monkeypatch.setattr(owner, "verify", lambda *a, **k: pytest.fail("must not use the package"))
    with pytest.raises(OSError, match="occupied"):
        session.start()
    assert session.child is None and not session.state.exists()


def test_preparation_never_bypasses_explicit_license_admission(tmp_path):
    with pytest.raises(ValueError, match="explicitly accept"):
        builder.build(product_root=PROJECT, python_archive=tmp_path / "missing",
                      server_archive=tmp_path / "missing", native_package=tmp_path / "missing",
                      model=tmp_path / "missing", output=tmp_path / "output")


@pytest.mark.parametrize("boundary", ["verify", "health", "cancel-after-health"])
def test_final_revalidation_preserves_deadline_and_cancellation(tmp_path, monkeypatch, boundary):
    """The owner must not publish READY after expensive admission used its budget."""
    import time as real_time
    session = owner.CompanionSession(tmp_path / "package", tmp_path / "session")
    session.root.mkdir()
    clock = [0.]
    cancel = [False]
    observations = {"verify": 0, "health": 0}
    monkeypatch.setattr(owner, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=real_time.sleep))
    monkeypatch.setattr(owner, "_host", lambda root: None)
    monkeypatch.setattr(owner, "refuse_occupied_port", lambda port: None)
    def verify(*args, **options):
        observations["verify"] += 1
        if observations["verify"] == 2 and boundary == "verify":
            clock[0] = owner.STARTUP_SECONDS
        return {"manifest_sha256": "a" * 64}
    monkeypatch.setattr(owner, "verify", verify)
    monkeypatch.setattr(owner, "server_environment", lambda root: dict(os.environ))
    monkeypatch.setattr(owner, "server_command", lambda root, port: [
        sys.executable, "-I", "-B", "-c", "import time; time.sleep(30)"])
    monkeypatch.setattr(owner, "listener_owners", lambda port: (
        {("127.0.0.1", session.child.pid)}
        if session.child is not None and session.child.poll() is None else set()))
    def ready(*args, **options):
        observations["health"] += 1
        if observations["health"] == 2:
            if boundary == "health":
                clock[0] = owner.STARTUP_SECONDS
            elif boundary == "cancel-after-health":
                cancel[0] = True
        return _catalog()["data"][0]
    monkeypatch.setattr(owner, "readiness", ready)
    try:
        expected = InterruptedError if boundary == "cancel-after-health" else TimeoutError
        with pytest.raises(expected):
            session.start(cancelled=lambda: cancel[0])
        assert session.child is None
        assert not (session.state / "ready.json").exists()
        assert json.loads((session.state / "stopped.json").read_text())["family_quiescent"] is True
        assert all(not reader.is_alive() for reader in session.readers)
    finally:
        session.stop()


@pytest.mark.parametrize("name", ["audio/jobs.py", "audio/capture_process.py", "audio/model_manifest.py"])
def test_original_component_support_stays_exact_while_host_changes(tmp_path, name):
    _raw, lock = builder._read_lock()
    source = builder._retained_source(PROJECT, name)
    original = source.read_bytes()
    assert source == PROJECT / "packaging/qwen-retained-support" / name
    assert builder._blob(original) == lock["support_blobs"][name]
    assert (PROJECT / "src/carr_library" / name).read_bytes() != original
    target = tmp_path / "support/carr_library" / name
    digest = builder._source(source, target, lock["support_blobs"][name])
    assert target.read_bytes() == original and digest == sha(original)


@pytest.mark.parametrize("name", ["audio/jobs.py", "audio/capture_process.py", "audio/model_manifest.py"])
def test_rewritten_retained_support_cannot_change_component_authority(tmp_path, monkeypatch, name):
    _raw, lock = builder._read_lock()
    here = tmp_path / "builder/packaging"
    source = here / "qwen-retained-support" / name
    source.parent.mkdir(parents=True)
    source.write_bytes(b"# synthetic replacement is not the original support\n")
    monkeypatch.setattr(builder, "HERE", here)
    target = tmp_path / "published" / name
    with pytest.raises(ValueError, match="retained product source changed"):
        builder._source(builder._retained_source(PROJECT, name), target, lock["support_blobs"][name])
    assert not target.exists()
    assert source.read_bytes() == b"# synthetic replacement is not the original support\n"


def test_shipped_recipe_keeps_original_support_and_current_publication(tmp_path):
    from carr_library import local_hymt_runtime
    staged = tmp_path / "bundle"
    staged.mkdir()
    bundle = builder.COMMON.BUNDLE
    bundle.stage_local_hymt_setup(staged)
    root = staged / "tools/hymt-setup/builder"
    names = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    assert names == set(local_hymt_runtime.SETUP_FILES) == set(bundle.HYMT_SETUP_FILES)
    assert len(names) == 38
    assert local_hymt_runtime.BUILDER_BLOB == builder._blob(
        (root / "packaging/build_hymt_companion.py").read_bytes())
    assert local_hymt_runtime.CONTROLLER_BLOB == owner._blob(
        (root / "scripts/hymt_companion.py").read_bytes())
    assert (root / "src/carr_library/file_publication.py").read_bytes() == (
        PROJECT / "src/carr_library/file_publication.py").read_bytes()
    _raw, lock = builder._read_lock()
    for name, blob in lock["support_blobs"].items():
        assert builder._blob((root / "retained-product/src/carr_library" / name).read_bytes()) == blob
    assert (staged / "LOCAL_HYMT_SETUP.txt").read_bytes() == (
        PROJECT / "docs/LOCAL_HYMT_SETUP.txt").read_bytes()


@pytest.mark.parametrize("name", ["audio/jobs.py", "audio/capture_process.py", "audio/model_manifest.py"])
def test_bundle_recipe_rejects_changed_original_support(tmp_path, monkeypatch, name):
    bundle = builder.COMMON.BUNDLE
    source = PROJECT / "packaging/qwen-retained-support" / name
    changed = tmp_path / "changed.py"
    changed.write_bytes(source.read_bytes() + b"\n# unadmitted\n")
    original = bundle.regular
    def regular(path):
        return original(changed if Path(path) == source else path)
    monkeypatch.setattr(bundle, "regular", regular)
    staged = tmp_path / "bundle"
    staged.mkdir()
    with pytest.raises(ValueError, match="retained Hy-MT3 support"):
        bundle.stage_local_hymt_setup(staged)
    assert not (staged / "bundle-manifest.json").exists()
    assert changed.read_bytes().endswith(b"# unadmitted\n")


@pytest.mark.parametrize("name", ["audio/jobs.py", "audio/capture_process.py", "audio/model_manifest.py"])
def test_shipped_fallback_uses_only_the_independently_pinned_support(tmp_path, monkeypatch, name):
    _raw, lock = builder._read_lock()
    original = builder._retained_source(PROJECT, name).read_bytes()
    here = tmp_path / "recipe/packaging"
    here.mkdir(parents=True)
    product = tmp_path / "recipe/retained-product"
    source = product / "src/carr_library" / name
    source.parent.mkdir(parents=True)
    source.write_bytes(original)
    monkeypatch.setattr(builder, "HERE", here)
    selected = builder._retained_source(product, name)
    assert selected == source
    target = tmp_path / "copied" / name
    builder._source(selected, target, lock["support_blobs"][name])
    assert target.read_bytes() == original


@pytest.mark.parametrize("change", ["original-schema", "missing-profile", "other-profile",
                                    "non-string-profile", "unlisted-cwd"])
def test_relative_launch_requires_its_new_exact_profile(tiny_companion, change):
    root, manifest, seal = tiny_companion
    if change == "original-schema":
        manifest["schema"] = "resonance-qwen-companion/2"
    elif change == "missing-profile":
        manifest.pop("launch_profile")
    elif change == "other-profile":
        manifest["launch_profile"] = "unreviewed-launch"
    elif change == "non-string-profile":
        manifest["launch_profile"] = True
    else:
        manifest["cwd"] = "../unreviewed"
    seal()
    with pytest.raises(ValueError, match="reviewed owner profile"):
        owner.verify(root)


def test_actual_owned_child_reads_one_relative_model_from_unicode_root_and_keeps_state_external(tmp_path, monkeypatch):
    """Real CPython child/paths; native model, listener and Windows host are explicit seams."""
    root = (tmp_path / "Перенесений Hy-MT3 — Ω")
    (root / "model").mkdir(parents=True)
    root = root.resolve(strict=True)
    first = owner.MODEL_FIRST
    expected = {first: b"synthetic model bytes"}
    for name, data in expected.items():
        (root / "model" / name).write_bytes(data)
    baseline = {p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*") if p.is_file()}
    session = owner.CompanionSession(root, tmp_path.resolve(strict=True) / "external-state")
    monkeypatch.setattr(owner, "_host", lambda selected: None)
    monkeypatch.setattr(owner, "refuse_occupied_port", lambda port: None)
    monkeypatch.setenv("SystemRoot", os.environ.get("SystemRoot", str(tmp_path / "Windows")))
    verified = []
    def verify(selected, **options):
        assert selected == root
        assert {p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*") if p.is_file()} == baseline
        verified.append(selected)
        return {"manifest_sha256": "a" * 64, "launch_profile": owner.LAUNCH_PROFILE}
    monkeypatch.setattr(owner, "verify", verify)
    original_command = owner.server_command
    child_code = (
        "import hashlib,json,os,pathlib,sys,time\n"
        "first=pathlib.Path(sys.argv[1])\n"
        "row={'cwd':str(pathlib.Path.cwd().resolve()),'argument':sys.argv[1],"
        "'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (first,)},"
        "'temporary':{name:os.environ[name] for name in ('TMP','TEMP','TMPDIR')}}\n"
        "print(json.dumps(row,ensure_ascii=True),flush=True)\n"
        "time.sleep(30)\n"
    )
    def command(selected, port):
        actual = original_command(selected, port)
        return [sys.executable, "-I", "-B", "-c", child_code, actual[actual.index("--model") + 1]]
    monkeypatch.setattr(owner, "server_command", command)
    monkeypatch.setattr(owner, "listener_owners", lambda port: (
        {("127.0.0.1", session.child.pid)}
        if session.child is not None and session.child.poll() is None else set()))
    observed = {}
    def readiness(*args, **options):
        path = session.state / "stdout.log"
        if not path.exists():
            return None
        try:
            row = json.loads(path.read_bytes())
        except (OSError, ValueError):
            return None
        observed.update(row)
        return _catalog()["data"][0]
    monkeypatch.setattr(owner, "readiness", readiness)
    try:
        ready = session.start()
        assert ready["status"] == "READY"
        assert observed["cwd"] == str(root)
        assert observed["argument"] == "model/" + first
        assert observed["files"] == {name: sha(data) for name, data in expected.items()}
        assert observed["temporary"] == {name: str(session.state) for name in ("TMP", "TEMP", "TMPDIR")}
        assert not session.state.is_relative_to(root)
        assert verified == [root, root]
        assert {p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*") if p.is_file()} == baseline
    finally:
        session.stop()
    assert session.child is None and session.stopped["family_quiescent"] is True
    assert all(not reader.is_alive() for reader in session.readers)
    assert json.loads((session.state / "stopped.json").read_bytes()) == session.stopped


@pytest.mark.parametrize(("source", "target"), [("en", "uk"), ("uk", "en")])
def test_owned_server_ceiling_matches_the_unchanged_translation_contract(tmp_path, source, target):
    from carr_library.assistant import translation_hymt
    command = owner.server_command(tmp_path / "Перекладач", 18090)
    ceiling = int(command[command.index("--n-predict") + 1])
    context = int(command[command.index("--ctx-size") + 1])
    request = translation_hymt.wire("Exact QX-17.", source, target)
    assert ceiling == request["n_predict"] == translation_hymt.MAX_OUTPUT_TOKENS == 4096
    assert context == translation_hymt.CONTEXT_TOKENS == 8192
    assert translation_hymt.MAX_PROMPT_TOKENS + ceiling <= context


@pytest.mark.parametrize("port", [18089, 18091, 0, True, "18090"])
def test_fixed_translation_port_cannot_overlap_or_adopt_another_service(tmp_path, port):
    with pytest.raises(ValueError, match="fixed Hy-MT3"):
        owner.server_command(tmp_path, port)
    with pytest.raises(ValueError, match="fixed Hy-MT3"):
        owner.CompanionSession(tmp_path, tmp_path / "state", port=port)


@pytest.mark.parametrize("value", [
    {"tokens": [127958, 127962, 127960]}, {"tokens": [127958, 127962, 127960, 1]},
    {"tokens": [127958, 127962, 127960, True]}, {"tokens": "127958"},
    {"tokens": [127958, 127962, 127960, 127967], "extra": True}, [],
])
def test_template_id_disagreement_cannot_declare_native_readiness(monkeypatch, value):
    replies = iter([(200, {"status": "ok"}), (200, _catalog())])
    monkeypatch.setattr(owner, "_get_json", lambda *args, **kwargs: next(replies))
    monkeypatch.setattr(owner, "_post_json", lambda *args, **kwargs: (200, value))
    with pytest.raises(ValueError, match="template or ending tokens"):
        owner.readiness(18090)


def test_original_model_license_is_bound_to_the_fixed_passive_read():
    raw, lock = builder._read_lock()
    license_raw = (PROJECT / "packaging/hymt-notices/Hy-MT3-LICENSE.txt").read_bytes()
    assert len(license_raw) == lock["model"]["license_bytes"] == 9673
    assert sha(license_raw) == lock["model"]["license_sha256"] == owner.MODEL_LICENSE_SHA256
    assert owner._blob(license_raw) == "7a3099d9e85efe74232548b47874c3fafe71c96c"
    assert lock["model"]["license_observation"]["run_id"] == 47249950784
    assert lock["qualification"] == {
        "native_windows": "NOT_RUN", "current_product_semantics": "NOT_RUN",
        "human_workflow_review": "NOT_RUN"}
    assert "Copyright (C) 2026 Tencent." in license_raw.decode("utf-8")


def test_original_model_copy_preserves_input_and_refuses_extra_files(tmp_path):
    original = tmp_path / "original"
    original.mkdir()
    body = b"tiny inert model bytes"
    (original / owner.MODEL_FIRST).write_bytes(body)
    lock = {"model": {"files": {owner.MODEL_FIRST: {"bytes": len(body), "sha256": sha(body)}}}}
    builder._stage_model(original, tmp_path / "copied", lock)
    assert (tmp_path / "copied" / owner.MODEL_FIRST).read_bytes() == body
    assert (original / owner.MODEL_FIRST).read_bytes() == body
    (original / "unlisted.gguf").write_bytes(b"unlisted")
    with pytest.raises(ValueError, match="exactly the one"):
        builder._stage_model(original, tmp_path / "second-copy", lock)
    assert not (tmp_path / "second-copy").exists()


def test_original_model_copy_refuses_mismatched_bytes(tmp_path):
    original = tmp_path / "original"
    original.mkdir()
    body = b"tiny inert model bytes"
    (original / owner.MODEL_FIRST).write_bytes(body)
    lock = {"model": {"files": {owner.MODEL_FIRST: {"bytes": len(body), "sha256": "0" * 64}}}}
    with pytest.raises(ValueError):
        builder._stage_model(original, tmp_path / "copied", lock)
    assert (original / owner.MODEL_FIRST).read_bytes() == body


def test_zip_raw_backslash_is_refused_even_when_python_normalizes_it(tmp_path):
    archive, lock = _archive(tmp_path, [("dir/model.bin", b"inert")])
    raw = archive.read_bytes()
    assert raw.count(b"dir/model.bin") == 2
    raw = raw.replace(b"dir/model.bin", b"dir\\model.bin")
    archive.write_bytes(raw)
    lock["runtime"]["bytes"] = len(raw)
    lock["runtime"]["sha256"] = sha(raw)
    lock["runtime"]["files"] = {"dir/model.bin": {"bytes": 5, "sha256": sha(b"inert")}}
    with pytest.raises(ValueError):
        builder._stage_server(archive, tmp_path / "output", lock)
    assert not (tmp_path / "model.bin").exists()


def test_start_failure_is_not_replaced_by_cleanup_observation_error(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    session = owner.CompanionSession(tmp_path / "package", tmp_path / "session")
    session.root.mkdir()
    monkeypatch.setattr(owner, "_host", lambda root: None)
    monkeypatch.setattr(owner, "refuse_occupied_port", lambda port: None)
    monkeypatch.setattr(owner, "verify", lambda *args, **kwargs: {"manifest_sha256": "a" * 64})
    monkeypatch.setattr(owner, "server_environment", lambda root: dict(os.environ))
    monkeypatch.setattr(owner, "server_command", lambda root, port: [
        sys.executable, "-I", "-B", "-c", "import time; time.sleep(30)"])
    monkeypatch.setattr(owner, "listener_owners", lambda port: set())
    real_stop = capture_process.stop_owned_process
    def stop_then_fail(child):
        assert real_stop(child) is True
        raise RuntimeError("synthetic cleanup observation failure")
    monkeypatch.setattr(capture_process, "stop_owned_process", stop_then_fail)
    try:
        with pytest.raises(InterruptedError) as error:
            session.start(cancelled=lambda: session.child is not None)
        assert "cleanup observation failure" in " ".join(error.value.__notes__)
        assert session.child.poll() is not None
        assert getattr(session.child, "_carr_family_quiescent", False) is True
    finally:
        monkeypatch.setattr(capture_process, "stop_owned_process", real_stop)
        session.stop()


def test_cli_preserves_start_failure_when_final_cleanup_also_fails(tmp_path, monkeypatch):
    primary = ValueError("original CLI startup refusal")
    attempts = []
    class Session:
        def __init__(self, root, state, *, port, expected_sha256):
            assert state == tmp_path / "state"
            assert port == 18090 and expected_sha256 is None
        def start(self):
            raise primary
        def stop(self):
            attempts.append("stop")
            raise RuntimeError("CLI cleanup observation " + "x" * 2048)
    monkeypatch.setattr(owner, "bootstrap", lambda root: None)
    monkeypatch.setattr(owner, "_host", lambda root: None)
    monkeypatch.setattr(owner, "CompanionSession", Session)
    with pytest.raises(ValueError, match="original CLI startup refusal") as error:
        owner.main(["start", "--state", str(tmp_path / "state")])
    assert error.value is primary
    assert attempts == ["stop"]
    assert len(primary.__notes__) == 1
    assert "CLI cleanup observation" in primary.__notes__[0]
    assert len(primary.__notes__[0]) < 600

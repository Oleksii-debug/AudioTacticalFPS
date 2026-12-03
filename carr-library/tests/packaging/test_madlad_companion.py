"""Real local file/ZIP/installer contracts with explicitly synthetic model bytes.

These cases do not execute a Windows interpreter, load model weights, contact a
server or claim translation quality. The native qualification owns those checks.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tests.packaging.test_supplied_asr_companion import assembly as asr_assembly, load, wheel

ROOT = Path(__file__).resolve().parents[2]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def companion(tmp_path, monkeypatch):
    api = load("madlad_contract_controller", ROOT / "scripts/madlad_companion.py")
    delivery = load("madlad_contract_delivery", ROOT / "packaging/madlad_companion_delivery.py")
    directory = tmp_path / "Локальний перекладач Ω"
    directory.mkdir()
    (directory / "runtime").mkdir()
    (directory / "runtime/python.exe").write_bytes(b"MZ synthetic non-executable interpreter fixture")
    (directory / "model").mkdir()
    pins = {}
    for name in api.MODEL_FILES:
        raw = ("Synthetic model contract: " + name).encode()
        (directory / "model" / name).write_bytes(raw)
        pins[name] = sha(raw)
    monkeypatch.setattr(api, "MODEL_FILES", pins)
    for name in api.SUPPORT_BLOBS:
        target = directory / "support/carr_library" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "packaging/madlad-support/carr_library" / name, target)
    (directory / "service").mkdir()
    shutil.copyfile(ROOT / "scripts/res09_madlad_diagnostic.py",
                    directory / "service/res09_madlad_diagnostic.py")
    for name in ("madlad_companion.py", "windows_companion_process.py"):
        shutil.copyfile(ROOT / "scripts" / name, directory / name)
    raw = {
        "schema": "resonance-madlad-companion/1", "product_sha": api.PRODUCT_SHA,
        "model_repository": api.MODEL_REPOSITORY, "model_revision": api.MODEL_REVISION,
        "license_accepted": True, "trusted_runtime": True, "distribution": "owner-local-only",
    }

    def seal():
        raw["files"] = {p.relative_to(directory).as_posix(): sha(p.read_bytes())
                        for p in sorted(directory.rglob("*"))
                        if p.is_file() and p.name != api.MANIFEST}
        (directory / api.MANIFEST).write_text(json.dumps(raw), encoding="utf-8")
        return sha((directory / api.MANIFEST).read_bytes())

    checksum = seal()
    monkeypatch.setattr(delivery, "controller", lambda: (api.__dict__, ROOT / "scripts/madlad_companion.py"))
    return SimpleNamespace(root=directory, api=api, delivery=delivery,
                           raw=raw, seal=seal, checksum=checksum, parent=tmp_path)


def test_complete_inventory_uses_real_file_admission(companion):
    c = companion
    result = c.api.verify(c.root, expected_sha256=c.checksum)
    assert result["files"] == len(c.raw["files"])
    assert result["manifest_sha256"] == c.checksum
    assert result["bytes"] == sum((c.root / name).stat().st_size for name in c.raw["files"])


@pytest.mark.parametrize("change", ["unlisted", "missing", "changed", "hardlink"])
def test_complete_inventory_refuses_material_changes(companion, change):
    c = companion
    path = c.root / "model/model.bin"
    if change == "unlisted":
        (c.root / "unexpected.py").write_text("not admitted")
    elif change == "missing":
        path.unlink()
    elif change == "changed":
        raw = path.read_bytes()
        path.write_bytes(b"X" + raw[1:])
    else:
        import os
        os.link(path, c.parent / "outside-hardlink")
    with pytest.raises(ValueError):
        c.api.verify(c.root)


@pytest.mark.parametrize(("key", "value"), [
    ("schema", "other"), ("product_sha", "a" * 40), ("model_repository", "other/model"),
    ("model_revision", "main"), ("license_accepted", False), ("license_accepted", 1),
    ("trusted_runtime", False), ("distribution", "public"),
])
def test_other_admission_profile_is_refused(companion, key, value):
    c = companion
    c.raw[key] = value
    c.seal()
    with pytest.raises(ValueError, match="admission"):
        c.api.verify(c.root)


def test_unknown_admission_field_is_refused(companion):
    companion.raw["ignore_missing"] = True
    companion.seal()
    with pytest.raises(ValueError, match="admission"):
        companion.api.verify(companion.root)


def test_manifest_identity_is_required_when_selected(companion):
    with pytest.raises(ValueError, match="manifest changed"):
        companion.api.verify(companion.root, expected_sha256="f" * 64)


def test_cancellation_uses_actual_inventory_boundary(companion):
    with pytest.raises(InterruptedError):
        companion.api.verify(companion.root, cancelled=lambda: True)


@pytest.mark.parametrize("path", ["../outside", "/absolute", "runtime/a:stream", "a//b"])
def test_portable_inventory_names_are_required(companion, path):
    c = companion
    c.raw["files"][path] = "0" * 64
    (c.root / c.api.MANIFEST).write_text(json.dumps(c.raw))
    with pytest.raises(ValueError):
        c.api.verify(c.root)


@pytest.mark.parametrize("relative", [
    "service/res09_madlad_diagnostic.py", "support/carr_library/audio/windows_job.py",
    "support/carr_library/audio/model_manifest.py",
    "windows_companion_process.py",
])
def test_resealing_cannot_replace_reviewed_service_or_ownership_code(companion, relative):
    path = companion.root / relative
    path.write_bytes(path.read_bytes() + b"\n# changed after review\n")
    companion.seal()
    with pytest.raises(ValueError):
        companion.api.verify(companion.root)


def test_resealing_cannot_replace_original_model_identity(companion):
    c = companion
    (c.root / "model/model.bin").write_bytes(b"different model")
    c.seal()
    with pytest.raises(ValueError, match="model identity"):
        c.api.verify(c.root)


def test_bootstrap_rejects_an_already_loaded_different_product(companion):
    with pytest.raises(ValueError, match="different application"):
        companion.api.bootstrap(companion.root)


def test_exact_support_closure_bootstraps_in_a_fresh_isolated_child(companion):
    code = (
        "import pathlib,runpy,sys;"
        "root=pathlib.Path(sys.argv[1]);"
        "api=runpy.run_path(str(root/'madlad_companion.py'));"
        "api['bootstrap'](root);"
        "import carr_library.audio.capture_process as process;"
        "assert pathlib.Path(process.__file__).resolve().is_relative_to(root/'support');"
        "sys.stdout.buffer.write(b'EXACT_SUPPORT_IMPORTED\\n')"
    )
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, str(companion.root)],
                            check=True, capture_output=True, timeout=10)
    assert result.stdout == b"EXACT_SUPPORT_IMPORTED\n"


def test_foreign_interpreter_is_not_a_runtime_qualification(companion):
    with pytest.raises(RuntimeError):
        companion.api._host(companion.root)


def test_parts_install_without_a_joined_archive_or_code_execution(companion):
    c = companion
    parts, output = c.parent / "parts", c.parent / "installed"
    record = c.delivery.pack(c.root, parts, part_limit=65536)
    assert 1 < record["part_count"] <= 16
    assert [r["index"] for r in record["parts"]] == list(range(1, record["part_count"] + 1))
    joined = b"".join((parts / r["name"]).read_bytes() for r in record["parts"])
    assert len(joined) == record["archive_bytes"] and sha(joined) == record["archive_sha256"]
    result = c.delivery.install(parts / c.delivery.PART_MANIFEST, output)
    assert result["status"] == "INSTALLED_FILES_VERIFIED"
    assert result["windows_execution"] == "NOT_RUN"
    assert result["professional_linguistic_acceptance"] == "FAIL"
    assert result["manifest_sha256"] == c.checksum
    assert {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob("*") if p.is_file()} == {
        p.relative_to(c.root).as_posix(): p.read_bytes() for p in c.root.rglob("*") if p.is_file()}
    assert not list(c.parent.rglob(c.delivery.ARCHIVE_NAME))


@pytest.mark.parametrize("change", ["bytes", "truncated", "missing", "order", "count", "whole_hash"])
def test_bad_part_identity_refuses_output(companion, change):
    c = companion
    parts, output = c.parent / "parts", c.parent / "refused"
    record = c.delivery.pack(c.root, parts, part_limit=65536)
    first = parts / record["parts"][0]["name"]
    if change == "bytes":
        raw = first.read_bytes()
        first.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    elif change == "truncated":
        first.write_bytes(first.read_bytes()[:-1])
    elif change == "missing":
        first.unlink()
    else:
        if change == "order":
            record["parts"].reverse()
        elif change == "count":
            record["part_count"] += 1
        else:
            record["archive_sha256"] = "0" * 64
        (parts / c.delivery.PART_MANIFEST).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError)):
        c.delivery.install(parts / c.delivery.PART_MANIFEST, output)
    assert not output.exists()
    assert not list(c.parent.glob("res09-install-*"))


def test_existing_installation_is_never_replaced(companion):
    c = companion
    parts, output = c.parent / "parts", c.parent / "installed"
    c.delivery.pack(c.root, parts)
    output.mkdir()
    sentinel = output / "retained.txt"
    sentinel.write_bytes(b"keep the existing installation")
    with pytest.raises(ValueError):
        c.delivery.install(parts / c.delivery.PART_MANIFEST, output)
    assert sentinel.read_bytes() == b"keep the existing installation"


def test_shared_native_table_reports_exact_ipv4_listener_identity(monkeypatch):
    module = load("madlad_native_table_contract", ROOT / "scripts/windows_companion_process.py")
    payload = struct.pack("<I", 3)
    for address, port, pid in [("127.0.0.1", 5000, 41), ("0.0.0.0", 5000, 42), ("127.0.0.1", 5001, 43)]:
        payload += struct.pack("<6I", 2, struct.unpack("<I", socket.inet_aton(address))[0],
                               socket.htons(port), 0, 0, pid)

    class Api:
        def __call__(self, buffer, size, ordered, family, table, reserved):
            assert family == socket.AF_INET and table == 3 and reserved == 0
            size._obj.value = len(payload)
            if buffer is None:
                return 122
            ctypes.memmove(buffer, payload, len(payload))
            return 0

    monkeypatch.setattr(module, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(module.ctypes, "WinDLL", lambda *a, **k: SimpleNamespace(GetExtendedTcpTable=Api()), raising=False)
    assert module.listener_owners(5000) == {("127.0.0.1", 41), ("0.0.0.0", 42)}


@pytest.mark.parametrize("port", [False, 0, 1023, 65536, "5000"])
def test_port_bounds_refuse_before_network_work(port):
    module = load("madlad_port_bounds_contract", ROOT / "scripts/windows_companion_process.py")
    with pytest.raises(ValueError):
        module.refuse_occupied_port(port)


def test_explicit_madlad_wheel_profile_keeps_real_closure_and_installer(tmp_path, monkeypatch):
    module = load("madlad_builder_contract", ROOT / "packaging/build_madlad_companion.py")
    directory = tmp_path / "wheels"
    directory.mkdir()
    pins = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3", "numpy": "2.4.6", "pyyaml": "6.0.4"}
    paths = []
    for name, version in pins.items():
        paths.append(wheel(directory, name, version, tag="cp311-cp311-win_amd64",
            requires=("numpy==2.4.6", "pyyaml==6.0.4") if name == "ctranslate2" else (),
            extra={"yaml/__init__.py": b"# synthetic YAML fixture\n"} if name == "pyyaml" else None))
    lock_path = tmp_path / "windows.lock"
    lock_path.write_text("".join(name + "==" + version + " --hash=sha256:" + sha(path.read_bytes()) + "\n"
        for (name, version), path in zip(pins.items(), paths)), encoding="utf-8")
    monkeypatch.setattr(module, "WHEEL_LOCK", lock_path)
    lock = {"wheels": {name: {"version": version, "filename": path.name, "sha256": sha(path.read_bytes())}
                      for (name, version), path in zip(pins.items(), paths)}}
    selected, inventory = module._checked_wheels(directory, tmp_path / "staged", lock)
    assert set(selected) == set(pins) and len(inventory) == 4
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    module.COMMON._install_wheels(selected, runtime,
        required_packages=("ctranslate2", "sentencepiece", "numpy", "yaml"))
    assert (runtime / "Lib/site-packages/yaml/__init__.py").is_file()
    assert (runtime / "Lib/site-packages/ctranslate2-4.9.1.dist-info/RECORD").is_file()
    paths[-1].unlink()
    with pytest.raises(ValueError, match="complete reviewed lock"):
        module._checked_wheels(directory, tmp_path / "incomplete", lock)


@pytest.fixture
def madlad_assembly(asr_assembly, tmp_path, monkeypatch):
    """Exercise the full real builder with clearly synthetic model/native files."""
    module = load("madlad_complete_assembly", ROOT / "packaging/build_madlad_companion.py")
    lock = json.loads((ROOT / "packaging/madlad-owner-inputs.json").read_text())
    inputs = tmp_path / "madlad-inputs"
    inputs.mkdir()
    model = inputs / "model"
    model.mkdir()
    for name in lock["model"]["files"]:
        raw = ("Synthetic model admission, never inference: " + name).encode()
        (model / name).write_bytes(raw)
        lock["model"]["files"][name] = {"sha256": sha(raw), "maximum_bytes": len(raw)}
    directory = inputs / "wheels"
    directory.mkdir()
    for name, pin in lock["wheels"].items():
        path = wheel(directory, name, pin["version"], tag="cp311-cp311-win_amd64",
            requires=("numpy==2.4.6", "pyyaml==6.0.4") if name == "ctranslate2" else (),
            extra={"yaml/__init__.py": b"# synthetic YAML fixture\n"} if name == "pyyaml" else None)
        pin.update(filename=path.name, sha256=sha(path.read_bytes()))
    wheels = inputs / "windows.lock"
    wheels.write_text("".join(name + "==" + pin["version"] + " --hash=sha256:" + pin["sha256"] + "\n"
                             for name, pin in lock["wheels"].items()), encoding="utf-8")
    lock["python_archive_sha256"] = sha(asr_assembly.args["python_archive"].read_bytes())
    lock["native_source_lock_sha256"] = module.COMMON.NATIVE.SOURCE_LOCK_SHA256
    input_lock = inputs / "owner-inputs.json"
    input_lock.write_text(json.dumps(lock), encoding="utf-8")
    monkeypatch.setattr(module, "INPUT_LOCK", input_lock)
    monkeypatch.setattr(module, "WHEEL_LOCK", wheels)
    monkeypatch.setattr(module.COMMON, "PYTHON_PIN", asr_assembly.module.PYTHON_PIN)
    original_module = module._module
    def synthetic_model_admission(name, path):
        result = original_module(name, path)
        if name == "madlad_prepared_verifier":
            monkeypatch.setattr(result, "MODEL_FILES",
                {name: row["sha256"] for name, row in lock["model"]["files"].items()})
        return result
    monkeypatch.setattr(module, "_module", synthetic_model_admission)
    args = dict(product_root=ROOT, python_archive=asr_assembly.args["python_archive"],
                native_runtime=asr_assembly.args["native_runtime"], wheelhouse=directory, model=model,
                output=tmp_path / "complete-madlad", accept_model_license=True, trust_reviewed_runtime=True)
    return SimpleNamespace(module=module, args=args, model=model, lock=lock)


def test_full_madlad_builder_publishes_complete_independent_files(madlad_assembly):
    value = madlad_assembly
    report = value.module.build(**value.args)
    output = value.args["output"]
    assert report["status"] == "PREPARED" and report["windows_execution"] == "NOT_RUN"
    assert report["professional_linguistic_acceptance"] == "FAIL"
    manifest = json.loads((output / "companion-manifest.json").read_text(encoding="utf-8"))
    actual = {p.relative_to(output).as_posix(): sha(p.read_bytes()) for p in output.rglob("*")
              if p.is_file() and p.name != "companion-manifest.json"}
    assert actual == manifest["files"]
    assert manifest["product_sha"] == value.lock["product_sha"]
    assert (output / "service/res09_madlad_diagnostic.py").read_bytes() == (ROOT / "scripts/res09_madlad_diagnostic.py").read_bytes()
    assert (output / "runtime/Lib/site-packages/yaml/__init__.py").is_file()
    assert not (output / "runtime/Lib/site-packages/old-bootstrap.py").exists()
    assert not list(output.rglob("*.pyc"))
    assert b"-I -B -X utf8" in (output / "StartTranslation.cmd").read_bytes()
    for name, pin in value.lock["support_blobs"].items():
        raw = (output / "support/carr_library" / name).read_bytes()
        assert hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == pin
        assert raw == (ROOT / "packaging/madlad-support/carr_library" / name).read_bytes()
    for name, pin in value.lock["model"]["files"].items():
        assert sha((output / "model" / name).read_bytes()) == pin["sha256"]
    for path in output.rglob("*"):
        if path.is_file():
            assert path.stat().st_nlink == 1


@pytest.mark.parametrize("change", ["extra", "model_bytes", "refused_license", "refused_trust"])
def test_full_madlad_assembly_refuses_unadmitted_input_without_output(madlad_assembly, change):
    value = madlad_assembly
    if change == "extra":
        (value.model / "unexpected.py").write_text("not part of the five-file model")
    elif change == "model_bytes":
        (value.model / "model.bin").write_bytes(b"replacement")
    elif change == "refused_license":
        value.args["accept_model_license"] = False
    else:
        value.args["trust_reviewed_runtime"] = False
    with pytest.raises(ValueError):
        value.module.build(**value.args)
    assert not value.args["output"].exists()




@pytest.mark.parametrize("boundary", ["exact_deadline", "cancelled_after_discovery"])
def test_late_readiness_never_accepts_a_real_owned_child(companion, monkeypatch, boundary):
    """Controlled discovery/clock only; actual harmless child and family cleanup."""
    from carr_library.audio import capture_process
    import time as real_time
    c = companion
    owner = c.api.CompanionSession(c.root, c.parent / "readiness-boundary",
                                   expected_sha256=c.checksum)
    original_start = capture_process.start_owned_process
    children = []
    clock = SimpleNamespace(now=0.)
    cancelled = [False]
    def actual_child(_command, **kwargs):
        child = original_start([str(Path(sys.executable).resolve()), "-I", "-B", "-c",
                                "import time; time.sleep(30)"],
                               cwd=kwargs["cwd"], env=kwargs["env"])
        children.append(child)
        return child
    def observed_discovery(_port, **_options):
        c.api._json_new(owner.state / "direct-smoke.json", [
            {"source": "en", "target": "uk", "original": "fixture", "output": "synthetic Ukrainian output"},
            {"source": "uk", "target": "en", "original": "fixture", "output": "synthetic English output"},
        ])
        if boundary == "exact_deadline":
            clock.now = c.api.STARTUP_SECONDS
        else:
            cancelled[0] = True
        return c.api.CATALOG
    monkeypatch.setattr(c.api, "_host", lambda root: None)
    monkeypatch.setattr(c.api, "refuse_occupied_port", lambda port: None)
    monkeypatch.setattr(c.api, "time", SimpleNamespace(monotonic=lambda: clock.now, sleep=real_time.sleep))
    monkeypatch.setattr(c.api, "listener_owners", lambda port:
        {("127.0.0.1", children[0].pid)} if children and children[0].poll() is None else set())
    monkeypatch.setattr(c.api, "languages", observed_discovery)
    monkeypatch.setattr(capture_process, "start_owned_process", actual_child)
    try:
        error = TimeoutError if boundary == "exact_deadline" else InterruptedError
        with pytest.raises(error):
            owner.start(cancelled=lambda: cancelled[0])
    finally:
        owner.stop()
    assert len(children) == 1 and children[0].poll() is not None
    assert getattr(children[0], "_carr_family_quiescent", False)
    assert owner.child is None and all(not reader.is_alive() for reader in owner.readers)
    assert not (owner.state / "ready.json").exists()
    assert json.loads((owner.state / "stopped.json").read_text()) == {
        "status": "STOPPED", "pid": children[0].pid, "family_quiescent": True}
    assert c.api.verify(c.root, expected_sha256=c.checksum)["manifest_sha256"] == c.checksum


@pytest.mark.parametrize("boundary", ["before_read", "after_extract", "before_publish"])
def test_install_cancellation_keeps_parts_and_never_publishes_a_partial(companion, monkeypatch, boundary):
    c = companion
    parts, output = c.parent / "parts-cancel", c.parent / "not-published"
    c.delivery.pack(c.root, parts)
    before = {path.name: path.read_bytes() for path in parts.iterdir()}
    cancelled = [boundary == "before_read"]
    original = c.api.verify
    def verified(root, **kwargs):
        result = original(root, **kwargs)
        if Path(root) != c.root and boundary == "after_extract":
            cancelled[0] = True
        return result
    monkeypatch.setattr(c.api, "verify", verified)
    digest = c.delivery._digest_snapshot
    def record_read(path, **kwargs):
        result = digest(path, **kwargs)
        if Path(path) == parts / c.delivery.PART_MANIFEST and boundary == "before_publish":
            cancelled[0] = True
        return result
    monkeypatch.setattr(c.delivery, "_digest_snapshot", record_read)
    with pytest.raises(InterruptedError, match="cancelled"):
        c.delivery.install(parts / c.delivery.PART_MANIFEST, output, cancelled=lambda: cancelled[0])
    assert not output.exists() and not list(c.parent.glob("res09-install-*"))
    assert {path.name: path.read_bytes() for path in parts.iterdir()} == before


@pytest.fixture
def tokenizer_snapshot(tmp_path, monkeypatch):
    """Actual original-file boundary with explicit synthetic bytes; no model execution."""
    service = load("madlad_unicode_tokenizer_contract", ROOT / "scripts/res09_madlad_diagnostic.py")
    model = tmp_path / "Перекладач Ω" / "model"
    model.mkdir(parents=True)
    path = model / "spiece.model"
    raw = b"\x00Synthetic serialized tokenizer bytes; not an actual model.\xff"
    path.write_bytes(raw)
    monkeypatch.setattr(service, "TOKENIZER_BYTES", len(raw))
    monkeypatch.setattr(service, "TOKENIZER_SHA256", sha(raw))
    return SimpleNamespace(service=service, model=model, path=path, raw=raw, root=tmp_path)


@pytest.mark.parametrize("folder", ("model-ascii", "Модель Ω"))
def test_tokenizer_reads_exact_original_bytes_from_ascii_and_unicode_paths(tokenizer_snapshot, folder):
    fixture = tokenizer_snapshot
    model = fixture.root / folder
    model.mkdir()
    path = model / "spiece.model"
    path.write_bytes(fixture.raw)
    assert fixture.service.tokenizer_model_bytes(model) == fixture.raw
    assert path.read_bytes() == fixture.raw
    assert fixture.path.read_bytes() == fixture.raw


@pytest.mark.parametrize("damage", ("changed", "short", "oversize", "hardlink"))
def test_tokenizer_refuses_unadmitted_bytes_before_native_parsing(tokenizer_snapshot, damage):
    fixture = tokenizer_snapshot
    if damage == "changed":
        fixture.path.write_bytes(bytes([fixture.raw[0] ^ 1]) + fixture.raw[1:])
    elif damage == "short":
        fixture.path.write_bytes(fixture.raw[:-1])
    elif damage == "oversize":
        fixture.path.write_bytes(fixture.raw + b"x")
    else:
        os.link(fixture.path, fixture.root / "linked-tokenizer.model")
    with pytest.raises(ValueError, match="Tokenizer"):
        fixture.service.tokenizer_model_bytes(fixture.model)


def test_service_main_passes_only_verified_proto_bytes_to_sentencepiece(tokenizer_snapshot, monkeypatch):
    """Run the real entrypoint with synthetic native seams, retaining its warmup flow."""
    fixture = tokenizer_snapshot
    observed, served = [], []
    tokenizer, translator = object(), object()
    def processor(*, model_proto):
        observed.append(("tokenizer", model_proto))
        return tokenizer
    def translation_model(path, **options):
        observed.append(("translator", path, options))
        return translator
    monkeypatch.setitem(sys.modules, "sentencepiece", SimpleNamespace(SentencePieceProcessor=processor))
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace(Translator=translation_model))
    monkeypatch.setattr(fixture.service, "infer",
        lambda sp, model, text, source, target: ("Synthetic result " + target, 3, 2))
    monkeypatch.setattr(fixture.service, "serve",
        lambda sp, model, port: served.append((sp, model, port)))
    evidence = fixture.root / "synthetic-startup.json"
    monkeypatch.setattr(sys, "argv", ["res09_madlad_diagnostic.py", "--model", str(fixture.model),
                                    "--evidence", str(evidence), "--port", "5000"])
    fixture.service.main()
    assert observed == [
        ("tokenizer", fixture.raw),
        ("translator", str(fixture.model),
         {"device": "cpu", "compute_type": "int8", "intra_threads": 4, "inter_threads": 1})]
    assert served == [(tokenizer, translator, 5000)]
    assert [(row["source"], row["target"]) for row in json.loads(evidence.read_text(encoding="utf-8"))] == [
        ("en", "uk"), ("uk", "en")]
    assert fixture.path.read_bytes() == fixture.raw


def test_tokenizer_byte_authority_matches_the_unchanged_original_model_input():
    service = load("madlad_original_tokenizer_authority", ROOT / "scripts/res09_madlad_diagnostic.py")
    pin = json.loads((ROOT / "packaging/madlad-owner-inputs.json").read_text(encoding="utf-8"))["model"]["files"]["spiece.model"]
    assert service.TOKENIZER_BYTES == pin["maximum_bytes"] == 4427844
    assert service.TOKENIZER_SHA256 == pin["sha256"] == "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c"

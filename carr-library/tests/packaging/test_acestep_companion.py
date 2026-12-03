"""Bounded real file/process contracts; fixtures contain no model or inference.

Synthetic source/model pins are scoped to each fixture. The production hash,
inventory, no-replace publication and original owned process cleanup run.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

from carr_library.audio.model_manifest import LocalModelManifest

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


@pytest.fixture
def builder():
    return load("ace_packaging_contract", "packaging/build_acestep_companion.py")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Response(io.BytesIO):
    def geturl(self):
        return "https://files.pythonhosted.org/fixture"


def response(monkeypatch, builder, raw):
    monkeypatch.setattr(builder.urllib.request, "urlopen", lambda *a, **k: Response(raw))
    monkeypatch.setattr(builder.shutil, "disk_usage",
                        lambda *_: SimpleNamespace(free=64 * builder.GIB))


def test_exact_reviewed_profile_and_original_upstream_code_are_bound(builder, tmp_path, monkeypatch):
    value, raw, lock = builder.inputs()
    assert len(value["wheels"]) == 44
    assert sum(row["bytes"] for row in value["wheels"]) == 272148396
    assert sum(row["bytes"] for row in value["model"]["files"]) == 6336688236
    assert value["profile"]["source_requirements_changed"] is False
    copies = tmp_path / "pins"
    copies.mkdir()
    (copies / "acestep-cpu-inputs.json").write_bytes(raw.replace(b"2.7.1+cpu", b"2.7.2+cpu", 1))
    (copies / "windows-acestep-cpu-cp311.lock").write_bytes(lock)
    monkeypatch.setattr(builder, "HERE", copies)
    with pytest.raises(ValueError, match="input record changed"):
        builder.inputs()


@pytest.mark.parametrize("damage", ["short", "long", "hash"])
def test_streamed_input_must_match_original_bytes_and_leaves_no_partial(builder, tmp_path, monkeypatch, damage):
    raw = b"independent original fixture"
    supplied = raw[:-1] if damage == "short" else raw + b"x" if damage == "long" else b"x" * len(raw)
    response(monkeypatch, builder, supplied)
    target = tmp_path / "fixture.bin"
    pin = {"url": "https://files.pythonhosted.org/fixture", "bytes": len(raw), "sha256": digest(raw)}
    with pytest.raises(ValueError):
        builder.download(pin, target)
    assert list(tmp_path.iterdir()) == []


def test_streamed_exact_original_is_exclusively_published(builder, tmp_path, monkeypatch):
    raw = b"an exact independently acquired file"
    response(monkeypatch, builder, raw)
    pin = {"url": "https://files.pythonhosted.org/fixture", "bytes": len(raw), "sha256": digest(raw)}
    target = tmp_path / "original.bin"
    actual = builder.download(pin, target)
    assert actual == {"bytes": len(raw), "sha256": digest(raw)}
    assert target.read_bytes() == raw
    with pytest.raises(FileExistsError):
        builder.download(pin, target)
    assert target.read_bytes() == raw
    assert list(tmp_path.iterdir()) == [target]


def test_download_does_not_overwrite_a_destination_created_during_transfer(builder, tmp_path, monkeypatch):
    raw = b"new candidate"
    target = tmp_path / "candidate.bin"
    class Race(Response):
        def read(self, count=-1):
            result = super().read(count)
            if result and not target.exists():
                target.write_bytes(b"other owner")
            return result
    monkeypatch.setattr(builder.urllib.request, "urlopen", lambda *a, **k: Race(raw))
    monkeypatch.setattr(builder.shutil, "disk_usage", lambda *_: SimpleNamespace(free=64 * builder.GIB))
    with pytest.raises(FileExistsError):
        builder.download({"url": "https://files.pythonhosted.org/fixture",
                          "bytes": len(raw), "sha256": digest(raw)}, target)
    assert target.read_bytes() == b"other owner"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("url", ["http://huggingface.co/model", "https://owner:secret@huggingface.co/model",
                                "https://example.org/model", "file:///tmp/input"])
def test_public_input_does_not_accept_a_different_transport(builder, url):
    with pytest.raises(ValueError):
        builder._https(url)


@pytest.mark.parametrize("memory,disk", [(12 * 1024**3 - 1, 40 * 1024**3), (20 * 1024**3, 5)])
def test_actual_capacity_requirement_is_not_silently_lowered(builder, memory, disk):
    with pytest.raises((MemoryError, OSError)):
        builder.admit_capacity({"available_ram_bytes": memory, "disk_free_bytes": disk}, 6)


def source_archive(tmp_path, extra=None):
    path = tmp_path / "source.zip"
    files = {
        "ACE-Step-1.5-" + "a" * 40 + "/LICENSE": b"Original source notice",
        "ACE-Step-1.5-" + "a" * 40 + "/acestep/__init__.py": b"# independent source",
    }
    if extra:
        files.update(extra)
    with ZipFile(path, "w") as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return path, {"revision": "a" * 40, "bytes": path.stat().st_size,
                  "sha256": digest(path.read_bytes()), "files": len(files)}


def test_source_archive_keeps_original_notice_and_package_bytes(builder, tmp_path):
    archive, pin = source_archive(tmp_path)
    site, provenance = tmp_path / "site", tmp_path / "provenance"
    assert builder._stage_source(archive, site, provenance, pin) == 2
    assert (site / "acestep/__init__.py").read_bytes() == b"# independent source"
    assert (provenance / "upstream-LICENSE").read_bytes() == b"Original source notice"
    assert archive.read_bytes()


@pytest.mark.parametrize("name", ["../escape", "another-root/file", "ACE-Step-1.5-" + "a" * 40 + "/acestep/../escape"])
def test_source_archive_refuses_unadmitted_paths(builder, tmp_path, name):
    archive, pin = source_archive(tmp_path, {name: b"x"})
    with pytest.raises(ValueError):
        builder._stage_source(archive, tmp_path / "site", tmp_path / "provenance", pin)
    assert not (tmp_path / "escape").exists()


@pytest.fixture
def prepared(builder, tmp_path, monkeypatch):
    work = tmp_path / "owned"
    stage = work / "companion"
    stage.mkdir(parents=True)
    value, _raw, _lock = builder.inputs()
    synthetic = json.loads(json.dumps(value))
    assets = {}
    for row in synthetic["model"]["files"]:
        raw = ("Independent inert model fixture: " + row["path"]).encode()
        row.update(bytes=len(raw), sha256=digest(raw))
        assets[row["url"]] = raw
    pin_raw = (json.dumps(synthetic, sort_keys=True) + "\n").encode()
    provenance = stage / "provenance"
    provenance.mkdir()
    (provenance / "acestep-cpu-inputs.json").write_bytes(pin_raw)
    python = stage / "runtime/python.exe"
    python.parent.mkdir()
    python.write_bytes(b"Inert interpreter fixture; never executed")
    package = stage / "runtime/Lib/site-packages/acestep"
    from carr_library.audio import music
    checks = {}
    for name in music._ACESTEP_ENTRYPOINTS:
        path = package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ("# exact synthetic entrypoint: " + name).encode()
        path.write_bytes(raw)
        checks[name] = digest(raw)
    monkeypatch.setattr(music, "_ACESTEP_ENTRYPOINTS", checks)
    for name in synthetic["checkpoint_code"]:
        path = stage / "checkpoints/acestep-v15-turbo" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(("Reviewed synthetic code: " + name).encode())
    monkeypatch.setattr(builder, "inputs", lambda: (synthetic, pin_raw, b""))
    monkeypatch.setattr(builder, "capacity", lambda *_: {"available_ram_bytes": 64 * builder.GIB,
                                                       "disk_free_bytes": 64 * builder.GIB})
    monkeypatch.setattr(builder.shutil, "disk_usage", lambda *_: SimpleNamespace(free=64 * builder.GIB))
    calls = []
    def open_original(request, **kwargs):
        calls.append(request.full_url)
        return Response(assets[request.full_url])
    monkeypatch.setattr(builder.urllib.request, "urlopen", open_original)
    record = {"schema": "resonance-acestep-runtime-preparation/1", "status": "PREPARED_RUNTIME",
              "product_sha": builder.PRODUCT_SHA, "input_sha256": builder.INPUT_SHA256,
              "files": builder._inventory(stage)}
    builder.COMMON._json(work / "prepared-runtime.json", record)
    original_sha = digest((work / "prepared-runtime.json").read_bytes())
    return SimpleNamespace(work=work, stage=stage, output=tmp_path / "published",
                           record=record, checksum=original_sha, calls=calls,
                           pins=synthetic, assets=assets)


def finish(builder, prepared):
    return builder.complete(prepared.work, prepared.output, preparation_sha256=prepared.checksum,
                            accept_reviewed_inputs=True)


def test_complete_streams_original_assets_and_preserves_code_before_real_seal(builder, prepared):
    expected_code = (prepared.stage / "checkpoints/acestep-v15-turbo/configuration_acestep_v15.py").read_bytes()
    actual = finish(builder, prepared)
    assert actual["status"] == "PREPARED"
    assert actual["windows_inference"] == "NOT_RUN"
    assert len(prepared.calls) == 18
    assert not prepared.stage.exists()
    model = LocalModelManifest.load(prepared.output / builder.MANIFEST, engine="ace-step")
    assert model.verify(require_complete=True, require_unlinked=True)["manifest_sha256"] == actual["manifest_sha256"]
    assert model.settings["chunk_seconds"] == 10
    assert model.settings["inference_steps"] == 8
    assert model.settings["device"] == "cpu"
    assert (prepared.output / "checkpoints/acestep-v15-turbo/configuration_acestep_v15.py").read_bytes() == expected_code
    original = next(row for row in prepared.pins["model"]["files"] if row["path"].endswith("configuration_acestep_v15.py"))
    assert (prepared.output / "provenance/original-model-code" / original["path"]).read_bytes() == prepared.assets[original["url"]]


@pytest.mark.parametrize("damage", ["runtime", "record", "record-rehashed", "unexpected"])
def test_captured_runtime_change_refuses_before_any_model_download(builder, prepared, damage):
    record_path = prepared.work / "prepared-runtime.json"
    if damage in ("runtime", "record-rehashed"):
        (prepared.stage / "runtime/python.exe").write_bytes(b"substituted executable fixture")
    if damage in ("record", "record-rehashed"):
        record = json.loads(record_path.read_text())
        record["files"] = builder._inventory(prepared.stage)
        record["unreviewed"] = True
        record_path.write_text(json.dumps(record))
    if damage == "unexpected":
        (prepared.stage / "unlisted.py").write_text("changed")
    with pytest.raises(ValueError):
        finish(builder, prepared)
    assert prepared.calls == []
    assert not prepared.output.exists()



@pytest.mark.parametrize("damage", ["runtime", "unexpected", "model"])
def test_change_during_model_download_cannot_be_resealed(builder, prepared, monkeypatch, damage):
    changed = False
    class ChangedDuringRead(Response):
        def read(self, count=-1):
            nonlocal changed
            if len(prepared.calls) == 2 and not changed:
                if damage == "runtime":
                    (prepared.stage / "runtime/python.exe").write_bytes(b"substituted during download")
                elif damage == "unexpected":
                    (prepared.stage / "unadmitted-extra.py").write_bytes(b"unexpected executable source")
                else:
                    first = prepared.pins["model"]["files"][0]
                    builder._model_destination(prepared.stage, first).write_bytes(b"changed downloaded model")
                changed = True
            return super().read(count)
    def open_original(request, **kwargs):
        prepared.calls.append(request.full_url)
        return ChangedDuringRead(prepared.assets[request.full_url])
    monkeypatch.setattr(builder.urllib.request, "urlopen", open_original)
    with pytest.raises(ValueError, match="captured complete runtime changed"):
        finish(builder, prepared)
    assert changed
    assert len(prepared.calls) == 18
    assert not prepared.output.exists()
    assert not (prepared.stage / builder.MANIFEST).exists()
    assert prepared.stage.is_dir()
    assert digest((prepared.work / "prepared-runtime.json").read_bytes()) == prepared.checksum

def test_existing_final_destination_survives(builder, prepared):
    prepared.output.mkdir()
    retained = prepared.output / "owner.txt"
    retained.write_bytes(b"keep")
    with pytest.raises(ValueError):
        finish(builder, prepared)
    assert retained.read_bytes() == b"keep"
    assert prepared.calls == []
    assert prepared.stage.is_dir()


@pytest.mark.parametrize("method", ["runtime", "complete"])
def test_explicit_acceptance_is_required_before_any_acquisition(builder, tmp_path, method):
    with pytest.raises(ValueError, match="Explicitly"):
        if method == "runtime":
            builder.prepare_runtime(tmp_path / "new", accept_reviewed_inputs=False)
        else:
            builder.complete(tmp_path / "new", tmp_path / "out",
                             preparation_sha256="0" * 64, accept_reviewed_inputs=False)
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize("exit_code", [0, 7])
def test_public_observer_preserves_real_owned_exit_and_unicode_bytes(exit_code):
    from carr_library.audio import engines
    probe = load("ace_actual_observer_contract", "scripts/windows_acestep_qualification.py")
    message = ("x" * 70000 + " Unicode Україна 🧪").encode("utf-8")
    code = ("import sys;message=('x'*70000+' Unicode Україна 🧪').encode('utf-8');"
            "sys.stderr.buffer.write(message);sys.stderr.flush();"
            "print('exact stdout');sys.exit(" + str(exit_code) + ")")
    observations = []
    original_start, original_stop = engines.start_owned_process, engines.stop_owned_process
    with probe.observe_public_worker(SimpleNamespace(_ACESTEP_WORKER=code), observations):
        if exit_code:
            with pytest.raises(engines.EngineUnavailable, match="exit code 7"):
                engines._run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code], timeout=10)
        else:
            assert engines._run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code], timeout=10).strip() == b"exact stdout"
    assert engines.start_owned_process is original_start
    assert engines.stop_owned_process is original_stop
    assert len(observations) == 1
    actual = observations[0]
    assert actual["returncode"] == exit_code
    assert actual["total_stderr_bytes"] == len(message)
    assert actual["retained_bytes"] == probe.MAX_TAIL
    assert actual["tail_sha256"] == digest(message[-probe.MAX_TAIL:])
    assert actual["stderr_tail"] == message[-probe.MAX_TAIL:].decode("utf-8", "backslashreplace")



@pytest.mark.parametrize("phase,version,pointer_bytes,platform,allowed", [
    ("imports", (3, 11, 18), 8, "nt", True),
    ("imports", (3, 11, 9), 8, "nt", False),
    ("render", (3, 11, 9), 8, "nt", True),
    ("render", (3, 11, 18), 8, "nt", False),
    ("imports", (3, 11, 18), 4, "nt", False),
    ("render", (3, 11, 9), 4, "nt", False),
    ("imports", (3, 11, 18), 8, "posix", False),
    ("render", (3, 11, 9), 8, "posix", False),
])
def test_cli_keeps_controller_and_bundled_native_interpreter_roles_distinct(
        tmp_path, monkeypatch, phase, version, pointer_bytes, platform, allowed):
    """Exercise CLI admission only; accepted callbacks perform no native work."""
    probe = load("ace_interpreter_role_contract", "scripts/windows_acestep_qualification.py")
    monkeypatch.setattr(probe, "os", SimpleNamespace(name=platform))
    monkeypatch.setattr(probe, "sys", SimpleNamespace(version_info=version))
    monkeypatch.setattr(probe, "struct", SimpleNamespace(calcsize=lambda format: pointer_bytes))
    calls = []
    def entered(actual):
        calls.append(actual.phase)
        return {"status": "SYNTHETIC_ROLE_ONLY", "phase": actual.phase}
    monkeypatch.setattr(probe, "native_imports", entered)
    monkeypatch.setattr(probe, "render", entered)
    report = tmp_path / "report.json"
    arguments = [phase, "--root", str(tmp_path / "native"),
        "--product", str(tmp_path / "product"), "--report", str(report)]
    if allowed:
        assert probe.main(arguments) == 0
        assert calls == [phase]
        assert report.exists() is (phase == "render")
        if report.exists():
            assert json.loads(report.read_text())["status"] == "SYNTHETIC_ROLE_ONLY"
    else:
        with pytest.raises(SystemExit) as rejected:
            probe.main(arguments)
        assert rejected.value.code == 2
        assert calls == [] and not report.exists()


@pytest.mark.parametrize("external", [False, True])
def test_native_origin_observations_survive_the_actual_guard_without_admitting_external_modules(
        tmp_path, monkeypatch, capsys, external):
    """Exercise the real origin classifier with synthetic observed module rows."""
    probe = load("ace_native_observation_contract", "scripts/windows_acestep_qualification.py")
    original = load("ace_original_native_guard_contract", "scripts/public_windows_asr_probe.py")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    module = (tmp_path / "external" if external else runtime) / "VCOMP140.DLL"
    rows = [{"name": "VCOMP140.DLL", "path": str(module), "vc_or_openmp": True,
             "in_bundled_runtime": not external, "sha256": "a" * 64}]
    def observed(actual):
        assert actual == runtime
        return rows
    monkeypatch.setattr(original, "loaded_modules", observed)
    report = {"status": "RUNNING", "model_inference": "NOT_RUN"}
    destination = tmp_path / "native-imports.json"
    native = {"require_bundled_native_modules": original.require_bundled_native_modules}
    if external:
        with pytest.raises(ValueError, match="outside the acquired runtime during ACE CPU imports: VCOMP140.DLL"):
            probe.require_native_origins(native, report, runtime, destination)
        saved = json.loads(destination.read_text(encoding="utf-8"))
        assert saved == report == json.loads(capsys.readouterr().out)
        assert saved["status"] == "FAIL" and saved["failed_boundary"] == "bundled-native-modules"
        assert saved["type"] == "ValueError" and saved["phase"] == "imports"
        assert saved["external_vc_or_openmp_modules"] == rows
    else:
        assert probe.require_native_origins(native, report, runtime, destination) is None
        assert report["status"] == "RUNNING" and not destination.exists()
        assert capsys.readouterr().out == ""
        assert report["external_vc_or_openmp_modules"] == []
    assert report["loaded_native_modules"] == rows
    assert report["loaded_vc_or_openmp_all_bundled"] is (not external)
    assert report["native_closure_observations"][0]["loaded_native_modules"] == rows
    assert report["native_closure_observations"][0]["phase"] == "ACE CPU imports"
    assert report["model_inference"] == "NOT_RUN"


def _write_openmp_fixture(builder, fixture, *, changes=None, extra=()):
    """Real format-v2 ZIP/zstd/tar; all model/DLL/notice bytes are explicit inert fixtures."""
    files = dict(fixture.files)
    for name, raw in (changes or {}).items():
        if raw is None:
            del files[name]
        else:
            files[name] = raw
    stem = fixture.pin["filename"][:-6]
    with ZipFile(fixture.package, "w") as archive:
        archive.writestr("metadata.json", json.dumps({"conda_pkg_format_version": 2}).encode())
        for component in ("info", "pkg"):
            raw_tar = io.BytesIO()
            with builder.NATIVE.tarfile.open(fileobj=raw_tar, mode="w") as tar:
                for name, raw in files.items():
                    if (component == "info") != name.startswith("info/"):
                        continue
                    member = builder.NATIVE.tarfile.TarInfo(name)
                    member.size = len(raw)
                    tar.addfile(member, io.BytesIO(raw))
                if component == "pkg":
                    for member in extra:
                        tar.addfile(member, io.BytesIO(b"x") if member.isfile() else None)
            archive.writestr(component + "-" + stem + ".tar.zst",
                             builder.NATIVE.zstandard.ZstdCompressor().compress(raw_tar.getvalue()))
    fixture.pin["bytes"] = fixture.package.stat().st_size
    fixture.pin["sha256"] = digest(fixture.package.read_bytes())


@pytest.fixture
def openmp_fixture(builder, tmp_path):
    original = builder.inputs()[0]["openmp"]
    pin = json.loads(json.dumps(original))
    dll = b"MZ inert synthetic OpenMP bytes; never loaded or executed."
    files = {
        "Library/bin/vcomp140.dll": dll,
        "vcomp140.dll": dll,
        "info/licenses/LICENSE.DOCX": b"Original synthetic DOCX notice bytes.",
        "info/licenses/LICENSE.RTF": b"Original synthetic RTF notice bytes.",
        "info/licenses/LICENSE.TXT": b"Original synthetic plain notice bytes.",
        "info/index.json": json.dumps({"name": pin["package"], **{
            name: pin[name] for name in ("version", "build", "build_number", "subdir", "license")}}).encode(),
        "info/about.json": json.dumps({"license": pin["license"], "scope": "synthetic test"}).encode(),
        "info/unselected.txt": b"Other ordinary archive metadata is inventoried, not installed.",
    }
    for name, item in pin["selected_original_files"].items():
        item["bytes"], item["sha256"] = len(files[name]), digest(files[name])
    pin["duplicate_original_dll"].update(bytes=len(dll), sha256=digest(dll))
    pin["original_file_count"] = len(files)
    pin["original_file_bytes"] = sum(map(len, files.values()))
    stage = tmp_path / "companion"
    (stage / "runtime").mkdir(parents=True)
    (stage / "runtime/vcruntime140.dll").write_bytes(b"Existing VC14 supplement fixture remains unchanged.")
    fixture = SimpleNamespace(pin=pin, files=files, package=tmp_path / pin["filename"], stage=stage)
    _write_openmp_fixture(builder, fixture)
    return fixture


def test_openmp_addon_retains_original_dll_all_three_notices_and_existing_supplement(builder, openmp_fixture):
    fixture = openmp_fixture
    original = fixture.package.read_bytes()
    existing = (fixture.stage / "runtime/vcruntime140.dll").read_bytes()
    report = builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    for name, item in fixture.pin["selected_original_files"].items():
        assert (fixture.stage / item["destination"]).read_bytes() == fixture.files[name]
    assert report["native_loading"] == "NOT_RUN" and report["distribution"] == "NOT_CLEARED"
    assert report["original_dll_copies_equal"] is True
    assert fixture.package.read_bytes() == original
    assert (fixture.stage / "runtime/vcruntime140.dll").read_bytes() == existing
    builder._verify_openmp(fixture.stage, fixture.pin, report)


def test_openmp_addon_requires_the_independent_whole_archive_before_any_copy(builder, openmp_fixture):
    fixture = openmp_fixture
    raw = fixture.package.read_bytes()
    fixture.package.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(ValueError, match="OpenMP archive"):
        builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    assert not (fixture.stage / "runtime/vcomp140.dll").exists()
    assert not (fixture.stage / "notices").exists()


@pytest.mark.parametrize("name", ("Library/bin/vcomp140.dll", "vcomp140.dll",
                                  "info/licenses/LICENSE.DOCX", "info/licenses/LICENSE.RTF",
                                  "info/licenses/LICENSE.TXT"))
def test_openmp_member_pins_cannot_be_replaced_by_resealing_a_synthetic_container(builder, openmp_fixture, name):
    fixture = openmp_fixture
    changed = bytes([fixture.files[name][0] ^ 1]) + fixture.files[name][1:]
    _write_openmp_fixture(builder, fixture, changes={name: changed})
    with pytest.raises(ValueError, match="independent pin"):
        builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    assert not (fixture.stage / "runtime/vcomp140.dll").exists()
    assert not (fixture.stage / "notices").exists()


@pytest.mark.parametrize("damage", ("missing-notice", "traversal", "alias", "link"))
def test_openmp_incomplete_alias_or_linked_inventory_is_refused_before_install(builder, openmp_fixture, damage):
    fixture = openmp_fixture
    if damage == "missing-notice":
        _write_openmp_fixture(builder, fixture, changes={"info/licenses/LICENSE.TXT": None})
    else:
        name = "../escape" if damage == "traversal" else "Library/bin/VCOMP140.DLL" if damage == "alias" else "linked"
        member = builder.NATIVE.tarfile.TarInfo(name)
        member.size = 1
        if damage == "link":
            member.type = builder.NATIVE.tarfile.SYMTYPE
            member.linkname = "outside"
            member.size = 0
        _write_openmp_fixture(builder, fixture, extra=(member,))
    with pytest.raises(ValueError):
        builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    assert not (fixture.stage / "runtime/vcomp140.dll").exists()
    assert not (fixture.stage / "notices").exists()


def test_openmp_addon_never_overwrites_an_existing_runtime_file(builder, openmp_fixture):
    fixture = openmp_fixture
    destination = fixture.stage / "runtime/vcomp140.dll"
    destination.write_bytes(b"Other existing runtime authority.")
    with pytest.raises(FileExistsError):
        builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    assert destination.read_bytes() == b"Other existing runtime authority."
    assert not (fixture.stage / "notices").exists()


@pytest.mark.parametrize("relative", ("runtime/vcomp140.dll", "notices/vcomp14/LICENSE.TXT",
                                      "provenance/vcomp14/source.json"))
def test_openmp_original_authority_survives_later_preparation_work(builder, openmp_fixture, relative):
    fixture = openmp_fixture
    report = builder._stage_openmp(fixture.package, fixture.stage, fixture.pin)
    target = fixture.stage / relative
    target.write_bytes(target.read_bytes() + b" changed after original admission")
    with pytest.raises(ValueError, match="OpenMP"):
        builder._verify_openmp(fixture.stage, fixture.pin, report)

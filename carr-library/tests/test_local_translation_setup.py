"""First-party setup transaction contracts; no model or Windows execution.

Real files, hashes, source closure and no-replace publication are exercised.
Network/large builder/native host admission are explicit small unit seams;
the separate Windows qualification supplies execution authority.
"""
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import local_translation_setup as setup
from carr_library import local_translation_runtime as runtime

ROOT = Path(__file__).resolve().parents[1]


def test_download_consent_precedes_all_setup_access(tmp_path, monkeypatch):
    access = Mock(side_effect=AssertionError("No setup access before consent"))
    monkeypatch.setattr(setup, "_sources", access)
    monkeypatch.setattr(setup, "_host", access)
    with pytest.raises(PermissionError, match="Approve"):
        setup.prepare(tmp_path / "new", approved=False)
    access.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_missing_qualified_receipt_refuses_before_network_or_files(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset())
    access = Mock(side_effect=AssertionError("No preparation for an unqualified manifest"))
    monkeypatch.setattr(setup, "_host", access)
    monkeypatch.setattr(setup, "_sources", access)
    with pytest.raises(runtime.LocalTranslationUnavailable, match="awaiting"):
        setup.prepare(tmp_path / "new", approved=True)
    access.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_download_records_retain_original_model_runtime_and_four_wheel_admission():
    lock = json.loads((ROOT / "packaging/madlad-owner-inputs.json").read_bytes())
    source = {"lock": lock,
        "python": json.loads((ROOT / "packaging/windows-python.json").read_bytes()),
        "native": json.loads((ROOT / "packaging/native-runtime/source-lock.json").read_bytes())}
    rows = dict(setup._records(source))
    assert len(rows) == 14
    assert len({row["url"] for row in rows.values()}) == len(rows)
    assert all(row["url"].startswith("https://") for row in rows.values())
    assert rows["python.tar.gz"]["sha256"] == lock["python_archive_sha256"]
    assert rows["native.conda"]["bytes"] == source["native"]["package"]["size"]
    for pin in lock["wheels"].values():
        row = rows["wheels/" + pin["filename"]]
        assert row["sha256"] == pin["sha256"]
        assert row["url"].endswith("/" + pin["filename"])
    for name, pin in lock["model"]["files"].items():
        row = rows["model/" + name]
        assert row["sha256"] == pin["sha256"] and row["maximum_bytes"] == pin["maximum_bytes"]
        assert "/" + lock["model"]["revision"] + "/" in row["url"]
        assert row["url"].startswith("https://huggingface.co/" + lock["model"]["repository"] + "/")
    assert rows["model/model.bin"]["bytes"] == 2950208329
    assert rows["model/spiece.model"]["bytes"] == 4427844
    assert "bytes" not in rows["model/config.json"]
    assert "bytes" not in rows["model/shared_vocabulary.json"]
    assert "bytes" not in rows["model/README.md"]


@pytest.fixture
def source_closure(tmp_path, monkeypatch):
    from carr_library import installed_setup
    root = tmp_path / "installed"
    directory = root / setup.DIRECTORY
    lock = json.loads((ROOT / "packaging/madlad-owner-inputs.json").read_bytes())
    names = set(setup.SOURCE_PINS) | {"packaging/build_windows_bundle.py"}
    names.update("packaging/runtime-notices/" + name for name in setup.NOTICE_PINS)
    names.update("src/carr_library/" + name for name in lock["support_blobs"])
    files = {}
    for name in names:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        source = ROOT / name
        prefix = "src/carr_library/"
        if name.startswith(prefix) and name[len(prefix):] in lock["support_blobs"]:
            source = ROOT / "packaging/madlad-support/carr_library" / name[len(prefix):]
        raw = source.read_bytes()
        path.write_bytes(raw)
        files[setup.DIRECTORY + "/" + name] = sha256(raw).hexdigest()
    manifest = root / "bundle-manifest.json"
    manifest.write_text(json.dumps({"files": files}), encoding="utf-8")
    monkeypatch.setattr(installed_setup, "_running_installation", lambda: (root, root / ".venv"))
    monkeypatch.setattr(setup, "application_lease", lambda **kwargs: nullcontext())
    monkeypatch.setattr(setup, "_manifest", lambda actual: json.loads(manifest.read_bytes()))
    return root, directory, manifest, names


def test_all_real_shipped_builder_sources_are_admitted_without_import_or_execution(source_closure):
    root, directory, _manifest, names = source_closure
    assert len(names) == 36
    with setup._sources(lambda: False) as observed:
        assert observed["root"] == root and observed["directory"] == directory
        assert observed["lock"]["server"]["git_blob"] == setup.SOURCE_PINS["scripts/res09_madlad_diagnostic.py"]
        assert observed["lock"]["model"]["repository"] == runtime.MODEL
    assert set(path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()) == names


def test_shipped_builder_publishes_a_real_small_tree_with_its_retained_helper(source_closure, tmp_path):
    _root, directory, _manifest, _names = source_closure
    with setup._sources(lambda: False):
        publisher = runpy.run_path(str(directory / "packaging/build_windows_bundle.py"))["publish_bundle"]
        stage, output = tmp_path / "stage", tmp_path / "published"
        stage.mkdir()
        (stage / "exact.txt").write_bytes(b"retained tiny publication\n")
        publisher(stage, output)
        assert not stage.exists() and (output / "exact.txt").read_bytes() == b"retained tiny publication\n"
        stage.mkdir()
        (stage / "replacement.txt").write_bytes(b"must remain staged")
        with pytest.raises(FileExistsError):
            publisher(stage, output)
        assert (output / "exact.txt").read_bytes() == b"retained tiny publication\n"
        assert (stage / "replacement.txt").read_bytes() == b"must remain staged"


@pytest.mark.parametrize("change", ["missing", "extra", "altered", "rehashed-controller", "rehashed-lock", "rehashed-support"])
def test_builder_source_refusals_precede_any_owned_setup_child(source_closure, change):
    _root, directory, manifest, _names = source_closure
    name = "scripts/madlad_companion.py"
    path = directory / name
    if change == "missing":
        path.unlink()
    elif change == "extra":
        (directory / "unlisted.py").write_text("raise RuntimeError('must not execute')", encoding="utf-8")
    else:
        if change in ("rehashed-lock", "rehashed-support"):
            name = ("packaging/madlad-owner-inputs.json" if change == "rehashed-lock"
                    else "src/carr_library/audio/model_manifest.py")
            path = directory / name
        path.write_bytes(path.read_bytes() + b"\n# synthetic modification\n")
        if change.startswith("rehashed"):
            value = json.loads(manifest.read_bytes())
            value["files"][setup.DIRECTORY + "/" + name] = sha256(path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(value), encoding="utf-8")
    entered = []
    with pytest.raises((ValueError, runtime.LocalTranslationUnavailable)):
        with setup._sources(lambda: False):
            entered.append(True)
    assert entered == []


@pytest.fixture
def transaction(tmp_path, monkeypatch):
    from carr_library import local_companion_host as host
    from carr_library import local_companion_install as bridge
    app = tmp_path / "app"
    app.mkdir()
    sources = app / "source-layout"
    sources.mkdir()
    payload = b"synthetic complete package\n"
    manifest = json.dumps({"files": {"fixture.bin": sha256(payload).hexdigest()}},
                          sort_keys=True).encode("utf-8")
    checksum = sha256(manifest).hexdigest()
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset({checksum}))
    monkeypatch.setattr(setup, "_host", lambda: None)
    calls, progress, selected = [], [], []
    flags = {"bad_manifest": False, "bad_payload": False, "cancel": False,
             "cancel_after_admission": False, "host_refused": False, "worker_failure": False,
             "replace_parent": False, "replace_stage": False}

    @contextmanager
    def sources_context(cancelled):
        runtime._cancel(cancelled)
        yield {"root": app, "directory": sources}
    monkeypatch.setattr(setup, "_sources", sources_context)
    tiny = b"unit transport bytes"
    tool = {"url": "https://example.invalid/setup_tool-1.0-py3-none-any.whl",
            "sha256": sha256(tiny).hexdigest(), "maximum_bytes": len(tiny), "bytes": len(tiny)}
    model = {**tool, "url": "https://example.invalid/immutable/model.bin"}
    monkeypatch.setattr(setup, "SETUP_WHEELS", (tool,))
    monkeypatch.setattr(setup, "_records", lambda source: [
        ("setup-wheels/setup_tool-1.0-py3-none-any.whl", tool), ("model/model.bin", model)])

    def acquire(record, path, *, cancelled, progress):
        runtime._cancel(cancelled)
        assert record["sha256"] == sha256(tiny).hexdigest()
        progress({"phase": "download", "filename": path.name, "received_bytes": 0,
                  "total_bytes": len(tiny), "maximum_bytes": len(tiny)})
        runtime._cancel(cancelled)
        path.write_bytes(tiny)
        progress({"phase": "verified", "filename": path.name, "received_bytes": len(tiny),
                  "total_bytes": len(tiny), "maximum_bytes": len(tiny)})
        calls.append(("download", path))
        return {"path": path, "bytes": len(tiny), "sha256": record["sha256"], "source": "download"}
    monkeypatch.setattr(bridge, "acquire_pinned", acquire)

    def install_tools(python, wheels, target, *, cancelled):
        runtime._cancel(cancelled)
        assert len(wheels) == 1 and wheels[0]["path"].read_bytes() == tiny
        target.mkdir()
        calls.append(("tools", target))
        return {"target": target, "files": 0}
    monkeypatch.setattr(bridge, "install_setup_wheels", install_tools)

    def run(argv, *, cwd, env, cancelled, timeout, max_output_bytes, watch, max_staging_files, on_status):
        runtime._cancel(cancelled)
        assert argv[1:6] == ["-I", "-B", "-X", "utf8", "-c"]
        assert argv[6] == setup.BOOTSTRAP and "import carr_library" in argv[6]
        assert watch == (cwd,)
        # The watched directory includes original model bytes and its prepared
        # copy. A one-MiB log limit must never be used as this staging allowance.
        assert max_output_bytes == 8 * 1024**3 and max_staging_files == 40960
        assert timeout in (120, 900)
        if flags["worker_failure"]:
            raise RuntimeError("synthetic owned builder failure")
        target = Path(argv[argv.index("--output") + 1])
        target.mkdir()
        if timeout == 900:
            (target / "fixture.bin").write_bytes(payload if not flags["bad_payload"] else b"changed")
            (target / "companion-manifest.json").write_bytes(
                manifest if not flags["bad_manifest"] else b"unqualified manifest")
        calls.append(("worker", argv, target))
        on_status("setup_finished")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(bridge, "run_setup", run)

    def verify(root, *, expected_sha256, cancelled):
        runtime._cancel(cancelled)
        raw = (root / "companion-manifest.json").read_bytes()
        if sha256(raw).hexdigest() != expected_sha256 or (root / "fixture.bin").read_bytes() != payload:
            raise ValueError("synthetic package differs from retained exact admission")
        if flags["replace_parent"]:
            moved = tmp_path.with_name(tmp_path.name + "-retained")
            tmp_path.rename(moved)
            tmp_path.mkdir()
            (tmp_path / "unrelated.txt").write_bytes(b"retain substituted parent")
            # Also substitute the old temporary path: cleanup must not delete it.
            replacement = tmp_path / root.parent.name
            replacement.mkdir()
            (replacement / "unrelated.txt").write_bytes(b"retain substituted stage parent")
        if flags["replace_stage"]:
            root.rename(root.with_name("retained-prepared"))
            root.mkdir()
            (root / "unexpected.txt").write_bytes(b"not the verified stage")
        return {"manifest_sha256": checksum, "files": 1}
    @contextmanager
    def tools_context():
        yield {"madlad_companion.py": {"verify": verify}}
    monkeypatch.setattr(runtime, "_tools", tools_context)
    @contextmanager
    def admission(kind, root, *, expected_manifest_sha256, cancelled):
        assert kind == "translation" and expected_manifest_sha256 == checksum
        runtime._cancel(cancelled)
        calls.append(("host", root))
        if flags["host_refused"]:
            raise ValueError("synthetic installed host refusal")
        yield {}
        if flags["cancel_after_admission"]:
            flags["cancel"] = True
    monkeypatch.setattr(host, "admitted_companion_host", admission)
    def choose(root, *, cancelled):
        verify(root, expected_sha256=checksum, cancelled=cancelled)
        selected.append(root)
        return {"root": str(root), "manifest_sha256": checksum}
    monkeypatch.setattr(runtime, "choose_companion", choose)
    monkeypatch.setattr(setup.shutil, "disk_usage", lambda path: SimpleNamespace(free=20 * 1024**3))
    return SimpleNamespace(parent=tmp_path, app=app, destination=tmp_path / "new-translator",
        checksum=checksum, payload=payload, calls=calls, progress=progress, selected=selected, flags=flags,
        cancelled=lambda: flags["cancel"])


def test_first_party_transaction_publishes_exact_verified_package_then_selects(transaction):
    t = transaction
    report = setup.prepare(t.destination, approved=True, cancelled=t.cancelled, progress=t.progress.append)
    assert report["status"] == "VERIFIED" and report["outcome"] == "INSTALLED"
    assert report["runtime_started"] is False
    from carr_library.progress import ProgressHub, finish_result
    reporter = ProgressHub().start("Local translator setup")
    assert finish_result(reporter, report).state == "complete"
    assert report["manifest_sha256"] == t.checksum and t.selected == [t.destination]
    assert (t.destination / "fixture.bin").read_bytes() == t.payload
    assert {path.name for path in t.parent.iterdir()} == {"app", "new-translator"}
    assert [row[0] for row in t.calls] == ["download", "download", "tools", "worker", "worker", "host"]
    assert t.progress[-1] == {"phase": "installed"}
    assert not any(t.parent.glob(".resonance-translation-*"))


@pytest.mark.parametrize("flag", ["bad_manifest", "bad_payload", "host_refused", "worker_failure",
                                  "cancel_after_admission"])
def test_failed_or_cancelled_preparation_never_publishes_or_selects(transaction, flag):
    t = transaction
    t.flags[flag] = True
    with pytest.raises((ValueError, RuntimeError, InterruptedError)):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled, progress=t.progress.append)
    assert not t.destination.exists() and t.selected == []
    assert list(t.parent.iterdir()) == [t.app]
    assert {"phase": "installed"} not in t.progress


def test_changed_parent_after_verification_cannot_redirect_publication_or_cleanup(transaction):
    t = transaction
    t.flags["replace_parent"] = True
    with pytest.raises((ValueError, OSError)):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled, progress=t.progress.append)
    assert not t.destination.exists() and t.selected == []
    assert (t.parent / "unrelated.txt").read_bytes() == b"retain substituted parent"
    replacement, = t.parent.glob(".resonance-translation-*")
    assert (replacement / "unrelated.txt").read_bytes() == b"retain substituted stage parent"
    moved = t.parent.with_name(t.parent.name + "-retained")
    retained, = moved.glob(".resonance-translation-*")
    assert (retained / "prepared/fixture.bin").read_bytes() == t.payload
    assert {"phase": "installed"} not in t.progress


def test_changed_verified_stage_is_never_published_or_selected(transaction):
    t = transaction
    t.flags["replace_stage"] = True
    with pytest.raises(ValueError, match="stage changed"):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled, progress=t.progress.append)
    assert not t.destination.exists() and t.selected == []
    assert list(t.parent.iterdir()) == [t.app]
    assert {"phase": "installed"} not in t.progress


def test_cancel_during_first_download_does_not_start_any_setup_child(transaction):
    t = transaction
    def progress(row):
        t.progress.append(row)
        if row["phase"] == "download":
            t.flags["cancel"] = True
    with pytest.raises(InterruptedError):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled, progress=progress)
    assert t.calls == [] and t.selected == []
    assert list(t.parent.iterdir()) == [t.app]


def test_existing_destination_is_never_changed_by_first_party_setup(transaction):
    t = transaction
    t.destination.mkdir()
    marker = t.destination / "existing.txt"
    marker.write_bytes(b"retain unrelated folder")
    with pytest.raises(FileExistsError):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled)
    assert marker.read_bytes() == b"retain unrelated folder"
    assert t.calls == [] and t.selected == []


def test_low_free_space_refuses_before_any_model_download(transaction, monkeypatch):
    t = transaction
    monkeypatch.setattr(setup.shutil, "disk_usage",
                        lambda path: SimpleNamespace(free=setup.MINIMUM_FREE_BYTES - 1))
    with pytest.raises(OSError, match="seven GiB"):
        setup.prepare(t.destination, approved=True, cancelled=t.cancelled)
    assert t.calls == [] and t.selected == []
    assert list(t.parent.iterdir()) == [t.app]


def test_app_directory_is_never_a_companion_installation_target(transaction):
    t = transaction
    with pytest.raises(ValueError, match="outside"):
        setup.prepare(t.app / "new-translator", approved=True, cancelled=t.cancelled)
    assert t.calls == [] and t.selected == []
    assert list(t.app.iterdir()) == [t.app / "source-layout"]


@pytest.mark.parametrize("language", ["en", "uk"])
def test_real_byte_and_phase_progress_has_translated_native_status_text(language):
    from carr_library.ui.translation_labels import UK
    translate = lambda text, **values: (UK.get(text, text) if language == "uk" else text).format(**values)
    value = setup.progress_message({"phase": "download", "file_index": 3, "file_count": 14,
                                    "received_bytes": 5 * 1024**2}, translate=translate)
    assert "3" in value and "14" in value and "5.0" in value
    for phase in ("setup-tools", "native-runtime", "assembling", "verifying", "installed"):
        text = setup.progress_message({"phase": phase}, translate=translate)
        assert text and (text in UK.values() if language == "uk" else text in UK)


def test_owned_cleanup_failure_preserves_the_original_worker_error(tmp_path, monkeypatch):
    info = tmp_path.lstat()
    original = InterruptedError("actual acquisition cancellation")
    remover = Mock(side_effect=OSError("synthetic owned cleanup refusal"))
    monkeypatch.setattr(setup.shutil, "rmtree", remover)
    with pytest.raises(InterruptedError) as caught:
        with setup._working_directory(tmp_path, (info.st_dev, info.st_ino)) as work:
            marker = work / "retained-input"
            marker.write_bytes(b"owned incomplete acquisition")
            raise original
    assert caught.value is original
    assert any("cleanup also failed" in note for note in original.__notes__)
    assert marker.read_bytes() == b"owned incomplete acquisition"
    remover.assert_called_once_with(work)

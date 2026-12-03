"""Real file/owner boundaries for the optional local-native installer bridge.

The core and DLL bytes below are explicitly synthetic. File inventories, the
unchanged maintenance transaction, cancellation and harmless owned children are
real; no case claims native library loading or Inno execution.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = load("local_native_original_installer_tests", Path(__file__).with_name("test_standard_installer.py"))
build = base.build
bridge = load("local_native_bridge_contract", ROOT / "packaging/windows_installer/local_native_bootstrap.py")
payload = base.payload


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()


@pytest.fixture
def native_plan(tmp_path, payload, monkeypatch):
    core, _ = payload
    toolkit = core / "tools/native-setup"
    toolkit.mkdir(parents=True)
    for name in ("setup_local_native.py", "prepare_native_runtime.py", "add_native_runtime.py",
                 "install_windows.py", "setup-dependencies.json",
                 "native-runtime/pe-compatibility.json", "native-runtime/README.txt"):
        target = toolkit / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / "packaging" / name).read_bytes())
    (core / "SetupLocalNative.cmd").write_bytes(b"SYNTHETIC unexecuted wrapper\n")
    (core / "LOCAL_NATIVE_SETUP.txt").write_bytes(b"Explicit synthetic file-admission fixture\n")
    original_files = {
        destination: ("SYNTHETIC, NOT EXECUTABLE: " + destination).encode()
        for destination in bridge.SELECTED.values()
    }
    lock = {"schema": 1, "selected_original_files": {
        name: {"destination": destination, "size": len(original_files[destination]),
               "sha256": checksum(original_files[destination])}
        for name, destination in bridge.SELECTED.items()}}
    lock_raw = encoded(lock)
    (toolkit / "native-runtime/source-lock.json").write_bytes(lock_raw)
    monkeypatch.setattr(bridge, "SOURCE_LOCK_SHA256", checksum(lock_raw))
    core_hash = base.reseal(core)
    document = json.loads((core / "bundle-manifest.json").read_bytes())
    contents = dict(original_files, **{
        "README.txt": (toolkit / "native-runtime/README.txt").read_bytes(),
        "provenance/source-lock.json": lock_raw,
        "provenance/pe-compatibility.json": (toolkit / "native-runtime/pe-compatibility.json").read_bytes(),
    })
    native = dict(schema=1, target="Windows x64", use_scope="private-local-installation",
                  source_lock_sha256=checksum(lock_raw),
                  files={name: checksum(raw) for name, raw in contents.items()})
    native_raw = encoded(native)
    contents["native-manifest.json"] = native_raw
    target = tmp_path / "synthetic prepared native Ω"
    shutil.copytree(core, target)
    for name, raw in contents.items():
        path = target / "native-runtime" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    augmented = dict(document, files=dict(document["files"]), bundled_native_runtime=True, bundled_ocr=False)
    augmented["files"].update({"native-runtime/" + name: checksum(raw) for name, raw in contents.items()})
    target_raw = encoded(augmented)
    (target / "bundle-manifest.json").write_bytes(target_raw)
    target_hash = checksum(target_raw)
    # This is the only synthetic authority seam: the exact tiny native lock.
    # The builder must use this same bridge instance, not a second real lock.
    real_load = build.load
    monkeypatch.setattr(build, "load", lambda name, path:
        bridge if name == "resonance_local_native_builder" else real_load(name, path))
    values = dict(core=core, core_sha256=core_hash, target=target,
                  target_raw=target_raw, target_sha256=target_hash,
                  native_raw=native_raw, native_sha256=checksum(native_raw),
                  native_files={name: checksum(raw) for name, raw in contents.items()})
    bridge.maintenance.bundle(target, target_hash)
    return values


def plan(value):
    return bridge.validate_plan(value["core"], value["core_sha256"],
        value["target_raw"], value["target_sha256"], value["native_raw"], value["native_sha256"])


def prepared_root(tmp_path, value):
    root = tmp_path / "owned program Ω"
    setup_raw = b"Explicit synthetic setup bytes"
    setup = checksum(setup_raw)
    bridge.maintenance.preflight(root, value["target_sha256"], setup)
    tools = root / "maintenance"
    tools.mkdir()
    (tools / "ResonanceSetup.exe").write_bytes(setup_raw)
    for name, original in bridge.maintenance.HELPERS.items():
        (tools / name).write_bytes(original.read_bytes())
    return root, setup


def prepare_args(value, root, setup, output):
    return (value["core"], value["core_sha256"],
            value["target"] / "bundle-manifest.json", value["target_sha256"],
            value["target"] / "native-runtime/native-manifest.json", value["native_sha256"],
            output, root, setup)


def allow_current_test_host(monkeypatch):
    original = bridge._setup
    def selected(value):
        result = original(value)
        result._require_windows = lambda _core: None
        return result
    monkeypatch.setattr(bridge, "_setup", selected)


def test_exact_plan_keeps_every_core_file_and_only_nine_original_native_files(native_plan):
    value = native_plan
    result = plan(value)
    assert result["native_files"] == value["native_files"]
    assert len(result["native_files"]) == 9
    assert result["target_manifest"]["files"] == json.loads(value["target_raw"])["files"]
    assert bridge.maintenance.bundle(value["core"], value["core_sha256"])["bundled_python"] is True


@pytest.mark.parametrize("change", ["core", "native", "unlisted", "native-bool", "target-bool", "source", "ocr"])
def test_rehashed_metadata_cannot_expand_the_predetermined_plan(native_plan, change):
    value = dict(native_plan)
    target, native = json.loads(value["target_raw"]), json.loads(value["native_raw"])
    if change == "core":
        target["files"]["README.txt"] = "0" * 64
    elif change == "native":
        native["files"]["bin/msvcp140.dll"] = "0" * 64
    elif change == "unlisted":
        native["files"]["bin/unrelated.dll"] = "0" * 64
    elif change == "native-bool":
        native["schema"] = True
    elif change == "target-bool":
        target["bundled_native_runtime"] = 1
    elif change == "source":
        target["source_commit"] = "b" * 40
    else:
        target["bundled_ocr"] = True
    value["native_raw"] = encoded(native)
    value["native_sha256"] = checksum(value["native_raw"])
    target["files"]["native-runtime/native-manifest.json"] = value["native_sha256"]
    value["target_raw"] = encoded(target)
    value["target_sha256"] = checksum(value["target_raw"])
    with pytest.raises(ValueError):
        plan(value)


def test_changed_core_bytes_and_wrong_independent_target_hash_are_refused(native_plan):
    value = dict(native_plan)
    value["target_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        plan(value)
    (native_plan["core"] / "README.txt").write_bytes(b"changed")
    with pytest.raises(ValueError):
        plan(native_plan)


def test_local_native_builder_embeds_only_transferable_bytes_and_text_authority(native_plan, tmp_path):
    value = native_plan
    out = tmp_path / "source setup Ω"
    result = build.prepare(value["core"], out, manifest_sha256=value["core_sha256"],
        local_native_bundle=value["target"], local_native_manifest_sha256=value["target_sha256"])
    assert result["bundle_manifest_sha256"] == value["target_sha256"]
    assert result["local_native_preparation"] == dict(schema=1,
        core_manifest_sha256=value["core_sha256"], target_manifest_sha256=value["target_sha256"],
        native_manifest_sha256=value["native_sha256"],
        bootstrap_sha256=bridge.maintenance.sha(out / "helpers/local_native_bootstrap.py"),
        embedded_native_binaries=False, explicit_download_consent_required=True,
        repair_reuses_exact_owned_runtime=True, native_preparation_verified=False)
    assert bridge.maintenance.inventory(out / "payload")[0] == bridge.maintenance.inventory(value["core"])[0]
    assert not (out / "payload/native-runtime").exists()
    assert (out / "helpers/local-native-target.json").read_bytes() == value["target_raw"]
    assert (out / "helpers/local-native-runtime.json").read_bytes() == value["native_raw"]
    assert set(result["maintenance_sha256"]) == set(bridge.maintenance.HELPERS)
    for name, original in bridge.maintenance.HELPERS.items():
        assert (out / "helpers" / name).read_bytes() == original.read_bytes()
    script = (out / "ResonanceSetup.iss").read_text(encoding="utf-8-sig")
    assert "NativeConsentPage.Values[0] := False;" in script
    assert "CARRLOCALNATIVE" in script and "CreateProcessW@kernel32.dll" in script
    assert "WaitForSingleObject@kernel32.dll" in script and "NativeProgress.Animate" in script
    assert "@@" not in script and "[UninstallDelete]" not in script
    file_lines = [line for line in script.splitlines() if line.startswith("Source: ")]
    assert all(str(value["target"]) not in line for line in file_lines)
    assert set(path.name for path in (out / "helpers").iterdir()) == (
        set(bridge.maintenance.HELPERS) |
        {"local_native_bootstrap.py", "local-native-target.json", "local-native-runtime.json"})
    assert not any(path.suffix.lower() == ".dll" for path in (out / "helpers").iterdir())


def test_builder_requires_both_target_inputs_and_preserves_output_on_refusal(native_plan, tmp_path):
    value = native_plan
    output = tmp_path / "refused"
    for arguments in (
        dict(local_native_bundle=value["target"]),
        dict(local_native_manifest_sha256=value["target_sha256"]),
        dict(local_native_bundle=value["target"], local_native_manifest_sha256="0" * 64),
    ):
        with pytest.raises(ValueError):
            build.prepare(value["core"], output, manifest_sha256=value["core_sha256"], **arguments)
        assert not output.exists()


def test_default_setup_keeps_the_existing_offline_mode_without_network_consent(payload, tmp_path):
    core, checksum_value = payload
    result = build.prepare(core, tmp_path / "offline", manifest_sha256=checksum_value)
    script = (tmp_path / "offline/ResonanceSetup.iss").read_text(encoding="utf-8-sig")
    assert "local_native_preparation" not in result
    assert "CARRLOCALNATIVE" not in script and "CreateProcessW@kernel32.dll" not in script
    assert "RunHelper('install', True)" in script and "RunHelper('uninstall', True)" in script


def test_no_approval_or_early_cancel_cannot_start_setup_or_modify_application(native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    original = bridge.maintenance.inventory(root)
    allow_current_test_host(monkeypatch)
    calls = []
    monkeypatch.setattr(bridge, "_run_owned", lambda *args, **kwargs: calls.append(args))
    output = tmp_path / "never prepared"
    with pytest.raises(ValueError, match="Explicit approval"):
        bridge.prepare(*prepare_args(native_plan, root, setup, output))
    with pytest.raises(bridge.PreparationCancelled):
        bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True, cancelled=lambda: True)
    assert calls == [] and not output.exists()
    assert bridge.maintenance.inventory(root) == original


def test_approved_original_worker_result_is_reverified_before_unchanged_install(native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    root_before = bridge.maintenance.inventory(root)
    core_before = bridge.maintenance.inventory(native_plan["core"])
    allow_current_test_host(monkeypatch)
    output, observed = tmp_path / "prepared independently", []
    def synthetic_child(command, work, cancelled, **_options):
        observed.append(command)
        shutil.copytree(native_plan["target"], output)
        return 123  # Explicit process-result seam; no native execution claim.
    monkeypatch.setattr(bridge, "_run_owned", synthetic_child)
    report = bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True)
    assert report["status"] == "PREPARED_NOT_INSTALLED"
    assert report["bundle_manifest_sha256"] == native_plan["target_sha256"]
    assert report["reused_installed_runtime"] is False
    assert observed[0][-1] == "--download"
    assert Path(observed[0][5]) == native_plan["core"].resolve(strict=True) / "tools/native-setup/setup_local_native.py"
    assert bridge.maintenance.inventory(root) == root_before
    assert bridge.maintenance.inventory(native_plan["core"]) == core_before
    # The exact existing installer consumes the result; its transaction is not replaced.
    result = bridge.maintenance.install(output, root, native_plan["target_sha256"], setup,
                                       runner=base.synthetic_bootstrap)
    assert result["operation"] == "install"
    assert bridge.maintenance.owned(root, native_plan["target_sha256"], setup)["files"] == \
        bridge.maintenance.inventory(root / "app")[0]


def test_changed_worker_output_refuses_install_and_retains_original(native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    before = bridge.maintenance.inventory(root)
    allow_current_test_host(monkeypatch)
    output = tmp_path / "changed prepared result"
    def changed_child(*_args, **_options):
        shutil.copytree(native_plan["target"], output)
        (output / "native-runtime/bin/msvcp140.dll").write_bytes(b"unadmitted")
        return 123
    monkeypatch.setattr(bridge, "_run_owned", changed_child)
    with pytest.raises(ValueError):
        bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True)
    assert bridge.maintenance.inventory(root) == before
    assert (output / "native-runtime/bin/msvcp140.dll").read_bytes() == b"unadmitted"


def test_stop_after_completed_preparation_retains_new_bundle_without_installing(native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    before = bridge.maintenance.inventory(root)
    allow_current_test_host(monkeypatch)
    output, state = tmp_path / "completed before stop", {"stopped": False}
    def completed_child(*_args, **_options):
        shutil.copytree(native_plan["target"], output)
        state["stopped"] = True
        return 123
    monkeypatch.setattr(bridge, "_run_owned", completed_child)
    with pytest.raises(bridge.PreparationCancelled):
        bridge.prepare(*prepare_args(native_plan, root, setup, output),
            approve_download=True, cancelled=lambda: state["stopped"])
    assert bridge.maintenance.inventory(root) == before
    bridge.maintenance.bundle(output, native_plan["target_sha256"])


def test_repair_reuses_only_the_exact_owned_supplement_without_download_approval(native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    bridge.maintenance.install(native_plan["target"], root, native_plan["target_sha256"], setup,
                               runner=base.synthetic_bootstrap)
    allow_current_test_host(monkeypatch)
    output, observed = tmp_path / "reused prepared result", []
    def reused_child(command, work, cancelled, **_options):
        observed.append((command, json.loads((work / "reuse.json").read_bytes())))
        shutil.copytree(native_plan["target"], output)
        return 123
    monkeypatch.setattr(bridge, "_run_owned", reused_child)
    report = bridge.prepare(*prepare_args(native_plan, root, setup, output))
    assert report["reused_installed_runtime"] is True
    assert "--download" not in observed[0][0] and "reuse" in observed[0][0]
    assert observed[0][1]["source"] == str((root / "app/native-runtime").resolve(strict=True))
    (root / "app/native-runtime/bin/msvcp140.dll").write_bytes(b"changed")
    with pytest.raises(ValueError, match="supplement changed"):
        bridge.reusable_runtime(plan(native_plan), root)


def test_ambiguous_work_replacement_is_retained_and_refuses_success(tmp_path):
    saved = None
    with pytest.raises(RuntimeError, match="directory changed"):
        with bridge.owned_work(tmp_path) as work:
            saved = work.with_name(work.name + "-retained")
            work.rename(saved)
            work.mkdir()
            (work / "foreign").write_bytes(b"do not remove")
    assert saved.is_dir() and (work / "foreign").read_bytes() == b"do not remove"


def test_cleanup_failure_preserves_the_original_error_and_retained_directory(tmp_path, monkeypatch):
    original = ValueError("original preparation failure")
    def fail(_path):
        raise PermissionError("retained open directory")
    with monkeypatch.context() as patcher:
        patcher.setattr(bridge.shutil, "rmtree", fail)
        with pytest.raises(ValueError) as caught:
            with bridge.owned_work(tmp_path) as work:
                raise original
    assert caught.value is original and work.is_dir()
    assert "cleanup also failed" in original.__notes__[0]
    shutil.rmtree(work)


def actual_process_api(observed):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    from carr_library.audio.capture_types import AudioCleanupPending
    from carr_library.audio.cleanup import pending_cleanup
    class ActualChild:
        def __init__(self, args, **options):
            options.pop("stdin_pipe")
            self.child = start_owned_process(args, **options)
            observed.append(self.child)
        def __getattr__(self, name):
            return getattr(self.child, name)
        def close(self):
            stop_owned_process(self.child)
            assert self.child.poll() is not None and self.child._carr_family_quiescent
            return True
    return SimpleNamespace(JobProcess=ActualChild, AudioCleanupPending=AudioCleanupPending,
                           pending_cleanup=pending_cleanup)


def harmless(code, *args):
    return [sys.executable, "-I", "-B", "-X", "utf8", "-c", code, *map(str, args)]


def test_real_owned_child_success_and_failure_leave_no_live_family(tmp_path):
    seen = []
    api = actual_process_api(seen)
    first = tmp_path / "success"
    first.mkdir()
    pid = bridge._run_owned(harmless("print('exact harmless output Ω')"), first, lambda: False, process_api=api)
    assert pid == seen[-1].pid and seen[-1].poll() == 0 and seen[-1]._carr_family_quiescent
    second = tmp_path / "failure"
    second.mkdir()
    with pytest.raises(RuntimeError, match="original failure Ω"):
        bridge._run_owned(harmless("import sys; print('original failure Ω',flush=True); sys.exit(7)"),
                          second, lambda: False, process_api=api)
    assert seen[-1].poll() == 7 and seen[-1]._carr_family_quiescent


def test_real_stop_after_owned_child_starts_confirms_family_before_return(tmp_path):
    ready, seen = tmp_path / "started.txt", []
    with pytest.raises(bridge.PreparationCancelled):
        bridge._run_owned(harmless(
            "import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text('started'); time.sleep(20)", ready),
            tmp_path, ready.exists, process_api=actual_process_api(seen))
    assert ready.read_text() == "started"
    assert len(seen) == 1 and seen[0].poll() is not None and seen[0]._carr_family_quiescent


def test_real_owned_output_budget_stops_and_retains_bounded_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "MAX_LOG", 256)
    seen = []
    with pytest.raises(ValueError, match="diagnostics"):
        bridge._run_owned(harmless("import sys; sys.stdout.write('x'*257); sys.stdout.flush()"),
                          tmp_path, lambda: False, process_api=actual_process_api(seen))
    assert seen[0].poll() is not None and seen[0]._carr_family_quiescent
    assert (tmp_path / "preparation.log").stat().st_size == 257

@pytest.mark.parametrize("change", ["dll", "manifest", "missing_dll", "foreign_file"])
def test_explicit_download_repairs_changed_native_files_and_retains_previous_bytes(
        native_plan, tmp_path, monkeypatch, change):
    root, setup = prepared_root(tmp_path, native_plan)
    bridge.maintenance.install(native_plan["target"], root, native_plan["target_sha256"], setup,
                               runner=base.synthetic_bootstrap)
    native = root / "app/native-runtime"
    damaged = native / "bin/msvcp140.dll"
    if change == "dll":
        damaged.write_bytes(b"Retain these changed ordinary native bytes.")
    elif change == "manifest":
        (native / "native-manifest.json").write_bytes(b'{"changed":"retain this original"}\n')
    elif change == "missing_dll":
        damaged.unlink()
    else:
        (native / "personal-note.txt").write_bytes(b"Retain this unrelated original note.")
    previous = bridge.maintenance.inventory(native)
    installed_before = bridge.maintenance.inventory(root)
    application_before = bridge.maintenance.inventory(root / "app")
    maintenance_before = bridge.maintenance.inventory(root / "maintenance")
    receipts_before = {name: bridge.maintenance.read(root / name)
                       for name in (bridge.maintenance.MARKER, bridge.maintenance.OWNER)}
    root_names_before = {path.name for path in root.iterdir()}
    core_before = bridge.maintenance.inventory(native_plan["core"])
    allow_current_test_host(monkeypatch)
    output, observed = tmp_path / "approved replacement", []

    def original_download(command, work, cancelled, **_options):
        observed.append(command)
        assert "--download" in command and "reuse" not in command
        assert Path(command[5]) == native_plan["core"].resolve(strict=True) / "tools/native-setup/setup_local_native.py"
        # prepare() holds the exclusive installation lease during this real callback.
        # Inspect every other owned area here; full-root checks remain outside it.
        assert bridge.maintenance.inventory(root / "app") == application_before
        assert bridge.maintenance.inventory(root / "maintenance") == maintenance_before
        assert {name: bridge.maintenance.read(root / name) for name in receipts_before} == receipts_before
        assert {path.name for path in root.iterdir()} == root_names_before
        shutil.copytree(native_plan["target"], output)
        return 123

    monkeypatch.setattr(bridge, "_run_owned", original_download)
    for approval in (False, 1, "YES"):
        with pytest.raises(ValueError, match="supplement changed"):
            bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=approval)
        assert not observed and not output.exists()
        assert bridge.maintenance.inventory(root) == installed_before

    report = bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True)
    assert len(observed) == 1 and report["reused_installed_runtime"] is False
    assert report["installed_application_modified"] is False
    assert bridge.maintenance.inventory(root) == installed_before
    assert bridge.maintenance.inventory(native_plan["core"]) == core_before
    bridge.maintenance.bundle(output, native_plan["target_sha256"])
    result = bridge.maintenance.install(output, root, native_plan["target_sha256"], setup,
                                       runner=base.synthetic_bootstrap)
    assert result["operation"] == "repair"
    recovery = root.parent / result["retained_previous"]
    assert bridge.maintenance.inventory(recovery / "app/native-runtime") == previous
    assert bridge.maintenance.inventory(root / "app/native-runtime")[0] == native_plan["native_files"]
    assert bridge.maintenance.owned(root, native_plan["target_sha256"], setup)["files"] == \
        bridge.maintenance.inventory(root / "app")[0]


def test_explicit_native_download_cannot_override_a_changed_ownership_receipt(
        native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    bridge.maintenance.install(native_plan["target"], root, native_plan["target_sha256"], setup,
                               runner=base.synthetic_bootstrap)
    (root / bridge.maintenance.OWNER).write_bytes(b"Retain this damaged ownership receipt.")
    before = bridge.maintenance.inventory(root)
    output = tmp_path / "must not prepare"
    allow_current_test_host(monkeypatch)
    monkeypatch.setattr(bridge, "_run_owned",
                        lambda *_args, **_options: pytest.fail("Unowned files must not start a download."))
    with pytest.raises(ValueError, match="owned-file manifest changed"):
        bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True)
    assert bridge.maintenance.inventory(root) == before
    assert not output.exists()


def test_explicit_native_download_cannot_override_a_hardlinked_native_file(
        native_plan, tmp_path, monkeypatch):
    root, setup = prepared_root(tmp_path, native_plan)
    bridge.maintenance.install(native_plan["target"], root, native_plan["target_sha256"], setup,
                               runner=base.synthetic_bootstrap)
    native = root / "app/native-runtime/bin/msvcp140.dll"
    original = native.read_bytes()
    alias = tmp_path / "outside shared native file"
    os.link(native, alias)
    marker = (root / bridge.maintenance.MARKER).read_bytes()
    owner = (root / bridge.maintenance.OWNER).read_bytes()
    output = tmp_path / "must not prepare linked input"
    allow_current_test_host(monkeypatch)
    monkeypatch.setattr(bridge, "_run_owned",
                        lambda *_args, **_options: pytest.fail("Linked native files must not start a download."))
    with pytest.raises(ValueError):
        bridge.prepare(*prepare_args(native_plan, root, setup, output), approve_download=True)
    assert native.read_bytes() == alias.read_bytes() == original
    assert native.stat().st_nlink == alias.stat().st_nlink == 2
    assert (root / bridge.maintenance.MARKER).read_bytes() == marker
    assert (root / bridge.maintenance.OWNER).read_bytes() == owner
    assert not output.exists()



def test_generated_silent_flow_reaches_wrapper_and_original_download_authority(native_plan, tmp_path):
    """Inspect the actually generated local-native program, not a stand-in UI."""
    value = native_plan
    out = tmp_path / "silent refusal source"
    build.prepare(value["core"], out, manifest_sha256=value["core_sha256"],
        local_native_bundle=value["target"], local_native_manifest_sha256=value["target_sha256"])
    script = (out / "ResonanceSetup.iss").read_text(encoding="utf-8-sig")
    next_button = script.split("function NextButtonClick(CurPageID: Integer): Boolean;", 1)[1]
    next_button = next_button.split("function LocalNativeFailureText:", 1)[0]
    assert "Result := True;" in next_button
    assert ("if not WizardSilent and (CurPageID = NativeConsentPage.ID) and "
            "not NativeConsentPage.Values[0] and\n"
            "      not FileExists(ExpandConstant('{app}\\app\\native-runtime\\native-manifest.json')) then begin"
            in next_button)
    assert next_button.index("if not WizardSilent") < next_button.index("MsgBox(")
    assert "Result := False;" in next_button and "CARRLOCALNATIVE" not in next_button
    # No checkbox/Next path grants a download. The unchanged preparation owns it.
    preparation = script.split("function PrepareLocalNativePayload: Boolean;", 1)[1]
    preparation = preparation.split("function PrepareToInstall(", 1)[0]
    assert ("if (WizardSilent and (CompareText(ExpandConstant('{param:CARRLOCALNATIVE|}'), 'YES') = 0)) or\n"
            "      (not WizardSilent and NativeConsentPage.Values[0]) then\n"
            "    Arguments := Arguments + ' --approve-download';" in preparation)
    assert preparation.count(" --approve-download") == 1
    assert preparation.index("Result := False;") < preparation.index("StartNativePreparationW(")
    # A foreign shortcut remains the first independent refusal, before unpacking
    # or starting even the fixed bootstrap. Its native case receives no YES.
    install = script.split("function PrepareToInstall(var NeedsRestart: Boolean): String;", 1)[1]
    install = install.split("procedure CurStepChanged(", 1)[0]
    assert install.index("Result := CheckUserWrapperTargets;") < install.index("ExtractTemporaryFiles(")
    assert ("Result := CheckUserWrapperTargets;\n  if Result <> '' then Exit;" in install)
    assert "if not PrepareLocalNativePayload then begin" in install
    assert "Result := LocalNativeFailureText;" in install
    assert "if not RunHelper('install', True)" in install

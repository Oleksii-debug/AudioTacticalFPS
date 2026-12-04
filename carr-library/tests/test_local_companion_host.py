"""Real file, alias and lease checks; no Windows executable is simulated or run."""
from hashlib import sha256
import json
import os
from types import SimpleNamespace

import pytest

from carr_library import installed_setup, local_companion_host as host, native_runtime
from carr_library.installation_lease import installation_lease


def put(root, name, raw):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def seal(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


@pytest.fixture
def installation(tmp_path, monkeypatch):
    root = tmp_path / "installed" / "app"
    environment = root / ".venv"
    executable = environment / "Scripts/python.exe"
    put(root, ".venv/Scripts/python.exe", b"synthetic identity, never executed")
    put(root, ".venv/.installation-complete", b"")
    module = environment / "Lib/site-packages/carr_library/installed_setup.py"
    put(root, module.relative_to(root).as_posix(), b"synthetic installed origin")
    monkeypatch.setattr(installed_setup, "sys", SimpleNamespace(
        platform="win32", prefix=str(environment), base_prefix=str(root / "runtime"),
        executable=str(executable)))
    monkeypatch.setattr(installed_setup, "__file__", str(module))
    # Tiny test-only original bytes make the admission/alias contracts runnable
    # on Linux. They are never loaded or reported as native runtime evidence.
    native_host = {"vcruntime140.dll": b"original host 1", "vcruntime140_1.dll": b"original host 2"}
    native_extra = {"msvcp140.dll": b"extra original 1", "msvcp140_1.dll": b"extra original 2"}
    monkeypatch.setattr(native_runtime, "HOST_DLLS", {n: sha256(b).hexdigest() for n, b in native_host.items()})
    monkeypatch.setattr(native_runtime, "DLLS", {n: (len(b), sha256(b).hexdigest()) for n, b in native_extra.items()})
    original = {"python.exe": b"original CPython", "Lib/os.py": b"original stdlib",
                "Lib/json/__init__.py": b"original JSON",
                "Lib/site-packages/pip/__init__.py": b"original bootstrap pip",
                "Scripts/pip.exe": b"original bootstrap script", **native_host}
    files = {f"runtime/{name}": put(root, f"runtime/{name}", raw) for name, raw in original.items()}
    provenance = {"target": host.PYTHON_TARGET, "download": {"sha256": host.PYTHON_ARCHIVE_SHA256}}
    files["python-provenance.json"] = seal(root / "python-provenance.json", provenance)
    manifest = {"schema": 1, "target": "Windows x64 / CPython 3.11", "bundled_python": True,
                "bundled_model": False, "bundled_ocr": False, "files": files}
    seal(root / "bundle-manifest.json", manifest)
    (root.parent / "managed-install.ini").write_text("[installation]\nstate=complete\n", encoding="utf-8")
    (root.parent / "installation.lease").touch()
    return SimpleNamespace(root=root, manifest=manifest, original=original, extra=native_extra)


def companion(tmp_path, installation, kind):
    root = tmp_path / (kind + "-companion")
    runtime = dict(installation.original)
    if kind in ("translation", "voice-cpu"):
        runtime = {n: b for n, b in runtime.items() if not n.startswith(("Lib/site-packages/", "Scripts/"))}
        if kind == "translation":
            runtime.update({"Lib/site-packages/ctranslate2/__init__.py": b"qualified CT2",
                            "Lib/site-packages/numpy/__init__.py": b"qualified numpy",
                            "Lib/site-packages/sentencepiece/__init__.py": b"qualified sentencepiece",
                            "Lib/site-packages/yaml/__init__.py": b"qualified yaml",
                            "Scripts/ct2-transformers-converter.exe": b"qualified script"})
        else:
            runtime.update({"Lib/site-packages/numpy/__init__.py": b"qualified numpy"})
    runtime.update(installation.extra)
    files = {f"runtime/{name}": put(root, f"runtime/{name}", raw) for name, raw in runtime.items()}
    bootstrap = (host.DIRECT_BOOTSTRAPS[kind] if kind in host.DIRECT_BOOTSTRAPS
                 else (host.CONTROLLERS[kind], "windows_companion_process.py"))
    for name in bootstrap:
        files[name] = put(root, name, b"raise AssertionError('must remain inert')")
    manifest = {"schema": host.SCHEMAS[kind], "files": files}
    checksum = seal(root / "companion-manifest.json", manifest)
    return SimpleNamespace(root=root, manifest=manifest, checksum=checksum, runtime=runtime)


def verify(value, kind, **kwargs):
    return host.verify_installed_companion_host(kind, value.root,
        expected_manifest_sha256=value.checksum, **kwargs)


@pytest.mark.parametrize("kind", ["planner", "translation", "translation-hymt"])
def test_exact_host_and_qualified_runtime_are_read_without_executing_files(tmp_path, installation, kind):
    value = companion(tmp_path, installation, kind)
    before = {p: p.read_bytes() for tree in (installation.root, value.root) for p in tree.rglob("*") if p.is_file()}
    report = verify(value, kind)
    assert report["installation_root"] == installation.root
    assert report["environment"] == installation.root / ".venv"
    assert report["companion_root"] == value.root
    assert report["python"] == value.root / "runtime/python.exe"
    assert report["manifest_sha256"] == value.checksum
    assert report["controller"] == value.root / host.CONTROLLERS[kind]
    assert report["bootstrap_files"] == 2
    assert report["runtime_files"] == len(value.runtime)
    assert report["runtime_bytes"] == sum(map(len, value.runtime.values()))
    assert {p: p.read_bytes() for p in before} == before


def test_actual_managed_lease_is_held_until_startup_context_leaves(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    with host.admitted_companion_host("planner", value.root, expected_manifest_sha256=value.checksum):
        with pytest.raises(RuntimeError, match="Close Resonance"):
            with installation_lease(installation.root.parent, exclusive=True):
                pytest.fail("Maintenance overlapped companion startup.")
    with installation_lease(installation.root.parent, exclusive=True):
        pass


def test_existing_maintenance_prevents_any_companion_admission(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    with installation_lease(installation.root.parent, exclusive=True):
        with pytest.raises(RuntimeError, match="Close Resonance"):
            verify(value, "planner")


@pytest.mark.parametrize("kind", [None, True, [], "audio", "Planner"])
def test_only_explicit_owner_kinds_are_admitted(tmp_path, installation, kind):
    value = companion(tmp_path, installation, "planner")
    with pytest.raises(ValueError, match="reviewed"):
        verify(value, kind)


@pytest.mark.parametrize("checksum", [None, "", "A" * 64, "a" * 63])
def test_a_qualified_manifest_pin_is_mandatory(tmp_path, installation, checksum):
    value = companion(tmp_path, installation, "planner")
    value.checksum = checksum
    with pytest.raises(ValueError, match="qualified"):
        verify(value, "planner")


def test_rehashing_selected_manifest_cannot_replace_the_qualified_pin(tmp_path, installation):
    value = companion(tmp_path, installation, "translation")
    value.manifest["files"]["runtime/Lib/site-packages/ctranslate2/__init__.py"] = put(
        value.root, "runtime/Lib/site-packages/ctranslate2/__init__.py", b"rewritten package")
    seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="qualified"):
        verify(value, "translation")


def test_changed_translation_wheel_bytes_are_not_exempt_from_manifest_verification(tmp_path, installation):
    value = companion(tmp_path, installation, "translation")
    (value.root / "runtime/Lib/site-packages/ctranslate2/__init__.py").write_bytes(b"changed package")
    with pytest.raises(ValueError, match="differs"):
        verify(value, "translation")


def test_planner_cannot_replace_stock_python_packages_even_with_a_new_manifest_pin(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    value.manifest["files"]["runtime/Lib/site-packages/pip/__init__.py"] = put(
        value.root, "runtime/Lib/site-packages/pip/__init__.py", b"other bootstrap")
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="standard library"):
        verify(value, "planner")


@pytest.mark.parametrize("kind", ["planner", "translation", "translation-hymt"])
def test_companion_stdlib_cannot_change_even_in_a_different_qualified_package(tmp_path, installation, kind):
    value = companion(tmp_path, installation, kind)
    value.manifest["files"]["runtime/Lib/os.py"] = put(value.root, "runtime/Lib/os.py", b"other stdlib")
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="standard library"):
        verify(value, kind)


def test_running_host_bytes_are_verified_before_they_can_authorize_a_child(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    (installation.root / "runtime/Lib/os.py").write_bytes(b"changed host bytes")
    with pytest.raises(ValueError, match="differs"):
        verify(value, "planner")


def test_rehashed_host_provenance_must_still_select_the_same_original_python(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    installation.manifest["files"]["python-provenance.json"] = seal(
        installation.root / "python-provenance.json",
        {"target": host.PYTHON_TARGET, "download": {"sha256": "a" * 64}})
    seal(installation.root / "bundle-manifest.json", installation.manifest)
    with pytest.raises(ValueError, match="provenance"):
        verify(value, "planner")


@pytest.mark.parametrize("listed", [False, True])
def test_extra_stdlib_files_are_refused_even_if_listed_in_a_new_pin(tmp_path, installation, listed):
    value = companion(tmp_path, installation, "translation")
    digest = put(value.root, "runtime/Lib/sitecustomize.py", b"unexpected startup code")
    if listed:
        value.manifest["files"]["runtime/Lib/sitecustomize.py"] = digest
        value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="standard library|unlisted"):
        verify(value, "translation")


@pytest.mark.parametrize("target", ["runtime/python.exe", "runtime/Lib/site-packages/numpy/__init__.py",
                                    "companion-manifest.json"])
def test_hardlinked_runtime_or_manifest_is_refused(tmp_path, installation, target):
    value = companion(tmp_path, installation, "translation")
    os.link(value.root / target, tmp_path / "other-owner")
    with pytest.raises(ValueError, match="unlinked"):
        verify(value, "translation")


def test_missing_runtime_file_is_refused_before_startup(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    (value.root / "runtime/Lib/os.py").unlink()
    with pytest.raises(ValueError, match="missing"):
        verify(value, "planner")


def test_case_alias_in_manifest_is_refused_before_payload_read(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    value.manifest["files"]["runtime/PYTHON.exe"] = value.manifest["files"]["runtime/python.exe"]
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="unique"):
        verify(value, "planner")


def test_cancellation_after_actual_runtime_read_releases_the_lease(tmp_path, installation, monkeypatch):
    value = companion(tmp_path, installation, "planner")
    original = host._hold_bytes
    read = []
    def observe(*args):
        size = original(*args)
        read.append(args[1])
        return size
    monkeypatch.setattr(host, "_hold_bytes", observe)
    with pytest.raises(InterruptedError):
        verify(value, "planner", cancelled=lambda: bool(read))
    assert len(read) == 1
    with installation_lease(installation.root.parent, exclusive=True):
        pass


def test_runtime_byte_budget_is_enforced_before_a_large_file_is_read(tmp_path, installation, monkeypatch):
    value = companion(tmp_path, installation, "planner")
    monkeypatch.setattr(host, "MAX_RUNTIME_BYTES", 1)
    with pytest.raises(ValueError, match="byte allowance"):
        verify(value, "planner")


def test_retained_readers_detect_change_or_deny_it_during_the_handoff(tmp_path, installation):
    value = companion(tmp_path, installation, "planner")
    path = value.root / "runtime/Lib/os.py"
    if os.name == "nt":
        with host.admitted_companion_host("planner", value.root, expected_manifest_sha256=value.checksum):
            with pytest.raises(PermissionError):
                path.write_bytes(b"changed while held")
    else:
        with pytest.raises(RuntimeError, match="changed"):
            with host.admitted_companion_host("planner", value.root, expected_manifest_sha256=value.checksum):
                path.write_bytes(b"changed while held")


def test_source_python_cannot_authorize_an_external_interpreter(tmp_path, installation, monkeypatch):
    value = companion(tmp_path, installation, "planner")
    monkeypatch.setattr(installed_setup, "__file__", str(tmp_path / "source/installed_setup.py"))
    with pytest.raises(installed_setup.SetupUnavailable):
        verify(value, "planner")


@pytest.mark.parametrize("kind", ["planner", "translation", "translation-hymt"])
@pytest.mark.parametrize("which", ["controller", "process"])
def test_changed_bootstrap_is_refused_before_it_can_run(tmp_path, installation, kind, which):
    value = companion(tmp_path, installation, kind)
    name = host.CONTROLLERS[kind] if which == "controller" else "windows_companion_process.py"
    (value.root / name).write_bytes(b"raise AssertionError('changed executable source')")
    with pytest.raises(ValueError, match="differs"):
        verify(value, kind)


def test_missing_fixed_controller_is_not_admitted_as_another_python_script(tmp_path, installation):
    value = companion(tmp_path, installation, "translation")
    del value.manifest["files"]["madlad_companion.py"]
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="bootstrap"):
        verify(value, "translation")


def test_voice_cpu_holds_the_direct_binding_without_inventing_a_server_controller(tmp_path, installation):
    value = companion(tmp_path, installation, "voice-cpu")
    before = (value.root / "binding/unified_model.py").read_bytes()
    with host.admitted_companion_host("voice-cpu", value.root,
            expected_manifest_sha256=value.checksum) as report:
        assert report["binding"] == value.root / "binding/unified_model.py"
        assert report["bootstrap_paths"] == (report["binding"],)
        assert report["bootstrap_files"] == 1
        assert "controller" not in report and "process_helper" not in report
        assert report["runtime_files"] == len(value.runtime)
        assert (value.root / "runtime/Lib/site-packages/numpy/__init__.py").is_file()
        with pytest.raises(RuntimeError, match="Close Resonance"):
            with installation_lease(installation.root.parent, exclusive=True):
                pytest.fail("Maintenance overlapped the voice CPU binding.")
    assert (value.root / "binding/unified_model.py").read_bytes() == before


@pytest.mark.parametrize("change", ["missing", "bytes"])
def test_voice_cpu_fixed_binding_is_required_and_inert(tmp_path, installation, change):
    value = companion(tmp_path, installation, "voice-cpu")
    name = "binding/unified_model.py"
    if change == "missing":
        del value.manifest["files"][name]
        value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    else:
        (value.root / name).write_bytes(b"raise AssertionError('changed, must not execute')")
    with pytest.raises(ValueError, match="bootstrap|differs"):
        verify(value, "voice-cpu")


@pytest.mark.parametrize("name", ["runtime/python.exe", "runtime/Lib/os.py"])
def test_voice_cpu_package_exception_never_extends_to_the_interpreter_or_stdlib(tmp_path, installation, name):
    value = companion(tmp_path, installation, "voice-cpu")
    value.manifest["files"][name] = put(value.root, name, b"rehashed different host")
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="standard library"):
        verify(value, "voice-cpu")


@pytest.mark.parametrize("schema", ["resonance-qwen-companion/1", "resonance-qwen-companion/3"])
def test_planner_host_cannot_treat_another_launch_schema_as_the_relative_profile(tmp_path, installation, schema):
    value = companion(tmp_path, installation, "planner")
    value.manifest["schema"] = schema
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="another owner profile"):
        verify(value, "planner")
    # Even a valid independently supplied inventory pin cannot change the
    # reviewed launcher schema, and a refusal releases the actual host lease.
    with installation_lease(installation.root.parent, exclusive=True):
        pass


def test_hymt_keeps_its_distinct_controller_and_the_original_held_installation_lease(tmp_path, installation):
    value = companion(tmp_path, installation, "translation-hymt")
    with host.admitted_companion_host("translation-hymt", value.root,
            expected_manifest_sha256=value.checksum) as admitted:
        assert admitted["controller"] == value.root / "hymt_companion.py"
        assert admitted["python"] == value.root / "runtime/python.exe"
        with pytest.raises(RuntimeError, match="Close Resonance"):
            with installation_lease(installation.root.parent, exclusive=True):
                pytest.fail("Maintenance overlapped the admitted Hy-MT3 startup.")
    with installation_lease(installation.root.parent, exclusive=True):
        pass


@pytest.mark.parametrize("schema", ["resonance-qwen-companion/2", "resonance-madlad-companion/1"])
def test_hymt_cannot_borrow_a_different_companion_schema(tmp_path, installation, schema):
    value = companion(tmp_path, installation, "translation-hymt")
    value.manifest["schema"] = schema
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="another owner profile"):
        verify(value, "translation-hymt")


@pytest.mark.parametrize("name", ["Lib/site-packages/pip/__init__.py", "Scripts/pip.exe"])
def test_hymt_cannot_replace_the_original_python_bootstrap_with_resealed_packages(tmp_path, installation, name):
    value = companion(tmp_path, installation, "translation-hymt")
    value.manifest["files"]["runtime/" + name] = put(value.root, "runtime/" + name, b"unapproved bootstrap")
    value.checksum = seal(value.root / "companion-manifest.json", value.manifest)
    with pytest.raises(ValueError, match="standard library"):
        verify(value, "translation-hymt")

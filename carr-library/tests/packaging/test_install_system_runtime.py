"""Exercise prerequisite admission with real sealed inputs and a Win32 API double.

No synthetic DLL is loaded and no Windows execution is claimed. The unchanged
installer verification, exact pin parsing, directory/marker writes and retry
path are real; environment creation, package installation and Win32 are observed
test boundaries. The production native checks must still run after installation.
"""
import builtins
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "packaging/install_windows.py"
MICROSOFT_X64 = "https://aka.ms/vc14/vc_redist.x64.exe"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def installation(tmp_path, monkeypatch):
    root = tmp_path / "Програма Ω"
    root.mkdir()
    data = tmp_path / "Дослідження" / "Universal Research Library"
    data.mkdir(parents=True)
    private = data / "research.sqlite"
    private.write_bytes(b"existing private research")
    mod = ModuleType("installer_prerequisites")
    mod.__file__ = str(root / "install_windows.py")
    # Scope Win32 doubles to this executed installer, including its lazy imports.
    # Other modules must keep the real ctypes API during the same test.
    ctypes_api = SimpleNamespace(**{**vars(ctypes), "wintypes": wintypes})

    def installer_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "ctypes" and level == 0:
            return ctypes_api
        return builtins.__import__(name, globals, locals, fromlist, level)

    mod.__dict__["__builtins__"] = {**vars(builtins), "__import__": installer_import}
    exec(compile(INSTALLER.read_bytes(), mod.__file__, "exec"), mod.__dict__)
    environment = dict(os.environ, LOCALAPPDATA=str(data.parent),
                       SYSTEMROOT=str(tmp_path / "untrusted system root"),
                       PATH=str(tmp_path / "untrusted search path"))
    mod.os = SimpleNamespace(**{**vars(os), "name": "nt", "environ": environment})
    mod.sys = SimpleNamespace(**{**vars(sys), "version_info": (3, 11)})
    mod.platform = SimpleNamespace(architecture=lambda: ("64bit", ""))
    state = SimpleNamespace(
        mod=mod, root=root, private=private, calls=[], builders=[],
        system=tmp_path / "Trusted Windows" / "System32", directory_size=None,
        available={"msvcp140.dll", "msvcp140_1.dll"}, failures={},
        kernel_calls=[], loads=[], freed=[], next_handle=100,
        last_error=126, fail_stage=None, interrupt=None, release_ok=True,
    )

    def directory(buffer, capacity):
        buffer.value = str(state.system)
        return state.directory_size if state.directory_size is not None else len(buffer.value)

    def load(path, reserved, flags):
        state.loads.append((path, reserved, flags))
        # A current-directory/PATH or environment-supplied DLL is never a
        # substitute for the system prerequisite, even if it has this name.
        assert Path(path).parent == state.system
        assert reserved is None and flags == 0x800
        name = Path(path).name.casefold()
        if state.interrupt == name:
            raise KeyboardInterrupt
        if name not in state.available or name in state.failures:
            state.last_error = state.failures.get(name, 126)
            return 0
        state.next_handle += 1
        return state.next_handle

    def release(handle):
        state.freed.append(handle)
        return int(state.release_ok)

    kernel = SimpleNamespace(GetSystemDirectoryW=directory,
                             LoadLibraryExW=load, FreeLibrary=release)

    def windll(name, **kwargs):
        state.kernel_calls.append((name, kwargs))
        assert name == "kernel32.dll"
        assert kwargs == {"winmode": 0x800, "use_last_error": True}
        return kernel

    ctypes_api.WinDLL = windll
    ctypes_api.get_last_error = lambda: state.last_error

    class Builder:
        def __init__(self, **kwargs):
            state.builders.append(kwargs)

        def create(self, destination):
            (destination / "Scripts").mkdir()
            (destination / "Scripts/python.exe").write_bytes(b"synthetic interpreter")

    def run(command, **kwargs):
        assert not (root / ".venv/.installation-complete").exists()
        stage = command[command.index("-m") + 1]
        if stage == "pip":
            stage = "pip-check" if command[-1] == "check" else "pip-install"
        state.calls.append(stage)
        if stage == state.fail_stage:
            raise subprocess.CalledProcessError(1, command)

    mod.venv = SimpleNamespace(EnvBuilder=Builder)
    mod.subprocess = SimpleNamespace(run=run)

    def seal():
        files = {path.relative_to(root).as_posix(): digest(path)
                 for path in root.rglob("*") if path.is_file()
                 and path.name != "bundle-manifest.json"}
        (root / "bundle-manifest.json").write_text(json.dumps({
            "schema": 1, **state.flags, "files": files,
        }), encoding="utf-8")

    def prepare(packages=(), *, bundled_native=False, bundled_model=False):
        for name in ("Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt"):
            (root / name).write_bytes(b"synthetic bootstrap fixture")
        (root / "install_windows.py").write_bytes(INSTALLER.read_bytes())
        (root / "wheelhouse").mkdir()
        pins = []
        for package in ("universal-research-library", *packages):
            wheel = root / "wheelhouse" / (package.replace("-", "_") + "-1.0-py3-none-any.whl")
            wheel.write_bytes(("synthetic wheel " + package).encode())
            pins.append(package + "==1.0 --hash=sha256:" + digest(wheel))
        (root / "install.lock").write_bytes(("\n".join(pins) + "\n").encode("ascii"))
        state.flags = {"bundled_native_runtime": bundled_native,
                       "bundled_python": bundled_native, "bundled_model": bundled_model}
        optional = []
        if bundled_native:
            optional += ["runtime/python.exe", "native-runtime/native-manifest.json",
                         "native-runtime/bin/msvcp140.dll", "native-runtime/bin/msvcp140_1.dll"]
        if bundled_model:
            optional += ["models/minilm-manifest.json", "models/MODEL_LICENSE.txt",
                         "models/minilm/model_optimized.onnx"]
        for name in optional:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("synthetic sealed " + name).encode())
        seal()
        return state

    state.prepare, state.seal = prepare, seal
    return state


def assert_not_started(state, snapshot):
    assert not (state.root / ".venv").exists()
    assert state.calls == [] and state.builders == []
    assert {path.relative_to(state.root).as_posix(): digest(path)
            for path in state.root.rglob("*") if path.is_file()} == snapshot
    assert state.private.read_bytes() == b"existing private research"


def snapshot(state):
    return {path.relative_to(state.root).as_posix(): digest(path)
            for path in state.root.rglob("*") if path.is_file()}


def test_missing_desktop_runtime_leaves_bundle_retryable(installation):
    state = installation.prepare(("wxpython",))
    state.available.clear()
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="Visual C\\+\\+") as failure:
        state.mod.main()
    message = str(failure.value)
    assert MICROSOFT_X64 in message
    assert "MSVCP140.dll" in message and "MSVCP140_1.dll" not in message
    assert "Install.cmd" in message and "ResonanceSetup.exe" not in message
    assert "у цій самій папці" in message and "again in the same folder" in message
    assert "ще не створено" in message and "has not been created" in message
    assert_not_started(state, before)

    # Installing the external prerequisite is the only change. The same sealed
    # application folder can now complete installation and native diagnostics.
    state.available.add("msvcp140.dll")
    assert state.mod.main() == 0
    assert state.calls == ["ensurepip", "pip-install", "pip-check",
                           "carr_library.native_checks", "carr_library"]
    assert (state.root / ".venv/.installation-complete").is_file()
    assert state.private.read_bytes() == b"existing private research"
    loaded = len(state.loads)
    with pytest.raises(RuntimeError, match="already has an environment"):
        state.mod.main()
    assert len(state.loads) == loaded


@pytest.mark.parametrize("packages", [(), ("onnxruntime-helper",), ("wxpython-extra",)])
def test_only_exact_selected_dependencies_require_system_runtime(installation, packages):
    state = installation.prepare(packages)
    state.available.clear()
    assert state.mod.main() == 0
    assert not state.kernel_calls and not state.loads
    assert "carr_library.native_checks" in state.calls


def test_desktop_without_semantic_does_not_require_semantic_dll(installation):
    state = installation.prepare(("wxpython",))
    state.available = {"msvcp140.dll"}
    assert state.mod.main() == 0
    assert [Path(row[0]).name for row in state.loads] == ["MSVCP140.dll"]
    assert state.freed == [101]


@pytest.mark.parametrize("bundled_model", [False, True])
def test_semantic_dependency_requires_its_dll_even_without_bundled_model(installation, bundled_model):
    state = installation.prepare(("wxpython", "onnxruntime"), bundled_model=bundled_model)
    state.available = {"msvcp140.dll"}
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="MSVCP140_1.dll"):
        state.mod.main()
    assert [Path(row[0]).name for row in state.loads] == ["MSVCP140.dll", "MSVCP140_1.dll"]
    assert state.freed == [101]  # The successful earlier probe never leaks.
    assert_not_started(state, before)


@pytest.mark.parametrize("code", [126, 193, 1114])
def test_present_but_unloadable_system_dll_is_not_accepted(installation, code):
    state = installation.prepare(("wxpython",))
    state.failures["msvcp140.dll"] = code
    before = snapshot(state)
    with pytest.raises(RuntimeError, match=f"Windows error {code}") as failure:
        state.mod.main()
    assert "(x64)" in str(failure.value) and MICROSOFT_X64 in str(failure.value)
    assert not state.freed
    assert_not_started(state, before)


def test_path_and_systemroot_cannot_supply_a_missing_system_dll(installation, monkeypatch, tmp_path):
    state = installation.prepare(("wxpython",))
    state.available.clear()
    decoy = tmp_path / "Untrusted current directory"
    decoy.mkdir()
    (decoy / "MSVCP140.dll").write_bytes(b"must not be loaded")
    monkeypatch.chdir(decoy)
    state.mod.os.environ.update(PATH=str(decoy), SYSTEMROOT=str(decoy))
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="MSVCP140.dll"):
        state.mod.main()
    assert state.loads == [(str(state.system / "MSVCP140.dll"), None, 0x800)]
    assert_not_started(state, before)


def test_declared_verified_private_supplement_keeps_its_existing_activation(installation):
    state = installation.prepare(("wxpython", "onnxruntime"), bundled_native=True)
    state.available.clear()
    assert state.mod.main() == 0
    assert not state.kernel_calls and not state.loads
    assert state.calls[-2:] == ["carr_library.native_checks", "carr_library"]


@pytest.mark.parametrize("damage", ["wheel", "lock", "native-supplement"])
def test_unverified_inputs_fail_before_system_dll_loading(installation, damage):
    state = installation.prepare(("wxpython",), bundled_native=(damage == "native-supplement"))
    if damage == "wheel":
        (state.root / "wheelhouse/wxpython-1.0-py3-none-any.whl").write_bytes(b"changed")
    elif damage == "lock":
        with (state.root / "install.lock").open("ab") as stream:
            stream.write(b"--index-url https://invalid.example/\n")
        state.seal()
    else:
        (state.root / "native-runtime/bin/msvcp140.dll").write_bytes(b"changed")
    before = snapshot(state)
    with pytest.raises((ValueError, OSError)):
        state.mod.main()
    assert not state.kernel_calls and not state.loads
    assert_not_started(state, before)


@pytest.mark.parametrize("directory_size", [0, 32768, 32769])
def test_failed_or_truncated_system_directory_is_not_used(installation, directory_size):
    state = installation.prepare(("wxpython",))
    state.directory_size = directory_size
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="system runtime directory"):
        state.mod.main()
    assert not state.loads
    assert_not_started(state, before)


def test_relative_system_directory_is_not_used(installation):
    state = installation.prepare(("wxpython",))
    state.system = Path("relative/System32")
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="system runtime directory"):
        state.mod.main()
    assert not state.loads
    assert_not_started(state, before)


def test_runtime_probe_cancellation_propagates_before_installation(installation):
    state = installation.prepare(("wxpython",))
    state.interrupt = "msvcp140.dll"
    before = snapshot(state)
    with pytest.raises(KeyboardInterrupt):
        state.mod.main()
    assert_not_started(state, before)


def test_probe_release_failure_is_not_reported_as_success(installation):
    state = installation.prepare(("wxpython",))
    state.release_ok = False
    before = snapshot(state)
    with pytest.raises(RuntimeError, match="finish its system runtime check"):
        state.mod.main()
    assert state.freed == [101]
    assert_not_started(state, before)


def test_successful_system_probe_never_replaces_real_native_checks(installation):
    state = installation.prepare(("wxpython", "onnxruntime"))
    state.fail_stage = "carr_library.native_checks"
    with pytest.raises(subprocess.CalledProcessError):
        state.mod.main()
    assert len(state.loads) == 2 and state.freed == [101, 102]
    assert state.calls == ["ensurepip", "pip-install", "pip-check", "carr_library.native_checks"]
    assert not (state.root / ".venv/.installation-complete").exists()
    assert state.private.read_bytes() == b"existing private research"

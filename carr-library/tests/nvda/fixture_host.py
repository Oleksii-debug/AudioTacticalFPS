"""Hold the existing real literature dialog for external NVDA observation.

Only synthetic metadata from the existing provider fixture is used. This host
does not call speech APIs, provide expected speech, or emulate a screen reader.
"""
import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import struct
import traceback


def owner_caption(nonce):
    """Keep the unique fixture label free of NVDA word-to-digit splitting."""
    # NVDA's pinned builtin.dic inserts spaces before digits after letters.
    # A one-to-one lowercase alphabet keeps all nonce bits and the exact
    # caption assertion; the original nonce still identifies the frame.
    spoken_nonce = nonce.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    return "Resonance synthetic owner " + spoken_nonce


def atomic_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(pending, path)


def runtime_identity():
    if sys.platform != "win32" or not sys.flags.isolated:
        raise RuntimeError("The installed fixture requires isolated native Windows Python")
    selected = Path(os.environ["RESONANCE_NVDA_APP_PYTHON"]).resolve()
    base = Path(os.environ["RESONANCE_NVDA_APP_BASE_PYTHON"]).resolve()
    value = {
        "pid": os.getpid(), "executable": str(Path(sys.executable).resolve()),
        "base_executable": str(Path(sys._base_executable).resolve()),
        "prefix": str(Path(sys.prefix).resolve()), "base_prefix": str(Path(sys.base_prefix).resolve()),
        "isolated": bool(sys.flags.isolated), "version": list(sys.version_info[:2]),
        "pointer_bits": struct.calcsize("P") * 8, "implementation": sys.implementation.name,
        "python": sys.version,
    }
    expected = {"executable": selected, "base_executable": base,
                "prefix": selected.parent.parent, "base_prefix": base.parent}
    if selected == base or any(Path(value[key]) != path for key, path in expected.items()):
        raise AssertionError("The native fixture does not use the selected application venv and base")
    if value["version"] != [3, 11] or value["pointer_bits"] != 64 or value["implementation"] != "cpython":
        raise AssertionError("The native fixture requires x64 CPython 3.11")
    return value


def installed_origins(project, site_packages):
    origins = {}
    for name in ("carr_library.ui.literature_matrix", "carr_library.ui.studio_dialog_language"):
        module = importlib.import_module(name)
        origin = Path(module.__file__).resolve()
        source = project / "src" / Path(*name.split(".")).with_suffix(".py")
        if (origin.is_relative_to(project) or not origin.is_relative_to(site_packages)
                or origin.read_bytes() != source.read_bytes()):
            raise AssertionError("Installed module does not match the selected venv and exact checkout: " + name)
        origins[name] = {
            "origin": str(origin), "sha256": hashlib.sha256(origin.read_bytes()).hexdigest(),
            "matched_checkout": True, "outside_checkout": True, "inside_selected_environment": True,
        }
    return origins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--stop", type=Path, required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--runtime-preflight", action="store_true")
    options = parser.parse_args()
    runtime = runtime_identity()
    project = options.project.resolve()
    site_packages = Path(runtime["prefix"]) / "Lib/site-packages"
    origins = installed_origins(project, site_packages)
    if options.runtime_preflight:
        atomic_json(options.state, {
            "schema": "resonance-nvda-runtime/1", "phase": "runtime_preflight",
            **runtime, "installed_origins": origins,
        })
        return 0
    fixture_path = project / "tests/ui/probe_literature_matrix_providers.py"
    spec = importlib.util.spec_from_file_location("resonance_existing_matrix_fixture", fixture_path)
    fixture_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture_module)
    import wx
    from carr_library.ui.literature_matrix import make_matrix_dialog

    app = wx.App(False)
    frame = wx.Frame(None, title="Resonance NVDA synthetic host " + options.nonce, size=(480, 160))
    frame.ui_language = options.language
    owner_name = owner_caption(options.nonce)
    owner = wx.Button(frame, label=owner_name)
    owner.SetName(owner_name)
    frame.Show()
    owner.SetFocus()
    state = {
        "schema": "resonance-nvda-fixture/1", **runtime,
        "language": options.language, "phase": "starting",
        "installed_origins": origins, "wx_version": wx.version(),
        "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
        "owner_name": owner_name, "frame_hwnd": int(frame.GetHandle()),
        "owner_hwnd": int(owner.GetHandle()),
    }
    active = {"dialog": None, "timed_out": False, "error": None}
    started = __import__("time").monotonic()
    timer = wx.Timer(frame)

    def poll(_event):
        expired = __import__("time").monotonic() - started > 150
        if expired or options.stop.exists():
            active["timed_out"] = expired
            dialog = active["dialog"]
            if dialog is not None and dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)
                return
            if frame:
                frame.Close()

    frame.Bind(wx.EVT_TIMER, poll, timer)
    timer.Start(50)

    def run_dialog():
        dialog = make_matrix_dialog(frame, fixture_module.fixture())
        active["dialog"] = dialog
        state.update(dialog_hwnd=int(dialog.GetHandle()),
                     check_hwnd=int(dialog.descendants.GetHandle()),
                     choice_hwnd=int(dialog.tags.GetHandle()))

        def ready():
            dialog.Raise()
            dialog.descendants.SetFocus()
            state["phase"] = "ready"
            state["initial_check_state"] = bool(dialog.descendants.GetValue())
            atomic_json(options.state, state)

        wx.CallAfter(ready)
        result = dialog.ShowModal()
        dialog.Destroy()
        active["dialog"] = None
        frame.Raise()
        owner.SetFocus()
        state.update(phase="returned", modal_result=int(result))
        atomic_json(options.state, state)

    def guarded_dialog():
        try:
            run_dialog()
        except BaseException:
            active["error"] = traceback.format_exc()
            state.update(phase="failed", error=active["error"])
            atomic_json(options.state, state)
            frame.Destroy()

    wx.CallAfter(guarded_dialog)
    try:
        app.MainLoop()
    finally:
        timer.Stop()
    if active["error"]:
        raise RuntimeError(active["error"])
    if active["timed_out"]:
        raise TimeoutError("The native fixture exceeded 150 seconds")
    state["phase"] = "stopped"
    atomic_json(options.state, state)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)

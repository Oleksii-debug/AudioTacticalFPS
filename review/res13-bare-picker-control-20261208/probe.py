"""Diagnostic only: ordinary wx.FileDialog, no Resonance imports."""
import argparse
import faulthandler
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", type=Path, required=True)
    parser.add_argument("--provider", choices=("win32", "uia-stage-focus", "uia-hwnd"), required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--mode", choices=("accept", "cancel"), required=True)
    args = parser.parse_args()
    assert sys.platform == "win32", "Windows required"
    import wx
    faulthandler.enable()
    app = wx.App(False)
    title = {"en": "Bare Save As control", "uk": "Контроль Зберегти як"}[args.language]
    with tempfile.TemporaryDirectory(prefix="res13-bare-picker-") as directory:
        root = Path(directory)
        target = root / "контроль-Юніко́д.json"
        frame = wx.Frame(None, title="RES13 owned synthetic frame", size=(640, 320))
        edit = wx.TextCtrl(frame, value="Synthetic control")
        frame.Show()
        frame.Raise()
        edit.SetFocus()
        errors = []
        receipts = []

        def run():
            proc = None
            dialog = None
            try:
                owner = int(frame.GetHandle())
                assert owner
                env = dict(os.environ, RES13_PICKER_FILENAME_PROVIDER=args.provider)
                proc = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-B", str(args.client.resolve()),
                     "--picker-client", str(os.getpid()), str(owner), title,
                     args.mode, str(target)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    encoding="utf-8", text=True, env=env)
                dialog = wx.FileDialog(frame, message=title, defaultDir=str(root),
                                       defaultFile="initial.json",
                                       wildcard="JSON (*.json)|*.json",
                                       style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
                result = dialog.ShowModal()
                chosen = dialog.GetPath()
                out, err = proc.communicate(timeout=10)
                if err:
                    print(err, file=sys.stderr, flush=True)
                assert proc.returncode == 0, (proc.returncode, out, err)
                receipt = json.loads(out)
                assert receipt["pid"] == os.getpid() and receipt["owner"] == owner
                assert receipt["title"] == title and receipt["mode"] == args.mode
                assert receipt["picker_closed"] and receipt["filename_provider"] == args.provider
                if args.mode == "accept":
                    # Shell can expand an existing directory alias (e.g. 8.3 TEMP).
                    # Preserve exact Unicode filename and prove directory identity.
                    selected = Path(chosen)
                    assert result == wx.ID_OK, (result, chosen, str(target))
                    assert selected.name == target.name and selected.parent.samefile(root), (chosen, str(target))
                    assert receipt["typed_path"] == str(target)
                    if args.provider == "uia-stage-focus":
                        assert [x["name"] for x in receipt["uia_stage_calls"]] == ["module", "object", "focus"]
                        assert receipt["uia_element_acquisition"] == "GetFocusedElement"
                    elif args.provider == "uia-hwnd":
                        assert receipt["uia_element_acquisition"] == "ElementFromHandle"
                        assert receipt["uia_stage_values"]["value"] == str(target)
                    else:
                        assert receipt["uia_stage_calls"] == []
                else:
                    assert result == wx.ID_CANCEL, result
                    assert receipt["uia_stage_calls"] == []
                assert not target.exists(), "A picker alone must not write a file"
                receipts.append(dict(status="PASS", language=args.language,
                                     mode=args.mode, provider=args.provider,
                                     wx_version=wx.version(), chosen_path=chosen,
                                     requested_path=str(target), receipt=receipt))
            except BaseException as exc:
                errors.append(repr(exc))
            finally:
                if proc is not None and proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                if dialog is not None:
                    dialog.Destroy()
                frame.Destroy()
                app.ExitMainLoop()

        wx.CallLater(200, run)
        app.MainLoop()
        assert not errors, errors
        assert len(receipts) == 1
        print(json.dumps(receipts[0], ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()

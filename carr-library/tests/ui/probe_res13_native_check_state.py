"""Diagnostic comparison of actual native check providers, no NVDA claim."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

NAMES = ("Library one", "Бібліотека два")

def client(targets):
    import comtypes
    import comtypes.client
    from comtypes import GUID
    u = comtypes.client.GetModule("UIAutomationCore.dll")
    automation = comtypes.client.CreateObject(GUID("{ff48dba4-60ef-4201-aa87-54103eef594e}"),
                                               interface=u.IUIAutomation)
    interface = comtypes.client.GetModule("oleacc.dll").IAccessible
    api = ctypes.WinDLL("oleacc").AccessibleObjectFromWindow
    api.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID),
                    ctypes.POINTER(ctypes.POINTER(interface))]
    api.restype = ctypes.c_long

    def read(action):
        try:
            return action()
        except Exception as exc:
            return {"error": type(exc).__name__, "detail": str(exc)}

    def uia(hwnd, name, self_only):
        element = automation.ElementFromHandle(hwnd)
        if not self_only:
            items = element.FindAll(4, automation.CreatePropertyCondition(30005, name))
            # A native report list exposes both the row and its named cell.
            # Only the independently observed ListItem/CheckBox is eligible.
            matches = [items.GetElement(i) for i in range(items.Length)]
            roles = [int(item.CurrentControlType) for item in matches]
            eligible = [item for item in matches if int(item.CurrentControlType) in (50007, 50002)]
            if len(eligible) != 1:
                return {"matches": items.Length, "matched_roles": roles}
            element = eligible[0]
        def toggle():
            pointer = element.GetCurrentPattern(10015)
            return (int(pointer.QueryInterface(u.IUIAutomationTogglePattern).CurrentToggleState)
                    if pointer else None)
        def legacy():
            pointer = element.GetCurrentPattern(10018)
            return (int(pointer.QueryInterface(u.IUIAutomationLegacyIAccessiblePattern).CurrentState)
                    if pointer else None)
        return dict(name=element.CurrentName, role=int(element.CurrentControlType),
                    focus=bool(element.CurrentHasKeyboardFocus), toggle=read(toggle),
                    legacy_state=read(legacy))

    def msaa(hwnd, name, self_only):
        acc = ctypes.POINTER(interface)()
        hr = api(hwnd, 0xFFFFFFFC, ctypes.byref(interface._iid_), ctypes.byref(acc))
        if hr < 0 or not acc:
            return {"hresult": hr & 0xFFFFFFFF}
        if self_only:
            return dict(name=acc.accName[0], role=acc.accRole[0], state=acc.accState[0])
        matches = []
        for index in range(1, min(int(acc.accChildCount), 32) + 1):
            try:
                child = acc.accChild[index]
                if child:
                    child = child.QueryInterface(interface)
                    row = dict(name=child.accName[0], role=child.accRole[0], state=child.accState[0])
                else:
                    row = dict(name=acc.accName[index], role=acc.accRole[index], state=acc.accState[index])
            except Exception:
                # Simple MSAA child IDs may have no independent IDispatch.
                row = read(lambda: dict(name=acc.accName[index], role=acc.accRole[index],
                                        state=acc.accState[index]))
            if row.get("name") == name:
                matches.append(row)
        return matches[0] if len(matches) == 1 else {"matches": matches}

    rows = []
    for t in targets:
        args = t["hwnd"], t["name"], t["self_only"]
        rows.append({**t, "uia": read(lambda: uia(*args)), "msaa": read(lambda: msaa(*args))})
    print(json.dumps({"client_pid": os.getpid(), "rows": rows}, ensure_ascii=True), flush=True)


def observe(app, targets):
    with TemporaryDirectory() as td:
        out, err = Path(td)/"out.json", Path(td)/"err.txt"
        with out.open("w", encoding="utf-8") as o, err.open("w", encoding="utf-8") as e:
            proc = subprocess.Popen([sys.executable, "-B", "-X", "utf8", __file__,
                                     "--client", json.dumps(targets)], stdout=o, stderr=e)
            try:
                deadline = time.monotonic() + 30
                while proc.poll() is None and time.monotonic() < deadline:
                    app.Yield()
                    time.sleep(.02)
                if proc.poll() is None:
                    raise TimeoutError("Independent provider observation")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
        if proc.returncode:
            raise RuntimeError(err.read_text(encoding="utf-8"))
        result = json.loads(out.read_text(encoding="utf-8"))
        assert result["client_pid"] != os.getpid()
        return result["rows"]


def native(output):
    if sys.platform != "win32":
        raise RuntimeError("Native Windows required")
    import wx
    app = wx.App(False)
    frame = wx.Frame(None, title="Synthetic check provider comparison", size=(640, 480))
    panel = wx.Panel(frame)
    sizer = wx.BoxSizer(wx.VERTICAL)
    checklist = wx.CheckListBox(panel, choices=NAMES, size=(-1, 100))
    listview = wx.ListCtrl(panel, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER,
                          size=(-1, 100))
    listview.InsertColumn(0, "Library", width=400)
    listview.EnableCheckBoxes(True)
    assert listview.HasCheckBoxes()
    for i, name in enumerate(NAMES):
        listview.InsertItem(i, name)
    boxes = [wx.CheckBox(panel, label=name) for name in NAMES]
    for control in (checklist, listview, *boxes):
        sizer.Add(control, 0, wx.EXPAND | wx.ALL, 4)
    panel.SetSizer(sizer)
    frame.Show()
    app.Yield()
    rows = []
    try:
        # Distinguish item selection from checked state: keep item 0 selected
        # while toggling both items in opposite directions.
        checklist.SetSelection(0)
        listview.Select(0)
        for phase in (False, True, False):
            targets = []
            for i, name in enumerate(NAMES):
                checked = phase if i == 0 else not phase
                checklist.Check(i, checked)
                listview.CheckItem(i, checked)
                boxes[i].SetValue(checked)
                assert checklist.IsChecked(i) == listview.IsItemChecked(i) == boxes[i].GetValue() == checked
                for kind, control, self_only in (("checklist", checklist, False),
                    ("native_listview", listview, False), ("native_checkbox", boxes[i], True)):
                    targets.append(dict(kind=kind, hwnd=int(control.GetHandle()), name=name,
                                        self_only=self_only, checked=checked, item=i))
            app.Yield()
            rows.extend(observe(app, targets))
        for row in rows:
            expected = row["checked"]
            ms = row["msaa"].get("state")
            ui = row["uia"].get("toggle")
            row["msaa_exact"] = (isinstance(ms, int) and row["msaa"].get("name") == row["name"]
                                 and bool(ms & 16) == expected)
            row["uia_exact"] = (type(ui) is int and row["uia"].get("name") == row["name"]
                                and ui == int(expected))
            legacy = row["uia"].get("legacy_state")
            row["uia_legacy_exact"] = (type(legacy) is int and row["uia"].get("name") == row["name"]
                                       and bool(legacy & 16) == expected)
        summary = {}
        for kind in ("checklist", "native_listview", "native_checkbox"):
            cases = [row for row in rows if row["kind"] == kind]
            summary[kind] = dict(cases=len(cases), msaa_exact=sum(r["msaa_exact"] for r in cases),
                                 uia_exact=sum(r["uia_exact"] for r in cases),
                                 uia_legacy_exact=sum(r["uia_legacy_exact"] for r in cases))
        keyboard = {}
        # Programmatically injected OS key; do not describe it as a physical key.
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        frame.Raise()
        for kind, control in (("native_listview", listview), ("native_checkbox", boxes[0])):
            control.SetFocus()
            if kind == "native_listview":
                listview.Focus(0)
                listview.Select(0)
                listview.CheckItem(0, False)
                read_checked = lambda: listview.IsItemChecked(0)
            else:
                boxes[0].SetValue(False)
                read_checked = boxes[0].GetValue
            app.Yield()
            if (int(user32.GetForegroundWindow() or 0) != int(frame.GetHandle())
                    or wx.Window.FindFocus() != control):
                keyboard[kind] = {"status": "NOT_RUN", "reason": "No owned focus"}
                continue
            sim = wx.UIActionSimulator()
            states = [bool(read_checked())]
            for _ in range(2):
                sim.Char(wx.WXK_SPACE)
                deadline = time.monotonic() + 2
                while bool(read_checked()) == states[-1] and time.monotonic() < deadline:
                    app.Yield()
                    time.sleep(.02)
                states.append(bool(read_checked()))
            keyboard[kind] = {"status": "PASS" if states == [False, True, False] else "FAIL",
                              "states": states}
        print(json.dumps(keyboard, ensure_ascii=True), flush=True)
        receipt = dict(keyboard=keyboard, source=os.environ.get("GITHUB_SHA"), wx=wx.version(), rows=rows,
                       summary=summary, physical_keyboard="NOT_RUN", nvda="NOT_RUN",
                       product_integration="NOT_RUN")
        Path(output).write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=True), flush=True)
        assert len(rows) == 18
        # Native checkboxes are positive controls; do not require the known
        # failing old list provider to pass a diagnostic experiment.
        assert summary["native_checkbox"] == dict(cases=6, msaa_exact=6, uia_exact=6, uia_legacy_exact=6)
    finally:
        frame.Destroy()
        app.Yield()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--client")
    parser.add_argument("--output", default="res13-check-state.json")
    args = parser.parse_args()
    if args.client is not None:
        client(json.loads(args.client))
    else:
        native(args.output)

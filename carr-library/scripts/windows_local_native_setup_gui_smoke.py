"""Actual owned Inno opt-in/Stop UI; no installed lifecycle or NVDA claim.

Run through the independently verified full f317 host. The carrier supplies the
compiled setup, its build receipt and independently retained Python/native pins.
No installer callback, consent handler, download, process runner or result is
replaced. Original standard-installer ownership helpers remain unchanged.
"""
from __future__ import annotations
import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import threading
import time
import traceback
import types

COMMON_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
STANDARD_BLOB = "f7ad5d260eb4c30809cbcb536094c13cc7b4c023"
SCHEMA = "resonance-inno-local-native-gui/1"
LOCALE_SECONDS = 300
HARD_SECONDS = 670
MAX_WINDOWS = 256
MAX_BYTES = 32 * 1024**2
# is-6_7_4 SetActiveLanguage removes the legacy ' >' from msgButtonNext
# before WizardForm assigns it; raw .isl strings are not the runtime captions.
LABELS = {
    "en": {
        "wizard": "Setup - Resonance", "next": "&Next", "install": "&Install",
        "cancel": "Cancel", "yes": "&Yes", "consent":
            "Download the two Windows setup files (about 1.3 MB)",
        "approval": "Select the download checkbox to continue, or cancel setup. A silent first install requires /CARRLOCALNATIVE=YES.",
        "stop": "Stop preparation",
        "failed": "Local preparation did not complete. The existing application and your libraries were retained. Review the setup log.",
        "exit_title": "Exit Setup",
        "exit": "Setup is not complete. If you exit now, the program will not be installed.\n\nYou may run Setup again at another time to complete the installation.\n\nExit Setup?",
    },
    "uk": {
        "wizard": "Встановлення — Resonance", "next": "&Далі", "install": "&Встановити",
        "cancel": "Скасувати", "yes": "&Так", "consent":
            "Завантажити два файли для Windows (близько 1,3 МБ)",
        "approval": "Позначте згоду на завантаження, щоб продовжити, або скасуйте встановлення. Перше тихе встановлення потребує /CARRLOCALNATIVE=YES.",
        "stop": "Зупинити підготовку",
        "failed": "Локальну підготовку не завершено. Наявну програму та ваші бібліотеки збережено. Перегляньте журнал встановлення.",
        "exit_title": "Вихід з програми встановлення",
        "exit": "Встановлення не завершено. Якщо ви вийдете зараз, програму не буде встановлено.\n\nВи можете відкрити програму встановлення пізніше.\n\nВийти з програми встановлення?",
    },
}


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "A complete SHA256 is required.")
    return value


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def ordinary(path, *, directory=False):
    info = Path(path).lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "Qualification paths must be ordinary and unredirected.")
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "Qualification requires an ordinary directory or singly linked file.")
    return info


def read_file(path, maximum=MAX_BYTES):
    path = Path(path)
    before = ordinary(path)
    require(before.st_size <= maximum, "The exact input exceeds its read bound.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "The input changed before its read.")
        raw = stream.read(maximum + 1)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "The held input changed during its read.")
    require(stamp(ordinary(path)) == stamp(before) and len(raw) == before.st_size, "The input changed.")
    return raw


def file_hash(path, maximum=2 * 1024**3):
    before = ordinary(path)
    require(before.st_size <= maximum, "The file exceeds its whole-byte budget.")
    h, total = hashlib.sha256(), 0
    with Path(path).open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "The file changed before hashing.")
        while block := stream.read(1024**2):
            total += len(block)
            require(total <= before.st_size, "The file grew while hashed.")
            h.update(block)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "The held file changed while hashed.")
    require(stamp(ordinary(path)) == stamp(before) and total == before.st_size, "The file changed after hashing.")
    return h.hexdigest()


def exact_json(raw):
    def unique(rows):
        result = {}
        for key, value in rows:
            require(key not in result, "Duplicate receipt key.")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def wizard_labels(language, application_version):
    # Pinned Inno is-6_7_4 expands the language's NameAndVersion custom
    # message when AppVerName is unset: "%1 version %2" / "%1, версія %2".
    # DisableWelcomePage=yes makes WizardForm use that exact expanded title.
    require(type(application_version) is str and
            re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}(?:[a-z0-9.]*)?", application_version),
            "The actual build receipt must contain the compiler's application version.")
    separator = {"en": " version ", "uk": ", версія "}[language]
    return {**LABELS[language], "wizard": LABELS[language]["wizard"] + separator + application_version}


def admit_build(record, setup_sha256, core_python_sha256, native_manifest_sha256):
    digest(setup_sha256)
    digest(core_python_sha256)
    digest(native_manifest_sha256)
    require(type(record) is dict and type(record.get("schema")) is int and record["schema"] == 1
            and record.get("status") == "BUILT_NOT_INSTALLED"
            and record.get("setup_sha256") == setup_sha256
            and record.get("release_status") == "unsigned-private-candidate",
            "The compiled setup differs from its actual original build receipt.")
    require(re.fullmatch("[0-9a-f]{40}", str(record.get("source_commit", ""))), "The build source is missing.")
    wizard_labels("en", record.get("application_version"))
    plan = record.get("local_native_preparation")
    require(type(plan) is dict and type(plan.get("schema")) is int and plan["schema"] == 1
            and plan.get("embedded_native_binaries") is False
            and plan.get("explicit_download_consent_required") is True
            and plan.get("repair_reuses_exact_owned_runtime") is True
            and plan.get("native_preparation_verified") is False,
            "Require the actual core-only setup with explicit local preparation.")
    for name in ("core_manifest_sha256", "target_manifest_sha256", "native_manifest_sha256", "bootstrap_sha256"):
        digest(plan.get(name))
    require(plan["target_manifest_sha256"] == record.get("bundle_manifest_sha256")
            and plan["native_manifest_sha256"] == native_manifest_sha256,
            "The predetermined native target differs from the independent authority.")
    return plan


def check_consent(row, *, pid, root, caption, checked, focused=False):
    require(type(row) is dict and row.get("pid") == pid and row.get("root") == root
            and row.get("visible") is True and row.get("enabled") is True
            and row.get("class_name") == "TNewCheckListBox"
            and row.get("self_role") == 0x23 and row.get("child_count") == 1
            and row.get("child_id") == 1 and row.get("role") == 0x2c
            and row.get("name") == caption and type(row.get("state")) is int,
            "The real one-item Inno MSAA consent control differs.")
    state = row["state"]
    require(not state & (0x1 | 0x20) and bool(state & 0x10) is checked,
            "The real consent is unavailable, mixed, or has the wrong checked state.")
    if focused:
        require(row.get("focus") == row.get("hwnd"), "Actual keyboard focus must be on that checklist.")
    return row


def cancelled_result(raw):
    value = exact_json(raw)
    require(type(value) is dict and type(value.get("schema")) is int and value["schema"] == 1 and value.get("status") == "CANCELLED"
            and type(value.get("error")) is str and value["error"].startswith("PreparationCancelled:")
            and type(value.get("notes")) is list and len(value["notes"]) <= 8
            and all(type(note) is str and len(note) <= 2048 for note in value["notes"]),
            "Stop requires the real original preparation cancellation receipt.")
    return value


def tree_hashes(root):
    root = Path(root)
    ordinary(root, directory=True)
    result, pending, total = {}, [root], 0
    while pending:
        directory = pending.pop()
        ordinary(directory, directory=True)
        with os.scandir(directory) as entries:
            for entry in entries:
                path = directory / entry.name
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                        "The synthetic library contains redirected entries.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                else:
                    ordinary(path)
                    total += info.st_size
                    require(len(result) < 1024 and total <= MAX_BYTES, "The synthetic library exceeds its bound.")
                    result[path.relative_to(root).as_posix()] = file_hash(path, MAX_BYTES)
    require(result, "The installed application must populate the synthetic library.")
    return result


def unchanged_installation(root, *, setup_sha256, target_sha256, registry, shortcuts):
    require(registry is None and not os.path.lexists(shortcuts), "No registration or Start-menu entry may be installed.")
    root = Path(root)
    if not root.exists():
        return {"state": "ABSENT", "files": []}
    ordinary(root, directory=True)
    names = {path.name for path in root.iterdir()}
    require(names <= {"managed-install.ini", "installation.lease"},
            "Stopped setup must not create application, maintenance or uninstaller files.")
    if names:
        require(names == {"managed-install.ini", "installation.lease"}, "A partial reservation needs both original markers.")
        require(read_file(root / "installation.lease", 0) == b"", "The actual fresh lease file changed.")
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.read_string(read_file(root / "managed-install.ini", 8192).decode("utf-8"))
        expected = {"schema": "1", "product": "Resonance.StandardInstall.v1", "state": "preparing",
                    "bundle_sha256": target_sha256, "setup_sha256": setup_sha256, "owner_sha256": "0" * 64}
        require(parser.sections() == ["installation"] and not parser.defaults()
                and dict(parser["installation"]) == expected, "The fresh reservation changed its predetermined identity.")
    return {"state": "FRESH_RESERVATION_ONLY" if names else "EMPTY", "files": sorted(names)}


def load_checked(name, expected):
    path = Path(__file__).with_name(name)
    raw = read_file(path, 256 * 1024)
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(actual == expected, "The original native ownership/observation helper changed.")
    module = types.ModuleType("resonance_inno_original_" + name.replace(".", "_"))
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


class Native:
    """Read a retained JobProcess family; never adopt an unrelated desktop window."""
    def __init__(self, owner, common, wx, record):
        self.owner, self.base, self.wx, self.record = owner, common.NativeWindows(), wx, record
        self.c, self.w, self.user, self.kernel = self.base.c, self.base.w, self.base.user, self.base.kernel
        self.handles, self.images, self.windows = {}, {}, set()
        self.simulator = wx.UIActionSimulator()
        self.callback = self.c.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback, self.w.LPARAM]
        self.user.EnumWindows.restype = self.w.BOOL
        self.user.EnumChildWindows.argtypes = [self.w.HWND, self.callback, self.w.LPARAM]
        self.user.EnumChildWindows.restype = self.w.BOOL
        for name in ("IsWindow", "SetForegroundWindow"):
            method = getattr(self.user, name)
            method.argtypes, method.restype = [self.w.HWND], self.w.BOOL
        self.user.GetAsyncKeyState.argtypes, self.user.GetAsyncKeyState.restype = [self.c.c_int], self.c.c_short
        self.kernel.IsProcessInJob.argtypes = [self.w.HANDLE, self.w.HANDLE, self.c.POINTER(self.w.BOOL)]
        self.kernel.IsProcessInJob.restype = self.w.BOOL
        self.kernel.GetExitCodeProcess.argtypes = [self.w.HANDLE, self.c.POINTER(self.w.DWORD)]
        self.kernel.GetExitCodeProcess.restype = self.w.BOOL
        import comtypes.client
        from comtypes import GUID
        self.msaa_interface = comtypes.client.GetModule(("{1EA4DBF0-3C3B-11CF-810C-00AA00389B71}", 1, 1)).IAccessible
        self.msaa = self.c.WinDLL("oleacc", use_last_error=True).AccessibleObjectFromWindow
        self.msaa.argtypes = [self.w.HWND, self.w.DWORD, self.c.POINTER(GUID),
                              self.c.POINTER(self.c.POINTER(self.msaa_interface))]
        self.msaa.restype = self.c.c_long

    def collect(self):
        require(self.owner._job, "The native owner no longer holds its private job.")
        pids = self.owner._process_ids()
        require(len(pids) <= 64, "The actual setup family exceeds its observation bound.")
        for pid in pids:
            if pid in self.handles:
                continue
            handle = self.kernel.OpenProcess(0x101000, False, pid)
            if not handle:
                if pid not in self.owner._process_ids():
                    continue
                raise self.c.WinError(self.c.get_last_error())
            self.handles[pid] = handle
            belongs = self.w.BOOL()
            require(self.kernel.IsProcessInJob(handle, self.owner._job, self.c.byref(belongs)) and belongs.value,
                    "The retained process is not a member of this exact owned job.")
            if self.base.exited(handle):
                continue
            size, buffer = self.w.DWORD(32768), self.c.create_unicode_buffer(32768)
            require(self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, self.c.byref(size)),
                    "The retained process image is unavailable.")
            self.images[pid] = str(Path(buffer.value).resolve(strict=True))
        return pids

    def live(self, pid):
        return pid in self.handles and not self.base.exited(self.handles[pid])

    def window(self, handle):
        pid = self.base.process_id(handle)
        require(self.live(pid), "Do not read or operate a window outside the live retained setup family.")
        self.windows.add((pid, int(handle)))
        text = self.base.text(handle)
        require(len(text) < 32767, "A native label was truncated.")
        return {"hwnd": int(handle), "pid": pid, "root": int(self.user.GetAncestor(handle, 2) or 0),
                "owner": int(self.user.GetWindow(handle, 4) or 0), "class_name": self.base.text(handle, class_name=True),
                "text": text, "visible": bool(self.user.IsWindowVisible(handle)),
                "enabled": bool(self.user.IsWindowEnabled(handle))}

    def rows(self, root=None):
        self.collect()
        result, errors = [], []
        @self.callback
        def visit(handle, ignored):
            try:
                if self.base.process_id(handle) not in self.handles:
                    return True
                if not self.live(self.base.process_id(handle)):
                    return True
                require(len(result) < MAX_WINDOWS, "The actual owned native tree exceeds its bound.")
                row = self.window(handle)
                if root is not None:
                    require(row["root"] == root, "A native child escaped its exact root.")
                result.append(row)
                return True
            except BaseException as error:
                errors.append(error)
                return False
        if root is None:
            self.user.EnumWindows(visit, 0)
        else:
            self.window(root)
            self.user.EnumChildWindows(root, visit, 0)
        if errors:
            raise errors[0]
        return result

    def foreground(self, root):
        row = self.window(root)
        require(row["visible"] and row["enabled"] and self.user.GetForegroundWindow() == root,
                "The exact live owned window must own foreground input.")
        return row

    def key(self, code, root):
        self.foreground(root)
        require(not any(self.user.GetAsyncKeyState(key) & 0x8000 for key in (16, 17, 18, 91, 92)),
                "Do not borrow an already-held keyboard modifier.")
        require(len(self.record["keys"]) < 256, "The native input sequence exceeds its bound.")
        self.record["keys"].append({"key": int(code), "window": int(root), "focus": int(self.base.focus() or 0)})
        pressed = False
        try:
            require(self.simulator.KeyDown(code), "Windows refused the actual key down.")
            pressed = True
        finally:
            if pressed:
                require(self.simulator.KeyUp(code), "Windows refused release of this probe's own key.")

    def button(self, root, caption):
        rows = [row for row in self.rows(root) if row["visible"] and row["enabled"]
                and row["class_name"] in ("TNewButton", "Button") and row["text"] == caption]
        require(len(rows) <= 1, "The actual button caption is ambiguous.")
        return rows[0]["hwnd"] if rows else None

    def checklist(self, root, caption):
        rows = [row for row in self.rows(root) if row["class_name"] == "TNewCheckListBox"
                and row["visible"] and row["enabled"]]
        require(len(rows) <= 1, "The native consent page has an unexpected additional checklist.")
        if not rows:
            return None
        row = rows[0]
        pointer = self.c.POINTER(self.msaa_interface)()
        iid = self.msaa_interface._iid_
        hr = self.msaa(row["hwnd"], 0xfffffffc, self.c.byref(iid), self.c.byref(pointer))
        require(hr >= 0 and bool(pointer), "The actual Inno MSAA provider is unavailable.")
        try:
            row.update(self_role=pointer.accRole[0], child_count=int(pointer.accChildCount),
                       child_id=1, name=pointer.accName[1], role=pointer.accRole[1],
                       state=pointer.accState[1], focus=int(self.base.focus() or 0))
        finally:
            pointer = None
        require(type(row["name"]) is str and len(row["name"]) <= 1024, "The actual consent name is invalid.")
        return row

    def body(self, root):
        values = [row["text"] for row in self.rows(root)
                  if row["visible"] and row["class_name"] in ("Static", "TNewStaticText")]
        require(sum(map(len, values)) <= 16384, "The actual dialog text exceeds its bound.")
        return "\n".join(values).replace("\r\n", "\n")

    def owned_popup(self, root):
        result = []
        for row in self.rows():
            if not row["visible"] or not row["enabled"] or row["hwnd"] == root:
                continue
            if row["class_name"] not in ("#32770", "TTaskDialogForm"):
                continue
            owner, seen = row["owner"], set()
            while owner and owner not in seen and len(seen) < 8:
                if owner == root:
                    result.append(row)
                    break
                seen.add(owner)
                owner = self.window(owner)["owner"]
        require(len(result) <= 1, "More than one actual owned modal prompt is active.")
        return result[0] if result else None

    def release_observation(self):
        errors = []
        for pid, handle in tuple(self.handles.items()):
            try:
                require(self.base.exited(handle), "A retained observed setup process remains live.")
                require(self.kernel.CloseHandle(handle), "An observation handle could not be released.")
                del self.handles[pid]
            except BaseException as error:
                errors.append(str(error))
        require(not errors, "; ".join(errors))


def wait_for(test, label, deadline, wx, *, pause=.025):
    while True:
        require(time.monotonic() < deadline, "Timed out: " + label)
        value = test()
        if value:
            return value
        wx.Yield()
        time.sleep(pause)


def focus_control(native, root, target, deadline, wx):
    for _ in range(48):
        native.foreground(root)
        if native.base.focus() == target:
            return
        previous = native.base.focus()
        native.key(wx.WXK_TAB, root)
        wait_for(lambda: native.base.focus() != previous, "actual Tab movement", min(deadline, time.monotonic() + 3), wx)
    raise AssertionError("Native Tab order did not reach the exact intended control.")


def press_button(native, root, caption, deadline, wx):
    target = wait_for(lambda: native.button(root, caption), "actual button: " + caption, deadline, wx)
    focus_control(native, root, target, deadline, wx)
    native.key(wx.WXK_SPACE, root)


def prepare_observation(native, wizard, python_sha256, plan):
    if not native.button(wizard, native.record["labels"]["stop"]):
        return None
    parents = native.base.parents()
    native.collect()
    candidates = []
    for pid, image in native.images.items():
        if not native.live(pid) or parents.get(pid) != native.window(wizard)["pid"]:
            continue
        path = Path(image)
        if path.name.casefold() != "python.exe" or path.parent.name.casefold() != "runtime" or path.parent.parent.name.casefold() != "payload":
            continue
        bootstrap = path.parents[2]
        if file_hash(path, 64 * 1024**2) != python_sha256:
            raise AssertionError("The actual preparation process runs another Python image.")
        require(file_hash(bootstrap / "helpers/local_native_bootstrap.py") == plan["bootstrap_sha256"]
                and file_hash(bootstrap / "helpers/local-native-target.json") == plan["target_manifest_sha256"]
                and file_hash(bootstrap / "helpers/local-native-runtime.json") == plan["native_manifest_sha256"],
                "The actual extracted preparation source or predetermined receipts changed.")
        require(native.live(pid), "Preparation exited before Stop could be observed.")
        candidates.append({"pid": pid, "parent": parents[pid], "image": image, "image_sha256": python_sha256,
                           "bootstrap": str(bootstrap)})
    require(len(candidates) <= 1, "The actual direct preparation process is ambiguous.")
    return candidates[0] if candidates else None


def run_locale(language, application_version, setup, work, logdir, plan, pins, common, standard, wx, persist):
    from carr_library.audio.windows_job import JobProcess
    from carr_library.audio.capture_types import AudioCleanupPending
    labels = wizard_labels(language, application_version)
    row = {"status": "FAIL", "labels": labels, "keys": [], "msaa": [], "errors": [],
           "owned_cleanup": "NOT_CONFIRMED"}
    persist(language, row)
    deadline = time.monotonic() + LOCALE_SECONDS
    directory = work / language
    directory.mkdir()
    root = directory / ("Резонанс-" + language + " Ω")
    library = directory / "synthetic external library"
    standard.owned_process([sys.executable, "-I", "-B", "-X", "utf8", "-c", standard.CREATE_LIBRARY, str(library)],
                          cwd=directory, log=logdir / (language + "-create-library.log"), timeout=60)
    library_before = tree_hashes(library)
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(standard.registry() is None and not os.path.lexists(shortcuts), "This account already has an installation.")
    require(not os.path.lexists(root), "Use a new per-locale program folder.")
    row["library_before"] = library_before
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("PYTHON", "PIP_"))}
    environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PIP_NO_INDEX="1", DO_NOT_TRACK="1")
    output = (logdir / (language + "-process.log")).open("xb")
    owner = native = None
    primary = None
    try:
        try:
            owner = JobProcess([str(setup), "/SP-", "/LANG=" + language, "/DIR=" + str(root),
                                "/LOG=" + str(logdir / (language + "-setup.log"))],
                               cwd=directory, env=environment, stdin_pipe=False, stdout=output, stderr=output)
        except AudioCleanupPending as error:
            standard.wait_cleanup_owner(error.cleanup_owner)
            raise
        native = Native(owner, common, wx, row)
        def wizard_ready():
            rows = [item for item in native.rows() if item["class_name"] == "TWizardForm"
                    and item["text"] == labels["wizard"] and item["visible"] and item["enabled"]]
            require(len(rows) <= 1, "Unexpected additional live setup wizard.")
            return rows[0]["hwnd"] if rows else None
        wizard = wait_for(wizard_ready, "actual owned setup wizard", deadline, wx)
        row["wizard"] = native.window(wizard)
        wait_for(lambda: native.user.GetForegroundWindow() == wizard, "setup foreground", deadline, wx)
        for _ in range(4):
            consent = native.checklist(wizard, labels["consent"])
            if consent is not None:
                break
            prior_body = native.body(wizard)
            press_button(native, wizard, labels["next"], deadline, wx)
            wait_for(lambda: native.body(wizard) != prior_body, "actual next wizard page", deadline, wx)
        else:
            raise AssertionError("The actual consent page did not appear through normal Next.")
        consent = check_consent(consent, pid=row["wizard"]["pid"], root=wizard, caption=labels["consent"], checked=False)
        row["msaa"].append(dict(consent, phase="unchecked_default"))
        row["unchecked_default"] = True
        press_button(native, wizard, labels["next"], deadline, wx)
        popup = wait_for(lambda: native.owned_popup(wizard), "actual unchecked Next refusal", deadline, wx)
        require(labels["approval"] in native.body(popup["hwnd"]), "The actual refusal text differs.")
        require(not os.path.lexists(root), "Unchecked Next must not start setup or reserve the application folder.")
        require(not any(Path(image).name.casefold() == "python.exe" and native.live(pid)
                        for pid, image in native.images.items()), "Unchecked Next started a preparation Python.")
        press_button(native, popup["hwnd"], "OK", deadline, wx)
        wait_for(lambda: not native.user.IsWindow(popup["hwnd"]) and native.user.GetForegroundWindow() == wizard,
                 "refusal returned to the same wizard", deadline, wx)
        consent = check_consent(native.checklist(wizard, labels["consent"]), pid=row["wizard"]["pid"],
                                root=wizard, caption=labels["consent"], checked=False)
        row["msaa"].append(dict(consent, phase="refused_and_still_unchecked"))
        row["no_consent_refused"] = True
        focus_control(native, wizard, consent["hwnd"], deadline, wx)
        check_consent(native.checklist(wizard, labels["consent"]), pid=row["wizard"]["pid"],
                      root=wizard, caption=labels["consent"], checked=False, focused=True)
        native.key(wx.WXK_SPACE, wizard)
        def checked_now():
            current = native.checklist(wizard, labels["consent"])
            if current is None or not int(current["state"]) & 0x10:
                return None
            return check_consent(current, pid=row["wizard"]["pid"], root=wizard,
                                 caption=labels["consent"], checked=True, focused=True)
        consent = wait_for(checked_now, "actual Space checked the consent", deadline, wx)
        row["msaa"].append(dict(consent, phase="explicit_space_checked"))
        row["native_opt_in"] = True
        press_button(native, wizard, labels["next"], deadline, wx)
        press_button(native, wizard, labels["install"], deadline, wx)
        preparation = wait_for(lambda: prepare_observation(native, wizard, pins["core_python_sha256"], plan),
                               "actual retained preparation Python and native Stop", deadline, wx)
        row["preparation"] = preparation
        persist(language, row)
        press_button(native, wizard, labels["stop"], deadline, wx)
        row["stop_key_sent"] = True
        def cancellation_complete():
            if native.live(preparation["pid"]):
                return None
            bootstrap = Path(preparation["bootstrap"])
            control = bootstrap / "local-native-1"
            if not (control / "result.json").is_file():
                return None
            require(read_file(control / "cancel.txt", 32) == b"cancel\n", "Actual Stop did not write its original request.")
            value = cancelled_result(read_file(control / "result.json", 65536))
            native.collect()
            if any(Path(image).name.casefold() == "python.exe" and native.live(pid)
                   for pid, image in native.images.items()):
                return None
            code = native.w.DWORD()
            require(native.kernel.GetExitCodeProcess(native.handles[preparation["pid"]], native.c.byref(code))
                    and code.value == 130, "The original preparation must actually exit130 after Stop.")
            row["preparation_exit_code"] = code.value
            return value
        row["preparation_result"] = wait_for(cancellation_complete, "actual preparation cancellation and family EOF", deadline, wx)
        row["stopped_after_owned_preparation_started"] = True
        wait_for(lambda: labels["failed"] in native.body(wizard), "actual preparation failure presentation", deadline, wx)
        press_button(native, wizard, labels["cancel"], deadline, wx)
        def exit_prompt_or_done():
            native.collect()
            if not owner._active_processes():
                return "DONE"
            return native.owned_popup(wizard)
        prompt = wait_for(exit_prompt_or_done, "normal Cancel/exit response", deadline, wx)
        if prompt != "DONE":
            require(prompt["text"] == labels["exit_title"] and labels["exit"] in native.body(prompt["hwnd"]),
                    "Only the exact owned incomplete-setup exit confirmation may be accepted.")
            press_button(native, prompt["hwnd"], labels["yes"], deadline, wx)
        wait_for(lambda: owner._active_processes() == 0, "normal owned setup-family exit", deadline, wx)
        row["remaining_owned_windows"] = [handle for pid, handle in native.windows
            if native.user.IsWindow(handle) and native.base.process_id(handle) == pid]
        require(not row["remaining_owned_windows"], "An original setup window remains after family exit.")
        row["setup_exit_code"] = owner.wait(timeout=0)
        require(row["setup_exit_code"] != 0, "Stopped setup must not report completed installation.")
        row["program_state"] = unchanged_installation(root, setup_sha256=pins["setup_sha256"],
            target_sha256=plan["target_manifest_sha256"], registry=standard.registry(), shortcuts=shortcuts)
        require(tree_hashes(library) == library_before, "Setup changed the populated external SQLite library.")
        row["installed_application_unchanged"], row["library_unchanged"] = True, True
        row["owned_processes"] = [{"pid": pid, "image": image, "exited": native.base.exited(native.handles[pid])}
                                  for pid, image in sorted(native.images.items())]
        row["status"] = "PASS"
    except BaseException as error:
        primary = error
        row["errors"].append(traceback.format_exc()[-16384:])
    finally:
        try:
            if owner is not None:
                # A successful path already completed through the real Cancel UI.
                # On failure the unchanged owner terminates only its own family;
                # forced diagnostic cleanup can never turn that failure into PASS.
                standard.stop_owned_process(owner)
            if native is not None:
                native.release_observation()
            row["owned_cleanup"] = "PASS"
        except BaseException as cleanup:
            row["errors"].append("Owned cleanup: " + str(cleanup)[:4096])
            row["status"] = "FAIL"
            if primary is None:
                primary = cleanup
            else:
                primary.add_note("Owned cleanup also failed: " + str(cleanup)[:2048])
        try:
            output.close()
        except BaseException as cleanup:
            row["errors"].append("Diagnostic output cleanup: " + str(cleanup)[:2048])
            row["status"] = "FAIL"
            if primary is None:
                primary = cleanup
            else:
                primary.add_note("Diagnostic output cleanup also failed: " + str(cleanup)[:2048])
        persist(language, row)
    if primary is not None:
        raise primary
    return row


def run(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.flags.utf8_mode
            and sys.dont_write_bytecode, "Use the actual verified full f317 isolated Windows host.")
    setup, build = args.setup.resolve(strict=True), args.build_evidence.resolve(strict=True)
    pins = {"setup_sha256": file_hash(setup), "build_evidence_sha256": file_hash(build, 1024**2),
            "core_python_sha256": digest(args.core_python_sha256),
            "native_manifest_sha256": digest(args.native_manifest_sha256)}
    record = exact_json(read_file(build, 1024**2))
    plan = admit_build(record, **{key: pins[key] for key in ("setup_sha256", "core_python_sha256", "native_manifest_sha256")})
    parent = args.work.parent.resolve(strict=True)
    ordinary(parent, directory=True)
    work = parent / args.work.name
    require(not os.path.lexists(work) and work not in setup.parents and setup.parent not in work.parents,
            "Use a fresh work directory outside the compiled setup.")
    work.mkdir()
    report = args.report.absolute()
    require(not os.path.lexists(report), "Use a new qualification report.")
    report.parent.mkdir(parents=True, exist_ok=True)
    ordinary(report.parent, directory=True)
    require(not report.is_relative_to(work), "Keep text evidence separate from the synthetic work tree.")
    summary = {"schema": SCHEMA, "status": "FAIL", **pins, "source_commit": record["source_commit"],
               "core_manifest_sha256": plan["core_manifest_sha256"], "target_manifest_sha256": plan["target_manifest_sha256"],
               "locales": {}, "errors": [], "utility_blob": COMMON_BLOB, "standard_helper_blob": STANDARD_BLOB,
               "nvda": "NOT_RUN", "physical_keyboard": "NOT_RUN",
               "installation_repair_uninstall": "SEPARATE_NATIVE_LIFECYCLE_GATE"}
    lock = threading.RLock()
    done = threading.Event()
    def persist(language=None, row=None):
        with lock:
            if language is not None:
                summary["locales"][language] = row
            raw = encoded(summary)
            require(len(raw) <= 1024**2, "The actual native receipt exceeds its bound.")
            temporary = report.with_suffix(".next")
            with temporary.open("xb") as stream:
                stream.write(raw)
            os.replace(temporary, report)
    def watchdog():
        if not done.wait(HARD_SECONDS):
            with lock:
                summary["status"] = "FAIL"
                summary["errors"].append("The owned native observation exceeded its fail-only hard lifetime.")
            try:
                persist()
            finally:
                os._exit(4)
    threading.Thread(target=watchdog, daemon=True, name="inno-gui-fail-only-watchdog").start()
    common = load_checked("windows_local_companion_gui_smoke.py", COMMON_BLOB)
    standard = load_checked("windows_standard_installer_smoke.py", STANDARD_BLOB)
    import wx
    require(tuple(wx.VERSION[:3]) == (4, 2, 4), "Use the retained actual wxPython 4.2.4.")
    gui = wx.App(False)
    gui.SetExitOnFrameDelete(False)
    try:
        for language in ("en", "uk"):
            run_locale(language, record["application_version"], setup, work, report.parent,
                       plan, pins, common, standard, wx, persist)
        require(file_hash(setup) == pins["setup_sha256"] and file_hash(build) == pins["build_evidence_sha256"],
                "The exact compiled setup or original build receipt changed.")
        require(set(summary["locales"]) == {"en", "uk"}
                and all(row["status"] == "PASS" and row["owned_cleanup"] == "PASS"
                        and not row["errors"] for row in summary["locales"].values()),
                "Both real native locale flows and normal cleanup must pass.")
        summary["status"] = "PASS"
    except BaseException:
        summary["errors"].append(traceback.format_exc()[-16384:])
        persist()
        raise
    finally:
        done.set()
        persist()
    print(encoded({"schema": SCHEMA, "status": summary["status"], **pins}).decode("ascii"), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("setup", "build-evidence", "work", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--core-python-sha256", required=True)
    parser.add_argument("--native-manifest-sha256", required=True)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())

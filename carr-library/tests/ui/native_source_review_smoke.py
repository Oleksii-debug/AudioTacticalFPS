"""Installed Windows PDF review: real Tab/UIA/MSAA and cancel-only native decisions.

The authored PDF and explicitly labelled synthetic prior review are fixtures.
This does not certify a human source comparison, NVDA, or production approval.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from hashlib import sha1, sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import sysconfig
from tempfile import mkdtemp
import time


PROJECT = Path(__file__).resolve().parents[2]
PROVIDER_BLOB = "40f5dcd763d26a7d1ff88b89d52d5f97ddfa2944"
IDENTITY_BLOB = "1dbe916f0a915bc60e405c68296e4f17c41d027b"
EXPECTED_PYTHON_FILES = 457
CAPTIONS = {
    "en": ("Independent review instructions", "Full extracted PDF page text",
           "Independent reviewer's name or reference", "Source review status"),
    "uk": ("Інструкції незалежної перевірки", "Повний отриманий текст сторінки PDF",
           "Ім’я або позначення незалежного перевіряльника", "Стан перевірки джерела"),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def pinned_namespace(relative, expected):
    path = PROJECT / relative
    require(path.is_file() and not path.is_symlink(), "A reviewed helper is not an ordinary file.")
    raw = path.read_bytes()
    actual = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(actual == expected, "A reviewed helper differs: " + relative)
    namespace = runpy.run_path(str(path))
    require(path.read_bytes() == raw, "A reviewed helper changed while loading.")
    return namespace, {"path": str(path), "git_blob": actual, "sha256": sha256(raw).hexdigest()}


def installed_origins():
    site = Path(sysconfig.get_path("purelib")).resolve(strict=True)
    prefix = Path(sys.prefix).resolve(strict=True)
    require(site.is_relative_to(prefix) and not site.is_relative_to(PROJECT),
            "The installed site-packages must belong to this interpreter.")
    origins = {}
    for name, module in sorted(tuple(sys.modules.items())):
        if name.split(".", 1)[0] not in {"carr_library", "bootstrap"} or module is None:
            continue
        expected = site.joinpath(*name.split("."))
        filename = getattr(module, "__file__", None)
        if filename is None:
            paths = tuple(Path(value).resolve(strict=True) for value in getattr(module, "__path__", ()))
            require(paths == (expected.resolve(strict=True),),
                    "An application namespace is not wholly installed: " + name)
            origins[name] = {"namespace": [str(path) for path in paths]}
        else:
            path = Path(filename).resolve(strict=True)
            require(path in (expected.with_suffix(".py"), expected / "__init__.py")
                    and path.is_relative_to(site) and not path.is_relative_to(PROJECT),
                    "An application module is shadowed by source: " + name)
            origins[name] = {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}
    return origins


def installed_identity(verifier):
    selected = {}
    site = Path(sysconfig.get_path("purelib")).resolve(strict=True)
    for name in ("carr_library", "bootstrap"):
        expected = site / name / "__init__.py"
        spec = importlib.util.find_spec(name)
        require(spec is not None and spec.origin is not None
                and Path(spec.origin).resolve(strict=True) == expected.resolve(strict=True),
                "The application root does not resolve to the installed prefix: " + name)
        package = importlib.import_module(name)
        selected[name] = Path(package.__file__).resolve(strict=True).parent
    count = verifier(PROJECT, selected)
    require(count == EXPECTED_PYTHON_FILES, "The complete installed Python inventory changed.")
    return {"declared_python_files": count, "packages": {key: str(value) for key, value in selected.items()},
            "loaded_origins": installed_origins()}


def source_identity(expected):
    require(len(expected) == 40 and all(value in "0123456789abcdef" for value in expected),
            "An exact source commit is required.")
    git = shutil.which("git")
    require(git is not None, "Git is needed to bind the immutable qualification checkout.")
    command = [str(Path(git).resolve(strict=True)), "-C", str(PROJECT)]
    actual = subprocess.check_output(command + ["rev-parse", "HEAD"], text=True, timeout=10).strip()
    require(actual == expected, "The checkout differs from its requested source commit.")
    subprocess.run(command + ["diff", "--quiet", "--exit-code", "HEAD", "--",
                   "src", "bootstrap", "pyproject.toml", "scripts/ci_check.py",
                   "tests/ui/native_source_review_smoke.py",
                   "tests/ui/probe_catalog_quality_providers.py"], check=True, timeout=10)
    return actual


def source_snapshot(library, workspace, source, asset):
    paths = {"original": source, "retained": library.assets.resolve(asset),
             "catalog": library.database, "imports": library.root / "imports.sqlite"}
    files = {}
    for key, path in paths.items():
        if not path.exists():
            require(key == "imports", "A synthetic source or database disappeared.")
            files[key] = None
            continue
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16 * 1024 * 1024,
                "Unexpected synthetic source/database geometry.")
        raw = path.read_bytes()
        files[key] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    with library.read(workspace) as db:
        reviews = [list(row) for row in db.execute(
            "SELECT edition,revision,physical,raw_sha256,render_sha256,renderer,reviewer,active "
            "FROM source_page_review ORDER BY edition,revision,physical")]
    return {"files": files, "reviews": reviews}


def key(wx, code):
    simulator = wx.UIActionSimulator()
    try:
        require(simulator.KeyDown(code), "Windows refused the native key.")
    finally:
        require(simulator.KeyUp(code), "Windows refused to release the native key.")


def review_dialog(wx, app, frame, ui, current, language, provider, observations, check):
    """The production action opens/destroys the modal; only a real Escape succeeds."""
    from carr_library.ui.studio_dialog_language import dialog_translator

    tr = dialog_translator(frame, ui._UK)
    title = tr("Independent PDF text review")
    state = {"active": True, "observer": None, "escape": False}
    errors, timers = [], []
    deadline = time.monotonic() + 15

    def dialogs():
        return [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.GetParent() is frame
                and window.GetTitle() == title]

    def close_observer():
        if state["observer"] is not None:
            state["observer"].close()

    def abort(error):
        errors.append(error)
        try:
            close_observer()
        except BaseException as cleanup_error:
            errors.append(cleanup_error)
        for dialog in dialogs():
            if dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)  # Failure cleanup only; errors remain fatal.

    def defaults():
        check("review." + language + ".consent_remains_unset",
              state["fields"][2].GetValue() == "" and state["fields"][2].IsEditable()
              and not state["confirmed"].GetValue() and not state["record"].IsEnabled())

    def poll():
        if not state["active"]:
            return
        try:
            require(time.monotonic() < deadline, "The source review modal exceeded15 seconds.")
            found = dialogs()
            require(len(found) == 1 and found[0].IsModal(), "The exact owned review modal is missing.")
            dialog = found[0]
            if state["observer"] is None:
                children = list(dialog.GetChildren())
                fields = []
                for caption in CAPTIONS[language]:
                    controls = [control for control in children
                                if isinstance(control, wx.TextCtrl) and control.GetName() == caption]
                    require(len(controls) == 1, "A required source-review field is missing or duplicated.")
                    control = controls[0]
                    position = children.index(control)
                    check("review." + language + ".caption." + str(len(fields)),
                          position > 0 and isinstance(children[position - 1], wx.StaticText)
                          and children[position - 1].GetLabelText() == caption)
                    fields.append(control)
                state["fields"] = fields
                for index in (0, 1, 3):
                    require(not fields[index].IsEditable()
                            and fields[index].GetWindowStyleFlag() & wx.TE_READONLY
                            and fields[index].GetWindowStyleFlag() & wx.TE_MULTILINE,
                            "A read-only review field is not keyboard-eligible multiline text.")
                state["confirmed"], = [control for control in children
                    if isinstance(control, wx.CheckBox)
                    and control.GetName() == tr("Confirm completed independent comparison")]
                state["record"], = [control for control in children
                    if isinstance(control, wx.Button)
                    and control.GetLabel() == tr("&Record independent text review")]
                cancel, = [control for control in children
                           if isinstance(control, wx.Button) and control.GetId() == wx.ID_CANCEL]
                check("review." + language + ".leave_unchanged_is_default",
                      dialog.GetDefaultItem() == cancel and dialog.GetEscapeId() == wx.ID_CANCEL
                      and cancel.GetLabel() == tr("&Leave unchanged"))
                expected = (tr(ui.REVIEW_GUIDANCE), current.page.preview, "",
                            tr("Unverified. No independent text review is recorded."))
                state["values"] = expected
                check("review." + language + ".full_literal_preview",
                      tuple(control.GetValue() for control in fields) == expected
                      and "$(this is data) {raw} &" in fields[1].GetValue())
                defaults()
                state["observer"] = provider["NativeControlObservation"](
                    wx, dialog, tuple(zip(("guidance", "preview", "reviewer", "status"),
                                          fields, CAPTIONS[language])), observations, timeout=8)
                state["observer"].record.update(scenario="pdf-review", ui_language=language,
                    preview_sha256=sha256(current.page.preview.encode("utf-8")).hexdigest(),
                    dismissal="NOT_REQUESTED")
            if not state["observer"].advance():
                timers.append(wx.CallLater(20, poll))
                return
            defaults()
            check("review." + language + ".text_unchanged_after_native_tab",
                  tuple(control.GetValue() for control in state["fields"]) == state["values"])
            state["escape"] = True
            state["observer"].record["dismissal"] = "NATIVE_ESCAPE_REQUESTED"
            key(wx, wx.WXK_ESCAPE)
        except BaseException as error:
            abort(error)

    watchdog = wx.CallLater(15000, lambda: abort(TimeoutError("Source review modal deadline.")))
    timers.append(wx.CallLater(20, poll))
    try:
        frame.source_review_actions.review()
    except BaseException as error:
        abort(error)
    finally:
        state["active"] = False
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        try:
            close_observer()
        except BaseException as error:
            errors.append(error)
        app.Yield()
        if state["observer"] is not None:
            state["observer"].record["caller_errors"] = [
                {"type": type(error).__name__, "message": str(error)} for error in errors]
    if errors:
        raise errors[0]
    check("review." + language + ".native_escape_left_unchanged",
          state["escape"] and state["observer"] is not None
          and state["observer"].record["status"] == "PASS" and not dialogs()
          and frame.status.GetValue() == tr(
              "Review left unchanged. The extracted text remains available for reading."))
    state["observer"].record["dismissal"] = "NATIVE_ESCAPE_CANCELLED"


def native_api():
    api = ctypes.WinDLL("user32", use_last_error=True)
    signatures = {
        "GetForegroundWindow": ([], wintypes.HWND),
        "GetFocus": ([], wintypes.HWND),
        "GetWindow": ([wintypes.HWND, wintypes.UINT], wintypes.HWND),
        "GetWindowThreadProcessId": ([wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        "GetDlgCtrlID": ([wintypes.HWND], ctypes.c_int),
        "GetClassNameW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        "IsChild": ([wintypes.HWND, wintypes.HWND], wintypes.BOOL),
        "GetWindowTextW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        "IsWindow": ([wintypes.HWND], wintypes.BOOL),
        "EndDialog": ([wintypes.HWND, ctypes.c_ssize_t], wintypes.BOOL),
    }
    for name, (arguments, result) in signatures.items():
        getattr(api, name).argtypes = arguments
        getattr(api, name).restype = result
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    api.EnumWindows.argtypes = [callback, wintypes.LPARAM]
    api.EnumWindows.restype = wintypes.BOOL
    api.EnumChildWindows.argtypes = [wintypes.HWND, callback, wintypes.LPARAM]
    api.EnumChildWindows.restype = wintypes.BOOL
    return api, callback


def revoke_default_no(wx, app, frame, ui, language, observations, check):
    """The existing YES_NO TaskDialog has no Escape route; native Enter chooses No."""
    from carr_library.ui.studio_dialog_language import dialog_translator

    tr = dialog_translator(frame, ui._UK)
    title = tr("Revoke selected PDF page review")
    api, callback_type = native_api()
    errors, timers = [], []
    state = {"active": True, "hwnd": None, "enter": False}
    record = {"scenario": "pdf-revoke", "ui_language": language, "status": "RUNNING",
              "dismissal": "NOT_REQUESTED", "review_authority": "AUTHORED_SYNTHETIC_FIXTURE_ONLY"}
    observations.append(record)
    deadline = time.monotonic() + 15
    frame_hwnd = int(frame.GetHandle())

    def pid(hwnd):
        value = wintypes.DWORD()
        require(bool(api.GetWindowThreadProcessId(hwnd, ctypes.byref(value))), "Native window is absent.")
        return value.value

    def text(hwnd):
        result = ctypes.create_unicode_buffer(4096)
        size = api.GetWindowTextW(hwnd, result, len(result))
        require(0 <= size < len(result) - 1, "Native dialog text exceeds its observation bound.")
        return result.value

    def owned(hwnd):
        return bool(hwnd and api.IsWindow(hwnd) and pid(hwnd) == os.getpid()
                    and api.GetWindow(hwnd, 4) == frame_hwnd and text(hwnd) == title)

    def dialogs():
        matches, enumeration_errors = [], []

        @callback_type
        def visit(hwnd, unused):
            try:
                if owned(hwnd):
                    matches.append(int(hwnd))
            except BaseException as error:
                enumeration_errors.append(error)
            return True

        require(api.EnumWindows(visit, 0), "Cannot enumerate the owned native TaskDialog.")
        if enumeration_errors:
            raise enumeration_errors[0]
        return matches

    def buttons(hwnd):
        # TaskDialog command IDs do not identify direct child HWNDs. Inspect
        # the actual owned native Button descendants and their literal labels.
        controls, enumeration_errors = [], []

        @callback_type
        def visit(child, unused):
            try:
                require(len(controls) < 128, "Too many native TaskDialog buttons.")
                class_name = ctypes.create_unicode_buffer(256)
                require(api.GetClassNameW(child, class_name, len(class_name)) > 0,
                        "The native TaskDialog child class is unavailable.")
                if class_name.value.casefold() != "button":
                    return True
                require(api.IsChild(hwnd, child) and pid(child) == os.getpid(),
                        "A native TaskDialog button escaped its owned dialog.")
                controls.append({"hwnd": int(child), "native_class": class_name.value,
                                 "native_id": api.GetDlgCtrlID(child), "caption": text(child)})
            except BaseException as error:
                enumeration_errors.append(error)
            return True

        api.EnumChildWindows(hwnd, visit, 0)
        if enumeration_errors:
            raise enumeration_errors[0]
        return controls

    def abort(error):
        errors.append(error)
        record["status"] = "FAIL"
        try:
            for hwnd in dialogs():
                require(api.EndDialog(hwnd, 7), "Failed to close the owned failed TaskDialog.")
                record["failure_cleanup"] = "END_DIALOG_NO"
        except BaseException as cleanup_error:
            errors.append(cleanup_error)

    def poll():
        if not state["active"]:
            return
        try:
            require(time.monotonic() < deadline, "The revoke TaskDialog exceeded15 seconds.")
            matches = dialogs()
            if not matches:
                timers.append(wx.CallLater(20, poll))
                return
            require(len(matches) == 1, "The owned revoke TaskDialog is not unique.")
            hwnd = matches[0]
            state["hwnd"] = hwnd
            require(api.GetForegroundWindow() == hwnd, "The native revoke TaskDialog lost foreground ownership.")
            controls = buttons(hwnd)
            focus = int(api.GetFocus() or 0)
            no_caption = tr("&Leave unchanged").replace("&", "")
            yes_caption = tr("&Revoke review").replace("&", "")
            record.update(dialog_hwnd=int(hwnd), app_pid=os.getpid(),
                          native_buttons=controls, observed_initial_focus_hwnd=focus,
                          expected_no_caption=no_caption, expected_yes_caption=yes_caption)
            no_matches = [row for row in controls if row["caption"].replace("&", "") == no_caption]
            yes_matches = [row for row in controls if row["caption"].replace("&", "") == yes_caption]
            require(len(no_matches) == len(yes_matches) == 1,
                    "The exact owned native Yes/No buttons are missing or ambiguous.")
            no, yes = no_matches[0]["hwnd"], yes_matches[0]["hwnd"]
            check("revoke." + language + ".native_no_is_initial_focus",
                  no != yes and api.IsChild(hwnd, no) and api.IsChild(hwnd, yes)
                  and pid(no) == pid(yes) == os.getpid() and focus == no)
            record.update(default_no_hwnd=no, affirmative_hwnd=yes,
                          no_caption=text(no), yes_caption=text(yes), initial_focus="NATIVE_NO",
                          dismissal="NATIVE_ENTER_REQUESTED")
            state["enter"] = True
            key(wx, wx.WXK_RETURN)
        except BaseException as error:
            abort(error)

    watchdog = wx.CallLater(15000, lambda: abort(TimeoutError("Source revocation modal deadline.")))
    timers.append(wx.CallLater(20, poll))
    try:
        frame.source_review_actions.revoke()
    except BaseException as error:
        abort(error)
    finally:
        state["active"] = False
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        app.Yield()
        record["caller_errors"] = [{"type": type(error).__name__, "message": str(error)} for error in errors]
    if errors:
        raise errors[0]
    check("revoke." + language + ".native_enter_selected_default_no",
          state["enter"] and state["hwnd"] is not None and not api.IsWindow(state["hwnd"])
          and frame.status.GetValue() == tr("Review left unchanged."))
    record.update(status="PASS", dismissal="NATIVE_ENTER_DEFAULT_NO")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print(json.dumps({"status": "NOT_RUN", "reason": "Native Windows required"}))
        return 77
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 11),
            "Use the installed CPython3.11 with -I -B.")
    require(not args.report.exists() and args.report.parent.is_dir(), "Use a new report in an existing folder.")
    report = {"schema": "resonance-native-source-review/1", "status": "RUNNING",
              "source_commit": args.source_commit, "python": sys.version, "nvda": "NOT_RUN",
              "human_source_comparison": "NOT_RUN", "provider_observations": [], "checks": []}
    frame, app, original_run_job = None, None, None
    primary = None
    scratch_root = None

    def check(name, condition):
        require(condition, name)
        report["checks"].append(name)

    try:
        source_identity(args.source_commit)
        namespace, identity_helper = pinned_namespace("scripts/ci_check.py", IDENTITY_BLOB)
        verifier_namespace = {}
        exec(namespace["INSTALLED_IDENTITY"], verifier_namespace)
        verifier = verifier_namespace["verify_packaged_python"]
        report["identity_helper"] = identity_helper
        report["installed_before"] = installed_identity(verifier)
        provider, report["provider_helper"] = pinned_namespace(
            "tests/ui/probe_catalog_quality_providers.py", PROVIDER_BLOB)
        import wx
        from importlib.metadata import version
        report["native_dependencies"] = {name: version(name) for name in ("wxPython", "comtypes", "reportlab")}
        require(report["native_dependencies"] == {"wxPython": "4.2.4", "comtypes": "1.5.0", "reportlab": "4.4.9"},
                "The native source-review dependencies differ from the installed gate.")
        from reportlab.pdfgen.canvas import Canvas
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame, DesktopSearchPanel
        from carr_library.ui import source_review as ui

        app = wx.App(False)
        root = Path(mkdtemp(prefix="carr-native-source-review-"))
        scratch_root = root
        source = root / "synthetic.pdf"
        canvas = Canvas(str(source), invariant=1)
        canvas.drawString(72, 700, "Railway history on the first original page.")
        canvas.showPage()
        canvas.drawString(72, 700, "Second original page about canals.")
        canvas.save()
        library = LibraryApp(root / "library")
        workspace = library.create_workspace("Synthetic source-review native qualification")
        imported = library._import_file(workspace, source, title="Synthetic title; $(this is data) {raw} &")
        check("fixture.actual_pdf_import_complete", imported["state"] == "complete")
        frame = DesktopFrame(library)
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        app.Yield()
        check("fixture.actual_workspace_opened", frame.active == (workspace, None) and frame.book is not None)
        panel = frame.book.GetCurrentPage()
        check("fixture.actual_search_panel", isinstance(panel, DesktopSearchPanel))
        panel.query.SetValue("Railway history")
        panel.on_search(None)
        deadline = time.monotonic() + 20
        while frame.working and time.monotonic() < deadline:
            app.Yield()
            time.sleep(.01)
        check("fixture.actual_search_settled", not frame.working and panel.model.row_count() == 1)
        hit = panel.selected()
        current = ui.PdfReviewSession(library, workspace, hit.ref, hit.revision)
        check("fixture.full_unverified_pdf_page", current.page.state == "unverified"
              and current.page.locator.index == 1
              and "Railway history on the first original page." in current.page.raw_text)
        report["literal_preview"] = current.page.preview
        report["synthetic_fixture"] = {"original_sha256": sha256(source.read_bytes()).hexdigest(),
            "retained_asset": imported["asset"], "raw_text_sha256": current.page.raw_sha256}
        original_run_job = frame.run_job
        jobs = []

        def forbidden_job(*arguments, **keywords):
            jobs.append(str(arguments[0]) if arguments else "unnamed")
            raise AssertionError("Cancel-only source review attempted an application write job.")

        frame.run_job = forbidden_job
        before = source_snapshot(library, workspace, source, imported["asset"])
        require(before["reviews"] == [], "The synthetic PDF started with an unexpected review.")
        for language in ("en", "uk"):
            frame.set_interface_language(language)
            app.Yield()
            check("review." + language + ".actual_interface_language", frame.ui_language == language)
            review_dialog(wx, app, frame, ui, current, language, provider,
                          report["provider_observations"], check)
            check("review." + language + ".original_database_unchanged",
                  source_snapshot(library, workspace, source, imported["asset"]) == before and not jobs)
        report["unverified_source_before_after"] = before
        # Explicit synthetic fixture preparation is separate from every
        # native observation; it is not evidence of human source approval.
        current.approve("AUTHORED SYNTHETIC FIXTURE ONLY; not a human comparison", confirmed=True)
        reviewed = source_snapshot(library, workspace, source, imported["asset"])
        require(len(reviewed["reviews"]) == 1 and reviewed["reviews"][0][-1] == 1,
                "The synthetic revocation precondition was not created.")
        for language in ("en", "uk"):
            frame.set_interface_language(language)
            app.Yield()
            revoke_default_no(wx, app, frame, ui, language,
                              report["provider_observations"], check)
            check("revoke." + language + ".original_review_database_unchanged",
                  source_snapshot(library, workspace, source, imported["asset"]) == reviewed and not jobs)
        report["synthetic_review_before_after"] = reviewed
        check("complete.native_observation_inventory",
              [(row["scenario"], row["ui_language"], row["status"])
               for row in report["provider_observations"]]
              == [("pdf-review", "en", "PASS"), ("pdf-review", "uk", "PASS"),
                  ("pdf-revoke", "en", "PASS"), ("pdf-revoke", "uk", "PASS")])
        frame.run_job = original_run_job
        frame.Close()
        deadline = time.monotonic() + 5
        while frame and time.monotonic() < deadline:
            app.Yield()
            time.sleep(.01)
        check("complete.actual_frame_closed", not frame)
        frame = None
        report["installed_after"] = installed_identity(verifier)
        source_identity(args.source_commit)
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["status"] = "FAIL"
        report["error"] = {"type": type(error).__name__, "message": str(error)}
    finally:
        if frame is not None and frame:
            try:
                if original_run_job is not None:
                    frame.run_job = original_run_job
                frame.cancel_event.set()
                deadline = time.monotonic() + 10
                while frame.working and time.monotonic() < deadline:
                    app.Yield()
                    time.sleep(.01)
                require(not frame.working, "The owned search worker did not settle during cleanup.")
                frame.Close()
                deadline = time.monotonic() + 5
                while frame and time.monotonic() < deadline:
                    app.Yield()
                    time.sleep(.01)
                require(not frame, "The owned qualification frame did not close.")
            except BaseException as error:
                report["status"] = "FAIL"
                report["cleanup_error"] = {"type": type(error).__name__, "message": str(error)}
                if primary is None:
                    primary = error
        try:
            if scratch_root is not None:
                if frame is None or not frame:
                    shutil.rmtree(scratch_root)
                else:
                    report["retained_owned_scratch"] = str(scratch_root)
                    raise RuntimeError("Owned scratch is retained because the frame/worker did not settle.")
        except BaseException as error:
            report["status"] = "FAIL"
            report["temporary_cleanup_error"] = {"type": type(error).__name__, "message": str(error)}
            if primary is None:
                primary = error
        with args.report.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
    if primary is not None:
        raise primary
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

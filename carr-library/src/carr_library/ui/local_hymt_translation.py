"""Native Hy-MT3 package actions for the translation workspace."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from .. import local_hymt_runtime as runtime
from .studio_dialog_language import accessible_caption


INSTALL_NOTICE = (
    "Download about 5.3 GB of original Hy-MT3 model and runtime components? "
    "Preparation needs at least 12 GiB of free space and creates a new separate folder. "
    "The model uses the Apache 2.0 license; the original component licenses will be saved with it. "
    "Preparation runs the local setup program. The translator starts only when you press Start. "
    "Your library text is not sent during installation."
)


class LocalHyMTControls:
    """Run package verification, setup and owned lifecycle on the shared worker."""
    def __init__(self, wx, frame, dialog, layout, field, *, translate, begin,
                 busy, closing, cancelled, report, profile_ready, profile_store):
        self.wx, self.frame, self.dialog = wx, frame, dialog
        self.t, self.begin, self.busy, self.closing = translate, begin, busy, closing
        self.cancelled, self.report, self.profile_ready = cancelled, report, profile_ready
        self.profile_store, self.owner = profile_store, None
        self._progress_unavailable = False
        self.folder = field("Installed local translation package", style=wx.TE_READONLY)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self.buttons = {}
        for name, label in (("install", "Install local translator..."),
                            ("choose", "Choose installed local translator..."),
                            ("start", "Start local translator"),
                            ("stop", "Stop local translator")):
            caption = self.t(label)
            button = wx.Button(dialog, label=caption)
            button.SetName(accessible_caption(caption))
            button.Bind(wx.EVT_BUTTON, getattr(self, name))
            row.Add(button, 0, wx.ALL, 3)
            self.buttons[name] = button
        layout.Add(row, 0, wx.EXPAND)

    def refresh(self):
        try:
            selected = runtime.selection()
            self.folder.ChangeValue(selected["root"] if selected else self.t("No local translation package selected."))
        except Exception as error:
            self.folder.ChangeValue(self.t("Local translation selection needs review."))
            self.report(str(error))
        self.controls()

    def has_owner(self):
        return self.owner is not None and self.owner.process is not None

    def controls(self):
        enabled = not self.busy() and not self.closing()
        owned = self.has_owner()
        for name in ("install", "choose", "start"):
            self.buttons[name].Enable(enabled and not owned)
        self.buttons["stop"].Enable(enabled and owned)

    def _available(self):
        return not self.busy() and not self.closing() and not self.has_owner()

    def _selected(self, result):
        self.refresh()
        message = self.t("Selected local translation package: {path}", path=result["root"])
        if result.get("progress_observation") == "UNAVAILABLE" or self._progress_unavailable:
            message += " " + self.t("Progress reporting is unavailable.")
        self.report(message)

    def choose(self, event=None):
        if not self._available():
            return
        wx = self.wx
        chooser = wx.DirDialog(self.dialog, self.t("Choose the installed local translation folder"),
                               style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if chooser.ShowModal() != wx.ID_OK:
                return
            root = Path(chooser.GetPath())
        finally:
            chooser.Destroy()
        self._progress_unavailable = False
        self.begin("Verifying the installed local translator",
            lambda: runtime.choose_companion(root, cancelled=self.cancelled), self._selected)

    def _destination(self):
        wx = self.wx
        target = wx.DirDialog(self.dialog,
            self.t("Choose a parent folder for a NEW local translator installation"),
            style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if target.ShowModal() != wx.ID_OK:
                return None
            parent = Path(target.GetPath())
        finally:
            target.Destroy()
        return parent / ("Resonance-HyMT-" + uuid4().hex[:8])

    def _dispatch_progress(self, callback):
        def show():
            try:
                if self.busy() and not self.closing():
                    callback()
            except Exception:
                self._progress_unavailable = True
        try:
            self.wx.CallAfter(show)
        except Exception:
            self._progress_unavailable = True

    def _progress(self, value):
        row = dict(value)
        def show():
            if row["phase"] == "verified":
                message = self.t("Verified translator input: {name}", name=row["filename"])
            else:
                total = "" if row["total_bytes"] is None else self.t(
                    " of {size} MiB", size=round(row["total_bytes"] / 1024**2, 1))
                message = self.t("Downloading {name}: {received} MiB{total}",
                    name=row["filename"], received=round(row["received_bytes"] / 1024**2, 1),
                    total=total)
            self.report(message)
        self._dispatch_progress(show)

    def _setup_status(self, value):
        message = ("Building the local translator from verified originals."
                   if value == "setup_started"
                   else "The setup worker finished; verifying the complete local translator.")
        self._dispatch_progress(lambda: self.report(self.t(message)))

    def install(self, event=None):
        if not self._available():
            return
        if not runtime.QUALIFIED_MANIFESTS:
            self.report(self.t("Local Hy-MT3 installation is not available in this build."))
            return
        wx = self.wx
        consent = wx.MessageDialog(self.dialog, self.t(INSTALL_NOTICE), self.t("Install local translator"),
            style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            if consent.ShowModal() != wx.ID_YES:
                return
        finally:
            consent.Destroy()
        destination = self._destination()
        if destination is None:
            return
        self._progress_unavailable = False
        def work():
            result = runtime.prepare_companion(destination, accept_downloads=True,
                accept_model_license=True, trust_reviewed_runtime=True,
                cancelled=self.cancelled, progress=self._progress, on_status=self._setup_status)
            if self._progress_unavailable:
                result = {**result, "progress_observation": "UNAVAILABLE"}
            return result
        self.begin("Preparing the local translator from verified original inputs", work, self._selected)

    def start(self, event=None):
        if not self._available():
            return
        def work():
            owner = runtime.HymtOwner.selected()
            self.owner = owner
            try:
                result = owner.start(cancelled=self.cancelled)
                profile = owner.translation_profile(self.profile_store, cancelled=self.cancelled)
                if self.cancelled():
                    raise InterruptedError("Local translation operation was cancelled.")
                return {**result, "profile_id": profile.id}
            except BaseException as original:
                try:
                    owner.stop(force=True)
                except BaseException as cleanup_error:
                    original.add_note("Local translator cleanup also failed: " + str(cleanup_error)[:256])
                finally:
                    if owner.process is None:
                        self.owner = None
                raise
        def ready(result):
            self.controls()
            self.profile_ready(result)
            self.report(self.t("Local translator is running at {origin}. English ↔ Ukrainian. "
                "Fetch languages, then preview and approve the selected text before translation.",
                origin=result["origin"]))
        self.begin("Starting the verified local translator", work, ready)

    def cleanup(self):
        owner = self.owner
        if owner is None:
            return
        try:
            owner.stop()
        finally:
            if owner.process is None:
                self.owner = None

    def stop(self, event=None):
        if self.busy() or self.closing() or not self.has_owner():
            return
        self.begin("Stopping the owned local translator", self.cleanup,
            lambda result: self.report(self.t("Local translator stopped. Other processes were left running.")))

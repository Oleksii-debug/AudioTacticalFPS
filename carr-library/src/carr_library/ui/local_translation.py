"""Native package controls and close settlement for the translation window."""
from __future__ import annotations

from pathlib import Path
import threading

from .. import local_translation_runtime as runtime
from ..local_companion_settings import selected_companion
from .studio_dialog_language import accessible_caption


class TranslationCloseGuard:
    """Retain the modal until the current operation and owned server have stopped."""
    def __init__(self, *, cancel, dispatch, busy, has_owner, cleanup, changed, report, end):
        self.cancel, self.dispatch, self.busy = cancel, dispatch, busy
        self.has_owner, self.cleanup = has_owner, cleanup
        self.changed, self.report, self.end = changed, report, end
        self.closing = self.stopping = self.closed = False
        self.thread = None

    def request(self):
        if self.closed:
            return True
        self.closing = True
        self.cancel.set()
        self.changed()
        if self.busy() or self.stopping:
            return False
        if not self.has_owner():
            self.closed = True
            self.end()
            return True
        self.stopping = True
        self.changed()

        def stop():
            error = None
            try:
                self.cleanup()
            except BaseException as caught:
                error = caught
            self.dispatch(self._stopped, error)

        self.thread = threading.Thread(target=stop, daemon=False)
        try:
            self.thread.start()
        except BaseException as error:
            self.stopping = False
            self.report(error)
            self.changed()
        return False

    def _stopped(self, error):
        if self.closed:
            return
        self.stopping = False
        if error is not None:
            self.report(error)
            self.changed()
            return
        if self.has_owner():
            self.report(RuntimeError("The local translation owner has not stopped."))
            self.changed()
            return
        self.request()

    def settled(self):
        if self.closing and not self.closed:
            self.request()


class SetupProgressObserver:
    """Observe the existing worker-bound hub without changing setup outcomes."""
    def __init__(self, callback, translate):
        from ..progress import current_progress
        self.parent = current_progress()
        self.callback, self.t = callback, translate
        self.child = None
        self.index = None
        self.errors = []

    def _error(self, error):
        if len(self.errors) < 4:
            self.errors.append(type(error).__name__ + ": " + str(error)[:256])

    def _observe(self, row):
        from ..progress import report_progress
        from ..local_translation_setup import progress_message
        message = progress_message(row, translate=self.t)
        if row["phase"] in ("download", "verified"):
            index, count = row["file_index"], row["file_count"]
            if index != self.index:
                if self.child is not None and not self.child.event.terminal:
                    raise ValueError("A translator input was not verified before the next input.")
                child = self.parent.child(
                    self.t("Local translator input {index} of {count}", index=index, count=count),
                    total=row["total_bytes"], unit="bytes")
                self.index, self.child = index, child
            # The whole operation also includes unmeasured build/verification.
            # Keep its gauge indeterminate; each child reports actual file bytes.
            report_progress(phase=self.t("Downloading local translator"),
                message=message, completed=index - 1, total=None)
            total = row["total_bytes"]
            if row["phase"] == "verified" and total is None:
                total = row["received_bytes"]
            self.child.update(completed=row["received_bytes"], total=total)
            if row["phase"] == "verified":
                self.child.complete(verified=True)
                report_progress(completed=index, total=None)
        else:
            report_progress(phase=message, message=message, total=None)

    def __call__(self, row):
        if self.parent is not None:
            try:
                self._observe(row)
            except Exception as error:
                self._error(error)
                try:
                    if self.child is not None and not self.child.event.terminal:
                        self.child.pause(self.t("Progress reporting is unavailable."))
                except Exception as observer_error:
                    self._error(observer_error)
                self.parent = None
        try:
            self.callback(row)
        except Exception as error:
            self._error(error)

    def failed(self, error):
        try:
            if self.child is not None and not self.child.event.terminal:
                if isinstance(error, InterruptedError):
                    self.child.cancel()
                else:
                    self.child.fail()
        except Exception as observer_error:
            self._error(observer_error)


class LocalTranslationControls:
    """Keep all native hashing, installation and lifecycle work on workers."""
    def __init__(self, wx, frame, dialog, layout, field, *, translate, begin,
                 busy, closing, cancelled, report, profile_ready, profile_store):
        self.wx, self.frame, self.dialog = wx, frame, dialog
        self.t, self.begin, self.busy, self.closing = translate, begin, busy, closing
        self.cancelled, self.report, self.profile_ready = cancelled, report, profile_ready
        self.profile_store = profile_store
        self.owner = None
        self.folder = field("Installed local translation package", style=wx.TE_READONLY)
        row = wx.WrapSizer(wx.HORIZONTAL)
        self.buttons = {}
        for name, label in (("install", "Install local translator..."),
                            ("import_package", "Import downloaded translation package..."),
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
            selected = selected_companion("translation")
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
        for name in ("install", "import_package", "choose", "start"):
            self.buttons[name].Enable(enabled and not owned)
        self.buttons["stop"].Enable(enabled and owned)

    def choose(self, event=None):
        if self.busy() or self.closing() or self.has_owner():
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
        self.begin("Verifying the installed local translator",
            lambda: runtime.choose_companion(root, cancelled=self.cancelled),
            lambda result: self._selected(result))

    def _selected(self, result):
        self.refresh()
        message = self.t("Selected local translation package: {path}", path=result["root"])
        if (result.get("progress_observation") == "UNAVAILABLE"
                or getattr(self, "_progress_unavailable", False)):
            message += " " + self.t("Progress reporting is unavailable.")
        self.report(message)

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
        from uuid import uuid4
        return parent / ("Resonance-Translation-" + uuid4().hex[:8])

    def _display_progress(self, row):
        try:
            if self.busy() and not self.closing():
                from ..local_translation_setup import progress_message
                self.report(progress_message(row, translate=self.t))
        except Exception:
            self._progress_unavailable = True

    def _progress(self, row):
        try:
            self.wx.CallAfter(self._display_progress, dict(row))
        except Exception:
            self._progress_unavailable = True

    def install(self, event=None):
        if self.busy() or self.closing() or self.has_owner():
            return
        wx = self.wx
        message = self.t(
            "Download about 3 GB of verified runtime components and the MADLAD model? "
            "Preparation needs at least 7 GiB of free space and creates a new separate folder. "
            "Your library text is not sent. Original component licenses are retained for local use. "
            "The model has known translation errors; review translated content.")
        consent = wx.MessageDialog(self.dialog, message, self.t("Install local translator"),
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
            observer = SetupProgressObserver(self._progress, self.t)
            try:
                result = runtime.acquire_companion(destination, approved=True,
                    cancelled=self.cancelled, progress=observer)
            except BaseException as error:
                observer.failed(error)
                raise
            if observer.errors or self._progress_unavailable:
                result = {**result, "progress_observation": "UNAVAILABLE"}
            return result
        self.begin("Preparing the local translator from verified original inputs", work,
            lambda result: self._selected(result))

    def import_package(self, event=None):
        if self.busy() or self.closing() or self.has_owner():
            return
        wx = self.wx
        source = wx.FileDialog(self.dialog, self.t("Choose madlad-parts.json beside all downloaded parts"),
            wildcard="MADLAD package (madlad-parts.json)|madlad-parts.json",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if source.ShowModal() != wx.ID_OK:
                return
            parts = Path(source.GetPath())
        finally:
            source.Destroy()
        destination = self._destination()
        if destination is None:
            return
        self.begin("Installing the local translator from verified parts",
            lambda: runtime.install_companion(parts, destination, cancelled=self.cancelled),
            lambda result: self._selected(result))

    def start(self, event=None):
        if self.busy() or self.closing() or self.has_owner():
            return

        def work():
            owner = runtime.TranslationOwner.selected()
            self.owner = owner
            try:
                result = owner.start(cancelled=self.cancelled)
                runtime._cancel(self.cancelled)
                profile = runtime.ensure_profile(self.profile_store, result)
                runtime._cancel(self.cancelled)
                return {**result, "profile_id": profile.id}
            except BaseException:
                # Also settle a ready owner if profile admission failed or the
                # window changed before returning its result to the GUI.
                owner.stop(force=True)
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

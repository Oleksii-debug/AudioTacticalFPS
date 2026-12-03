"""Modeless local-planner controls; native jobs and owner cleanup stay on workers."""
from __future__ import annotations

from pathlib import Path
import threading
from uuid import uuid4

from .. import local_planner_runtime as runtime
from ..local_companion_settings import selected_companion
from ..providers import ProfileStore
from .studio_dialog_language import dialog_translator, accessible_caption

UK = {
    "Local planner — Qwen": "Локальний планувальник — Qwen",
    "Installed local planner": "Встановлений локальний планувальник",
    "Planner status": "Стан планувальника",
    "Progress reporting is unavailable.": "Відображення перебігу недоступне.",
    "Prepare local planner...": "Підготувати локальний планувальник...",
    "Choose installed planner...": "Вибрати встановлений планувальник...",
    "Start planner": "Запустити планувальник",
    "Stop planner": "Зупинити планувальник",
    "Review an assistant task...": "Переглянути завдання помічника...",
    "Translate with this model...": "Перекласти цією моделлю...",
    "Preparing the Qwen translation connection": "Підготовка підключення перекладу Qwen",
    "Start the owned local planner before translation.": "Перед перекладом запустіть локальний планувальник із цього вікна.",
    "Cancel current setup": "Скасувати поточну підготовку",
    "Close": "Закрити",
    "No local planner selected.": "Локальний планувальник не вибрано.",
    "Preparing the local planner": "Підготовка локального планувальника",
    "Verifying the local planner": "Перевірка локального планувальника",
    "Starting the local planner": "Запуск локального планувальника",
    "Stopping the local planner": "Зупинка локального планувальника",
    "Choose the installed local planner folder": "Виберіть папку встановленого локального планувальника",
    "Choose a parent folder for the new local planner": "Виберіть батьківську папку нового локального планувальника",
    "Approve local planner preparation": "Підтвердження підготовки локального планувальника",
    "Download the original Qwen2.5-7B Q4_K_M model (about 4.7 GB), the pinned llama.cpp CPU runtime, Python and temporary setup tools directly from their publishers? At least 10.5 GB of free space is needed while preparing the local copy.\n\nThe model is Apache-2.0; its publisher is https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF . The llama.cpp source and license are at https://github.com/ggml-org/llama.cpp/tree/b6000 . Python and C++ runtime notices are retained with the local copy.\n\nOnly reviewed hashes and a qualified complete installation are accepted. No research text is sent during setup. Preparing this copy does not start the model or approve any task.\n\nAccept these original inputs and their licenses, and prepare the local copy?":
        "Завантажити оригінальну модель Qwen2.5-7B Q4_K_M (близько 4,7 ГБ), зафіксоване середовище llama.cpp для процесора, Python і тимчасові засоби підготовки безпосередньо від видавців? На час підготовки локальної копії потрібно щонайменше 10,5 ГБ вільного місця.\n\nМодель має ліцензію Apache-2.0; видавець: https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF . Код і ліцензія llama.cpp: https://github.com/ggml-org/llama.cpp/tree/b6000 . Повідомлення про ліцензії Python і середовища C++ зберігаються з локальною копією.\n\nПриймаються лише перевірені контрольні суми та повна кваліфікована інсталяція. Текст дослідження під час підготовки не надсилається. Підготовка не запускає модель і не підтверджує жодного завдання.\n\nПрийняти ці оригінальні компоненти та їхні ліцензії й підготувати локальну копію?",
    "Choose or prepare the local planner, then start it explicitly. Keep this window open while using the assistant. Every request and every proposed action still needs its existing review and approval.":
        "Виберіть або підготуйте локальний планувальник, а потім запустіть його. Залишайте це вікно відкритим під час роботи з помічником. Кожен запит і кожна запропонована дія надалі потребують окремого перегляду та підтвердження.",
    "Local planner is running. Open the assistant and choose the Local Qwen planner connection; review the proposal before approving actions.":
        "Локальний планувальник працює. Відкрийте помічника, виберіть підключення Local Qwen planner і перегляньте пропозицію перед підтвердженням дій.",
    "Local planner stopped.": "Локальний планувальник зупинено.",
    "Selected local planner: {path}": "Вибраний локальний планувальник: {path}",
    "Downloading {name}: {received} MiB{total}": "Завантаження {name}: {received} МіБ{total}",
    " of {size} MiB": " із {size} МіБ",
    "Verified original: {name}": "Оригінал перевірено: {name}",
    "Building the local copy from verified originals.": "Підготовка локальної копії з перевірених оригіналів.",
    "The setup worker finished; verifying the complete local copy.": "Підготовку завершено; перевірка повної локальної копії.",
    "Stopping; waiting for the current operation and the owned planner to finish.": "Зупинка; очікування завершення поточної операції та власного планувальника.",
    "Another operation is active. Finish or cancel it first.": "Триває інша операція. Спершу завершіть або скасуйте її.",
    "Local planner preparation awaits its actual Windows qualification.": "Підготовка локального планувальника очікує фактичної перевірки у Windows.",
    "The current operation ended without an applicable result.": "Поточну операцію завершено без результату для цього вікна.",
}


class PlannerPanelSession:
    """One panel's job settlement and owned service; no independent process runner."""
    def __init__(self, *, submit, dispatch, available, valid, changed, report, end):
        self.submit, self.dispatch, self.available, self.valid = submit, dispatch, available, valid
        self.changed, self.report, self.end = changed, report, end
        self.cancel = threading.Event()
        self.owner = None
        self.active = None
        self.closing = self.closed = self.stopping = self.stop_failure = False
        self.stop_thread = None

    @property
    def busy(self):
        return self.active is not None or self.stopping

    def has_owner(self):
        return self.owner is not None and self.owner.process is not None

    def begin(self, title, operation, complete=lambda result: None):
        if self.closed or self.closing or self.busy or not self.valid():
            return False
        if not self.available():
            self.report("Another operation is active. Finish or cancel it first.")
            return False
        token = object()
        self.active = token
        self.cancel.clear()
        self.changed()

        def settle():
            if self.closed or self.active is not token:
                return False
            self.active = None
            self.changed()
            return True

        def finish(result):
            if not settle():
                return
            if self.closing or not self.valid():
                self.request_close()
                return
            try:
                complete(result)
            except Exception as error:
                self.report(str(error))

        def failed(error):
            if not settle():
                return
            if self.closing or not self.valid():
                self.request_close()
            else:
                self.report(str(error))

        def work():
            if self.cancel.is_set() or not self.valid():
                raise InterruptedError("Local planner operation cancelled before execution.")
            return operation()

        def fallback():
            # Registered after DesktopFrame's own completion observer. Normal
            # done/failed runs first; a dropped callback or pre-entry cancellation
            # still settles this exact operation without clearing a newer job.
            if not settle():
                return
            if self.closing or not self.valid():
                self.request_close()
            else:
                self.report("The current operation ended without an applicable result.")

        try:
            future = self.submit(title, work, done=finish, failed=failed)
            if future is None:
                settle()
                return False
            future.add_done_callback(lambda finished: self.dispatch(fallback))
            return True
        except Exception as error:
            failed(error)
            return False

    def cleanup(self, *, force=False):
        owner = self.owner
        if owner is None:
            return
        try:
            owner.stop(force=force)
        finally:
            if owner.process is None:
                self.owner = None

    def request_close(self, *, retry=False):
        if retry:
            self.stop_failure = False
        if self.closed:
            return True
        self.closing = True
        self.cancel.set()
        self.changed()
        if self.busy or self.stop_failure:
            return False
        if not self.has_owner():
            self.closed = True
            self.end()
            return True
        # A concurrent assistant request may use this owned service. Retain the
        # panel until the existing frame job settles; never cancel another task.
        if not self.available():
            return False
        self.stopping = True
        self.changed()

        def stop():
            error = None
            try:
                self.cleanup()
            except BaseException as caught:
                error = caught
            self.dispatch(self._stopped, error)

        self.stop_thread = threading.Thread(target=stop, daemon=False)
        try:
            self.stop_thread.start()
        except BaseException as error:
            self.stopping = False
            self.stop_failure = True
            self.report(str(error))
            self.changed()
        return False

    def _stopped(self, error):
        if self.closed:
            return
        self.stopping = False
        if error is not None:
            self.stop_failure = True
            self.report(str(error))
            self.changed()
            return
        if self.has_owner():
            self.stop_failure = True
            self.report("The owned local planner has not stopped.")
            self.changed()
            return
        self.request_close()


def show_local_planner(frame):
    import wx
    previous = getattr(frame, "_local_planner_window", None)
    if previous is not None and not previous.IsBeingDeleted():
        previous.Show()
        previous.Raise()
        return previous
    t = dialog_translator(frame, UK)
    library = frame.library
    library_root = Path(library.root).absolute()
    store = ProfileStore(library_root / "api-connections.json")

    class Window(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=t("Local planner — Qwen"), size=(820, 620),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self.parent_close_requested = False
            self.finalized = False
            self._progress_unavailable = False
            self.layout = wx.BoxSizer(wx.VERTICAL)

            def field(label, **kwargs):
                caption = t(label)
                self.layout.Add(wx.StaticText(self, label=caption), 0, wx.ALL, 6)
                control = wx.TextCtrl(self, **kwargs)
                control.SetName(accessible_caption(caption))
                self.layout.Add(control, 0 if label == "Installed local planner" else 1,
                                wx.EXPAND | wx.ALL, 6)
                return control

            self.folder = field("Installed local planner", style=wx.TE_READONLY)
            self.status = field("Planner status", style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.buttons = {}
            for entries in (
                    (("prepare", "Prepare local planner..."), ("choose", "Choose installed planner...")),
                    (("start", "Start planner"), ("stop", "Stop planner"), ("assistant", "Review an assistant task..."),
                     ("translation", "Translate with this model...")),
                    (("cancel", "Cancel current setup"), ("close", "Close"))):
                row = wx.WrapSizer(wx.HORIZONTAL)
                for key, label in entries:
                    caption = t(label)
                    button = wx.Button(self, id=wx.ID_CLOSE if key == "close" else wx.ID_ANY, label=caption)
                    button.SetName(accessible_caption(caption))
                    button.Bind(wx.EVT_BUTTON, getattr(self, key))
                    row.Add(button, 0, wx.ALL, 4)
                    self.buttons[key] = button
                self.layout.Add(row, 0, wx.EXPAND)
            self.SetSizer(self.layout)
            self.SetEscapeId(wx.ID_CLOSE)
            self.session = PlannerPanelSession(submit=frame.run_job, dispatch=wx.CallAfter,
                available=lambda: not getattr(frame, "working", False),
                valid=lambda: not getattr(frame, "_closing", False) and frame.library is library
                              and Path(frame.library.root).absolute() == library_root,
                changed=self.controls, report=self.report, end=self.end)
            self.Bind(wx.EVT_CLOSE, self.close)
            frame.Bind(wx.EVT_CLOSE, self.parent_close)
            self.timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self.tick, self.timer)
            self.timer.Start(150)
            self.refresh()
            self.report("Choose or prepare the local planner, then start it explicitly. Keep this window open while using the assistant. Every request and every proposed action still needs its existing review and approval.")

        def report(self, value):
            if not self.finalized:
                self.status.ChangeValue(t(str(value)))

        def refresh(self):
            try:
                selected = selected_companion("planner")
                self.folder.ChangeValue(selected["root"] if selected else t("No local planner selected."))
            except Exception as error:
                self.report(error)
            self.controls()

        def controls(self):
            if self.finalized:
                return
            busy, owned = self.session.busy, self.session.has_owner()
            available = not busy and not self.session.closing and self.session.available()
            for key in ("prepare", "choose", "start"):
                self.buttons[key].Enable(available and not owned)
            self.buttons["stop"].Enable(available and owned)
            for key in ("assistant", "translation"):
                self.buttons[key].Enable(available and owned and self.session.owner.running())
            self.buttons["cancel"].Enable(self.session.active is not None and not self.session.closing)

        def stopped(self):
            return self.session.cancel.is_set() or frame.cancel_event.is_set() or not self.session.valid()

        def _observe_progress(self, callback):
            try:
                return callback()
            except Exception:
                self._progress_unavailable = True
                return None

        def _dispatch_progress(self, callback):
            token = self.session.active
            def present():
                if (token is not None and self.session.active is token
                        and not self.finalized and not self.session.closing):
                    self._observe_progress(callback)
            self._observe_progress(lambda: wx.CallAfter(present))

        def progress(self, event):
            def show():
                if event["phase"] == "verified":
                    self.report(t("Verified original: {name}", name=event["filename"]))
                else:
                    suffix = "" if event["total_bytes"] is None else t(
                        " of {size} MiB", size=round(event["total_bytes"] / 1024**2, 1))
                    self.report(t("Downloading {name}: {received} MiB{total}",
                                  name=event["filename"], received=round(event["received_bytes"] / 1024**2, 1),
                                  total=suffix))
            self._dispatch_progress(show)

        def setup_status(self, value):
            message = ("Building the local copy from verified originals." if value == "setup_started"
                       else "The setup worker finished; verifying the complete local copy.")
            self._dispatch_progress(lambda: self.report(message))

        def selected(self, result):
            self._observe_progress(self.refresh)
            message = t("Selected local planner: {path}", path=result["root"])
            if (result.get("progress_observation") == "UNAVAILABLE" or self._progress_unavailable):
                message += " " + t("Progress reporting is unavailable.")
            self._observe_progress(lambda: self.report(message))

        def choose(self, event=None):
            if self.session.busy or self.session.closing or self.session.has_owner():
                return
            chooser = wx.DirDialog(self, t("Choose the installed local planner folder"),
                                   style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return
                root = Path(chooser.GetPath())
            finally:
                chooser.Destroy()
            self._progress_unavailable = False
            self.session.begin(t("Verifying the local planner"),
                lambda: runtime.choose_companion(root, cancelled=self.stopped), self.selected)

        def prepare(self, event=None):
            if self.session.busy or self.session.closing or self.session.has_owner():
                return
            if not runtime.QUALIFIED_MANIFESTS:
                self.report("Local planner preparation awaits its actual Windows qualification.")
                return
            notice = next(key for key in UK if key.startswith("Download the original Qwen2.5"))
            if wx.MessageBox(t(notice), t("Approve local planner preparation"),
                             wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                return
            chooser = wx.DirDialog(self, t("Choose a parent folder for the new local planner"),
                                   style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return
                destination = Path(chooser.GetPath()) / ("Resonance-Planner-" + uuid4().hex[:8])
            finally:
                chooser.Destroy()
            self._progress_unavailable = False
            def work():
                result = runtime.prepare_companion(destination, accept_downloads=True,
                    accept_model_license=True, trust_reviewed_runtime=True,
                    cancelled=self.stopped, progress=self.progress, on_status=self.setup_status)
                if self._progress_unavailable:
                    result = {**result, "progress_observation": "UNAVAILABLE"}
                return result
            self.session.begin(t("Preparing the local planner"), work, self.selected)

        def start(self, event=None):
            if self.session.has_owner():
                return
            def work():
                owner = runtime.PlannerOwner.selected()
                self.session.owner = owner
                try:
                    result = owner.start(cancelled=self.stopped)
                    runtime._cancel(self.stopped)
                    profile = runtime.ensure_profile(store, result)
                    runtime._cancel(self.stopped)
                    return {**result, "profile_id": profile.id}
                except BaseException:
                    self.session.cleanup(force=True)
                    raise
            def ready(result):
                self.controls()
                self.report("Local planner is running. Open the assistant and choose the Local Qwen planner connection; review the proposal before approving actions.")
            self.session.begin(t("Starting the local planner"), work, ready)

        def stop(self, event=None):
            if not self.session.has_owner():
                return
            self.session.begin(t("Stopping the local planner"), self.session.cleanup,
                               lambda result: self.report("Local planner stopped."))

        def assistant(self, event=None):
            if self.session.busy or self.session.closing or not self.session.has_owner() or not self.session.available():
                return
            from .assistant_dialog import show_assistant
            show_assistant(frame)

        def translation(self, event=None):
            if (self.session.busy or self.session.closing or not self.session.has_owner()
                    or not self.session.available() or not self.session.owner.running()):
                return
            owner = self.session.owner
            def work():
                if self.session.owner is not owner:
                    raise runtime.LocalPlannerUnavailable("Start the owned local planner before translation.")
                profile = owner.translation_profile(store, cancelled=self.stopped)
                runtime._cancel(self.stopped)
                return {"status": "VERIFIED", "outcome": "PROFILE_READY", "profile_id": profile.id}
            def opened(result):
                runtime._cancel(self.stopped)
                if self.session.owner is not owner or not owner.running():
                    raise runtime.LocalPlannerUnavailable("Start the owned local planner before translation.")
                from .translation_dialog import show_translation
                show_translation(frame, initial_profile_id=result["profile_id"], dialog_parent=self)
            self.session.begin(t("Preparing the Qwen translation connection"), work, opened)

        def cancel(self, event=None):
            self.session.cancel.set()

        def close(self, event=None):
            if not self.session.closed:
                self.report("Stopping; waiting for the current operation and the owned planner to finish.")
            finished = self.session.request_close(retry=True)
            if not finished and event is not None and callable(getattr(event, "CanVeto", None)) and event.CanVeto():
                event.Veto()

        def parent_close(self, event):
            if self.finalized:
                event.Skip()
                return
            self.parent_close_requested = True
            if event.CanVeto():
                event.Veto()
                self.close()
            else:
                # OS shutdown can refuse a veto. Start the same owned cleanup;
                # no foreign process or successful stop receipt is invented.
                self.session.cancel.set()
                self.session.request_close()
                event.Skip()

        def tick(self, event):
            if self.finalized:
                return
            if not self.session.valid() and not self.session.closing:
                self.close()
            elif self.session.closing:
                self.session.request_close()
            else:
                self.controls()

        def end(self):
            if self.finalized:
                return
            self.finalized = True
            self.timer.Stop()
            frame.Unbind(wx.EVT_CLOSE, handler=self.parent_close)
            if getattr(frame, "_local_planner_window", None) is self:
                frame._local_planner_window = None
            self.Destroy()
            if self.parent_close_requested and not getattr(frame, "_closing", False):
                wx.CallAfter(frame.Close)

    window = Window()
    frame._local_planner_window = window
    window.Show()
    return window

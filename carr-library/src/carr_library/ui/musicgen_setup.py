"""Native MusicGen archive picker and supervised local model installation."""
import os
from pathlib import Path
import time
from uuid import uuid4

from ..audio.musicgen_setup import install, plan
from .studio_dialog_language import accessible_caption, dialog_translator
from .transcription_dialog import TranscriptionSession

UK = {
    "Install MusicGen": "Встановлення MusicGen",
    "Local MusicGen runtime and model setup": "Встановлення локального середовища та моделі MusicGen",
    "Choose the reviewed MusicGen runtime ZIP. Setup unpacks its ready Windows runtime, "
    "downloads the fixed MusicGen-small and T5 model files after your approval, and adds a local music profile. "
    "No compiler or command line is needed.":
        "Виберіть перевірений ZIP середовища MusicGen. Після вашого підтвердження програма розпакує готове "
        "середовище Windows, завантажить точні файли MusicGen-small і T5 та додасть локальний музичний профіль. "
        "Компілятор і командний рядок не потрібні.",
    "Local profile &name": "Назва локального профілю (&N)",
    "MusicGen setup status": "Стан встановлення MusicGen",
    "Choose ZIP and &install...": "Вибрати ZIP і встановити… (&I)",
    "&Cancel operation": "Скасувати операцію (&C)",
    "C&lose": "Закрити (&L)",
    "Choose the reviewed MusicGen runtime ZIP": "Виберіть перевірений ZIP середовища MusicGen",
    "Runtime ZIP (*.zip)|*.zip": "ZIP середовища (*.zip)|*.zip",
    "Choose the parent folder for a new MusicGen installation": "Виберіть батьківську теку нового середовища MusicGen",
    "Approve local MusicGen setup": "Підтвердьте локальне встановлення MusicGen",
    "Unpack the reviewed runtime and download {size} MiB of model files from Hugging Face into:\n{path}\n\n"
    "Profile: {name}\nThe MusicGen model uses CC-BY-NC-4.0 for this personal noncommercial profile. "
    "Original component notices and source materials remain with the runtime. "
    "Library documents, prompts and audio are not sent. The model runs locally only when you choose music generation.\n\n"
    "Approve this local installation, fixed model downloads and personal noncommercial use?":
        "Розпакувати перевірене середовище та завантажити {size} МіБ файлів моделі з Hugging Face до:\n{path}\n\n"
        "Профіль: {name}\nЦей особистий некомерційний профіль моделі MusicGen використовує CC-BY-NC-4.0. "
        "Оригінальні повідомлення компонентів і вихідні матеріали залишаться поруч із середовищем. "
        "Документи бібліотеки, запити й аудіо не надсилаються. Модель працює локально лише після вибору генерації музики.\n\n"
        "Погоджуєтеся на локальне встановлення, ці завантаження та особисте некомерційне використання?",
    "Installing and verifying MusicGen": "Встановлення та перевірка MusicGen",
    "Verifying runtime ZIP": "Перевірка ZIP середовища",
    "Extracting runtime files": "Розпакування файлів середовища",
    "Downloading model files": "Завантаження файлів моделі",
    "{phase}: {count} / {total} MiB": "{phase}: {count} / {total} МіБ",
    "{phase}: {count} / {total} files": "{phase}: {count} / {total} файлів",
    "MusicGen is installed and registered as {name}.\nOpen Audio Studio, choose Generate local audio, Music and MusicGen.\n"
    "The saved profile is available under Local engine profiles.\nManifest: {path}":
        "MusicGen встановлено й зареєстровано як {name}.\nВідкрийте аудіостудію, виберіть створення локального аудіо, "
        "музику та MusicGen.\nЗбережений профіль доступний у профілях локальних рушіїв.\nМаніфест: {path}",
    "No files are changed until you approve the selected ZIP and model downloads.":
        "Файли не змінюються до підтвердження вибраного ZIP і завантаження моделі.",
    "MusicGen setup was cancelled.": "Встановлення MusicGen скасовано.",
    "This version has no qualified MusicGen runtime release. Install the complete release before setup.": "У цій версії немає перевіреного пакета середовища MusicGen. Спочатку встановіть повний випуск програми.",
    "The reviewed MusicGen setup requires Windows x64.": "Це середовище MusicGen потребує Windows x64.",
    "Duplicate runtime manifest field.": "Маніфест середовища містить повторюване поле.",
    "Invalid runtime archive member.": "Архів середовища містить неприпустимий запис.",
    "Noncanonical runtime archive member.": "Шлях у записі архіву середовища має неприпустимий формат.",
    "Runtime archive manifest exceeds its byte allowance.": "Маніфест архіву середовища перевищує дозволений розмір.",
    "Runtime archive manifest differs from the reviewed release.": "Маніфест архіву середовища відрізняється від перевіреного випуску.",
    "Runtime archive provenance differs from the reviewed release.": "Відомості про походження архіву середовища відрізняються від перевіреного випуску.",
    "Runtime archive inventory count differs.": "Кількість файлів у переліку архіву середовища не збігається.",
    "Aliased runtime archive files.": "Архів середовища містить файли з неоднозначними назвами.",
    "Invalid runtime archive inventory identity.": "Перелік файлів архіву середовища містить неприпустимі відомості про їхню цілісність.",
    "Runtime archive inventory is incomplete or exceeds its directory allowance.": "Перелік файлів архіву середовища неповний або перевищує дозволену кількість записів.",
    "Runtime executable or retained source materials are missing.": "В архіві бракує виконуваного файла середовища або вихідних матеріалів компонентів.",
    "Choose the exact reviewed MusicGen runtime ZIP.": "Виберіть саме перевірений ZIP-пакет середовища MusicGen.",
    "The runtime ZIP grew during review.": "Розмір ZIP-пакета середовища збільшився під час перевірки.",
    "The runtime ZIP differs from the exact reviewed SHA-256.": "Контрольна сума SHA-256 ZIP-пакета середовища відрізняється від перевіреної.",
    "Runtime ZIP entry count differs from its reviewed release.": "Кількість записів ZIP-пакета відрізняється від перевіреного випуску.",
    "Runtime ZIP contains a nonregular or encrypted entry.": "ZIP-пакет середовища містить зашифрований запис або запис, що не є звичайним файлом.",
    "Runtime ZIP contains aliased entries.": "ZIP-пакет середовища містить записи з неоднозначними назвами.",
    "Runtime ZIP contains missing or unlisted files.": "У ZIP-пакеті середовища бракує потрібних файлів або є зайві файли.",
    "Runtime ZIP file length differs from its inventory.": "Розмір файла в ZIP-пакеті відрізняється від зазначеного в переліку.",
    "Runtime ZIP file exceeds its allowance.": "Файл у ZIP-пакеті перевищує дозволений розмір.",
    "Runtime ZIP file failed its exact byte check.": "Файл у ZIP-пакеті не пройшов перевірку цілісності.",
    "The fixed model download redirected outside reviewed HTTPS hosts.": "Завантаження моделі перенаправлено за межі перевірених HTTPS-серверів.",
    "The model server did not return one complete unencoded file.": "Сервер моделі не надіслав очікуваний повний файл.",
    "The MusicGen model download exceeded its time budget.": "Завантаження моделі MusicGen перевищило відведений час.",
    "The model download exceeded its exact byte allowance.": "Завантажений файл моделі перевищує очікуваний розмір.",
    "MusicGen setup stopped to preserve free disk space.": "Встановлення MusicGen зупинено, щоб зберегти вільне місце на диску.",
    "A MusicGen model file differs from its pinned size or SHA-256.": "Файл моделі MusicGen не відповідає перевіреному розміру або контрольній сумі SHA-256.",
    "Approve the local runtime, model downloads and personal noncommercial profile first.": "Спочатку підтвердьте встановлення локального середовища, завантаження моделей і особисте некомерційне використання.",
    "The reviewed MusicGen setup plan changed.": "План встановлення MusicGen змінився. Перегляньте його знову.",
    "The selected library database is not an independent regular file.": "База даних вибраної бібліотеки не є незалежним звичайним файлом.",
    "Finish restoring the library before adding local engines.": "Завершіть відновлення бібліотеки, перш ніж додавати локальні рушії.",
    "Choose a distinct local profile name.": "Виберіть назву локального профілю, яка ще не використовується.",
    "Choose a new model folder outside the library and application.": "Виберіть нову теку моделі поза каталогами бібліотеки й програми.",
    "Choose a new MusicGen folder; existing files are never overwritten.": "Виберіть нову теку MusicGen. Наявні файли не перезаписуються.",
    "The selected library changed during MusicGen setup.": "Вибрана бібліотека змінилася під час встановлення MusicGen. Відкрийте налаштування знову.",
    "The local registration changed after setup.": "Локальна реєстрація змінилася після встановлення. Перевірте збережений профіль.",
    "Finish or stop the current operation before starting another.": "Завершіть або зупиніть поточну операцію перед наступною.",
    "Stopping; waiting for the current worker and file checks to finish.": "Зупинка: очікуємо завершення поточної роботи та перевірки файлів.",
    "The local operation did not start.": "Локальна операція не почалася.",
    "Stopped. Prepared inputs and completed files remain available for review.": "Зупинено. Підготовлені дані й завершені файли збережено.",
}


class MusicGenSetupDialog:
    def __init__(self, frame, *, parent=None):
        import wx
        self.wx, self.frame = wx, frame
        self.t = dialog_translator(frame, UK)
        self.profile, self._last_progress = None, 0.0
        self.dialog = wx.Dialog(parent or frame, title=self.t("Install MusicGen"), size=(780, 580),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        try:
            self.dialog.SetName(self.t("Local MusicGen runtime and model setup"))
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._closed)
            self.buttons["install"].Bind(wx.EVT_BUTTON, self.install)
            self.buttons["cancel"].Bind(wx.EVT_BUTTON, self.cancel)
            self.buttons["close"].Bind(wx.EVT_BUTTON, self.close)
            self.dialog.Bind(wx.EVT_CLOSE, self.close)
            self.report("No files are changed until you approve the selected ZIP and model downloads.")
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, window, tr = self.wx, self.dialog, self.t
        layout = wx.BoxSizer(wx.VERTICAL)
        description = wx.StaticText(window, label=tr(
            "Choose the reviewed MusicGen runtime ZIP. Setup unpacks its ready Windows runtime, "
            "downloads the fixed MusicGen-small and T5 model files after your approval, and adds a local music profile. "
            "No compiler or command line is needed."))
        description.Wrap(730)
        layout.Add(description, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(window, label=tr("Local profile &name")), 0, wx.ALL, 5)
        self.name = wx.TextCtrl(window, value="MusicGen-small")
        self.name.SetName(accessible_caption(tr("Local profile &name")))
        self.name.SetMaxLength(128)
        layout.Add(self.name, 0, wx.EXPAND | wx.ALL, 5)
        layout.Add(wx.StaticText(window, label=tr("MusicGen setup status")), 0, wx.ALL, 5)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetName(tr("MusicGen setup status"))
        layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 5)
        row, self.buttons = wx.WrapSizer(wx.HORIZONTAL), {}
        for key, label in (("install", "Choose ZIP and &install..."), ("cancel", "&Cancel operation"), ("close", "C&lose")):
            button = wx.Button(window, id=wx.ID_CLOSE if key == "close" else wx.ID_ANY, label=tr(label))
            button.SetName(accessible_caption(tr(label)))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 5)
        layout.Add(row, 0, wx.EXPAND)
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)

    def _idle(self):
        return self.session.current() and not self.session.busy and not self.session.close_requested

    def controls(self):
        if self.session.closed:
            return
        self.name.Enable(self._idle())
        self.buttons["install"].Enable(self._idle())
        self.buttons["cancel"].Enable(self.session.busy and not self.session.cancel.is_set())

    def report(self, message):
        if self.session.current():
            self.status.ChangeValue(self.t(str(message)))
            self.status.SetInsertionPoint(0)

    def install(self, event=None):
        if not self._idle():
            return
        wx, tr = self.wx, self.t
        generation, name = self.session.generation, self.name.GetValue()
        def current():
            return self._idle() and self.session.generation == generation and self.name.GetValue() == name
        try:
            selected = plan()
            picker = wx.FileDialog(self.dialog, tr("Choose the reviewed MusicGen runtime ZIP"),
                wildcard=tr("Runtime ZIP (*.zip)|*.zip"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
                defaultFile="MusicGenRuntime-Windows-x64.zip")
            try:
                if picker.ShowModal() != wx.ID_OK or not current():
                    return
                archive = Path(picker.GetPath())
            finally:
                picker.Destroy()
            chooser = wx.DirDialog(self.dialog, tr("Choose the parent folder for a new MusicGen installation"),
                                   defaultPath=os.environ.get("LOCALAPPDATA", str(Path.home())))
            try:
                if chooser.ShowModal() != wx.ID_OK or not current():
                    return
                destination = Path(chooser.GetPath()) / ("MusicGen-" + uuid4().hex[:8])
            finally:
                chooser.Destroy()
            decision = wx.MessageBox(tr(
                "Unpack the reviewed runtime and download {size} MiB of model files from Hugging Face into:\n{path}\n\n"
                "Profile: {name}\nThe MusicGen model uses CC-BY-NC-4.0 for this personal noncommercial profile. "
                "Original component notices and source materials remain with the runtime. "
                "Library documents, prompts and audio are not sent. The model runs locally only when you choose music generation.\n\n"
                "Approve this local installation, fixed model downloads and personal noncommercial use?",
                size=round(selected["download_bytes"] / 1024 ** 2), path=destination, name=name),
                tr("Approve local MusicGen setup"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.dialog)
            if decision != wx.YES or not current() or selected != plan():
                return
            self._last_progress = 0.0
            self.session.submit(tr("Installing and verifying MusicGen"),
                lambda: install(self.session.root, destination, archive, selected, approved=True,
                    profile_name=name, cancelled=self.session.stopped, progress=self._progress),
                self._installed, kind="musicgen-setup")
        except Exception as error:
            self.report(str(error))

    def _progress(self, phase, count, total):
        now = time.monotonic()
        if now - self._last_progress < .25 and count != total:
            return
        self._last_progress = now
        generation = self.session.generation
        phase_key = ("Verifying runtime ZIP" if phase == "Runtime ZIP" else
                     "Extracting runtime files" if phase == "Runtime files" else "Downloading model files")
        if phase == "Runtime files":
            message = self.t("{phase}: {count} / {total} files", phase=self.t(phase_key), count=count, total=total)
        else:
            message = self.t("{phase}: {count} / {total} MiB", phase=self.t(phase_key),
                             count=count // 1024 ** 2, total=total // 1024 ** 2)
        self.wx.CallAfter(self._show_progress, generation, message)

    def _show_progress(self, generation, message):
        if (self.session.current() and self.session.busy and self.session.generation == generation
                and not self.session.cancel.is_set() and not self.session.close_requested):
            self.report(message)

    def _installed(self, profile):
        self.profile = profile
        self.report(self.t("MusicGen is installed and registered as {name}.\nOpen Audio Studio, choose Generate local audio, Music and MusicGen.\n"
                           "The saved profile is available under Local engine profiles.\nManifest: {path}",
                           name=profile.name, path=profile.manifest_path))

    def cancel(self, event=None):
        self.session.stop()
        self.controls()

    def close(self, event=None):
        if not self.session.request_close() and event is not None and callable(getattr(event, "CanVeto", None)) and event.CanVeto():
            event.Veto()

    def _closed(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self):
        try:
            self.dialog.ShowModal()
            return self.profile
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_musicgen_setup(frame, *, parent=None):
    return MusicGenSetupDialog(frame, parent=parent).show()

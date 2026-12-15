"""Read-only canonical languages, capability evidence and separate local voices."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..language_qualification import build_capability_matrix, load_catalog, parse_run_evidence
from .studio_dialog_language import dialog_translator
from .language_matrix_labels import MATRIX_UK


CAPABILITY_LABELS = {
    "ui_translation": "Interface translation", "menu_translation": "Menu translation",
    "help_translation": "Help translation", "unicode_text": "Unicode text",
    "rtl_layout": "Right-to-left layout", "vertical_layout": "Vertical layout",
    "ocr": "Optical character recognition", "tts": "Speech synthesis",
    "voice_cloning": "Voice cloning", "asr": "Speech transcription",
    "phonemization": "Phonemization", "stress": "Word stress", "tone": "Tone",
    "punctuation": "Punctuation", "segmentation": "Text segmentation",
    "indexing": "Indexing",
    "lexical_retrieval": "Lexical retrieval", "semantic_retrieval": "Semantic retrieval",
    "translation": "Translation", "accessible_reading": "Accessible reading",
    "keyboard_input": "Keyboard input", "number_rules": "Number rules",
    "date_rules": "Date rules", "model_availability": "Model availability",
    "voice_availability": "Voice availability",
}
IDENTITY_LABELS = {
    "language": "Language", "named-standard": "Named language standard",
    "language-with-variants": "Language with variants",
    "language-with-national-variants": "Language with national variants",
    "group-standard-unresolved": "Language group; exact standard needs review",
}
RESULT_LABELS = {"passed": "Reported pass", "failed": "Reported failure"}

STATUS_LABELS = {
    "untested": "Untested", "unsupported": "No confirmed local support",
    "candidate": "Declared candidate", "partial": "Partial candidate",
    "executed": "Execution recorded", "verified": "Verified",
}


@dataclass(frozen=True)
class InstalledVoiceInventory:
    voices: tuple
    notices: tuple[str, ...]
    enumerated_at: str


def _voice_registry(library):
    # Use the Studio's actual configured adapter boundary and verified runtime.
    # Construction and filtering never call this explicit refresh helper.
    from .audio_studio import StudioController
    return StudioController(private_root=library.root)._registry()


def collect_installed_voices(library, *, cancelled=lambda: False):
    """Explicit local registry enumeration only; no synthesis or tag matching."""
    if cancelled():
        raise InterruptedError("Installed voice inventory cancelled.")
    registry = _voice_registry(library)
    if cancelled():
        raise InterruptedError("Installed voice inventory cancelled after the bounded adapter probe.")
    voices = tuple(registry.voices(refresh=True, cancelled=cancelled))
    if cancelled():
        raise InterruptedError("Installed voice inventory cancelled.")
    raw_notices = tuple(registry.notices)
    if len(raw_notices) > 1000:
        raise ValueError("The local voice inventory exceeds its metadata limits.")
    notices = []
    for notice in raw_notices:
        if isinstance(notice, str):
            notices.append(notice)
        elif (isinstance(notice, dict) and isinstance(notice.get("engine"), str)
                and isinstance(notice.get("reason"), str)):
            notices.append(notice["engine"] + ": " + notice["reason"])
        else:
            raise ValueError("The configured voice adapter returned invalid notice metadata.")
    notices = tuple(notices)
    if len(voices) > 10_000 or len(notices) > 1000 or any(not isinstance(item, str) or len(item) > 4000 for item in notices):
        raise ValueError("The local voice inventory exceeds its metadata limits.")
    if cancelled():
        raise InterruptedError("Installed voice inventory cancelled.")
    return InstalledVoiceInventory(voices, notices, datetime.now(timezone.utc).isoformat(timespec="seconds"))


class LanguageMatrixController:
    """Constructing or filtering the canonical view never discovers voices."""

    def __init__(self):
        self.catalog = load_catalog()
        self.matrix = build_capability_matrix(catalog=self.catalog)
        self.inventory = None
        self.evidence = ()
        self.selected_id = self.catalog.entries[0].id

    def filter(self, query="", *, region=None, capability=None, status=None):
        return self.matrix.search(query, region=region, capability=capability, status=status)

    def select(self, language_id):
        self.catalog.get(language_id)
        self.selected_id = language_id

    def selection_index(self, rows):
        return next((index for index, row in enumerate(rows) if row.language.id == self.selected_id), 0 if rows else -1)

    def set_inventory(self, inventory):
        if not isinstance(inventory, InstalledVoiceInventory):
            raise ValueError("Use an explicitly enumerated installed voice inventory.")
        # No bindings are guessed from names, ISO-like tags, countries or the
        # separate upstream inventory. All enumerated voices remain unmatched.
        matrix = build_capability_matrix(catalog=self.catalog, voices=inventory.voices, bindings=(),
                                         evidence=self.evidence)
        self.inventory = inventory
        self.matrix = matrix

    def set_evidence(self, evidence):
        evidence = tuple(evidence)
        voices = () if self.inventory is None else self.inventory.voices
        matrix = build_capability_matrix(catalog=self.catalog, voices=voices, evidence=evidence)
        self.evidence, self.matrix = evidence, matrix

    def summary(self, tr=None):
        tr = tr or dialog_translator(None, MATRIX_UK)
        values = self.matrix.summary()
        local = tr("Not enumerated; use Refresh installed voices") if self.inventory is None else str(len(self.inventory.voices))
        return tr("Canonical selected entries: {selected}. Qualified language entries: {qualified}.\nImported execution observations: {observations}.\nSeparate upstream inventory: {resources} resource entries; Windows/NVDA acoustic tests reported there: {acoustic}.\nVoices enumerated on this installation: {local}. Local voices are not automatically assigned to the selected languages.",
            selected=values['selected_entries'], qualified=values['qualified_entries'],
            observations=values['execution_observations'], resources=values['upstream_reported_resources'],
            acoustic=values['upstream_reported_acoustic_tests'], local=local)

    def details(self, qualification, tr=None):
        tr = tr or dialog_translator(None, MATRIX_UK)
        entry = self.catalog.get(qualification.language.id)
        regions = {row.id: row.label_uk for row in self.catalog.regions}
        lines = [f"{entry.order}. {entry.label_uk}", tr("Selection identity: ") + tr(IDENTITY_LABELS[entry.scope]),
                 tr("Canonical locale: not supplied by the source"), tr("Canonical voice ID: not supplied by the source"), "",
                 tr("Regions and countries")]
        for association in entry.associations:
            lines.append(regions[association.region_id] + ": " + ", ".join(association.countries))
        if entry.identity_notes:
            lines.extend(("", tr("Identity review notes"), *(tr(note) for note in entry.identity_notes)))
        lines.extend(("", tr("Capability evidence: {count} categories", count=len(qualification.capabilities))))
        for capability in qualification.capabilities:
            lines.extend(("", tr(CAPABILITY_LABELS.get(capability.name, capability.name.replace("_", " "))) + ": "
                          + tr(STATUS_LABELS[capability.status]), tr(capability.detail)))
            if capability.observations and capability.declaration_status is not None:
                lines.extend((tr("Declaration: ") + tr(STATUS_LABELS[capability.declaration_status]),
                              tr(capability.declaration_detail)))
            for report in capability.observations:
                lines.extend((f"{report.locale} · {report.engine} · {tr(RESULT_LABELS[report.result])}. {report.detail}",
                              tr("Runtime ") + report.runtime_identity, tr("Source ") + report.source_commit,
                              tr("Evidence SHA-256 ") + report.proof_sha256))
        lines.extend(("", tr("Canonical source"), self.catalog.source.url))
        for association in entry.associations:
            lines.extend((tr("Source line {number}", number=association.source_line), association.source_text))
        return "\n".join(lines)

    def inventory_text(self, tr=None):
        tr = tr or dialog_translator(None, MATRIX_UK)
        if self.inventory is None:
            return tr("Installed voices have not been enumerated. Choose Refresh installed voices to inspect only the configured local adapters. This view does not synthesize text or download a runtime or model.")
        lines = [tr("Local inventory retrieved: {date}", date=self.inventory.enumerated_at),
                 tr("Enumerated voices: {count}.", count=len(self.inventory.voices)),
                 tr("Adapter declarations only. Pronunciation, language coverage and NVDA listening are not qualified by enumeration."),
                 tr("No automatic language bindings were made.")]
        for number, voice in enumerate(self.inventory.voices, 1):
            lines.extend(("", f"{number}. {voice.name}", tr("Engine: {engine}", engine=voice.engine),
                          tr("Adapter-declared languages: {languages}", languages=", ".join(voice.languages) or tr("Not declared")),
                          tr("Declared controls: ") + (", ".join(voice.controls) or tr("None")),
                          tr("License notice: ") + voice.license))
        if self.inventory.notices:
            lines.extend(("", tr("Adapter notices"), *self.inventory.notices))
        if not self.inventory.voices:
            lines.extend(("", tr("No voices were returned by the configured local adapters.")))
        return "\n".join(lines)


def request_voice_inventory(frame, controller, *, completed, failed):
    """Schedule only an explicitly requested inventory using the frame worker."""
    if getattr(frame, "_closing", False):
        raise ValueError("The application is closing.")
    if getattr(frame, "working", False) or getattr(frame, "busy", False):
        raise ValueError("Wait for the current operation or cancel it first.")
    library = frame.library

    def done(inventory):
        if getattr(frame, "_closing", False) or frame.library is not library:
            raise ValueError("The library folder changed while local voices were enumerated. Refresh again.")
        if frame.cancel_event.is_set():
            raise InterruptedError("Installed voice inventory cancelled.")
        controller.set_inventory(inventory)
        completed(inventory)

    return frame.run_job("Enumerating configured local voices", lambda: collect_installed_voices(
        library, cancelled=frame.cancel_event.is_set), done, failed)


def _settle_language_dialog(dialog, tr, *, primary=None, shutdown=False):
    """Settle native ownership and retain the original failure before cleanup diagnostics."""
    errors = [] if primary is None else [primary]
    if dialog is not None:
        if shutdown:
            try:
                dialog.shutdown()
            except Exception as error:
                errors.append(error)
        try:
            if dialog.Destroy() is False:
                raise RuntimeError("The native dialog could not close.")
        except Exception as error:
            errors.append(error)
    if not errors:
        return None
    return tr(str(errors[0])) + "".join(
        tr(" Dialog cleanup also failed: ") + tr(str(error)) for error in errors[1:])


def _native_dialog_type():
    import wx

    def native_name(label):
        # Windows derives the provider name from the preceding native label,
        # including a visible Ukrainian mnemonic suffix such as "(S)".
        return label.replace("&", "")

    def labelled(parent, layout, label, factory, proportion=0, **options):
        layout.Add(wx.StaticText(parent, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 7)
        control = factory(parent, **options)
        control.SetName(native_name(label))
        layout.Add(control, proportion, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 7)
        return control

    class LanguageMatrixDialog(wx.Dialog):
        def __init__(self, parent, controller):
            tr = dialog_translator(parent, MATRIX_UK)
            super().__init__(parent, title=tr("Languages and capability evidence"), size=(960, 760),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self.tr = tr
            self.controller = controller
            self.rows = ()
            self._alive = True
            self.pending = False
            layout = wx.BoxSizer(wx.VERTICAL)
            # These fields grow after selection, evidence import or refresh.
            # Standard Windows EDIT exposes only a bounded accessibility value;
            # select RichEdit at construction so later full reports stay readable.
            evidence_style = wx.TE_READONLY | wx.TE_MULTILINE
            if wx.Platform == '__WXMSW__':
                evidence_style |= wx.TE_RICH2
            self.summary = labelled(self, layout, tr("Selection, upstream report and local evidence"), wx.TextCtrl,
                value=controller.summary(tr), style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 85))
            self.tabs = wx.Notebook(self)
            catalog_page = wx.Panel(self.tabs)
            self.tabs.AddPage(catalog_page, tr("Selected languages and capabilities"))
            catalog_layout = wx.BoxSizer(wx.VERTICAL)
            self.search = labelled(catalog_page, catalog_layout, tr("&Search selected languages or countries"),
                                   wx.TextCtrl, style=wx.TE_PROCESS_ENTER)
            filters = wx.BoxSizer(wx.HORIZONTAL)
            filters.Add(wx.StaticText(catalog_page, label=tr("&Region filter")), 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 5)
            self.regions = wx.Choice(catalog_page, choices=[tr("All regions")] + [row.label_uk for row in controller.catalog.regions])
            self.regions.SetName(native_name(tr("&Region filter")))
            self.regions.SetSelection(0)
            filters.Add(self.regions, 1, wx.ALL, 5)
            filters.Add(wx.StaticText(catalog_page, label=tr("&Capability filter")), 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 5)
            self.capability_ids = tuple(row.name for row in controller.matrix.entries[0].capabilities)
            self.capabilities = wx.Choice(catalog_page, choices=[tr("All capabilities")] + [tr(CAPABILITY_LABELS[key]) for key in self.capability_ids])
            self.capabilities.SetName(native_name(tr("&Capability filter")))
            self.capabilities.SetSelection(0)
            filters.Add(self.capabilities, 1, wx.ALL, 5)
            filters.Add(wx.StaticText(catalog_page, label=tr("Evidence s&tatus filter")), 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 5)
            self.status_ids = tuple(STATUS_LABELS)
            self.status_filter = wx.Choice(catalog_page, choices=[tr("All statuses")] + [tr(label) for label in STATUS_LABELS.values()])
            self.status_filter.SetName(native_name(tr("Evidence s&tatus filter")))
            self.status_filter.SetSelection(0)
            filters.Add(self.status_filter, 1, wx.ALL, 5)
            catalog_layout.Add(filters, 0, wx.EXPAND)
            columns = wx.BoxSizer(wx.HORIZONTAL)
            left, right = wx.BoxSizer(wx.VERTICAL), wx.BoxSizer(wx.VERTICAL)
            self.languages = labelled(catalog_page, left, tr("Languages in canonical order"), wx.ListBox, 1)
            self.details = labelled(catalog_page, right, tr("Selected language and all capability evidence"),
                                    wx.TextCtrl, 1, style=evidence_style)
            columns.Add(left, 1, wx.EXPAND)
            columns.Add(right, 2, wx.EXPAND)
            catalog_layout.Add(columns, 1, wx.EXPAND)
            catalog_page.SetSizer(catalog_layout)
            inventory_page = wx.Panel(self.tabs)
            self.tabs.AddPage(inventory_page, tr("Installed voice inventory"))
            inventory_layout = wx.BoxSizer(wx.VERTICAL)
            self.inventory = labelled(inventory_page, inventory_layout, tr("Separately enumerated local voices and adapter notices"),
                wx.TextCtrl, 1, value=controller.inventory_text(tr), style=evidence_style)
            inventory_page.SetSizer(inventory_layout)
            layout.Add(self.tabs, 1, wx.EXPAND | wx.ALL, 6)
            self.status = labelled(self, layout, tr("View status"), wx.TextCtrl, style=wx.TE_READONLY)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            self.refresh_button = wx.Button(self, label=tr("Re&fresh installed voices"))
            self.refresh_button.SetName(tr("Explicitly refresh configured installed voices"))
            self.refresh_button.Bind(wx.EVT_BUTTON, self.refresh)
            buttons.Add(self.refresh_button, 0, wx.ALL, 6)
            self.evidence_button = wx.Button(self, label=tr("Open local &execution evidence..."))
            self.evidence_button.Bind(wx.EVT_BUTTON, self.open_evidence)
            buttons.Add(self.evidence_button, 0, wx.ALL, 6)
            self.cancel_button = wx.Button(self, label=tr("Cancel local &operation"))
            self.cancel_button.Disable()
            self.cancel_button.Bind(wx.EVT_BUTTON, self.cancel)
            buttons.Add(self.cancel_button, 0, wx.ALL, 6)
            close = wx.Button(self, wx.ID_CANCEL, tr("C&lose"))
            close.Bind(wx.EVT_BUTTON, self.close)
            buttons.Add(close, 0, wx.ALL, 6)
            layout.Add(buttons, 0, wx.ALIGN_RIGHT)
            self.SetSizer(layout)
            self.SetMinSize((740, 540))
            self.SetEscapeId(wx.ID_CANCEL)
            self.Bind(wx.EVT_CLOSE, self.close)
            self.search.Bind(wx.EVT_TEXT, self.filter)
            self.search.Bind(wx.EVT_TEXT_ENTER, self.filter)
            for control in (self.regions, self.capabilities, self.status_filter):
                control.Bind(wx.EVT_CHOICE, self.filter)
            self.languages.Bind(wx.EVT_LISTBOX, self.select)
            self.filter()
            self.search.SetFocus()

        def filter(self, event=None):
            try:
                r, c, s = self.regions.GetSelection(), self.capabilities.GetSelection(), self.status_filter.GetSelection()
                self.rows = self.controller.filter(self.search.GetValue(),
                    region=self.controller.catalog.regions[r - 1].id if r > 0 else None,
                    capability=self.capability_ids[c - 1] if c > 0 else None,
                    status=self.status_ids[s - 1] if s > 0 else None)
                self.languages.Set([f"{row.language.order}. {row.language.label_uk}" for row in self.rows])
                index = self.controller.selection_index(self.rows)
                if index >= 0:
                    self.languages.SetSelection(index)
                    self.details.ChangeValue(self.controller.details(self.rows[index], self.tr))
                    self.details.SetInsertionPoint(0)
                else:
                    self.details.ChangeValue(self.tr("No selected entries match these filters. No language or voice substitution is made."))
                if not self.pending:
                    self.status.ChangeValue(self.tr("{shown} of {total} selected entries shown. Canonical order retained. Ctrl+Tab changes sections.", shown=len(self.rows), total=len(self.controller.catalog.entries)))
                # Deliberately do not call SetFocus here: typing, region
                # selection and repeated filter updates keep their input focus.
            except Exception as error:
                self.status.ChangeValue(self.tr("Could not apply language filters. ") + self.tr(str(error)))

        def select(self, event=None):
            index = self.languages.GetSelection()
            if 0 <= index < len(self.rows):
                self.controller.select(self.rows[index].language.id)
                self.details.ChangeValue(self.controller.details(self.rows[index], self.tr))
                self.details.SetInsertionPoint(0)

        def refresh(self, event=None):
            if self.pending or not self._alive:
                return
            self.pending = True
            self.refresh_button.Disable()
            self.evidence_button.Disable()
            self.cancel_button.Enable()
            self.status.ChangeValue(self.tr("Enumerating configured local adapters. The canonical language selection is unchanged."))

            def completed(inventory):
                if not self._alive:
                    return
                self.pending = False
                self.refresh_button.Enable()
                self.evidence_button.Enable()
                self.cancel_button.Disable()
                self.summary.ChangeValue(self.controller.summary(self.tr))
                self.inventory.ChangeValue(self.controller.inventory_text(self.tr))
                self.inventory.SetInsertionPoint(0)
                self.filter()
                self.status.ChangeValue(self.tr("Local inventory updated: {count} voices. Use Ctrl+Tab for details. No exact bindings or acoustic tests were added.", count=len(inventory.voices)))

            def failed(error):
                if self._alive:
                    self.pending = False
                    self.refresh_button.Enable()
                    self.evidence_button.Enable()
                    self.cancel_button.Disable()
                    self.status.ChangeValue(self.tr("Voice inventory was not updated. ") + self.tr(str(error)))

            try:
                started = request_voice_inventory(self.GetParent(), self.controller,
                                                  completed=completed, failed=failed)
                # Refusal without a callback is a terminal result, but do not
                # overwrite a synchronous success or its original failure.
                if (started is None or started is False) and self.pending:
                    failed(ValueError("The voice inventory refresh could not start."))
            except Exception as error:
                failed(error)

        def open_evidence(self, event=None):
            if self.pending or not self._alive:
                return
            from ..audio.jobs import read_json
            from ..audio.model_manifest import local_path
            frame = self.GetParent()
            if getattr(frame, "_closing", False) or getattr(frame, "working", False) or getattr(frame, "busy", False):
                self.status.ChangeValue(self.tr("Finish or cancel the current operation before loading evidence."))
                return
            library = frame.library
            picker = None
            path = None
            primary = None
            try:
                picker = wx.FileDialog(self, self.tr("Choose a local language execution report"),
                    wildcard=self.tr("JSON execution report (*.json)|*.json"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                if picker.ShowModal() == wx.ID_OK:
                    path = Path(picker.GetPath())
            except Exception as error:
                primary = error
            diagnostic = _settle_language_dialog(picker, self.tr, primary=primary)
            if diagnostic is not None:
                if self._alive and not self.pending:
                    self.status.ChangeValue(self.tr("Local evidence was not updated. ") + diagnostic)
                return
            if path is None:
                return
            # A native file picker pumps events. Its result belongs to the
            # original live dialog and library, not a later operation or view.
            if not self._alive or self.pending:
                return
            if frame.library is not library:
                self.status.ChangeValue(self.tr("Local evidence was not updated. ") + self.tr("The library changed."))
                return
            if getattr(frame, "_closing", False) or getattr(frame, "working", False) or getattr(frame, "busy", False):
                self.status.ChangeValue(self.tr("Finish or cancel the current operation before loading evidence."))
                return
            self.pending = True
            self.evidence_button.Disable()
            self.refresh_button.Disable()
            self.cancel_button.Enable()
            self.status.ChangeValue(self.tr("Reading local language execution evidence"))

            def ready(observations=None, error=None):
                if not self._alive:
                    return
                self.pending = False
                self.evidence_button.Enable()
                self.refresh_button.Enable()
                self.cancel_button.Disable()
                if error is not None or frame.library is not library:
                    detail = self.tr(str(error)) if error is not None else self.tr("The library changed.")
                    self.status.ChangeValue(self.tr("Local evidence was not updated. ") + detail)
                    return
                if frame.cancel_event.is_set():
                    self.status.ChangeValue(self.tr("Local evidence was not updated. ")
                                            + self.tr("The evidence load was cancelled."))
                    return
                try:
                    self.controller.set_evidence(observations)
                    self.summary.ChangeValue(self.controller.summary(self.tr))
                    self.filter()
                    self.status.ChangeValue(self.tr("Loaded {count} recorded executions.", count=len(observations)))
                    self.status.SetFocus()
                except ValueError as exc:
                    self.status.ChangeValue(self.tr("Local evidence was not updated. ") + self.tr(str(exc)))

            def work():
                if frame.cancel_event.is_set():
                    raise InterruptedError("The evidence load was cancelled.")
                observations = parse_run_evidence(read_json(local_path(path), limit=4 * 1024**2),
                                                  self.controller.catalog)
                if frame.cancel_event.is_set():
                    raise InterruptedError("The evidence load was cancelled.")
                return observations

            try:
                started = frame.run_job("Reading local language execution evidence", work,
                                        ready, lambda error: ready(error=error))
                # The desktop returns a Future only when it admits the job.
                # A refusal need not invoke either completion callback.
                if (started is None or started is False) and self.pending:
                    ready(error=ValueError("The evidence load could not start."))
            except Exception as exc:
                ready(error=exc)

        def cancel(self, event=None):
            if self.pending:
                self.GetParent().cancel_event.set()
                self.status.ChangeValue(self.tr("Cancellation requested for the current local operation."))

        def close(self, event=None):
            self.shutdown()
            if self.IsModal():
                self.EndModal(wx.ID_CANCEL)

        def shutdown(self):
            self._alive = False
            if self.pending:
                self.GetParent().cancel_event.set()

    return LanguageMatrixDialog


def show_language_matrix(frame):
    dialog = None
    primary = None
    try:
        if getattr(frame, "_closing", False):
            raise ValueError("The application is closing.")
        controller = LanguageMatrixController()
        dialog = _native_dialog_type()(frame, controller)
        dialog.ShowModal()
    except Exception as error:
        primary = error
    tr = dialog_translator(frame, MATRIX_UK)
    diagnostic = _settle_language_dialog(dialog, tr, primary=primary, shutdown=True)
    if diagnostic is not None:
        prefix = ("Language evidence view could not open. " if primary is not None else
                  "Language evidence view did not close cleanly. ")
        frame.report(tr(prefix) + diagnostic)


def install_language_actions(frame):
    """Add the read-only evidence command to the existing native Audio menu."""
    if getattr(frame, "_carr_language_actions_installed", False):
        return
    import wx
    bar = frame.GetMenuBar()
    if bar is None:
        raise ValueError("Install the native menu bar before language actions.")
    menu = None
    for title in ("Audio", "Voice", "Help", "Languages"):
        for index in range(bar.GetMenuCount()):
            if bar.GetMenuLabel(index).replace("&", "") == title:
                menu = bar.GetMenu(index)
                if title == "Languages" and bar.GetMenuLabel(index) == "Languages":
                    bar.SetMenuLabel(index, "Lan&guages")
                break
        if menu is not None:
            break
    if menu is None:
        menu = wx.Menu()
        bar.Append(menu, "Lan&guages")
    elif menu.GetMenuItems():
        menu.AppendSeparator()
    item = menu.Append(wx.ID_ANY, "Languages and capability evidence...")
    frame.Bind(wx.EVT_MENU, lambda event: show_language_matrix(frame), item)
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    register_menu_command(frame,
        CommandSpec("audio.language_evidence", "Languages and capability evidence", "main"), item)
    frame._carr_language_actions_installed = True

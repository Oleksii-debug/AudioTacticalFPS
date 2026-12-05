"""Register a personal OpenVoice embedding using the existing engine settings."""
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from ..audio.kx47_named_voice import NamedOpenVoiceEngine, prepare_named_voice
from ..audio.kx47_omnivoice import OmniVoiceEngine
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..progress import report_progress
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs, localize_dialog_buttons
from .studio_dialog_language import dialog_language, dialog_translator

_UK = {
    "Choose or register a local carrier voice before preparing an OpenVoice voice.": "Перш ніж готувати голос OpenVoice, виберіть або зареєструйте локальний базовий голос.",
    "Select one installed carrier for each language you want to use.": "Для кожної потрібної мови виберіть один установлений базовий голос.",
    "Voice carriers by language": "Базові голоси за мовами",
    "Select exactly one carrier voice for each language you want to register.": "Виберіть рівно один базовий голос для кожної мови, яку хочете зареєструвати.",
    "Choose a folder separate from the library to hold the new profile": "Виберіть папку окремо від бібліотеки для нового профілю",
    "Name the local OpenVoice voice": "Назва локального голосу OpenVoice",
    "Voice name in the voice list": "Назва голосу у списку",
    "Local OpenVoice voice": "Локальний голос OpenVoice",
    "New folder for this voice revision": "Нова папка для цієї версії голосу",
    "Keep the private voice profile in a folder separate from the library.": "Зберігайте приватний голосовий профіль у папці окремо від бібліотеки.",
    "Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.": "Підтвердьте, що маєте дозвіл використати ці записи для клонування голосу мовця й локального синтезу.",
    "Confirm that you may use this voice embedding for local synthesis.": "Підтвердьте, що маєте дозвіл використати цей голосовий вектор для локального синтезу.",
    "Local voice permission": "Дозвіл на локальний голос",
    "&Yes": "Так (&Y)",
    "&No": "Ні (&N)",
    "OpenVoice voice registered. Reload the local voice list to choose {name} for {languages}. Manifest saved at {path}": "Голос OpenVoice зареєстровано. Оновіть список локальних голосів, щоб вибрати {name} для мов {languages}. Маніфест збережено: {path}",
    "Registering the local OpenVoice profile": "Реєстрація локального голосового профілю OpenVoice",
    "Finding installed carrier voices": "Пошук установлених базових голосів"
}


def show_named_voice(studio, toolkit, embedding=None, *, recordings=None):
    wx, window, dialogs = studio.wx, studio.dialog, NativeDialogs()
    ui_parent = SimpleNamespace(ui_language=dialog_language(getattr(studio, 'parent', window)))
    tr = dialog_translator(ui_parent, _UK)

    def scan():
        registry = studio.controller._registry()
        voices = tuple(row for row in registry.voices(cancelled=studio.cancelled.is_set)
                       if row.available and row.languages
                       and not isinstance(registry.engines[row.engine], (NamedOpenVoiceEngine, OmniVoiceEngine)))
        return registry, voices

    def choose(result):
        if studio.close_pending:
            return
        registry, available = result
        if not available:
            raise ValueError(tr('Choose or register a local carrier voice before preparing an OpenVoice voice.'))
        pairs = [(language, row) for row in available for language in row.languages]
        choices = wx.MultiChoiceDialog(window, tr('Select one installed carrier for each language you want to use.'),
            tr('Voice carriers by language'), choices=[f'{language} — {row.name}' for language, row in pairs])
        try:
            localize_dialog_buttons(choices, ui_parent, wx)
            if choices.ShowModal() != wx.ID_OK:
                return
            selected = [pairs[index] for index in choices.GetSelections()]
        finally:
            choices.Destroy()
        carriers = {language.casefold().replace('_', '-'): row.id for language, row in selected}
        if not carriers or len(carriers) != len(selected):
            raise ValueError(tr('Select exactly one carrier voice for each language you want to register.'))
        picker = wx.DirDialog(window, tr('Choose a folder separate from the library to hold the new profile'),
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            localize_dialog_buttons(picker, ui_parent, wx)
            if picker.ShowModal() != wx.ID_OK:
                return
            parent = Path(picker.GetPath())
        finally:
            picker.Destroy()
        fields = dialogs.fields(window, tr('Name the local OpenVoice voice'), (
            ('name', tr('Voice name in the voice list'), tr('Local OpenVoice voice'), False),
            ('folder', tr('New folder for this voice revision'), 'openvoice-profile', False),
        ), interface_language=ui_parent.ui_language)
        if fields is None:
            return
        destination = parent / filename_component(fields['folder'])
        store = EngineProfileStore(studio.controller.private_root)
        if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
            raise ValueError(tr('Keep the private voice profile in a folder separate from the library.'))
        permission = (tr('Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.')
                      if recordings is not None else
                      tr('Confirm that you may use this voice embedding for local synthesis.'))
        check = wx.MessageDialog(window, permission,
                                 tr('Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            set_labels = getattr(check, 'SetYesNoLabels', None)
            if callable(set_labels):
                set_labels(tr('&Yes'), tr('&No'))
            if check.ShowModal() != wx.ID_YES:
                return
        finally:
            check.Destroy()

        def work():
            stopped = studio.cancelled.is_set
            broker = studio.controller._resource_broker(cancelled=stopped)
            budget = (ResourceRequest(cpu_slots=1, memory_bytes=broker.limits.memory_bytes,
                                      disk_path=destination.parent, disk_bytes=384 * 1024**2)
                      if recordings is not None else ResourceRequest(cpu_slots=1))
            with broker.reserve(budget, operation_id='register-kx47:' + uuid4().hex,
                                cancelled=stopped) as lease:
                manifest, manifest_sha = prepare_named_voice(embedding, toolkit, destination, name=fields['name'],
                    carriers=carriers, registry=registry, authorized=True, recordings=recordings,
                    cancelled=lease.cancelled, progress=lambda phase: report_progress(phase=phase),
                    return_manifest_sha=True)
                return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

        def finished(profile):
            studio._message(tr('OpenVoice voice registered. Reload the local voice list to choose {name} for {languages}. Manifest saved at {path}',
                               name=profile.name, languages=', '.join(sorted(carriers)),
                               path=profile.manifest_path), focus=True)

        studio._run(tr('Registering the local OpenVoice profile'), work, finished)

    studio._run(tr('Finding installed carrier voices'), scan, choose)

"""Native explicit import flow for canonical Studio project recovery.

All document parsing, asset hashing/copying and managed publication use the
existing Studio executor. Native choices authorize exact current input files.
"""
from pathlib import Path

from ..audio.legacy_project import inspect_project, review_project, import_reviewed
from .studio_dialog_language import dialog_translator


_LABELS = {
    "Choose a canonical Studio project or retained project JSON": "Виберіть канонічний проєкт студії або збережений JSON проєкту",
    "Project JSON (*.json)|*.json|All files|*": "JSON проєкту (*.json)|*.json|Усі файли|*",
    "Choose current PCM sound for {scene} / {cue}": "Виберіть поточний звук PCM для {scene} / {cue}",
    "PCM WAV/RF64 (*.wav)|*.wav|All files|*": "PCM WAV/RF64 (*.wav)|*.wav|Усі файли|*",
    "Keep the saved voice identifier; configure it before rendering": "Зберегти ідентифікатор голосу; налаштувати його перед рендерингом",
    "The saved voice for {role} is not currently available.\nKeep its exact identifier or explicitly choose a local replacement.": "Збережений голос для ролі {role} зараз недоступний.\nЗбережіть його точний ідентифікатор або явно виберіть локальну заміну.",
    "Imported role voice": "Голос імпортованої ролі",
    "Choose a valid local voice mapping.": "Виберіть коректну відповідність локального голосу.",
    "Reviewing the selected canonical project and sound inputs": "Перевірка вибраного канонічного проєкту та звукових матеріалів",
    "Review imported production script": "Перегляд імпортованого виробничого сценарію",
    "Create a new library audio project from this reviewed script?\n\nThe original JSON and source text will be retained exactly. Selected sound files will be copied independently. The original project and render jobs remain unchanged. Rendering will use the current local pipeline after you review its voices and production settings.\n\nDefault for previously unspecified voices: {voice}\nDefault for previously unspecified languages: {language}\nSelected sound inputs: {count}": "Створити новий аудіопроєкт бібліотеки з перевіреного сценарію?\n\nПочатковий JSON і текст джерела буде збережено без змін. Вибрані звукові файли буде скопійовано незалежно. Початковий проєкт і завдання рендерингу залишаться незмінними. Для рендерингу використовуватиметься поточний локальний конвеєр після перевірки голосів і виробничих налаштувань.\n\nТиповий голос для раніше не визначених голосів: {voice}\nТипова мова для раніше не визначених мов: {language}\nВибрані звукові матеріали: {count}",
    "Import canonical Studio project": "Імпорт канонічного проєкту студії",
    "Canonical project imported as a new library audio project. Its original JSON and script are retained. Review the production settings before rendering.": "Канонічний проєкт імпортовано як новий аудіопроєкт бібліотеки. Початковий JSON і сценарій збережено. Перевірте виробничі налаштування перед рендерингом.",
    "Importing the reviewed canonical project": "Імпорт перевіреного канонічного проєкту",
    "Inspecting the selected canonical Studio document": "Перевірка вибраного канонічного документа студії",
}


def import_canonical_project(dialog, event=None):
    if dialog.busy or dialog.closed or dialog.close_pending:
        return
    # Only a new explicit import may clear the preceding operation's Stop.
    dialog.cancelled.clear()
    if (not dialog._unsaved() or dialog.cancelled.is_set() or dialog.busy
            or dialog.closed or dialog.close_pending):
        return
    if not dialog._stop_for_project_change() or dialog.cancelled.is_set():
        return
    original = dialog.controller
    original_id, original_root = original.project_id, original.private_root

    def current():
        return (not dialog.closed and not dialog.close_pending
                and dialog.controller is original
                and original.project_id == original_id
                and original.private_root == original_root)

    def admitted():
        return current() and not dialog.busy and not dialog.cancelled.is_set()

    if not admitted():
        return
    wx = dialog.wx
    tr = dialog_translator(getattr(dialog, 'parent', None), _LABELS)
    picker = wx.FileDialog(dialog.dialog, tr('Choose a canonical Studio project or retained project JSON'),
        wildcard=tr('Project JSON (*.json)|*.json|All files|*'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if not admitted() or picker.ShowModal() != wx.ID_OK or not admitted():
            return
        selected = Path(picker.GetPath()).absolute()
    finally:
        picker.Destroy()
    if not admitted():
        return

    def inspected(result):
        if not admitted():
            return
        path, digest, source = result
        # A retained path is only a label. Every sound file is selected anew;
        # the chooser never starts in an archived or disconnected directory.
        input_sources, roots = {}, set()
        for scene in source['scenes']:
            for cue in scene['cues']:
                if not admitted():
                    return
                picker = wx.FileDialog(dialog.dialog,
                    tr('Choose current PCM sound for {scene} / {cue}', scene=scene['title'], cue=cue['id']),
                    wildcard=tr('PCM WAV/RF64 (*.wav)|*.wav|All files|*'),
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                try:
                    if not admitted() or picker.ShowModal() != wx.ID_OK or not admitted():
                        return
                    file = Path(picker.GetPath()).absolute()
                finally:
                    picker.Destroy()
                if not admitted():
                    return
                input_sources[scene['id'] + ':' + cue['id']] = file
                roots.add(file.parent)
        if not admitted():
            return
        selection = dialog.voice.GetSelection()
        if not admitted():
            return
        available = tuple(row for row in dialog.voice_rows if row.get('available', True))
        voice = (dialog.voice_rows[selection]['id'] if 0 <= selection < len(dialog.voice_rows)
                 else original.voice)
        language = dialog.language.GetValue()
        if not admitted():
            return
        voices, known = {}, {row['id'] for row in available}
        for role in source['roles']:
            if not admitted():
                return
            if not role['voice_id'] or role['voice_id'] in known or not available:
                continue
            choices = [tr('Keep the saved voice identifier; configure it before rendering')]
            choices.extend(row['name'] + ' — ' + row['id'] for row in available)
            chooser = wx.SingleChoiceDialog(dialog.dialog,
                tr('The saved voice for {role} is not currently available.\n'
                   'Keep its exact identifier or explicitly choose a local replacement.', role=role['name']),
                tr('Imported role voice'), choices)
            try:
                if not admitted() or chooser.ShowModal() != wx.ID_OK or not admitted():
                    return
                chosen = chooser.GetSelection()
                if not admitted():
                    return
                if not 0 <= chosen < len(choices):
                    raise ValueError(tr('Choose a valid local voice mapping.'))
                if chosen:
                    voices[role['id']] = available[chosen - 1]['id']
            finally:
                chooser.Destroy()
        if not admitted():
            return
        dialog._run(tr('Reviewing the selected canonical project and sound inputs'),
            lambda: review_project(path, private_root=original_root, default_voice=voice,
                default_language=language, input_roots=tuple(sorted(roots)),
                asset_sources=input_sources, voice_overrides=voices,
                expected_sha256=digest, cancelled=dialog.cancelled.is_set), reviewed)

    def reviewed(proposal):
        if not admitted():
            return
        dialog._show_text(tr('Review imported production script'), proposal.script)
        if not admitted():
            return
        question = wx.MessageDialog(dialog.dialog,
            tr('Create a new library audio project from this reviewed script?\n\n'
               'The original JSON and source text will be retained exactly. Selected sound '
               'files will be copied independently. The original project and render jobs '
               'remain unchanged. Rendering will use the current local pipeline after '
               'you review its voices and production settings.\n\n'
               'Default for previously unspecified voices: {voice}\n'
               'Default for previously unspecified languages: {language}\n'
               'Selected sound inputs: {count}', voice=proposal.default_voice,
               language=proposal.default_language, count=len(proposal.assets)),
            tr('Import canonical Studio project'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            accepted = admitted() and question.ShowModal() == wx.ID_YES
        finally:
            question.Destroy()
        if not accepted or not admitted():
            return

        def publish():
            from .audio_studio import StudioController
            path = import_reviewed(proposal, cancelled=dialog.cancelled.is_set)
            replacement = StudioController(private_root=original_root, registry=original.registry,
                parser=original.parser, renderer=original.renderer, ffmpeg=original.ffmpeg,
                loading_budget=original.loading_budget)
            replacement._owns_registry = original._owns_registry
            return replacement.open(path)

        def opened(replacement):
            if not current():
                return
            dialog.controller = replacement
            dialog._refresh_text()
            dialog.plan_text.ChangeValue('')
            dialog._message(tr('Canonical project imported as a new library audio project. '
                               'Its original JSON and script are retained. Review the production '
                               'settings before rendering.'), focus=True)
            dialog.script.SetFocus()

        dialog._run(tr('Importing the reviewed canonical project'), publish, opened)

    dialog._run(tr('Inspecting the selected canonical Studio document'),
                lambda: inspect_project(selected, cancelled=dialog.cancelled.is_set), inspected)


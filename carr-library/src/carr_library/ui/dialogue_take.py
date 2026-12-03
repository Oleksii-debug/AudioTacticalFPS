"""Select or audition one retained recording at the script cursor."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..audio.clips import retain_pcm_asset, script_fingerprint
from ..audio.ffmpeg import wav_info
from ..audio.jobs import checked_directory, read_json, regular_file
from ..audio.models import DELIVERY_BOUNDS, DELIVERY_PROFILES, Delivery
from ..audio.production import (parse_script, replace_line_delivery, replace_line_language,
                                replace_line_take, replace_role_voice)
from .live_reading import selected_source_offsets
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


_DIALOGUE_UK = {
    "Choose Structured production script before editing a dialogue line.": "Перед редагуванням репліки виберіть структурований виробничий сценарій.",
    "Select only one spoken line or place the cursor inside it.": "Виберіть лише одну репліку або розташуйте курсор усередині неї.",
    "Place the cursor in one spoken line.": "Розташуйте курсор в одній репліці.",
    "Place the cursor in the spoken text of one dialogue line.": "Розташуйте курсор у тексті однієї репліки.",
    "No local voice with a declared language is available. Review Local engine profiles.": "Немає доступного локального голосу із заявленою мовою. Перевірте профілі локальних рушіїв.",
    "Local voice for this role": "Локальний голос для цієї ролі",
    "{role}\nCurrent voice {voice}, language {language}.\nThis choice applies to the role’s synthesized lines. Retained WAV takes still play.": "{role}\nПоточний голос: {voice}, мова: {language}.\nЦей вибір стосується синтезованих реплік ролі. Збережені дублі WAV продовжать відтворюватися.",
    "Language for this role": "Мова для цієї ролі",
    "The script changed while choosing the voice. Choose the role again.": "Сценарій змінився під час вибору голосу. Виберіть роль знову.",
    "Voice for {role} set to {voice}, language {language}. Press Ctrl+S to save.": "Для ролі {role} встановлено голос {voice}, мова {language}. Натисніть Ctrl+S, щоб зберегти.",
    "Discovering installed local voices for this role": "Пошук установлених локальних голосів для цієї ролі",
    "{line}\nVoice {voice}. Current language {language}.\nRole language {role_language}. Other lines keep their settings.": "{line}\nГолос: {voice}. Поточна мова: {language}.\nМова ролі: {role_language}. Налаштування інших реплік залишаться незмінними.",
    "The installed voice declares no available languages. You can restore the role language.": "Установлений голос не заявляє доступних мов. Ви можете відновити мову ролі.",
    "The retained recording still plays. This choice applies when using voice synthesis.": "Збережений запис продовжить відтворюватися. Цей вибір застосовується під час синтезу мовлення.",
    "Language for this dialogue line": "Мова цієї репліки",
    "Use role language ({language})": "Використовувати мову ролі ({language})",
    "The script changed while choosing the language. Choose the line again.": "Сценарій змінився під час вибору мови. Виберіть репліку знову.",
    "Line language set to {language}. Press Ctrl+S to save.": "Для репліки встановлено мову {language}. Натисніть Ctrl+S, щоб зберегти.",
    "Discovering languages for the selected voice": "Пошук мов вибраного голосу",
    "Delivery for this line": "Подача цієї репліки",
    "Statement": "Твердження",
    "Question": "Запитання",
    "Exclamation": "Вигук",
    "Dry reply": "Стримана відповідь",
    "Ironic reply": "Іронічна відповідь",
    "Use role settings only": "Використовувати лише налаштування ролі",
    "Tempo factor (1 is original speed)": "Коефіцієнт темпу (1 — початкова швидкість)",
    "Pitch change in semitones": "Зміна висоти тону в півтонах",
    "Gain multiplier (1 is original level)": "Коефіцієнт підсилення (1 — початковий рівень)",
    "Pause after line in seconds": "Пауза після репліки в секундах",
    "Line delivery settings": "Налаштування подачі репліки",
    "The script changed while reviewing the delivery. Choose the line again.": "Сценарій змінився під час перегляду подачі. Виберіть репліку знову.",
    "Dialogue delivery updated. Save the project to keep the change.": "Подачу репліки оновлено. Збережіть проєкт, щоб зберегти зміну.",
    "Render the current script before using this dialogue line.": "Перед використанням цієї репліки виконайте рендеринг поточного сценарію.",
    "Playing the selected dialogue line in the verified mix.": "Відтворюється вибрана репліка з перевіреного міксу.",
    "Verifying the selected dialogue line for playback": "Перевірка вибраної репліки для відтворення",
    "Export this rendered dialogue line as WAV": "Експортувати цю готову репліку у WAV",
    "WAV audio (*.wav)|*.wav": "Аудіо WAV (*.wav)|*.wav",
    "Exporting the verified dialogue interval": "Експорт перевіреного інтервалу репліки",
    "Dialogue WAV exported to {path}.": "Репліку WAV експортовано до {path}.",
    "Pitch contour for this recorded line": "Контур висоти тону для цієї записаної репліки",
    "Choose a starting contour and adjust each part of the phrase.": "Виберіть початковий контур і налаштуйте кожну частину фрази.",
    "Pitch adjustment in semitones": "Коригування висоти тону в півтонах",
    "Pitch change at the {part} of the voiced phrase": "Зміна висоти тону на {part} озвученої фрази",
    "beginning": "початку",
    "middle": "середині",
    "end": "кінці",
    "Choose the existing VoiceWorkshop installation": "Виберіть наявну інсталяцію VoiceWorkshop",
    "Choose or replace a local WAV": "Вибрати або замінити локальний WAV",
    "Listen to the selected recording": "Прослухати вибраний запис",
    "Return to voice synthesis": "Повернутися до синтезу мовлення",
    "Shape the pitch contour of the selected recording": "Налаштувати контур висоти тону вибраного запису",
    "Selected dialogue take": "Вибраний дубль репліки",
    "Local WAV selected.": "Вибрано локальний WAV.",
    "Uses voice synthesis.": "Використовується синтез мовлення.",
    "Choose an authorized WAV recording of this line": "Виберіть дозволений запис цієї репліки у WAV",
    "Local WAV (*.wav)|*.wav": "Локальний WAV (*.wav)|*.wav",
    "Playing the selected recording. Use the Playback controls to stop or pause.": "Відтворюється вибраний запис. Щоб зупинити або призупинити його, скористайтеся елементами керування відтворенням.",
    "Shaped dialogue take selected. Save the project to keep the selection.": "Вибрано дубль репліки зі скоригованим контуром. Збережіть проєкт, щоб зберегти вибір.",
    "Dialogue take updated. Save the project to keep the selection.": "Дубль репліки оновлено. Збережіть проєкт, щоб зберегти вибір.",
    "Preparing the selected dialogue take": "Підготовка вибраного дубля репліки",
}


def _dialogue_error(studio, error, translate):
    # Capture the language before dispatch; a late result must not traverse a closed wx window.
    studio._error(translate(str(error)))


def _current_line(studio):
    studio._capture()
    controller = studio.controller
    if controller.input_kind != 'script':
        raise ValueError('Choose Structured production script before editing a dialogue line.')
    controller.draft.assert_source()
    script = controller.script
    start, end = selected_source_offsets(studio.script, script)
    if start != end and len(script[start:end].splitlines(keepends=True)) != 1:
        raise ValueError('Select only one spoken line or place the cursor inside it.')
    position = 0
    for lineno, line in enumerate(script.splitlines(keepends=True), 1):
        position += len(line)
        if start < position or (start == position == len(script) and line.splitlines() == [line]):
            break
    else:
        raise ValueError('Place the cursor in one spoken line.')
    options = {'voice': controller.voice, 'language': controller.language}
    sources = {}
    plan = parse_script(script, **options, _line_sources=sources)
    if lineno not in sources:
        raise ValueError('Place the cursor in the spoken text of one dialogue line.')
    return script, options, lineno, sources[lineno][0], plan


def show_role_voice(studio):
    if studio.busy or studio.closed:
        return
    controller, parent, dialogs = studio.controller, studio.dialog, NativeDialogs()
    tr = dialog_translator(parent, _DIALOGUE_UK)
    try:
        script, defaults, _, line, plan = _current_line(studio)
        role = next(role for role in plan.roles if role.name == line.role)
        identity = controller.project_id
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)
        return

    def select(rows):
        try:
            voices = [row for row in rows if row.get('available', True) and row.get('languages')]
            if not voices:
                raise ValueError('No local voice with a declared language is available. Review Local engine profiles.')
            labels = [f"{row['name']} — {', '.join(row['languages'])} — {row['id']}" for row in voices]
            selected = dialogs.choose(parent, tr('Local voice for this role'),
                tr('{role}\nCurrent voice {voice}, language {language}.\n'
                   'This choice applies to the role’s synthesized lines. Retained WAV takes still play.',
                   role=role.name, voice=role.voice, language=role.language), labels)
            if selected is None:
                return
            voice = voices[selected]
            languages = tuple(voice['languages'])
            language = languages[0]
            if len(languages) > 1:
                selected = dialogs.choose(parent, tr('Language for this role'), voice['name'], languages)
                if selected is None:
                    return
                language = languages[selected]
            selected_source_offsets(studio.script, script)
            if controller.project_id != identity or controller.script != script:
                raise ValueError('The script changed while choosing the voice. Choose the role again.')
            revised = replace_role_voice(script, role.name, voice['id'], language, **defaults)
            if controller.edit_script(revised):
                studio._refresh_text()
                studio._message(tr('Voice for {role} set to {voice}, language {language}. Press Ctrl+S to save.',
                                   role=role.name, voice=voice['name'], language=language), focus=True)
        except (OSError, RuntimeError, ValueError) as exc:
            _dialogue_error(studio, exc, tr)

    if studio.voice_rows:
        select(studio.voice_rows)
    else:
        studio._run(tr('Discovering installed local voices for this role'),
                    lambda: controller.voices(cancelled=studio.cancelled.is_set), select)


def show_line_language(studio):
    if studio.busy or studio.closed:
        return
    controller, parent, dialogs = studio.controller, studio.dialog, NativeDialogs()
    tr = dialog_translator(parent, _DIALOGUE_UK)
    try:
        script, defaults, lineno, line, plan = _current_line(studio)
        role = next(role for role in plan.roles if role.name == line.role)
        identity = controller.project_id
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)
        return

    def select(rows):
        try:
            if studio.close_pending:
                return
            voice = next((row for row in rows if row['id'] == role.voice and row.get('available', True)), None)
            languages = tuple(dict.fromkeys(voice.get('languages') or ())) if voice else ()
            message = tr('{line}\nVoice {voice}. Current language {language}.\n'
                         'Role language {role_language}. Other lines keep their settings.',
                         line=line.text[:300], voice=role.voice, language=line.language or role.language,
                         role_language=role.language)
            if not languages:
                message += '\n' + tr('The installed voice declares no available languages. You can restore the role language.')
            if line.selected_take is not None:
                message += '\n' + tr('The retained recording still plays. This choice applies when using voice synthesis.')
            selected = dialogs.choose(parent, tr('Language for this dialogue line'), message,
                                      (tr('Use role language ({language})', language=role.language), *languages))
            if selected is None:
                return
            selected_source_offsets(studio.script, script)
            if controller.project_id != identity or controller.script != script:
                raise ValueError('The script changed while choosing the language. Choose the line again.')
            language = languages[selected - 1] if selected else None
            if controller.edit_script(replace_line_language(script, lineno, language, **defaults)):
                studio._refresh_text()
                studio._message(tr('Line language set to {language}. Press Ctrl+S to save.',
                                   language=language or role.language), focus=True)
        except (OSError, RuntimeError, ValueError) as exc:
            _dialogue_error(studio, exc, tr)

    if studio.voice_rows:
        select(studio.voice_rows)
    else:
        studio._run(tr('Discovering languages for the selected voice'),
                    lambda: controller.voices(cancelled=studio.cancelled.is_set), select)


def show_line_delivery(studio):
    if studio.busy or studio.closed:
        return
    controller, parent, dialogs = studio.controller, studio.dialog, NativeDialogs()
    tr = dialog_translator(parent, _DIALOGUE_UK)
    try:
        script, options, lineno, item, _ = _current_line(studio)
        identity = controller.project_id
        profiles = tuple(DELIVERY_PROFILES)
        choice = dialogs.choose(parent, tr('Delivery for this line'), item.text[:300],
            tuple(tr(label) for label in
                  ('Statement', 'Question', 'Exclamation', 'Dry reply', 'Ironic reply', 'Use role settings only')))
        if choice is None:
            return
        delivery = None
        if choice < len(profiles):
            profile = profiles[choice]
            current = item.delivery if item.delivery and item.delivery.profile == profile else Delivery(profile)
            labels = ('Tempo factor (1 is original speed)', 'Pitch change in semitones',
                      'Gain multiplier (1 is original level)', 'Pause after line in seconds')
            fields = tuple((name, tr(label), str(value), False)
                for name, label, value in zip(DELIVERY_BOUNDS, labels, current.settings(), strict=True))
            values = dialogs.fields(parent, tr('Line delivery settings'), fields)
            if values is None:
                return
            delivery = Delivery(profile, **{name: float(values[name]) for name in DELIVERY_BOUNDS})
        selected_source_offsets(studio.script, script)
        if controller.project_id != identity or controller.script != script:
            raise ValueError('The script changed while reviewing the delivery. Choose the line again.')
        controller.edit_script(replace_line_delivery(script, lineno, delivery, **options))
        studio._refresh_text()
        studio._message(tr('Dialogue delivery updated. Save the project to keep the change.'), focus=True)
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)


def _rendered_line_run(controller, service):
    result = controller.result
    if result is None:
        journal = service.root / 'render-journal.json'
        if not journal.is_file():
            raise ValueError('Render the current script before using this dialogue line.')
        result = read_json(journal, limit=1024 * 1024)
    return result.get('run_key')


def play_rendered_line(studio):
    if studio.busy or studio.closed:
        return
    controller = studio.controller
    tr = dialog_translator(studio.dialog, _DIALOGUE_UK)
    try:
        _, _, _, item, _ = _current_line(studio)
        fingerprint = script_fingerprint(**controller.clip_snapshot())

        def work():
            controller._assert_clip_snapshot(fingerprint)
            service = controller._publication_service(bind_plan=True)
            return service.review_line_playback(_rendered_line_run(controller, service), item.id,
                                                cancelled=studio.cancelled.is_set)

        def finished(source):
            def play():
                controller._assert_clip_snapshot(fingerprint)
                path, start, end = source
                index = studio.playback_device.GetSelection()
                devices = studio.playback_device_ids
                device = devices[index] if 0 <= index < len(devices) else None
                studio.playback.play(path, start_seconds=start, end_seconds=end, device_id=device)
                studio._refresh_playback_choices()
                studio._message(tr('Playing the selected dialogue line in the verified mix.'), focus=True)
            studio._with_quiet_output(play)

        studio._run(tr('Verifying the selected dialogue line for playback'), work, finished)
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)


def export_rendered_line(studio):
    if studio.busy or studio.closed:
        return
    from .export_destination import approve_export_destination

    wx, controller = studio.wx, studio.controller
    tr = dialog_translator(studio.dialog, _DIALOGUE_UK)
    try:
        _, _, _, item, _ = _current_line(studio)
        fingerprint = script_fingerprint(**controller.clip_snapshot())
        picker = wx.FileDialog(studio.dialog, tr('Export this rendered dialogue line as WAV'),
            defaultFile=item.id + '.wav', wildcard=tr('WAV audio (*.wav)|*.wav'), style=wx.FD_SAVE)
        try:
            if picker.ShowModal() != wx.ID_OK:
                return
            path = Path(picker.GetPath())
        finally:
            picker.Destroy()
        approval = approve_export_destination(studio.dialog, path, private_root=controller.private_root)
        if approval is None:
            return

        def work():
            controller._assert_clip_snapshot(fingerprint)
            service = controller._publication_service(bind_plan=True)
            return service.export_dialogue_line(_rendered_line_run(controller, service), item.id, path,
                                                approval=approval, cancelled=studio.cancelled.is_set)

        studio._run(tr('Exporting the verified dialogue interval'),
            work, lambda report: studio._message(tr('Dialogue WAV exported to {path}.', path=report['path']), focus=True))
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)


def _line_contour_settings(studio):
    from ..audio.voiceworkshop_contour import CONTOURS
    wx, parent, dialogs = studio.wx, studio.dialog, NativeDialogs()
    tr = dialog_translator(parent, _DIALOGUE_UK)
    labels = ('Statement', 'Question', 'Exclamation', 'Dry reply', 'Ironic reply')
    selected = dialogs.choose(parent, tr('Pitch contour for this recorded line'),
                              tr('Choose a starting contour and adjust each part of the phrase.'),
                              tuple(tr(label) for label in labels))
    if selected is None:
        return None
    names = ('beginning', 'middle', 'end')
    defaults = tuple(CONTOURS.values())[selected]
    values = dialogs.fields(parent, tr('Pitch adjustment in semitones'), tuple(
        (name, tr('Pitch change at the {part} of the voiced phrase', part=tr(name)), str(value), False)
        for name, value in zip(names, defaults, strict=True)))
    if values is None:
        return None
    picker = wx.DirDialog(parent, tr('Choose the existing VoiceWorkshop installation'), style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() == wx.ID_OK:
            return Path(picker.GetPath()), tuple(float(values[name]) for name in names)
        return None
    finally:
        picker.Destroy()


def _render_contour(studio, root, selected_take, settings, plan):
    from ..audio.voiceworkshop_contour import render_dialogue_contour
    from ..operations import ResourceRequest

    installation, semitones = settings
    stopped = studio.cancelled.is_set
    broker = studio.controller._resource_broker(cancelled=stopped)
    source = checked_directory(root / 'assets') / selected_take
    expected = source.stem if re.fullmatch('[0-9a-f]{64}', source.stem) else None
    with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='voice-contour:' + uuid4().hex,
                        cancelled=stopped) as lease:
        with TemporaryDirectory(prefix='.take-contour-', dir=root) as folder:
            shaped = Path(folder) / 'shaped-take.wav'
            render_dialogue_contour(source, installation, shaped, semitones,
                                    ffmpeg=studio.controller.ffmpeg, expected_sha256=expected, cancelled=lease.cancelled)
            asset, _ = retain_pcm_asset(shaped, root, cancelled=lease.cancelled,
                                        disk_budget_bytes=plan.disk_budget_bytes)
            return asset


def show_dialogue_take(studio):
    if studio.busy or studio.closed:
        return
    wx, parent, controller = studio.wx, studio.dialog, studio.controller
    tr = dialog_translator(parent, _DIALOGUE_UK)
    try:
        script, options, lineno, item, plan = _current_line(studio)
        snapshot = controller.clip_snapshot()
        commands = ('Choose or replace a local WAV', 'Listen to the selected recording', 'Return to voice synthesis',
                    'Shape the pitch contour of the selected recording')
        action = NativeDialogs().choose(parent, tr('Selected dialogue take'),
            f'{item.role}\n{item.text[:300]}\n' + tr('Local WAV selected.' if item.selected_take else 'Uses voice synthesis.'),
            tuple(tr(command) for command in (commands if item.selected_take else commands[:1])))
        if action is None:
            return
        fingerprint = script_fingerprint(**snapshot)
        root = snapshot['project_dir']
        contour = None
        if action == 0:
            popup = wx.FileDialog(parent, tr('Choose an authorized WAV recording of this line'),
                wildcard=tr('Local WAV (*.wav)|*.wav'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                if popup.ShowModal() != wx.ID_OK:
                    return
                source = Path(popup.GetPath())
            finally:
                popup.Destroy()
        else:
            source = None
        if action == 3:
            contour = _line_contour_settings(studio)
            if contour is None:
                return

        def work():
            controller._assert_clip_snapshot(fingerprint)
            stopped = studio.cancelled.is_set
            if action == 1:
                path = checked_directory(root / 'assets') / item.selected_take
                regular_file(path)
                wav_info(path)
                return path
            asset = None
            if contour is not None:
                asset = _render_contour(studio, root, item.selected_take, contour, plan)
            elif source is not None:
                asset, _ = retain_pcm_asset(source, root, cancelled=stopped, disk_budget_bytes=plan.disk_budget_bytes)
            return replace_line_take(script, lineno, asset, **options)

        def finished(result):
            controller._assert_clip_snapshot(fingerprint)
            if action == 1:
                def play():
                    controller._assert_clip_snapshot(fingerprint)
                    studio.playback.play(result)
                    studio._refresh_playback_choices()
                    studio._message(tr('Playing the selected recording. Use the Playback controls to stop or pause.'), focus=True)
                studio._with_quiet_output(play)
                return
            controller.accept_clip_edit({'fingerprint': fingerprint, 'script': result})
            studio._refresh_text()
            studio._message(tr('Shaped dialogue take selected. Save the project to keep the selection.'
                               if contour is not None else
                               'Dialogue take updated. Save the project to keep the selection.'), focus=True)

        studio._run(tr('Preparing the selected dialogue take'), work, finished)
    except (OSError, RuntimeError, ValueError) as exc:
        _dialogue_error(studio, exc, tr)

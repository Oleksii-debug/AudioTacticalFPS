"""Native editing and listening for a private VoiceWorkshop candidate list."""

from pathlib import Path
from uuid import uuid4

from .studio_dialog_language import dialog_translator


_UK = {
    "VoiceWorkshop corpus": "Корпус VoiceWorkshop",
    "Choose a local corpus action.": "Виберіть дію з локальним корпусом.",
    "Review a candidate list": "Перевірити список зразків",
    "Continue a reviewed copy": "Продовжити перевірку збереженої копії",
    "Audit an approved corpus": "Перевірити затверджений корпус",
    "Audit training and held-out files": "Перевірити навчальні й контрольні файли",
    "Export training and held-out files": "Експортувати навчальні й контрольні файли",
    "Compare delivery of two voice recordings": "Порівняти звучання двох голосових записів",
    "Choose the VoiceWorkshop candidate or reviewed JSON": "Виберіть JSON зі зразками VoiceWorkshop або перевірену копію",
    "JSON files (*.json)|*.json": "Файли JSON (*.json)|*.json",
    "Choose the local folder containing the authorized WAV clips": "Виберіть локальну папку із записами WAV, на використання яких є дозвіл",
    "Opening the local VoiceWorkshop review": "Відкриття локальної перевірки VoiceWorkshop",
    "Choose the existing VoiceWorkshop train/dev output folder": "Виберіть наявну папку VoiceWorkshop із навчальними й контрольними файлами",
    "Exact label of the authorized speaker": "Точна мітка мовця, який дозволив використання запису",
    "Choose the existing local VoiceWorkshop installation": "Виберіть наявне локальне встановлення VoiceWorkshop",
    "Choose the parent folder for the new VoiceWorkshop export": "Виберіть батьківську папку для нового експорту VoiceWorkshop",
    "Name of the new export folder": "Назва нової папки експорту",
    "Review a single speaker": "Перевірка записів одного мовця",
    "Approved unique clips {clips}. Recording sessions {sessions}. Reviewed audio {minutes:.1f} minutes. Pending or excluded rows {unapproved}. Approvals tied to verified WAV bytes {fingerprints}.": "Затверджених унікальних фрагментів: {clips}. Сесій запису: {sessions}. Перевіреного аудіо: {minutes:.1f} хв. Рядків, що очікують перевірки або виключені: {unapproved}. Підтверджень, прив’язаних до перевірених байтів WAV: {fingerprints}.",
    " Training audio {training:.1f} minutes. Held-out audio {held_out:.1f} minutes.": " Навчального аудіо: {training:.1f} хв. Контрольного аудіо: {held_out:.1f} хв.",
    " Training audio below the initial pilot target by {minutes:.1f} minutes.": " До початкового пробного обсягу навчального аудіо бракує {minutes:.1f} хв.",
    " Held-out audio below the initial pilot target by {minutes:.1f} minutes.": " До початкового пробного обсягу контрольного аудіо бракує {minutes:.1f} хв.",
    " Training languages without held-out audio: {languages}.": " Мови навчальних записів без контрольного аудіо: {languages}.",
    " Shared sentences between splits: {count}.": " Спільних речень у навчальній і контрольній частинах: {count}.",
    " Verified export saved. {path}": " Перевірений експорт збережено. {path}",
    "Exporting the local voice corpus": "Експорт локального голосового корпусу",
    "Auditing the local voice corpus": "Перевірка локального голосового корпусу",
    "Voice corpus operation not completed: {error}": "Операцію з голосовим корпусом не завершено: {error}",
    "Choose an authorized reference recording": "Виберіть еталонний запис, на використання якого є дозвіл",
    "PCM WAV (*.wav)|*.wav": "Звукові файли PCM WAV (*.wav)|*.wav",
    "Choose the candidate voice recording": "Виберіть голосовий запис для порівняння",
    "Choose the parent folder for the comparison report": "Виберіть батьківську папку для звіту порівняння",
    "Voice recording comparison": "Порівняння голосових записів",
    "Name of the new report folder": "Назва нової папки звіту",
    "Reference timed transcript JSON path, optional": "Шлях до JSON еталонного транскрипту з часовими мітками, необов’язково",
    "Candidate timed transcript JSON path, optional": "Шлях до JSON транскрипту порівнюваного запису з часовими мітками, необов’язково",
    "Voice comparison saved. {path}": "Порівняння голосів збережено. {path}",
    "Candidate to reference tempo ratio": "Співвідношення темпу порівнюваного й еталонного записів",
    "Candidate to reference median pitch ratio": "Співвідношення медіанної висоти тону порівнюваного й еталонного записів",
    "Median reference pause in seconds": "Медіанна пауза еталонного запису в секундах",
    "Median candidate pause in seconds": "Медіанна пауза порівнюваного запису в секундах",
    "Unavailable.": "Недоступно.",
    "Transcript word error rate {rate:.1%}.": "Частка помилок у словах транскрипту: {rate:.1%}.",
    "Transcript character error rate {rate:.1%}.": "Частка помилок у символах транскрипту: {rate:.1%}.",
    "Measuring both local voice recordings": "Вимірювання обох локальних голосових записів",
    "Voice corpus review": "Перевірка голосового корпусу",
    "Candidate number, session and review state": "Номер зразка, сесія та стан перевірки",
    "Reviewed speaker label": "Перевірена мітка мовця",
    "Transcript language code, for example uk or en": "Код мови транскрипту, наприклад uk або en",
    "Verbatim words": "Дослівний текст",
    "Speaker and permission to use this recording confirmed": "Мовця та дозвіл на використання цього запису підтверджено",
    "Transcript is verbatim": "Транскрипт дослівний",
    "Clean single-speaker recording": "Чистий запис одного мовця",
    "Exclude this candidate from training": "Не використовувати цей зразок для навчання",
    "Voice corpus review status": "Стан перевірки голосового корпусу",
    "{number} of {count}; session {session}; {state}": "{number} із {count}; сесія {session}; {state}",
    "pending": "очікує перевірки",
    "approved": "затверджено",
    "excluded": "виключено",
    "This is the first candidate.": "Це перший зразок.",
    "This is the last candidate.": "Це останній зразок.",
    "There are no more pending candidates after this one.": "Після цього зразка немає інших, що очікують перевірки.",
    "Could not play the candidate. {error}": "Не вдалося відтворити зразок. {error}",
    "Playback requested for candidate {number}.": "Запитано відтворення зразка {number}.",
    "Playback was not started because the progress host is no longer active.": "Відтворення не розпочато, оскільки механізм прогресу більше не активний.",
    "Save a new reviewed VoiceWorkshop copy": "Зберегти нову перевірену копію VoiceWorkshop",
    "Reviewed copy saved. {path}": "Перевірену копію збережено. {path}",
    "Save the reviewed copy before closing?": "Зберегти перевірену копію перед закриттям?",
    "Unsaved corpus review": "Незбережена перевірка корпусу",
    "&Yes": "Так (&Y)",
    "&No": "Ні (&N)",
    "&Cancel": "Скасувати (&C)",
    "Previous candidate": "Попередній зразок",
    "Next candidate": "Наступний зразок",
    "Find next pending": "Знайти наступний неперевірений зразок",
    "Listen to candidate": "Прослухати зразок",
    "Stop playback": "Зупинити відтворення",
    "No playback has been requested.": "Відтворення ще не запитувалося.",
    "Playback stopped.": "Відтворення зупинено.",
    "Playback stop was not confirmed.": "Зупинку відтворення не підтверджено.",
    "Save reviewed copy (Ctrl+S)": "Зберегти перевірену копію (Ctrl+S)",
    "Save reviewed copy as (Ctrl+Shift+S)": "Зберегти перевірену копію як (Ctrl+Shift+S)",
    "Choose a new path for the reviewed copy.": "Виберіть новий шлях для перевіреної копії.",
    "The reviewed copy changed on disk. Save to a new file.": "Перевірена копія змінилася на диску. Збережіть її в новий файл.",
    "The reviewed copy is missing. Save to a new file.": "Перевірену копію не знайдено. Збережіть її в новий файл.",
    "A reviewed copy already exists at the selected path. Choose a new file.": "За вибраним шляхом уже існує файл. Виберіть новий файл.",
    "Keep the candidate manifest unchanged. Choose a different file.": "Залиште початковий список зразків без змін. Виберіть інший файл.",
    "Enter the verbatim words before approving the transcript.": "Введіть дослівний текст перед затвердженням транскрипту.",
    "Enter the transcript language as a code such as uk, en or sk.": "Введіть код мови транскрипту, наприклад uk, en або sk.",
    "Choose explicit review decisions.": "Виберіть явні рішення щодо перевірки.",
    "Use a speaker label of at most 256 characters.": "Використовуйте мітку мовця завдовжки не більше 256 символів.",
    "Use a bounded verbatim transcript.": "Використовуйте дослівний транскрипт допустимої довжини.",
    "A candidate WAV for approval must be at most 64 MiB.": "Файл WAV для затвердження не повинен перевищувати 64 МіБ.",
    "The approved WAV changed. Clear an approval, then review the current recording.": "Затверджений WAV змінився. Скиньте підтвердження, а потім перевірте поточний запис.",
    "Choose a separate reviewed copy.": "Виберіть окрему перевірену копію.",
    "The reviewed corpus exceeds the JSON budget.": "Перевірений корпус перевищує допустимий розмір JSON.",
    "Choose a local WAV clip from the selected corpus folder.": "Виберіть локальний фрагмент WAV із вибраної папки корпусу.",
    "The selected WAV is outside the selected directory.": "Вибраний WAV розташований поза вибраною папкою.",
    "Choose a nonempty VoiceWorkshop review with at most 24,000 rows.": "Виберіть непорожній список перевірки VoiceWorkshop із не більше ніж 24 000 рядків.",
    "A candidate clip ID appears more than once.": "Ідентифікатор зразка повторюється.",
    "At least two independent recording sessions with reviewed clips are required.": "Потрібні принаймні дві незалежні сесії запису з перевіреними фрагментами.",
    "Choose a new destination for the VoiceWorkshop output.": "Виберіть нове місце для результатів VoiceWorkshop.",
    "Choose two different voice recordings for comparison.": "Виберіть два різні голосові записи для порівняння.",
    "The verified VoiceWorkshop comparison changed before publication.": "Перевірений звіт порівняння VoiceWorkshop змінився перед збереженням. Повторіть порівняння.",
    "Voice corpus verification cancelled.": "Перевірку голосового корпусу скасовано.",
    "Voice corpus export cancelled.": "Експорт голосового корпусу скасовано.",
    "VoiceWorkshop measurement cancelled.": "Вимірювання VoiceWorkshop скасовано.",
    "Close": "Закрити",
}


def _choose_path(studio, message, *, wildcard=None):
    wx, parent = studio.wx, studio.dialog
    t = dialog_translator(parent, _UK)
    if wildcard is None:
        picker = wx.DirDialog(parent, t(message), style=wx.DD_DIR_MUST_EXIST)
    else:
        picker = wx.FileDialog(parent, t(message), wildcard=t(wildcard),
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
    finally:
        picker.Destroy()


def _report_error(studio, error, translate):
    if studio.closed:
        return
    try:
        dialog = studio.dialog
        deleting = getattr(dialog, 'IsBeingDeleted', None)
        if not dialog or (callable(deleting) and deleting()):
            return
    except (RuntimeError, ReferenceError):
        return
    studio._message(translate('Voice corpus operation not completed: {error}', error=translate(str(error))), focus=True)


def show_voice_corpus(studio):
    if studio.busy or studio.closed:
        return
    from ..audio.paths import filename_component
    from ..audio.voiceworkshop_review import (
        VoiceWorkshopReview, audit_voiceworkshop_review, export_voiceworkshop_corpus,
    )
    from ..operations import ResourceRequest
    from .research_actions import NativeDialogs

    parent, dialogs = studio.dialog, NativeDialogs()
    t = dialog_translator(parent, _UK)
    try:
        destination, installation = None, None
        mode = dialogs.choose(parent, t('VoiceWorkshop corpus'), t('Choose a local corpus action.'),
            tuple(t(label) for label in (
                'Review a candidate list', 'Continue a reviewed copy', 'Audit an approved corpus',
                'Audit training and held-out files', 'Export training and held-out files',
                'Compare delivery of two voice recordings')))
        if mode is None:
            return
        if mode == 5:
            _show_comparison(studio, dialogs)
            return
        source = _choose_path(studio, 'Choose the VoiceWorkshop candidate or reviewed JSON',
                              wildcard='JSON files (*.json)|*.json')
        if source is None:
            return
        audio = _choose_path(studio, 'Choose the local folder containing the authorized WAV clips')
        if audio is None:
            return
        if mode < 2:
            studio._run(t('Opening the local VoiceWorkshop review'),
                lambda: VoiceWorkshopReview(source, audio, continue_copy=mode == 1),
                lambda review: show_voice_corpus_review(studio, review),
                failed=lambda error: _report_error(studio, error, t))
            return
        split = (_choose_path(studio, 'Choose the existing VoiceWorkshop train/dev output folder')
                 if mode == 3 else None)
        if mode == 3 and split is None:
            return
        fields_to_request = (('speaker', t('Exact label of the authorized speaker'), '', False),)
        exporting = mode == 4
        if exporting:
            installation = _choose_path(studio, 'Choose the existing local VoiceWorkshop installation')
            if installation is None:
                return
            output_root = _choose_path(studio, 'Choose the parent folder for the new VoiceWorkshop export')
            if output_root is None:
                return
            fields_to_request += (('folder', t('Name of the new export folder'), 'reviewed-voice-corpus', False),)
        fields = dialogs.fields(parent, t('Review a single speaker'), fields_to_request)
        if fields is None:
            return
        if exporting:
            destination = output_root / filename_component(fields['folder'])

        def work():
            cancelled = studio.cancelled.is_set
            broker = studio.controller._resource_broker(cancelled=cancelled)
            with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='voice-corpus:' + uuid4().hex,
                                cancelled=cancelled) as lease:
                if exporting:
                    return export_voiceworkshop_corpus(source, audio, fields['speaker'], installation, destination,
                        ffmpeg=studio.controller.ffmpeg, cancelled=lease.cancelled)
                return audit_voiceworkshop_review(source, audio, fields['speaker'],
                                                  training_dir=split, cancelled=lease.cancelled)

        def finished(result):
            message = t(
                'Approved unique clips {clips}. Recording sessions {sessions}. '
                'Reviewed audio {minutes:.1f} minutes. Pending or excluded rows {unapproved}. '
                'Approvals tied to verified WAV bytes {fingerprints}.',
                clips=result['reviewed_unique_clips'], sessions=len(result['sessions']),
                minutes=result['total_seconds'] / 60, unapproved=result['unapproved_rows'],
                fingerprints=result['approvals_with_audio_fingerprint'])
            if 'exported_split' in result:
                split = result['exported_split']
                training, held_out, pilot = (split[key] for key in ('train', 'dev', 'pilot'))
                message += t(' Training audio {training:.1f} minutes. Held-out audio {held_out:.1f} minutes.',
                             training=training['seconds'] / 60, held_out=held_out['seconds'] / 60)
                for key, message_template in (
                    ('train_shortfall_seconds', ' Training audio below the initial pilot target by {minutes:.1f} minutes.'),
                    ('held_out_shortfall_seconds', ' Held-out audio below the initial pilot target by {minutes:.1f} minutes.'),
                ):
                    if pilot[key]:
                        message += t(message_template, minutes=pilot[key] / 60)
                missing = pilot['languages_without_held_out_audio']
                if missing:
                    message += t(' Training languages without held-out audio: {languages}.',
                                 languages=', '.join(missing))
                if pilot['shared_normalized_prompts']:
                    message += t(' Shared sentences between splits: {count}.',
                                 count=pilot['shared_normalized_prompts'])
            if destination is not None:
                message += t(' Verified export saved. {path}', path=destination)
            studio._message(message, focus=True)

        studio._run(t('Exporting the local voice corpus' if exporting else 'Auditing the local voice corpus'),
                    work, finished, failed=lambda error: _report_error(studio, error, t))
    except (OSError, RuntimeError, ValueError) as exc:
        _report_error(studio, exc, t)


def _show_comparison(studio, dialogs):
    from ..audio.paths import filename_component
    from ..audio.voiceworkshop_review import compare_voiceworkshop_delivery
    from ..operations import ResourceRequest

    t = dialog_translator(studio.dialog, _UK)

    reference = _choose_path(studio, 'Choose an authorized reference recording',
                             wildcard='PCM WAV (*.wav)|*.wav')
    if reference is None:
        return
    candidate = _choose_path(studio, 'Choose the candidate voice recording',
                             wildcard='PCM WAV (*.wav)|*.wav')
    if candidate is None:
        return
    installation = _choose_path(studio, 'Choose the existing local VoiceWorkshop installation')
    if installation is None:
        return
    output = _choose_path(studio, 'Choose the parent folder for the comparison report')
    if output is None:
        return
    fields = dialogs.fields(studio.dialog, t('Voice recording comparison'), (
        ('folder', t('Name of the new report folder'), 'voice-comparison', False),
        ('reference_text', t('Reference timed transcript JSON path, optional'), '', False),
        ('candidate_text', t('Candidate timed transcript JSON path, optional'), '', False),
    ))
    if fields is None:
        return
    destination = output / filename_component(fields['folder'])

    def work():
        stopped = studio.cancelled.is_set
        broker = studio.controller._resource_broker(cancelled=stopped)
        with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='voice-compare:' + uuid4().hex,
                            cancelled=stopped) as lease:
            return compare_voiceworkshop_delivery(reference, candidate, installation, destination,
                ffmpeg=studio.controller.ffmpeg, reference_transcript=fields['reference_text'].strip() or None,
                candidate_transcript=fields['candidate_text'].strip() or None, cancelled=lease.cancelled)

    def finished(result):
        scores = [t('Voice comparison saved. {path}', path=destination / 'comparison.json')]
        for identity, label in (('observed_speed_ratio', 'Candidate to reference tempo ratio'),
                                ('median_pitch_ratio', 'Candidate to reference median pitch ratio'),
                                ('reference_pause_median_s', 'Median reference pause in seconds'),
                                ('candidate_pause_median_s', 'Median candidate pause in seconds')):
            value = result[identity]
            scores.append(f'{t(label)}. {value:.3f}.' if value is not None else f'{t(label)}. ' + t('Unavailable.'))
        text = result['transcript_comparison']
        if text is not None:
            scores.extend((
                t('Transcript word error rate {rate:.1%}.', rate=text['word_edits'] / text['reference_words']),
                t('Transcript character error rate {rate:.1%}.', rate=text['character_edits'] / text['reference_characters']),
            ))
        studio._message(' '.join(scores), focus=True)

    studio._run(t('Measuring both local voice recordings'), work, finished,
                failed=lambda error: _report_error(studio, error, t))


def show_voice_corpus_review(studio, review):
    import wx
    from ..audio.player import WavePlayer

    parent = studio.dialog
    t = dialog_translator(parent, _UK)

    dialog = wx.Dialog(parent, title=t('Voice corpus review'), size=(790, 650),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    observer = studio.operation_progress
    player = request = unregister = None
    index, alive = 0, True
    command_active, closing = False, False
    active_playback = None
    baseline = None

    def field(label, *, proportion=0, **kwargs):
        label = t(label)
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.TOP, 6)
        control = wx.TextCtrl(dialog, **kwargs)
        control.SetName(label)
        layout.Add(control, proportion, wx.EXPAND | wx.ALL, 5)
        return control

    position = field('Candidate number, session and review state', style=wx.TE_READONLY | wx.TE_MULTILINE)
    speaker = field('Reviewed speaker label')
    speaker.SetMaxLength(256)
    language = field('Transcript language code, for example uk or en')
    language.SetMaxLength(48)
    transcript = field('Verbatim words', proportion=1, style=wx.TE_MULTILINE)
    transcript.SetMaxLength(100000)
    flags = {}
    for key, label in (
        ('speaker_verified', 'Speaker and permission to use this recording confirmed'),
        ('text_verified', 'Transcript is verbatim'),
        ('clean_verified', 'Clean single-speaker recording'),
        ('excluded', 'Exclude this candidate from training'),
    ):
        label = t(label)
        flags[key] = wx.CheckBox(dialog, label=label)
        flags[key].SetName(label)
        layout.Add(flags[key], 0, wx.ALL, 5)
    status = field('Voice corpus review status', style=wx.TE_READONLY | wx.TE_MULTILINE)

    def form():
        return {'speaker': speaker.GetValue(), 'transcript': transcript.GetValue(), 'language_id': language.GetValue(),
                **{key: control.GetValue() for key, control in flags.items()}}

    def report(message, *, focus=True):
        status.ChangeValue(str(message))
        if focus:
            status.SetFocus()

    def stop():
        nonlocal request, active_playback
        active_playback = None
        pending, request = request, None
        try:
            if pending is not None:
                pending.close()
        finally:
            if player is not None:
                player.stop()

    def stop_from_user():
        stop()
        if player is None:
            report(t('No playback has been requested.'))
            return
        snapshot = player.status()
        if snapshot.state in ('stopped', 'completed'):
            report(t('Playback stopped.'))
        else:
            message = t('Playback stop was not confirmed.')
            if snapshot.error:
                message += ' ' + t(str(snapshot.error))
            report(message)

    def update_position(row):
        state = str(row.get('review_status', 'pending'))
        state_caption = t(state) if state in ('pending', 'approved', 'excluded') else state
        position.ChangeValue(t('{number} of {count}; session {session}; {state}',
                               number=index + 1, count=len(review),
                               session=row.get('session', ''), state=state_caption))

    def update_flags(row):
        for key, control in flags.items():
            control.SetValue(row.get('review_status') == 'excluded' if key == 'excluded' else row.get(key) is True)

    def show_row(destination):
        nonlocal index, baseline
        stop()
        index = destination
        row = review.row(index)
        update_position(row)
        speaker.ChangeValue(str(row.get('speaker') or ''))
        language.ChangeValue(str(row.get('language_id', 'uk') or ''))
        transcript.ChangeValue(str(row.get('text') or ''))
        update_flags(row)
        baseline = form()
        report('', focus=False)
        position.SetFocus()

    def apply_current():
        nonlocal baseline
        if form() != baseline:
            review.update(index, **form())
            row = review.row(index)
            # Reflect the validated state, including approvals cleared by exclusion.
            # Do not move focus or erase the operation's status message.
            update_position(row)
            update_flags(row)
            # The model trims speaker labels and canonicalizes language tags.
            # Leave the verbatim transcript and current focus untouched.
            speaker.ChangeValue(str(row.get('speaker') or ''))
            language.ChangeValue(str(row.get('language_id', 'uk') or ''))
            baseline = form()

    def move(step):
        destination = index + step
        if 0 <= destination < len(review):
            apply_current()
            show_row(destination)
        else:
            report(t('This is the first candidate.' if step < 0 else 'This is the last candidate.'))

    def next_pending():
        apply_current()
        found = review.next_pending(index)
        if found is None:
            report(t('There are no more pending candidates after this one.'))
        else:
            show_row(found)

    def listen():
        nonlocal player, request, unregister, active_playback
        stop()
        source = review.audio_path(index)
        if player is None:
            player = WavePlayer()
        # A failed registration is not permission to start untracked playback.
        if observer is not None and unregister is None:
            unregister = observer.register_player(player)
        if observer is None:
            player.play(source)
        else:
            token = active_playback = object()
            playback_failed = False

            def current():
                return alive and active_playback is token

            def failed(error):
                nonlocal playback_failed
                if current():
                    playback_failed = True
                    report(t('Could not play the candidate. {error}', error=t(str(error))))

            request = observer.media_action(lambda: player.play(source), alive=current, failed=failed)
            # media_action may fail synchronously (including a recording hold)
            # or decline to create a request when its host is already closed.
            if playback_failed or not current():
                return
            if request is None:
                active_playback = None
                report(t('Playback was not started because the progress host is no longer active.'))
                return
        report(t('Playback requested for candidate {number}.', number=index + 1), focus=False)

    def save(*, as_new=False):
        if as_new or review.output is None:
            chooser = wx.FileDialog(dialog, t('Save a new reviewed VoiceWorkshop copy'),
                                    defaultDir=str(review.source.parent), defaultFile='reviewed-corpus.json',
                                    wildcard=t('JSON files (*.json)|*.json'), style=wx.FD_SAVE)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return False
                target = Path(chooser.GetPath())
                if as_new and review.output is not None and target.resolve() == review.output:
                    raise ValueError('Choose a new path for the reviewed copy.')
                apply_current()
                review.save(target)
            finally:
                chooser.Destroy()
        else:
            apply_current()
            review.save()
        report(t('Reviewed copy saved. {path}', path=review.output))
        return True

    def close():
        nonlocal closing
        if review.dirty or form() != baseline:
            chooser = wx.MessageDialog(dialog, t('Save the reviewed copy before closing?'),
                                       t('Unsaved corpus review'), wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
            try:
                chooser.SetYesNoCancelLabels(t('&Yes'), t('&No'), t('&Cancel'))
                result = chooser.ShowModal()
            finally:
                chooser.Destroy()
            if result != wx.ID_NO and (result != wx.ID_YES or not save()):
                return
        stop()
        closing = True
        try:
            dialog.EndModal(wx.ID_CLOSE)
        except BaseException:
            closing = False
            raise

    def invoke(action):
        def clicked(_event):
            nonlocal command_active
            # A native child modal can dispatch posted commands to the parent.
            # Never let a nested or stale command settle a different user intent.
            if not alive or closing or command_active:
                return
            command_active = True
            try:
                action()
            except (OSError, RuntimeError, ValueError) as exc:
                report(t('Voice corpus operation not completed: {error}', error=t(str(exc))))
            finally:
                command_active = False
        return clicked

    for actions in (
        (('Previous candidate', lambda: move(-1)), ('Next candidate', lambda: move(1)),
         ('Find next pending', next_pending)),
        (('Listen to candidate', listen), ('Stop playback', stop_from_user), ('Save reviewed copy (Ctrl+S)', save)),
        (('Save reviewed copy as (Ctrl+Shift+S)', lambda: save(as_new=True)), ('Close', close)),
    ):
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, action in actions:
            label = t(label)
            button = wx.Button(dialog, label=label)
            button.SetName(label)
            button.Bind(wx.EVT_BUTTON, invoke(action))
            row.Add(button, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.EXPAND)
    bindings = []
    for modifiers, key, action in ((wx.ACCEL_CTRL, ord('S'), save),
                                   (wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord('S'), lambda: save(as_new=True)),
                                   (0, wx.WXK_ESCAPE, close)):
        identity = int(wx.NewIdRef())
        dialog.Bind(wx.EVT_MENU, invoke(action), id=identity)
        bindings.append((modifiers, key, identity))
    dialog.SetAcceleratorTable(wx.AcceleratorTable(bindings))
    dialog.Bind(wx.EVT_CLOSE, invoke(close))
    dialog.SetSizer(layout)
    try:
        show_row(review.next_pending() or 0)
        dialog.ShowModal()
    finally:
        alive = False
        try:
            stop()
        finally:
            try:
                if player is not None:
                    player.close()
            finally:
                try:
                    if unregister is not None:
                        unregister()
                finally:
                    dialog.Destroy()

"""Native editing and listening for a private VoiceWorkshop candidate list."""

from pathlib import Path
from uuid import uuid4


def _choose_path(studio, message, *, wildcard=None):
    wx, parent = studio.wx, studio.dialog
    if wildcard is None:
        picker = wx.DirDialog(parent, message, style=wx.DD_DIR_MUST_EXIST)
    else:
        picker = wx.FileDialog(parent, message, wildcard=wildcard, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
    finally:
        picker.Destroy()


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
    try:
        destination, installation = None, None
        mode = dialogs.choose(parent, 'VoiceWorkshop corpus', 'Choose a local corpus action.',
            ('Review a candidate list', 'Continue a reviewed copy', 'Audit an approved corpus',
             'Audit training and held-out files', 'Export training and held-out files',
             'Compare delivery of two voice recordings'))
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
            studio._run('Opening the local VoiceWorkshop review',
                lambda: VoiceWorkshopReview(source, audio, continue_copy=mode == 1),
                lambda review: show_voice_corpus_review(studio, review))
            return
        split = (_choose_path(studio, 'Choose the existing VoiceWorkshop train/dev output folder')
                 if mode == 3 else None)
        if mode == 3 and split is None:
            return
        fields_to_request = (('speaker', 'Exact label of the authorized speaker', '', False),)
        exporting = mode == 4
        if exporting:
            installation = _choose_path(studio, 'Choose the existing local VoiceWorkshop installation')
            if installation is None:
                return
            output_root = _choose_path(studio, 'Choose the parent folder for the new VoiceWorkshop export')
            if output_root is None:
                return
            fields_to_request += (('folder', 'Name of the new export folder', 'reviewed-voice-corpus', False),)
        fields = dialogs.fields(parent, 'Review a single speaker', fields_to_request)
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
            message = (f"Approved unique clips {result['reviewed_unique_clips']}. "
                       f"Recording sessions {len(result['sessions'])}. "
                       f"Reviewed audio {result['total_seconds'] / 60:.1f} minutes. "
                       f"Pending or excluded rows {result['unapproved_rows']}. "
                       f"Approvals tied to verified WAV bytes {result['approvals_with_audio_fingerprint']}.")
            if 'exported_split' in result:
                split = result['exported_split']
                training, held_out, pilot = (split[key] for key in ('train', 'dev', 'pilot'))
                message += (f" Training audio {training['seconds'] / 60:.1f} minutes. "
                            f"Held-out audio {held_out['seconds'] / 60:.1f} minutes.")
                for label, key in (('Training', 'train_shortfall_seconds'),
                                   ('Held-out', 'held_out_shortfall_seconds')):
                    if pilot[key]:
                        message += f' {label} audio below the initial pilot target by {pilot[key] / 60:.1f} minutes.'
                missing = pilot['languages_without_held_out_audio']
                if missing:
                    message += ' Training languages without held-out audio: ' + ', '.join(missing) + '.'
                if pilot['shared_normalized_prompts']:
                    message += f" Shared sentences between splits: {pilot['shared_normalized_prompts']}."
            if destination is not None:
                message += f' Verified export saved. {destination}'
            studio._message(message, focus=True)

        studio._run('Exporting the local voice corpus' if exporting else 'Auditing the local voice corpus',
                    work, finished)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)


def _show_comparison(studio, dialogs):
    from ..audio.paths import filename_component
    from ..audio.voiceworkshop_review import compare_voiceworkshop_delivery
    from ..operations import ResourceRequest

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
    fields = dialogs.fields(studio.dialog, 'Voice recording comparison', (
        ('folder', 'Name of the new report folder', 'voice-comparison', False),
        ('reference_text', 'Reference timed transcript JSON path, optional', '', False),
        ('candidate_text', 'Candidate timed transcript JSON path, optional', '', False),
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
        scores = [f'Voice comparison saved. {destination / "comparison.json"}']
        for identity, label in (('observed_speed_ratio', 'Candidate to reference tempo ratio'),
                                ('median_pitch_ratio', 'Candidate to reference median pitch ratio'),
                                ('reference_pause_median_s', 'Median reference pause in seconds'),
                                ('candidate_pause_median_s', 'Median candidate pause in seconds')):
            value = result[identity]
            scores.append(f'{label}. {value:.3f}.' if value is not None else f'{label}. Unavailable.')
        text = result['transcript_comparison']
        if text is not None:
            scores.extend((
                f"Transcript word error rate {text['word_edits'] / text['reference_words']:.1%}.",
                f"Transcript character error rate {text['character_edits'] / text['reference_characters']:.1%}.",
            ))
        studio._message(' '.join(scores), focus=True)

    studio._run('Measuring both local voice recordings', work, finished)


_REVIEW_UK = {
    'Voice corpus review': 'Перевірка голосового корпусу',
    'Candidate number, session and review state': 'Номер кандидата, сеанс і стан перевірки',
    'Reviewed speaker label': 'Позначення перевіреного мовця',
    'Transcript language code, for example uk or en': 'Код мови транскрипту, наприклад uk або en',
    'Verbatim words': 'Дослівний текст',
    'Speaker and permission to use this recording confirmed': 'Особу мовця й дозвіл на використання запису підтверджено',
    'Transcript is verbatim': 'Транскрипт дослівний',
    'Clean single-speaker recording': 'Чистий запис одного мовця',
    'Exclude this candidate from training': 'Виключити цього кандидата з навчання',
    'Voice corpus review status': 'Стан перевірки голосового корпусу',
    '{number} of {total}; session {session}; {state}': '{number} з {total}; сеанс {session}; {state}',
    'pending': 'очікує перевірки',
    'approved': 'схвалено',
    'excluded': 'виключено',
    'This is the first candidate.': 'Це перший кандидат.',
    'This is the last candidate.': 'Це останній кандидат.',
    'There are no more pending candidates after this one.': 'Після цього кандидата більше немає неперевірених.',
    'Could not play the candidate. {error}': 'Не вдалося відтворити запис кандидата. {error}',
    'Playback requested for candidate {number}.': 'Запитано відтворення запису кандидата {number}.',
    'Save a new reviewed VoiceWorkshop copy': 'Зберегти нову перевірену копію VoiceWorkshop',
    'JSON files (*.json)|*.json': 'Файли JSON (*.json)|*.json',
    'Reviewed copy saved. {path}': 'Перевірену копію збережено. {path}',
    'Save the reviewed copy before closing?': 'Зберегти перевірену копію перед закриттям?',
    'Unsaved corpus review': 'Незбережена перевірка корпусу',
    'Save': 'Зберегти',
    'Discard': 'Не зберігати',
    'Cancel': 'Скасувати',
    'Previous candidate': 'Попередній кандидат',
    'Next candidate': 'Наступний кандидат',
    'Find next pending': 'Знайти наступного неперевіреного',
    'Listen to candidate': 'Прослухати запис кандидата',
    'Stop playback': 'Зупинити відтворення',
    'Save reviewed copy (Ctrl+S)': 'Зберегти перевірену копію (Ctrl+S)',
    'Close': 'Закрити',
}


def show_voice_corpus_review(studio, review):
    import wx
    from ..audio.player import WavePlayer

    parent = studio.dialog
    from .studio_dialog_language import dialog_translator
    tr = dialog_translator(parent, _REVIEW_UK)

    dialog = wx.Dialog(parent, title=tr('Voice corpus review'), size=(790, 650),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    observer = studio.operation_progress
    player = request = unregister = None
    index, alive = 0, True
    baseline = None

    def field(label, *, proportion=0, **kwargs):
        label = tr(label)
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.TOP, 6)
        control = wx.TextCtrl(dialog, **kwargs)
        control.SetName(label)
        layout.Add(control, proportion, wx.EXPAND | wx.ALL, 5)
        return control

    position = field('Candidate number, session and review state', style=wx.TE_READONLY)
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
        label = tr(label)
        flags[key] = wx.CheckBox(dialog, label=label)
        flags[key].SetName(label)
        layout.Add(flags[key], 0, wx.ALL, 5)
    status = field('Voice corpus review status', style=wx.TE_READONLY)

    def form():
        return {'speaker': speaker.GetValue(), 'transcript': transcript.GetValue(), 'language_id': language.GetValue(),
                **{key: control.GetValue() for key, control in flags.items()}}

    def report(message, *, focus=True):
        status.ChangeValue(str(message))
        if focus:
            status.SetFocus()

    def stop():
        nonlocal request
        if request is not None:
            request.close()
            request = None
        if player is not None:
            player.stop()

    def show_row(destination):
        nonlocal index, baseline
        stop()
        index = destination
        row = review.row(index)
        state = row.get('review_status', 'pending')
        state = tr(state) if state in ('pending', 'approved', 'excluded') else str(state)
        position.ChangeValue(tr('{number} of {total}; session {session}; {state}',
                                number=index + 1, total=len(review), session=row.get('session', ''), state=state))
        speaker.ChangeValue(str(row.get('speaker') or ''))
        language.ChangeValue(str(row.get('language_id', 'uk') or ''))
        transcript.ChangeValue(str(row.get('text') or ''))
        for key, control in flags.items():
            control.SetValue(row.get('review_status') == 'excluded' if key == 'excluded' else row.get(key) is True)
        baseline = form()
        position.SetFocus()

    def apply_current():
        nonlocal baseline
        if form() != baseline:
            review.update(index, **form())
            baseline = form()

    def move(step):
        destination = index + step
        if 0 <= destination < len(review):
            apply_current()
            show_row(destination)
        else:
            report(tr('This is the first candidate.' if step < 0 else 'This is the last candidate.'))

    def next_pending():
        apply_current()
        found = review.next_pending(index)
        if found is None:
            report(tr('There are no more pending candidates after this one.'))
        else:
            show_row(found)

    def listen():
        nonlocal player, request, unregister
        stop()
        source = review.audio_path(index)
        if player is None:
            player = WavePlayer()
            if observer is not None:
                unregister = observer.register_player(player)
        if observer is None:
            player.play(source)
        else:
            request = observer.media_action(lambda: player.play(source), alive=lambda: alive,
                failed=lambda error: report(tr('Could not play the candidate. {error}', error=error)))
        report(tr('Playback requested for candidate {number}.', number=index + 1), focus=False)

    def save():
        apply_current()
        if review.output is None:
            chooser = wx.FileDialog(dialog, tr('Save a new reviewed VoiceWorkshop copy'),
                                    defaultDir=str(review.source.parent), defaultFile='reviewed-corpus.json',
                                    wildcard=tr('JSON files (*.json)|*.json'), style=wx.FD_SAVE)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    return False
                review.save(chooser.GetPath())
            finally:
                chooser.Destroy()
        else:
            review.save()
        report(tr('Reviewed copy saved. {path}', path=review.output))
        return True

    def close():
        if review.dirty or form() != baseline:
            chooser = wx.MessageDialog(dialog, tr('Save the reviewed copy before closing?'),
                                       tr('Unsaved corpus review'), wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
            try:
                labels = getattr(chooser, 'SetYesNoCancelLabels', None)
                if callable(labels):
                    labels(tr('Save'), tr('Discard'), tr('Cancel'))
                result = chooser.ShowModal()
            finally:
                chooser.Destroy()
            if result != wx.ID_NO and (result != wx.ID_YES or not save()):
                return
        stop()
        dialog.EndModal(wx.ID_CLOSE)

    def invoke(action):
        def clicked(_event):
            try:
                action()
            except (OSError, RuntimeError, ValueError) as exc:
                report(exc)
        return clicked

    for actions in (
        (('Previous candidate', lambda: move(-1)), ('Next candidate', lambda: move(1)),
         ('Find next pending', next_pending)),
        (('Listen to candidate', listen), ('Stop playback', stop), ('Save reviewed copy (Ctrl+S)', save),
         ('Close', close)),
    ):
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, action in actions:
            label = tr(label)
            button = wx.Button(dialog, label=label)
            button.SetName(label)
            button.Bind(wx.EVT_BUTTON, invoke(action))
            row.Add(button, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.EXPAND)
    bindings = []
    for modifiers, key, action in ((wx.ACCEL_CTRL, ord('S'), save), (0, wx.WXK_ESCAPE, close)):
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
                if unregister is not None:
                    unregister()
                dialog.Destroy()

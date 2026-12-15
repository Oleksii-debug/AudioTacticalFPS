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
                                replace_line_take, replace_role_stem_layout, replace_role_voice)
from .live_reading import selected_source_offsets
from .research_actions import NativeDialogs
from .studio_labels import studio_text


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
    try:
        script, defaults, _, line, plan = _current_line(studio)
        role = next(role for role in plan.roles if role.name == line.role)
        identity = controller.project_id
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)
        return

    def select(rows):
        try:
            voices = [row for row in rows if row.get('available', True) and row.get('languages')]
            if not voices:
                raise ValueError('No local voice with a declared language is available. Review Local engine profiles.')
            labels = [f"{row['name']} — {', '.join(row['languages'])} — {row['id']}" for row in voices]
            selected = dialogs.choose(parent, 'Local voice for this role',
                f'{role.name}\nCurrent voice {role.voice}, language {role.language}.\n'
                'This choice applies to the role’s synthesized lines. Retained WAV takes still play.', labels)
            if selected is None:
                return
            voice = voices[selected]
            languages = tuple(voice['languages'])
            language = languages[0]
            if len(languages) > 1:
                selected = dialogs.choose(parent, 'Language for this role', voice['name'], languages)
                if selected is None:
                    return
                language = languages[selected]
            selected_source_offsets(studio.script, script)
            if controller.project_id != identity or controller.script != script:
                raise ValueError('The script changed while choosing the voice. Choose the role again.')
            revised = replace_role_voice(script, role.name, voice['id'], language, **defaults)
            if controller.edit_script(revised):
                studio._refresh_text()
                studio._message(f'Voice for {role.name} set to {voice["name"]}, language {language}. '
                                'Press Ctrl+S to save.', focus=True)
        except (OSError, RuntimeError, ValueError) as exc:
            studio._error(exc)

    if studio.voice_rows:
        select(studio.voice_rows)
    else:
        studio._run('Discovering installed local voices for this role',
                    lambda: controller.voices(cancelled=studio.cancelled.is_set), select)


def show_role_stem_layout(studio):
    if studio.busy or studio.closed:
        return
    controller = studio.controller
    ui_language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    tr = lambda message, **values: studio_text(ui_language, message, **values)
    try:
        script, defaults, _, line, plan = _current_line(studio)
        role = next(role for role in plan.roles if role.name == line.role)
        identity = controller.project_id
        modes = {'mono': tr('Mono: one channel'), 'stereo': tr('Stereo: two channels')}
        choices = (role.stem_layout, 'stereo' if role.stem_layout == 'mono' else 'mono')
        message = tr('Role {role}. Current stem: {mode}.\n'
                     'Mono averages left and right equally, without increasing the peak. '
                     'Opposite-phase sound can cancel. Master pan and other stems stay unchanged.\n'
                     'Enable WAV stems in Output format and stems to export this choice.',
                     role=role.name, mode=modes[role.stem_layout])
        selected = NativeDialogs().choose(studio.dialog, tr('Channels for this role stem'), message,
                                           tuple(modes[value] for value in choices))
        if selected is None or studio.closed or getattr(studio, 'close_pending', False):
            return
        selected_source_offsets(studio.script, script)
        if controller.project_id != identity or controller.script != script:
            raise ValueError(tr('The script changed while choosing stem channels. Choose the role again.'))
        revised = replace_role_stem_layout(script, role.name, choices[selected], **defaults)
        if controller.edit_script(revised):
            studio._refresh_text()
            studio._message(tr('Stem for {role} set to {mode}. Press Ctrl+S to save.',
                               role=role.name, mode=modes[choices[selected]]), focus=True)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)


def show_line_language(studio):
    if studio.busy or studio.closed:
        return
    controller, parent, dialogs = studio.controller, studio.dialog, NativeDialogs()
    try:
        script, defaults, lineno, line, plan = _current_line(studio)
        role = next(role for role in plan.roles if role.name == line.role)
        identity = controller.project_id
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)
        return

    def select(rows):
        try:
            if studio.close_pending:
                return
            voice = next((row for row in rows if row['id'] == role.voice and row.get('available', True)), None)
            languages = tuple(dict.fromkeys(voice.get('languages') or ())) if voice else ()
            message = (f'{line.text[:300]}\nVoice {role.voice}. Current language {line.language or role.language}.'
                       f'\nRole language {role.language}. Other lines keep their settings.')
            if not languages:
                message += '\nThe installed voice declares no available languages. You can restore the role language.'
            if line.selected_take is not None:
                message += '\nThe retained recording still plays. This choice applies when using voice synthesis.'
            selected = dialogs.choose(parent, 'Language for this dialogue line', message,
                                      (f'Use role language ({role.language})', *languages))
            if selected is None:
                return
            selected_source_offsets(studio.script, script)
            if controller.project_id != identity or controller.script != script:
                raise ValueError('The script changed while choosing the language. Choose the line again.')
            language = languages[selected - 1] if selected else None
            if controller.edit_script(replace_line_language(script, lineno, language, **defaults)):
                studio._refresh_text()
                studio._message(f'Line language set to {language or role.language}. Press Ctrl+S to save.', focus=True)
        except (OSError, RuntimeError, ValueError) as exc:
            studio._error(exc)

    if studio.voice_rows:
        select(studio.voice_rows)
    else:
        studio._run('Discovering languages for the selected voice',
                    lambda: controller.voices(cancelled=studio.cancelled.is_set), select)


def show_line_delivery(studio):
    if studio.busy or studio.closed:
        return
    controller, parent, dialogs = studio.controller, studio.dialog, NativeDialogs()
    try:
        script, options, lineno, item, _ = _current_line(studio)
        identity = controller.project_id
        profiles = tuple(DELIVERY_PROFILES)
        choice = dialogs.choose(parent, 'Delivery for this line', item.text[:300],
            ('Statement', 'Question', 'Exclamation', 'Dry reply', 'Ironic reply', 'Use role settings only'))
        if choice is None:
            return
        delivery = None
        if choice < len(profiles):
            profile = profiles[choice]
            current = item.delivery if item.delivery and item.delivery.profile == profile else Delivery(profile)
            labels = ('Tempo factor (1 is original speed)', 'Pitch change in semitones',
                      'Gain multiplier (1 is original level)', 'Pause after line in seconds')
            fields = tuple((name, label, str(value), False)
                for name, label, value in zip(DELIVERY_BOUNDS, labels, current.settings(), strict=True))
            values = dialogs.fields(parent, 'Line delivery settings', fields)
            if values is None:
                return
            delivery = Delivery(profile, **{name: float(values[name]) for name in DELIVERY_BOUNDS})
        selected_source_offsets(studio.script, script)
        if controller.project_id != identity or controller.script != script:
            raise ValueError('The script changed while reviewing the delivery. Choose the line again.')
        controller.edit_script(replace_line_delivery(script, lineno, delivery, **options))
        studio._refresh_text()
        studio._message('Dialogue delivery updated. Save the project to keep the change.', focus=True)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)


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
                studio._message('Playing the selected dialogue line in the verified mix.', focus=True)
            studio._with_quiet_output(play)

        studio._run('Verifying the selected dialogue line for playback', work, finished)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)


def export_rendered_line(studio):
    if studio.busy or studio.closed:
        return
    from .export_destination import approve_export_destination

    wx, controller = studio.wx, studio.controller
    try:
        _, _, _, item, _ = _current_line(studio)
        fingerprint = script_fingerprint(**controller.clip_snapshot())
        picker = wx.FileDialog(studio.dialog, 'Export this rendered dialogue line as WAV',
            defaultFile=item.id + '.wav', wildcard='WAV audio (*.wav)|*.wav', style=wx.FD_SAVE)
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

        studio._run('Exporting the verified dialogue interval',
            work, lambda report: studio._message('Dialogue WAV exported to ' + report['path'] + '.', focus=True))
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)


def _line_contour_settings(studio):
    from ..audio.voiceworkshop_contour import CONTOURS
    wx, parent, dialogs = studio.wx, studio.dialog, NativeDialogs()
    labels = ('Statement', 'Question', 'Exclamation', 'Dry reply', 'Ironic reply')
    selected = dialogs.choose(parent, 'Pitch contour for this recorded line',
                              'Choose a starting contour and adjust each part of the phrase.', labels)
    if selected is None:
        return None
    names = ('beginning', 'middle', 'end')
    defaults = tuple(CONTOURS.values())[selected]
    values = dialogs.fields(parent, 'Pitch adjustment in semitones', tuple(
        (name, f'Pitch change at the {name} of the voiced phrase', str(value), False)
        for name, value in zip(names, defaults, strict=True)))
    if values is None:
        return None
    picker = wx.DirDialog(parent, 'Choose the existing VoiceWorkshop installation', style=wx.DD_DIR_MUST_EXIST)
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
    try:
        script, options, lineno, item, plan = _current_line(studio)
        snapshot = controller.clip_snapshot()
        commands = ('Choose or replace a local WAV', 'Listen to the selected recording', 'Return to voice synthesis',
                    'Shape the pitch contour of the selected recording')
        action = NativeDialogs().choose(parent, 'Selected dialogue take',
            f'{item.role}\n{item.text[:300]}\n' + ('Local WAV selected.' if item.selected_take else 'Uses voice synthesis.'),
            commands if item.selected_take else commands[:1])
        if action is None:
            return
        fingerprint = script_fingerprint(**snapshot)
        root = snapshot['project_dir']
        contour = None
        if action == 0:
            popup = wx.FileDialog(parent, 'Choose an authorized WAV recording of this line',
                wildcard='Local WAV (*.wav)|*.wav', style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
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
                    studio._message('Playing the selected recording. Use the Playback controls to stop or pause.', focus=True)
                studio._with_quiet_output(play)
                return
            controller.accept_clip_edit({'fingerprint': fingerprint, 'script': result})
            studio._refresh_text()
            studio._message(('Shaped dialogue take selected. ' if contour is not None else 'Dialogue take updated. ')
                            + 'Save the project to keep the selection.', focus=True)

        studio._run('Preparing the selected dialogue take', work, finished)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)

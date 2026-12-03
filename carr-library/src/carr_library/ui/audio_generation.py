"""Manual original music and sound cues through the shared local studio worker."""
from pathlib import Path
from uuid import uuid4

from ..audio.model_manifest import LocalModelManifest
from ..audio.models import MUSIC_GENRES, MUSIC_INSTRUMENTS, MUSIC_KEYS, MUSIC_METERS, MusicDirection
from ..audio.music import MOODS, SOUND_CUES, render_music, render_sound_cue
from ..audio.runtime import resolve_ffmpeg
from ..operations.admission import generation_request
from ..progress import report_progress
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs
from .studio_labels import studio_text, studio_number


ENGINES = ('procedural', 'fluidsynth', 'musicgen', 'ace-step')


def _choose_music_direction(parent, dialogs, *, language='en'):
    def text(message, **values):
        return studio_text(language, message, **values)

    fields = (
        ('genre', text('Genre ({options})', options=', '.join(MUSIC_GENRES)), 'cinematic', False),
        ('instrumentation', text('Instrument ({options})', options=', '.join(MUSIC_INSTRUMENTS)), 'piano', False),
        ('key', text('Key ({options})', options=', '.join(MUSIC_KEYS)), 'C', False),
        ('mode', text('Mode (major or minor)'), 'major', False),
        ('meter', text('Meter ({options})', options=', '.join(MUSIC_METERS)), '4/4', False),
        ('intensity', text('Musical intensity from 0 to 1'), '0.5', False),
        ('fade_in', text('Fade in, seconds'), '0', False),
        ('fade_out', text('Fade out, seconds'), '0', False),
    )
    values = dialogs.fields(parent, text('Music composition directions'), fields)
    if values is None:
        return None
    return MusicDirection(
        genre=values['genre'].strip().lower(), instrumentation=values['instrumentation'].strip().lower(),
        key=values['key'].strip().capitalize(), mode=values['mode'].strip().lower(),
        meter=values['meter'].strip(), intensity=studio_number(language, 'Intensity', values['intensity'], float),
        fade_in=studio_number(language, 'Fade in', values['fade_in'], float),
        fade_out=studio_number(language, 'Fade out', values['fade_out'], float))


def show_generation(studio):
    if studio.busy or studio.closed or getattr(studio, '_generation_intent', None) is not None:
        return
    wx, parent, controller = studio.wx, studio.dialog, studio.controller
    configured_ffmpeg = controller.ffmpeg
    configured_library = controller.private_root
    job_token = getattr(studio, '_job_token', None)
    intent = studio._generation_intent = object()

    def alive():
        if studio.closed or studio.dialog is not parent or studio.controller is not controller:
            return False
        try:
            deleting = getattr(parent, 'IsBeingDeleted', None)
            return bool(parent) and not (callable(deleting) and deleting())
        except (RuntimeError, ReferenceError):
            return False

    def current():
        return (alive() and not studio.busy and studio._generation_intent is intent
                and getattr(studio, '_job_token', None) is job_token
                and controller.ffmpeg == configured_ffmpeg
                and controller.private_root == configured_library)
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')

    def text(message, **values):
        return studio_text(language, message, **values)

    def choose(title, label, choices):
        return dialogs.choose(parent, text(title), text(label), tuple(text(choice) for choice in choices))

    def choose_file(title, wildcard, style, default=''):
        picker = wx.FileDialog(parent, text(title), wildcard=wildcard, style=style, defaultFile=default)
        try:
            return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK and current() else None
        finally:
            picker.Destroy()

    try:
        if not current():
            return
        dialogs = NativeDialogs()
        mode = choose('Generate local audio', 'Choose what to generate.',
                              ('Music', 'Procedural sound cue', 'Music with composition directions'))
        if not current() or mode is None:
            return
        sound = mode == 1
        profile_store = profile = None
        if sound:
            selection = choose('Procedural sound cue', 'Choose a cue.', SOUND_CUES)
            if not current() or selection is None:
                return
            title, name = 'Sound cue settings', SOUND_CUES[selection]
            fields = (('duration', 'Duration in seconds', '1', False),
                      ('seed', 'Seed for reproducible generation', '0', False))
            engine, manifest_path = None, None
        else:
            selection = choose('Local music engine', 'Choose an installed local engine.',
                ('Procedural score and MIDI', 'FluidSynth and SoundFont', 'MusicGen', 'ACE-Step 1.5'))
            if not current() or selection is None:
                return
            engine = ENGINES[selection]
            selected_mood = choose('Music mood', 'Choose a mood.', MOODS)
            if not current() or selected_mood is None:
                return
            title, name = 'Local music settings', 'music'
            fields = (('duration', 'Duration in seconds', '15', False),
                      ('seed', 'Seed for reproducible generation', '0', False),
                      ('tempo', 'Tempo in beats per minute', '90', False),
                      ('gain', 'Source level from 0 to 1', '0.18', False))
            if engine in ('musicgen', 'ace-step'):
                fields += (('description', 'Description of the instrumental music', '', True),)
            manifest_path = None
            if engine != 'procedural':
                profile_store = EngineProfileStore(configured_library)
                profiles = tuple(row for row in profile_store.snapshot().profiles
                                 if row.enabled and row.engine == engine)
                if profiles:
                    selected = dialogs.choose(parent, text('Local music profile'),
                        text('Choose a saved local music profile.'),
                        tuple(row.name for row in profiles) +
                        (text('Choose another reviewed installation...'),))
                    if not current() or selected is None:
                        return
                    if type(selected) is not int or not 0 <= selected <= len(profiles):
                        raise ValueError(text('Choose a saved local music profile.'))
                    if selected < len(profiles):
                        profile = profiles[selected]
                        manifest_path = Path(profile.manifest_path)
                if profile is None:
                    manifest_path = choose_file('Choose an already reviewed local music asset manifest',
                        'JSON (*.json)|*.json', wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                    if not current() or manifest_path is None:
                        return
        values = dialogs.fields(parent, text(title), tuple(
            (key, text(label), value, multiline) for key, label, value, multiline in fields))
        if not current() or values is None:
            return
        duration = studio_number(language, 'Duration', values['duration'], float)
        seed = studio_number(language, 'Seed', values['seed'], int)
        settings = {'cue': name, 'duration': duration, 'seed': seed} if sound else {
            'duration': duration, 'seed': seed, 'tempo': studio_number(language, 'Tempo', values['tempo'], float),
            'gain': studio_number(language, 'Source level', values['gain'], float),
            'mood': MOODS[selected_mood], 'engine': engine, 'description': values.get('description', '').strip(),
        }
        if mode == 2:
            direction = _choose_music_direction(parent, dialogs, language=language)
            if not current() or direction is None:
                return
            settings['direction'] = direction
        target = choose_file('Save generated audio to a new WAV', 'PCM WAV (*.wav)|*.wav', wx.FD_SAVE, name + '.wav')
        if not current() or target is None:
            return
        binary = resolve_ffmpeg(configured_ffmpeg)
        if not current():
            return
        if not binary:
            raise ValueError(text('Choose an installed FFmpeg executable in Audio Studio Production.'))

        stopped = studio.cancelled.is_set

        def check_profile():
            message = text('The library or selected music profile changed. Choose the music profile again.')
            if controller.private_root != configured_library:
                raise ValueError(message)
            if profile is not None:
                try:
                    observed = profile_store.snapshot().profile(profile.id)
                except ValueError as exc:
                    raise ValueError(message) from exc
                if observed != profile:
                    raise ValueError(message)

        def work():
            check_profile()
            if profile is not None:
                manifest = LocalModelManifest.load(manifest_path, engine=engine,
                                                    expected_sha256=profile.manifest_sha256)
            else:
                manifest = LocalModelManifest.load(manifest_path, engine=engine) if manifest_path else None
            device = manifest.settings.get('device', 'cpu') if engine in ('musicgen', 'ace-step') else None
            broker = controller._resource_broker(cancelled=stopped)
            request = generation_request(duration, target.parent, broker.limits, music_device=device)
            with broker.reserve(request, operation_id='studio-generation:' + uuid4().hex, cancelled=stopped) as lease:
                check_profile()
                if profile is not None:
                    manifest = profile_store.admit(profile.id, engine=engine,
                                                   cancelled=lease.cancelled).manifest
                    check_profile()
                    if manifest.manifest_sha256 != profile.manifest_sha256:
                        raise ValueError(text('The library or selected music profile changed. Choose the music profile again.'))
                if sound:
                    return render_sound_cue(target, ffmpeg=binary, cancelled=lease.cancelled, **settings)
                return render_music(target, ffmpeg=binary, cancelled=lease.cancelled, manifest=manifest,
                                    on_status=lambda phase: report_progress(phase=phase), **settings)

        def finished(result):
            if not alive():
                return
            message = text('Generated locally.\n{path}\nRecipe: {manifest}\n'
                'Open the WAV in Playback or add it to a chapter in Edit chapter clips.',
                path=result['path'], manifest=result['manifest'])
            if result.get('midi') is not None:
                message += '\n' + text('Original MIDI score: {path}', path=result['midi'])
            studio._message(message, focus=True)

        if current():
            studio._run(text('Generating a local sound cue' if sound else 'Generating local music'), work, finished)
    except Exception as exc:
        if current():
            studio._error(exc)
    finally:
        if getattr(studio, '_generation_intent', None) is intent:
            studio._generation_intent = None

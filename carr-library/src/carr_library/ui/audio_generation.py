"""Manual original music and sound cues through the shared local studio worker."""
from pathlib import Path
from time import monotonic as _generation_clock
from uuid import uuid4

from ..audio.model_manifest import LocalModelManifest, MAX_MODEL_MANIFEST_BYTES, digest_file
from ..audio.models import MUSIC_GENRES, MUSIC_INSTRUMENTS, MUSIC_KEYS, MUSIC_METERS, MusicDirection
from ..audio.music import (MOODS, SOUND_CUES, fluidsynth_resume_admission,
                           neural_resume_admission, procedural_resume_admission, render_music, render_sound_cue)
from ..audio.runtime import resolve_ffmpeg
from ..audio.paths import filename_component
from ..operations.admission import generation_request
from ..progress import report_progress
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
                and controller.ffmpeg == configured_ffmpeg)
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')

    def text(message, **values):
        return studio_text(language, message, **values)

    def choose(title, label, choices):
        return dialogs.choose(parent, text(title), text(label), tuple(text(choice) for choice in choices))

    def choose_file(title, wildcard, style, default='', *, reviewed_manifest=False):
        if not current():
            return None
        picker = wx.FileDialog(parent, text(title), wildcard=wildcard, style=style, defaultFile=default)
        try:
            if not current() or picker.ShowModal() != wx.ID_OK or not current():
                return None
            raw = picker.GetPath()
            if not current():
                return None
            filename_component(raw.replace('\\', '/').rsplit('/', 1)[-1])
            path = Path(raw)
            if reviewed_manifest:
                # Bind the selected local manifest before any later settings/save dialog.
                # Only bounded manifest bytes are read here, not model weights or inference.
                path = path.absolute()
                return path, digest_file(path, max_bytes=MAX_MODEL_MANIFEST_BYTES)
            return path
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
        manifest_sha256 = None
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
                ('Procedural score and MIDI', 'FluidSynth and SoundFont',
                 'MusicGen (audio-context continuation)',
                 'ACE-Step 1.5 (independent or audio-context sections, per manifest)'))
            if not current() or selection is None:
                return
            engine = ENGINES[selection]
            selected_mood = choose('Music mood', 'Choose a mood.', MOODS)
            if not current() or selected_mood is None:
                return
            title, name = 'Local music settings', 'music'
            fields = (('duration', 'Duration in seconds', '15', False),
                      ('seed', ('Neural seed (31-bit worker mapping; repeatability varies)' if engine in ('musicgen', 'ace-step')
                                else 'Seed for reproducible generation'), '0', False),
                      ('tempo', 'Tempo in beats per minute', '90', False),
                      ('gain', 'Source level from 0 to 1', '0.18', False))
            if engine in ('musicgen', 'ace-step'):
                fields += (('description', 'Description of the instrumental music', '', True),)
            manifest_path = None
            if engine != 'procedural':
                selected_manifest = choose_file('Choose an already reviewed local music asset manifest',
                    'JSON (*.json)|*.json', wx.FD_OPEN | wx.FD_FILE_MUST_EXIST, reviewed_manifest=True)
                if not current() or selected_manifest is None:
                    return
                manifest_path, manifest_sha256 = selected_manifest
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

        def work():
            started = _generation_clock()
            if stopped():
                raise InterruptedError('Local audio generation cancelled.')
            manifest = (LocalModelManifest.load(manifest_path, engine=engine, expected_sha256=manifest_sha256)
                        if manifest_path else None)
            if stopped():
                raise InterruptedError('Local audio generation cancelled.')
            device = manifest.settings.get('device', 'cpu') if engine in ('musicgen', 'ace-step') else None
            broker = controller._resource_broker(cancelled=stopped)
            # Apply the same saved whole-attempt allowance used by scene
            # production to direct music/SFX generation. Count elapsed
            # manifest/broker preflight, resume verification and admission,
            # not a new allowance for each chunk or each resource lease.
            seconds = broker.limits.production_seconds
            deadline = started + seconds if seconds else None
            cancelled = stopped if deadline is None else (
                lambda: _generation_clock() >= deadline or stopped())
            if cancelled():
                raise InterruptedError('Local audio generation cancelled.')
            credit, chunks = 0, ()
            if not sound and engine == 'procedural':
                credit, chunks = procedural_resume_admission(
                    target, cancelled=cancelled, **{key: value for key, value in settings.items()
                                                  if key not in ('engine', 'description')})
            elif not sound and engine == 'fluidsynth':
                credit, chunks = fluidsynth_resume_admission(
                    target, manifest=manifest, cancelled=cancelled,
                    **{key: value for key, value in settings.items()
                       if key not in ('engine', 'description')})
            elif not sound and engine in ('musicgen', 'ace-step'):
                credit, chunks = neural_resume_admission(
                    target, manifest=manifest, cancelled=cancelled, **settings)
            credit_options = {'resume_pcm_bytes': credit} if credit else {}
            if credit and device is not None:
                credit_options['resume_engine'] = engine
            request = generation_request(duration, target.parent, broker.limits, music_device=device,
                                         sound_cue=(name, seed) if sound else None, **credit_options)
            if cancelled():
                raise InterruptedError('Local audio generation cancelled.')
            with broker.reserve(request, operation_id='studio-generation:' + uuid4().hex, cancelled=cancelled) as lease:
                if lease.cancelled():
                    raise InterruptedError('Local audio generation cancelled.')
                # The original Event/clock and owned lease state are pure polls;
                # never reenter an arbitrary lease observer inside final hashes.
                from ..operations.broker import ResourceLease
                content_cancelled = (lambda: cancelled() or lease.observed_cancelled()) if type(lease) is ResourceLease else cancelled
                if sound:
                    return render_sound_cue(target, ffmpeg=binary, cancelled=lease.cancelled,
                                            content_cancelled=content_cancelled, **settings)
                return render_music(target, ffmpeg=binary, cancelled=lease.cancelled, manifest=manifest,
                                    content_cancelled=content_cancelled,
                                    on_status=lambda phase: report_progress(phase=phase),
                                    **({'resume_chunks': chunks} if chunks else {}), **settings)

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

"""Manual original music and sound cues through the shared local studio worker."""
from pathlib import Path
from uuid import uuid4

from ..audio.model_manifest import LocalModelManifest
from ..audio.models import MUSIC_GENRES, MUSIC_INSTRUMENTS, MUSIC_KEYS, MUSIC_METERS, MusicDirection
from ..audio.music import MOODS, SOUND_CUES, render_music, render_sound_cue
from ..audio.runtime import resolve_ffmpeg
from ..operations.admission import generation_request
from ..progress import report_progress
from .research_actions import NativeDialogs


ENGINES = ('procedural', 'fluidsynth', 'musicgen', 'ace-step')


def _choose_music_direction(parent, dialogs):
    fields = (
        ('genre', 'Genre (' + ', '.join(MUSIC_GENRES) + ')', 'cinematic', False),
        ('instrumentation', 'Instrument (' + ', '.join(MUSIC_INSTRUMENTS) + ')', 'piano', False),
        ('key', 'Key (' + ', '.join(MUSIC_KEYS) + ')', 'C', False),
        ('mode', 'Mode (major or minor)', 'major', False),
        ('meter', 'Meter (' + ', '.join(MUSIC_METERS) + ')', '4/4', False),
        ('intensity', 'Musical intensity from 0 to 1', '0.5', False),
        ('fade_in', 'Fade in, seconds', '0', False),
        ('fade_out', 'Fade out, seconds', '0', False),
    )
    values = dialogs.fields(parent, 'Music composition directions', fields)
    if values is None:
        return None
    return MusicDirection(
        genre=values['genre'].strip().lower(), instrumentation=values['instrumentation'].strip().lower(),
        key=values['key'].strip().capitalize(), mode=values['mode'].strip().lower(),
        meter=values['meter'].strip(), intensity=float(values['intensity']),
        fade_in=float(values['fade_in']), fade_out=float(values['fade_out']))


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

    def choose_file(title, wildcard, style, default=''):
        picker = wx.FileDialog(parent, title, wildcard=wildcard, style=style, defaultFile=default)
        try:
            return Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK and current() else None
        finally:
            picker.Destroy()

    try:
        if not current():
            return
        dialogs = NativeDialogs()
        mode = dialogs.choose(parent, 'Generate local audio', 'Choose what to generate.',
                              ('Music', 'Procedural sound cue', 'Music with composition directions'))
        if not current() or mode is None:
            return
        sound = mode == 1
        if sound:
            selection = dialogs.choose(parent, 'Procedural sound cue', 'Choose a cue.', SOUND_CUES)
            if not current() or selection is None:
                return
            title, name = 'Sound cue settings', SOUND_CUES[selection]
            fields = (('duration', 'Duration in seconds', '1', False),
                      ('seed', 'Seed for reproducible generation', '0', False))
            engine, manifest_path = None, None
        else:
            selection = dialogs.choose(parent, 'Local music engine', 'Choose an installed local engine.',
                ('Procedural score and MIDI', 'FluidSynth and SoundFont', 'MusicGen', 'ACE-Step 1.5'))
            if not current() or selection is None:
                return
            engine = ENGINES[selection]
            selected_mood = dialogs.choose(parent, 'Music mood', 'Choose a mood.', MOODS)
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
                manifest_path = choose_file('Choose an already reviewed local music asset manifest',
                    'JSON (*.json)|*.json', wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                if not current() or manifest_path is None:
                    return
        values = dialogs.fields(parent, title, fields)
        if not current() or values is None:
            return
        duration, seed = float(values['duration']), int(values['seed'])
        settings = {'cue': name, 'duration': duration, 'seed': seed} if sound else {
            'duration': duration, 'seed': seed, 'tempo': float(values['tempo']), 'gain': float(values['gain']),
            'mood': MOODS[selected_mood], 'engine': engine, 'description': values.get('description', '').strip(),
        }
        if mode == 2:
            direction = _choose_music_direction(parent, dialogs)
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
            raise ValueError('Choose an installed FFmpeg executable in Audio Studio Production.')

        stopped = studio.cancelled.is_set

        def work():
            manifest = LocalModelManifest.load(manifest_path, engine=engine) if manifest_path else None
            device = manifest.settings.get('device', 'cpu') if engine in ('musicgen', 'ace-step') else None
            broker = controller._resource_broker(cancelled=stopped)
            request = generation_request(duration, target.parent, broker.limits, music_device=device)
            with broker.reserve(request, operation_id='studio-generation:' + uuid4().hex, cancelled=stopped) as lease:
                if sound:
                    return render_sound_cue(target, ffmpeg=binary, cancelled=lease.cancelled, **settings)
                return render_music(target, ffmpeg=binary, cancelled=lease.cancelled, manifest=manifest,
                                    on_status=lambda phase: report_progress(phase=phase), **settings)

        def finished(result):
            if not alive():
                return
            studio._message('Generated locally.\n' + str(result['path']) + '\nRecipe: ' + str(result['manifest'])
                + '\nOpen the WAV in Playback or add it to a chapter in Edit chapter clips.', focus=True)

        if current():
            studio._run('Generating a local sound cue' if sound else 'Generating local music', work, finished)
    except Exception as exc:
        if current():
            studio._error(exc)
    finally:
        if getattr(studio, '_generation_intent', None) is intent:
            studio._generation_intent = None

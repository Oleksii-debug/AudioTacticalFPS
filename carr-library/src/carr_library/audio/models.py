"""Versioned, data-only production contracts; scripts never become commands."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
import re
from pathlib import PurePosixPath

from .paths import filename_component


SCHEMA = 1
SAMPLE_RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)
FORMATS = ('wav', 'flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')


def number(value, low, high, name):
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f'{name} must be a finite number between {low} and {high}.')
    return value


def text(value, name, maximum=4096, *, empty=False, allow_formfeed=False):
    if not isinstance(value, str) or (not empty and not value.strip()) or len(value) > maximum:
        raise ValueError(f'{name} must be text of at most {maximum} characters.')
    controls = '\n\r\t\f' if allow_formfeed else '\n\r\t'
    if any(ord(c) < 32 and c not in controls for c in value):
        raise ValueError(f'{name} contains a control character.')
    if re.search(r'[\ud800-\udfff]', value):
        raise ValueError(f'{name} must contain valid Unicode characters.')
    return value


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value):
        raise ValueError('Invalid event or scene identity.')
    return value


def speech_language(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*', value):
        raise ValueError('Use a language code such as en, uk, or sk-SK.')
    return value


def _strict(value, names, kind):
    if not isinstance(value, dict) or set(value) - set(names):
        raise ValueError(f'Unknown or invalid {kind} fields.')
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


# Controls are data-only: (default, minimum, maximum, unit). Existing effects
# retain their previous defaults when a newly exposed optional control is absent.
EFFECT_CONTROLS = {
    'highpass': {'frequency': (80, 20, 20000, 'Hz'), 'q': (0.707, 0.1, 20, 'Q')},
    'lowpass': {'frequency': (12000, 20, 20000, 'Hz'), 'q': (0.707, 0.1, 20, 'Q')},
    'equalizer': {'frequency': (1000, 20, 20000, 'Hz'), 'gain_db': (0, -24, 24, 'dB'),
                  'q': (1, 0.1, 20, 'Q')},
    'gate': {'threshold_db': (-45, -90, 0, 'dBFS'), 'attack_ms': (10, 0.1, 2000, 'ms'),
             'hold_ms': (0, 0, 2000, 'ms'), 'release_ms': (200, 1, 9000, 'ms'),
             'ratio': (2, 1, 100, 'ratio'), 'reduction_db': (-24, -120, 0, 'dB')},
    'compressor': {'threshold_db': (-20, -60, 0, 'dBFS'), 'ratio': (3, 1, 20, 'ratio'),
                   'attack_ms': (20, 0.1, 2000, 'ms'), 'release_ms': (250, 1, 9000, 'ms'),
                   'knee': (2.828427, 1, 8, 'ratio'), 'makeup_db': (0, 0, 24, 'dB'),
                   'mix': (1, 0, 1, 'fraction')},
    'delay': {'delay_ms': (250, 1, 2000, 'ms'), 'decay': (0.25, 0, 0.8, 'fraction'),
              'mix': (0.25, 0, 1, 'fraction')},
    'denoise': {'reduction_db': (10, 0.01, 48, 'dB'), 'floor_db': (-50, -80, -20, 'dBFS')},
    'gain': {'gain_db': (0, -120, 24, 'dB')},
    'lowshelf': {'frequency': (120, 20, 20000, 'Hz'), 'gain_db': (0, -24, 24, 'dB'),
                 'q': (0.707, 0.1, 20, 'Q')},
    'highshelf': {'frequency': (5000, 20, 20000, 'Hz'), 'gain_db': (0, -24, 24, 'dB'),
                  'q': (0.707, 0.1, 20, 'Q')},
    'notch': {'frequency': (50, 20, 20000, 'Hz'), 'q': (10, 0.1, 100, 'Q')},
    'limiter': {'ceiling_db': (-1, -24, 0, 'dBFS'), 'attack_ms': (5, 0.1, 80, 'ms'),
                'release_ms': (50, 1, 8000, 'ms')},
    'declick': {},
    'declip': {},
    'deesser': {'intensity': (0.3, 0, 1, 'fraction'), 'max_reduction': (0.5, 0, 1, 'fraction'),
                'frequency': (0.5, 0, 1, 'normalized frequency')},
    'reverb': {'room_ms': (40, 5, 200, 'ms'), 'decay': (0.4, 0.01, 0.85, 'fraction'),
               'mix': (0.2, 0, 1, 'fraction'), 'pre_delay_ms': (0, 0, 200, 'ms'),
               'damping': (0, 0, 1, 'fraction')},
    'chorus': {'delay_ms': (40, 1, 100, 'ms'), 'depth_ms': (2, 0.1, 10, 'ms'),
               'speed_hz': (0.4, 0.1, 5, 'Hz'), 'mix': (0.25, 0, 1, 'fraction')},
    'tempo': {'factor': (1, 0.25, 4, 'ratio')},
    'pitch': {'semitones': (0, -12, 12, 'semitones')},
    'width': {'factor': (1, 0, 2, 'ratio')},
    'loudness': {'target_lufs': (-18, -40, -9, 'LUFS'), 'peak_db': (-1, -9, 0, 'dBTP'),
                 'range_lu': (7, 1, 20, 'LU')},
}
EFFECT_PARAMETERS = {
    kind: {name: (spec[1], spec[2]) for name, spec in values.items()}
    for kind, values in EFFECT_CONTROLS.items()
}


def effect_controls():
    """Return an independent, readable description for native controls/help."""
    return {kind: {name: {'default': spec[0], 'minimum': spec[1],
                         'maximum': spec[2], 'unit': spec[3]}
                   for name, spec in values.items()}
            for kind, values in EFFECT_CONTROLS.items()}


@dataclass(frozen=True)
class Effect:
    kind: str
    parameters: tuple[tuple[str, float], ...] = ()
    enabled: bool = True

    def __post_init__(self):
        if (not isinstance(self.kind, str) or self.kind not in EFFECT_PARAMETERS
                or type(self.enabled) is not bool):
            raise ValueError('Unsupported audio effect.')
        allowed = EFFECT_PARAMETERS[self.kind]
        if not isinstance(self.parameters, tuple) or len(self.parameters) > len(allowed):
            raise ValueError('Invalid effect parameters.')
        seen = set()
        for pair in self.parameters:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError('Invalid effect parameter.')
            name, value = pair
            if not isinstance(name, str) or name not in allowed or name in seen:
                raise ValueError('Unknown or duplicate effect parameter.')
            number(value, *allowed[name], name)
            seen.add(name)

    @classmethod
    def from_dict(cls, value):
        value = _strict(value, ('kind', 'parameters', 'enabled'), 'effect')
        params = value.get('parameters', ())
        if ('kind' not in value or not isinstance(params, (list, tuple))
                or any(not isinstance(pair, (list, tuple)) or len(pair) != 2
                       for pair in params)):
            raise ValueError('An effect needs a kind and a list of parameter pairs.')
        return cls(value['kind'], tuple(tuple(p) for p in params), value.get('enabled', True))


def master_chain(effects):
    """Master processing must retain the already measured programme timeline."""
    if (not isinstance(effects, tuple) or len(effects) > 16
            or not all(isinstance(effect, Effect) for effect in effects)):
        raise ValueError('Choose at most sixteen typed master effects.')
    if any(effect.enabled and effect.kind in ('tempo', 'pitch') for effect in effects):
        raise ValueError('Tempo and pitch belong on roles before timing is measured; bypass them on the master.')
    return effects


@dataclass(frozen=True)
class Role:
    name: str
    voice: str = 'sapi5:default'
    language: str = 'en'
    pan: float = 0.0
    rate: int = 0
    pitch: int = 0
    volume: float = 1.0
    effects: tuple[Effect, ...] = ()
    stem_layout: str = 'stereo'

    def __post_init__(self):
        text(self.name, 'Role name', 80)
        if any(c in self.name for c in '\n\r:[]'):
            raise ValueError('Role name cannot contain brackets, a colon or line break.')
        text(self.voice, 'Voice', 2048)
        text(self.language, 'Language', 80)
        number(self.pan, -1, 1, 'Pan')
        if type(self.stem_layout) is not str or self.stem_layout not in ('mono', 'stereo'):
            raise ValueError('Role stem layout must be mono or stereo.')
        if type(self.rate) is not int or type(self.pitch) is not int:
            raise ValueError('Speech rate and pitch must be integers.')
        number(self.rate, -10, 10, 'Speech rate')
        number(self.pitch, -10, 10, 'Speech pitch')
        number(self.volume, 0, 1, 'Speech volume')
        if not isinstance(self.effects, tuple) or len(self.effects) > 16 or not all(isinstance(e, Effect) for e in self.effects):
            raise ValueError('Invalid or excessive effects chain.')

    @classmethod
    def from_dict(cls, value):
        value = _strict(value, ('name', 'voice', 'language', 'pan', 'rate', 'pitch', 'volume', 'effects', 'stem_layout'), 'role')
        return cls(**{**value, 'effects': tuple(Effect.from_dict(e) for e in value.get('effects', ()))})


@dataclass(frozen=True)
class Delivery:
    """Playback and rendering directions for one structured dialogue line."""
    profile: str = 'statement'
    tempo: float | None = None
    pitch: float | None = None
    gain: float | None = None
    pause_after: float | None = None

    def __post_init__(self):
        if not isinstance(self.profile, str) or self.profile not in DELIVERY_PROFILES:
            raise ValueError('Choose a supported dialogue delivery profile.')
        for name, bounds in DELIVERY_BOUNDS.items():
            value = getattr(self, name)
            if value is not None:
                number(value, *bounds, name.replace('_', ' ').capitalize())

    def settings(self):
        defaults = DELIVERY_PROFILES[self.profile]
        return tuple(default if (value := getattr(self, name)) is None else value
                     for name, default in zip(DELIVERY_BOUNDS, defaults, strict=True))

    @classmethod
    def from_dict(cls, value):
        return cls(**_strict(value, ('profile', *DELIVERY_BOUNDS), 'dialogue delivery'))


DELIVERY_BOUNDS = {'tempo': (.25, 4), 'pitch': (-12, 12), 'gain': (0, 2), 'pause_after': (0, 60)}
DELIVERY_PROFILES = {
    'statement': (1.0, 0.0, 1.0, 0.0),
    'question': (.98, .65, 1.0, .16),
    'exclamation': (1.06, 1.25, 1.08, .12),
    'dry': (1.02, -.55, .90, .23),
    'ironic': (.94, -.35, .94, .20),
}


@dataclass(frozen=True)
class Line:
    id: str
    role: str
    text: str
    literal: bool = False
    source_start: int | None = None
    source_end: int | None = None
    selected_take: str | None = None
    delivery: Delivery | None = None
    language: str | None = None

    def __post_init__(self):
        identity(self.id)
        text(self.role, 'Line role', 80)
        if type(self.literal) is not bool:
            raise ValueError('Literal narration selection must be a boolean.')
        text(self.text, 'Line text', 100000, empty=self.literal)
        if self.literal:
            if (type(self.source_start) is not int or type(self.source_end) is not int
                    or self.source_start < 0 or self.source_end < self.source_start
                    or self.source_end - self.source_start != len(self.text)):
                raise ValueError('Literal narration requires an exact source span.')
        elif self.source_start is not None or self.source_end is not None:
            raise ValueError('Source spans belong only to literal narration lines.')
        if self.selected_take is not None:
            if self.literal:
                raise ValueError('Selected takes require a structured dialogue line.')
            Sound(self.id, self.selected_take)
            if not self.selected_take.casefold().endswith('.wav'):
                raise ValueError('A selected take must be a retained local WAV.')
        if self.delivery is not None and (self.literal or type(self.delivery) is not Delivery):
            raise ValueError('Dialogue delivery applies to structured spoken lines.')
        if self.language is not None:
            if self.literal:
                raise ValueError('A line language override requires structured dialogue.')
            speech_language(text(self.language, 'Dialogue language', 80))


@dataclass(frozen=True)
class Pause:
    id: str
    seconds: float

    def __post_init__(self):
        identity(self.id)
        number(self.seconds, 0.001, 86400, 'Pause duration')


@dataclass(frozen=True)
class Sound:
    id: str
    asset: str
    gain: float = 1.0
    pan: float = 0.0

    def __post_init__(self):
        identity(self.id)
        text(self.asset, 'Sound asset', 240)
        filename_component(self.asset)
        if self.asset in ('.', '..') or any(c in self.asset for c in '/\\:\x00\n\r') or self.asset.startswith('.'):
            raise ValueError('Sound asset must be a filename inside the project assets directory.')
        number(self.gain, 0, 2, 'Sound gain')
        number(self.pan, -1, 1, 'Sound pan')


CLIP_TRACKS = ('sfx', 'ambience', 'music', 'microphone')
MAX_SCENE_CLIPS = 32
MAX_CLIP_SECONDS = 31536000


@dataclass(frozen=True)
class Clip:
    """A retained local PCM asset positioned independently of spoken events."""
    id: str
    asset: str
    start: float = 0.0
    gain_db: float = 0.0
    pan: float = 0.0
    track: str = 'sfx'
    trim_start: float = 0.0
    duration: float | None = None
    fade_in: float = 0.0
    fade_out: float = 0.0
    title: str = ''

    def __post_init__(self):
        # Share the existing portable filename boundary; no external path.
        Sound(self.id, self.asset)
        number(self.start, 0, MAX_CLIP_SECONDS, 'Clip start')
        number(self.trim_start, 0, MAX_CLIP_SECONDS, 'Clip trim start')
        if self.duration is not None:
            number(self.duration, 0.000001, MAX_CLIP_SECONDS, 'Clip duration')
        number(self.gain_db, -60, 12, 'Clip gain in dB')
        number(self.pan, -1, 1, 'Clip pan')
        number(self.fade_in, 0, MAX_CLIP_SECONDS, 'Clip fade in')
        number(self.fade_out, 0, MAX_CLIP_SECONDS, 'Clip fade out')
        # A decimal boundary such as 0.1 + 0.2 == 0.3 can round one ULP up.
        # The PCM window still enforces the exact sample-grid fade bounds.
        if (self.duration is not None
                and self.fade_in + self.fade_out > math.nextafter(self.duration, math.inf)):
            raise ValueError('Clip fades cannot overlap or exceed the selected duration.')
        if self.track not in CLIP_TRACKS:
            raise ValueError('Choose a sound-effects, ambience, music or microphone track.')
        text(self.title, 'Clip title', 500, empty=True)
        # Both values are emitted into a single structured script directive.
        for value, label in ((self.asset, 'Clip asset'), (self.title, 'Clip title')):
            if value and value.splitlines() != [value]:
                raise ValueError(f'{label} must fit on one script line.')
        try:
            self.title.encode('utf-8')
        except UnicodeError as exc:
            raise ValueError('Clip title must contain valid Unicode characters.') from exc


MUSIC_GENRES = ('ambient', 'cinematic', 'classical', 'electronic')
MUSIC_INSTRUMENTS = ('piano', 'strings', 'organ', 'brass', 'woodwind', 'mallet', 'synth')
MUSIC_KEYS = ('C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B')
MUSIC_METERS = ('3/4', '4/4', '6/8')


@dataclass(frozen=True)
class MusicDirection:
    """Explicit compositional choices, never executable prompt/filter text."""
    genre: str = 'cinematic'
    instrumentation: str = 'piano'
    key: str = 'C'
    mode: str = 'major'
    meter: str = '4/4'
    intensity: float = 0.5
    fade_in: float = 0.0
    fade_out: float = 0.0

    def __post_init__(self):
        if self.genre not in MUSIC_GENRES or self.instrumentation not in MUSIC_INSTRUMENTS:
            raise ValueError('Choose a supported composition preset and instrument family.')
        if self.key not in MUSIC_KEYS or self.mode not in ('major', 'minor') or self.meter not in MUSIC_METERS:
            raise ValueError('Choose a supported key, major/minor mode and 3/4, 4/4 or 6/8 meter.')
        number(self.intensity, 0, 1, 'Music intensity')
        number(self.fade_in, 0, 60, 'Music fade-in seconds')
        number(self.fade_out, 0, 60, 'Music fade-out seconds')

    @property
    def quarter_beats(self):
        numerator, denominator = (int(value) for value in self.meter.split('/'))
        return numerator * 4 / denominator

    @classmethod
    def from_dict(cls, value):
        fields = ('genre', 'instrumentation', 'key', 'mode', 'meter', 'intensity', 'fade_in', 'fade_out')
        value = _strict(value, fields, 'music direction')
        if set(value) != set(fields):
            raise ValueError('A saved music direction must contain every declared choice.')
        return cls(**value)



@dataclass(frozen=True)
class MusicCue:
    mood: str = 'calm'
    tempo: int = 90
    gain: float = 0.15
    seed: int = 0
    engine: str = 'procedural'
    model_manifest: str | None = None
    direction: MusicDirection | None = None
    description: str = ''

    def __post_init__(self):
        if self.direction is not None and not isinstance(self.direction, MusicDirection):
            raise ValueError('Choose validated music directions.')
        text(self.mood, 'Music mood', 80)
        if self.mood not in ('calm', 'suspense', 'bright', 'sad', 'neutral', 'energetic', 'dark'):
            raise ValueError('Choose a supported music mood: calm, suspense, bright, sad, neutral, energetic or dark.')
        if type(self.tempo) is not int or type(self.seed) is not int:
            raise ValueError('Music tempo and seed must be integers.')
        number(self.tempo, 30, 240, 'Music tempo')
        number(self.seed, 0, 2147483647, 'Music seed')
        number(self.gain, 0, 0.8, 'Music gain')
        if self.engine not in ('procedural', 'musicgen', 'fluidsynth', 'ace-step'):
            raise ValueError('Choose procedural, or an explicitly reviewed MusicGen, ACE-Step or FluidSynth installation.')
        text(self.description, 'Music description', 8000, empty=True)
        if self.description and self.description.splitlines() != [self.description]:
            raise ValueError('A music description must fit on one script line.')
        if self.description and self.engine not in ('musicgen', 'ace-step'):
            raise ValueError('Choose a local neural music engine to use a text description.')
        if self.model_manifest is not None:
            text(self.model_manifest, 'Model manifest', 1024)
            path = PurePosixPath(self.model_manifest)
            if path.is_absolute() or any(c in self.model_manifest for c in '\\:\n\r') or any(p in ('', '.', '..') for p in self.model_manifest.split('/')):
                raise ValueError('Model manifest must be a relative path under the project models directory.')
        if self.engine != 'procedural' and self.model_manifest is None:
            raise ValueError('The selected music engine needs an explicitly reviewed local asset manifest.')
        if self.engine == 'procedural' and self.model_manifest is not None:
            raise ValueError('Procedural music does not use an installed asset manifest.')

    def to_dict(self):
        value = asdict(self)
        if self.direction is None:
            value.pop('direction')
        if not self.description:
            value.pop('description')
        return value


@dataclass(frozen=True)
class Scene:
    id: str
    title: str
    events: tuple[Line | Pause | Sound, ...]
    music: MusicCue | None = None
    clips: tuple[Clip, ...] = ()
    minimum_duration: float = 0.0

    def __post_init__(self):
        identity(self.id)
        text(self.title, 'Scene title', 500)
        if not isinstance(self.events, tuple) or len(self.events) > 100000:
            raise ValueError('Split very large scenes into chapters.')
        number(self.minimum_duration, 0, MAX_CLIP_SECONDS, 'Scene minimum duration')
        if (not isinstance(self.clips, tuple) or len(self.clips) > MAX_SCENE_CLIPS
                or not all(isinstance(clip, Clip) for clip in self.clips)):
            raise ValueError('A scene supports at most thirty-two typed clips.')
        if not self.events and not self.clips and self.minimum_duration <= 0:
            raise ValueError('A scene needs spoken events, clips or an explicit duration.')
        if not all(isinstance(e, (Line, Pause, Sound)) for e in self.events):
            raise ValueError('Unknown scene event.')
        if len({e.id for e in (*self.events, *self.clips)}) != len(self.events) + len(self.clips):
            raise ValueError('Duplicate scene event or clip identity.')
        if self.music is not None and not isinstance(self.music, MusicCue):
            raise ValueError('Invalid music cue.')


MAX_MARKERS = 1024
MAX_MARKER_LABEL = 256


@dataclass(frozen=True)
class Marker:
    """A scene-relative position and label for navigation."""
    id: str
    scene_id: str
    position: float
    label: str

    def __post_init__(self):
        identity(self.id)
        identity(self.scene_id)
        number(self.position, 0, MAX_CLIP_SECONDS, 'Marker position')
        text(self.label, 'Marker label', MAX_MARKER_LABEL)
        if any(character in self.label for character in '\r\n\x85\u2028\u2029'):
            raise ValueError('A marker label must fit on one line.')

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or set(value) != {'id', 'scene_id', 'position', 'label'}:
            raise ValueError('A marker requires exactly its identity, scene, position and label.')
        return cls(**value)


@dataclass(frozen=True)
class ProductionPlan:
    title: str
    original_script: str
    roles: tuple[Role, ...]
    scenes: tuple[Scene, ...]
    output_format: str = 'wav'
    sample_rate: int = 48000
    export_stems: bool = True
    disk_budget_bytes: int = 32 * 1024 ** 3
    schema_version: int = SCHEMA
    input_kind: str = 'script'
    master_effects: tuple[Effect, ...] = ()
    master_mix: float = 1.0
    markers: tuple[Marker, ...] = ()
    audio_schema_version: int | None = None

    def __post_init__(self):
        text(self.title, 'Project title', 500)
        if self.input_kind not in ('script', 'narration'):
            raise ValueError('Choose explicit script or literal narration input.')
        text(self.original_script, 'Original script', 16 * 1024 * 1024, empty=True,
             allow_formfeed=self.input_kind == 'narration')
        if type(self.schema_version) is not int or self.schema_version not in (1, 2, 3, 4):
            raise ValueError('Unsupported production project version.')
        if self.schema_version == 4:
            if (type(self.audio_schema_version) is not int
                    or self.audio_schema_version not in (1, 2, 3)
                    or self.input_kind != 'script'):
                raise ValueError('Scene markers require structured script and an explicit audio schema version.')
        elif self.markers or self.audio_schema_version is not None:
            raise ValueError('Marker fields cannot be hidden in a legacy production project.')
        if (not isinstance(self.markers, tuple) or len(self.markers) > MAX_MARKERS
                or not all(isinstance(marker, Marker) for marker in self.markers)):
            raise ValueError('Choose at most 1024 typed scene markers.')
        if len({marker.id for marker in self.markers}) != len(self.markers):
            raise ValueError('Marker identities must be unique across the project.')
        master_chain(self.master_effects)
        number(self.master_mix, 0, 1, 'Master dry/wet mix')
        if self.render_schema_version < 3 and (self.master_effects or self.master_mix != 1):
            raise ValueError('Master processing requires production project version three.')
        if not isinstance(self.roles, tuple) or not 1 <= len(self.roles) <= 64 or not all(isinstance(r, Role) for r in self.roles):
            raise ValueError('Choose one to sixty-four named roles.')
        if len({r.name for r in self.roles}) != len(self.roles):
            raise ValueError('Role names must be unique.')
        if not isinstance(self.scenes, tuple) or not self.scenes or len(self.scenes) > 100000 or not all(isinstance(s, Scene) for s in self.scenes):
            raise ValueError('A production needs scenes.')
        if len({s.id for s in self.scenes}) != len(self.scenes):
            raise ValueError('Scene identities must be unique.')
        if self.schema_version != 4 and any(scene.music and scene.music.direction for scene in self.scenes):
            raise ValueError('Music directions require production project version four.')
        if self.schema_version != 4 and any(scene.music and scene.music.description for scene in self.scenes):
            raise ValueError('Music descriptions require production project version four.')
        if self.render_schema_version == 1 and any(scene.clips or scene.minimum_duration for scene in self.scenes):
            raise ValueError('Clip editing requires production project version two.')
        if self.render_schema_version < 3 and any(isinstance(event, Line)
                                          and (event.selected_take is not None or event.delivery is not None
                                               or event.language is not None)
                                          for scene in self.scenes for event in scene.events):
            raise ValueError('Selected takes, line languages and dialogue delivery require production project version three.')
        if len({clip.id for scene in self.scenes for clip in scene.clips}) != sum(len(scene.clips) for scene in self.scenes):
            raise ValueError('Clip identities must be unique across the project.')
        seen_events = set()
        for scene in self.scenes:
            for event in scene.events:
                if event.id in seen_events:
                    raise ValueError('Event identities must be unique across the project.')
                seen_events.add(event.id)
        roles = {r.name for r in self.roles}
        if any(e.role not in roles for s in self.scenes for e in s.events if isinstance(e, Line)):
            raise ValueError('Every spoken line needs a declared role.')
        if self.input_kind == 'narration':
            source = self.original_script
            if len(self.scenes) != source.count('\f') + 1:
                raise ValueError('Literal narration must retain every source segment as one scene.')
            cursor = 0
            for scene in self.scenes:
                if scene.music is not None or scene.clips or scene.minimum_duration:
                    raise ValueError('Literal narration cannot contain parsed music, duration or clip directives.')
                segment_end = source.find('\f', cursor)
                if segment_end < 0:
                    segment_end = len(source)
                empty_segment = segment_end == cursor
                if empty_segment and len(scene.events) != 1:
                    raise ValueError('An empty source segment requires exactly one silent narration line.')
                for event in scene.events:
                    if not isinstance(event, Line) or not event.literal:
                        raise ValueError('Literal narration contains only source-bound text lines.')
                    start, end = event.source_start, event.source_end
                    if (start != cursor or end > segment_end
                            or (start == end and not empty_segment)
                            or source[start:end] != event.text):
                        raise ValueError('Literal narration changed or omitted source text or segment boundaries.')
                    cursor = end
                if cursor != segment_end:
                    raise ValueError('Literal narration changed or omitted source text or segment boundaries.')
                if cursor < len(source):
                    cursor += 1
        elif any(event.literal for scene in self.scenes for event in scene.events if isinstance(event, Line)):
            raise ValueError('Literal narration lines require narration input mode.')
        if self.output_format not in FORMATS or type(self.sample_rate) is not int or self.sample_rate not in SAMPLE_RATES:
            raise ValueError('Unsupported audio output format or sample rate.')
        scene_ids = {scene.id for scene in self.scenes}
        for marker in self.markers:
            if marker.scene_id not in scene_ids:
                raise ValueError('Every marker must refer to a current scene identity.')
            if marker.position != round(marker.position * self.sample_rate) / self.sample_rate:
                raise ValueError('Marker positions must align exactly with the project sample grid.')
        if type(self.export_stems) is not bool or type(self.disk_budget_bytes) is not int or self.disk_budget_bytes < 1024 ** 2:
            raise ValueError('Invalid stem selection or disk budget.')

    @property
    def render_schema_version(self):
        return self.audio_schema_version if self.schema_version == 4 else self.schema_version

    @property
    def source_sha256(self):
        return hashlib.sha256(self.original_script.encode('utf-8')).hexdigest()

    @property
    def synthesis_roles(self):
        return frozenset(event.role for scene in self.scenes for event in scene.events
                         if isinstance(event, Line) and event.selected_take is None)

    def to_dict(self):
        data = asdict(self)
        # Preserve historical stereo saved-plan identities.
        for role in data['roles']:
            if role['stem_layout'] == 'stereo':
                role.pop('stem_layout')
        if self.schema_version < 4:
            data.pop('markers')
            data.pop('audio_schema_version')
        if self.render_schema_version < 3:
            # Existing v1/v2 plan bytes and content-cache keys are unchanged.
            data.pop('master_effects')
            data.pop('master_mix')
        for scene, original in zip(data['scenes'], self.scenes):
            if original.music is not None:
                scene['music'] = original.music.to_dict()
            if self.render_schema_version == 1:
                # Preserve all existing saved-plan/cache fingerprints verbatim.
                scene.pop('clips')
                scene.pop('minimum_duration')
            for event, obj in zip(scene['events'], original.events):
                event['kind'] = {Line: 'line', Pause: 'pause', Sound: 'sound'}[type(obj)]
                if isinstance(obj, Line) and obj.selected_take is None:
                    event.pop('selected_take')
                if isinstance(obj, Line) and obj.delivery is None:
                    event.pop('delivery')
                if isinstance(obj, Line) and obj.language is None:
                    event.pop('language')
        return data

    @classmethod
    def from_dict(cls, value):
        try:
            return cls._from_dict(value)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError('The production project has missing or invalid fields.') from exc

    @classmethod
    def _from_dict(cls, value):
        value = _strict(value, ('schema_version', 'title', 'original_script', 'roles', 'scenes',
            'output_format', 'sample_rate', 'export_stems', 'disk_budget_bytes', 'input_kind',
            'master_effects', 'master_mix', 'markers', 'audio_schema_version'), 'project')
        version = value.get('schema_version', 1)
        marker_fields = {'markers', 'audio_schema_version'}
        if type(version) is not int or version not in (1, 2, 3, 4):
            raise ValueError('Unsupported production project version.')
        if version == 4:
            if (not marker_fields <= value.keys() or type(value['markers']) not in (list, tuple)
                    or len(value['markers']) > MAX_MARKERS
                    or type(value['audio_schema_version']) is not int
                    or value['audio_schema_version'] not in (1, 2, 3)):
                raise ValueError('Version four requires bounded markers and an explicit audio schema version.')
            audio_version = value['audio_schema_version']
            markers = {'markers': tuple(Marker.from_dict(item) for item in value['markers'])}
        else:
            if marker_fields.intersection(value):
                raise ValueError('Marker fields cannot be hidden in a legacy production project.')
            audio_version, markers = version, {}
        master_fields = {'master_effects', 'master_mix'}
        if audio_version == 3:
            if (not master_fields <= value.keys() or type(value['master_effects']) not in (list, tuple)
                    or len(value['master_effects']) > 16):
                raise ValueError('Version three requires an explicit bounded master chain and dry/wet mix.')
        elif master_fields.intersection(value):
            raise ValueError('Master fields cannot be hidden in a legacy project version.')
        scenes = []
        for item in value['scenes']:
            fields = ('id', 'title', 'events', 'music') + (('clips', 'minimum_duration') if audio_version in (2, 3) else ())
            item = _strict(item, fields, 'scene')
            events = []
            for event in item['events']:
                if not isinstance(event, dict) or event.get('kind') not in ('line', 'pause', 'sound'):
                    raise ValueError('Unknown production event.')
                kind = event['kind']
                names, constructor = {'line': (('id', 'role', 'text', 'literal', 'source_start', 'source_end'), Line), 'pause': (('id', 'seconds'), Pause), 'sound': (('id', 'asset', 'gain', 'pan'), Sound)}[kind]
                if kind == 'line' and audio_version == 3:
                    names += ('selected_take', 'delivery', 'language')
                _strict(event, (*names, 'kind'), 'event')
                args = {k: v for k, v in event.items() if k != 'kind'}
                if args.get('delivery') is not None:
                    args['delivery'] = Delivery.from_dict(args['delivery'])
                events.append(constructor(**args))
            music = item.get('music')
            if music is not None:
                names = ('mood', 'tempo', 'gain', 'seed', 'engine', 'model_manifest')
                _strict(music, (*names, 'direction', 'description') if version == 4 else names, 'music cue')
                options = dict(music)
                if 'direction' in options:
                    options['direction'] = MusicDirection.from_dict(options['direction'])
                music = MusicCue(**options)
            clips = tuple(Clip(**_strict(clip, ('id', 'asset', 'start', 'gain_db', 'pan', 'track',
                'trim_start', 'duration', 'fade_in', 'fade_out', 'title'), 'clip')) for clip in item.get('clips', ()))
            scenes.append(Scene(item['id'], item['title'], tuple(events), music, clips,
                                item.get('minimum_duration', 0.0)))
        master = ({'master_effects': tuple(Effect.from_dict(item) for item in value['master_effects'])}
                  if audio_version == 3 else {})
        return cls(**{**value, **master, **markers,
                     'roles': tuple(Role.from_dict(r) for r in value['roles']), 'scenes': tuple(scenes)})

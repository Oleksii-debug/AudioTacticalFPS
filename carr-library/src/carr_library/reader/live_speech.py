"""Bounded source-range reading through the existing speech and player APIs.

The reader renders one utterance at a time. Offsets identify exact input text;
they are not synthesized word timings or quotation approval. The caller owns
playback and acknowledges a completed utterance before advancing its cursor.
"""
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from uuid import uuid4

from ..audio.engines import Voice, _request
from ..audio.ffmpeg import wav_info, _write_header
from ..audio.capture_types import AudioBudget
from ..audio.playback_processing import PlaybackControls, prepare_playback
from ..audio.jobs import (atomic_json, checked_directory, check_cancelled, file_identity, read_json,
                          regular_file, sha256_file, verified_reader)
from ..audio.production import plan_narration
from ..backup_files import optional_present
from ..ingest.writer_guard import exclusive_writer
from ..operations import ResourceBroker
from ..operations.admission import production_request
from .reading_state import ReadingLocation, ReadingState, _location, _now, _timestamp, _unique


FILENAME = 'reading-speech.json'
MAX_STATE_BYTES = 8 * 1024 ** 2
MAX_POSITIONS = 10000
MAX_TEXT_CHARACTERS = 2_000_000
MAX_UTTERANCE_CHARACTERS = 1200
MODES = ('selection', 'cursor', 'word', 'line', 'sentence', 'paragraph', 'page')
PAUSE_FIELDS = ('sentence_pause_ms', 'paragraph_pause_ms', 'section_pause_ms')
MAX_PAUSE_MS = 30000


def text_hash(value):
    return sha256(value.encode('utf-8')).hexdigest()


def _text(value):
    if (not isinstance(value, str) or not value.strip() or '\x00' in value
            or len(value) > MAX_TEXT_CHARACTERS):
        raise ValueError('Choose a nonempty reading section of at most two million characters.')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Reading requires valid Unicode text.') from exc
    return value


@dataclass(frozen=True)
class SpeechSelection:
    start: int
    end: int


def select_range(text, mode, *, cursor=0, selection=None):
    """Resolve a finite reading command without changing the source text."""
    _text(text)
    if mode not in MODES or type(cursor) is not int or not 0 <= cursor <= len(text):
        raise ValueError('Choose a supported reading command and a cursor within the text.')
    if mode == 'page':
        start, end = 0, len(text)
    elif mode == 'selection':
        if (not isinstance(selection, (tuple, list)) or len(selection) != 2
                or any(type(value) is not int for value in selection)
                or not 0 <= selection[0] < selection[1] <= len(text)):
            raise ValueError('Select a nonempty range of text before reading the selection.')
        start, end = selection
    elif mode == 'cursor':
        start, end = cursor, len(text)
    else:
        # Sentence boundaries are an explicit punctuation-based navigation aid,
        # not a linguistic claim for abbreviations or every supported language.
        patterns = {'word': r'\S+', 'line': r'[^\r\n]+',
                    'sentence': r'[^.!?。！？\n]+(?:[.!?。！？]+|(?=\n|$))',
                    'paragraph': r'(?s).+?(?=\r?\n[ \t]*\r?\n|\Z)'}
        point = min(cursor, len(text) - 1)
        found = None
        for match in re.finditer(patterns[mode], text):
            if match.end() > point:
                found = match
                break
        if found is None:
            raise ValueError('There is no readable unit at this cursor.')
        start, end = found.span()
    if not text[start:end].strip():
        raise ValueError('The selected range contains no text to speak.')
    return SpeechSelection(start, end)


def next_utterance(text, start, end, *, maximum=MAX_UTTERANCE_CHARACTERS, section_breaks=False):
    """Return an exact bounded slice, preferring punctuation then whitespace."""
    if (type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(text)
            or type(maximum) is not int or not 32 <= maximum <= MAX_UTTERANCE_CHARACTERS):
        raise ValueError('Invalid bounded speech range.')
    while start < end and text[start].isspace():
        start += 1
    if start == end:
        return None
    stop = min(end, start + maximum)
    pattern = (r"""[.!?]+["'”’»)\]]*(?=\s|$)|[。！？]+["'”’»)\]]*|\r\n?|\n|\f""" if section_breaks
               else r'[.!?。！？]+(?=\s|$)|\n')
    candidates = list(re.finditer(pattern, text[start:stop]))
    if candidates:
        stop = start + candidates[0].end()
    elif stop < end:
        spaces = list(re.finditer(r'\s+', text[start:stop]))
        if spaces and spaces[-1].start() > 0:
            stop = start + spaces[-1].start()
    while stop > start and text[stop - 1].isspace():
        stop -= 1
    return SpeechSelection(start, stop)


def reading_pause(text, selected, end, settings, *, following_section=False,
                  cancelled=lambda: False):
    """Choose one explicit separator; never add sentence and paragraph pauses.

    A paragraph is at least two logical line breaks. A section is a form feed
    or at least three logical line breaks, or the next selected book location.
    These are source separators, not inferred linguistic/structural semantics.
    No pause is added at the end of a standalone selection.
    """
    check_cancelled(cancelled)
    after, breaks, section = selected.end, 0, False
    while after < end and text[after].isspace():
        if (after - selected.end) % 4096 == 0:
            check_cancelled(cancelled)
        char = text[after]
        if char == '\f':
            section = True
        if char == '\r':
            breaks += 1
            if after + 1 < end and text[after + 1] == '\n':
                after += 1
        elif char == '\n':
            breaks += 1
        after += 1
    check_cancelled(cancelled)
    if after == end:
        kind = 'section' if following_section else None
    elif section or breaks >= 3:
        kind = 'section'
    elif breaks >= 2:
        kind = 'paragraph'
    elif re.search(r"""[.!?。！？]["'”’»)\]]*$""", text[selected.start:selected.end]):
        kind = 'sentence'
    else:
        kind = None
    return kind, 0 if kind is None else getattr(settings, kind + '_pause_ms')


def _append_pause(source, output, milliseconds, *, maximum_bytes, cancelled):
    """Copy validated PCM16 unchanged and append exact rounded silence frames."""
    if type(milliseconds) is not int or not 1 <= milliseconds <= MAX_PAUSE_MS:
        raise ValueError('Choose an integer pause from 1 to 30000 milliseconds.')
    check_cancelled(cancelled)
    identity = file_identity(regular_file(source))
    info = wav_info(source)
    pause_frames = (info.rate * milliseconds + 500) // 1000
    frames = info.frames + pause_frames
    data_bytes = frames * info.channels * 2
    header_bytes = 44 if data_bytes + 36 <= 0xffffffff else 80
    # The immutable voice input and the complete derivative coexist. Refuse
    # before opening another file if either the lease or selected budget loses.
    if os.stat(source).st_size + header_bytes + data_bytes > maximum_bytes:
        raise ValueError('Reading pause PCM exceeds the selected temporary audio allowance.')
    output = Path(output)
    checked_directory(output.parent)
    created = False
    try:
        with verified_reader(source, expected_identity=identity) as original:
            with output.open('xb') as target:
                created = True
                _write_header(target, frames, info.rate, info.channels)
                original.seek(info.data_offset)
                remaining = info.data_size
                while remaining:
                    check_cancelled(cancelled)
                    block = original.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError('The voice PCM was truncated while adding its reading pause.')
                    target.write(block)
                    remaining -= len(block)
                remaining, zero = pause_frames * info.channels * 2, b'\0' * (1024 * 1024)
                while remaining:
                    check_cancelled(cancelled)
                    count = min(len(zero), remaining)
                    target.write(zero[:count])
                    remaining -= count
                target.flush()
                os.fsync(target.fileno())
        check_cancelled(cancelled)
        result = wav_info(output)
        if (result.rate, result.channels, result.frames) != (info.rate, info.channels, frames):
            raise ValueError('The measured reading pause does not match the requested PCM frames.')
        check_cancelled(cancelled)
        return pause_frames
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class SpeechSettings:
    voice: str
    language: str
    rate: float = 0
    pitch: float = 0
    volume: float = .8
    sentence_pause_ms: int = field(default=0, kw_only=True)
    paragraph_pause_ms: int = field(default=0, kw_only=True)
    section_pause_ms: int = field(default=0, kw_only=True)

    def __post_init__(self):
        if (not isinstance(self.voice, str) or ':' not in self.voice or len(self.voice) > 2048
                or any(ord(char) < 32 for char in self.voice)):
            raise ValueError('Explicitly choose an enumerated local voice.')
        _request('Selected reading text', self.language, self.rate, self.pitch, self.volume)
        for name in PAUSE_FIELDS:
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= MAX_PAUSE_MS:
                raise ValueError('Reading pauses must be whole milliseconds from 0 to 30000.')

    @property
    def has_pauses(self):
        return any(getattr(self, name) for name in PAUSE_FIELDS)

    def voice_options(self):
        # Keep the actual five-field engine request exact, including zero pacing.
        return dict(voice=self.voice, language=self.language, rate=self.rate,
                    pitch=self.pitch, volume=self.volume)

    def to_dict(self):
        value = self.voice_options()
        value.update((name, getattr(self, name)) for name in PAUSE_FIELDS if getattr(self, name))
        return value

    def check_voice(self, voice):
        if type(voice) is not Voice or voice.id != self.voice or not voice.available:
            raise ValueError('The selected local voice is unavailable; refresh and choose it explicitly.')
        for control, value, default in (('rate', self.rate, 0), ('pitch', self.pitch, 0),
                                        ('volume', self.volume, 1)):
            if control not in voice.controls and value != default:
                raise ValueError('The selected voice does not support ' + control + '.')



MAX_FAVORITE_VOICES = 256
MAX_LANGUAGE_DEFAULTS = 64


def _language_key(value):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,8})*', value):
        raise ValueError('Use an explicit language code for a saved voice default.')
    if len(value) > 80:
        raise ValueError('The language code is too long.')
    return value.replace('_', '-').lower()


def _voice_signature(voice):
    if type(voice) is not Voice or not voice.available:
        raise ValueError('Choose a currently available local voice.')
    SpeechSettings(voice.id, 'en')
    return text_hash(json.dumps(dict(id=voice.id, engine=voice.engine, revision=voice.revision,
                                    languages=voice.languages, controls=voice.controls),
                                sort_keys=True, ensure_ascii=False))


@dataclass(frozen=True)
class VoicePreferences:
    """Explicit local choices; restoring them never opens an engine or plays audio."""
    favorites: tuple[str, ...] = ()
    defaults: tuple[tuple[str, str, str], ...] = ()

    def __post_init__(self):
        if type(self.favorites) is not tuple or len(self.favorites) > MAX_FAVORITE_VOICES:
            raise ValueError('Choose at most 256 favorite local voices.')
        for voice in self.favorites:
            SpeechSettings(voice, 'en')
        if len(set(self.favorites)) != len(self.favorites):
            raise ValueError('Favorite voices must be unique.')
        if type(self.defaults) is not tuple or len(self.defaults) > MAX_LANGUAGE_DEFAULTS:
            raise ValueError('Choose at most 64 explicit language defaults.')
        languages = set()
        for row in self.defaults:
            if type(row) is not tuple or len(row) != 3:
                raise ValueError('Invalid saved language voice.')
            language, voice, signature = row
            if _language_key(language) != language or language in languages:
                raise ValueError('Saved language defaults must be canonical and unique.')
            SpeechSettings(voice, language)
            if type(signature) is not str or not re.fullmatch('[0-9a-f]{64}', signature):
                raise ValueError('A saved voice default needs its reviewed voice identity.')
            languages.add(language)

    def to_dict(self):
        return {'favorites': list(self.favorites),
                'defaults': [dict(language=language, voice=voice, signature=signature)
                             for language, voice, signature in self.defaults]}

    @classmethod
    def from_dict(cls, value):
        if (type(value) is not dict or set(value) != {'favorites', 'defaults'}
                or type(value['favorites']) is not list or type(value['defaults']) is not list):
            raise ValueError('Invalid saved local voice preferences.')
        rows = []
        for row in value['defaults']:
            if type(row) is not dict or set(row) != {'language', 'voice', 'signature'}:
                raise ValueError('Invalid saved language default.')
            rows.append((row['language'], row['voice'], row['signature']))
        return cls(tuple(value['favorites']), tuple(rows))

    def favorite(self, voice, enabled=True):
        SpeechSettings(voice, 'en')
        if type(enabled) is not bool:
            raise ValueError('Favorite selection must be explicit.')
        values = tuple(item for item in self.favorites if item != voice)
        return replace(self, favorites=(*values, voice) if enabled else values)

    def for_language(self, language, voice):
        language = _language_key(language)
        rows = tuple(row for row in self.defaults if row[0] != language)
        if voice is None:
            return replace(self, defaults=rows)
        signature = _voice_signature(voice)
        # This is a choice among the current voice's declared languages, not a
        # request to install or substitute another engine.
        if not any(_language_key(item).split('-')[0] == language.split('-')[0]
                   for item in voice.languages):
            raise ValueError('The selected voice does not declare this language.')
        return replace(self, defaults=(*rows, (language, voice.id, signature)))

    def selected(self, language, voices):
        language = _language_key(language)
        row = next((row for row in self.defaults if row[0] == language), None)
        if row is None:
            return None
        matches = [voice for voice in voices if type(voice) is Voice and voice.id == row[1]]
        if len(matches) != 1 or not matches[0].available:
            return None
        return matches[0] if _voice_signature(matches[0]) == row[2] else None


def _key(digest, location):
    # A long book has one resume position, not one row for every page. The
    # complete location/digest remain in that row and must match on load.
    identity = ({'workspace': location.workspace, 'edition': location.edition}
                if location is not None else {'text_sha256': digest, 'location': None})
    return text_hash(json.dumps(identity, sort_keys=True, ensure_ascii=False))


def decode_positions(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_STATE_BYTES:
        raise ValueError('Live reading state is empty or exceeds its byte budget.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid number.')))
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('Live reading state must be bounded UTF-8 JSON.') from exc
    if type(value) is not dict:
        raise ValueError('Unsupported live reading state.')
    version = value.get('schema')
    expected = ({'schema', 'positions'} if version == 'carr-live-reading/1'
                else {'schema', 'positions', 'voice_preferences'}
                if version == 'carr-live-reading/2' else set())
    if (not expected or set(value) != expected or type(value['positions']) is not list
            or len(value['positions']) > MAX_POSITIONS):
        raise ValueError('Unsupported live reading state.')
    if version == 'carr-live-reading/2':
        VoicePreferences.from_dict(value['voice_preferences'])
    rows = {}
    for row in value['positions']:
        if (type(row) is not dict or set(row) != {'key', 'text_sha256', 'characters', 'cursor',
                                                 'location', 'settings', 'updated_at'}
                or not isinstance(row['text_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', row['text_sha256'])
                or type(row['characters']) is not int or not 1 <= row['characters'] <= MAX_TEXT_CHARACTERS
                or type(row['cursor']) is not int or not 0 <= row['cursor'] <= row['characters']
                or type(row['settings']) is not dict
                or not {'voice', 'language', 'rate', 'pitch', 'volume'} <= set(row['settings'])
                or set(row['settings']) - {'voice', 'language', 'rate', 'pitch', 'volume', *PAUSE_FIELDS}):
            raise ValueError('Invalid live reading position.')
        location = None if row['location'] is None else _location(row['location'])
        SpeechSettings(**row['settings'])
        _timestamp(row['updated_at'])
        if (row['key'] != _key(row['text_sha256'], location) or row['key'] in rows
                or location is not None and row['text_sha256'] != location.text_sha256):
            raise ValueError('The live reading position does not match its exact source.')
        rows[row['key']] = dict(row)
    return rows


def saved_locations(raw):
    return tuple(_location(row['location']) for row in decode_positions(raw).values()
                 if row['location'] is not None)


class SpeechPositionStore:
    """Reuse the existing application writer and atomic JSON publisher."""
    def __init__(self, root):
        self.root = checked_directory(root)
        self.path = self.root / FILENAME

    def _value(self):
        if not optional_present(self.path):
            return {'schema': 'carr-live-reading/1', 'positions': []}
        value = read_json(self.path, limit=MAX_STATE_BYTES)
        decode_positions(json.dumps(value, ensure_ascii=False).encode('utf-8'))
        return value

    def _read(self):
        return decode_positions(json.dumps(self._value(), ensure_ascii=False).encode('utf-8'))

    def preferences(self):
        value = self._value()
        return (VoicePreferences.from_dict(value['voice_preferences'])
                if value['schema'] == 'carr-live-reading/2' else VoicePreferences())

    def save_preferences(self, preferences, *, expected=None, guard=lambda: None):
        if type(preferences) is not VoicePreferences:
            raise ValueError('Validated local voice preferences are required.')
        if expected is not None and type(expected) is not VoicePreferences:
            raise ValueError('A validated previous voice preference is required.')
        with exclusive_writer(self.root):
            guard()
            value = self._value()
            current = (VoicePreferences.from_dict(value['voice_preferences'])
                       if value['schema'] == 'carr-live-reading/2' else VoicePreferences())
            if expected is not None and current != expected:
                raise ValueError('Local voice preferences changed. Refresh before saving.')
            updated = {'schema': 'carr-live-reading/2', 'positions': value['positions'],
                       'voice_preferences': preferences.to_dict()}
            decode_positions(json.dumps(updated, ensure_ascii=False).encode('utf-8'))
            guard()
            atomic_json(self.path, updated)
        return preferences

    def load(self, text, location=None):
        _text(text)
        if location is not None and type(location) is not ReadingLocation:
            raise ValueError('A validated source location is required.')
        digest = text_hash(text)
        row = self._read().get(_key(digest, location))
        expected = asdict(location) if location is not None else None
        if row is not None and row['text_sha256'] == digest and row['location'] == expected:
            return row
        return None

    def remember(self, text, cursor, settings, location=None, *, guard=lambda: None):
        _text(text)
        if type(settings) is not SpeechSettings:
            raise ValueError('Validated local speech settings are required.')
        if location is not None and type(location) is not ReadingLocation:
            raise ValueError('A validated source location is required.')
        digest = text_hash(text)
        row = dict(key=_key(digest, location), text_sha256=digest, characters=len(text), cursor=cursor,
                   location=asdict(location) if location is not None else None,
                   settings=settings.to_dict(), updated_at=_now())
        decode_positions(json.dumps({'schema': 'carr-live-reading/1', 'positions': [row]}).encode())
        with exclusive_writer(self.root):
            guard()
            previous = self._value()
            rows = decode_positions(json.dumps(previous, ensure_ascii=False).encode('utf-8'))
            rows[row['key']] = row
            value = {'schema': previous['schema'], 'positions': list(rows.values())}
            if previous['schema'] == 'carr-live-reading/2':
                value['voice_preferences'] = previous['voice_preferences']
            decode_positions(json.dumps(value, ensure_ascii=False).encode('utf-8'))
            guard()
            atomic_json(self.path, value)
        return row


@dataclass(frozen=True)
class RenderedUtterance:
    selection: SpeechSelection
    path: Path
    sha256: str
    frames: int
    sample_rate: int
    text_sha256: str
    identity: tuple
    pause_frames: int = 0
    pause_kind: str | None = None

    @property
    def speech_frames(self):
        return self.frames - self.pause_frames


class SpeechSession:
    """One selected source, voice and bounded in-flight utterance.

    Heavy work stays on a caller-owned worker. Cancellation settles the shared
    engine process family before this method returns and releases its lease.
    Temporary PCM is retained until the caller stops playback and releases it.
    """
    def __init__(self, root, text, settings, selection, *, registry=None, guard=lambda: None,
                 location=None, broker=None, temporary_parent=None, validate_source=lambda: None,
                 playback_controls=None, playback_budget=None, ffmpeg=None, following_section=False,
                 remember_position=True):
        self.root, self.text = checked_directory(root), _text(text)
        if type(settings) is not SpeechSettings or type(selection) is not SpeechSelection:
            raise ValueError('A selected source range and speech settings are required.')
        if not 0 <= selection.start < selection.end <= len(text):
            raise ValueError('The speech range is outside its source.')
        self.settings, self.selection, self.guard, self.location = settings, selection, guard, location
        self.validate_source = validate_source
        if type(remember_position) is not bool or not remember_position and location is not None:
            raise ValueError('Ephemeral reading cannot inherit a saved book location.')
        self.remember_position = remember_position
        if location is not None and (type(location) is not ReadingLocation or location.text_sha256 != text_hash(text)):
            raise ValueError('The selected speech text does not match its immutable source location.')
        self.playback_controls = PlaybackControls() if playback_controls is None else playback_controls
        self.playback_budget = AudioBudget() if playback_budget is None else playback_budget
        if type(self.playback_controls) is not PlaybackControls or type(self.playback_budget) is not AudioBudget:
            raise TypeError('Choose typed independent playback controls and a bounded audio allowance.')
        if type(following_section) is not bool:
            raise ValueError('The next book source location must be explicit.')
        self.following_section = following_section
        self.ffmpeg = ffmpeg
        self.registry = registry
        self.broker = broker
        self.cancel = threading.Event()
        self._lock = threading.Lock()
        self._temporary = tempfile.TemporaryDirectory(prefix='carr-live-reading-', dir=temporary_parent)
        self.directory = Path(self._temporary.name).resolve()
        self.cursor, self.current, self.closed = selection.start, None, False
        self.identity = uuid4().hex
        self._voice_identity = None
        self._playback_reader = None
        self._prepared_playback = None
        self.invalid_audio = False

    def _check(self):
        self.guard()
        if self.closed or self.cancel.is_set():
            raise InterruptedError('Live reading was stopped.')
        return False

    def render_next(self):
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('A speech utterance is already being prepared.')
        try:
            deadline = time.monotonic() + self.playback_budget.timeout if self.settings.has_pauses else None
            def checked():
                self._check()
                if deadline is not None and time.monotonic() >= deadline:
                    raise TimeoutError('Reading and pause preparation exceeded its selected time allowance.')
                return False
            check = checked if deadline is not None else self._check
            check()
            self.validate_source()
            if self.current is not None or self._prepared_playback is not None:
                raise RuntimeError('Stop and release the previous utterance before preparing the next one.')
            self.invalid_audio = False
            selected = next_utterance(self.text, self.cursor, self.selection.end,
                                      section_breaks=self.settings.has_pauses)
            if selected is None:
                self.cursor = self.selection.end
                return None
            if self.registry is None:
                from ..runtime_settings import configured_voice_registry
                self.registry = configured_voice_registry(self.root)
            voices = self.registry.voices(cancelled=check)
            voice = next((voice for voice in voices if voice.id == self.settings.voice), None)
            self.settings.check_voice(voice)
            identity = self.registry.cache_identity(self.settings.voice, cancelled=check)
            if self._voice_identity is not None and self._voice_identity != identity:
                raise ValueError('The selected voice/runtime changed. Start a new reviewed reading session.')
            self._voice_identity = identity
            if self.broker is None:
                self.broker = ResourceBroker.for_app(self.root, cancelled=check)
            value = self.text[selected.start:selected.end]
            plan = plan_narration(value, voice=self.settings.voice, language=self.settings.language)
            request = production_request(plan, self.directory, self.broker.limits)
            kind, pause_ms = (reading_pause(self.text, selected, self.selection.end, self.settings,
                following_section=self.following_section, cancelled=check)
                if self.settings.has_pauses else (None, 0))
            if pause_ms:
                # Two possible copies of maximum-rate stereo silence, on the
                # same declared disk as the current voice and assembly files.
                request = replace(request, disk_bytes=request.disk_bytes
                                  + 2 * ((192000 * pause_ms + 500) // 1000 * 4 + 80))
            path = self.directory / (uuid4().hex + '.wav')
            voice_path = path.with_name(path.stem + '-voice.wav') if pause_ms else path
            pause_frames = 0
            try:
                with self.broker.reserve(request, operation_id='reader:' + self.identity,
                                         cancelled=check) as lease:
                    def stopped():
                        check()
                        lease.checkpoint()
                        return False
                    self.registry.synthesize(value, voice_path, **self.settings.voice_options(), cancelled=stopped)
                    if pause_ms:
                        pause_frames = _append_pause(voice_path, path, pause_ms,
                            maximum_bytes=min(request.disk_bytes, self.playback_budget.max_output_bytes),
                            cancelled=stopped)
                        voice_path.unlink()
                    stopped()
                    payload_identity = file_identity(regular_file(path))
                    info = wav_info(path)
                    digest = sha256_file(path, cancelled=stopped, expected_identity=payload_identity)
                    if self.registry.cache_identity(self.settings.voice, cancelled=stopped) != identity:
                        raise ValueError('The selected voice/runtime changed while rendering.')
                    self.validate_source()
                    stopped()
                # Speech and processing acquire the same coordinator separately:
                # never wait for another CPU/memory lease while holding synthesis.
                if not self.playback_controls.original:
                    self._prepared_playback = prepare_playback(path, self.playback_controls,
                        library_root=self.root, budget=self.playback_budget, ffmpeg=self.ffmpeg,
                        broker=self.broker, cancelled=check, temporary_parent=self.directory)
                self.validate_source()
                check()
                self.current = RenderedUtterance(selected, path, digest, info.frames, info.rate,
                                                 text_hash(value), payload_identity, pause_frames,
                                                 kind if pause_frames else None)
                return self.current
            except BaseException:
                # This worker never opened a device; all processor children have
                # settled. Keep the cleanup owner if deleting private PCM fails.
                self._discard_prepared(validate=False)
                path.unlink(missing_ok=True)
                if voice_path != path:
                    voice_path.unlink(missing_ok=True)
                raise
        finally:
            self._lock.release()

    def pin_playback(self):
        """Validate on the worker and retain the exact immutable payload lease.

        On Windows the shared reader excludes writers/renames until playback
        has actually stopped. The caller must never release it merely because
        the native player was asked to stop. POSIX changes are detected when
        the reader is released, before acknowledging completed speech.
        """
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('Wait for the current speech operation before playing.')
        try:
            self._check()
            self.validate_source()
            excerpt = self.current
            if self.invalid_audio:
                raise ValueError('Prepared utterance validation failed. Stop and prepare it again.')
            if excerpt is None:
                raise ValueError('Prepare an utterance before playing it.')
            if self._playback_reader is not None:
                self._pin_prepared()
                return excerpt
            owner = verified_reader(excerpt.path, expected_identity=excerpt.identity)
            stream = owner.__enter__()
            try:
                digest = sha256()
                remaining = os.fstat(stream.fileno()).st_size
                while remaining:
                    self._check()
                    block = stream.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ValueError('The prepared utterance was truncated before playback.')
                    digest.update(block)
                    remaining -= len(block)
                if digest.hexdigest() != excerpt.sha256:
                    raise ValueError('The prepared utterance changed before playback. Stop and prepare it again.')
                self.validate_source()
                self._check()
            except BaseException:
                owner.__exit__(None, None, None)
                raise
            self._playback_reader = owner
            try:
                self._pin_prepared()
            except BaseException:
                self._unpin_playback()
                raise
            return excerpt
        finally:
            self._lock.release()

    def _pin_prepared(self):
        if self._prepared_playback is not None:
            self._prepared_playback.pin(cancelled=self._check)
            self._prepared_playback.ready()

    @property
    def playback_path(self):
        if self.current is None:
            raise ValueError('Prepare an utterance before playing it.')
        return (self.current.path if self._prepared_playback is None
                else self._prepared_playback.audio)

    @property
    def playback_duration(self):
        if self.current is None:
            raise ValueError('Prepare an utterance before inspecting playback.')
        return (self.current.frames / self.current.sample_rate if self._prepared_playback is None
                else self._prepared_playback.audio_duration)

    @property
    def source_time_accuracy(self):
        return ('sample_frames' if self._prepared_playback is None
                else self._prepared_playback.source_time_accuracy)

    def source_to_audio(self, seconds):
        if self.current is None:
            raise ValueError('Prepare an utterance before seeking.')
        if self._prepared_playback is not None:
            return self._prepared_playback.source_to_audio(seconds)
        from ..audio.models import number
        return number(seconds, 0, self.playback_duration, 'Original utterance position')

    def audio_to_source(self, seconds):
        if self.current is None:
            raise ValueError('Prepare an utterance before inspecting its position.')
        if self._prepared_playback is not None:
            return self._prepared_playback.audio_to_source(seconds)
        from ..audio.models import number
        return number(seconds, 0, self.playback_duration, 'Utterance playback position')

    def _discard_prepared(self, *, validate=True):
        prepared = self._prepared_playback
        if prepared is None:
            return
        error = None
        try:
            prepared.release()
        except (OSError, RuntimeError, ValueError) as exc:
            self.invalid_audio = True
            error = exc
        # A failed filesystem cleanup leaves this exact owner reachable for a
        # later Stop/Close retry. Cursor acknowledgement happens only after it.
        prepared.close()
        self._prepared_playback = None
        if error is not None and validate:
            raise error

    def _unpin_playback(self):
        owner, self._playback_reader = self._playback_reader, None
        if owner is not None:
            try:
                owner.__exit__(None, None, None)
            except BaseException:
                self.invalid_audio = True
                raise

    def check_playback(self):
        """Cheap UI handoff check while the already verified reader stays open."""
        self._check()
        if self.invalid_audio or self.current is None or self._playback_reader is None:
            raise ValueError('The prepared utterance has no verified playback owner.')
        if file_identity(regular_file(self.current.path)) != self.current.identity:
            raise ValueError('The prepared utterance changed while waiting for playback.')
        if self._prepared_playback is not None:
            self._prepared_playback.ready()

    def release(self, *, completed=False):
        """Call only after the existing player has released its audio handle."""
        if type(completed) is not bool:
            raise ValueError('Playback completion must be explicit.')
        if completed and self.invalid_audio:
            raise ValueError('A changed utterance cannot advance the saved text cursor.')
        self._unpin_playback()
        self._discard_prepared()
        if self.current is not None:
            completed_cursor = self.current.selection.end
            self.current.path.unlink(missing_ok=True)
            self.current = None
            if completed:
                self.cursor = completed_cursor

    def checkpoint(self):
        if not self.remember_position:
            self.guard()
            return None  # Explicit ephemeral text never creates a cursor or digest history.
        row = SpeechPositionStore(self.root).remember(self.text, self.cursor, self.settings,
                                                      self.location, guard=self.guard)
        if self.location is not None:
            def stopped():
                self.guard()
                return False
            ReadingState(self.root).remember(self.location, cancelled=stopped)
        return row

    def close(self):
        self.cancel.set()
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('Wait for speech cancellation before releasing its files.')
        try:
            try:
                self._unpin_playback()
            except (OSError, RuntimeError, ValueError):
                # A stopped, private derivative may be discarded even if its
                # validation failed. Completed-playback release stays strict
                # and never advances a cursor after such a failure.
                pass
            self._discard_prepared(validate=False)
            self.release()
            self._temporary.cleanup()
            self.closed = True
        finally:
            self._lock.release()

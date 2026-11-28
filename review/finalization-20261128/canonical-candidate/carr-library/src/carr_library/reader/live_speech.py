"""Bounded source-range reading through the existing speech and player APIs.

The reader renders one utterance at a time. Offsets identify exact input text;
they are not synthesized word timings or quotation approval. The caller owns
playback and acknowledges a completed utterance before advancing its cursor.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from time import monotonic
from uuid import uuid4

from ..audio.engines import Voice, _request
from ..audio.ffmpeg import wav_info
from ..audio.capture_types import AudioBudget
from ..audio.playback_processing import PlaybackControls, prepare_playback
from ..audio.jobs import (atomic_json, checked_directory, file_identity, read_json,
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
MAX_SLEEP_SECONDS = 86400.0
MODES = ('selection', 'cursor', 'word', 'line', 'sentence', 'paragraph', 'page')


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


def next_utterance(text, start, end, *, maximum=MAX_UTTERANCE_CHARACTERS):
    """Return an exact bounded slice, preferring punctuation then whitespace."""
    if (type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(text)
            or type(maximum) is not int or not 32 <= maximum <= MAX_UTTERANCE_CHARACTERS):
        raise ValueError('Invalid bounded speech range.')
    while start < end and text[start].isspace():
        start += 1
    if start == end:
        return None
    stop = min(end, start + maximum)
    candidates = list(re.finditer(r'[.!?。！？]+(?=\s|$)|\n', text[start:stop]))
    if candidates:
        stop = start + candidates[0].end()
    elif stop < end:
        spaces = list(re.finditer(r'\s+', text[start:stop]))
        if spaces and spaces[-1].start() > 0:
            stop = start + spaces[-1].start()
    while stop > start and text[stop - 1].isspace():
        stop -= 1
    return SpeechSelection(start, stop)


@dataclass(frozen=True)
class SpeechSettings:
    voice: str
    language: str
    rate: float = 0
    pitch: float = 0
    volume: float = .8

    def __post_init__(self):
        if (not isinstance(self.voice, str) or ':' not in self.voice or len(self.voice) > 2048
                or any(ord(char) < 32 for char in self.voice)):
            raise ValueError('Explicitly choose an enumerated local voice.')
        _request('Selected reading text', self.language, self.rate, self.pitch, self.volume)

    def check_voice(self, voice):
        if type(voice) is not Voice or voice.id != self.voice or not voice.available:
            raise ValueError('The selected local voice is unavailable; refresh and choose it explicitly.')
        for control, value, default in (('rate', self.rate, 0), ('pitch', self.pitch, 0),
                                        ('volume', self.volume, 1)):
            if control not in voice.controls and value != default:
                raise ValueError('The selected voice does not support ' + control + '.')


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
    if (type(value) is not dict or set(value) != {'schema', 'positions'}
            or value['schema'] != 'carr-live-reading/1' or type(value['positions']) is not list
            or len(value['positions']) > MAX_POSITIONS):
        raise ValueError('Unsupported live reading state.')
    rows = {}
    for row in value['positions']:
        if (type(row) is not dict or set(row) != {'key', 'text_sha256', 'characters', 'cursor',
                                                 'location', 'settings', 'updated_at'}
                or not isinstance(row['text_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', row['text_sha256'])
                or type(row['characters']) is not int or not 1 <= row['characters'] <= MAX_TEXT_CHARACTERS
                or type(row['cursor']) is not int or not 0 <= row['cursor'] <= row['characters']
                or type(row['settings']) is not dict or set(row['settings']) != {
                    'voice', 'language', 'rate', 'pitch', 'volume'}):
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

    def _read(self):
        if not optional_present(self.path):
            return {}
        value = read_json(self.path, limit=MAX_STATE_BYTES)
        return decode_positions(json.dumps(value, ensure_ascii=False).encode('utf-8'))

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
                   settings=asdict(settings), updated_at=_now())
        decode_positions(json.dumps({'schema': 'carr-live-reading/1', 'positions': [row]}).encode())
        with exclusive_writer(self.root):
            guard()
            rows = self._read()
            rows[row['key']] = row
            value = {'schema': 'carr-live-reading/1', 'positions': list(rows.values())}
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



def checked_sleep_seconds(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 < value <= MAX_SLEEP_SECONDS:
        raise ValueError('Choose a sleep timer above zero and at most 86,400 seconds, or disable it.')
    return float(value)


@dataclass(frozen=True)
class SpeechNavigation:
    start: int
    end: int
    repeat: bool
    pass_number: int
    sleep_remaining: float | None
    sleep_expired: bool


class SpeechSession:
    """One selected source, voice and bounded in-flight utterance.

    Heavy work stays on a caller-owned worker. Cancellation settles the shared
    engine process family before this method returns and releases its lease.
    Temporary PCM is retained until the caller stops playback and releases it.
    """
    def __init__(self, root, text, settings, selection, *, registry=None, guard=lambda: None,
                 location=None, broker=None, temporary_parent=None, validate_source=lambda: None,
                 playback_controls=None, playback_budget=None, ffmpeg=None,
                 repeat=False, sleep_seconds=None):
        self.root, self.text = checked_directory(root), _text(text)
        if type(settings) is not SpeechSettings or type(selection) is not SpeechSelection:
            raise ValueError('A selected source range and speech settings are required.')
        if not 0 <= selection.start < selection.end <= len(text):
            raise ValueError('The speech range is outside its source.')
        if type(repeat) is not bool:
            raise TypeError('Source-range repetition must be an explicit boolean.')
        sleep_seconds = checked_sleep_seconds(sleep_seconds)
        self.settings, self.selection, self.guard, self.location = settings, selection, guard, location
        self.validate_source = validate_source
        if location is not None and (type(location) is not ReadingLocation or location.text_sha256 != text_hash(text)):
            raise ValueError('The selected speech text does not match its immutable source location.')
        self.playback_controls = PlaybackControls() if playback_controls is None else playback_controls
        self.playback_budget = AudioBudget() if playback_budget is None else playback_budget
        if type(self.playback_controls) is not PlaybackControls or type(self.playback_budget) is not AudioBudget:
            raise TypeError('Choose typed independent playback controls and a bounded audio allowance.')
        self.ffmpeg = ffmpeg
        self.registry = registry
        self.broker = broker
        self.cancel = threading.Event()
        self._lock = threading.Lock()
        self._navigation_lock = threading.Lock()
        self.repeat, self.repeat_pass = repeat, 1
        self._sleep_deadline = None if sleep_seconds is None else monotonic() + sleep_seconds
        self.sleep_expired = False
        self._temporary = tempfile.TemporaryDirectory(prefix='carr-live-reading-', dir=temporary_parent)
        self.directory = Path(self._temporary.name).resolve()
        self.cursor, self.current, self.closed = selection.start, None, False
        self.identity = uuid4().hex
        self._voice_identity = None
        self._playback_reader = None
        self._prepared_playback = None
        self.invalid_audio = False

    def navigation_status(self):
        """Observe the captured source range without granting source authority."""
        with self._navigation_lock:
            remaining = (None if self._sleep_deadline is None
                         else max(0.0, self._sleep_deadline - monotonic()))
            return SpeechNavigation(self.selection.start, self.selection.end,
                self.repeat, self.repeat_pass, remaining, self.sleep_expired)

    def set_sleep(self, seconds=None):
        """Change only this session's monotonic deadline, including while rendering."""
        seconds = checked_sleep_seconds(seconds)
        self.guard()
        with self._navigation_lock:
            if self.closed or self.cancel.is_set():
                raise InterruptedError('Start a current reading session before changing its sleep timer.')
            self._sleep_deadline = None if seconds is None else monotonic() + seconds
            self.sleep_expired = False

    def cancel_navigation(self):
        """Withdraw repetition/deadline; device and PCM release remain caller-owned."""
        self.cancel.set()
        with self._navigation_lock:
            self.repeat = False
            self._sleep_deadline = None

    def check_navigation(self):
        """Cheap owner/deadline check for the existing native playback timer."""
        return self._check()

    def _check(self):
        self.guard()
        with self._navigation_lock:
            if self._sleep_deadline is not None and monotonic() >= self._sleep_deadline:
                self.sleep_expired = True
                self.cancel.set()
            expired = self.sleep_expired
        if expired:
            raise InterruptedError('The live reading sleep timer expired.')
        if self.closed or self.cancel.is_set():
            raise InterruptedError('Live reading was stopped.')
        return False

    def render_next(self):
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('A speech utterance is already being prepared.')
        try:
            self._check()
            self.validate_source()
            if self.current is not None or self._prepared_playback is not None:
                raise RuntimeError('Stop and release the previous utterance before preparing the next one.')
            self.invalid_audio = False
            selected = next_utterance(self.text, self.cursor, self.selection.end)
            next_pass = self.repeat_pass
            if selected is None:
                with self._navigation_lock:
                    repeating = self.repeat
                if repeating:
                    # Prior PCM was released above. Reuse only this immutable
                    # source range; the current-source guard already ran again.
                    selected = next_utterance(self.text, self.selection.start, self.selection.end)
                    next_pass += 1
                if selected is None:
                    self.cursor = self.selection.end
                    return None
            if self.registry is None:
                from ..runtime_settings import configured_voice_registry
                self.registry = configured_voice_registry(self.root)
            voices = self.registry.voices(cancelled=self._check)
            voice = next((voice for voice in voices if voice.id == self.settings.voice), None)
            self.settings.check_voice(voice)
            identity = self.registry.cache_identity(self.settings.voice, cancelled=self._check)
            if self._voice_identity is not None and self._voice_identity != identity:
                raise ValueError('The selected voice/runtime changed. Start a new reviewed reading session.')
            self._voice_identity = identity
            if self.broker is None:
                self.broker = ResourceBroker.for_app(self.root, cancelled=self._check)
            value = self.text[selected.start:selected.end]
            plan = plan_narration(value, voice=self.settings.voice, language=self.settings.language)
            request = production_request(plan, self.directory, self.broker.limits)
            path = self.directory / (uuid4().hex + '.wav')
            try:
                with self.broker.reserve(request, operation_id='reader:' + self.identity,
                                         cancelled=self._check) as lease:
                    def stopped():
                        self._check()
                        lease.checkpoint()
                        return False
                    self.registry.synthesize(value, path, **asdict(self.settings), cancelled=stopped)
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
                        broker=self.broker, cancelled=self._check, temporary_parent=self.directory)
                self.validate_source()
                self._check()
                self.current = RenderedUtterance(selected, path, digest, info.frames, info.rate,
                                                 text_hash(value), payload_identity)
                with self._navigation_lock:
                    self.repeat_pass = next_pass
                return self.current
            except BaseException:
                # This worker never opened a device; all processor children have
                # settled. Keep the cleanup owner if deleting private PCM fails.
                self._discard_prepared(validate=False)
                path.unlink(missing_ok=True)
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
        if completed:
            self._check()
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
        row = SpeechPositionStore(self.root).remember(self.text, self.cursor, self.settings,
                                                      self.location, guard=self.guard)
        if self.location is not None:
            def stopped():
                self.guard()
                return False
            ReadingState(self.root).remember(self.location, cancelled=stopped)
        return row

    def close(self):
        self.cancel_navigation()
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

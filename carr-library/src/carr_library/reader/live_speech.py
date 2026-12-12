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
import unicodedata
from uuid import uuid4

from ..audio.engines import Voice, _request, speech_segment_limit, synthesize_with_resources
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
from .language_routing import (detect_language, language_base, mixed_language_prefix,
                               resolve_detected_language, resolve_language)
from .speech_normalization import abbreviation_ranges, MAX_ABBREVIATION_CHARACTERS
from .reading_state import ReadingLocation, ReadingState, _location, _now, _timestamp, _unique


FILENAME = 'reading-speech.json'
MAX_STATE_BYTES = 8 * 1024 ** 2
MAX_POSITIONS = 10000
MAX_TEXT_CHARACTERS = 2_000_000
MAX_UTTERANCE_CHARACTERS = 1200
MODES = ('selection', 'cursor', 'word', 'line', 'sentence', 'paragraph', 'page')
# Match the retained text splitlines() contract used by speech preparation.
_LINE_BREAK_CHARS = r'\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029'
_LINE_BREAK_PATTERN = r'\r\n|[' + _LINE_BREAK_CHARS + ']'
_UTTERANCE_CLOSERS = frozenset("»”’\"')]】」』）")


def text_hash(value):
    return sha256(value.encode('utf-8')).hexdigest()


def _text(value):
    if (not isinstance(value, str) or len(value) > MAX_TEXT_CHARACTERS
            or not value.strip() or '\x00' in value):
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

    def __post_init__(self):
        if (type(self.start) is not int or type(self.end) is not int
                or not 0 <= self.start < self.end <= MAX_TEXT_CHARACTERS):
            raise ValueError('Choose a nonempty bounded speech range.')


def _paragraph_ranges(text):
    # Keep complete separators in the following source slice. CRLF is one
    # line break; U+2029 starts a paragraph even without a second break.
    newline = re.compile(_LINE_BREAK_PATTERN)
    horizontal = re.compile(r'[^\S' + _LINE_BREAK_CHARS + ']*')
    nonblank = re.compile(r'\S')
    start, previous, separator = 0, None, None
    readable = nonblank.search(text)
    # Stream newline tokens without restarting a whole blank-prefix scan for
    # every separator. Even a maximum-sized blank prefix stays linear.
    for match in newline.finditer(text):
        first, last = match.span()
        if previous is not None and horizontal.fullmatch(text, previous[1], first):
            if separator is None:
                separator = previous[0]
        elif separator is not None:
            if readable is not None and readable.start() < separator:
                yield start, separator
                start = separator
                readable = nonblank.search(text, start)
            separator = None
        if match.group() == '\u2029' and separator is None:
            separator = first
        previous = first, last
    if separator is not None and readable is not None and readable.start() < separator:
        yield start, separator
        start = separator
    yield start, len(text)


def _sentence_ranges(text, pattern):
    # Preserve finite pronunciation abbreviations and decimal dots without
    # changing source offsets or materializing an unbounded range list.
    abbreviations = abbreviation_ranges(text)
    abbreviation = next(abbreviations, None)
    start = None
    for match in re.finditer(pattern, text):
        if start is None:
            start = match.start()
        end = match.end()
        while abbreviation is not None and abbreviation[1] <= end:
            abbreviation = next(abbreviations, None)
        if abbreviation is not None and abbreviation[0] < end < abbreviation[1]:
            continue
        if end < len(text) and text[end - 1] == '.' and text[end].isdecimal():
            before = text[end - 2] if end >= 2 else ''
            if (not before or before.isdecimal() or before.isspace()
                    or before in '+-−([{«“‘\"\''):
                continue
        yield start, end
        start = None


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
        # not a linguistic claim beyond the finite reviewed abbreviation profile.
        # Retain Unicode line boundaries and closing quotation marks.
        line_chars = _LINE_BREAK_CHARS
        closers = r"[»”’\"')\]】」』）]*"
        patterns = {
            'word': r'\S+',
            'line': r'[^' + line_chars + r']+',
            'sentence': (r'[^.!?。！？' + line_chars + r']+'
                         r'(?:[.!?。！？]+' + closers + r'|(?=[' + line_chars + r']|\Z))'
                         r'|[.!?。！？]+' + closers),
        }
        point = min(cursor, len(text) - 1)
        ranges = (_paragraph_ranges(text) if mode == 'paragraph' else
                  _sentence_ranges(text, patterns[mode]) if mode == 'sentence' else
                  (match.span() for match in re.finditer(patterns[mode], text)))
        for start, end in ranges:
            if end > point and text[start:end].strip():
                break
        else:
            raise ValueError('There is no readable unit at this cursor.')
    if not text[start:end].strip():
        raise ValueError('The selected range contains no text to speak.')
    return SpeechSelection(start, end)


def next_utterance(text, start, end, *, maximum=MAX_UTTERANCE_CHARACTERS):
    """Return an exact bounded slice, preferring punctuation then whitespace."""
    result = _utterance_bounds(text, start, end, maximum=maximum)
    return None if result is None else result[0]


def _utterance_bounds(text, start, end, *, maximum=MAX_UTTERANCE_CHARACTERS):
    """Return the slice, logical end, crossed newline and pending terminator.

    A size-limited slice is not the end of its sentence. ``None`` retains the
    current language until a later bounded scan observes punctuation, a source
    newline or the end of the selected range. Leading whitespace is consumed
    once by the existing scan, including a newline just beyond a previous cap.
    A terminator extending beyond that cap retains only its parser position,
    punctuation family and closing-quote stage for the next bounded window.
    """
    if (not isinstance(text, str) or len(text) > MAX_TEXT_CHARACTERS
            or type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(text)
            or type(maximum) is not int or not 1 <= maximum <= MAX_UTTERANCE_CHARACTERS):
        raise ValueError('Invalid bounded speech range.')
    crossed_newline = False
    while start < end and text[start].isspace():
        crossed_newline = crossed_newline or text[start] in '\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029'
        start += 1
    if start == end:
        return None
    stop = min(end, start + maximum)
    # Keep closing quotation marks with their sentence. CJK sentence marks
    # do not require a following space, and retained source lines may use
    # CR, NEL or Unicode line/paragraph separators instead of LF.
    closers = r"[»”’\"')\]】」』）]*"
    boundary = r'[.!?。！？]+' + closers + '|' + _LINE_BREAK_PATTERN
    # Inspect one following character within the selected range so a period
    # at the artificial size limit is not mistaken for a sentence end.
    # Keep mixed ASCII/CJK terminal marks in one run. ASCII-only marks
    # still require whitespace or the true selected-range end (not the
    # artificial lookahead end); CJK marks and line breaks do not.
    # Inspect the finite abbreviation and its next character, but never
    # read beyond the user's selected range or extend the utterance budget.
    abbreviation_interiors = {offset
        for first, last in abbreviation_ranges(text[start:min(end, stop + MAX_ABBREVIATION_CHARACTERS + 1)])
        for offset in range(first + 1, last)}
    matches = [match for match in re.finditer(boundary, text[start:min(end, stop + 1)])
               if match.end() not in abbreviation_interiors]
    candidates = [match for match in matches if match.end() <= stop - start and (
                      match.group().isspace()
                      or any(char in '。！？' for char in match.group())
                      or start + match.end() == end
                      or text[start + match.end()].isspace())]
    pending = None
    observed_end = None
    if not candidates:
        # A terminator plus closing quotes may straddle the hard reader cap.
        # Ignore earlier in-word ASCII punctuation and retain only the parser
        # state of a terminal run which actually crosses this bounded window.
        match = next((item for item in matches
                      if item.end() > stop - start and item.group()[0] in '.!?。！？'), None)
        if match is not None:
            position = start + match.end()
            if position == end:
                observed_end = position
            else:
                pending = (position, any(char in '。！？' for char in match.group()),
                           text[position - 1] in _UTTERANCE_CLOSERS)
    complete = bool(candidates) or stop == end
    if candidates:
        stop = start + candidates[0].end()
    elif stop < end:
        spaces = [match for match in re.finditer(r'\s+', text[start:stop])
                  if match.start() not in abbreviation_interiors]
        if spaces and spaces[-1].start() > 0:
            stop = start + spaces[-1].start()
    # An automatic split must not separate an explicit stress/combining
    # mark from its preceding character. Do not extend an explicit range
    # or exceed the engine's hard utterance budget.
    if stop < end and unicodedata.category(text[stop]).startswith('M'):
        complete = False
        while stop > start and unicodedata.category(text[stop]).startswith('M'):
            stop -= 1
        if stop == start:
            raise ValueError('A combined character exceeds the bounded speech range.')
    while stop > start and text[stop - 1].isspace():
        stop -= 1
    return (SpeechSelection(start, stop), stop if complete else observed_end,
            crossed_newline, pending)


def _continue_utterance_boundary(text, pending, end, stop):
    """Advance only the pending punctuation/closers within this reader window."""
    position, cjk, closing = pending
    punctuation = '.!?。！？'
    while position < min(end, stop):
        char = text[position]
        if not closing and char in punctuation:
            cjk = cjk or char in '。！？'
            position += 1
        elif char in _UTTERANCE_CLOSERS:
            closing = True
            position += 1
        else:
            return (position if cjk or char.isspace() else None), None
    if position == end:
        return position, None
    return None, (position, cjk, closing)



def _mixed_prefix_before_cap(text, selected, end):
    """Confirm a clause partly visible before the cap before rendering it.

    The current bounded slice may contain fewer than 20 letters of the
    next clause, making independent classification impossible in that
    slice alone. Inspect at most one overlapping bounded source window,
    stopping at its first logical utterance boundary. The separator must
    belong to the current slice, and the complete current prefix must
    independently agree with the confirmed prefix language.
    """
    left = max(selected.start, selected.end - MAX_UTTERANCE_CHARACTERS // 2)
    if left == selected.start or selected.end >= end:
        return None
    bounds = _utterance_bounds(text, left, end)
    if bounds is None:
        return None
    overlap = bounds[0]
    if overlap.start >= selected.end or overlap.end <= selected.end:
        return None
    mixed = mixed_language_prefix(text[overlap.start:overlap.end])
    if mixed is None:
        return None
    offset, language = mixed
    boundary = overlap.start + offset
    if not selected.start < boundary <= selected.end:
        return None
    if detect_language(text[selected.start:boundary]) != language:
        return None
    return boundary - selected.start, language


def _continued_clause_boundary(text, selected, floor, language):
    """Confirm an explicit mixed-clause boundary across an artificial cap.

    Never infer a new language just because a capped fragment has another
    script. Reuse the same two-language classifier and confidence threshold,
    with at most one bounded overlapping window of the current logical
    utterance. An already consumed boundary is usable only if the gap to the
    new source slice is whitespace.
    """
    if language not in ('en', 'uk') or selected.start <= floor:
        return None
    start, end = selected.start, selected.end
    local = mixed_language_prefix(text[start:end])
    if local is not None and local[1] == language:
        return start + local[0]
    left = max(floor, start - MAX_UTTERANCE_CHARACTERS // 2)
    if left == start:
        return None
    # The retained route may never borrow classifier context across a line
    # break. The overlap also stays inside the exact selected source range.
    preceding = text[left:start]
    line_end = 0
    for match in re.finditer(_LINE_BREAK_PATTERN, preceding):
        line_end = match.end()
    left += line_end
    if left >= start:
        return None
    right = min(end, left + MAX_UTTERANCE_CHARACTERS)
    mixed = mixed_language_prefix(text[left:right])
    if mixed is None or mixed[1] != language:
        return None
    boundary = left + mixed[0]
    if boundary >= start:
        return boundary
    if not text[boundary:start].strip():
        return start
    return None


@dataclass(frozen=True)
class SpeechSettings:
    voice: str
    language: str
    rate: float = 0
    pitch: float = 0
    volume: float = .8

    def __post_init__(self):
        if (not isinstance(self.voice, str) or len(self.voice) > 2048
                or ':' not in self.voice or not all(part.strip() for part in self.voice.split(':', 1))
                or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in self.voice)):
            raise ValueError('Explicitly choose an enumerated local voice.')
        _request('Selected reading text', self.language, self.rate, self.pitch, self.volume)

    def check_voice(self, voice):
        if type(voice) is not Voice or voice.id != self.voice or not voice.available:
            raise ValueError('The selected local voice is unavailable; refresh and choose it explicitly.')
        # Match the local engine base-language contract. The exact requested
        # locale is still forwarded unchanged and the engine is final authority.
        if (not isinstance(voice.languages, (tuple, list)) or not any(
                isinstance(code, str) and language_base(code) == language_base(self.language)
                for code in voice.languages)):
            raise ValueError('The selected local voice does not advertise this language; choose a matching voice.')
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
            if row['characters'] != len(text):
                raise ValueError('The saved live reading character count does not match its exact source.')
            return row
        return None

    def remember(self, text, cursor, settings, location=None, *, guard=lambda: None):
        if not callable(guard):
            raise ValueError('A live reading authority guard must be callable.')
        guard()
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
            guard()
            rows[row['key']] = row
            value = {'schema': 'carr-live-reading/1', 'positions': list(rows.values())}
            decode_positions(json.dumps(value, ensure_ascii=False).encode('utf-8'))
            guard()
            atomic_json(self.path, value, guard=guard)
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
    language: str = ''


class SpeechSession:
    """One selected source, voice and bounded in-flight utterance.

    Heavy work stays on a caller-owned worker. Cancellation settles the shared
    engine process family before this method returns and releases its lease.
    Temporary PCM is retained until the caller stops playback and releases it.
    """
    def __init__(self, root, text, settings, selection, *, registry=None, guard=lambda: None,
                 location=None, broker=None, temporary_parent=None, validate_source=lambda: None,
                 playback_controls=None, playback_budget=None, ffmpeg=None, language_voices=(),
                 checkpoint_source=None):
        self.root, self.text = checked_directory(root), _text(text)
        if type(settings) is not SpeechSettings or type(selection) is not SpeechSelection:
            raise ValueError('A selected source range and speech settings are required.')
        if not 0 <= selection.start < selection.end <= len(text):
            raise ValueError('The speech range is outside its source.')
        if (not callable(guard) or not callable(validate_source)
                or checkpoint_source is not None and not callable(checkpoint_source)):
            raise ValueError('Live reading requires callable source authority checks.')
        self.settings, self.selection, self.guard, self.location = settings, selection, guard, location
        self.language_voices = {}
        default_language = language_base(settings.language)
        for route in language_voices:
            if type(route) is not SpeechSettings:
                raise ValueError('Choose a local voice and language for each automatic route.')
            code = language_base(route.language)
            if code == default_language or code in self.language_voices:
                raise ValueError('Choose only one voice for each language, including the default.')
            self.language_voices[code] = route
        self.validate_source = validate_source
        self.checkpoint_source = validate_source if checkpoint_source is None else checkpoint_source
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
        self._temporary = tempfile.TemporaryDirectory(prefix='carr-live-reading-', dir=temporary_parent)
        self.directory = Path(self._temporary.name).resolve()
        self.cursor, self.current, self.closed = selection.start, None, False
        self.identity = uuid4().hex
        self._voice_identities = {}
        self._routed_utterance = None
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
            self._check()
            self.validate_source()
            self._check()
            if self.current is not None or self._prepared_playback is not None:
                raise RuntimeError('Stop and release the previous utterance before preparing the next one.')
            self.invalid_audio = False
            routed = self._routed_utterance
            if routed is not None and routed[2] is not None:
                logical_end, pending = _continue_utterance_boundary(
                    self.text, routed[2], self.selection.end,
                    self.cursor + MAX_UTTERANCE_CHARACTERS + 1)
                routed = (logical_end, routed[1], pending, routed[3])
            boundary = self.selection.end if routed is None or routed[0] is None else routed[0]
            bounds = _utterance_bounds(self.text, self.cursor, boundary)
            self._check()
            if bounds is None:
                self.cursor = self.selection.end
                self._routed_utterance = None
                return None
            selected, logical_end, crossed_newline, pending = bounds
            if crossed_newline:
                routed = None
            if self.registry is None:
                from ..runtime_settings import configured_voice_registry
                self.registry = configured_voice_registry(self.root)
            value = self.text[selected.start:selected.end]
            utterance_end = logical_end if routed is None or routed[0] is None else routed[0]
            if routed is not None and routed[2] is not None:
                pending = routed[2]
            if utterance_end is not None:
                pending = None
            settings = self.settings if routed is None else routed[1]
            if (self.language_voices and routed is not None and routed[0] is None
                    and routed[2] is None and language_base(self.settings.language) in ('en', 'uk')):
                clause_end = _continued_clause_boundary(
                    self.text, selected, routed[3], language_base(settings.language))
                if clause_end is None and logical_end is None and pending is None:
                    forward = _mixed_prefix_before_cap(self.text, selected, self.selection.end)
                    if forward is not None and forward[1] == language_base(settings.language):
                        clause_end = selected.start + forward[0]
                if clause_end == selected.start:
                    # The prior bounded PCM already ended at the confirmed
                    # separator. Admit the new clause through the ordinary
                    # independent route selection, not the old retained voice.
                    routed = None
                    settings = self.settings
                elif clause_end is not None:
                    selected = SpeechSelection(selected.start, clause_end)
                    value = self.text[selected.start:selected.end]
                    utterance_end = clause_end
                    pending = None
            if self.language_voices and routed is None:
                mixed = (mixed_language_prefix(value)
                         if language_base(settings.language) in ('en', 'uk') else None)
                if (mixed is None and utterance_end is None and pending is None
                        and language_base(settings.language) in ('en', 'uk')):
                    mixed = _mixed_prefix_before_cap(self.text, selected, self.selection.end)
                if mixed is None:
                    route = resolve_language(value, settings.language, self.language_voices)
                else:
                    offset, language = mixed
                    selected = SpeechSelection(selected.start, selected.start + offset)
                    value = self.text[selected.start:selected.end]
                    utterance_end = selected.end
                    # A confirmed clause boundary supersedes a pending sentence
                    # terminator, but only for the selected prefix.
                    pending = None
                    route = resolve_detected_language(language, settings.language, self.language_voices)
                settings = self.language_voices.get(route, settings)
            self._check()
            voices = self.registry.voices(cancelled=self._check)
            self._check()
            voice = next((voice for voice in voices if voice.id == settings.voice), None)
            settings.check_voice(voice)
            if settings is not self.settings and settings.language not in voice.languages:
                raise ValueError('The automatic voice no longer declares its selected language.')
            maximum = speech_segment_limit(self.registry, settings.voice, cancelled=self._check)
            if maximum is not None and len(value) > maximum:
                selected = next_utterance(self.text, selected.start, selected.end, maximum=maximum)
                value = self.text[selected.start:selected.end]
            self._check()
            identity = self.registry.cache_identity(settings.voice, cancelled=self._check)
            self._check()
            if self._voice_identities.setdefault(settings.voice, identity) != identity:
                raise ValueError('The selected voice/runtime changed. Start a new reviewed reading session.')
            if self.broker is None:
                self.broker = ResourceBroker.for_app(self.root, cancelled=self._check)
            self._check()
            plan = plan_narration(value, voice=settings.voice, language=settings.language)
            self._check()
            request = production_request(plan, self.directory, self.broker.limits)
            self._check()
            path = self.directory / (uuid4().hex + '.wav')
            try:
                with self.broker.reserve(request, operation_id='reader:' + self.identity,
                                         cancelled=self._check) as lease:
                    def stopped():
                        self._check()
                        lease.checkpoint()
                        return False
                    stopped()
                    synthesize_with_resources(self.registry, value, path, resource_lease=lease,
                                              **asdict(settings), cancelled=stopped)
                    stopped()
                    payload_identity = file_identity(regular_file(path))
                    info = wav_info(path)
                    digest = sha256_file(path, cancelled=stopped, expected_identity=payload_identity)
                    if self.registry.cache_identity(settings.voice, cancelled=stopped) != identity:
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
                                                 text_hash(value), payload_identity, settings.language)
                if self.language_voices:
                    # Retain the logical route origin for bounded overlap and
                    # avoid reclassifying the first unacknowledged PCM.
                    self._routed_utterance = (utterance_end, settings, pending,
                                              selected.start if routed is None else routed[3])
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
            self._check()
            excerpt = self.current
            if self.invalid_audio:
                raise ValueError('Prepared utterance validation failed. Stop and prepare it again.')
            if excerpt is None:
                raise ValueError('Prepare an utterance before playing it.')
            if self._playback_reader is not None:
                self.check_playback()
                self._pin_prepared()
                self._check()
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
                self._check()
            except BaseException:
                self._unpin_playback()
                raise
            return excerpt
        except BaseException:
            # A failed verification must not become an acknowledged utterance
            # even if a caller retries completion without a successful pin.
            if self.current is not None:
                self.invalid_audio = True
            raise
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
        try:
            self._check()
            if self.invalid_audio or self.current is None or self._playback_reader is None:
                raise ValueError('The prepared utterance has no verified playback owner.')
            if file_identity(regular_file(self.current.path)) != self.current.identity:
                raise ValueError('The prepared utterance changed while waiting for playback.')
            if self._prepared_playback is not None:
                self._prepared_playback.ready()
            self._check()
        except (OSError, RuntimeError, ValueError):
            if self.current is not None:
                self.invalid_audio = True
            raise

    def release(self, *, completed=False):
        """Call only after the existing player has released its audio handle."""
        if type(completed) is not bool:
            raise ValueError('Playback completion must be explicit.')
        if not self._lock.acquire(blocking=False):
            raise RuntimeError('Wait for the current speech operation before releasing its files.')
        try:
            self._release_locked(completed=completed)
        finally:
            self._lock.release()

    def _release_locked(self, *, completed=False):
        if completed:
            if self.invalid_audio:
                raise ValueError('A changed utterance cannot advance the saved text cursor.')
            self._check()
            self.validate_source()
            self._check()
        self._unpin_playback()
        self._discard_prepared()
        if completed:
            self._check()
            self.validate_source()
            self._check()
        if self.current is not None:
            completed_cursor = self.current.selection.end
            self.current.path.unlink(missing_ok=True)
            self.current = None
            if completed:
                self._check()
                self.validate_source()
                self._check()
                self.cursor = completed_cursor
                if (self._routed_utterance is not None and self._routed_utterance[0] is not None
                        and completed_cursor >= self._routed_utterance[0]):
                    self._routed_utterance = None

    def checkpoint(self):
        def authority():
            # Stop retains the last accepted cursor. This callback checks the
            # current source/revision, without treating Stop as revocation.
            self.guard()
            self.checkpoint_source()
            self.guard()

        row = SpeechPositionStore(self.root).remember(self.text, self.cursor, self.settings,
                                                      self.location, guard=authority)
        if self.location is not None:
            def stopped():
                authority()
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
            self._release_locked()
            self._temporary.cleanup()
            self.closed = True
        finally:
            self._lock.release()

"""Passive choices for the next explicitly started reading.

A saved identifier never installs a voice, opens a device, starts speech, or
substitutes another voice. All choices need a newly enumerated local inventory
before the UI can select them, including after a complete backup restore.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
import re
import stat

from ..audio.engines import Voice, _request
from ..audio.jobs import _json_bytes, atomic_json, file_identity
from ..backup_files import local_path, optional_present, regular
from ..ingest.writer_guard import exclusive_writer
from ..native_file_metadata import stream_change_time
from .appearance import _open_preferences
from .language_routing import language_base

FILENAME = 'state/ui/live-reading.json'
MAX_BYTES = 64 * 1024
LOCK_NAME = '.live-reading-preferences.lock'


def _choice(voice, language):
    if (type(voice) is not str or len(voice) > 2048 or ':' not in voice
            or not all(part.strip() for part in voice.split(':', 1))
            or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in voice)):
        raise ValueError('Saved reading settings need an exact local voice identifier.')
    _request('Saved reading choice', language, 0, 0, 1)


@dataclass(frozen=True)
class VoicePreferences:
    voice: str | None = None
    language: str = 'en'
    language_voices: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if self.voice is None:
            if self.language != 'en' or self.language_voices != ():
                raise ValueError('Empty reading preferences cannot activate language routes.')
            return
        _choice(self.voice, self.language)
        if type(self.language_voices) is not tuple or len(self.language_voices) > 256:
            raise ValueError('Saved automatic reading voices exceed their limit.')
        languages = set()
        for item in self.language_voices:
            if type(item) is not tuple or len(item) != 2:
                raise ValueError('Saved automatic reading voices need exact voice and language pairs.')
            voice, language = item
            _choice(voice, language)
            base = language_base(language)
            if base in languages:
                raise ValueError('Choose only one automatic reading voice for each language.')
            languages.add(base)

    def current_index(self, voices):
        """Require exact, currently usable identities; never choose a fallback."""
        if self.voice is None:
            return None
        inventory = {}
        for index, voice in enumerate(voices):
            if type(voice) is not Voice or voice.id in inventory:
                raise ValueError('The current local voice inventory is ambiguous. Refresh it.')
            inventory[voice.id] = (index, voice)
        for route, (identity, language) in enumerate(((self.voice, self.language), *self.language_voices)):
            item = inventory.get(identity)
            supported = item[1].languages if item is not None else ()
            compatible = isinstance(supported, (tuple, list)) and (
                language in supported if route else any(
                    isinstance(code, str) and language_base(code) == language_base(language)
                    for code in supported))
            if item is None or not item[1].available or not compatible:
                raise ValueError('A previously selected reading voice or language is unavailable. '
                                 'Choose the voice and automatic language routes again; no substitute was used.')
        return inventory[self.voice][0]


@dataclass(frozen=True)
class VoicePreferenceSnapshot:
    preferences: VoicePreferences
    token: str | None
    warning: str = ''


def _path(root):
    root = local_path(root, exists=True)
    regular(root, directory=True)
    return local_path(root / FILENAME, root=root)


def _bytes(path):
    if not optional_present(path):
        return None
    path = local_path(path, exists=True)
    before = regular(path)
    if not 0 < before.st_size <= MAX_BYTES:
        raise ValueError('Saved reading settings exceed their byte limit.')
    identity = file_identity(before)
    with _open_preferences(path) as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or getattr(opened, 'st_file_attributes', 0) & 0x400
                or not 0 < opened.st_size <= MAX_BYTES or file_identity(opened) != identity):
            raise ValueError('Saved reading settings changed before their bounded file was opened.')
        native_before = stream_change_time(stream)
        raw = stream.read(MAX_BYTES + 1)
        closed = os.fstat(stream.fileno())
        if (stream_change_time(stream) != native_before or file_identity(closed) != identity
                or closed.st_nlink != 1):
            raise ValueError('Saved reading settings changed during their bounded read.')
    after = regular(local_path(path, exists=True))
    if len(raw) != before.st_size or file_identity(after) != identity:
        raise ValueError('Saved reading settings changed. Reopen the reader.')
    return raw


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate reading settings field.')
        result[key] = value
    return result


def validate_preferences(raw):
    """Pure validator shared by the preference store and complete backups."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Saved reading settings are empty or exceed their byte limit.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite reading settings.')))
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('Saved reading settings could not be read.') from exc
    if (type(value) is not dict or set(value) != {'schema', 'preferences'}
            or type(value['schema']) is not int or value['schema'] != 1):
        raise ValueError('Unsupported reading settings schema.')
    fields = value['preferences']
    if type(fields) is not dict or set(fields) != {'voice', 'language', 'language_voices'}:
        raise ValueError('Invalid saved reading settings.')
    routes = fields['language_voices']
    if type(routes) is not list or any(type(pair) is not list or len(pair) != 2 for pair in routes):
        raise ValueError('Invalid saved automatic reading voices.')
    return VoicePreferences(fields['voice'], fields['language'], tuple(tuple(pair) for pair in routes))


def _token(raw):
    return sha256(raw).hexdigest() if raw is not None else None


def load_preferences(root):
    raw = _bytes(_path(root))
    choices = VoicePreferences() if raw is None else validate_preferences(raw)
    return VoicePreferenceSnapshot(choices, _token(raw))


@contextmanager
def snapshot_guard(root):
    from filelock import FileLock, Timeout
    directory = _path(root).parent
    if not optional_present(directory):
        yield
        return
    regular(directory, directory=True)
    lock = directory / LOCK_NAME
    if optional_present(lock):
        regular(lock)
    try:
        with FileLock(lock, timeout=0, mode=0o600):
            local_path(directory, exists=True)
            regular(lock)
            yield
    except Timeout as exc:
        raise RuntimeError('Reading settings are being saved. Retry when idle.') from exc


def save_preferences(root, preferences, *, expected_token):
    if type(preferences) is not VoicePreferences:
        raise ValueError('Review the exact reading voice and language before remembering them.')
    if expected_token is not None and (type(expected_token) is not str
            or re.fullmatch(r'[0-9a-f]{64}', expected_token) is None):
        raise ValueError('Reopen the reader before remembering its settings.')
    value = {'schema': 1, 'preferences': asdict(preferences)}
    raw = _json_bytes(value)
    validate_preferences(raw)
    path, warning = _path(root), ''
    with exclusive_writer(local_path(root, exists=True)):
        path = _path(root)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with snapshot_guard(root):
            previous = _bytes(path)
            if _token(previous) != expected_token:
                raise ValueError('Another window changed the saved reading settings. Reopen the reader to save new choices.')
            if previous is not None:
                validate_preferences(previous)
            if previous != raw:
                try:
                    atomic_json(path, value)
                except OSError as exc:
                    try:
                        confirmed = _bytes(path) == raw
                    except (OSError, ValueError, RuntimeError):
                        confirmed = False
                    if not confirmed:
                        raise OSError('Saving reading settings could not be confirmed. Reopen the reader before retrying.') from exc
                    warning = 'Reading settings were saved; storage cleanup or directory sync needs attention.'
    return VoicePreferenceSnapshot(preferences, _token(raw), warning)

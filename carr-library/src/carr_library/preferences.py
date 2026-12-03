"""Machine-local desktop preferences, retained across application updates.

Version 1 library-folder settings remain readable. Version 2 also remembers
the explicitly selected interface language without tying it to a library.
The optional live_reader choice keeps explicit speech/playback settings in this
same machine-local store; it never grants engine execution authority. Optional
language-component paths are also inert choices, not engine admission receipts.
"""
import json
import os
from pathlib import Path
from uuid import uuid4

from .data_paths import guard_data_directory

MAX_SETTINGS_BYTES = 64_000
UI_LANGUAGES = ('en', 'uk')


def preference_file():
    from platformdirs import user_config_path
    return user_config_path('Universal Research Library', appauthor=False, roaming=False) / 'settings.json'


def _unique(items):
    value = {}
    for key, item in items:
        if key in value:
            raise ValueError('The desktop settings contain a duplicate field.')
        value[key] = item
    return value


def _read(path):
    if not os.path.lexists(path):
        return {'version': 2, 'active_data_dir': None, 'ui_language': 'en', 'audio_runtime': None}
    from .audio.jobs import verified_reader
    with verified_reader(path) as stream:
        raw = stream.read(MAX_SETTINGS_BYTES + 1)
    if not raw or len(raw) > MAX_SETTINGS_BYTES:
        raise ValueError('The desktop settings file is invalid.')
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if type(value) is not dict or type(value.get('version')) is not int:
        raise ValueError('The desktop settings format is unsupported.')
    if value['version'] == 1 and set(value) == {'version', 'active_data_dir'}:
        value = {**value, 'version': 2, 'ui_language': 'en', 'audio_runtime': None}
        if value['active_data_dir'] is None:
            raise ValueError('The saved library location is invalid.')
    elif (value['version'] != 2
            or not {'version', 'active_data_dir', 'ui_language', 'audio_runtime'} <= set(value)
            or not set(value) <= {'version', 'active_data_dir', 'ui_language', 'audio_runtime',
                                 'live_reader', 'ukrainian_stress_root', 'spelling_dictionary'}):
        raise ValueError('The desktop settings format is unsupported.')
    directory = value['active_data_dir']
    if directory is not None:
        if type(directory) is not str or not directory or len(directory) > 32767 or '\x00' in directory:
            raise ValueError('The saved library location is invalid.')
        if not Path(directory).is_absolute():
            raise ValueError('The saved library location must be absolute.')
    if type(value['ui_language']) is not str or value['ui_language'] not in UI_LANGUAGES:
        raise ValueError('Choose English or Ukrainian for the desktop interface.')
    runtime = value['audio_runtime']
    if runtime is not None and (type(runtime) is not str or not runtime or len(runtime) > 32767
                                or '\x00' in runtime or not Path(runtime).is_absolute()):
        raise ValueError('The saved audio runtime folder must be an absolute local path.')
    for field in ('ukrainian_stress_root', 'spelling_dictionary'):
        if field in value:
            value[field] = _language_path(value[field], dictionary=field == 'spelling_dictionary')
    if 'live_reader' in value:
        value['live_reader'] = _live_reader(value['live_reader'])
    return value


def selected_directory(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    directory = _read(path)['active_data_dir']
    return guard_data_directory(directory) if directory is not None else None


def selected_interface_language(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    return _read(path)['ui_language']


def selected_audio_runtime(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    value = _read(path)['audio_runtime']
    return Path(value) if value is not None else None


def _language_path(value, *, dictionary=False):
    """Check only a bounded passive local path; never inspect or execute it."""
    if value is None:
        return None
    if (type(value) is not str or not value or len(value) > 32767 or '\x00' in value
            or value.startswith(('//', '\\\\')) or not Path(value).is_absolute()
            or '..' in Path(value).parts
            or (dictionary and Path(value).suffix.casefold() not in ('.aff', '.dic'))):
        raise ValueError('The saved language component choice must be an absolute local path.')
    return value


def selected_ukrainian_stress_root(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    value = _read(path).get('ukrainian_stress_root')
    return Path(value) if value is not None else None


def selected_spelling_dictionary(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    value = _read(path).get('spelling_dictionary')
    return Path(value) if value is not None else None


def remember_language_component(kind, directory, settings=None):
    """Save a completed setup's inert selection, never an execution permission."""
    root = _language_path(os.fspath(directory))
    if root is None:
        raise ValueError('Choose the completed language component folder.')
    if kind == 'uk-stress':
        field, value = 'ukrainian_stress_root', root
    elif kind in ('uk-dictionary', 'en-dictionary'):
        name = 'uk_UA.aff' if kind == 'uk-dictionary' else 'en_US.aff'
        field, value = 'spelling_dictionary', _language_path(str(Path(root) / name), dictionary=True)
    else:
        raise ValueError('Choose Ukrainian stress, Ukrainian spelling or English spelling.')
    _update(field, value, settings)


def _live_reader(value):
    """Validate existing typed reader values without discovering any engine."""
    if value is None:
        return None
    if (type(value) is not dict or set(value) != {'speech', 'playback'}
            or type(value['speech']) is not dict
            or set(value['speech']) != {'voice', 'language', 'rate', 'pitch', 'volume'}
            or type(value['playback']) is not dict
            or set(value['playback']) != {'speed', 'pitch_semitones', 'volume', 'pan'}):
        raise ValueError('The saved live reading choices are unsupported.')
    from dataclasses import asdict
    from .reader.live_speech import SpeechSettings
    from .audio.playback_processing import PlaybackControls
    speech = SpeechSettings(**value['speech'])
    playback = PlaybackControls(**value['playback'])
    return {'speech': asdict(speech), 'playback': asdict(playback)}


def selected_live_reader(settings=None):
    """Return inert choices; the reader must match an available exact voice ID."""
    path = Path(settings) if settings is not None else preference_file()
    return _read(path).get('live_reader')


def remember_live_reader(speech, playback, settings=None):
    """Save an explicit validated choice under the existing preferences lock."""
    from dataclasses import asdict
    from .reader.live_speech import SpeechSettings
    from .audio.playback_processing import PlaybackControls
    if type(speech) is not SpeechSettings or type(playback) is not PlaybackControls:
        raise ValueError('Choose typed live speech and playback controls.')
    value = _live_reader({'speech': asdict(speech), 'playback': asdict(playback)})
    _update('live_reader', value, settings)


def _update(field, value, settings):
    from filelock import FileLock, Timeout
    from .audio.jobs import checked_directory, regular_file
    path = Path(settings) if settings is not None else preference_file()
    checked_directory(path.parent, create=True)
    lock_path = path.with_name(path.name + '.lock')
    if os.path.lexists(lock_path) and regular_file(lock_path).st_nlink != 1:
        raise ValueError('The desktop settings lock must not have a file alias.')
    try:
        with FileLock(str(lock_path), timeout=0):
            checked_directory(path.parent)
            current = _read(path)
            current[field] = value
            _publish(path, current)
    except Timeout as exc:
        raise RuntimeError('Desktop settings are being changed by another window. Try again.') from exc


def _publish(path, value):
    from .audio.jobs import regular_file
    raw = json.dumps(value, ensure_ascii=False) + '\n'
    if len(raw.encode('utf-8')) > MAX_SETTINGS_BYTES:
        raise ValueError('The desktop settings exceed their byte budget.')
    if os.path.lexists(path) and regular_file(path).st_nlink != 1:
        raise ValueError('The desktop settings must not have a file alias.')
    temporary = path.with_name('settings-' + uuid4().hex + '.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if os.path.lexists(path) and regular_file(path).st_nlink != 1:
            raise ValueError('The desktop settings must not have a file alias.')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def remember_directory(directory, settings=None):
    directory = guard_data_directory(directory).resolve(strict=True)
    if not (directory / 'library.sqlite').is_file() or (directory / '.restore-incomplete').exists():
        raise ValueError('Open a complete library before remembering its location.')
    _update('active_data_dir', str(directory), settings)


def remember_interface_language(language, settings=None):
    if type(language) is not str or language not in UI_LANGUAGES:
        raise ValueError('Choose English or Ukrainian for the desktop interface.')
    _update('ui_language', language, settings)


def remember_audio_runtime(directory, settings=None):
    """Select only the existing exact, locally prepared FFmpeg inventory."""
    from .audio.runtime import trusted_directory, verify_runtime
    root = trusted_directory(Path(directory))
    verify_runtime(root)
    _update('audio_runtime', str(root), settings)

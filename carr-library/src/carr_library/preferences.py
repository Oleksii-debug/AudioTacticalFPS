"""Local desktop choices, with the existing library-location format preserved."""
import json
import os
from pathlib import Path
from uuid import uuid4

from .data_paths import guard_data_directory


def preference_file():
    from platformdirs import user_config_path
    return user_config_path('Universal Research Library', appauthor=False, roaming=False) / 'settings.json'


def selected_directory(settings=None):
    path = Path(settings) if settings is not None else preference_file()
    # A missing settings file means first run; a dangling link or a failed
    # lookup is not permission to substitute a different library.
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64_000:
        raise ValueError('The desktop settings file is invalid.')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or set(value) != {'version', 'active_data_dir'} or value['version'] != 1:
        raise ValueError('The desktop settings format is unsupported.')
    directory = value['active_data_dir']
    if not isinstance(directory, str) or not directory or len(directory) > 32767 or '\x00' in directory:
        raise ValueError('The saved library location is invalid.')
    directory = Path(directory)
    if not directory.is_absolute():
        raise ValueError('The saved library location must be absolute.')
    return guard_data_directory(directory)


def remember_directory(directory, settings=None):
    directory = guard_data_directory(directory).resolve(strict=True)
    if not (directory / 'library.sqlite').is_file() or (directory / '.restore-incomplete').exists():
        raise ValueError('Open a complete library before remembering its location.')
    path = Path(settings) if settings is not None else preference_file()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('The desktop settings must not be a link.')
    temporary = path.with_name('settings-' + uuid4().hex + '.tmp')
    from .audio.jobs import _close_stage_resource, _finish_owned_stage

    parent = path.parent.stat()
    parent_identity = (parent.st_dev, parent.st_ino)
    owner = primary = None
    try:
        with _close_stage_resource(temporary.open('x', encoding='utf-8'),
                                   label='Library location settings stream') as stream:
            info = os.fstat(stream.fileno())
            owner = (info.st_dev, info.st_ino)
            json.dump({'version': 1, 'active_data_dir': str(directory)}, stream, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        owner = None  # The completed rename consumed our staging path.
    except BaseException as error:
        primary = error
        raise
    finally:
        _finish_owned_stage(temporary, owner, parent_identity, primary)


def interface_preference_file():
    """Keep the interface choice separate from the historical library setting."""
    return preference_file().with_name('interface-language.json')


def selected_interface_language(settings=None):
    from .audio.jobs import read_json

    path = Path(settings) if settings is not None else interface_preference_file()
    # A fresh profile can lack the complete config directory. lstat still
    # observes a dangling link, which the canonical reader must reject.
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    value = read_json(path, limit=4096)
    if (type(value) is not dict or set(value) != {'version', 'ui_language'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['ui_language']) is not str
            or value['ui_language'] not in ('en', 'uk')):
        raise ValueError('The interface language settings format is unsupported.')
    return value['ui_language']


def remember_interface_language(language, settings=None):
    """Save an explicit selection; report an observed value after a write error.

    True means the writer reported an OS error while strict readback still
    observes the selected value. It does not assert which write phase failed.
    An unchanged valid choice is a no-op. Malformed language-only settings are
    replaced only by this explicit user action, never by startup.
    """
    from .audio.jobs import atomic_json, checked_directory

    if type(language) is not str or language not in ('en', 'uk'):
        raise ValueError('Choose English or Ukrainian for the desktop interface.')
    path = Path(settings) if settings is not None else interface_preference_file()
    try:
        if selected_interface_language(path) == language:
            return False
    except (OSError, ValueError, RuntimeError):
        # The explicit new choice may replace malformed preference bytes.
        # The canonical writer independently refuses links or an unsafe path.
        pass
    existing = path.parent
    while True:
        try:
            existing.lstat()
        except FileNotFoundError:
            if existing == existing.parent:
                raise
            existing = existing.parent
        else:
            checked_directory(existing)
            break
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    checked_directory(path.parent)
    try:
        atomic_json(path, {'version': 1, 'ui_language': language}, limit=4096)
    except OSError:
        try:
            if selected_interface_language(path) == language:
                return True
        except (OSError, ValueError, RuntimeError):
            pass
        raise
    return False

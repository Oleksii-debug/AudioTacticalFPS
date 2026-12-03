"""Explicit machine-local selection of the existing pinned FFmpeg runtime.

No executable is imported, launched or downloaded here. This user preference
is outside libraries, portable projects and their backup/sync inventories.
It contains no consent to acquire a different build or to redistribute one.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re

from filelock import FileLock, Timeout

from ..data_paths import guard_data_directory
from .jobs import atomic_json, checked_directory, read_json_bytes, regular_file
from .model_manifest import _unique_object, local_path
from . import runtime

MAX_SETTINGS_BYTES = 16 * 1024
SHA256 = re.compile(r'[0-9a-f]{64}')
RECOVERY = 'Open Local engine profiles, Local audio component to review or forget the saved selection.'


def preference_file():
    from platformdirs import user_config_path
    return user_config_path('Universal Research Library', appauthor=False, roaming=False) / 'local-audio.json'


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Local audio verification cancelled.')


@dataclass(frozen=True)
class RuntimeSelection:
    directory: str
    manifest_sha256: str
    archive_sha256: str
    source_commit: str

    @classmethod
    def from_dict(cls, value):
        if type(value) is not dict or set(value) != set(cls.__dataclass_fields__):
            raise ValueError('The saved local audio selection has unsupported fields.')
        directory = value['directory']
        if (type(directory) is not str or not directory or len(directory) > 4096
                or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in directory)
                or not Path(directory).is_absolute()):
            raise ValueError('The saved local audio directory must be an absolute local path.')
        directory.encode('utf-8')
        # Inspect the original spelling before resolving aliases. Missing files
        # remain visible in settings, but cannot be admitted for execution.
        if str(local_path(directory, must_exist=False)) != directory:
            raise ValueError('The saved local audio path needs a new explicit review.')
        if (type(value['manifest_sha256']) is not str or not SHA256.fullmatch(value['manifest_sha256'])
                or value['archive_sha256'] != runtime.FFMPEG_ARCHIVE_SHA256
                or value['source_commit'] != runtime.FFMPEG_SOURCE_COMMIT):
            raise ValueError('The saved local audio selection belongs to a different reviewed build.')
        return cls(**value)


@dataclass(frozen=True)
class SelectionSnapshot:
    selection: RuntimeSelection | None
    sha256: str | None
    error: str | None = None


class LocalRuntimeStore:
    """One bounded preference with compare-before-commit and retained assets."""
    def __init__(self, path=None):
        requested = Path(path) if path is not None else preference_file()
        if not requested.is_absolute():
            raise ValueError('Local audio preferences require an absolute local path.')
        guard_data_directory(requested.parent, purpose='local component settings')
        self.path = local_path(requested, must_exist=False)
        self._directory_identity = None
        if self.path.parent.exists():
            self._root()

    def _root(self, *, create=False):
        parent = checked_directory(self.path.parent, create=create)
        info = parent.stat()
        identity = info.st_dev, info.st_ino
        if self._directory_identity is None:
            self._directory_identity = identity
        elif self._directory_identity != identity:
            raise ValueError('The local audio preferences directory changed.')
        return parent

    def snapshot(self):
        if self.path.parent.exists():
            self._root()
        if not os.path.lexists(self.path):
            return SelectionSnapshot(None, None)
        raw = read_json_bytes(self.path, limit=MAX_SETTINGS_BYTES)
        digest = hashlib.sha256(raw).hexdigest()
        try:
            def nonfinite(_):
                raise ValueError('Nonfinite local audio preference value.')
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                               parse_constant=nonfinite)
            if (type(value) is not dict or set(value) != {'schema', 'settings_directory', 'selection'}
                    or type(value['schema']) is not int or value['schema'] != 1
                    or value['settings_directory'] != str(self.path.parent)):
                raise ValueError('Unsupported or relocated local audio preferences.')
            selection = (RuntimeSelection.from_dict(value['selection'])
                         if value['selection'] is not None else None)
            return SelectionSnapshot(selection, digest)
        except (ValueError, TypeError, UnicodeError, OSError):
            # A bounded ordinary file can be explicitly repaired or forgotten.
            # Its digest is still required, so a newer choice is never replaced.
            return SelectionSnapshot(None, digest, 'The saved local audio selection needs review. ' + RECOVERY)

    def inspect(self, directory, *, cancelled=lambda: False):
        _cancel(cancelled)
        original = Path(directory)
        if not original.is_absolute():
            raise ValueError('Choose an absolute local audio runtime directory.')
        root = runtime.trusted_directory(original)
        with runtime.retained_runtime(root, cancelled=cancelled) as (_, digest, _):
            return RuntimeSelection(str(root), digest, runtime.FFMPEG_ARCHIVE_SHA256,
                                    runtime.FFMPEG_SOURCE_COMMIT)

    @contextmanager
    def _writer(self):
        self._root(create=True)
        lock_path = self.path.with_name(self.path.name + '.lock')

        def lock_admission():
            self._root()
            if os.path.lexists(lock_path) and regular_file(lock_path).st_nlink != 1:
                raise ValueError('The local audio preferences lock cannot have hard-link aliases.')

        lock_admission()
        try:
            with FileLock(str(lock_path), timeout=0):
                lock_admission()
                yield
        except Timeout as error:
            raise RuntimeError('Local audio preferences are being changed by another operation; retry.') from error

    def _current(self, expected_sha256, cancelled):
        _cancel(cancelled)
        if self.snapshot().sha256 != expected_sha256:
            raise ValueError('The saved audio selection changed. Refresh and review the current choice.')

    def _value(self, selection):
        return {'schema': 1, 'settings_directory': str(self.path.parent),
                'selection': asdict(selection) if selection is not None else None}

    def activate(self, reviewed, *, expected_sha256, cancelled=lambda: False):
        if type(reviewed) is not RuntimeSelection:
            raise ValueError('Review the local audio component before selecting it.')
        selected = RuntimeSelection.from_dict(asdict(reviewed))
        self._current(expected_sha256, cancelled)
        with runtime.retained_runtime(selected.directory,
                expected_manifest_sha256=selected.manifest_sha256, cancelled=cancelled) as (_, _, recheck):
            with self._writer():
                def guard():
                    self._current(expected_sha256, cancelled)
                    recheck()
                atomic_json(self.path, self._value(selected), guard=guard, limit=MAX_SETTINGS_BYTES)
        return selected

    def forget(self, *, expected_sha256, cancelled=lambda: False):
        self._current(expected_sha256, cancelled)
        with self._writer():
            atomic_json(self.path, self._value(None),
                        guard=lambda: self._current(expected_sha256, cancelled), limit=MAX_SETTINGS_BYTES)

    def resolve(self, *, cancelled=lambda: False):
        snapshot = self.snapshot()
        if snapshot.error:
            raise ValueError(snapshot.error)
        if snapshot.selection is None:
            return None
        selected = snapshot.selection
        try:
            with runtime.retained_runtime(selected.directory,
                    expected_manifest_sha256=selected.manifest_sha256,
                    cancelled=cancelled):
                self._current(snapshot.sha256, cancelled)
                return Path(selected.directory) / 'ffmpeg.exe'
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError) as error:
            raise ValueError('The saved local audio component is unavailable or changed. ' + RECOVERY) from error


def selected_ffmpeg():
    return LocalRuntimeStore().resolve()

"""Passive typed backup for consent assertions and prepared reference PCM.

Runtime admission pointers, engine installations and owner package stores are
not portable state. Restoring these bytes never authorizes a runtime or voice.
"""
from contextlib import contextmanager
from pathlib import PurePosixPath

from .audio.voice_references import (
    DIRECTORY, MAX_REFERENCES, MAX_REFERENCE_BYTES, MAX_TOTAL_REFERENCE_BYTES,
    MAX_DOCUMENT_BYTES, VoiceReferenceService, _ID, _present, _cancel,
)

MAX_FILES = MAX_REFERENCES * 2
MAX_SNAPSHOT_BYTES = MAX_TOTAL_REFERENCE_BYTES + MAX_REFERENCES * MAX_DOCUMENT_BYTES


def _parts(relative):
    if type(relative) is not str or '\\' in relative or '\x00' in relative:
        return ()
    parts = PurePosixPath(relative).parts
    if '/'.join(parts) != relative or parts[:3] != ('state', 'audio', 'voice-references'):
        return ()
    return parts


def state_path(relative):
    parts = _parts(relative)
    return bool(len(parts) == 5 and _ID.fullmatch(parts[3])
                and parts[4] in ('review.json', 'reference.wav'))


def state_limit(relative):
    if not state_path(relative):
        raise ValueError('Unsupported voice reference backup path.')
    return MAX_DOCUMENT_BYTES if relative.endswith('/review.json') else MAX_REFERENCE_BYTES


def state_paths(library_root, *, cancelled=lambda: False):
    service = VoiceReferenceService(library_root)
    if not _present(service.directory):
        return ()
    result = []
    for record, _ in service._records(cancelled):
        _cancel(cancelled)
        directory = service._path(record['id'])
        result.append(directory / 'review.json')
        path = directory / 'reference.wav'
        if record['state'] != 'deleted' and _present(path):
            result.append(path)
    if len(result) > MAX_FILES:
        raise ValueError('Voice reference snapshot exceeds its file-count budget.')
    return tuple(sorted(result))


@contextmanager
def snapshot_guard(library_root, *, cancelled=lambda: False):
    service = VoiceReferenceService(library_root)
    _cancel(cancelled)
    if not _present(service.directory):
        yield
        return
    with service._lock():
        _cancel(cancelled)
        yield


def validate_state_tree(library_root, *, cancelled=lambda: False):
    service = VoiceReferenceService(library_root)
    if not _present(service.directory):
        return ()
    before = state_paths(library_root, cancelled=cancelled)
    identities = []
    for record, _ in service._records(cancelled):
        _cancel(cancelled)
        service._verify_audio(record, cancelled)
        identities.append(record['id'])
    if state_paths(library_root, cancelled=cancelled) != before:
        raise ValueError('Voice reference inventory changed during passive validation.')
    service._root()
    return tuple(identities)

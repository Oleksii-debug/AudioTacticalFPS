"""Preserve provider choices in backups and explicitly rebind restored choices.

The portable bytes use the existing preference schema. Their original root and
exact profile fingerprints stay intact until review. Restoring preferences
never creates current connection profiles or task execution authority.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .ingest.writer_guard import exclusive_writer
from .provider_preferences import (
    FILENAME, MAX_BYTES, MAX_PROJECTS, SCHEMA, ProviderPreferences,
    _identity, decode_preferences, physical_root_scope, _ensure_physical_root_scope,
)
from .providers import ProfileStore, ProviderError, _atomic_json, _json
from .security._files import directory, read_bytes


def validate_preferences_bytes(raw):
    """Validate the existing schema without activating or visiting its old root."""
    value = decode_preferences(raw)
    origin = value['library_root']
    projects = tuple(sorted((_identity(name), ProviderPreferences.from_dict(prefs))
                            for name, prefs in value['projects'].items()))
    return origin, projects


@dataclass(frozen=True)
class PreferenceImportReview:
    root: Path
    root_identity: tuple[int, int]
    source_library_root: str
    source_sha256: str
    projects: tuple[tuple[str, ProviderPreferences], ...]


@dataclass(frozen=True)
class PreferenceImportResult:
    path: Path
    sha256: str
    warning: str = ''


def review_restored_preferences(root):
    """Read an inert restored record; no profile, secret or network is consulted."""
    root = directory(root)
    before = root.stat()
    raw = read_bytes(root / FILENAME, MAX_BYTES)
    origin, projects = validate_preferences_bytes(raw)
    after = directory(root).stat()
    identity = before.st_dev, before.st_ino
    if (after.st_dev, after.st_ino) != identity:
        raise ProviderError('The restored library changed during preference review.')
    value = decode_preferences(raw)
    if (value['schema'] == SCHEMA and origin == str(root)
            and value['root_scope'] == physical_root_scope(root)):
        raise ProviderError('These preferences already belong to this library; use the normal settings editor.')
    return PreferenceImportReview(root, identity, origin, sha256(raw).hexdigest(), projects)


def apply_restored_preferences(review, choices):
    """Publish explicitly reviewed modes/defaults against current local profiles.

    ``choices`` is a tuple of (project, ProviderPreferences) for every reviewed
    scope. The caller must display these choices and obtain an explicit user
    decision. Old profile IDs/fingerprints are suggestions only: every selected
    account must exist with its exact current fingerprint and task capability.
    This function never imports profiles, task reviews, credentials or grants.
    """
    if type(review) is not PreferenceImportReview or type(choices) is not tuple:
        raise ProviderError('Review the restored provider choices before applying them.')
    if (len(choices) > MAX_PROJECTS
            or any(type(row) is not tuple or len(row) != 2 or type(row[0]) is not str
                   or type(row[1]) is not ProviderPreferences for row in choices)):
        raise ProviderError('Choose typed provider preferences for every restored scope.')
    projects = tuple(sorted(((_identity(name), prefs) for name, prefs in choices),
                            key=lambda row: row[0]))
    names = tuple(name for name, _ in projects)
    if len(set(names)) != len(names) or names != tuple(name for name, _ in review.projects):
        raise ProviderError('Review each restored preference scope exactly once.')
    with exclusive_writer(review.root, timeout=10):
        if review_restored_preferences(review.root) != review:
            raise ProviderError('Restored provider preferences changed; review them again.')
        profiles = ProfileStore(review.root / 'api-connections.json').profiles()
        for _, prefs in projects:
            for selected in prefs.allowed:
                selected.current(profiles)
            for capability, selected in prefs.defaults:
                if capability not in selected.current(profiles).capabilities:
                    raise ProviderError('The selected current account does not support this task.')
        value = {'schema': SCHEMA, 'library_root': str(review.root),
                 'root_scope': _ensure_physical_root_scope(review.root),
                 'projects': {name: prefs.to_dict() for name, prefs in projects}}
        raw = _json(value)
        validate_preferences_bytes(raw)
        # Refuse changes during current-profile validation too. The writer is
        # shared with the normal profile/preference editor and backup producer.
        if review_restored_preferences(review.root) != review:
            raise ProviderError('Restored provider preferences changed; review them again.')
        path = review.root / FILENAME
        synchronized = _atomic_json(path, value)
        warning = ('' if synchronized is not False else
                   'Preferences were published, but directory synchronization failed. Review them before use.')
        return PreferenceImportResult(path, sha256(raw).hexdigest(), warning)

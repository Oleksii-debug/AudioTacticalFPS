"""Non-secret provider defaults and explicit per-task network mode.

A default selects an exact saved account; it is never permission to send data.
Moved/restored preferences remain byte-for-byte history and are inactive until
the user saves a fresh choice in that library. No credential or operation ledger
is read or created by this module.
"""
from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import re

from .providers import ProviderError, ProviderProfile, ProfileStore, _atomic_json, _digest, _plain
from .security._files import json_value, read_bytes


PREFERENCES_FILE = 'api-preferences.json'
MAX_PREFERENCES_BYTES = 16 * 1024
MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')
CAPABILITIES = ('llm', 'tts', 'transcription', 'music', 'sound_effects', 'translation', 'ocr', 'voice_cloning')
_ID = re.compile(r'[a-zA-Z0-9_-]{1,100}')
_SHA = re.compile(r'[0-9a-f]{64}')


def validate_mode(profile, mode):
    """Admit only the selected account's route, without a fallback provider."""
    if not isinstance(profile, ProviderProfile) or type(mode) is not str or mode not in MODES:
        raise ProviderError('Choose an explicit task mode and saved provider profile.')
    if not profile.local and mode == 'LOCAL_ONLY':
        raise ProviderError('LOCAL ONLY blocks remote requests. Explicitly choose APPROVED REMOTE or HYBRID for this task.')
    if profile.local and mode == 'APPROVED_REMOTE':
        raise ProviderError('This is a local service. Choose LOCAL ONLY or HYBRID; no provider will be substituted.')
    return mode


def validate_preferences(value):
    if (type(value) is not dict or set(value) != {'version', 'root_scope', 'mode', 'defaults'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['root_scope']) is not str or not _SHA.fullmatch(value['root_scope'])
            or type(value['mode']) is not str or value['mode'] not in MODES
            or type(value['defaults']) is not dict or set(value['defaults']) - set(CAPABILITIES)):
        raise ProviderError('Unsupported provider defaults. Review these settings before running a task.')
    for capability, row in value['defaults'].items():
        if (type(row) is not dict or set(row) != {'profile_id', 'profile_fingerprint'}
                or type(row['profile_id']) is not str or not _ID.fullmatch(row['profile_id'])
                or type(row['profile_fingerprint']) is not str or not _SHA.fullmatch(row['profile_fingerprint'])):
            raise ProviderError('A provider default must identify one exact saved account.')
    return value


def decode_preferences(raw):
    """Strict inert decoder shared with the existing complete-backup producer."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_PREFERENCES_BYTES:
        raise ProviderError('Provider defaults exceed their file budget.')
    try:
        return validate_preferences(json_value(raw, maximum=MAX_PREFERENCES_BYTES))
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ProviderError('Provider defaults are invalid. No default provider or remote mode was enabled.') from None


class ProviderPreferences:
    def __init__(self, root):
        self.root = _plain(Path(root).absolute(), directory=True)
        self.path = self.root / PREFERENCES_FILE
        self.profiles = ProfileStore(self.root / 'api-connections.json')
        self.warning = ''

    def _scope(self):
        root = _plain(self.root, directory=True)
        info = root.stat()
        return _digest({'path': os.path.normcase(str(root)), 'device': info.st_dev, 'inode': info.st_ino})

    def read(self):
        _plain(self.root, directory=True)
        try:
            self.path.lstat()
        except FileNotFoundError:
            return {'version': 1, 'root_scope': self._scope(), 'mode': 'LOCAL_ONLY', 'defaults': {}}
        try:
            return decode_preferences(read_bytes(self.path, MAX_PREFERENCES_BYTES))
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            raise ProviderError('Provider defaults cannot be read safely. Review the settings before running a task.') from None

    def effective(self):
        value = self.read()
        inactive = value['root_scope'] != self._scope()
        return {'mode': 'LOCAL_ONLY' if inactive else value['mode'],
                'defaults': {} if inactive else deepcopy(value['defaults']),
                'restored_inactive': inactive}

    def get_default(self, capability):
        if capability not in CAPABILITIES:
            raise ProviderError('Choose a supported provider capability.')
        row = self.effective()['defaults'].get(capability)
        if row is None:
            return None
        profile = next((p for p in self.profiles.profiles() if p.id == row['profile_id']), None)
        if (profile is None or profile.fingerprint != row['profile_fingerprint']
                or capability not in profile.capabilities):
            raise ProviderError('The default provider account changed or was removed. Select an account explicitly; no fallback was chosen.')
        return profile

    def selection(self, capability, *, profile=None, mode=None):
        """Resolve an explicit task override or the exact saved default."""
        if capability not in CAPABILITIES:
            raise ProviderError('Choose a supported provider capability.')
        effective = self.effective()
        selected = self.get_default(capability) if profile is None else profile
        if not isinstance(selected, ProviderProfile) or capability not in selected.capabilities:
            raise ProviderError('Choose an explicit saved account for this task capability.')
        current = next((p for p in self.profiles.profiles() if p.id == selected.id), None)
        if current is None or current.fingerprint != selected.fingerprint:
            raise ProviderError('The selected provider account changed or was removed. Review it again.')
        return selected, validate_mode(selected, effective['mode'] if mode is None else mode)

    def save(self, *, mode, defaults, expected=None):
        """Save a reviewed selection atomically; this grants no task authority."""
        from .ingest.writer_guard import exclusive_writer
        self.warning = ''
        value = {'version': 1, 'root_scope': self._scope(), 'mode': mode, 'defaults': deepcopy(defaults)}
        validate_preferences(value)
        with exclusive_writer(self.root, timeout=10):
            prior = self.read()
            if expected is not None and (type(expected) is not str or _digest(prior) != expected):
                raise ProviderError('Provider defaults changed while the dialog was open. Reopen them before saving.')
            profiles = {p.id: p for p in self.profiles.profiles()}
            for capability, row in value['defaults'].items():
                selected = profiles.get(row['profile_id'])
                if (selected is None or selected.fingerprint != row['profile_fingerprint']
                        or capability not in selected.capabilities):
                    raise ProviderError('A selected default account changed or was removed. Review the settings again.')
            if self._scope() != value['root_scope']:
                raise ProviderError('The selected library changed before settings were saved.')
            synced = _atomic_json(self.path, value)
            if synced is False:
                self.warning = ('Provider defaults were published, but directory synchronization failed. '
                                'Reopen settings and review the saved choices.')
        return deepcopy(value)

    def set_default(self, capability, profile, *, mode=None):
        if capability not in CAPABILITIES:
            raise ProviderError('Choose a supported provider capability.')
        current = self.read()
        effective = self.effective()
        defaults = effective['defaults']
        if profile is None:
            defaults.pop(capability, None)
        elif isinstance(profile, ProviderProfile) and capability in profile.capabilities:
            defaults[capability] = {'profile_id': profile.id, 'profile_fingerprint': profile.fingerprint}
        else:
            raise ProviderError('Choose a saved profile supporting this capability.')
        return self.save(mode=effective['mode'] if mode is None else mode, defaults=defaults, expected=_digest(current))

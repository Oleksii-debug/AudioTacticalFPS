"""Saved provider choices are preferences, never task or network permission.

A default binds a capability to the exact saved account. Changing or removing
that account leaves a stale choice which must be reviewed, not silently routed
to another account. An explicit task override never replaces the saved default.
"""
from pathlib import Path
import re

from .providers import CAPABILITIES, ProfileStore, ProviderError, ProviderProfile, _atomic_json, _plain
from .security._files import json_value, read_bytes
from .ingest.writer_guard import exclusive_writer


SCHEMA = 'carr-provider-defaults/1'
FILENAME = 'api-provider-defaults.json'
MAX_BYTES = 16 * 1024
STALE_DEFAULT = ('The saved default connection changed or was removed. '
                 'Choose a current profile and set the default again, or clear this default. '
                 'No other account was selected automatically.')
STALE_OVERRIDE = ('The selected connection changed or was removed. '
                  'Select its current profile and review the task again.')


def _capability(value):
    if type(value) is not str or value not in CAPABILITIES | {'translation'}:
        raise ProviderError('Choose a supported provider task capability.')
    return value


def decode_preferences(raw):
    """Validate portable non-authorizing references without resolving accounts."""
    try:
        value = json_value(raw, maximum=MAX_BYTES)
        if (type(value) is not dict or set(value) != {'schema', 'active_capability', 'defaults'}
                or value['schema'] != SCHEMA or type(value['defaults']) is not dict):
            raise ValueError
        if value['active_capability'] is not None:
            _capability(value['active_capability'])
        for capability, reference in value['defaults'].items():
            _capability(capability)
            if (type(reference) is not dict or set(reference) != {'profile_id', 'profile_fingerprint'}
                or type(reference['profile_id']) is not str
                or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', reference['profile_id'])
                or type(reference['profile_fingerprint']) is not str
                or not re.fullmatch(r'[0-9a-f]{64}', reference['profile_fingerprint'])):
                raise ValueError
        return value
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise ProviderError('Saved provider defaults are invalid or exceed their resource budget. No default was used.') from None


class ProviderDefaults:
    def __init__(self, root):
        self.root = _plain(Path(root).absolute(), directory=True)
        self.path = self.root / FILENAME
        self.store = ProfileStore(self.root / 'api-connections.json')
        self.warning = ''

    def snapshot(self):
        try:
            _plain(self.path)
            try:
                self.path.lstat()
            except FileNotFoundError:
                return {'schema': SCHEMA, 'active_capability': None, 'defaults': {}}
            return decode_preferences(read_bytes(self.path, MAX_BYTES))
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            raise ProviderError('Saved provider defaults are invalid or exceed their resource budget. No default was used.') from None

    def _current(self, capability, reference, *, default):
        profile = next((item for item in self.store.profiles() if item.id == reference['profile_id']), None)
        if (profile is None or profile.fingerprint != reference['profile_fingerprint']
                or capability not in profile.capabilities):
            raise ProviderError(STALE_DEFAULT if default else STALE_OVERRIDE)
        return profile

    def resolve(self, capability, *, override=None):
        """Resolve one reviewed choice without reading a key or granting consent."""
        capability = _capability(capability)
        if override is not None:
            if type(override) is not ProviderProfile:
                raise ProviderError('Choose an exact saved profile for the task override.')
            return self._current(capability, {'profile_id': override.id,
                'profile_fingerprint': override.fingerprint}, default=False)
        reference = self.snapshot()['defaults'].get(capability)
        if reference is None:
            raise ProviderError('No default connection is saved for this capability. Select a profile for this task.')
        return self._current(capability, reference, default=True)

    def _write(self, value):
        self.warning = ''
        if _atomic_json(self.path, value) is False:
            self.warning = ('The default preference was saved, but directory synchronization failed. '
                            'Review the setting before closing the application.')

    def set_default(self, capability, profile):
        capability = _capability(capability)
        with exclusive_writer(self.root, timeout=10):
            current = self.resolve(capability, override=profile)
            value = self.snapshot()
            value['defaults'][capability] = {'profile_id': current.id,
                                             'profile_fingerprint': current.fingerprint}
            value['active_capability'] = capability
            self._write(value)
        return current

    def clear_default(self, capability):
        capability = _capability(capability)
        with exclusive_writer(self.root, timeout=10):
            value = self.snapshot()
            value['defaults'].pop(capability, None)
            value['active_capability'] = capability
            self._write(value)

    def remember_capability(self, capability):
        """Remember the visible task kind without changing any default account."""
        capability = _capability(capability)
        with exclusive_writer(self.root, timeout=10):
            value = self.snapshot()
            if value['active_capability'] != capability:
                value['active_capability'] = capability
                self._write(value)

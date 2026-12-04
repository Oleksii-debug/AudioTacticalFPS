"""Opt-in capability gateway. No network, credentials or charges at import time.

Non-secret profiles are separate from the OS vault. Every operation is bound to
the exact profile and payload, with a durable reservation before any request.
An uncertain result is never retried automatically. Transport has no proxies,
redirects or executable provider responses. Money is integer millionths of the
approval's currency; reported estimates are never represented as actual bills.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from contextlib import contextmanager, ExitStack
from hashlib import sha256
from html import unescape
import ctypes
from ctypes import wintypes
import http.client
import io
import ipaddress
import json
import math
import os
from pathlib import Path
import re
from select import select
import socket
import sqlite3
import ssl
import tempfile
from time import monotonic, time
from typing import Protocol
from urllib.parse import quote, urlencode, urlsplit
import uuid


MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 128 * 1024 * 1024
# Local chat proposals are text, not binary audio. Bound them before JSON decoding.
MAX_LOCAL_LLM_RESPONSE = 4 * 1024 * 1024
# CPU-only local models may need minutes before sending a non-streaming reply.
# Keep these budgets separate from remote transports and language discovery.
LOCAL_LLM_TOTAL_SECONDS = 300
# A bounded 5000-character local translation can be slow on CPU-only models.
LOCAL_TRANSLATION_TOTAL_SECONDS = 600
_LOCAL_LLM_HEADER_POLL = 0.2
_ID = re.compile(r'[a-zA-Z0-9_-]{1,100}')
CAPABILITIES = {'llm', 'tts', 'music', 'sound_effects'}
GOOGLE_TRANSLATION_ENDPOINT = 'https://translation.googleapis.com/language/translate/v2'
MAX_TRANSLATION_RESPONSE = 1024 * 1024
_LANGUAGE = re.compile(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}')
_ADVANCED_LANGUAGE = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,3}')
GOOGLE_TRANSLATION_PROVIDERS = ('google-translation-v2', 'google-translation-v3')
LOCAL_TRANSLATION_PROVIDER = 'libretranslate-local'
QWEN_TRANSLATION_PROVIDER = 'qwen-local-translation'
QWEN3_TRANSLATION_PROVIDER = 'qwen3-local-translation'
HYMT3_TRANSLATION_PROVIDER = 'hymt3-local-draft'
LOCAL_TRANSLATION_PROVIDERS = (LOCAL_TRANSLATION_PROVIDER, QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER, HYMT3_TRANSLATION_PROVIDER)
TRANSLATION_PROVIDERS = (*GOOGLE_TRANSLATION_PROVIDERS, *LOCAL_TRANSLATION_PROVIDERS)


class ProviderError(ValueError):
    """Safe to display: never includes keys, transmitted text or server bodies."""



def google_v3_parent(endpoint):
    """Fixed Google authority; numeric projects make model receipts unambiguous."""
    if (not isinstance(endpoint, str) or not re.fullmatch(
            r'https://translation\.googleapis\.com(?::443)?/v3/projects/'
            r'[1-9][0-9]{0,19}/locations/[a-z][a-z0-9-]{0,62}', endpoint)):
        raise ProviderError('Advanced v3 requires the official HTTPS endpoint, an explicit numeric project and a location.')
    return urlsplit(endpoint).path[len('/v3/'):]


def _unique_json(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate JSON field.')
        value[key] = item
    return value


def google_oauth_credential(token, expires, endpoint):
    """Make an endpoint-bound IAM/ADC access-token record for the OS vault only.

    The caller supplies the real expiry. No ADC files, account discovery,
    subprocess, refresh token or token-exchange network call is used here.
    """
    google_v3_parent(endpoint)
    if (not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{8,2200}', token)
            or token.startswith('AIza')):
        raise ProviderError('Enter an OAuth access token, not an API key, JSON key file or refresh token.')
    if isinstance(expires, str):
        try:
            stamp = datetime.fromisoformat(expires.replace('Z', '+00:00'))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError
            expires = stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            raise ProviderError('Enter the actual OAuth expiry with a UTC offset, such as 2026-11-27T15:30:00Z.') from None
    current = time()
    if (type(expires) not in (int, float) or not math.isfinite(expires)
            or not current < expires <= current + 12 * 3600):
        raise ProviderError('Enter the real future OAuth expiry, at most twelve hours from now.')
    result = _json({'schema': 'carr-google-oauth/1', 'access_token': token,
                    'expires_at': expires, 'endpoint': endpoint})
    if len(result) > 2400:
        raise ProviderError('The OAuth credential record exceeds the Windows vault byte limit.')
    return result.decode('utf-8')


def google_oauth_token(record, endpoint):
    """Validate only the explicitly supplied, bounded vault record."""
    try:
        if not isinstance(record, str) or not 1 <= len(record) <= 2400:
            raise ValueError
        value = json.loads(record, object_pairs_hook=_unique_json,
                           parse_constant=lambda item: (_ for _ in ()).throw(ValueError()))
        if (type(value) is not dict or set(value) != {'schema', 'access_token', 'expires_at', 'endpoint'}
                or value['schema'] != 'carr-google-oauth/1' or value['endpoint'] != endpoint):
            raise ValueError
        google_oauth_credential(value['access_token'], value['expires_at'], endpoint)
        return value['access_token'], value['expires_at']
    except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        raise ProviderError('Advanced v3 needs a current endpoint-bound OAuth token and its real expiry. No automatic refresh was attempted.') from None


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _digest(value):
    return sha256(_json(value)).hexdigest()


def _plain(path, *, directory=False):
    path = Path(path)
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ProviderError('Symbolic links are not accepted for connection settings.')
    if path.exists() and not (path.is_dir() if directory else path.is_file()):
        raise ProviderError('Expected a regular local settings file or directory.')
    return path


def _atomic_json(path, value):
    from .security._files import atomic_write, component, directory, sync_directory
    path = Path(path)
    try:
        path = directory(path.parent) / component(path.name)
        raw = _json(value)
        if len(raw) > MAX_REQUEST:
            raise ProviderError('Connection settings exceed their resource budget.')
        atomic_write(path, raw, prefix='.connections-', sync_parent=False)
    except ProviderError:
        raise
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise ProviderError('Connection settings could not be saved securely.') from None
    # The new settings are already visible. Do not compensate by deleting the
    # new key if synchronizing the directory fails after publication.
    try:
        sync_directory(path.parent)
    except OSError:
        return False
    return True


@dataclass(frozen=True)
class ProviderProfile:
    id: str
    name: str
    provider: str
    endpoint: str
    model: str
    capabilities: tuple[str, ...]
    credential_ref: str | None = None
    local: bool = False

    def __post_init__(self):
        if not isinstance(self.id, str) or not _ID.fullmatch(self.id):
            raise ProviderError('Invalid profile identifier.')
        for text in (self.name, self.model):
            if (not isinstance(text, str) or not 1 <= len(text) <= 200
                    or any(ord(c) < 32 or 0x7f <= ord(c) <= 0x9f
                           or 0xd800 <= ord(c) <= 0xdfff or c in '\u2028\u2029' for c in text)):
                raise ProviderError('Profile name and model must be plain text.')
        if self.provider not in ('elevenlabs', 'openai-compatible', *TRANSLATION_PROVIDERS):
            raise ProviderError('This provider adapter is not installed.')
        if (not isinstance(self.capabilities, tuple) or not self.capabilities
                or any(not isinstance(value, str) for value in self.capabilities)
                or set(self.capabilities) - (CAPABILITIES | {'translation'}) or len(set(self.capabilities)) != len(self.capabilities)):
            raise ProviderError('Select supported, distinct capabilities.')
        if self.provider == 'openai-compatible' and self.capabilities != ('llm',):
            raise ProviderError('The compatible adapter currently supports text reasoning only.')
        if self.provider == 'elevenlabs' and set(self.capabilities) - {'tts', 'music', 'sound_effects'}:
            raise ProviderError('The speech/music adapter only supports speech, music and sound effects.')
        if self.provider == 'google-translation-v2' and (
                self.capabilities != ('translation',) or self.model != 'nmt'
                or self.local or self.endpoint != GOOGLE_TRANSLATION_ENDPOINT):
            raise ProviderError('Google Basic v2 requires the official Translation endpoint, model nmt and translation capability.')
        if self.provider == 'google-translation-v3':
            google_v3_parent(self.endpoint)
            if self.capabilities != ('translation',) or self.model != 'general/nmt' or self.local:
                raise ProviderError('Google Advanced v3 requires the NMT model, translation capability and an IAM/ADC OAuth token.')
        if self.provider in LOCAL_TRANSLATION_PROVIDERS and (
                self.capabilities != ('translation',) or self.local is not True
                or self.credential_ref is not None):
            raise ProviderError('The local translator requires explicit loopback translation without credentials.')
        if self.provider == QWEN_TRANSLATION_PROVIDER:
            from .assistant.translation_qwen import MODEL
            if self.model != MODEL:
                raise ProviderError('Select the reviewed Qwen 2.5 7B Q4_K_M model alias.')
        if self.provider == QWEN3_TRANSLATION_PROVIDER:
            from .assistant.translation_qwen3 import MODEL
            if self.model != MODEL:
                raise ProviderError('Select the fixed Qwen3 8B Q6_K non-thinking model alias.')
        if self.provider == HYMT3_TRANSLATION_PROVIDER:
            from .assistant.translation_hymt3 import MODEL, ORIGIN
            if (self.model != MODEL or self.endpoint != ORIGIN
                    or re.fullmatch('[0-9a-f]{32}', self.id) is None):
                raise ProviderError('Select the fixed Hy3 machine-draft runtime registered for this local profile.')
        if type(self.local) is not bool:
            raise ProviderError('Invalid local-service setting.')
        if (not isinstance(self.endpoint, str) or not 1 <= len(self.endpoint) <= 2048
                or any(ord(c) < 33 or ord(c) > 126 for c in self.endpoint)
                or any(c in self.endpoint for c in ('\\', '?', '#'))):
            raise ProviderError('Use a plain API base URL without credentials, query or fragments.')
        try:
            parts = urlsplit(self.endpoint)
            port = parts.port
        except ValueError:
            # Parser errors can contain the supplied authority or port text.
            raise ProviderError('Invalid endpoint authority or port.') from None
        # urlsplit is a parser, not a validator: it accepts empty ports and
        # ignores text after a closing IPv6 bracket. Port zero also falls
        # through to the transport default. Reject such ambiguous authority.
        authority = (r'\[[0-9A-Fa-f:.]+\](?::[0-9]+)?' if parts.netloc.startswith('[')
                     else r'[A-Za-z0-9.-]+(?::[0-9]+)?')
        if (not parts.hostname or parts.username is not None or parts.password is not None
                or port == 0 or not re.fullmatch(authority, parts.netloc)
                or not re.fullmatch(r'(/[a-zA-Z0-9_-]+)*/?', parts.path)):
            raise ProviderError('Use a plain API base URL without credentials, query or fragments.')
        if self.local:
            try:
                loopback = ipaddress.ip_address(parts.hostname).is_loopback
            except ValueError:
                loopback = False
            if not loopback or parts.scheme not in ('http', 'https'):
                raise ProviderError('Local services require an explicit loopback IP address.')
        elif parts.scheme != 'https':
            raise ProviderError('Remote providers require HTTPS.')
        if self.provider in LOCAL_TRANSLATION_PROVIDERS and parts.path not in ('', '/'):
            raise ProviderError('Use the explicit local translator origin without a path prefix.')
        if self.provider == 'elevenlabs' and (
                self.local or parts.hostname != 'api.elevenlabs.io' or port not in (None, 443)
                or parts.path.rstrip('/') != '/v1'):
            raise ProviderError('ElevenLabs credentials are restricted to its official API host and /v1 base.')
        if self.credential_ref is not None and (not isinstance(self.credential_ref, str)
                or not re.fullmatch(r'url-api-[0-9a-f]{32}', self.credential_ref)):
            raise ProviderError('Invalid opaque credential reference.')

    @property
    def fingerprint(self):
        return _digest(asdict(self))

    @property
    def credential_binding(self):
        # A restored profile or endpoint change cannot retrieve a credential for
        # a different destination, model, account or capability set.
        data = asdict(self)
        data.pop('credential_ref')
        data.pop('name')
        return _digest(data)

    @classmethod
    def from_dict(cls, data):
        if type(data) is not dict or set(data) != set(cls.__dataclass_fields__):
            raise ProviderError('Unsupported profile fields; secrets must never be stored in profile JSON.')
        if type(data['capabilities']) is not list:
            raise ProviderError('Invalid capability list.')
        return cls(**{**data, 'capabilities': tuple(data['capabilities'])})


class CredentialVault(Protocol):
    def put(self, reference: str, binding: str, secret: str) -> None: ...
    def get(self, reference: str, binding: str) -> str: ...
    def delete(self, reference: str, binding: str) -> None: ...


class WindowsCredentialVault:
    """Windows Generic Credentials; no plaintext/non-Windows fallback."""
    def __init__(self):
        if os.name != 'nt':
            raise ProviderError('API key storage requires Windows Credential Manager on this installation.')
        class CREDENTIALW(ctypes.Structure):
            _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD),
                ('TargetName', wintypes.LPWSTR), ('Comment', wintypes.LPWSTR),
                ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
                ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', wintypes.DWORD),
                ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
                ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]
        self.Credential = CREDENTIALW
        self.api = ctypes.WinDLL('Advapi32.dll', use_last_error=True, winmode=0x00000800)
        self.api.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
        self.api.CredWriteW.restype = wintypes.BOOL
        self.api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                       ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
        self.api.CredReadW.restype = wintypes.BOOL
        self.api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self.api.CredDeleteW.restype = wintypes.BOOL
        self.api.CredFree.argtypes = [ctypes.c_void_p]
        self.api.CredFree.restype = None

    @staticmethod
    def _target(reference, binding):
        if (not isinstance(reference, str) or not isinstance(binding, str)
                or not re.fullmatch(r'url-api-[0-9a-f]{32}', reference)
                or not re.fullmatch(r'[0-9a-f]{64}', binding)):
            raise ProviderError('Invalid credential identity.')
        return 'UniversalResearchLibrary/' + reference + '/' + binding

    @staticmethod
    def _valid_secret_bytes(raw):
        return 1 <= len(raw) <= 2400 and not any(byte < 33 for byte in raw)

    def put(self, reference, binding, secret):
        target = self._target(reference, binding)
        raw = b''
        if isinstance(secret, str) and 1 <= len(secret) <= 2400:
            try:
                raw = secret.encode('utf-8')
            except UnicodeError:
                pass
        if not self._valid_secret_bytes(raw):
            raise ProviderError('API key is empty, too large or contains whitespace.')
        buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        try:
            record = self.Credential(Type=1, TargetName=target,
                CredentialBlobSize=len(raw), CredentialBlob=buffer, Persist=2,
                UserName='Universal Research Library')
            if not self.api.CredWriteW(ctypes.byref(record), 0):
                raise ProviderError('Windows could not securely save the API key.')
        finally:
            ctypes.memset(buffer, 0, len(raw))

    def get(self, reference, binding):
        target = self._target(reference, binding)
        pointer = ctypes.POINTER(self.Credential)()
        if not self.api.CredReadW(target, 1, 0, ctypes.byref(pointer)):
            raise ProviderError('Reconnect this profile: its API key is unavailable.')
        if not pointer:
            raise ProviderError('Reconnect this profile: its saved credential has an invalid format.')
        try:
            record = pointer.contents
            if (record.Type != 1 or record.TargetName != target
                    or not 1 <= record.CredentialBlobSize <= 2400 or not record.CredentialBlob):
                raise ProviderError('Reconnect this profile: its saved credential has an invalid format.')
            raw = ctypes.string_at(record.CredentialBlob, record.CredentialBlobSize)
            if not self._valid_secret_bytes(raw):
                raise ProviderError('Reconnect this profile: its saved credential has an invalid format.')
            try:
                return raw.decode('utf-8')
            except UnicodeError:
                raise ProviderError('Reconnect this profile: its saved credential has an invalid format.') from None
        finally:
            if pointer:
                record = pointer.contents
                if record.CredentialBlob and 0 < record.CredentialBlobSize <= 2400:
                    ctypes.memset(record.CredentialBlob, 0, record.CredentialBlobSize)
            self.api.CredFree(pointer)

    def delete(self, reference, binding):
        if not self.api.CredDeleteW(self._target(reference, binding), 1, 0) and ctypes.get_last_error() != 1168:
            raise ProviderError('Windows could not remove the API key.')


class ProfileStore:
    def __init__(self, path: Path, vault: CredentialVault | None = None):
        self.path, self.vault = _plain(path), vault
        self.warning = ''

    def _discard_key(self, profile):
        try:
            (self.vault or WindowsCredentialVault()).delete(profile.credential_ref, profile.credential_binding)
        except Exception:
            self.warning = ('Profile settings were saved, but an unused Windows credential could not be removed. '
                            'Review this application\'s entries in Windows Credential Manager.')

    def profiles(self):
        from .security._files import json_value, read_bytes
        try:
            _plain(self.path)
            try:
                self.path.lstat()
            except FileNotFoundError:
                return ()
            data = json_value(read_bytes(self.path, MAX_REQUEST), maximum=MAX_REQUEST)
            # Reject escaped lone surrogates and non-finite numeric values even
            # when the parsed fields would not be used by a provider adapter.
            _json(data)
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            raise ProviderError('Connection settings are invalid, changed or exceed their resource budget.') from None
        if (type(data) is not dict or set(data) != {'version', 'profiles'}
                or type(data['version']) is not int or data['version'] != 1
                or type(data['profiles']) is not list):
            raise ProviderError('Unsupported connection settings.')
        try:
            profiles = tuple(ProviderProfile.from_dict(p) for p in data['profiles'])
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise ProviderError('Invalid connection profile settings.') from None
        if len({p.id for p in profiles}) != len(profiles):
            raise ProviderError('Duplicate profile identifiers.')
        return profiles

    def save(self, profile: ProviderProfile, *, secret: str | None = None):
        from .ingest.writer_guard import exclusive_writer
        self.warning = ''
        with exclusive_writer(self.path.parent, timeout=10):
            return self._save_locked(profile, secret=secret)

    def save_google_token(self, profile, token, expires, *, renew_same_account=False):
        """Only explicit same-account renewal preserves an approved profile hash.

        An opaque token cannot prove its principal locally. The caller must
        separately confirm the same account; every other replacement receives
        a fresh credential reference and requires fresh job approval.
        """
        from .ingest.writer_guard import exclusive_writer
        if (not isinstance(profile, ProviderProfile) or profile.provider != 'google-translation-v3'
                or type(renew_same_account) is not bool):
            raise ProviderError('Choose an Advanced v3 profile and an explicit renewal decision.')
        record = google_oauth_credential(token, expires, profile.endpoint)
        self.warning = ''
        with exclusive_writer(self.path.parent, timeout=10):
            if not renew_same_account:
                return self._save_locked(profile, secret=record)
            previous = next((item for item in self.profiles() if item.id == profile.id), None)
            if (previous is None or previous.fingerprint != profile.fingerprint
                    or not previous.credential_ref):
                raise ProviderError('Same-account renewal requires the exact unchanged connected profile.')
            try:
                (self.vault or WindowsCredentialVault()).put(
                    previous.credential_ref, previous.credential_binding, record)
            except Exception:
                # Never delete the existing reference after an ambiguous vault
                # failure. No profile write follows the atomic credential update.
                raise ProviderError('The OAuth credential could not be renewed. Review it before resuming this profile.') from None
            return previous

    def _save_locked(self, profile, *, secret=None):
        if profile.provider in LOCAL_TRANSLATION_PROVIDERS and secret is not None:
            raise ProviderError('This local translator adapter does not accept or retrieve credentials.')
        profiles = {p.id: p for p in self.profiles()}
        previous = profiles.get(profile.id)
        if secret is not None:
            if profile.provider == 'google-translation-v3':
                google_oauth_token(secret, profile.endpoint)
            vault = self.vault or WindowsCredentialVault()
            reference = 'url-api-' + uuid.uuid4().hex
            profile = ProviderProfile(**{**asdict(profile), 'credential_ref': reference})
            try:
                vault.put(reference, profile.credential_binding, secret)
            except Exception:
                self._discard_key(profile)
                raise ProviderError('The key could not be saved securely. The profile was not changed.') from None
        elif profile.credential_ref and (previous is None or previous.credential_ref != profile.credential_ref
                or previous.credential_binding != profile.credential_binding):
            raise ProviderError('Reconnect the key when changing the provider, destination, model or account.')
        profiles[profile.id] = profile
        try:
            synced = _atomic_json(self.path, {'version': 1, 'profiles': [asdict(p) for p in profiles.values()]})
        except BaseException:
            if secret is not None:
                # A replacement may have succeeded before an exception reached
                # the caller. Delete a new key only if the visible settings can
                # be read and prove that no profile references it.
                try:
                    referenced = any(p.credential_ref == profile.credential_ref for p in self.profiles())
                except Exception:
                    referenced = True
                if referenced:
                    self.warning = ('Profile settings may already have changed. A credential was retained for review. '
                                    'Review connection settings and Windows Credential Manager.')
                else:
                    self._discard_key(profile)
            raise
        if synced is False:
            self.warning = ('Profile settings were published, but directory synchronization failed. '
                            'Credentials were retained for review.')
        elif previous and previous.credential_ref and previous.credential_ref != profile.credential_ref:
            self._discard_key(previous)
        return profile

    def remove(self, identity):
        from .ingest.writer_guard import exclusive_writer
        self.warning = ''
        with exclusive_writer(self.path.parent, timeout=10):
            return self._remove_locked(identity)

    def _remove_locked(self, identity):
        profiles = list(self.profiles())
        found = next((p for p in profiles if p.id == identity), None)
        if found is None:
            raise ProviderError('Profile no longer exists.')
        synced = _atomic_json(self.path, {'version': 1, 'profiles': [asdict(p) for p in profiles if p.id != identity]})
        if synced is False:
            self.warning = ('Profile removal was published, but directory synchronization failed. '
                            'Credentials were retained for review.')
        elif found.credential_ref:
            self._discard_key(found)

    def export_profiles(self):
        return {'version': 1, 'profiles': [{**asdict(p), 'credential_ref': None} for p in self.profiles()]}


@dataclass(frozen=True)
class ProviderRequest:
    capability: str
    text: str
    voice: str | None = None
    duration_seconds: int | None = None

    def __post_init__(self):
        if self.capability not in CAPABILITIES or not isinstance(self.text, str) or not self.text.strip():
            raise ProviderError('Choose a supported task and nonempty text.')
        if len(self.text.encode('utf-8')) > MAX_REQUEST // 2 or '\x00' in self.text:
            raise ProviderError('Task text exceeds its resource budget or contains NUL.')
        if self.capability == 'tts':
            if not isinstance(self.voice, str) or not _ID.fullmatch(self.voice):
                raise ProviderError('Speech generation requires a valid provider voice ID.')
        elif self.voice is not None:
            raise ProviderError('A voice ID only applies to speech generation.')
        if self.capability in ('music', 'sound_effects'):
            maximum = 600 if self.capability == 'music' else 30
            minimum = 3 if self.capability == 'music' else 1
            if type(self.duration_seconds) is not int or not minimum <= self.duration_seconds <= maximum:
                raise ProviderError(f'This provider request requires {minimum} to {maximum} seconds; use chunks for longer jobs.')
            if self.capability == 'music' and len(self.text) > 4100:
                raise ProviderError('This provider accepts at most 4100 prompt characters per music request.')
        elif self.duration_seconds is not None:
            raise ProviderError('Duration does not apply to this task.')

    def fingerprint(self, profile):
        return _digest({'profile': profile.fingerprint, 'request': asdict(self)})


@dataclass(frozen=True)
class LocalPlanRequest(ProviderRequest):
    """JSON-object decoding for the explicitly approved loopback planner only.

    A separate request type binds the wire format to the approval fingerprint
    without changing fingerprints or payloads of any existing generic task.
    """
    response_format: str = 'json_object'

    def __post_init__(self):
        super().__post_init__()
        if self.capability != 'llm' or self.response_format != 'json_object':
            raise ProviderError('Local planning requires the JSON-object response format.')


@dataclass(frozen=True)
class GoogleTranslationRequest:
    """A separate request type keeps every existing audio/LLM approval hash stable."""
    text: str = ''
    source: str = 'auto'
    target: str = 'en'
    operation: str = 'text'

    def __post_init__(self):
        if self.operation not in ('text', 'languages'):
            raise ProviderError('Unsupported Google Basic v2 operation.')
        if not isinstance(self.target, str) or not _LANGUAGE.fullmatch(self.target):
            raise ProviderError('Choose a supported target language code.')
        if self.source != 'auto' and (
                not isinstance(self.source, str) or not _LANGUAGE.fullmatch(self.source)):
            raise ProviderError('Choose a supported source language code or auto detection.')
        if self.operation == 'languages':
            if self.text != '' or self.source != 'auto' or self.target != 'en':
                raise ProviderError('Language discovery sends only the fixed NMT language-list query.')
        elif (not isinstance(self.text, str) or not self.text.strip()
              or len(self.text) > 5000 or '\x00' in self.text or self.source == self.target):
            raise ProviderError('Translate a nonempty plain-text chunk of at most 5000 characters to a different language.')
        try:
            self.text.encode('utf-8', errors='strict')
        except UnicodeError:
            raise ProviderError('Translation text contains invalid Unicode.') from None

    @property
    def capability(self):
        return 'translation'

    def fingerprint(self, profile):
        return _digest({'profile': profile.fingerprint, 'request': asdict(self)})



@dataclass(frozen=True)
class LocalTranslationRequest(GoogleTranslationRequest):
    """One bounded local protocol; no remote model selector or secret payload."""
    def __post_init__(self):
        from .assistant.translation_local import language
        if self.operation not in ('text', 'languages'):
            raise ProviderError('Unsupported local translation operation.')
        language(self.source, auto=True)
        language(self.target)
        if self.operation == 'languages':
            if self.text != '' or self.source != 'auto' or self.target != 'en':
                raise ProviderError('Local language discovery is a fixed request without selected text.')
        elif (type(self.text) is not str or not self.text.strip()
                or len(self.text) > 5000 or '\x00' in self.text or self.source == self.target):
            raise ProviderError('Choose a nonempty bounded local translation chunk and a different target.')
        try:
            self.text.encode('utf-8', errors='strict')
        except UnicodeError:
            raise ProviderError('Local translation text contains invalid Unicode.') from None


def _local_translation_wire(profile, request):
    from .assistant.translation_local import request as local_request
    if profile.provider != LOCAL_TRANSLATION_PROVIDER or type(request) is not LocalTranslationRequest:
        raise ProviderError('Use the exact typed request for the local translator profile.')
    payload = ({'target': 'en'} if request.operation == 'languages' else
               {'q': request.text, 'source': request.source, 'target': request.target})
    route, body, _ = local_request('translation.' + request.operation, payload)
    return route, body


@dataclass(frozen=True)
class QwenTranslationRequest(GoogleTranslationRequest):
    """New request identity; historical Google/LibreTranslate hashes are unchanged."""
    def __post_init__(self):
        if self.operation == 'languages':
            if (self.text, self.source, self.target) != ('', 'auto', 'en'):
                raise ProviderError('Qwen discovery sends only the selected model query.')
        elif self.operation == 'text':
            from .assistant.translation_qwen import wire
            wire(self.text, self.source, self.target)
        else:
            raise ProviderError('Unsupported Qwen translation operation.')

    def fingerprint(self, profile):
        from .assistant.translation_qwen import PROTOCOL
        route, body = _qwen_translation_wire(profile, self)
        return _digest({'profile': profile.fingerprint, 'request': asdict(self),
                        'protocol': PROTOCOL, 'route': route, 'body': body})


def _qwen_translation_wire(profile, request):
    from .assistant.translation_qwen import wire
    if profile.provider != QWEN_TRANSLATION_PROVIDER or type(request) is not QwenTranslationRequest:
        raise ProviderError('Use the exact typed request for the selected Qwen translator.')
    if request.operation == 'languages':
        return '/v1/models', {}
    return '/completion', wire(request.text, request.source, request.target)


@dataclass(frozen=True)
class Qwen3TranslationRequest(GoogleTranslationRequest):
    """Separate fixed Qwen3 identity; every older family hash stays unchanged."""
    def __post_init__(self):
        if self.operation == 'languages':
            if (self.text, self.source, self.target) != ('', 'auto', 'en'):
                raise ProviderError('Qwen3 discovery sends only the selected model query.')
        elif self.operation == 'text':
            from .assistant.translation_qwen3 import wire
            wire(self.text, self.source, self.target)
        else:
            raise ProviderError('Unsupported Qwen3 translation operation.')

    def fingerprint(self, profile):
        from .assistant.translation_qwen3 import PROTOCOL
        route, body = _qwen3_translation_wire(profile, self)
        return _digest({'profile': profile.fingerprint, 'request': asdict(self),
                        'protocol': PROTOCOL, 'route': route, 'body': body})


def _qwen3_translation_wire(profile, request):
    from .assistant.translation_qwen3 import wire
    if profile.provider != QWEN3_TRANSLATION_PROVIDER or type(request) is not Qwen3TranslationRequest:
        raise ProviderError('Use the exact typed request for the selected Qwen3 translator.')
    if request.operation == 'languages':
        return '/v1/models', {}
    return '/completion', wire(request.text, request.source, request.target)


@dataclass(frozen=True)
class HyMT3TranslationRequest(GoogleTranslationRequest):
    """One logical approved intent; native tokenization derives the second wire."""
    runtime_sha256: str = ''

    def __post_init__(self):
        if self.operation == 'languages':
            if ((self.text, self.source, self.target) != ('', 'auto', 'en')
                    or self.runtime_sha256 != ''):
                raise ProviderError('Hy3 language refresh reads only its fixed adapter declaration.')
        elif self.operation == 'text':
            from .assistant.translation_hymt3 import intent
            intent(self.text, self.source, self.target, self.runtime_sha256)
        else:
            raise ProviderError('Unsupported Hy3 machine-draft operation.')

    def fingerprint(self, profile):
        from .assistant.translation_hymt3 import intent, language_response, PROTOCOL
        if (profile.provider != HYMT3_TRANSLATION_PROVIDER
                or type(self) is not HyMT3TranslationRequest):
            raise ProviderError('Use the exact typed Hy3 machine-draft request.')
        payload = (json.loads(language_response()) if self.operation == 'languages' else
                   intent(self.text, self.source, self.target, self.runtime_sha256))
        return _digest({'profile': profile.fingerprint, 'request': asdict(self),
                        'protocol': PROTOCOL, 'logical_intent': payload})


@dataclass(frozen=True)
class GoogleAdvancedTranslationRequest(GoogleTranslationRequest):
    """Distinct payload keeps every existing Basic v2 approval hash unchanged."""
    glossary: str = ''

    def __post_init__(self):
        if self.operation not in ('text', 'languages'):
            raise ProviderError('Unsupported Google Advanced v3 operation.')
        if not isinstance(self.target, str) or not _ADVANCED_LANGUAGE.fullmatch(self.target):
            raise ProviderError('Choose a supported target language code.')
        if self.source != 'auto' and (
                not isinstance(self.source, str) or not _ADVANCED_LANGUAGE.fullmatch(self.source)):
            raise ProviderError('Choose a supported source language code or auto detection.')
        if not isinstance(self.glossary, str) or len(self.glossary) > 512:
            raise ProviderError('Choose a bounded glossary resource name or leave it empty.')
        if self.operation == 'languages':
            if self.text != '' or self.source != 'auto' or self.target != 'en' or self.glossary:
                raise ProviderError('Language discovery sends only the fixed NMT language-list query.')
        elif (not isinstance(self.text, str) or not self.text.strip()
              or len(self.text) > 5000 or '\x00' in self.text or self.source == self.target):
            raise ProviderError('Translate a nonempty plain-text chunk of at most 5000 characters to a different language.')
        try:
            self.text.encode('utf-8', errors='strict')
        except UnicodeError:
            raise ProviderError('Translation text contains invalid Unicode.') from None


def google_glossary(profile, value, source):
    parent = google_v3_parent(profile.endpoint)
    if not isinstance(value, str):
        raise ProviderError('Choose a glossary resource name or leave it empty.')
    if not value:
        return ''
    prefix = parent + '/glossaries/'
    if (source == 'auto' or parent.endswith('/locations/global')
            or not value.startswith(prefix) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value[len(prefix):])):
        raise ProviderError('A glossary needs an explicit source language and the same non-global project/location as this profile.')
    return value


def translation_request(profile, text='', source='auto', target='en', operation='text', *, glossary='', runtime_binding=None):
    """One version-aware factory for gateway, approvals and durable checkpoints."""
    if not isinstance(profile, ProviderProfile):
        raise ProviderError('Choose a typed Google Translation profile.')
    if profile.provider == HYMT3_TRANSLATION_PROVIDER:
        from .assistant.translation_hymt3 import runtime_digest
        if not isinstance(glossary, str) or glossary:
            raise ProviderError('The fixed Hy3 machine-draft protocol does not accept a glossary.')
        if operation == 'languages':
            if runtime_binding is not None:
                raise ProviderError('Hy3 language refresh does not bind or start a runtime.')
            return HyMT3TranslationRequest(text, source, target, operation)
        if runtime_binding is None:
            raise ProviderError('Review the exact local Hy3 runtime before approving this source.')
        return HyMT3TranslationRequest(text, source, target, operation,
                                      runtime_digest(runtime_binding))
    if runtime_binding is not None:
        raise ProviderError('A Hy3 runtime binding cannot change an older provider request.')
    if profile.provider == QWEN3_TRANSLATION_PROVIDER:
        if not isinstance(glossary, str) or glossary:
            raise ProviderError('The fixed Qwen3 translation protocol does not accept a glossary.')
        return Qwen3TranslationRequest(text, source, target, operation)
    if profile.provider == QWEN_TRANSLATION_PROVIDER:
        if not isinstance(glossary, str) or glossary:
            raise ProviderError('The reviewed Qwen translation protocol does not accept a glossary.')
        return QwenTranslationRequest(text, source, target, operation)
    if profile.provider == LOCAL_TRANSLATION_PROVIDER:
        if not isinstance(glossary, str) or glossary:
            raise ProviderError('The reviewed local translation protocol does not accept a glossary.')
        return LocalTranslationRequest(text, source, target, operation)
    if profile.provider == 'google-translation-v2':
        if not isinstance(glossary, str) or glossary:
            raise ProviderError('Glossaries require an Advanced v3 profile.')
        return GoogleTranslationRequest(text, source, target, operation)
    if profile.provider != 'google-translation-v3':
        raise ProviderError('Choose a Google Basic v2 or Advanced v3 translation profile.')
    request = GoogleAdvancedTranslationRequest(text, source, target, operation, glossary)
    google_glossary(profile, request.glossary, request.source)
    return request


def _advanced_wire(profile, request):
    if profile.provider != 'google-translation-v3' or type(request) is not GoogleAdvancedTranslationRequest:
        raise ProviderError('Use the typed request for the selected Advanced v3 adapter.')
    parent = google_v3_parent(profile.endpoint)
    model = parent + '/models/' + profile.model
    glossary = google_glossary(profile, request.glossary, request.source)
    if request.operation == 'languages':
        body = {'displayLanguageCode': 'en', 'model': model}
        return '/supportedLanguages?' + urlencode(body), body
    body = {'contents': [request.text], 'targetLanguageCode': request.target,
            'mimeType': 'text/plain', 'model': model}
    if request.source != 'auto':
        body['sourceLanguageCode'] = request.source
    if glossary:
        body['glossaryConfig'] = {'glossary': glossary, 'ignoreCase': False}
    return ':translateText', body


def _decode_advanced_translation_response(profile, request, raw, *, secret=None):
    """Validate requested model/glossary receipts; keep text/plain entities literal."""
    _advanced_wire(profile, request)
    try:
        decoded = json.loads(raw, object_pairs_hook=_unique_json,
                             parse_constant=lambda item: (_ for _ in ()).throw(ValueError()))
        if type(decoded) is not dict:
            raise ValueError
        # Inspect every returned string, including an unselected base translation,
        # after JSON decoding. HTML decoding is used only for secret detection.
        if secret:
            probe = _json(decoded).decode('utf-8')
            for _ in range(5):
                if secret in probe:
                    raise ProviderError('Provider returned credential material; no response was saved.')
                following = unescape(probe)
                if following == probe:
                    break
                probe = following
            else:
                raise ProviderError('Unsupported nested response escapes; no response was saved.')

        def plain(value, maximum, *, empty=False):
            if (not isinstance(value, str) or len(value) > maximum or '\x00' in value
                    or (not empty and not value.strip())):
                raise ValueError
            value.encode('utf-8', errors='strict')
            return value

        if request.operation == 'languages':
            if set(decoded) != {'languages'} or type(decoded['languages']) is not list or not 1 <= len(decoded['languages']) <= 1000:
                raise ValueError
            rows, codes = [], set()
            for row in decoded['languages']:
                if (type(row) is not dict or 'languageCode' not in row
                        or set(row) - {'languageCode', 'displayName', 'supportSource', 'supportTarget'}):
                    raise ValueError
                code = plain(row['languageCode'], 35)
                name = plain(row.get('displayName', ''), 200, empty=True)
                source, target = row.get('supportSource', False), row.get('supportTarget', False)
                if (not _ADVANCED_LANGUAGE.fullmatch(code) or code in codes or any(ord(c) < 32 for c in name)
                        or type(source) is not bool or type(target) is not bool or not (source or target)):
                    raise ValueError
                codes.add(code)
                rows.append({'language': code, 'name': name, 'source': source, 'target': target})
            return {'languages': rows}
        if not decoded or set(decoded) - {'translations', 'glossaryTranslations'}:
            raise ValueError
        chosen = 'glossaryTranslations' if request.glossary else 'translations'
        if chosen not in decoded or (not request.glossary and 'glossaryTranslations' in decoded):
            raise ValueError
        expected_model = google_v3_parent(profile.endpoint) + '/models/' + profile.model
        result = None
        for field, translations in decoded.items():
            if type(translations) is not list or len(translations) != 1:
                raise ValueError
            row = translations[0]
            if (type(row) is not dict or not {'translatedText', 'model'} <= set(row)
                    or set(row) - {'translatedText', 'model', 'detectedLanguageCode', 'glossaryConfig'}):
                raise ValueError
            translated = plain(row['translatedText'], 200000)
            if plain(row['model'], 300) != expected_model:
                raise ValueError
            detected = row.get('detectedLanguageCode', '')
            if not isinstance(detected, str):
                raise ValueError
            detected = detected or None
            if detected is not None and not _ADVANCED_LANGUAGE.fullmatch(plain(detected, 35)):
                raise ValueError
            if field == 'glossaryTranslations':
                observed = row.get('glossaryConfig')
                if (type(observed) is not dict or 'glossary' not in observed
                        or set(observed) - {'glossary', 'ignoreCase'}
                        or observed['glossary'] != request.glossary
                        or type(observed.get('ignoreCase', False)) is not bool
                        or observed.get('ignoreCase', False)):
                    raise ValueError
            elif 'glossaryConfig' in row:
                raise ValueError
            if field == chosen:
                result = {'text': translated, 'detected_source': detected,
                          'reported_model': expected_model, 'glossary': request.glossary}
        if result is None:
            raise ValueError
        return result
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
        raise ProviderError('Unsupported Google Advanced v3 response; no requested model/glossary result was accepted.') from None


def decode_translation_response(request, raw, *, secret=None, profile=None):
    """Validate one bounded response before it can become a charged receipt.

    JSON and HTML escapes are decoded before credential-reflection checks. No
    provider error body, unknown command, credential or response URL is returned.
    """
    if not isinstance(request, GoogleTranslationRequest) or not isinstance(raw, bytes):
        raise ProviderError('Invalid translation response.')
    if type(request) is HyMT3TranslationRequest:
        if (not isinstance(profile, ProviderProfile) or secret is not None
                or profile.provider != HYMT3_TRANSLATION_PROVIDER):
            raise ProviderError('Hy3 machine drafts require their exact local profile without credentials.')
        from .assistant.translation_hymt3 import decode_journal, decode_languages
        try:
            if request.operation == 'languages':
                return decode_languages(raw)
            result = decode_journal(raw, text=request.text, source=request.source,
                target=request.target, profile_sha256=profile.fingerprint,
                request_sha256=request.fingerprint(profile))
            if result['originals']['runtime_sha256'] != request.runtime_sha256:
                raise ValueError('Runtime changed.')
            return result
        except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
            raise ProviderError('Unsupported or incomplete Hy3 machine-draft receipt; no result was accepted.') from None
    if not 0 < len(raw) <= MAX_TRANSLATION_RESPONSE:
        raise ProviderError('Translation response exceeds its resource budget.')
    if type(request) is Qwen3TranslationRequest:
        if not isinstance(profile, ProviderProfile) or secret is not None:
            raise ProviderError('Qwen3 translation requires its exact local profile without a credential.')
        _qwen3_translation_wire(profile, request)
        from .assistant.translation_qwen3 import response as qwen3_response
        try:
            return qwen3_response(raw, operation=request.operation, text=request.text,
                                 source=request.source, target=request.target)
        except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
            raise ProviderError('Unsupported or incomplete Qwen3 translation; no result was accepted.') from None
    if type(request) is QwenTranslationRequest:
        if not isinstance(profile, ProviderProfile) or secret is not None:
            raise ProviderError('Qwen translation requires its exact local profile without a credential.')
        _qwen_translation_wire(profile, request)
        from .assistant.translation_qwen import response as qwen_response
        try:
            return qwen_response(raw, operation=request.operation, text=request.text,
                                 source=request.source, target=request.target)
        except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
            raise ProviderError('Unsupported or incomplete Qwen translation; no result was accepted.') from None
    if type(request) is LocalTranslationRequest:
        if not isinstance(profile, ProviderProfile) or secret is not None:
            raise ProviderError('Local translation response needs its exact profile and no credential.')
        _, body = _local_translation_wire(profile, request)
        from .assistant.translation_local import response as local_response
        try:
            return local_response(raw, 'translation.' + request.operation, body, maximum=200000)
        except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
            raise ProviderError('Unsupported local translation response; no result was accepted.') from None
    if isinstance(request, GoogleAdvancedTranslationRequest):
        if not isinstance(profile, ProviderProfile):
            raise ProviderError('Advanced v3 response verification requires the selected profile.')
        return _decode_advanced_translation_response(profile, request, raw, secret=secret)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def plain(value, maximum):
        if (not isinstance(value, str) or not value.strip()
                or len(value) > maximum or '\x00' in value):
            raise ValueError
        value.encode('utf-8', errors='strict')
        result, probe = unescape(value), value
        if not result.strip() or '\x00' in result:
            raise ValueError
        result.encode('utf-8', errors='strict')
        for _ in range(5):
            if secret and secret in probe:
                raise ProviderError('Provider returned credential material; no response was saved.')
            decoded = unescape(probe)
            if decoded == probe:
                break
            probe = decoded
        else:
            raise ProviderError('Unsupported nested response escapes; no response was saved.')
        if secret and secret in result:
            raise ProviderError('Provider returned credential material; no response was saved.')
        return result

    try:
        decoded = json.loads(raw, object_pairs_hook=unique,
                             parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if type(decoded) is not dict or set(decoded) != {'data'} or type(decoded['data']) is not dict:
            raise ValueError
        data = decoded['data']
        if request.operation == 'languages':
            if set(data) != {'languages'} or type(data['languages']) is not list or not 1 <= len(data['languages']) <= 1000:
                raise ValueError
            rows, codes = [], set()
            for row in data['languages']:
                if type(row) is not dict or set(row) != {'language', 'name'}:
                    raise ValueError
                code, name = plain(row['language'], 35), plain(row['name'], 200)
                if not _LANGUAGE.fullmatch(code) or code in codes or any(ord(c) < 32 for c in name):
                    raise ValueError
                codes.add(code)
                rows.append({'language': code, 'name': name})
            return {'languages': rows}
        if set(data) != {'translations'} or type(data['translations']) is not list or len(data['translations']) != 1:
            raise ValueError
        row = data['translations'][0]
        if (type(row) is not dict or not {'translatedText'} <= set(row)
                or set(row) - {'translatedText', 'detectedSourceLanguage', 'model'}):
            raise ValueError
        result = plain(row['translatedText'], 200000)
        detected = row.get('detectedSourceLanguage')
        if detected is not None and not _LANGUAGE.fullmatch(plain(detected, 35)):
            raise ValueError
        if 'model' in row and plain(row['model'], 200) != 'nmt':
            raise ValueError
        return {'text': result, 'detected_source': detected}
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError):
        raise ProviderError('Unsupported Google Basic v2 response; no result was accepted.') from None


@dataclass(frozen=True)
class JobApproval:
    job_id: str
    profile_fingerprint: str
    request_hashes: tuple[str, ...]
    budget_micros: int = 0
    max_calls: int = 1
    currency: str = 'USD'
    mode: str = 'LOCAL_ONLY'
    allow_loopback: bool = False

    def __post_init__(self):
        if type(self.job_id) is not str or not _ID.fullmatch(self.job_id):
            raise ProviderError('Invalid job identity.')
        if (type(self.profile_fingerprint) is not str
                or not re.fullmatch('[0-9a-f]{64}', self.profile_fingerprint)):
            raise ProviderError('Approval must bind an exact provider profile.')
        if type(self.request_hashes) is not tuple or not self.request_hashes or any(
                type(h) is not str or not re.fullmatch('[0-9a-f]{64}', h) for h in self.request_hashes):
            raise ProviderError('Approval must bind the exact permitted task data.')
        if type(self.budget_micros) is not int or not 0 <= self.budget_micros <= 10**12:
            raise ProviderError('Invalid approved budget.')
        if type(self.max_calls) is not int or not 1 <= self.max_calls <= 100000:
            raise ProviderError('Invalid approved call count.')
        if (type(self.mode) is not str or self.mode not in ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')
                or type(self.currency) is not str or not re.fullmatch('[A-Z]{3}', self.currency)):
            raise ProviderError('Invalid network mode or budget currency.')
        if type(self.allow_loopback) is not bool:
            raise ProviderError('Loopback service authorization must be explicit.')


class BudgetLedger:
    """Reservation survives crash/timeout; only explicit reconciliation releases it."""
    def __init__(self, path):
        self.path = _plain(path)
        _plain(self.path.parent, directory=True)
        with self._db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS approval (id TEXT PRIMARY KEY, digest TEXT NOT NULL);'
                'CREATE TABLE IF NOT EXISTS operation (id TEXT PRIMARY KEY, job TEXT NOT NULL, request_hash TEXT NOT NULL,'
                'estimate_micros INTEGER NOT NULL, state TEXT NOT NULL, output_sha256 TEXT);')

    @contextmanager
    def _db(self):
        _plain(self.path)
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def _operation_guard(self, identity):
        """Keep the same reservation exclusive across processes until dispatch returns.

        Lock markers are stable and must not be deleted while a client may use
        the ledger. An OS process exit releases the lock, not the reservation.
        """
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise ProviderError('Invalid operation identity.')
        from .security._files import TrustError, file_info, locked
        path = self.path.absolute()
        with ExitStack() as stack:
            try:
                info = file_info(path)
                key = (info.st_dev, info.st_ino)
                marker = '.provider-active-' + _digest((*key, identity)) + '.lock'
                stack.enter_context(locked(path.parent, marker))
                current = file_info(path)
                if (current.st_dev, current.st_ino) != key:
                    raise TrustError('Provider ledger identity changed.')
            except (TrustError, OSError):
                raise ProviderError('Provider operation is active or its local lock is unavailable.') from None
            yield

    def reserve(self, identity, approval, request_hash, estimate):
        if type(identity) is not str or not _ID.fullmatch(identity):
            raise ProviderError('Invalid operation identity.')
        if (type(approval) is not JobApproval or type(request_hash) is not str
                or not re.fullmatch('[0-9a-f]{64}', request_hash)
                or request_hash not in approval.request_hashes):
            raise ProviderError('Reservation must bind an exact approved request hash.')
        if type(estimate) is not int or estimate < 0:
            raise ProviderError('Approve an explicit estimate before calling this provider.')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            fingerprint = _digest(asdict(approval))
            prior = db.execute('SELECT digest FROM approval WHERE id=?', (approval.job_id,)).fetchone()
            if prior and prior[0] != fingerprint:
                raise ProviderError('Job approval changed. Review a new job before continuing.')
            db.execute('INSERT OR IGNORE INTO approval VALUES(?,?)', (approval.job_id, fingerprint))
            existing = db.execute(
                'SELECT job,request_hash,estimate_micros,state FROM operation WHERE id=?', (identity,)).fetchone()
            if existing and existing != (approval.job_id, request_hash, estimate, 'cancelled_before_send'):
                raise ProviderError('Operation already recorded; reconcile its result before any retry.')
            count, total = db.execute(
                "SELECT count(*),coalesce(sum(estimate_micros),0) FROM operation "
                "WHERE job=? AND state NOT IN ('reconciled_no_charge','cancelled_before_send')",
                (approval.job_id,)).fetchone()
            if count >= approval.max_calls or total + estimate > approval.budget_micros:
                raise ProviderError('The approved call count or budget would be exceeded.')
            if db.execute("SELECT 1 FROM operation WHERE job=? AND state IN ('reserved','uncertain')",
                          (approval.job_id,)).fetchone():
                raise ProviderError('Reconcile the previous uncertain or interrupted request before continuing this job.')
            if existing:
                # An unsent operation may reuse only its exact original approval,
                # request and reservation. Sent/unknown/completed rows never retry.
                db.execute("UPDATE operation SET state='reserved' WHERE id=?", (identity,))
            else:
                db.execute('INSERT INTO operation VALUES(?,?,?,?,?,NULL)',
                           (identity, approval.job_id, request_hash, estimate, 'reserved'))

    def cancel_before_send(self, identity):
        with self._operation_guard(identity):
            self._cancel_before_send_locked(identity)

    def _cancel_before_send_locked(self, identity):
        with self._db() as db:
            cursor = db.execute("UPDATE operation SET state='cancelled_before_send' WHERE id=? AND state='reserved'", (identity,))
            if cursor.rowcount != 1:
                raise ProviderError('Only an unsent reserved operation can be cancelled without charge.')

    def finish(self, identity, *, output_sha256=None):
        with self._operation_guard(identity):
            self._finish_locked(identity, output_sha256=output_sha256)

    def _finish_locked(self, identity, *, output_sha256=None):
        if output_sha256 is not None and (not isinstance(output_sha256, str)
                or not re.fullmatch('[0-9a-f]{64}', output_sha256)):
            raise ProviderError('Completion requires an exact output SHA-256 or an uncertain result.')
        with self._db() as db:
            cursor = db.execute(
                "UPDATE operation SET state=?, output_sha256=? WHERE id=? AND state='reserved'",
                ('complete' if output_sha256 is not None else 'uncertain', output_sha256, identity))
            if cursor.rowcount != 1:
                raise ProviderError('Only a reserved operation can be finalized.')

    def report(self, job_id):
        with self._db() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute('SELECT * FROM operation WHERE job=? ORDER BY rowid', (job_id,))]

    def reconcile_no_charge(self, identity, *, confirmed=False):
        if confirmed is not True:
            raise ProviderError('Explicit reconciliation of provider billing is required.')
        with self._operation_guard(identity), self._db() as db:
            cursor = db.execute("UPDATE operation SET state='reconciled_no_charge' WHERE id=? AND state IN ('reserved','uncertain')", (identity,))
            if cursor.rowcount != 1:
                raise ProviderError('Only an uncertain operation can be reconciled without charge.')


def _response_budget(profile, route):
    if profile.provider in TRANSLATION_PROVIDERS:
        return MAX_TRANSLATION_RESPONSE
    if profile.local and profile.provider == 'openai-compatible' and route == '/chat/completions':
        return MAX_LOCAL_LLM_RESPONSE
    return MAX_RESPONSE


def _await_local_llm_headers(sock, active):
    """Poll only for the first response bytes; never resend an accepted POST."""
    while True:
        remaining = active()
        if isinstance(sock, ssl.SSLSocket) and sock.pending():
            active()
            return
        readable, _, _ = select([sock], [], [], min(_LOCAL_LLM_HEADER_POLL, remaining))
        if readable:
            active()
            return


class _ProviderResponseAbort(Exception):
    """Carry a safe provider stop through HTTP parsers that catch ValueError."""

    def __init__(self, error):
        super().__init__()
        self.provider_error = error


class _ProviderResponseInput(io.RawIOBase):
    """Check the one request deadline around each actual socket receive."""

    def __init__(self, sock, active):
        super().__init__()
        self._socket, self._active, self._input = sock, active, None
        # Keep the genuine SocketIO reference. HTTPConnection may detach and
        # close its socket after headers; the response must still own its body.
        self._input = sock.makefile('rb', buffering=0)

    def readable(self):
        return not self.closed

    def _remaining(self):
        try:
            return self._active()
        except ProviderError as error:
            # HTTPResponse's chunk-size parser treats ValueError as malformed
            # framing. ProviderError must survive that parser unchanged.
            raise _ProviderResponseAbort(error) from None

    def readinto(self, buffer):
        if self.closed:
            raise ValueError('I/O operation on closed provider response.')
        self._socket.settimeout(self._remaining())
        try:
            count = self._input.readinto(buffer)
        except TimeoutError:
            # A shorter ordinary I/O timeout remains an ordinary failure.
            # If the complete budget expired, retain its safe specific error.
            self._remaining()
            raise
        self._remaining()
        return count

    def close(self):
        if self.closed:
            return
        try:
            if self._input is not None:
                self._input.close()
        finally:
            super().close()


class _ProviderResponseSocket:
    def __init__(self, sock, active):
        self._socket, self._active = sock, active

    def makefile(self, mode):
        if mode != 'rb':
            raise ProviderError('Invalid provider response stream mode.')
        reader = _ProviderResponseInput(self._socket, self._active)
        try:
            return io.BufferedReader(reader)
        except BaseException:
            try:
                reader.close()
            except BaseException:
                pass
            raise


class DirectTransport:
    """DNS-checked and address-pinned HTTP. No proxy, redirect or automatic retry."""
    def post(self, profile, route, payload, headers, *, cancelled=lambda: False,
             credential_expires_at=None, observe_body=None):
        options = {} if observe_body is None else {'observe_body': observe_body}
        return self._send('POST', profile, route, payload, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at, **options)

    def get(self, profile, route, headers, *, cancelled=lambda: False, credential_expires_at=None):
        return self._send('GET', profile, route, None, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at)

    def _send(self, method, profile, route, payload, headers, *, cancelled,
              credential_expires_at=None, observe_body=None):
        hymt3 = profile.provider == HYMT3_TRANSLATION_PROVIDER
        if ((hymt3 and not callable(observe_body))
                or (not hymt3 and observe_body is not None)):
            raise ProviderError('Private body observation belongs only to an owned Hy3 exchange.')
        parts = urlsplit(profile.endpoint)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        google = profile.provider in GOOGLE_TRANSLATION_PROVIDERS
        local_translation = profile.provider in LOCAL_TRANSLATION_PROVIDERS
        advanced = profile.provider == 'google-translation-v3'
        if advanced:
            expected = (':translateText' if method == 'POST' else
                        _advanced_wire(profile, GoogleAdvancedTranslationRequest(operation='languages'))[0])
            if (method not in ('GET', 'POST') or route != expected or (method == 'GET' and payload is not None)
                    or type(credential_expires_at) not in (int, float) or not math.isfinite(credential_expires_at)):
                raise ProviderError('Invalid Google Advanced v3 adapter route or OAuth expiry.')
        elif google:
            expected = '' if method == 'POST' else '/languages?target=en&model=nmt'
            if method not in ('GET', 'POST') or route != expected or (method == 'GET' and payload is not None):
                raise ProviderError('Invalid Google Basic v2 adapter route.')
        elif hymt3:
            from .assistant.translation_hymt3 import ORIGIN
            if (profile.endpoint != ORIGIN or method != 'POST'
                    or route not in ('/tokenize', '/completion') or headers
                    or credential_expires_at is not None
                    or type(payload) is not bytes or not 0 < len(payload) <= MAX_REQUEST):
                raise ProviderError('Hy3 permits only its two fixed credential-free loopback bodies.')
        elif local_translation:
            expected = (('/completion' if method == 'POST' else '/v1/models')
                        if profile.provider in (QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER) else
                        '/translate' if method == 'POST' else '/languages')
            if (method not in ('GET', 'POST') or route != expected
                    or (method == 'GET' and payload is not None) or headers):
                raise ProviderError('Invalid local translation route or forbidden credential header.')
        elif method != 'POST' or not re.fullmatch(r'/[a-zA-Z0-9_/-]+', route):
            raise ProviderError('Invalid adapter route.')
        maximum = _response_budget(profile, route)
        host = parts.hostname
        local_llm = (profile.local and profile.provider == 'openai-compatible'
                     and route == '/chat/completions')
        local_translation_post = local_translation and profile.local and method == 'POST'
        total_seconds = (180 if hymt3 else LOCAL_LLM_TOTAL_SECONDS if local_llm else
                         LOCAL_TRANSLATION_TOTAL_SECONDS if local_translation_post else 120)
        deadline = monotonic() + total_seconds
        sent = False
        data, body_complete, primary_error = bytearray(), False, None

        def active(connection=None):
            if advanced and not sent and time() >= credential_expires_at:
                raise ProviderError('The OAuth token expired during this request. Renew it explicitly before another request.')
            if cancelled():
                raise ProviderError('Provider operation cancelled; reconcile any possible charge before retrying.')
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ProviderError('Provider request exceeded its total elapsed-time budget.')
            if connection is not None and connection.sock is not None:
                connection.sock.settimeout(min(30, remaining))
            return min(30, remaining)

        try:
            addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
            if not addresses or any(not (ipaddress.ip_address(ip).is_loopback if profile.local
                                        else ipaddress.ip_address(ip).is_global) for ip in addresses):
                raise ProviderError('Endpoint resolved outside its approved network scope.')
            if cancelled():
                raise ProviderError('Provider operation cancelled before transmission.')
            address = addresses[0]
            connection = http.client.HTTPConnection(address, port, timeout=active())
            connection.connect()
            active(connection)
            if parts.scheme == 'https':
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.load_default_certs()
                context.set_alpn_protocols(['http/1.1'])
                connection.sock = context.wrap_socket(connection.sock, server_hostname=host)
            host_header = f'[{host}]' if ':' in host else host
            if port != (443 if parts.scheme == 'https' else 80):
                host_header += ':' + str(port)
            if cancelled():
                raise ProviderError('Provider operation cancelled before transmission.')
            active(connection)
            sent = True  # Expiry gates transmission, not an already accepted response body.
            connection.request(method, parts.path.rstrip('/') + route, body=payload,
                headers={**headers, 'Host': host_header, 'Content-Type': 'application/json',
                         'Accept': 'application/json' if google or local_translation or route.endswith('/completions') else 'audio/mpeg',
                         'Connection': 'close'})
            active(connection)
            if (local_llm or local_translation_post) and isinstance(connection.sock, socket.socket):
                # Preserve the ordinary 30-second connect/header/body I/O cap.
                # Only the quiet interval before the first response bytes is
                # longer; check cancellation and the total budget while waiting.
                _await_local_llm_headers(connection.sock, active)
                active(connection)
            # HTTPResponse can perform many underlying reads while parsing one
            # header or one body block. Each receive spends the same remaining
            # deadline, including after the connection transfers socket ownership.
            connection.response_class = lambda sock, *args, **kwargs: http.client.HTTPResponse(
                _ProviderResponseSocket(sock, active), *args, **kwargs)
            response = connection.getresponse()
            if response.status != 200:
                raise ProviderError(f'Provider returned HTTP {response.status}; no automatic retry was made.')
            # The stdlib email-based header parser may silently discard fields
            # after an invalid field name. Do not treat that as a response with
            # no declared framing. Obsolete folding and control bytes are also
            # ambiguous in HTTP and are not needed by these adapters.
            header_block = getattr(response, 'headers', None)
            if isinstance(header_block, http.client.HTTPMessage) and (
                    header_block.defects or any(
                        any((ord(c) < 32 and c != '\t') or ord(c) == 127 for c in value)
                        for _, value in header_block.raw_items())):
                raise ProviderError('Provider returned malformed response headers.')
            if (advanced or local_translation) and response.getheader('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json':
                raise ProviderError('The selected translation provider returned an unexpected content type.')
            declared = response.getheader('Content-Length')
            transfer = response.getheader('Transfer-Encoding')
            encoding = response.getheader('Content-Encoding')
            # http.client decodes only a single chunked transfer coding, not
            # content codings. Never accept competing framing authorities or
            # opaque encoded bytes as a completed provider result.
            if (transfer is not None and (transfer.lower() != 'chunked' or declared is not None)
                    or encoding is not None and encoding.strip().lower() != 'identity'):
                raise ProviderError('Provider response uses unsupported or ambiguous framing.')
            length = None
            if declared is not None:
                if (not re.fullmatch(r'[0-9]{1,20}', declared) or int(declared) > maximum):
                    raise ProviderError('Provider response exceeds its resource budget or has invalid framing.')
                length = int(declared)
            while True:
                active(connection)
                reader = response.read1 if hymt3 else response.read
                block = reader(min(65536, maximum + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
                if len(data) > maximum:
                    raise ProviderError('Provider response exceeds its resource budget.')
            active(connection)
            if not data:
                raise ProviderError('Provider returned an empty result.')
            if length is not None and len(data) != length:
                raise ProviderError('Provider response was truncated.')
            body_complete = True
            return bytes(data)
        except _ProviderResponseAbort as stopped:
            primary_error = stopped.provider_error
            raise stopped.provider_error from None
        except ProviderError as error:
            primary_error = error
            raise
        except Exception as error:
            if (hymt3 and isinstance(error, http.client.IncompleteRead)
                    and type(error.partial) is bytes
                    and len(data) + len(error.partial) <= maximum + 1):
                # Include the existing one-byte over-limit probe only in a
                # rejected observation; the accepted response limit is unchanged.
                data.extend(error.partial)
            primary_error = ProviderError('Provider request failed; its charge status may be uncertain.')
            raise primary_error from None
        except BaseException as error:
            primary_error = error
            raise
        finally:
            final_error = primary_error
            if hymt3:
                from .assistant.translation_hymt3 import _secondary
                try:
                    observe_body(bytes(data), body_complete)
                except BaseException as later:
                    if final_error is None:
                        final_error = later
                    else:
                        _secondary(final_error, later, 'Could not retain original Hy3 response bytes')
            # A close-delimited HTTPResponse can own the socket after
            # HTTPConnection.getresponse detaches it from the connection.
            for resource in (locals().get('response'), locals().get('connection')):
                if resource is None:
                    continue
                try:
                    resource.close()
                except BaseException as later:
                    if hymt3:
                        if final_error is None:
                            final_error = later
                        else:
                            _secondary(final_error, later, 'Hy3 HTTP close failed')
                    elif not isinstance(later, Exception):
                        raise
            if hymt3:
                try:
                    # Retaining the original and closing both HTTP owners spend
                    # the same request deadline. A late Stop cannot admit success.
                    active()
                except BaseException as later:
                    if final_error is None:
                        final_error = later
                    else:
                        _secondary(final_error, later, 'Final Hy3 exchange admission failed')
            if hymt3 and primary_error is None and final_error is not None:
                raise final_error


def _validate_llm_response(raw, *, secret=None):
    """Admit one unambiguous text result, never executable calls or echoed credentials."""
    def inspect(value):
        if isinstance(value, str):
            value.encode('utf-8', errors='strict')
            if '\x00' in value:
                raise ValueError
            if secret:
                probe = value
                for _ in range(5):
                    if secret in probe:
                        raise ValueError
                    decoded = unescape(probe)
                    if decoded == probe:
                        break
                    probe = decoded
                else:
                    raise ValueError
        elif isinstance(value, dict):
            for key, item in value.items():
                inspect(key)
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
        elif isinstance(value, float) and not math.isfinite(value):
            raise ValueError

    try:
        decoded = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
                             parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if type(decoded) is not dict or type(decoded.get('choices')) is not list or len(decoded['choices']) != 1:
            raise ValueError
        choice = decoded['choices'][0]
        if type(choice) is not dict or type(choice.get('message')) is not dict:
            raise ValueError
        message = choice['message']
        if (not isinstance(message.get('content'), str)
                or message.get('role', 'assistant') != 'assistant'
                or message.get('tool_calls') not in (None, [])
                or message.get('function_call') is not None
                or choice.get('finish_reason') in ('tool_calls', 'function_call')):
            raise ValueError
        # The gateway returns the original bytes, so inspect metadata and keys
        # as well as message content before recording a completed receipt.
        inspect(decoded)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ProviderError('Unsupported model response; no result was accepted.') from None


class ProviderGateway:
    def __init__(self, ledger, *, vault=None, transport=None):
        self.ledger, self.vault = ledger, vault
        self.transport = transport or DirectTransport()

    def perform(self, profile, request, *, approval, operation_id, estimated_micros,
                cancelled=lambda: False, local_context=None, retain_original=None):
        if not isinstance(profile, ProviderProfile) or not isinstance(request, (ProviderRequest, GoogleTranslationRequest)) or not isinstance(approval, JobApproval):
            raise ProviderError('A typed profile, request and explicit job approval are required.')
        if approval.profile_fingerprint != profile.fingerprint or request.fingerprint(profile) not in approval.request_hashes:
            raise ProviderError('This provider, model or task data is outside the approved job.')
        if request.capability not in profile.capabilities:
            raise ProviderError('This profile does not provide the requested capability.')
        if ((profile.provider == 'google-translation-v2' and type(request) is not GoogleTranslationRequest)
                or (profile.provider == 'google-translation-v3' and type(request) is not GoogleAdvancedTranslationRequest)
                or (profile.provider == LOCAL_TRANSLATION_PROVIDER and type(request) is not LocalTranslationRequest)
                or (profile.provider == QWEN_TRANSLATION_PROVIDER and type(request) is not QwenTranslationRequest)
                or (profile.provider == QWEN3_TRANSLATION_PROVIDER and type(request) is not Qwen3TranslationRequest)
                or (profile.provider == HYMT3_TRANSLATION_PROVIDER and type(request) is not HyMT3TranslationRequest)
                or (profile.provider not in TRANSLATION_PROVIDERS and isinstance(request, GoogleTranslationRequest))):
            raise ProviderError('Use the typed request for the selected provider adapter.')
        if isinstance(request, LocalPlanRequest) and (
                not profile.local or profile.provider != 'openai-compatible'
                or profile.capabilities != ('llm',)
                or approval.mode != 'LOCAL_ONLY' or not approval.allow_loopback
                or approval.budget_micros != 0 or approval.max_calls != 1
                or type(estimated_micros) is not int or estimated_micros != 0):
            raise ProviderError('Authorize one JSON-object proposal from the selected local model only.')
        if profile.provider in LOCAL_TRANSLATION_PROVIDERS and (
                approval.mode != 'LOCAL_ONLY' or approval.budget_micros != 0
                or type(estimated_micros) is not int or estimated_micros != 0):
            raise ProviderError('Approve the selected local translator with zero remote reservation in LOCAL ONLY mode.')
        if profile.local:
            if not approval.allow_loopback:
                raise ProviderError('Authorize this exact local service before sending it task data.')
        elif approval.mode == 'LOCAL_ONLY':
            raise ProviderError('LOCAL ONLY blocks every remote provider request.')
        if cancelled():
            raise ProviderError('Provider operation cancelled before transmission.')
        if type(request) is HyMT3TranslationRequest:
            with self.ledger._operation_guard(operation_id):
                return self._perform_hymt3(profile, request, approval, operation_id,
                    estimated_micros, cancelled, local_context, retain_original)
        if local_context is not None or retain_original is not None:
            raise ProviderError('Hy3 owner/journal arguments cannot change an older provider operation.')
        if type(request) is Qwen3TranslationRequest:
            route, body = _qwen3_translation_wire(profile, request)
        elif type(request) is QwenTranslationRequest:
            route, body = _qwen_translation_wire(profile, request)
        elif type(request) is LocalTranslationRequest:
            route, body = _local_translation_wire(profile, request)
        elif isinstance(request, GoogleAdvancedTranslationRequest):
            route, body = _advanced_wire(profile, request)
        elif isinstance(request, GoogleTranslationRequest):
            route = '/languages?target=en&model=nmt' if request.operation == 'languages' else ''
            body = {'target': 'en', 'model': 'nmt'} if request.operation == 'languages' else {
                'q': request.text, 'target': request.target, 'format': 'text', 'model': 'nmt'}
            if request.operation == 'text' and request.source != 'auto':
                body['source'] = request.source
        elif profile.provider == 'openai-compatible':
            route = '/chat/completions'
            body = {'model': profile.model, 'messages': [{'role': 'user', 'content': request.text}], 'stream': False}
            if isinstance(request, LocalPlanRequest):
                body['response_format'] = {'type': request.response_format}
        elif request.capability == 'tts':
            route = '/text-to-speech/' + quote(request.voice, safe='')
            body = {'text': request.text, 'model_id': profile.model}
        elif request.capability == 'music':
            route = '/music'
            body = {'prompt': request.text, 'model_id': profile.model,
                    'music_length_ms': request.duration_seconds * 1000, 'force_instrumental': True}
        else:
            route = '/sound-generation'
            body = {'text': request.text, 'model_id': profile.model, 'duration_seconds': request.duration_seconds}
        raw = _json(body)
        if len(raw) > MAX_REQUEST:
            raise ProviderError('Request exceeds its resource budget.')
        with self.ledger._operation_guard(operation_id):
            return self._perform_reserved(profile, request, approval, operation_id,
                                          estimated_micros, route, raw, cancelled)

    def _perform_hymt3(self, profile, request, approval, operation_id,
                       estimated_micros, cancelled, context, retain_original):
        from .assistant import translation_hymt3 as hy
        if request.operation == 'text':
            if type(context) is not hy.GatewayContext or not callable(retain_original):
                raise ProviderError('The live owned Hy3 runtime and durable private journal are required.')
            context.check(profile, request)
        elif context is not None or retain_original is not None:
            raise ProviderError('Adapter language declaration must not start an inference session.')
        self.ledger.reserve(operation_id, approval, request.fingerprint(profile), estimated_micros)
        submitted = False
        try:
            if cancelled():
                raise InterruptedError('Hy3 operation stopped before transmission.')
            if request.operation == 'languages':
                output = hy.language_response()
            else:
                def checkpoint():
                    if cancelled():
                        raise InterruptedError('Hy3 machine-draft operation stopped.')
                    context.check(profile, request)

                def exchange(route, raw, *, observe):
                    nonlocal submitted
                    checkpoint()
                    submitted = True
                    return self.transport.post(profile, route, raw, {},
                        cancelled=cancelled, observe_body=observe)

                output = hy.two_wire(profile_sha256=profile.fingerprint,
                    request_sha256=request.fingerprint(profile), binding=context.binding,
                    metadata=context.metadata, text=request.text, source=request.source,
                    target=request.target, exchange=exchange, retain=retain_original,
                    checkpoint=checkpoint)
            decode_translation_response(request, output, profile=profile)
            self.ledger._finish_locked(operation_id, output_sha256=sha256(output).hexdigest())
            return output
        except BaseException as primary:
            try:
                if submitted:
                    self.ledger._finish_locked(operation_id)
                else:
                    self.ledger._cancel_before_send_locked(operation_id)
            except BaseException as later:
                hy._secondary(primary, later, 'Could not settle the original Hy3 ledger operation')
            # This exact local family has no credentials. Retain the original
            # cancellation/storage/transport error and all already received bytes.
            raise

    def _perform_reserved(self, profile, request, approval, operation_id,
                          estimated_micros, route, raw, cancelled):
        headers = {}
        self.ledger.reserve(operation_id, approval, request.fingerprint(profile), estimated_micros)
        submitted, secret, expires_at = False, None, None
        try:
            if profile.credential_ref:
                try:
                    secret = (self.vault or WindowsCredentialVault()).get(profile.credential_ref, profile.credential_binding)
                except Exception:
                    raise ProviderError('Reconnect this profile: its securely stored credential could not be read.') from None
                if profile.provider == 'google-translation-v3':
                    secret, expires_at = google_oauth_token(secret, profile.endpoint)
                    headers['X-goog-user-project'] = google_v3_parent(profile.endpoint).split('/')[1]
                if not isinstance(secret, str) or not secret or any(not 33 <= ord(c) <= 126 for c in secret):
                    raise ProviderError('Reconnect this profile: the stored credential is invalid.')
                if profile.provider == 'google-translation-v2':
                    headers['X-goog-api-key'] = secret
                else:
                    headers['xi-api-key' if profile.provider == 'elevenlabs' else 'Authorization'] = (
                        secret if profile.provider == 'elevenlabs' else 'Bearer ' + secret)
            elif not profile.local:
                raise ProviderError('Reconnect this profile before using an external provider.')
            if cancelled():
                raise ProviderError('Provider operation cancelled before transmission.')
            if expires_at is not None and time() >= expires_at:
                raise ProviderError('The OAuth token expired before transmission.')
            transport_options = {'cancelled': cancelled}
            if expires_at is not None:
                transport_options['credential_expires_at'] = expires_at
            submitted = True
            if isinstance(request, GoogleTranslationRequest) and request.operation == 'languages':
                output = self.transport.get(profile, route, headers, **transport_options)
            else:
                output = self.transport.post(profile, route, raw, headers, **transport_options)
            if not isinstance(output, bytes) or not 0 < len(output) <= _response_budget(profile, route):
                raise ProviderError('Invalid or oversized provider result.')
            if isinstance(request, GoogleTranslationRequest):
                decode_translation_response(request, output, secret=secret, profile=profile)
            elif request.capability == 'llm':
                _validate_llm_response(output, secret=secret)
            self.ledger._finish_locked(operation_id, output_sha256=sha256(output).hexdigest())
            return output
        except BaseException as exc:
            if submitted:
                self.ledger._finish_locked(operation_id)
            else:
                self.ledger._cancel_before_send_locked(operation_id)
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            # Transport implementations may include raw request/key material in
            # exceptions. No third-party exception is displayed or chained.
            if not submitted:
                raise ProviderError('Provider operation stopped before transmission. No request was sent.') from None
            raise ProviderError('Provider operation did not complete. Review its uncertain charge status before retrying.') from None
        finally:
            headers.clear()
            secret = None

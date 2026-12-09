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

from .provider_audio import (AUDIO_CAPABILITIES, VOICE_CLONING_MODEL,
    MAX_AUDIO_REQUEST, MAX_AUDIO_RESPONSE, AudioRequestError, ProviderAudioRequest,
    audio_wire, decode_audio_response)
from .provider_ocr import (MAX_OCR_REQUEST, MAX_OCR_RESPONSE, OcrRequest,
                           build_ocr_request, decode_ocr_response)


MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 128 * 1024 * 1024
# Local chat proposals are text, not binary audio. Bound them before JSON decoding.
MAX_LOCAL_LLM_RESPONSE = 4 * 1024 * 1024
# A cold CPU-only local model can spend over five minutes on its first prompt.
# Keep one cancellable request bounded separately from remote transports/discovery.
LOCAL_LLM_TOTAL_SECONDS = 600
# A bounded 5000-character local translation can be slow on CPU-only models.
LOCAL_TRANSLATION_TOTAL_SECONDS = 600
MAX_LOCAL_RESEARCH_SYSTEM = 64 * 1024
MAX_LOCAL_RESEARCH_SCHEMA = 64 * 1024
_LOCAL_LLM_HEADER_POLL = 0.2
_ID = re.compile(r'[a-zA-Z0-9_-]{1,100}')
PROMPT_CAPABILITIES = {'llm', 'tts', 'music', 'sound_effects'}
CAPABILITIES = PROMPT_CAPABILITIES | {'ocr'}
GOOGLE_TRANSLATION_ENDPOINT = 'https://translation.googleapis.com/language/translate/v2'
MAX_TRANSLATION_RESPONSE = 1024 * 1024
_LANGUAGE = re.compile(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}')
_ADVANCED_LANGUAGE = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,3}')
GOOGLE_TRANSLATION_PROVIDERS = ('google-translation-v2', 'google-translation-v3')
LOCAL_TRANSLATION_PROVIDER = 'libretranslate-local'
QWEN_TRANSLATION_PROVIDER = 'qwen-local-translation'
LOCAL_TRANSLATION_PROVIDERS = (LOCAL_TRANSLATION_PROVIDER, QWEN_TRANSLATION_PROVIDER)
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
    if (type(expires) not in (int, float)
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
                or value['schema'] != 'carr-google-oauth/1' or value['endpoint'] != endpoint
                or type(value['expires_at']) not in (int, float)):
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


def decoded_translation_sha256(text, detected_source):
    """Independent, versioned binding of accepted decoded translation semantics."""
    return _digest({'schema': 'carr-decoded-translation/1', 'text': text,
                    'detected_source': detected_source})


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
                or set(self.capabilities) - (CAPABILITIES | AUDIO_CAPABILITIES | {'translation'}) or len(set(self.capabilities)) != len(self.capabilities)):
            raise ProviderError('Select supported, distinct capabilities.')
        if self.provider == 'openai-compatible' and self.capabilities not in (('llm',), ('transcription',), ('ocr',)):
            raise ProviderError('Use a dedicated compatible text-reasoning, transcription or image-text profile.')
        if self.provider == 'elevenlabs':
            if set(self.capabilities) - {'tts', 'music', 'sound_effects', 'voice_cloning'}:
                raise ProviderError('The speech/music adapter supports speech, music, sound effects and voice registration.')
            if 'voice_cloning' in self.capabilities and (
                    self.capabilities != ('voice_cloning',) or self.model != VOICE_CLONING_MODEL):
                raise ProviderError('Voice registration requires its dedicated instant-voice-cloning profile.')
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

    def preview_import(self, path):
        """Read an exported settings snapshot without reconnecting any account.

        The immutable profiles are the reviewed input. The original file is not
        read again when the user confirms, so a later file edit cannot change
        the selected endpoints or models behind the confirmation.
        """
        try:
            profiles = ProfileStore(path).profiles()
        except ProviderError:
            raise ProviderError('The selected profile export is invalid or exceeds its size limit.') from None
        if not profiles:
            raise ProviderError('The selected export contains no connection profiles.')
        if any(profile.credential_ref is not None for profile in profiles):
            raise ProviderError('Import an exported profile file without keys or credential references.')
        return profiles

    def import_profiles(self, reviewed, *, approved=False):
        """Add reviewed secret-free copies, preserving existing accounts.

        New identities deliberately invalidate approval fingerprints from the
        source machine. Remote profiles remain disconnected; local profiles
        still need a separately approved task. Import does not touch the vault,
        the operation ledger, runtime files, or any provider.
        """
        from .ingest.writer_guard import exclusive_writer
        if approved is not True:
            raise ProviderError('Review the imported connection profiles before adding them.')
        if (type(reviewed) is not tuple or not reviewed
                or any(type(profile) is not ProviderProfile or profile.credential_ref is not None
                       for profile in reviewed)
                or len({profile.id for profile in reviewed}) != len(reviewed)):
            raise ProviderError('Import an exported profile file without keys or credential references.')
        self.warning = ''
        with exclusive_writer(self.path.parent, timeout=10):
            profiles = list(self.profiles())
            identities = {profile.id for profile in profiles}
            # Also exclude source identities even when importing into an empty
            # destination. No imported approval may remain valid by accident.
            identities.update(profile.id for profile in reviewed)
            imported = []
            for profile in reviewed:
                identity = uuid.uuid4().hex
                while identity in identities:
                    identity = uuid.uuid4().hex
                identities.add(identity)
                imported.append(ProviderProfile(**{**asdict(profile), 'id': identity}))
            synced = _atomic_json(self.path, {'version': 1,
                'profiles': [asdict(profile) for profile in (*profiles, *imported)]})
            if synced is False:
                self.warning = ('Imported profiles are visible, but directory synchronization failed. '
                                'Reopen connection settings before repeating the import.')
            return tuple(imported)


@dataclass(frozen=True)
class ProviderRequest:
    capability: str
    text: str
    voice: str | None = None
    duration_seconds: int | None = None

    def __post_init__(self):
        if self.capability not in PROMPT_CAPABILITIES or not isinstance(self.text, str) or not self.text.strip():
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


def _local_research_schema(value):
    """Decode the immutable, bounded schema already bound to this request.

    No schema reference is resolved here or delegated to the model server.
    Canonical text prevents mutable dictionaries or alternative JSON readings
    from changing the constrained output behind an approved fingerprint.
    """
    try:
        if type(value) is not str or not value or len(value) > MAX_LOCAL_RESEARCH_SCHEMA:
            raise ValueError
        encoded = value.encode('utf-8', errors='strict')
        if len(encoded) > MAX_LOCAL_RESEARCH_SCHEMA:
            raise ValueError
        schema = json.loads(value, object_pairs_hook=_unique_json,
                            parse_constant=lambda item: (_ for _ in ()).throw(ValueError()))
        if type(schema) is not dict or not schema or _json(schema) != encoded:
            raise ValueError
        pending = [schema]
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                if any(key.startswith('$') for key in node):
                    raise ValueError
                pending.extend(node.values())
            elif isinstance(node, list):
                pending.extend(node)
        return schema
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ProviderError('Local research requires a bounded canonical JSON schema without references.') from None


@dataclass(frozen=True, kw_only=True)
class LocalResearchRequest(LocalPlanRequest):
    """One schema-constrained local draft with separate protocol and source data.

    Only this request gains the new fields; existing planner and generic request
    fingerprints and payloads stay unchanged. The protocol, schema and output
    budget are immutable and bound to the exact approval fingerprint.
    """
    system_text: str
    response_schema: str
    max_output_tokens: int = 1536

    def __post_init__(self):
        super().__post_init__()
        try:
            if (type(self.system_text) is not str or not self.system_text.strip()
                    or len(self.system_text) > MAX_LOCAL_RESEARCH_SYSTEM
                    or '\x00' in self.system_text
                    or len(self.system_text.encode('utf-8', errors='strict')) > MAX_LOCAL_RESEARCH_SYSTEM):
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError('Local research requires a bounded nonempty system protocol.') from None
        if type(self.max_output_tokens) is not int or not 64 <= self.max_output_tokens <= 2048:
            raise ProviderError('Local research output budget must be an integer from 64 to 2048 tokens.')
        _local_research_schema(self.response_schema)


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


# Exact alias pinned by the reviewed Hy-MT3 bridge. Other local providers
# must never receive this optional field or route.
HYMT_CONTEXT_MODEL = 'hy-mt3-7b-q8_0-llama-cpu-1'


@dataclass(frozen=True)
class LocalContextTranslationRequest(LocalTranslationRequest):
    """Separate request identity; do not alter historical approval hashes."""
    background: str = ''

    def __post_init__(self):
        super().__post_init__()
        markers = ('[Background Information]', '[Source Text]')
        if (self.operation != 'text' or (self.source, self.target) not in (('en', 'uk'), ('uk', 'en'))
                or len(self.text.encode('utf-8')) > 16384
                or type(self.background) is not str or not self.background.strip()
                or any(marker in self.text or marker in self.background for marker in markers)
                or '<|' in self.background
                or any(ord(c) < 32 and c not in '\t\r\n' for c in self.background)):
            raise ProviderError('Choose an explicit bounded Hy-MT3 translation background.')
        try:
            if len(self.background.encode('utf-8')) > 2048:
                raise ProviderError('Translation background exceeds its UTF-8 allowance.')
        except UnicodeError:
            raise ProviderError('Translation background contains invalid Unicode.') from None

    def fingerprint(self, profile):
        _local_translation_wire(profile, self)
        return _digest({'profile': profile.fingerprint, 'route': '/translate-context',
                        'request': asdict(self)})


def validate_terminology(source, terms):
    """Exact, bounded, nonoverlapping phrase hints for one source fragment."""
    if type(terms) is not tuple or not 1 <= len(terms) <= 8:
        raise ValueError('Choose one to eight explicit terminology pairs.')
    spans = []
    for pair in terms:
        if type(pair) is not tuple or len(pair) != 2:
            raise ValueError('Each terminology pair must contain two strings.')
        left, right = pair
        for term in pair:
            if (type(term) is not str or not term or term != term.strip()
                    or not term.isprintable() or len(term.encode('utf-8')) > 160
                    or any(marker in term for marker in ('[Background Information]', '[Source Text]', '<|', ' translates to '))):
                raise ValueError('Invalid bounded terminology phrase.')
        start = source.find(left)
        if start < 0 or source.find(left, start + 1) >= 0 or len(left) >= len(source) // 2:
            raise ValueError('Use a unique, source-proven phrase, not a complete reference.')
        end = start + len(left)
        if any(start < b and a < end for a, b in spans):
            raise ValueError('Use nonoverlapping terminology phrases.')
        spans.append((start, end))
    if len(json.dumps(terms, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) > 2048:
        raise ValueError('Terminology exceeds its UTF-8 allowance.')


@dataclass(frozen=True)
class LocalTerminologyTranslationRequest(LocalTranslationRequest):
    """Distinct opt-in wire and approval identity; never reinterpret background."""
    terms: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        super().__post_init__()
        if (self.operation != 'text' or (self.source, self.target) not in (('en', 'uk'), ('uk', 'en'))
                or len(self.text.encode('utf-8')) > 16384
                or any(marker in self.text for marker in ('[Source Text]', '[Background Information]', '<|'))):
            raise ProviderError('Choose an explicit bounded Hy-MT3 terminology fragment.')
        try:
            validate_terminology(self.text, self.terms)
        except (ValueError, UnicodeError):
            raise ProviderError('Choose exact, unique and bounded source terminology phrases.') from None

    def fingerprint(self, profile):
        _local_translation_wire(profile, self)
        return _digest({'profile': profile.fingerprint, 'route': '/translate-terminology-v1',
                        'request': asdict(self)})


def _local_translation_wire(profile, request):
    from .assistant.translation_local import request as local_request
    if profile.provider != LOCAL_TRANSLATION_PROVIDER or type(request) not in (LocalTranslationRequest, LocalContextTranslationRequest, LocalTerminologyTranslationRequest):
        raise ProviderError('Use the exact typed request for the local translator profile.')
    if type(request) is LocalTerminologyTranslationRequest:
        if profile.model != HYMT_CONTEXT_MODEL or not profile.local or profile.credential_ref:
            raise ProviderError('Terminology requires the exact local Hy-MT3 profile without credentials.')
        return '/translate-terminology-v1', {'q': request.text, 'source': request.source,
                                            'target': request.target, 'format': 'text', 'terms': request.terms}
    if type(request) is LocalContextTranslationRequest:
        if profile.model != HYMT_CONTEXT_MODEL or not profile.local or profile.credential_ref:
            raise ProviderError('Explicit background requires the exact local Hy-MT3 profile without credentials.')
        return '/translate-context', {'q': request.text, 'source': request.source,
                                      'target': request.target, 'format': 'text',
                                      'background': request.background}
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


def translation_request(profile, text='', source='auto', target='en', operation='text', *, glossary='', background=None, terms=None):
    """One version-aware factory for gateway, approvals and durable checkpoints."""
    if not isinstance(profile, ProviderProfile):
        raise ProviderError('Choose a typed Google Translation profile.')
    if terms is not None:
        if background is not None or type(glossary) is not str or glossary:
            raise ProviderError('Local terminology cannot be combined with background or remote glossary.')
        request = LocalTerminologyTranslationRequest(text, source, target, operation, terms)
        _local_translation_wire(profile, request)
        return request
    if background is not None:
        if type(glossary) is not str or glossary:
            raise ProviderError('Explicit background cannot be combined with a remote glossary.')
        request = LocalContextTranslationRequest(text, source, target, operation, background)
        _local_translation_wire(profile, request)
        return request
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
    if not 0 < len(raw) <= MAX_TRANSLATION_RESPONSE:
        raise ProviderError('Translation response exceeds its resource budget.')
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
    if type(request) in (LocalTranslationRequest, LocalContextTranslationRequest, LocalTerminologyTranslationRequest):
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
    def __init__(self, path, *, initialize=True):
        self.path = _plain(path)
        _plain(self.path.parent, directory=True)
        if not initialize:
            from .security._files import file_info
            file_info(self.path)
            return
        with self._db() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS approval (id TEXT PRIMARY KEY, digest TEXT NOT NULL);'
                'CREATE TABLE IF NOT EXISTS operation (id TEXT PRIMARY KEY, job TEXT NOT NULL, request_hash TEXT NOT NULL,'
                'estimate_micros INTEGER NOT NULL, state TEXT NOT NULL, output_sha256 TEXT);'
                'CREATE TABLE IF NOT EXISTS translation_receipt (id TEXT PRIMARY KEY, decoded_sha256 TEXT NOT NULL, '
                'FOREIGN KEY(id) REFERENCES operation(id));')

    @contextmanager
    def _db(self, *, existing=False):
        _plain(self.path)
        db = (sqlite3.connect(self.path.absolute().as_uri() + '?mode=rw', uri=True, timeout=10)
              if existing else sqlite3.connect(self.path, timeout=10))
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

    def _finish_locked(self, identity, *, output_sha256=None, decoded_sha256=None):
        if output_sha256 is not None and (not isinstance(output_sha256, str)
                or not re.fullmatch('[0-9a-f]{64}', output_sha256)):
            raise ProviderError('Completion requires an exact output SHA-256 or an uncertain result.')
        if decoded_sha256 is not None and (output_sha256 is None or not isinstance(decoded_sha256, str)
                or not re.fullmatch('[0-9a-f]{64}', decoded_sha256)):
            raise ProviderError('Decoded translation evidence requires a completed raw response.')
        with self._db() as db:
            cursor = db.execute(
                "UPDATE operation SET state=?, output_sha256=? WHERE id=? AND state='reserved'",
                ('complete' if output_sha256 is not None else 'uncertain', output_sha256, identity))
            if cursor.rowcount != 1:
                raise ProviderError('Only a reserved operation can be finalized.')
            if decoded_sha256 is not None:
                # The raw response settlement and decoded evidence commit together.
                db.execute('INSERT INTO translation_receipt(id, decoded_sha256) VALUES(?,?)',
                           (identity, decoded_sha256))

    def translation_receipts(self, job_id):
        """Keep the shared operation report and historical ledger rows unchanged."""
        with self._db() as db:
            return dict(db.execute('SELECT r.id, r.decoded_sha256 FROM translation_receipt r '
                                   'JOIN operation o ON r.id=o.id WHERE o.job=?', (job_id,)))

    def report(self, job_id):
        with self._db() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute('SELECT * FROM operation WHERE job=? ORDER BY rowid', (job_id,))]

    def reconcile_no_charge(self, identity, *, confirmed=False,
                            expected_binding=None, expected_ledger_identity=None):
        if confirmed is not True:
            raise ProviderError('Explicit reconciliation of provider billing is required.')
        if expected_binding is not None or expected_ledger_identity is not None:
            if (type(expected_binding) is not tuple or len(expected_binding) != 4
                    or type(expected_binding[0]) is not str or not _ID.fullmatch(expected_binding[0])
                    or any(type(expected_binding[n]) is not str or not re.fullmatch('[0-9a-f]{64}', expected_binding[n])
                           for n in (1, 3))
                    or type(expected_binding[2]) is not int or not 0 <= expected_binding[2] <= 10**12
                    or type(expected_ledger_identity) is not tuple or len(expected_ledger_identity) != 2
                    or any(type(n) is not int or n < 0 for n in expected_ledger_identity)):
                raise ProviderError('Reconciliation requires the exact retained operation and original ledger.')
        with self._operation_guard(identity), self._db(existing=True) as db:
            db.execute('BEGIN IMMEDIATE')
            if expected_binding is not None:
                from .security._files import file_info
                info = file_info(self.path)
                if (info.st_dev, info.st_ino) != expected_ledger_identity:
                    raise ProviderError('The original provider ledger changed after review.')
                current = db.execute(
                    'SELECT o.job,o.request_hash,o.estimate_micros,a.digest FROM operation o '
                    'LEFT JOIN approval a ON a.id=o.job WHERE o.id=?', (identity,)).fetchone()
                if current != expected_binding:
                    raise ProviderError('The current ledger operation differs from its retained review.')
            cursor = db.execute("UPDATE operation SET state='reconciled_no_charge' WHERE id=? AND state IN ('reserved','uncertain')", (identity,))
            if cursor.rowcount != 1:
                raise ProviderError('Only an uncertain operation can be reconciled without charge.')


def _response_budget(profile, route):
    if route in ('/voices/add', '/audio/transcriptions'):
        return MAX_AUDIO_RESPONSE
    if (profile.provider == 'openai-compatible' and profile.capabilities == ('ocr',)
            and route == '/chat/completions'):
        return MAX_OCR_RESPONSE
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


class DirectTransport:
    """DNS-checked and address-pinned HTTP. No proxy, redirect or automatic retry."""
    def post(self, profile, route, payload, headers, *, cancelled=lambda: False,
             credential_expires_at=None, content_type='application/json'):
        return self._send('POST', profile, route, payload, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at, content_type=content_type)

    def get(self, profile, route, headers, *, cancelled=lambda: False, credential_expires_at=None):
        return self._send('GET', profile, route, None, headers, cancelled=cancelled,
                          credential_expires_at=credential_expires_at)

    def _send(self, method, profile, route, payload, headers, *, cancelled,
              credential_expires_at=None, content_type='application/json'):
        parts = urlsplit(profile.endpoint)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        google = profile.provider in GOOGLE_TRANSLATION_PROVIDERS
        local_translation = profile.provider in LOCAL_TRANSLATION_PROVIDERS
        audio_upload = route in ('/voices/add', '/audio/transcriptions')
        image_text = profile.provider == 'openai-compatible' and profile.capabilities == ('ocr',)
        if audio_upload:
            expected = (profile.provider == 'elevenlabs' and profile.capabilities == ('voice_cloning',)
                        and route == '/voices/add' and profile.model == VOICE_CLONING_MODEL
                        or profile.provider == 'openai-compatible' and profile.capabilities == ('transcription',)
                        and route == '/audio/transcriptions')
            if (not expected or method != 'POST' or type(payload) is not bytes
                    or not 0 < len(payload) <= MAX_AUDIO_REQUEST
                    or type(content_type) is not str
                    or not re.fullmatch(r'multipart/form-data; boundary=carr-audio-[0-9a-f]{48}', content_type)):
                raise ProviderError('Invalid typed audio upload route or multipart framing.')
        elif content_type != 'application/json':
            raise ProviderError('Only the typed audio upload adapter may send multipart data.')
        if image_text:
            if (method != 'POST' or route != '/chat/completions' or type(payload) is not bytes
                    or not 0 < len(payload) <= MAX_OCR_REQUEST):
                raise ProviderError('Invalid bounded image-text transport request.')
        advanced = profile.provider == 'google-translation-v3'
        if advanced:
            current = time()
            expected = (':translateText' if method == 'POST' else
                        _advanced_wire(profile, GoogleAdvancedTranslationRequest(operation='languages'))[0])
            if (method not in ('GET', 'POST') or route != expected or (method == 'GET' and payload is not None)
                    or type(credential_expires_at) not in (int, float)
                    or not current < credential_expires_at <= current + 12 * 3600):
                raise ProviderError('Invalid Google Advanced v3 adapter route or OAuth expiry.')
        elif google:
            expected = '' if method == 'POST' else '/languages?target=en&model=nmt'
            if method not in ('GET', 'POST') or route != expected or (method == 'GET' and payload is not None):
                raise ProviderError('Invalid Google Basic v2 adapter route.')
        elif local_translation:
            expected = (('/completion' if method == 'POST' else '/v1/models')
                        if profile.provider == QWEN_TRANSLATION_PROVIDER else
                        '/translate' if method == 'POST' else '/languages')
            context_route = (method == 'POST' and route in ('/translate-context', '/translate-terminology-v1')
                             and profile.provider == LOCAL_TRANSLATION_PROVIDER
                             and profile.model == HYMT_CONTEXT_MODEL
                             and profile.local and not profile.credential_ref)
            if (method not in ('GET', 'POST') or (route != expected and not context_route)
                    or (method == 'GET' and payload is not None) or headers):
                raise ProviderError('Invalid local translation route or forbidden credential header.')
        elif method != 'POST' or not re.fullmatch(r'/[a-zA-Z0-9_/-]+', route):
            raise ProviderError('Invalid adapter route.')
        maximum = _response_budget(profile, route)
        host = parts.hostname
        local_llm = (profile.local and profile.provider == 'openai-compatible'
                     and route == '/chat/completions')
        local_translation_post = local_translation and profile.local and method == 'POST'
        total_seconds = (LOCAL_LLM_TOTAL_SECONDS if local_llm else
                         LOCAL_TRANSLATION_TOTAL_SECONDS if local_translation_post else 120)
        deadline = monotonic() + total_seconds
        sent = False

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
            request_headers = {**headers, 'Host': host_header, 'Content-Type': content_type,
                'Accept': 'application/json' if google or local_translation or audio_upload or route.endswith('/completions') else 'audio/mpeg',
                'Connection': 'close'}
            body = payload
            if audio_upload:
                # Keep the existing transport and deadline, checking Stop
                # between bounded upload blocks instead of one large sendall.
                def upload_blocks():
                    for offset in range(0, len(payload), 65536):
                        active(connection)
                        yield payload[offset:offset + 65536]
                    active(connection)
                request_headers['Content-Length'] = str(len(payload))
                body = upload_blocks()
            connection.request(method, parts.path.rstrip('/') + route, body=body,
                               headers=request_headers)
            active(connection)
            if (local_llm or local_translation_post or audio_upload) and isinstance(connection.sock, socket.socket):
                # Preserve the ordinary 30-second connect/header/body I/O cap.
                # Only the quiet interval before the first response bytes is
                # longer; check cancellation and the total budget while waiting.
                _await_local_llm_headers(connection.sock, active)
                active(connection)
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
            if (advanced or local_translation or audio_upload or image_text) and response.getheader('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json':
                raise ProviderError('The selected structured provider returned an unexpected content type.')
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
            data = bytearray()
            while True:
                active(connection)
                block = response.read(min(65536, maximum + 1 - len(data)))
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
            return bytes(data)
        except ProviderError:
            raise
        except Exception:
            raise ProviderError('Provider request failed; its charge status may be uncertain.') from None
        finally:
            # A close-delimited HTTPResponse can own the socket after
            # HTTPConnection.getresponse detaches it from the connection.
            if 'response' in locals():
                try:
                    response.close()
                except Exception:
                    pass
            if 'connection' in locals():
                try:
                    connection.close()
                except Exception:
                    pass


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
                or ('finish_reason' in choice and choice['finish_reason'] != 'stop')):
            raise ValueError
        # A length limit, filtering, or unfinished stream is not a completed
        # result. Keep the existing omitted-field compatibility, as in the
        # assistant LLM adapter, but require normal completion when supplied.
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
                cancelled=lambda: False):
        image_text = type(request) is OcrRequest
        if not isinstance(profile, ProviderProfile) or not (isinstance(request, (ProviderRequest, GoogleTranslationRequest, ProviderAudioRequest)) or image_text) or not isinstance(approval, JobApproval):
            raise ProviderError('A typed profile, request and explicit job approval are required.')
        if approval.profile_fingerprint != profile.fingerprint or request.fingerprint(profile) not in approval.request_hashes:
            raise ProviderError('This provider, model or task data is outside the approved job.')
        if request.capability not in profile.capabilities:
            raise ProviderError('This profile does not provide the requested capability.')
        if ((profile.provider == 'google-translation-v2' and type(request) is not GoogleTranslationRequest)
                or (profile.provider == 'google-translation-v3' and type(request) is not GoogleAdvancedTranslationRequest)
                or (profile.provider == LOCAL_TRANSLATION_PROVIDER and type(request) not in (LocalTranslationRequest, LocalContextTranslationRequest, LocalTerminologyTranslationRequest))
                or (profile.provider == QWEN_TRANSLATION_PROVIDER and type(request) is not QwenTranslationRequest)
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
        if image_text:
            route, raw, _ = build_ocr_request(profile, request)
            with self.ledger._operation_guard(operation_id):
                return self._perform_reserved(profile, request, approval, operation_id,
                    estimated_micros, route, raw, cancelled)
        if isinstance(request, ProviderAudioRequest):
            try:
                route, raw, content_type = audio_wire(profile, request)
            except AudioRequestError as exc:
                raise ProviderError(str(exc)) from None
            with self.ledger._operation_guard(operation_id):
                return self._perform_reserved(profile, request, approval, operation_id,
                    estimated_micros, route, raw, cancelled, content_type=content_type)
        if type(request) is QwenTranslationRequest:
            route, body = _qwen_translation_wire(profile, request)
        elif type(request) in (LocalTranslationRequest, LocalContextTranslationRequest, LocalTerminologyTranslationRequest):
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
            if isinstance(request, LocalResearchRequest):
                body['messages'] = [{'role': 'system', 'content': request.system_text},
                                    {'role': 'user', 'content': request.text}]
                # llama.cpp b6000 tools/server/utils.hpp accepts this schema
                # inside json_object; a format rejection never triggers fallback.
                body['response_format'] = {'type': request.response_format,
                                           'schema': _local_research_schema(request.response_schema)}
                body['max_tokens'] = request.max_output_tokens
            elif isinstance(request, LocalPlanRequest):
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

    def _perform_reserved(self, profile, request, approval, operation_id,
                          estimated_micros, route, raw, cancelled, *, content_type='application/json'):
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
            if isinstance(request, ProviderAudioRequest):
                transport_options['content_type'] = content_type
            if expires_at is not None:
                transport_options['credential_expires_at'] = expires_at
            submitted = True
            if isinstance(request, GoogleTranslationRequest) and request.operation == 'languages':
                output = self.transport.get(profile, route, headers, **transport_options)
            else:
                output = self.transport.post(profile, route, raw, headers, **transport_options)
            if not isinstance(output, bytes) or not 0 < len(output) <= _response_budget(profile, route):
                raise ProviderError('Invalid or oversized provider result.')
            decoded_sha256 = None
            if isinstance(request, ProviderAudioRequest):
                decode_audio_response(request, output, secret=secret)
            elif type(request) is OcrRequest:
                decode_ocr_response(output, secret=secret)
            elif isinstance(request, GoogleTranslationRequest):
                decoded = decode_translation_response(request, output, secret=secret, profile=profile)
                if request.operation != 'languages':
                    decoded_sha256 = decoded_translation_sha256(decoded['text'], decoded['detected_source'])
            elif request.capability == 'llm':
                _validate_llm_response(output, secret=secret)
            if decoded_sha256 is None:
                self.ledger._finish_locked(operation_id, output_sha256=sha256(output).hexdigest())
            else:
                self.ledger._finish_locked(operation_id, output_sha256=sha256(output).hexdigest(),
                                           decoded_sha256=decoded_sha256)
            return output
        except BaseException as exc:
            settlement_failed = False
            try:
                if submitted:
                    self.ledger._finish_locked(operation_id)
                else:
                    self.ledger._cancel_before_send_locked(operation_id)
            except Exception:
                # A failed or ambiguously committed SQLite settlement must not
                # conceal dispatch state or disclose raw database/transport errors.
                # The durable reservation is never silently released or retried.
                settlement_failed = True
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                if settlement_failed:
                    exc.add_note('Provider reservation settlement failed; review the ledger before retrying.')
                raise
            # Transport implementations may include raw request/key material in
            # exceptions. No third-party exception is displayed or chained.
            if not submitted:
                message = 'Provider operation stopped before transmission. No request was sent.'
            else:
                message = 'Provider operation did not complete. Review its uncertain charge status before retrying.'
            if settlement_failed:
                message += ' The local reservation could not be settled; review the ledger before retrying.'
            raise ProviderError(message) from None
        finally:
            headers.clear()
            secret = None

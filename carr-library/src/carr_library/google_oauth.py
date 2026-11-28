"""Typed Google Desktop refresh grants for the current provider gateway.

Configuration is local. Only an already approved, durably reserved Advanced v3
operation asks its existing DirectTransport to exchange a grant. Access tokens
remain in the current Gateway instance; no token is written to application state.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
from threading import Lock
from time import monotonic, time
from urllib.parse import urlencode

from .providers import ProviderError, google_oauth_token, google_v3_parent

SCHEMA = 'carr-google-oauth-refresh/1'
TOKEN_ENDPOINT = 'https://oauth2.googleapis.com'
TOKEN_ROUTE = '/token'
MAX_CREDENTIAL_BYTES = 2400
MAX_RESPONSE_BYTES = 32768
CLOCK_MARGIN = 60
TRANSLATION_SCOPES = frozenset((
    'https://www.googleapis.com/auth/cloud-platform',
    'https://www.googleapis.com/auth/cloud-translation',
))


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate OAuth field.')
        value[key] = item
    return value


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _part(value, maximum, *, empty=False):
    if (type(value) is not str or (not value and not empty) or len(value) > maximum
            or any(not 33 <= ord(char) <= 126 for char in value)):
        raise ProviderError('Enter a valid Google Desktop refresh credential, not a file or URL.')


@dataclass(frozen=True, repr=False)
class GoogleRefreshRequest:
    """Only this closed type can reach the fixed token-exchange transport."""
    endpoint: str
    client_id: str
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)

    def __post_init__(self):
        google_v3_parent(self.endpoint)
        _part(self.client_id, 320)
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{7,260}\.apps\.googleusercontent\.com',
                        self.client_id) is None:
            raise ProviderError('Use an existing Google Desktop app client ID ending in .apps.googleusercontent.com.')
        _part(self.client_secret, 256, empty=True)
        _part(self.refresh_token, 1800)
        if len(self.refresh_token) < 8:
            raise ProviderError('Use the refresh token from your already authorized Google Desktop grant.')
        if len(self.record().encode('utf-8')) > MAX_CREDENTIAL_BYTES:
            raise ProviderError('The refresh credential exceeds the existing Windows vault byte limit.')

    def record(self):
        return _json({'schema': SCHEMA, 'endpoint': self.endpoint, 'client_id': self.client_id,
                      'client_secret': self.client_secret, 'refresh_token': self.refresh_token})

    def payload(self):
        fields = {'grant_type': 'refresh_token', 'client_id': self.client_id,
                  'refresh_token': self.refresh_token}
        if self.client_secret:
            fields['client_secret'] = self.client_secret
        return urlencode(fields).encode('ascii')


def refresh_credential(client_id, client_secret, refresh_token, endpoint):
    """Create a bounded vault record without DNS, a request or account discovery."""
    return GoogleRefreshRequest(endpoint, client_id, client_secret, refresh_token).record()


def parse_credential(record, endpoint):
    """Return a typed refresh request, or None for the existing manual-token type."""
    try:
        if type(record) is not str or not 1 <= len(record.encode('utf-8')) <= MAX_CREDENTIAL_BYTES:
            raise ValueError
        value = json.loads(record, object_pairs_hook=_unique,
                           parse_constant=lambda item: (_ for _ in ()).throw(ValueError()))
        if type(value) is not dict:
            raise ValueError
        if value.get('schema') != SCHEMA:
            google_oauth_token(record, endpoint)
            return None
        if (set(value) != {'schema', 'endpoint', 'client_id', 'client_secret', 'refresh_token'}
                or value['endpoint'] != endpoint):
            raise ValueError
        return GoogleRefreshRequest(endpoint, value['client_id'], value['client_secret'], value['refresh_token'])
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
        raise ProviderError('Reconnect the selected Advanced v3 account with a valid endpoint-bound OAuth credential.') from None


def decode_token_response(raw, request, *, started, wall_started, guard):
    """Validate the bounded response; never accept a new grant or persist a token."""
    try:
        if (type(request) is not GoogleRefreshRequest or type(raw) is not bytes
                or not 0 < len(raw) <= MAX_RESPONSE_BYTES):
            raise ValueError
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                           parse_constant=lambda item: (_ for _ in ()).throw(ValueError()))
        if (type(value) is not dict
                or not {'access_token', 'expires_in', 'token_type'} <= set(value)
                or set(value) - {'access_token', 'expires_in', 'token_type', 'scope',
                                 'id_token', 'refresh_token', 'refresh_token_expires_in'}
                or type(value['token_type']) is not str or value['token_type'].casefold() != 'bearer'
                or type(value['expires_in']) is not int or not CLOCK_MARGIN < value['expires_in'] <= 43200
                or type(value['access_token']) is not str
                or re.fullmatch(r'[A-Za-z0-9._~+/=-]{8,2200}', value['access_token']) is None
                or value['access_token'].startswith('AIza')):
            raise ValueError
        if 'scope' in value:
            scope = value['scope']
            if (type(scope) is not str or len(scope) > 4096
                    or any(ord(char) < 32 or ord(char) > 126 for char in scope)
                    or not TRANSLATION_SCOPES.intersection(scope.split())):
                raise ValueError
        if 'refresh_token' in value and value['refresh_token'] != request.refresh_token:
            raise ProviderError('Google changed the refresh credential. Reconnect explicitly before translating.')
        if 'refresh_token_expires_in' in value and (
                type(value['refresh_token_expires_in']) is not int or value['refresh_token_expires_in'] <= 0):
            raise ValueError
        if 'id_token' in value and (type(value['id_token']) is not str or len(value['id_token']) > MAX_RESPONSE_BYTES):
            raise ValueError
        token = value['access_token']
        if token == request.refresh_token or (request.client_secret and token == request.client_secret):
            raise ValueError
        expires, wall_expires = started + value['expires_in'], wall_started + value['expires_in']
        guard()
        if expires <= monotonic() + CLOCK_MARGIN or wall_expires <= time() + CLOCK_MARGIN:
            raise ValueError
        return token, wall_expires, expires
    except ProviderError:
        raise
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
        raise ProviderError('Google returned unsuitable OAuth token metadata. No response or credential details were logged.') from None


class GoogleTokenSession:
    """At most sixteen memory-only entries, each following a fresh vault read."""

    def __init__(self):
        self._tokens = {}
        self._lock = Lock()

    def token(self, profile, record, *, exchange, deadline, guard):
        if type(deadline) not in (int, float) or not math.isfinite(deadline):
            raise ProviderError('The Google operation has no valid remaining time budget.')
        guard()
        request = parse_credential(record, profile.endpoint)
        if request is None:
            token, expires = google_oauth_token(record, profile.endpoint)
            return token, expires, None
        key = (profile.fingerprint, profile.credential_ref, profile.endpoint)
        digest = sha256(record.encode('utf-8')).hexdigest()
        held = False
        try:
            while not held:
                guard()
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ProviderError('The approved Google operation exceeded its total elapsed-time budget.')
                held = self._lock.acquire(timeout=min(0.05, remaining))
            guard()
            cached = self._tokens.get(key)
            if (cached and cached[0] == digest and cached[3] > monotonic() + CLOCK_MARGIN
                    and cached[2] > time() + CLOCK_MARGIN):
                return cached[1], cached[2], cached[3]
            self._tokens.pop(key, None)
            started, wall_started = monotonic(), time()
            raw = exchange(request, deadline=deadline, cancelled=lambda: (guard(), False)[1])
            guard()
            token, wall_expires, expires = decode_token_response(
                raw, request, started=started, wall_started=wall_started, guard=guard)
            self._tokens = {entry: value for entry, value in self._tokens.items()
                            if value[3] > monotonic() + CLOCK_MARGIN and value[2] > time() + CLOCK_MARGIN}
            if len(self._tokens) >= 16:
                self._tokens.pop(next(iter(self._tokens)))
            self._tokens[key] = (digest, token, wall_expires, expires)
            return token, wall_expires, expires
        finally:
            if held:
                self._lock.release()

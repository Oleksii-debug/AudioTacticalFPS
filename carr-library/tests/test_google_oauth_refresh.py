"""Current OAuth renewal with real profiles/ledger and controlled HTTP only."""
from dataclasses import replace
from hashlib import sha256
import io
import json
from pathlib import Path
import socket
import ssl
from threading import Event, Thread
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from carr_library import google_oauth, providers
from carr_library.google_oauth import (GoogleRefreshRequest, GoogleTokenSession, parse_credential,
    refresh_credential, MAX_CREDENTIAL_BYTES, MAX_RESPONSE_BYTES)
from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval, ProfileStore,
    ProviderError, ProviderGateway, ProviderProfile, google_oauth_token, translation_request)

ENDPOINT = 'https://translation.googleapis.com/v3/projects/123456789/locations/us-central1'
CLIENT = '123456789-synthetic.apps.googleusercontent.com'
CLIENT_SECRET = 'SYNTHETIC_DESKTOP_SECRET'
REFRESH = 'SYNTHETIC_REFRESH_GRANT_NEVER_REAL'
ACCESS = 'SYNTHETIC_ACCESS_TOKEN_NEVER_REAL'
MODEL = 'projects/123456789/locations/us-central1/models/general/nmt'


class Vault:
    def __init__(self):
        self.values, self.reads, self.writes, self.deletes = {}, [], [], []
        self.on_get = lambda: None
        self.on_put = lambda: None

    def put(self, reference, binding, value):
        self.writes.append((reference, binding, value))
        self.values[reference, binding] = value
        self.on_put()

    def get(self, reference, binding):
        self.reads.append((reference, binding))
        self.on_get()
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.deletes.append((reference, binding))
        self.values.pop((reference, binding), None)


def profile(**changes):
    return replace(ProviderProfile('google-refresh', 'Reviewed account', 'google-translation-v3',
        ENDPOINT, 'general/nmt', ('translation',)), **changes)


def token_reply(**changes):
    value = dict(access_token=ACCESS, expires_in=3600, token_type='Bearer',
                 scope='https://www.googleapis.com/auth/cloud-translation')
    value.update(changes)
    return json.dumps(value).encode()


def translated(raw):
    body = json.loads(raw)
    return json.dumps({'translations': [{'translatedText': 'Похідний ' + body['contents'][0],
                                        'model': body['model']}]}, ensure_ascii=False).encode()


class Transport:
    def __init__(self):
        self.exchanges, self.calls = [], []
        self.reply = token_reply()
        self.on_refresh = lambda: None
        self.on_post = lambda: None

    def refresh_google(self, request, **options):
        self.exchanges.append((request, options))
        options['cancelled']()
        self.on_refresh()
        return self.reply

    def post(self, selected, route, raw, headers, **options):
        self.calls.append((selected, route, raw, dict(headers), options))
        self.on_post()
        return translated(raw)

    def get(self, selected, route, headers, **options):
        self.calls.append((selected, route, None, dict(headers), options))
        return json.dumps({'languages': [
            {'languageCode': 'en', 'displayName': 'English', 'supportSource': True},
            {'languageCode': 'uk', 'displayName': 'Українська', 'supportTarget': True}]}).encode()


@pytest.fixture
def clock(monkeypatch):
    value = SimpleNamespace(mono=1000.0, wall=1_800_000_000.0)
    monkeypatch.setattr(providers, 'monotonic', lambda: value.mono)
    monkeypatch.setattr(providers, 'time', lambda: value.wall)
    monkeypatch.setattr(google_oauth, 'monotonic', lambda: value.mono)
    monkeypatch.setattr(google_oauth, 'time', lambda: value.wall)
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: pytest.fail('Unexpected real DNS'))
    return value


def environment(tmp_path, clock):
    root = tmp_path / 'library'
    root.mkdir()
    vault, transport = Vault(), Transport()
    store = ProfileStore(root / 'api-connections.json', vault)
    original = store.save(profile())
    selected = store.save_google_refresh(original, CLIENT, CLIENT_SECRET, REFRESH)
    vault.reads.clear()
    ledger = BudgetLedger(root / 'api-operations.sqlite')
    gateway = ProviderGateway(ledger, vault=vault, transport=transport)
    return SimpleNamespace(root=root, vault=vault, transport=transport, store=store,
                           selected=selected, ledger=ledger, gateway=gateway, clock=clock)


def approved(selected, request, job='job', **changes):
    values = dict(job_id=job, profile_fingerprint=selected.fingerprint,
        request_hashes=(request.fingerprint(selected),), budget_micros=100, max_calls=1,
        mode='APPROVED_REMOTE')
    values.update(changes)
    return JobApproval(**values)


def run(h, identity='request', *, permit=None, cancelled=lambda: False):
    request = translation_request(h.selected, 'Private original Україна', 'en', 'uk')
    return h.gateway.perform(h.selected, request, approval=permit or approved(h.selected, request, identity),
                             operation_id=identity, estimated_micros=100, cancelled=cancelled)


@pytest.mark.parametrize('secret', ('', CLIENT_SECRET))
def test_explicit_record_has_exact_existing_vault_bound_and_no_network(clock, secret):
    raw = refresh_credential(CLIENT, secret, REFRESH, ENDPOINT)
    request = parse_credential(raw, ENDPOINT)
    assert type(request) is GoogleRefreshRequest
    assert json.loads(raw) == {'schema': 'carr-google-oauth-refresh/1', 'endpoint': ENDPOINT,
        'client_id': CLIENT, 'client_secret': secret, 'refresh_token': REFRESH}
    assert len(raw.encode()) <= MAX_CREDENTIAL_BYTES == 2400
    assert REFRESH not in repr(request) and CLIENT_SECRET not in repr(request)


@pytest.mark.parametrize('case', ('client-url', 'client-space', 'short-refresh', 'refresh-space',
                                  'secret-newline', 'record-limit', 'wrong-host', 'non-string'))
def test_invalid_explicit_grants_cannot_enter_the_vault(clock, case):
    client, secret, refresh, endpoint = CLIENT, CLIENT_SECRET, REFRESH, ENDPOINT
    if case == 'client-url':
        client = 'https://wrong.invalid/client'
    elif case == 'client-space':
        client = CLIENT + ' '
    elif case == 'short-refresh':
        refresh = 'short'
    elif case == 'refresh-space':
        refresh += '\n'
    elif case == 'secret-newline':
        secret += '\r'
    elif case == 'record-limit':
        client, secret, refresh = 'a' * 260 + '.apps.googleusercontent.com', 's' * 256, 'r' * 1800
    elif case == 'wrong-host':
        endpoint = endpoint.replace('translation.googleapis.com', 'translation.googleapis.com.evil.test')
    else:
        refresh = False
    with pytest.raises(ProviderError):
        refresh_credential(client, secret, refresh, endpoint)


@pytest.mark.parametrize('case', ('duplicate', 'extra', 'endpoint', 'malformed', 'nonfinite', 'bytes'))
def test_stored_refresh_record_is_closed_and_cannot_rebind_destination(clock, case):
    raw = refresh_credential(CLIENT, CLIENT_SECRET, REFRESH, ENDPOINT)
    if case == 'duplicate':
        raw = raw[:-1] + ',"schema":"carr-google-oauth-refresh/1"}'
    elif case == 'extra':
        raw = raw[:-1] + ',"authorization_code":"never"}'
    elif case == 'endpoint':
        raw = raw.replace('us-central1', 'global')
    elif case == 'malformed':
        raw = '{"schema":'
    elif case == 'nonfinite':
        raw = raw[:-1] + ',"expiry":NaN}'
    else:
        raw = raw.encode()
    with pytest.raises(ProviderError):
        parse_credential(raw, ENDPOINT)


@pytest.mark.parametrize('preserve', (False, True))
def test_actual_profile_update_requires_explicit_same_account_to_retain_approvals(tmp_path, clock, preserve):
    h = environment(tmp_path, clock)
    before = h.store.path.read_bytes()
    prior = h.selected
    saved = h.store.save_google_refresh(prior, CLIENT, '', REFRESH + '_NEW',
                                        renew_same_account=preserve)
    assert (saved.credential_ref == prior.credential_ref) is preserve
    assert (saved.fingerprint == prior.fingerprint) is preserve
    assert (h.store.path.read_bytes() == before) is preserve
    record = h.vault.values[saved.credential_ref, saved.credential_binding]
    assert parse_credential(record, ENDPOINT).refresh_token == REFRESH + '_NEW'
    assert REFRESH not in h.store.path.read_text(encoding='utf-8')
    assert CLIENT_SECRET not in json.dumps(h.store.export_profiles())
    if preserve:
        assert not h.vault.deletes
    else:
        assert h.vault.deletes == [(prior.credential_ref, prior.credential_binding)]


@pytest.mark.parametrize('boundary', ('before-lock', 'vault-write', 'guard'))
def test_real_profile_cas_and_prepublication_guard_keep_prior_profile_and_key(tmp_path, clock, boundary):
    h = environment(tmp_path, clock)
    original = h.store.path.read_bytes()
    old_values = dict(h.vault.values)
    changed = replace(h.selected, name='Changed review')
    guard = lambda: None
    if boundary == 'before-lock':
        h.store.save(changed)
        original = h.store.path.read_bytes()
    elif boundary == 'vault-write':
        # A real competing JSON write deliberately bypasses the cooperative lock.
        h.vault.on_put = lambda: h.store.path.write_text(
            json.dumps({'version': 1, 'profiles': [providers.asdict(changed)]}), encoding='utf-8')
    else:
        def guard():
            raise InterruptedError('Original cancelled configuration')
    with pytest.raises((ProviderError, InterruptedError)):
        h.store.save_google_refresh(h.selected, CLIENT, '', REFRESH + '_NEW', current=guard)
    current = h.store.profiles()[0]
    assert current == (changed if boundary != 'guard' else h.selected)
    assert h.vault.values == old_values
    if boundary != 'vault-write':
        assert h.store.path.read_bytes() == original


def test_ambiguous_same_account_vault_write_is_retained_without_rollback_or_retry(tmp_path, clock):
    h = environment(tmp_path, clock)
    original, writes = h.store.path.read_bytes(), len(h.vault.writes)
    def failed_after_commit():
        raise OSError('synthetic secret must not be exposed')
    h.vault.on_put = failed_after_commit
    with pytest.raises(ProviderError, match='conclusively') as caught:
        h.store.save_google_refresh(h.selected, CLIENT, '', REFRESH + '_NEW', renew_same_account=True)
    assert 'synthetic secret' not in str(caught.value) and caught.value.__cause__ is None
    assert len(h.vault.writes) == writes + 1 and not h.vault.deletes
    assert h.store.path.read_bytes() == original
    assert parse_credential(h.vault.values[h.selected.credential_ref, h.selected.credential_binding],
                            ENDPOINT).refresh_token == REFRESH + '_NEW'


@pytest.mark.parametrize('case', ('local-only', 'changed-data', 'changed-profile', 'no-estimate',
                                  'over-budget', 'cancelled'))
def test_job_authority_and_real_budget_reservation_precede_any_refresh_or_vault_read(tmp_path, clock, case):
    h = environment(tmp_path, clock)
    request = translation_request(h.selected, 'Private original Україна', 'en', 'uk')
    permit, estimate = approved(h.selected, request), 100
    if case == 'local-only':
        permit = replace(permit, mode='LOCAL_ONLY')
    elif case == 'changed-data':
        request = replace(request, text='Unapproved text')
    elif case == 'changed-profile':
        permit = replace(permit, profile_fingerprint='f' * 64)
    elif case == 'no-estimate':
        estimate = None
    elif case == 'over-budget':
        permit = replace(permit, budget_micros=99)
    with pytest.raises(ProviderError):
        h.gateway.perform(h.selected, request, approval=permit, operation_id='request',
            estimated_micros=estimate, cancelled=lambda: case == 'cancelled')
    assert not h.vault.reads and not h.transport.exchanges and not h.transport.calls
    assert not h.ledger.report('job')


def test_refresh_is_one_typed_exchange_after_actual_reservation_and_contains_no_task_data(tmp_path, clock):
    h = environment(tmp_path, clock)
    def reserved():
        row = h.ledger.report('request')[0]
        assert row['state'] == 'reserved' and row['estimate_micros'] == 100
        assert row['request_hash'] == translation_request(
            h.selected, 'Private original Україна', 'en', 'uk').fingerprint(h.selected)
    h.transport.on_refresh = reserved
    output = run(h)
    assert len(h.transport.exchanges) == len(h.transport.calls) == 1
    request, options = h.transport.exchanges[0]
    assert type(request) is GoogleRefreshRequest
    assert parse_qs(request.payload().decode()) == {'grant_type': ['refresh_token'],
        'client_id': [CLIENT], 'client_secret': [CLIENT_SECRET], 'refresh_token': [REFRESH]}
    assert 'Private' not in request.payload().decode() and 'Україна' not in request.record()
    _, _, raw, headers, paid_options = h.transport.calls[0]
    assert headers == {'Authorization': 'Bearer ' + ACCESS, 'X-goog-user-project': '123456789'}
    assert options['deadline'] == paid_options['deadline'] == 1120
    assert REFRESH.encode() not in raw and CLIENT_SECRET.encode() not in raw
    assert h.ledger.report('request')[0]['output_sha256'] == sha256(output).hexdigest()


@pytest.mark.parametrize('case', ('duplicate', 'nonfinite', 'wrong-token-type', 'boolean-expiry',
                                  'too-short-expiry', 'too-long-expiry', 'api-key', 'secret-token',
                                  'wrong-scope', 'rotated-grant', 'unknown-field', 'invalid-utf8',
                                  'oversized', 'empty'))
def test_rejected_token_response_stops_before_paid_request_and_retains_unsent_ledger(tmp_path, clock, case):
    h = environment(tmp_path, clock)
    value = json.loads(token_reply())
    if case == 'duplicate':
        raw = b'{"access_token":"x","access_token":"y","expires_in":3600,"token_type":"Bearer"}'
    elif case == 'nonfinite':
        raw = b'{"access_token":"SYNTHETIC_TOKEN","expires_in":NaN,"token_type":"Bearer"}'
    elif case == 'invalid-utf8':
        raw = b'\xff'
    elif case == 'oversized':
        raw = b' ' * (MAX_RESPONSE_BYTES + 1)
    elif case == 'empty':
        raw = b''
    else:
        if case == 'wrong-token-type':
            value['token_type'] = 'DPoP'
        elif case == 'boolean-expiry':
            value['expires_in'] = True
        elif case == 'too-short-expiry':
            value['expires_in'] = 60
        elif case == 'too-long-expiry':
            value['expires_in'] = 43201
        elif case == 'api-key':
            value['access_token'] = 'AIza' + 'a' * 30
        elif case == 'secret-token':
            value['access_token'] = REFRESH
        elif case == 'wrong-scope':
            value['scope'] = 'https://www.googleapis.com/auth/drive'
        elif case == 'rotated-grant':
            value['refresh_token'] = REFRESH + '_OTHER'
        else:
            value['execute'] = 'never'
        raw = json.dumps(value).encode()
    h.transport.reply = raw
    with pytest.raises(ProviderError, match='No request was sent') as caught:
        run(h)
    assert not h.transport.calls and len(h.transport.exchanges) == 1
    assert h.ledger.report('request')[0]['state'] == 'cancelled_before_send'
    assert ACCESS not in str(caught.value) and REFRESH not in str(caught.value)
    assert not h.gateway._google_tokens._tokens


@pytest.mark.parametrize('boundary', ('reservation', 'vault', 'renewal', 'paid'))
def test_one_original_elapsed_deadline_covers_real_reservation_renewal_and_paid_call(tmp_path, clock, monkeypatch, boundary):
    h = environment(tmp_path, clock)
    if boundary == 'reservation':
        original = h.ledger.reserve
        def reserve(*args):
            original(*args)
            clock.mono += 121
        monkeypatch.setattr(h.ledger, 'reserve', reserve)
    elif boundary == 'vault':
        h.vault.on_get = lambda: setattr(clock, 'mono', clock.mono + 121)
    elif boundary == 'renewal':
        h.transport.on_refresh = lambda: setattr(clock, 'mono', clock.mono + 121)
    else:
        h.transport.on_refresh = lambda: setattr(clock, 'mono', clock.mono + 100)
        h.transport.on_post = lambda: setattr(clock, 'mono', clock.mono + 21)
    with pytest.raises(ProviderError):
        run(h)
    assert h.ledger.report('request')[0]['state'] == ('uncertain' if boundary == 'paid' else 'cancelled_before_send')
    assert len(h.transport.calls) == (1 if boundary == 'paid' else 0)
    if boundary == 'paid':
        assert h.transport.calls[0][4]['deadline'] == 1120
    if boundary == 'reservation':
        assert not h.vault.reads and not h.transport.exchanges


@pytest.mark.parametrize('change', ('removed', 'changed', 'near-expiry'))
def test_cached_access_still_reads_vault_and_never_borrows_an_old_grant(tmp_path, clock, change):
    h = environment(tmp_path, clock)
    run(h, 'first')
    before = len(h.vault.reads)
    if change == 'removed':
        h.vault.delete(h.selected.credential_ref, h.selected.credential_binding)
        with pytest.raises(ProviderError):
            run(h, 'second')
        assert len(h.transport.exchanges) == len(h.transport.calls) == 1
    else:
        if change == 'changed':
            h.store.save_google_refresh(h.selected, CLIENT, '', REFRESH + '_NEW', renew_same_account=True)
        else:
            clock.mono += 3541
            clock.wall += 3541
        run(h, 'second')
        assert len(h.transport.exchanges) == len(h.transport.calls) == 2
    assert len(h.vault.reads) > before


def test_fresh_vault_guard_refuses_grant_change_during_exchange_without_billing(tmp_path, clock):
    h = environment(tmp_path, clock)
    h.transport.on_refresh = lambda: h.store.save_google_refresh(
        h.selected, CLIENT, '', REFRESH + '_OTHER', renew_same_account=True)
    with pytest.raises(ProviderError):
        run(h)
    assert len(h.transport.exchanges) == 1 and not h.transport.calls
    assert h.ledger.report('request')[0]['state'] == 'cancelled_before_send'


def test_current_manual_same_account_tokens_remain_manual_and_exactly_resumable(tmp_path, clock):
    h = environment(tmp_path, clock)
    before = h.store.path.read_bytes()
    selected = h.store.save_google_token(h.selected, ACCESS, clock.wall + 600, renew_same_account=True)
    assert selected == h.selected and h.store.path.read_bytes() == before
    assert google_oauth_token(h.vault.values[selected.credential_ref, selected.credential_binding],
                              ENDPOINT) == (ACCESS, clock.wall + 600)
    run(h)
    assert not h.transport.exchanges and len(h.transport.calls) == 1
    assert h.transport.calls[0][3]['Authorization'] == 'Bearer ' + ACCESS


def test_unknown_paid_result_never_retries_or_refreshes_again_even_after_gateway_restart(tmp_path, clock):
    h = environment(tmp_path, clock)
    def uncertain():
        raise OSError('private token and source must not escape')
    h.transport.on_post = uncertain
    with pytest.raises(ProviderError, match='uncertain') as caught:
        run(h)
    assert 'private token' not in str(caught.value)
    assert h.ledger.report('request')[0]['state'] == 'uncertain'
    h.gateway = ProviderGateway(BudgetLedger(h.ledger.path), vault=h.vault, transport=h.transport)
    with pytest.raises(ProviderError, match='already recorded'):
        run(h)
    assert len(h.transport.exchanges) == len(h.transport.calls) == 1


def test_session_wait_uses_same_deadline_and_preserves_original_cancellation_object(clock):
    session = GoogleTokenSession()
    selected = profile(credential_ref='url-api-' + 'a' * 32)
    record = refresh_credential(CLIENT, '', REFRESH, ENDPOINT)
    entered, finish = Event(), Event()
    original = InterruptedError('original cancelled wait')
    failures = []
    session._lock.acquire()
    def worker():
        try:
            observations = []
            def guard():
                observations.append(True)
                if len(observations) == 2:
                    entered.set()
                if len(observations) >= 3:
                    raise original
            session.token(selected, record, exchange=lambda *a, **k: pytest.fail('No exchange'),
                          deadline=clock.mono + 120, guard=guard)
        except BaseException as error:
            failures.append(error)
        finally:
            finish.set()
    thread = Thread(target=worker)
    thread.start()
    try:
        assert entered.wait(2) and finish.wait(2)
    finally:
        session._lock.release()
        thread.join(2)
    assert not thread.is_alive() and failures == [original] and not session._tokens


class Wire:
    """Controlled socket boundary; actual current DNS/TLS/framing code still runs."""
    def __init__(self, monkeypatch, rows):
        self.rows, self.connections, self.contexts, self.resolutions = list(rows), [], [], []
        self.addresses = ['142.250.190.78']
        self.on_dns = lambda: None
        self.on_connect = lambda connection: None
        self.on_request = lambda connection: None
        self.on_read = lambda connection: None
        original_context = ssl.SSLContext
        wire = self

        class Connection:
            def __init__(self, host, port, timeout):
                self.host, self.port, self.timeout = host, port, timeout
                self.row = wire.rows.pop(0)
                self.calls, self.timeouts, self.closed = [], [], 0
                self.sock = SimpleNamespace(settimeout=self.timeouts.append)
                self.body = None
                wire.connections.append(self)
            def connect(self):
                wire.on_connect(self)
            def request(self, method, target, *, body, headers):
                self.calls.append((method, target, body, dict(headers)))
                self.body = body
                wire.on_request(self)
            def getresponse(self):
                raw = self.row.get('raw', token_reply())
                if callable(raw):
                    raw = raw(self.body)
                self.stream = io.BytesIO(raw)
                self.status = self.row.get('status', 200)
                return self
            def getheader(self, name, default=None):
                raw = self.stream.getvalue()
                return {'Content-Type': self.row.get('content_type', 'application/json; charset=utf-8'),
                        'Content-Length': self.row.get('length', str(len(raw)))}.get(name, default)
            def read(self, maximum):
                wire.on_read(self)
                return self.stream.read(min(maximum, self.row.get('chunk', maximum)))
            def close(self):
                self.closed += 1

        def resolve(host, port, **options):
            self.resolutions.append((host, port, options))
            self.on_dns()
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port))
                    for address in self.addresses]

        def context(protocol):
            actual = original_context(protocol)
            actual.wrap_socket = lambda sock, *, server_hostname: (
                setattr(actual, 'observed_server_hostname', server_hostname) or sock)
            self.contexts.append(actual)
            return actual

        monkeypatch.setattr(providers.socket, 'getaddrinfo', resolve)
        monkeypatch.setattr(providers.http.client, 'HTTPConnection', Connection)
        monkeypatch.setattr(providers, 'ssl', SimpleNamespace(
            PROTOCOL_TLS_CLIENT=ssl.PROTOCOL_TLS_CLIENT, SSLContext=context))


@pytest.mark.parametrize('secret', ('', CLIENT_SECRET))
def test_real_transport_uses_only_fixed_refresh_authority_verified_tls_and_exact_form(monkeypatch, clock, secret):
    monkeypatch.setenv('HTTPS_PROXY', 'http://127.0.0.1:9')
    monkeypatch.setenv('SSLKEYLOGFILE', '/forbidden-key-log')
    wire = Wire(monkeypatch, [{}])
    grant = GoogleRefreshRequest(ENDPOINT, CLIENT, secret, REFRESH)
    assert DirectTransport().refresh_google(grant, deadline=1120) == token_reply()
    connection = wire.connections[0]
    assert wire.resolutions[0][:2] == ('oauth2.googleapis.com', 443)
    assert connection.host == '142.250.190.78' and connection.port == 443 and connection.timeout == 30
    method, target, raw, headers = connection.calls[0]
    assert (method, target) == ('POST', '/token')
    wanted = {'grant_type': ['refresh_token'], 'client_id': [CLIENT], 'refresh_token': [REFRESH]}
    if secret:
        wanted['client_secret'] = [secret]
    assert parse_qs(raw.decode()) == wanted
    assert headers == {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json',
                       'Host': 'oauth2.googleapis.com', 'Connection': 'close'}
    context = wire.contexts[0]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED and context.keylog_filename is None
    assert context.observed_server_hostname == 'oauth2.googleapis.com'
    assert connection.closed == 1 and all(0 < timeout <= 30 for timeout in connection.timeouts)


@pytest.mark.parametrize('case', ('redirect', 'status', 'content-type', 'truncated', 'declared-oversize',
                                  'actual-oversize', 'empty', 'private-dns', 'cancel-connect'))
def test_token_http_refusal_never_follows_redirect_or_leaves_a_connection(monkeypatch, clock, case):
    row, cancelled = {}, [False]
    if case == 'redirect':
        row['status'] = 302
    elif case == 'status':
        row['status'] = 401
    elif case == 'content-type':
        row['content_type'] = 'text/html'
    elif case == 'truncated':
        row['length'] = str(len(token_reply()) + 1)
    elif case == 'declared-oversize':
        row['length'] = str(MAX_RESPONSE_BYTES + 1)
    elif case == 'actual-oversize':
        row.update(raw=b'x' * (MAX_RESPONSE_BYTES + 1), length=None)
    elif case == 'empty':
        row['raw'] = b''
    wire = Wire(monkeypatch, [row])
    if case == 'private-dns':
        wire.addresses.append('127.0.0.1')
    elif case == 'cancel-connect':
        wire.on_connect = lambda connection: cancelled.__setitem__(0, True)
    with pytest.raises(ProviderError):
        DirectTransport().refresh_google(GoogleRefreshRequest(ENDPOINT, CLIENT, '', REFRESH),
                                          deadline=1120, cancelled=lambda: cancelled[0])
    assert len(wire.resolutions) == 1
    assert len(wire.connections) == (0 if case == 'private-dns' else 1)
    assert all(connection.closed == 1 for connection in wire.connections)
    if case == 'cancel-connect':
        assert wire.connections[0].calls == []


@pytest.mark.parametrize('boundary', ('dns', 'connect', 'token-stream'))
def test_native_exchange_rechecks_original_deadline_after_each_blocking_boundary(monkeypatch, clock, boundary):
    wire = Wire(monkeypatch, [{}])
    if boundary == 'dns':
        wire.on_dns = lambda: setattr(clock, 'mono', 1121)
    elif boundary == 'connect':
        wire.on_connect = lambda connection: setattr(clock, 'mono', 1121)
    else:
        wire.on_read = lambda connection: setattr(clock, 'mono', clock.mono + 61)
    with pytest.raises(ProviderError, match='time budget|elapsed-time budget'):
        DirectTransport().refresh_google(GoogleRefreshRequest(ENDPOINT, CLIENT, '', REFRESH),
                                          deadline=1120)
    assert all(connection.closed == 1 for connection in wire.connections)
    if boundary != 'token-stream':
        assert not any(connection.calls for connection in wire.connections)


def test_real_shared_transport_uses_remaining_twenty_seconds_for_paid_google_request(tmp_path, clock, monkeypatch):
    h = environment(tmp_path, clock)
    wire = Wire(monkeypatch, [{}, {'raw': translated}])
    h.gateway = ProviderGateway(h.ledger, vault=h.vault, transport=DirectTransport())
    def after_token(connection):
        if connection is wire.connections[0]:
            clock.mono = 1100
    wire.on_read = after_token
    run(h)
    assert len(wire.connections) == 2 and all(connection.closed == 1 for connection in wire.connections)
    assert wire.connections[0].timeout == 30 and wire.connections[1].timeout == 20
    assert wire.connections[1].calls[0][1] == '/v3/projects/123456789/locations/us-central1:translateText'
    assert all(timeout <= 20 for timeout in wire.connections[1].timeouts)
    assert h.ledger.report('request')[0]['state'] == 'complete'


def test_monotonic_cached_expiry_cannot_be_extended_by_a_backward_wall_clock(tmp_path, clock):
    h = environment(tmp_path, clock)
    run(h, 'first')
    clock.mono += 3541
    clock.wall -= 10000
    run(h, 'second')
    assert len(h.transport.exchanges) == 2
    assert len(h.transport.calls) == 2


def test_real_translation_job_reuses_accepted_chunk_after_refresh_failure_and_explicit_reconnection(tmp_path, clock):
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval, split_text
    app = LibraryApp(tmp_path / 'actual-library')
    app.create_workspace('OAuth recovery')
    vault, transport = Vault(), Transport()
    store = ProfileStore(app.root / 'api-connections.json', vault)
    initial = store.save(profile())
    selected = store.save_google_refresh(initial, CLIENT, CLIENT_SECRET, REFRESH)
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=vault, transport=transport)
    service = TranslationService(app.root, profiles=store, gateway=gateway)
    service.refresh_languages(selected, approval=language_approval(selected))
    source = 'A retained original paragraph Україна. ' * 1000
    permit = translation_approval(selected, source, 'en', 'uk', 1_000_001)
    identity = service.submit(selected, source, 'en', 'uk', approval=permit)
    stop = Event()
    partial = service.resume(identity, cancelled=stop.is_set, progress=lambda *args: stop.set())
    assert partial['status'] == 'paused' and partial['completed'] == 1
    first = service.jobs.load(identity)['receipts'][0]
    first_call_count = len(transport.calls)
    clock.mono += 3601
    clock.wall += 3601
    transport.reply = b'{"error":"invalid_grant"}'
    with pytest.raises(ProviderError, match='No request was sent'):
        service.resume(identity)
    failed = service.jobs.load(identity)
    assert failed['status'] == 'attention' and len(failed['receipts']) == 1
    assert len(transport.calls) == first_call_count
    assert service.jobs.load(identity)['receipts'][0] == first
    before = store.path.read_bytes()
    store.save_google_refresh(selected, CLIENT, '', REFRESH + '_RECONNECTED', renew_same_account=True)
    assert store.path.read_bytes() == before
    transport.reply = token_reply()
    completed = service.resume(identity)
    assert completed['status'] == 'complete'
    state = service.jobs.load(identity)
    assert state['source_text'] == source and state['receipts'][0] == first
    completed_rows = [row for row in gateway.ledger.report(identity) if row['state'] == 'complete']
    assert len(completed_rows) == len(split_text(source))
    bodies = [json.loads(call[2])['contents'][0] for call in transport.calls if call[2] is not None]
    assert bodies == list(split_text(source))
    assert service.resume(identity)['status'] == 'complete'
    assert len([call for call in transport.calls if call[2] is not None]) == len(bodies)

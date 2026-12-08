"""Synthetic OAuth vault-record admission; no authority or network access."""
from datetime import datetime, timezone
import json

import pytest

from carr_library import providers


ENDPOINT = 'https://translation.googleapis.com/v3/projects/123456789/locations/us-central1'
TOKEN = 'SYNTHETIC_OAUTH_FIXTURE_NOT_A_REAL_CREDENTIAL'
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(providers, 'time', lambda: NOW)


def iso_expiry():
    return datetime.fromtimestamp(NOW + 3600, timezone.utc).isoformat()


@pytest.mark.parametrize('expires', [NOW + 3600, NOW + 3600.25, iso_expiry()])
def test_issuer_input_becomes_numeric_vault_record(expires):
    record = providers.google_oauth_credential(TOKEN, expires, ENDPOINT)
    token, expiry = providers.google_oauth_token(record, ENDPOINT)
    assert token == TOKEN
    assert type(expiry) in (int, float)
    assert expiry == (NOW + 3600 if isinstance(expires, str) else expires)
    assert type(json.loads(record)['expires_at']) in (int, float)


@pytest.mark.parametrize('value', [iso_expiry(), iso_expiry().replace('+00:00', 'Z'),
    True, None, [], {}, NOW, NOW + 43201, float('nan'), float('inf')])
def test_rejects_noncanonical_or_out_of_window_vault_expiry(value):
    record = json.loads(providers.google_oauth_credential(TOKEN, NOW + 3600, ENDPOINT))
    record['expires_at'] = value
    with pytest.raises(providers.ProviderError) as error:
        providers.google_oauth_token(json.dumps(record, separators=(',', ':')), ENDPOINT)
    assert TOKEN not in str(error.value)
    assert ENDPOINT not in str(error.value)


def test_rejects_duplicate_expiry_and_other_endpoint():
    record = providers.google_oauth_credential(TOKEN, NOW + 3600, ENDPOINT)
    duplicate = record[:-1] + ',"expires_at":1800004000}'
    with pytest.raises(providers.ProviderError):
        providers.google_oauth_token(duplicate, ENDPOINT)
    with pytest.raises(providers.ProviderError):
        providers.google_oauth_token(record, ENDPOINT.replace('123456789', '987654321'))

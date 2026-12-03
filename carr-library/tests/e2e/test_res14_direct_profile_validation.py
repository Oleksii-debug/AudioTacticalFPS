"""Direct UI/adapter profile construction: exact authority, safe errors, no network."""
from dataclasses import asdict
import traceback

import pytest
from carr_library.providers import ProviderError, ProviderProfile


MARKER = 'synthetic-private-marker'


def profile(**changes):
    fields = dict(id='sample', name='Український профіль', provider='openai-compatible',
                  endpoint='https://example.com/v1', model='synthetic', capabilities=('llm',))
    fields.update(changes)
    return ProviderProfile(**fields)


def assert_redacted(error):
    assert MARKER not in str(error)
    assert error.__cause__ is None
    rendered = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
    # The source line in the traceback is the call to profile, not its values.
    assert MARKER not in rendered


@pytest.mark.parametrize('endpoint,local', [
    ('https://example.com:0/v1', False),
    ('https://example.com:000/v1', False),
    ('https://example.com:/v1', False),
    ('https://[::1]:/v1', True),
    ('http://127.0.0.1:0/v1', True),
    ('http://[::1]:0/v1', True),
    ('http://[::1]junk:8080/v1', True),
    ('http://[::1]junk/v1', True),
    ('https://[2606:4700::1111]junk:443/v1', False),
    ('https://example.com/v1?', False),
    ('https://example.com/v1#', False),
    ('http://127.0.0.1:8080/?', True),
    ('http://[::1]:8080/#', True),
    ('https://example.com%2e/v1', False),
    ('https://ex_ample.com/v1', False),
    ('https://example.com!/v1', False),
    ('https://example.com;/v1', False),
    ('https://[::1%scope]/v1', True),
    ('https://example.com:65536/v1', False),
    ('https://example.com:-1/v1', False),
    ('https://example.com:abc/v1', False),
    ('https://example.com:' + MARKER + '/v1', False),
    ('https://[' + MARKER, False),
    ('https://[' + MARKER + ']/v1', False),
    ('https://example.com：443/v1', False),
    ('https://example.com\n/v1', False),
    ('https://example.com\t/v1', False),
    ('https://example.com /v1', False),
    ('https://example.com\\v1', False),
    ('https://name:' + MARKER + '@example.com/v1', False),
    ('https://example.com/v1?key=' + MARKER, False),
    ('https://example.com/v1#' + MARKER, False),
    ('https://example.com/v1/../v2', False),
    ('https://example.com/v1/%2f', False),
    ('http://example.com/v1', False),
    ('http://localhost/v1', True),
    ('http://192.168.1.1/v1', True),
    (None, False),
    (42, False),
    ('', False),
    ('https://example.com/' + 'a' * 2049, False),
])
def test_ambiguous_endpoint_authority_is_rejected_without_raw_parser_errors(endpoint, local):
    with pytest.raises(ProviderError) as caught:
        profile(endpoint=endpoint, local=local)
    assert_redacted(caught.value)


@pytest.mark.parametrize('field,value', [
    ('name', '\ud800'), ('name', '\udfff'), ('name', '\x7f'), ('name', '\x85'),
    ('name', '\x9f'), ('name', 'a\u2028b'), ('name', 'a\u2029b'), ('name', 'a\x00b'),
    ('model', '\ud800'), ('model', '\udfff'), ('model', '\x7f'), ('model', '\x85'),
    ('model', '\x9f'), ('model', 'a\u2028b'), ('model', 'a\u2029b'), ('model', 'a\x00b'),
    ('name', 42), ('name', ''), ('model', None), ('model', 'a' * 201),
    ('capabilities', (['llm'],)), ('capabilities', ({'llm': True},)),
    ('capabilities', (None,)), ('capabilities', (42,)), ('capabilities', ('llm', 'llm')),
    ('capabilities', ['llm']), ('capabilities', ()),
    ('credential_ref', 42), ('credential_ref', b'url-api-' + b'1' * 32),
    ('credential_ref', [MARKER]), ('credential_ref', {'key': MARKER}),
    ('credential_ref', MARKER), ('local', 1), ('local', 'yes'), ('provider', {}),
])
def test_invalid_direct_values_fail_before_persistence_or_fingerprint(field, value):
    with pytest.raises(ProviderError) as caught:
        profile(**{field: value})
    assert_redacted(caught.value)


@pytest.mark.parametrize('endpoint,local', [
    ('https://example.com/v1', False), ('https://EXAMPLE.COM:443/v1/', False),
    ('https://example.com:65535/v1', False), ('https://xn--e1afmkfd.xn--p1ai/v1', False),
    ('https://example.com./v1', False), ('https://[2606:4700::1111]:443/v1', False),
    ('http://127.0.0.1:8080/v1', True), ('http://127.0.0.2/v1', True),
    ('https://[::1]/v1', True), ('http://[0:0:0:0:0:0:0:1]:8080/v1', True),
])
def test_valid_exact_endpoint_and_unicode_profile_survive_fingerprinting(endpoint, local):
    selected = profile(endpoint=endpoint, local=local, name='Українська 日本語 café', model='model-1')
    assert selected.endpoint == endpoint
    assert len(selected.fingerprint) == 64 and len(selected.credential_binding) == 64
    raw = asdict(selected)
    raw['capabilities'] = list(raw['capabilities'])
    restored = ProviderProfile.from_dict(raw)
    assert restored == selected and restored.fingerprint == selected.fingerprint

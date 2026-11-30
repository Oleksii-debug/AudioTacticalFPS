"""Regression tests for untrusted metadata and portable local path components."""
import sys

import pytest

from carr_library.security._files import TrustError, component, directory, json_bytes, json_value


@pytest.mark.parametrize('name', [
    'COM¹', 'lpt².txt', 'COM³.backup', 'CONIN$', 'conout$.log', 'NUL .txt',
])
def test_windows_device_names_refused_before_filesystem_access(name, tmp_path):
    with pytest.raises(TrustError, match='Unsafe local filename'):
        component(name)
    with pytest.raises(TrustError, match='Unsafe local filename'):
        directory(tmp_path / name, create=True)
    assert not (tmp_path / name).exists()


@pytest.mark.parametrize('name', ['COM10', 'LPT0', 'COM⁴', 'Резонанс.json'])
def test_non_device_names_accepted(name):
    assert component(name) == name


@pytest.mark.parametrize('raw', [
    b'1e999', b'-1e999', b'{"value":[1e999]}', b'{"nested":{"value":-1e999}}',
    b'NaN', b'Infinity', b'-Infinity', b'{"key":1,"key":2}',
])
def test_invalid_json_numbers_and_duplicates_fail_closed(raw):
    with pytest.raises(TrustError):
        json_value(raw)


def test_integer_conversion_limit_is_a_trust_error(monkeypatch):
    # CPython exposes the limit on the supported modern runtimes. Restore it
    # even if the assertion fails, as it is process-global.
    if not hasattr(sys, 'set_int_max_str_digits'):
        pytest.skip('Runtime does not expose the integer conversion limit')
    original = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(640)
        with pytest.raises(TrustError, match='Invalid JSON integer'):
            json_value(b'{"build":' + b'9' * 641 + b'}')
    finally:
        sys.set_int_max_str_digits(original)


def test_finite_values_preserve_round_trip():
    value = {'build': 42, 'ratio': 1.25, 'large': 1e308, 'label': 'Резонанс'}
    assert json_value(json_bytes(value)) == value

"""Portable trusted-file admission and interruption regressions (no secrets)."""
import errno
import sys

import pytest

from carr_library.security import _files as trust


@pytest.mark.parametrize('name', [
    'CONIN$', 'conout$.txt', 'COM¹.json', 'COM²', 'lpt³.bin',
    'LPT¹', 'NUL .json', 'aux  .txt',
])
def test_windows_device_names_rejected_on_every_platform(name):
    with pytest.raises(trust.TrustError, match='Unsafe local filename'):
        trust.component(name)


@pytest.mark.parametrize('raw', [b'1e999', b'-1e999', b'{"n":1E400}', b'[1e309]'])
def test_json_exponent_overflow_is_rejected(raw):
    with pytest.raises(trust.TrustError, match='Non-finite JSON'):
        trust.json_value(raw)


def test_integer_conversion_failure_is_normalized():
    if not hasattr(sys, 'set_int_max_str_digits'):
        pytest.skip('Python has no integer digit conversion limit')
    old = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(640)
        with pytest.raises(trust.TrustError, match='Invalid UTF-8 JSON document'):
            trust.json_value(b'1' * 641)
    finally:
        sys.set_int_max_str_digits(old)


@pytest.mark.parametrize('name', ['COM0.txt', 'NULled.json', 'Резонанс.дані'])
def test_valid_names_preserved(name):
    assert trust.component(name) == name


def test_finite_json_roundtrip():
    data = {'budget': 1.25, 'attempts': 2, 'label': 'Україна', 'tiny': 1e-200}
    assert trust.json_value(trust.json_bytes(data)) == data


def test_duplicate_fields_still_rejected():
    with pytest.raises(trust.TrustError, match='Duplicate JSON field'):
        trust.json_value(b'{"a":0,"a":1}')


def test_failed_replace_keeps_previous_state_and_retry_succeeds(tmp_path, monkeypatch):
    path = tmp_path / 'state.json'
    trust.atomic_write(path, b'{"version":1}')
    def fail(*args):
        raise OSError(errno.ENOSPC, 'synthetic disk full')
    with monkeypatch.context() as patch:
        patch.setattr(trust.os, 'replace', fail)
        with pytest.raises(OSError) as caught:
            trust.atomic_write(path, b'{"version":2}')
        assert caught.value.errno == errno.ENOSPC
    assert trust.json_value(trust.read_bytes(path)) == {'version': 1}
    assert list(tmp_path.iterdir()) == [path]
    trust.atomic_write(path, b'{"version":2}')
    assert trust.json_value(trust.read_bytes(path)) == {'version': 2}


def test_linked_state_rejected_without_touching_original(tmp_path):
    original = tmp_path / 'original.json'
    original.write_bytes(b'{"version":1}')
    link = tmp_path / 'link.json'
    try:
        link.hardlink_to(original)
    except OSError:
        pytest.skip('hardlinks unavailable in test directory')
    with pytest.raises(trust.TrustError):
        trust.atomic_write(link, b'{"version":2}')
    assert original.read_bytes() == b'{"version":1}'

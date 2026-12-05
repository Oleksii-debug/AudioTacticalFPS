"""Only the production cursor spelling may authorize a saved successor."""
from base64 import b64decode, b64encode, urlsafe_b64encode
from hashlib import sha256
import json

import pytest

from carr_library.ingest import batch_scan
from carr_library.ingest.scan_pages import (
    _canonical, _encode, scan_page, successor_id, validate_cursor,
)


def state(after='Ґрунт.txt'):
    binding = sha256(b'synthetic selection').hexdigest()
    stack = [dict(relative='', after=after, identity=[1, 2, 3, 4, 5, 6, 7])]
    value = _encode(binding, 0, stack)
    return value, json.loads(b64decode(value, altchars=b'-_'))


def encoded(raw):
    return urlsafe_b64encode(raw).decode('ascii')


def json_aliases(row):
    canonical = _canonical(row)
    return (
        encoded(b' ' + canonical),
        encoded(json.dumps(row, ensure_ascii=False, indent=2).encode('utf-8')),
        encoded(json.dumps(dict(reversed(list(row.items()))),
                           ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
        encoded(json.dumps(row, ensure_ascii=True, sort_keys=True,
                           separators=(',', ':')).encode('utf-8')),
        encoded(canonical.decode('utf-8').encode('utf-16')),
        encoded(b'\xef\xbb\xbf' + canonical),
    )


@pytest.mark.parametrize('index', range(6))
def test_json_alias_cannot_mint_another_successor(index):
    value, row = state()
    alias = json_aliases(row)[index]
    assert alias != value
    assert json.loads(b64decode(alias, altchars=b'-_')) == row
    assert validate_cursor(value) == row
    assert len(successor_id('a' * 32, value)) == 32
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        validate_cursor(alias)
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('a' * 32, alias)


def test_standard_base64_alphabet_cannot_alias_urlsafe_cursor():
    # One alignment of the three-byte UTF-8 character produces a '+' sextet.
    for prefix in ('', 'a', 'aa'):
        value, row = state(prefix + '\u083e.txt')
        alternate = b64encode(_canonical(row)).decode('ascii')
        if alternate != value:
            break
    else:
        pytest.fail('Fixture did not exercise alternate base64 alphabet.')
    assert b64decode(alternate, altchars=b'-_') == _canonical(row)
    assert validate_cursor(value) == row
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('b' * 32, alternate)


def test_nonzero_base64_padding_bits_cannot_alias_cursor():
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
    for prefix in ('', 'a', 'aa'):
        value, row = state(prefix + 'Ґрунт.txt')
        if value.endswith('='):
            break
    else:
        pytest.fail('Fixture did not produce base64 padding.')
    position = len(value.rstrip('=')) - 1
    digit = alphabet.index(value[position])
    assert digit % 4 == 0
    alias = value[:position] + alphabet[digit + 1] + value[position + 1:]
    assert alias != value
    assert b64decode(alias, altchars=b'-_', validate=True) == _canonical(row)
    assert validate_cursor(value) == row
    with pytest.raises(ValueError, match='Invalid import scan continuation'):
        successor_id('c' * 32, alias)


def test_real_unicode_scan_rejects_alias_before_opening_next_source(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    for name in ('Ґрунт.txt', 'Їжак.txt', 'Єдність.txt'):
        (root / name).write_text(name, encoding='utf-8')
    page = scan_page([root], file_budget=1)
    assert page.next_cursor is not None
    original = validate_cursor(page.next_cursor)
    alias = encoded(b' ' + _canonical(original))
    with monkeypatch.context() as patch:
        patch.setattr(batch_scan, 'planned_snapshot',
                      lambda *args: pytest.fail('Aliased cursor opened another source.'))
        with pytest.raises(ValueError, match='Invalid import scan continuation'):
            scan_page([root], cursor=alias, file_budget=1)
    rows = list(page.rows)
    while page.next_cursor is not None:
        page = scan_page([root], cursor=page.next_cursor, file_budget=1)
        rows.extend(page.rows)
        assert len(rows) <= 3
    assert sorted(row['file'] for row in rows) == sorted(p.name for p in root.iterdir())
    assert len({row['manifest']['sha256'] for row in rows}) == 3

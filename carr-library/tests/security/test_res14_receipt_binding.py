"""Synthetic updater: preserve exact typed release identity at receipt admission.

This exercises the actual Python receipt guard, not TUF or an in-process sandbox.
"""
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest
from carr_library.security import updates
from carr_library.security._files import TrustError


class DerivedInt(int):
    pass


class DerivedString(str):
    pass


@pytest.fixture
def receipt(tmp_path):
    raw = b'x'
    path = tmp_path / 'fixture.zip'
    path.write_bytes(raw)
    release = updates.Release('carr-test', 'stable', '2', 2, 'a' * 40, 1,
                              'release.zip', len(raw), sha256(raw).hexdigest(), 'notes')
    return updates._verified_package(release, path)


@pytest.mark.parametrize('field', ['build', 'data_schema', 'length'])
@pytest.mark.parametrize('convert', [float, Decimal, Fraction, DerivedInt])
def test_equal_numeric_value_is_not_equal_receipt_authority(receipt, field, convert):
    original = getattr(receipt.release, field)
    altered = convert(original)
    assert altered == original and type(altered) is not type(original)
    with pytest.raises(TrustError, match='publisher approval'):
        updates.require_verified_package(replace(receipt, release=replace(receipt.release, **{field: altered})))


@pytest.mark.parametrize('field', ['data_schema', 'length'])
def test_bool_is_not_signed_integer(receipt, field):
    assert getattr(receipt.release, field) == True
    with pytest.raises(TrustError, match='publisher approval'):
        updates.require_verified_package(replace(receipt, release=replace(receipt.release, **{field: True})))


@pytest.mark.parametrize('field', ['product', 'channel', 'version', 'source_commit', 'target', 'sha256', 'notes'])
def test_string_subclasses_are_not_exact_signed_text(receipt, field):
    altered = DerivedString(getattr(receipt.release, field))
    with pytest.raises(TrustError, match='publisher approval'):
        updates.require_verified_package(replace(receipt, release=replace(receipt.release, **{field: altered})))


@pytest.mark.parametrize('field,value', [
    ('product', 'other'), ('channel', 'beta'), ('version', '3'), ('build', 3),
    ('source_commit', 'b' * 40), ('data_schema', 2), ('target', 'other.zip'),
    ('length', 2), ('sha256', '0' * 64), ('notes', 'new notes'),
])
def test_changed_release_value_still_refused(receipt, field, value):
    with pytest.raises(TrustError, match='publisher approval'):
        updates.require_verified_package(replace(receipt, release=replace(receipt.release, **{field: value})))


def test_exact_typed_copy_remains_compatible(receipt):
    result = replace(receipt, release=replace(receipt.release), path=Path(str(receipt.path)))
    assert updates.require_verified_package(result) is result
    assert result.path.read_bytes() == b'x'


def test_path_subclass_cannot_rebind_proof(receipt):
    class DerivedPath(type(receipt.path)):
        pass
    altered = DerivedPath(receipt.path)
    assert altered == receipt.path
    with pytest.raises(TrustError, match='publisher approval'):
        updates.require_verified_package(replace(receipt, path=altered))

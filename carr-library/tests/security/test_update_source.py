"""Explicit owner configuration; all publishers and roots here are synthetic."""
import base64
from dataclasses import FrozenInstanceError
from hashlib import sha256
import json
import socket

import pytest

from carr_library.security._files import TrustError, json_bytes
from carr_library.security.update_source import (
    MAX_PROFILE_BYTES, OwnerUpdateSource, PROFILE_SCHEMA, parse_owner_source,
)


SOURCE = "1" * 40


def owner_document(repository, **changes):
    value = dict(schema=PROFILE_SCHEMA, installed_source_commit=SOURCE,
                 product="carr-test", channel="stable", current_build=1,
                 target=repository.target_path, endpoint="https://updates.example.invalid/repository/",
                 bootstrap_root_base64=base64.b64encode(repository.bootstrap).decode("ascii"),
                 bootstrap_sha256=sha256(repository.bootstrap).hexdigest())
    value.update(changes)
    return json_bytes(value)


def parse(raw, *, expected=None, source=SOURCE):
    return parse_owner_source(raw, expected_sha256=expected or sha256(raw).hexdigest(),
                              source_commit=source)


def test_owner_profile_is_typed_immutable_and_does_not_discover_network(repository, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("profile parsing must not connect")
    monkeypatch.setattr(socket, "create_connection", forbidden)
    raw = owner_document(repository)
    source = parse(raw)
    assert type(source) is OwnerUpdateSource
    assert source.source_commit == SOURCE
    assert source.current_build == 1
    assert source.bootstrap == repository.bootstrap
    assert source.profile_sha256 == sha256(raw).hexdigest()
    assert source.policy().bootstrap_sha256 == sha256(repository.bootstrap).hexdigest()
    with pytest.raises(FrozenInstanceError):
        source.current_build = 5


@pytest.mark.parametrize("changes", [
    {"schema": "unknown"},
    {"installed_source_commit": "2" * 40},
    {"current_build": True},
    {"current_build": 0},
    {"current_build": "from-git"},
    {"product": "wrong/product"},
    {"channel": ""},
    {"target": "../release.zip"},
    {"endpoint": "http://updates.example.invalid/"},
    {"endpoint": "https://user:password@updates.example.invalid/"},
    {"endpoint": "https://updates.example.invalid/repository/?redirect=elsewhere"},
    {"endpoint": "https://updates.example.invalid/repository"},
    {"bootstrap_root_base64": "not base64"},
    {"bootstrap_sha256": "0" * 64},
    {"unexpected_authority": "downloaded-root"},
])
def test_owner_profile_refuses_changed_authority_or_unsafe_fields(repository, changes):
    with pytest.raises(TrustError):
        parse(owner_document(repository, **changes))


def test_profile_digest_must_come_from_the_independent_input(repository):
    raw = owner_document(repository)
    changed = owner_document(repository, current_build=2)
    with pytest.raises(TrustError, match="admitted identity"):
        parse(changed, expected=sha256(raw).hexdigest())
    with pytest.raises(TrustError, match="admitted identity"):
        parse_owner_source(raw, expected_sha256=None, source_commit=SOURCE)


def test_profile_cannot_move_to_another_installed_source(repository):
    with pytest.raises(TrustError, match="application source"):
        parse(owner_document(repository), source="a" * 40)


def test_duplicate_profile_authority_is_refused(repository):
    raw = owner_document(repository)
    # A complete valid document with a duplicate endpoint must not choose one.
    duplicate = raw[:-1] + b',"endpoint":"https://other.example.invalid/"}'
    with pytest.raises(TrustError, match="Duplicate"):
        parse(duplicate)


def test_profile_input_has_a_real_byte_limit(repository):
    raw = owner_document(repository) + b" " * MAX_PROFILE_BYTES
    with pytest.raises(TrustError, match="admitted identity"):
        parse(raw)


def test_bootstrap_is_not_replaced_by_an_endpoint_or_release_document(repository):
    raw = owner_document(repository, bootstrap_root_base64=base64.b64encode(b"[]").decode("ascii"),
                         bootstrap_sha256=sha256(b"[]").hexdigest())
    with pytest.raises(TrustError, match="metadata object"):
        parse(raw)


def test_new_build_and_source_keep_same_tuf_rollback_cache(repository):
    original = parse(owner_document(repository))
    later_raw = owner_document(repository, installed_source_commit="b" * 40, current_build=9)
    later = parse(later_raw, source="b" * 40)
    assert later.profile_sha256 != original.profile_sha256
    assert later.cache_key == original.cache_key


@pytest.mark.parametrize("change", [
    {"channel": "preview"}, {"target": "another.zip"},
    {"endpoint": "https://other.example.invalid/repository/"},
])
def test_explicit_other_trust_domain_has_separate_metadata_history(repository, change):
    original = parse(owner_document(repository))
    altered = parse(owner_document(repository, **change))
    assert altered.cache_key != original.cache_key

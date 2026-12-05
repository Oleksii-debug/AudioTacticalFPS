"""Exact primitive text at the public typed delivery boundary."""
from dataclasses import replace

import pytest

from carr_library.delivery_contract import (
    DecisionReason, DecisionState, EntitlementBoundary, EntitlementRequest,
    IntegrationContext, UpdateOffer, USER_DATA_ACTIONS,
)


class AliasedText(str):
    """The regex sees the underlying text, but equality sees a different value."""
    def __new__(cls, actual, alias):
        value = super().__new__(cls, actual)
        value.alias = alias
        return value

    def __hash__(self):
        return hash(self.alias)

    def __eq__(self, other):
        return self.alias == other


CONTEXT = IntegrationContext('example-product', 'example-build', 'private')
REQUEST = EntitlementRequest(CONTEXT, 'request-1', 'example.operation')
OFFER = UpdateOffer(CONTEXT, 'offer-1', 'build-2', 10, 'a' * 64)


@pytest.mark.parametrize('field', ['product_id', 'build_id', 'channel'])
def test_context_rejects_text_with_custom_identity(field):
    with pytest.raises(ValueError, match='integration identifier'):
        replace(CONTEXT, **{field: AliasedText('other', getattr(CONTEXT, field))})


def test_request_rejects_action_that_aliases_ungated_data_read():
    action = AliasedText('example.operation', 'data.read')
    assert action in USER_DATA_ACTIONS  # demonstrate the hostile equality/hash
    with pytest.raises(ValueError, match='integration identifier'):
        replace(REQUEST, action=action)


def test_request_rejects_text_with_custom_request_identity():
    with pytest.raises(ValueError, match='integration identifier'):
        replace(REQUEST, request_id=AliasedText('request-2', REQUEST.request_id))


@pytest.mark.parametrize('field', ['offer_id', 'target_build_id', 'package_sha256'])
def test_offer_rejects_custom_text_identity(field):
    actual = 'b' * 64 if field == 'package_sha256' else 'other'
    with pytest.raises(ValueError, match='integration identifier|update digest'):
        replace(OFFER, **{field: AliasedText(actual, getattr(OFFER, field))})


@pytest.mark.parametrize('action', sorted(USER_DATA_ACTIONS))
def test_plain_user_data_operations_remain_available_without_provider(action):
    result = EntitlementBoundary().decide(replace(REQUEST, action=action))
    assert result.state is DecisionState.ALLOWED
    assert result.reason is DecisionReason.DATA_ACCESS_PRESERVED


def test_plain_non_data_operation_remains_unavailable_without_provider():
    assert EntitlementBoundary().decide(REQUEST).state is DecisionState.UNAVAILABLE


def test_plain_update_display_digest_remains_available():
    assert OFFER.package_sha256 == 'a' * 64
    assert OFFER.package_bytes == 10

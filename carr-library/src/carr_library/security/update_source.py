"""An explicit owner update profile, sealed with an installed Windows bundle.

This document configures trust; downloaded metadata cannot create or replace it.
No publisher, build counter, bootstrap root or endpoint is inferred. Parsing a
profile does not contact its server or qualify an update.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from hashlib import sha256
import re

from ._files import TrustError, json_bytes, json_value
from .update_http_worker import _endpoint
from .updates import UpdatePolicy, relative_path


PROFILE_PATH = "updates/owner-source.json"
PROFILE_SCHEMA = "resonance.owner-update-source.v1"
MAX_PROFILE_BYTES = 768 * 1024
PROFILE_FIELDS = frozenset((
    "schema", "installed_source_commit", "product", "channel", "current_build",
    "target", "endpoint", "bootstrap_root_base64", "bootstrap_sha256",
))


@dataclass(frozen=True)
class OwnerUpdateSource:
    source_commit: str
    product: str
    channel: str
    current_build: int
    target: str
    endpoint: str
    bootstrap: bytes
    bootstrap_sha256: str
    profile_sha256: str

    @property
    def cache_key(self):
        # Installing another build in a new folder must not reset already
        # observed TUF versions for the same explicit owner trust domain.
        identity = dict(product=self.product, channel=self.channel,
                        endpoint=self.endpoint, target=self.target,
                        bootstrap_sha256=self.bootstrap_sha256)
        return sha256(json_bytes(identity)).hexdigest()

    def policy(self):
        return UpdatePolicy(self.product, self.channel, self.bootstrap,
                            self.bootstrap_sha256, self.current_build)


def parse_owner_source(raw, *, expected_sha256, source_commit):
    """Admit exact owner bytes against a separately supplied identity."""
    if (type(raw) is not bytes or not 0 < len(raw) <= MAX_PROFILE_BYTES
            or type(expected_sha256) is not str
            or not re.fullmatch("[0-9a-f]{64}", expected_sha256)
            or sha256(raw).hexdigest() != expected_sha256):
        raise TrustError("The owner update profile differs from its admitted identity.")
    if type(source_commit) is not str or not re.fullmatch("[0-9a-f]{40}", source_commit):
        raise TrustError("The update profile requires an exact installed source commit.")
    value = json_value(raw, maximum=MAX_PROFILE_BYTES)
    if (type(value) is not dict or set(value) != PROFILE_FIELDS
            or value["schema"] != PROFILE_SCHEMA
            or value["installed_source_commit"] != source_commit):
        raise TrustError("The owner update profile does not belong to this application source.")
    if type(value["bootstrap_root_base64"]) is not str:
        raise TrustError("The owner update profile must contain the exact bootstrap bytes.")
    try:
        bootstrap = base64.b64decode(value["bootstrap_root_base64"], validate=True)
    except (ValueError, UnicodeError) as error:
        raise TrustError("The owner update profile contains invalid bootstrap encoding.") from error
    if (type(value["bootstrap_sha256"]) is not str
            or not re.fullmatch("[0-9a-f]{64}", value["bootstrap_sha256"])):
        raise TrustError("The owner bootstrap digest must be explicit.")
    policy = UpdatePolicy(value["product"], value["channel"], bootstrap,
                          value["bootstrap_sha256"], value["current_build"])
    # TUF itself remains the authority for roles, signatures and root rotation.
    # Reject malformed documents here without inventing another trust verifier.
    if type(json_value(policy.bootstrap, maximum=512000)) is not dict:
        raise TrustError("The owner bootstrap must be a JSON metadata object.")
    relative_path(value["target"])
    _endpoint(value["endpoint"])
    return OwnerUpdateSource(source_commit, policy.product, policy.channel,
                             policy.current_build, value["target"], value["endpoint"],
                             policy.bootstrap, policy.bootstrap_sha256, expected_sha256)

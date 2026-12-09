import base64
import copy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import verify_native_pdfium_receipt as v


def sync(row):
    row["attestation"]["bundle"]["dsseEnvelope"]["payload"] = base64.b64encode(
        json.dumps(row["verificationResult"]["statement"]).encode()).decode()


def fixture():
    statement = {"_type": "https://in-toto.io/Statement/v1", "predicateType": "https://slsa.dev/provenance/v1",
                 "subject": [{"name": v.ASSET_NAME, "digest": {"sha256": v.ARCHIVE_SHA256}}],
                 "predicate": {"runDetails": {"metadata": {"invocationId": v.INVOCATION}, "builder": {"id": v.WORKFLOW}},
                               "buildDefinition": {"resolvedDependencies": [{"uri": "git+" + v.REPO + "@refs/heads/master", "digest": {"gitCommit": v.BUILDER_SHA}}]}}}
    certificate = {"issuer": "https://token.actions.githubusercontent.com", "sourceRepositoryURI": v.REPO,
                   "sourceRepositoryDigest": v.BUILDER_SHA, "buildSignerURI": v.WORKFLOW,
                   "buildSignerDigest": v.BUILDER_SHA, "runnerEnvironment": "github-hosted", "runInvocationURI": v.INVOCATION}
    row = {"attestation": {"bundle": {"dsseEnvelope": {"payloadType": "application/vnd.in-toto+json"}}},
           "verificationResult": {"statement": statement, "signature": {"certificate": certificate}}}
    sync(row)
    return row


class ReceiptTests(unittest.TestCase):
    def test_selected(self):
        self.assertEqual(v.verify_receipt([fixture()]), {v.ASSET_NAME: v.ARCHIVE_SHA256})

    def test_ambiguous(self):
        for rows in ([], [fixture(), fixture()]):
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                v.verify_receipt(rows)

    def test_certificate_identity(self):
        for key in fixture()["verificationResult"]["signature"]["certificate"]:
            row = fixture()
            row["verificationResult"]["signature"]["certificate"][key] = "wrong"
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.verify_receipt([row])

    def test_payload_mismatch(self):
        row = fixture()
        row["verificationResult"]["statement"]["subject"][0]["name"] = "wrong"
        with self.assertRaises(ValueError):
            v.verify_receipt([row])

    def test_payload_type(self):
        row = fixture()
        row["attestation"]["bundle"]["dsseEnvelope"]["payloadType"] = "wrong"
        with self.assertRaises(ValueError):
            v.verify_receipt([row])

    def test_duplicate_payload_key(self):
        row = fixture()
        row["attestation"]["bundle"]["dsseEnvelope"]["payload"] = base64.b64encode(b'{"a":1,"a":2}').decode()
        with self.assertRaises(ValueError):
            v.verify_receipt([row])

    def test_invocation(self):
        row = fixture()
        row["verificationResult"]["statement"]["predicate"]["runDetails"]["metadata"]["invocationId"] += "0"
        sync(row)
        with self.assertRaises(ValueError):
            v.verify_receipt([row])

    def test_builder_dependency(self):
        row = fixture()
        row["verificationResult"]["statement"]["predicate"]["buildDefinition"]["resolvedDependencies"] = []
        sync(row)
        with self.assertRaises(ValueError):
            v.verify_receipt([row])

    def test_subject_mutations(self):
        selected = fixture()["verificationResult"]["statement"]["subject"][0]
        for subjects in ([], [selected, selected], [{"name": "wrong", "digest": selected["digest"]}],
                         [{"name": v.ASSET_NAME, "digest": {"sha256": "0" * 64}}],
                         [{"name": v.ASSET_NAME, "digest": {"sha256": "not-hash"}}]):
            row = fixture()
            row["verificationResult"]["statement"]["subject"] = subjects
            sync(row)
            with self.subTest(subjects=subjects), self.assertRaises(ValueError):
                v.verify_receipt([row])

    def test_negative_control(self):
        original = b"synthetic"
        changed = original + b"\0"
        digest = sha256(original).hexdigest()
        changed_digest = sha256(changed).hexdigest()
        with patch.multiple(v, ASSET_BYTES=len(original), ARCHIVE_SHA256=digest):
            self.assertEqual(v.verify_negative({v.ASSET_NAME: digest}, original, changed), changed_digest)
            for inventory, source, mutation in (({}, original, original), ({}, b"wrong", changed),
                                                ({"other": changed_digest}, original, changed)):
                with self.subTest(inventory=inventory, source=source, mutation=mutation), self.assertRaises(ValueError):
                    v.verify_negative(inventory, source, mutation)


if __name__ == "__main__":
    unittest.main()

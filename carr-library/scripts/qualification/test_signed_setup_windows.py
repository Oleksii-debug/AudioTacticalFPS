"""Actual Windows trust primitive on a pinned upstream binary, never executed.

This does not sign, build, install or accept the Resonance application. Inert
source tests separately cover original compiler receipts and policy decisions.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('signed_setup_native_probe', ROOT / 'packaging/windows_installer/verify_signed_setup.py')
service = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(service)


@pytest.fixture(scope='module')
def observed():
    assert os.name == 'nt', 'This actual native probe requires Windows; it must not be skipped.'
    path = Path(os.environ['RESONANCE_SIGNATURE_PROBE'])
    lock = json.loads((service.HERE / 'toolchain.lock.json').read_bytes())
    raw = path.read_bytes()
    assert len(raw) == lock['bytes'] and hashlib.sha256(raw).hexdigest() == lock['sha256']
    report = service._signature(path)
    assert report['status'] == 'Valid' and report['signature_type'] == 'Authenticode'
    assert 'Pyrsys B.V.' in report['subject']
    service.files.digest(report['certificate_sha256'])
    # The independent exact upstream file pin above supplies this probe's
    # identity. A production caller must separately select its own publisher.
    assert service._signer(report, report['certificate_sha256'], report['subject']) == report
    result = dict(schema=1, scope='PINNED_UPSTREAM_NATIVE_SIGNATURE_PRIMITIVE_ONLY',
                  upstream_sha256=lock['sha256'], upstream_bytes=lock['bytes'], signature=report,
                  production_signing='NOT_RUN', product_build='NOT_RUN', installation='NOT_RUN',
                  trust_store_changes='NONE', executable_payload_executed=False)
    Path(os.environ['RESONANCE_SIGNATURE_REPORT']).write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return path, raw, report


def test_actual_windows_trust_of_pinned_upstream_is_observed(observed):
    assert observed[2]['status'] == 'Valid'


@pytest.mark.parametrize('which', ['certificate', 'subject'])
def test_actual_observed_signer_does_not_authorize_another_selection(observed, which):
    report = observed[2]
    certificate, subject = report['certificate_sha256'], report['subject']
    if which == 'certificate':
        certificate = ('0' if certificate[0] != '0' else '1') + certificate[1:]
    else:
        subject = 'CN=Unrelated selected publisher'
    with pytest.raises(ValueError, match='exact selected embedded signer'):
        service._signer(report, certificate, subject)


def test_actual_upstream_pe_overlay_binding_and_unsigned_refusal(observed, tmp_path):
    _, raw, report = observed
    checksum, directory, offset, _ = service._pe(io.BytesIO(raw), len(raw))
    original = bytearray(raw[:offset])
    struct.pack_into('<I', original, checksum, 0)
    struct.pack_into('<II', original, directory, 0, 0)
    proof = service.bind_signed_content(io.BytesIO(original), io.BytesIO(raw), len(original), len(raw))
    assert proof['certificate_offset'] == offset
    # This controlled unsigned upstream copy is never executed or delivered.
    unsigned = tmp_path / 'unsigned controlled upstream.exe'
    unsigned.write_bytes(original)
    rejection = service._signature(unsigned)
    assert rejection['status'] == 'NotSigned'
    with pytest.raises(ValueError, match='exact selected embedded signer'):
        service._signer(rejection, report['certificate_sha256'], report['subject'])
    original[-1] ^= 1
    with pytest.raises(ValueError, match='content differs'):
        service.bind_signed_content(io.BytesIO(original), io.BytesIO(raw), len(original), len(raw))


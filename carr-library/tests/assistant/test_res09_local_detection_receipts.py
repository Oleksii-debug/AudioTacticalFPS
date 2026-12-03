"""Pure saved local receipt invariants; no HTTP or model inference."""
from dataclasses import asdict
import json

import pytest

from carr_library.assistant.models import canonical
from carr_library.assistant.translation import translation_approval
from carr_library.assistant.translation_state import (
    LOCAL_SCHEMA, job_parts, text_hash, validate_translation_job)
from carr_library.assistant.translation_structure import capture_text
from carr_library.providers import ProviderProfile, translation_request


@pytest.mark.parametrize('source,target,detected,valid', [
    ('auto', 'uk', None, False),
    ('en', 'uk', 'en', False),
    ('uk', 'en', 'uk', False),
    ('auto', 'uk', 'uk', False),
    ('auto', 'en', 'en', False),
    ('auto', 'uk', 'UK', False),
    ('auto', 'en', 'EN', False),
    ('auto', 'EN', 'en', False),
    ('auto', 'zh-Hant', 'ZH-hant', False),
    ('auto', 'zh-Hant', 'zh-Hans', True),
    ('auto', 'en', 'UK', True),
    ('auto', 'uk', 'auto', False),
    ('auto', 'uk', 'AUTO', False),
    ('auto', 'uk', 'Auto', False),
    ('auto', 'uk', '../en', False),
    ('auto', 'uk', True, False),
    ('auto', 'uk', 'en', True),
    ('auto', 'en', 'uk', True),
    ('auto', 'uk', 'zh-Hant', True),
    ('en', 'uk', None, True),
    ('uk', 'en', None, True),
])
def test_saved_local_detection_receipt(tmp_path, source, target, detected, valid):
    profile = ProviderProfile('local-test', 'Synthetic local', 'libretranslate-local',
        'http://127.0.0.1:55123', 'synthetic-model', ('translation',), local=True)
    original = 'Exact synthetic source 42 — Олена.'
    structure = capture_text(original)
    approval = translation_approval(profile, original, source, target, 0, structure=structure)
    stamp = '2026-11-30T00:00:00+00:00'
    translated = 'Synthetic derivative'
    request = translation_request(profile, original, source, target)
    job = {'schema': LOCAL_SCHEMA, 'id': approval.job_id, 'library_root': str(tmp_path),
        'ledger_identity': [1, 2], 'created': stamp, 'updated': stamp, 'status': 'complete',
        'profile': json.loads(canonical(asdict(profile))), 'title': 'Synthetic translation',
        'source_text': original, 'source_sha256': text_hash(original),
        'source_language': source, 'target_language': target,
        'language_catalog_sha256': 'a' * 64,
        'approval': json.loads(canonical(asdict(approval))), 'allocations': [0],
        'structure': structure, 'glossary': '', 'pending': None,
        'receipts': [{'index': 0, 'source_sha256': text_hash(original),
            'text': translated, 'translation_sha256': text_hash(translated),
            'detected_source': detected, 'operation_id': approval.job_id + '_0',
            'request_hash': request.fingerprint(profile), 'response_sha256': 'b' * 64}]}
    assert job_parts(job) == ((original,), (True,))
    before = canonical(job)
    if valid:
        assert validate_translation_job(job) == job
    else:
        with pytest.raises(ValueError, match='detected source language|detection mode'):
            validate_translation_job(job)
    assert canonical(job) == before

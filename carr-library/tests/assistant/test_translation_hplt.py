"""Explicit HPLT family contracts; no model or network quality claim."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from carr_library.assistant import translation_hplt as hplt
from carr_library.assistant.translation import language_approval, translation_approval
from carr_library.providers import (
    BudgetLedger, GoogleTranslationRequest, HpltTranslationRequest, LocalTranslationRequest,
    ProfileStore, ProviderError, ProviderGateway, ProviderProfile, QwenTranslationRequest,
    decode_translation_response, translation_request,
)


def profile(**changes):
    return ProviderProfile(**(dict(id='hplt', name='HPLT chosen explicitly',
        provider=hplt.ADAPTER, endpoint='http://127.0.0.1:18090', model=hplt.MODEL,
        capabilities=('translation',), local=True) | changes))


def test_profile_is_an_explicit_credential_free_family_and_keeps_old_hashes():
    chosen = profile()
    assert chosen.local and chosen.capabilities == ('translation',)
    for changed in (
        {'model': 'qwen2.5-7b-instruct-q4_k_m'}, {'endpoint': 'https://example.org'},
        {'endpoint': 'http://localhost:18090'}, {'endpoint': 'http://127.0.0.1:18090/v1'},
        {'local': False}, {'credential_ref': 'url-api-' + 'a' * 32},
        {'capabilities': ('llm',)},
    ):
        with pytest.raises(ValueError):
            profile(**changed)
    existing = ProviderProfile('existing', 'Existing local', 'libretranslate-local',
        'http://127.0.0.1:5000', 'Existing model', ('translation',), local=True)
    assert existing.fingerprint == '1b7a2f50cf6e0a8dda1b4ac5dfa5832be3f6e97a659673ef83d0eaae242f82e4'
    old_request = translation_request(existing, 'Original QX-17.', 'en', 'uk')
    assert type(old_request) is LocalTranslationRequest
    assert old_request.fingerprint(existing) == '4415fd9c68d56573b267a3311ccce7fc6f9ca1dadbe8d121665e866b709b0894'


def test_explicit_text_and_direction_wire_preserves_every_literal():
    original = '  Exact QX-17, A_B-09 &amp; {literal} — Ґанок.\r\n'
    chosen = profile()
    for source, target in (('en', 'uk'), ('uk', 'en')):
        request = translation_request(chosen, original, source, target)
        assert type(request) is HpltTranslationRequest
        assert hplt.wire(original, source, target) == {
            'q': original, 'source': source, 'target': target, 'format': 'text'}
        assert decode_translation_response(request,
            json.dumps({'translatedText': original}, ensure_ascii=False).encode('utf-8'),
            profile=chosen) == {'text': original, 'detected_source': None}
    for source, target in (('auto', 'uk'), ('en', 'en'), ('ru', 'en'), ('en', 'UK')):
        with pytest.raises(ValueError):
            translation_request(chosen, original, source, target)
    with pytest.raises(ValueError):
        translation_request(chosen, original, 'en', 'uk', glossary='not-supported')
    with pytest.raises(ValueError):
        translation_approval(chosen, original, 'en', 'uk', 1)
    with pytest.raises(ValueError):
        hplt.wire('a' * 5001, 'en', 'uk')


def test_catalog_requires_both_exact_directions_and_never_claims_model_bytes():
    chosen = profile()
    request = translation_request(chosen, operation='languages')
    rows = [dict(code='en', name='English', targets=['uk']),
            dict(code='uk', name='Українська', targets=['en'])]
    actual = decode_translation_response(request, json.dumps(rows).encode(), profile=chosen)
    assert actual == {'languages': [
        dict(language='en', name='English', targets=['uk']),
        dict(language='uk', name='Українська', targets=['en'])]}
    for bad in (
        rows[:1], rows + [dict(code='de', name='Deutsch', targets=['en'])],
        [dict(code='en', name='English', targets=[]), rows[1]],
        [dict(code='en', name='English', targets=['en', 'uk']), rows[1]],
        [dict(code='EN', name='English', targets=['uk']), rows[1]],
    ):
        with pytest.raises(ValueError):
            decode_translation_response(request, json.dumps(bad).encode(), profile=chosen)
    with pytest.raises(ValueError):
        HpltTranslationRequest('selected text', operation='languages')


def test_protocol_and_exact_typed_request_are_required_before_any_reservation(tmp_path, monkeypatch):
    chosen = profile()
    request = translation_request(chosen, 'Original', 'en', 'uk')
    original_hash = request.fingerprint(chosen)
    monkeypatch.setattr(hplt, 'PROTOCOL', hplt.PROTOCOL + '-changed')
    assert request.fingerprint(chosen) != original_hash
    class NoTransport:
        def post(self, *args, **kwargs):
            pytest.fail('A foreign request must not reach the transport.')
        def get(self, *args, **kwargs):
            pytest.fail('A foreign request must not reach the transport.')
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    gateway = ProviderGateway(ledger, transport=NoTransport())
    permit = language_approval(chosen)
    for foreign in (GoogleTranslationRequest(operation='languages'),
                    LocalTranslationRequest(operation='languages'),
                    QwenTranslationRequest(operation='languages')):
        with pytest.raises(ValueError):
            gateway.perform(chosen, foreign, approval=permit,
                            operation_id=permit.job_id, estimated_micros=0)
        assert ledger.report(permit.job_id) == []


def test_bad_response_detection_and_secret_are_refused_without_rewriting():
    chosen = profile()
    request = translation_request(chosen, 'Original', 'en', 'uk')
    bad = [
        b'{"translatedText":"one","translatedText":"two"}',
        b'{"translatedText":"text","detectedLanguage":null}',
        b'{"translatedText":"text","tool_calls":[]}',
        b'{"translatedText":""}', b'{"translatedText":NaN}',
        json.dumps({'translatedText': 'Ґанок'}, ensure_ascii=False).encode('utf-16'),
    ]
    for raw in bad:
        with pytest.raises(ValueError):
            decode_translation_response(request, raw, profile=chosen)
    with pytest.raises(ValueError):
        decode_translation_response(request, b'{"translatedText":"text"}',
                                    profile=chosen, secret='unused-secret')
    with pytest.raises(ValueError):
        decode_translation_response(request, b'{"translatedText":"text"}',
            profile=replace(chosen, provider='libretranslate-local'))
    # This protocol does not post-edit a model's content or manufacture a quality verdict.
    assert decode_translation_response(request, b'{"translatedText":"Actual derivative"}',
        profile=chosen) == {'text': 'Actual derivative', 'detected_source': None}


def test_new_profile_persistence_preserves_existing_selections_and_no_credentials(tmp_path):
    store = ProfileStore(tmp_path / 'api-connections.json')
    old = ProviderProfile('existing', 'Existing local', 'libretranslate-local',
        'http://127.0.0.1:5000', 'Existing model', ('translation',), local=True)
    store.save(old)
    before = deepcopy(json.loads(store.path.read_text(encoding='utf-8'))['profiles'][0])
    with pytest.raises(ValueError):
        store.save(profile(), secret='not-a-local-credential')
    assert store.profiles() == (old,)
    saved = store.save(profile())
    assert saved == profile()
    assert old in store.profiles() and saved in store.profiles()
    after = json.loads(store.path.read_text(encoding='utf-8'))['profiles']
    assert next(row for row in after if row['id'] == old.id) == before

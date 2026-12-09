"""Persist explicit modes in real translation jobs without new authority."""
from dataclasses import replace
from unittest.mock import Mock

import pytest

from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_state import validate_translation_job
from carr_library.providers import ProviderError
from carr_library.ui.translation_dialog import TranslationController
from tests.assistant.test_translation import ready, text_calls


@pytest.mark.parametrize('mode', ['APPROVED_REMOTE', 'HYBRID'])
def test_reviewed_mode_survives_real_checkpoint_reopen_and_completed_readback(ready, mode):
    service, selected, vault, transport = ready
    controller = TranslationController(service.root, service=service)
    chosen = (selected, 'Public synthetic source', 'en', 'uk', '0.000002')
    preview = controller.preview(*chosen, mode=mode)
    assert preview['mode'] == mode and not text_calls(transport)
    identity = controller.submit(*chosen, approved=True, mode=mode)
    saved = service.jobs.load(identity)
    assert saved['approval']['mode'] == mode
    assert validate_translation_job(saved)['id'] == identity
    assert service.resume(identity)['status'] == 'complete'
    accepted = service.jobs.load(identity)
    assert accepted['approval']['mode'] == mode
    calls = len(transport.calls)
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.jobs.load(identity) == accepted
    assert reopened.resume(identity)['status'] == 'complete'
    assert len(transport.calls) == calls
    assert len(text_calls(transport)) == 1


def test_mode_change_after_preview_invalidates_approval_before_any_text_or_job(ready):
    service, selected, _, transport = ready
    controller = TranslationController(service.root, service=service)
    chosen = (selected, 'Public source', 'en', 'uk', '0')
    controller.preview(*chosen, mode='APPROVED_REMOTE')
    with pytest.raises(PermissionError, match='Preview and explicitly approve'):
        controller.submit(*chosen, approved=True, mode='HYBRID')
    assert not text_calls(transport) and not service.list()


@pytest.mark.parametrize('operation', ['preview', 'submit', 'discovery'])
def test_local_only_never_admits_external_translation_or_discovery(ready, operation):
    service, selected, _, transport = ready
    controller = TranslationController(service.root, service=service)
    chosen = (selected, 'Public source', 'en', 'uk', '0')
    calls = len(transport.calls)
    with pytest.raises(ProviderError, match='LOCAL ONLY'):
        if operation == 'preview':
            controller.preview(*chosen, mode='LOCAL_ONLY')
        elif operation == 'submit':
            translation_approval(selected, chosen[1], 'en', 'uk', 0, mode='LOCAL_ONLY')
        else:
            language_approval(selected, mode='LOCAL_ONLY')
    assert len(transport.calls) == calls and not service.list()


def test_hybrid_discovery_still_binds_only_selected_account_and_zero_text(ready):
    service, selected, _, transport = ready
    approval = language_approval(selected, mode='HYBRID')
    service.refresh_languages(selected, approval=approval)
    assert transport.calls[-1][0:2] == ('languages', selected.id)
    assert not text_calls(transport)
    with pytest.raises(PermissionError):
        service.refresh_languages(selected, approval=replace(approval, profile_fingerprint='a' * 64))


def test_hybrid_never_retries_uncertain_translation_after_restart(ready):
    service, selected, _, transport = ready
    permit = translation_approval(selected, 'Public source', 'en', 'uk', 2, mode='HYBRID')
    identity = service.submit(selected, 'Public source', 'en', 'uk', approval=permit)
    transport.error = TimeoutError('controlled loss after dispatch')
    with pytest.raises(ProviderError, match='uncertain'):
        service.resume(identity)
    calls = len(transport.calls)
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    with pytest.raises((ProviderError, ValueError, PermissionError)):
        reopened.resume(identity)
    assert len(transport.calls) == calls

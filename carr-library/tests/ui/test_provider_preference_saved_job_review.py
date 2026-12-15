"""Independent original-library saved-job policy regression; no network."""
from dataclasses import replace
import pytest

from carr_library.assistant.translation import language_approval
from carr_library.provider_preferences import (
    ProfileChoice, ProviderPreferences, ProviderPreferenceStore)
from carr_library.ui.translation_dialog import TranslationController
from carr_library.ui.translation_labels import UK
from carr_library.ui.studio_dialog_language import accessible_caption
from tests.assistant.test_translation import ready, text_calls
from tests.ui import test_translation_locale as locale_fixture


def test_saved_job_for_another_allowed_account_can_resume_in_original_library(tmp_path, monkeypatch):
    service, first, _, transport = ready.__wrapped__(tmp_path, monkeypatch)
    second = service.profiles.save(replace(first, id='historical-second',
        name='Second historical account', credential_ref=None), secret='synthetic-second-key')
    service.refresh_languages(second, approval=language_approval(second))
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences('HYBRID',
        (ProfileChoice.of(first), ProfileChoice.of(second)),
        (('translation', ProfileChoice.of(first)),)))
    original_preferences = preferences.path.read_bytes()
    _, policy = preferences.task('translation', override=second)
    controller = TranslationController(service.root, service=service,
        task_policy=policy, preference_store=preferences)
    controller.preview(second, 'Previously approved source', 'en', 'uk', '0',
                       title='Previously approved second account')
    identity = controller.submit(second, 'Previously approved source', 'en', 'uk', '0',
                                 approved=True, title='Previously approved second account')
    assert service.jobs.load(identity)['status'] == 'queued'
    original_approval = service.jobs.load(identity)['approval']
    assert not text_calls(transport)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def inspect(view):
        selected = view.find('Translation connection; Google Basic, Advanced or local')
        assert selected.GetSelection() == 0
        view.click('Saved jobs')
        assert selected.GetSelection() == 1
        assert not text_calls(transport)
        view.click('Translate / resume')
        view.drain()
        ui_status = service.jobs.load(identity)['status']
        notice = view.find('Preview, language inventory and charge status').GetValue()
        if ui_status != 'complete':
            # The exact real saved job is valid: direct production service
            # resume establishes that the UI failure is the new policy binding.
            assert service.resume(identity)['status'] == 'complete'
        assert preferences.path.read_bytes() == original_preferences
        assert len(text_calls(transport)) == 1 and text_calls(transport)[0][1] == second.id
        assert ui_status == 'complete', notice
        assert service.jobs.load(identity)['approval'] == original_approval

    open_view('en', inspect, choices=[0])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_saved_job_without_current_account_refuses_before_resume_or_consent(
        tmp_path, monkeypatch, language):
    service, selected, _, transport = ready.__wrapped__(tmp_path, monkeypatch)
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    _, policy = preferences.task('translation', override=selected, mode='APPROVED_REMOTE')
    controller = TranslationController(service.root, service=service,
        task_policy=policy, preference_store=preferences)
    source = 'Previously approved source without a current account'
    controller.preview(selected, source, 'en', 'uk', '0')
    identity = controller.submit(selected, source, 'en', 'uk', '0', approved=True)
    original_job = service.jobs.path(identity).read_bytes()
    reviews = {path.name: path.read_bytes()
               for path in (service.root / 'api-task-reviews').glob('*.json')}
    service.profiles.remove(selected.id)
    assert not service.profiles.profiles() and not text_calls(transport)
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def caption(value):
        return accessible_caption(UK.get(value, value) if language == 'uk' else value)

    def inspect(view):
        account = view.find(caption('Translation &connection; Google Basic, Advanced or local'))
        assert account.GetSelection() == view.wx.NOT_FOUND
        view.click(caption('Saved &jobs'))
        assert account.GetSelection() == view.wx.NOT_FOUND
        view.click(caption('T&ranslate / resume'))
        view.drain()
        expected = 'Choose an explicit Google or local translation profile in AI/API connections.'
        assert view.find(caption('Preview, language inventory and charge status')).GetValue() == (
            UK[expected] if language == 'uk' else expected)
        assert not view.questions and not view.frame.jobs and not text_calls(transport)
        assert not service.profiles.profiles() and not service.gateway.ledger.report(identity)
        assert service.jobs.path(identity).read_bytes() == original_job
        assert {path.name: path.read_bytes()
                for path in (service.root / 'api-task-reviews').glob('*.json')} == reviews

    open_view(language, inspect, choices=[0])


@pytest.mark.parametrize('change', ['disallowed_before_selection', 'local_only_before_selection',
                                  'disallowed_after_selection'])
def test_saved_job_selection_retains_current_mode_allowed_accounts_and_token(
        tmp_path, monkeypatch, change):
    service, first, _, transport = ready.__wrapped__(tmp_path, monkeypatch)
    second = service.profiles.save(replace(first, id='historical-second',
        name='Second historical account', credential_ref=None), secret='synthetic-second-key')
    service.refresh_languages(second, approval=language_approval(second))
    preferences = ProviderPreferenceStore(service.root, service.profiles)
    preferences.save(ProviderPreferences('HYBRID',
        (ProfileChoice.of(first), ProfileChoice.of(second)),
        (('translation', ProfileChoice.of(first)),)))
    _, policy = preferences.task('translation', override=second)
    controller = TranslationController(service.root, service=service,
        task_policy=policy, preference_store=preferences)
    controller.preview(second, 'Previously approved source', 'en', 'uk', '0')
    identity = controller.submit(second, 'Previously approved source', 'en', 'uk', '0', approved=True)
    original_approval = service.jobs.load(identity)['approval']
    reviews = {path.name: path.read_bytes() for path in (service.root / 'api-task-reviews').glob('*.json')}

    def restrict():
        snapshot = preferences.load()
        preferences.save(ProviderPreferences(
            'LOCAL_ONLY' if change == 'local_only_before_selection' else 'HYBRID',
            (ProfileChoice.of(first),), (('translation', ProfileChoice.of(first)),)),
            expected_token=snapshot.token)

    if change != 'disallowed_after_selection':
        restrict()
    monkeypatch.setattr(locale_fixture, 'PresentationService', lambda root: service)
    open_view = locale_fixture.open_workspace.__wrapped__(service.root, monkeypatch)

    def inspect(view):
        view.click('Saved jobs')
        assert view.find('Translation connection; Google Basic, Advanced or local').GetSelection() == 1
        if change == 'disallowed_after_selection':
            restrict()
        original_preferences = preferences.path.read_bytes()
        view.click('Translate / resume')
        view.drain()
        assert not text_calls(transport) and not view.frame.jobs
        assert service.jobs.load(identity)['status'] == 'queued'
        assert service.jobs.load(identity)['approval'] == original_approval
        assert preferences.path.read_bytes() == original_preferences
        assert {path.name: path.read_bytes() for path in (service.root / 'api-task-reviews').glob('*.json')} == reviews
        # A refused history selection must also remain refused through New.
        view.click('New translation')
        view.find('Maximum approved reservation in USD; no default price').ChangeValue('0')
        view.click('Preview')
        view.click('Translate / resume')
        view.drain()
        assert not text_calls(transport) and len(service.list()) == 1

    open_view('en', inspect, choices=[0])

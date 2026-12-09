"""Project policy supplements the established typed translation authority."""
from dataclasses import replace
import json
import pytest
from carr_library.provider_preferences import ProfileChoice, ProviderPreferences, ProviderPreferenceStore
from carr_library.providers import ProviderError
from carr_library.ui.translation_dialog import TranslationController
from tests.assistant.test_translation import ready, text_calls


@pytest.mark.parametrize('mode',['APPROVED_REMOTE','HYBRID'])
def test_policy_is_retained_without_changing_typed_call_approval_schema(ready,mode):
    service,selected,_,transport=ready
    store=ProviderPreferenceStore(service.root,service.profiles)
    store.save(ProviderPreferences(mode,(ProfileChoice.of(selected),),
        (('translation',ProfileChoice.of(selected)),)),project='project-a')
    profile,policy=store.task('translation',project='project-a')
    controller=TranslationController(service.root,service=service,task_policy=policy,preference_store=store)
    result=controller.preview(profile,'Exact source','en','uk','0')
    assert result['task_policy_mode']==mode and result['project']=='project-a' and not text_calls(transport)
    with pytest.raises(PermissionError,match='explicitly approve'):
        controller.submit(profile,'Exact source','en','uk','0')
    identity=controller.submit(profile,'Exact source','en','uk','0',approved=True)
    job=service.jobs.load(identity)
    assert job['schema']=='carr-translation-job/1' and job['approval']['mode']=='APPROVED_REMOTE'
    assert not text_calls(transport)
    raw=(service.root/'api-task-reviews'/(identity+'.json')).read_text()
    record=json.loads(raw)
    assert record['mode']==mode and record['call_approval_mode']=='APPROVED_REMOTE'
    assert record['request_hashes']==job['approval']['request_hashes']
    assert 'Exact source' not in raw and selected.credential_ref not in raw
    assert service.resume(identity,cancelled=lambda: controller.check_policy() or False)['status']=='complete'
    assert service.resume(identity)['status']=='complete' and len(text_calls(transport))==1


@pytest.mark.parametrize('change',['preferences','profile'])
def test_changed_policy_after_preview_cannot_create_or_send_a_job(ready,change):
    service,selected,_,transport=ready
    store=ProviderPreferenceStore(service.root,service.profiles)
    _,policy=store.task('translation',override=selected,mode='HYBRID')
    controller=TranslationController(service.root,service=service,task_policy=policy,preference_store=store)
    controller.preview(selected,'Exact source','en','uk','0')
    if change=='preferences':
        store.save(ProviderPreferences())
    else:
        service.profiles.save(replace(selected,name='Changed'),secret='synthetic-replacement')
    with pytest.raises(ProviderError):
        controller.submit(selected,'Exact source','en','uk','0',approved=True)
    assert not service.list() and not text_calls(transport) and not (service.root/'api-task-reviews').exists()


def test_new_account_needs_new_exact_policy(ready):
    service,selected,_,transport=ready
    other=service.profiles.save(replace(selected,id='other',credential_ref=None),secret='synthetic-other')
    store=ProviderPreferenceStore(service.root,service.profiles)
    _,policy=store.task('translation',override=selected,mode='APPROVED_REMOTE')
    controller=TranslationController(service.root,service=service,task_policy=policy,preference_store=store)
    with pytest.raises(ProviderError,match='outside'):
        controller.preview(other,'Exact source','en','uk','0')
    assert not text_calls(transport)
    _,controller.task_policy=store.task('translation',override=other,mode='HYBRID')
    controller.check_policy(other)
    assert controller.reviewed is None

"""Real settings handlers; widget presentation is controlled, not native proof."""
from dataclasses import replace
import json
import pytest
from carr_library.provider_preferences import ProfileChoice, ProviderPreferences, ProviderPreferenceStore
from carr_library.providers import ProviderProfile
from tests.ui.test_api_connections_locale import settings

FIRST=ProviderProfile('first','First local account','openai-compatible',
    'http://127.0.0.1:8123/v1','first-model',('llm',),local=True)
SECOND=replace(FIRST,id='second',name='Другий account',model='second-model')


def caption(language,en,uk):
    return en if language=='en' else uk


@pytest.mark.parametrize('language',['en','uk'])
def test_mode_preferences_save_without_approval_or_transmission(settings,language):
    def inspect(view):
        view.click(caption(language,'Connection preferences','Налаштування підключень'))
        assert view.controller.preferences.load().preferences.mode=='HYBRID'
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        assert view.dialog.status.focused and view.dialog.selected()==FIRST
    settings(language,inspect,profile=FIRST,choices=[0,0,2])


@pytest.mark.parametrize('language',['en','uk'])
@pytest.mark.parametrize('approved',[False,True])
def test_default_task_preserves_exact_nonfirst_account_and_explicit_consent(settings,language,approved):
    def inspect(view):
        view.click(caption(language,'Connection preferences','Налаштування підключень'))
        assert dict(view.controller.preferences.load().preferences.defaults)['llm']==ProfileChoice.of(SECOND)
        assert not view.transport.calls and not view.questions
        view.click(caption(language,'Run a default task','Завдання з типовим підключенням'))
        assert view.dialog.selected()==SECOND and len(view.questions)==1
        assert view.questions[0][2]&view.wx.NO_DEFAULT and SECOND.name in view.questions[0][0]
        assert SECOND.model in view.questions[0][0] and 'LOCAL_ONLY' in view.questions[0][0]
        assert len(view.transport.calls)==int(approved)
        if approved:
            assert view.transport.calls[0][0]==SECOND and view.output.read_text()=='Synthetic derivative'
            path,=(view.controller.root/'api-task-reviews').glob('*.json')
            record=json.loads(path.read_text())
            assert record['mode']=='LOCAL_ONLY' and record['explicit_override'] is False
        else:
            assert not (view.controller.root/'api-task-reviews').exists()
    settings(language,inspect,profiles=(FIRST,SECOND),choices=[0,2,0,1,0],
             answers=['Exact default task.','0'],approved=approved)


@pytest.mark.parametrize('language',['en','uk'])
def test_allowed_picker_keeps_only_exact_saved_account(settings,monkeypatch,language):
    def inspect(view):
        class MultiChoice(view.wx.SingleChoiceDialog):
            def SetSelections(self,values): assert values==[]
            def GetSelections(self): return [1]
            def ShowModal(self): return view.wx.ID_OK
        monkeypatch.setattr(view.wx,'MultiChoiceDialog',MultiChoice,raising=False)
        view.click(caption(language,'Connection preferences','Налаштування підключень'))
        saved=view.controller.preferences.load().preferences
        assert saved.allowed==(ProfileChoice.of(SECOND),) and saved.mode=='LOCAL_ONLY'
        assert not view.questions and not view.transport.calls and view.dialog.status.focused
    settings(language,inspect,profiles=(FIRST,SECOND),choices=[0,1])


@pytest.mark.parametrize('language',['en','uk'])
def test_cancelled_preferences_preserve_bytes_and_selected_account(settings,language):
    def inspect(view):
        view.controller.preferences.save(ProviderPreferences(defaults=(('llm',ProfileChoice.of(SECOND)),)))
        before=view.controller.preferences.path.read_bytes()
        view.dialog.profiles.SetSelection(1)
        view.click(caption(language,'Connection preferences','Налаштування підключень'))
        assert view.controller.preferences.path.read_bytes()==before and view.dialog.selected()==SECOND
        assert not view.questions and not view.transport.calls
    settings(language,inspect,profiles=(FIRST,SECOND),choices=[0,0,None])


@pytest.mark.parametrize('language',['en','uk'])
def test_changed_default_reports_reselection_without_fallback(settings,language):
    def inspect(view):
        view.controller.preferences.save(ProviderPreferences(defaults=(('llm',ProfileChoice.of(SECOND)),)))
        view.controller.store.save(replace(SECOND,model='changed'))
        view.click(caption(language,'Run a default task','Завдання з типовим підключенням'))
        assert view.dialog.status.focused
        assert ('Select the account again' in view.dialog.status.value if language=='en'
                else 'Виберіть його знову' in view.dialog.status.value)
        assert not view.questions and not view.transport.calls and not view.frame.jobs
    settings(language,inspect,profiles=(FIRST,SECOND),choices=[0])


@pytest.mark.parametrize('language',['en','uk'])
def test_capability_view_is_passive_and_focuses_actual_contract(settings,language):
    def inspect(view):
        before=view.controller.store.path.read_bytes()
        view.click(caption(language,'Adapter capabilities','Можливості адаптера'))
        assert view.dialog.status.focused
        record,=json.loads(view.dialog.status.value.split('\n',1)[1])
        assert record['profile_fingerprint']==FIRST.fingerprint and record['schema']=='carr-provider-capability/1'
        assert not record['streaming'] and not record['remote_job_cancellation']
        assert record['languages']['supported'] is None and record['languages']['quality_verified'] is False
        assert view.controller.store.path.read_bytes()==before and not view.transport.calls and not view.questions
    settings(language,inspect,profile=FIRST)


@pytest.mark.parametrize('language',['en','uk'])
def test_reopened_active_workspace_can_explicitly_choose_library_defaults(settings,language):
    def inspect(view):
        view.controller.preferences.save(ProviderPreferences(defaults=(('llm',ProfileChoice.of(SECOND)),)))
        assert view.dialog.preference_project=='workspace-a'
        view.click(caption(language,'Run a default task','Завдання з типовим підключенням'))
        assert view.dialog.preference_project=='library' and view.dialog.selected()==SECOND
        assert len(view.questions)==1 and not view.transport.calls
        assert view.controller.preferences.load('workspace-a').preferences==ProviderPreferences()
    settings(language,inspect,profiles=(FIRST,SECOND),choices=[0,0],
             answers=['Exact library default.','0'],workspace='workspace-a')


@pytest.mark.parametrize('language',['en','uk'])
def test_dedicated_stt_profile_uses_actual_fixed_contract(settings,language):
    from carr_library.provider_stt import ENDPOINT,MODEL
    def inspect(view):
        saved=[]
        view.controller.store.vault.put=lambda *values: saved.append(values)
        view.click(caption(language,'Add profile','Додати профіль'))
        profile,=view.controller.store.profiles()
        assert (profile.provider,profile.capabilities,profile.endpoint,profile.model)==('elevenlabs',('stt',),ENDPOINT,MODEL)
        assert not profile.local and profile.credential_ref and saved[0][2]=='synthetic-key'
        assert not view.transport.calls and not view.questions and not view.frame.jobs
        view.controller.preferences.save(ProviderPreferences(defaults=(('stt',ProfileChoice.of(profile)),)))
    settings(language,inspect,choices=[9],answers=['Reviewed recognition','synthetic-key'])


@pytest.mark.parametrize('language',['en','uk'])
def test_stt_audio_review_handoff_waits_for_actual_settings_destroy(settings,monkeypatch,language):
    import sys
    from types import ModuleType
    from carr_library.provider_stt import ENDPOINT,MODEL
    module=ModuleType('carr_library.ui.remote_transcription_dialog')
    views,handed=[],[]
    module.show_remote_transcription=lambda frame,**options: handed.append((frame,options,views[0].dialog.destroyed))
    monkeypatch.setitem(sys.modules,module.__name__,module)
    profile=ProviderProfile('stt','Reviewed recognition','elevenlabs',ENDPOINT,MODEL,('stt',))
    def inspect(view):
        views.append(view)
        view.click(caption(language,'Run a reviewed task','Виконати погоджене завдання'))
        assert not handed and not view.queued and not view.transport.calls and not view.questions
    settings(language,inspect,profile=profile,choices=[0,1],drain_pending_during_exit=True)
    view,=views
    assert view.dialog.destroyed and len(view.queued)==1
    callback,args,kwargs=view.queued[0]
    callback(*args,**kwargs)
    assert len(handed)==1 and handed[0][0] is view.frame and handed[0][2] is True
    options=handed[0][1]
    assert options['profile']==profile and options['project']=='library'
    assert options['task_policy'].mode=='APPROVED_REMOTE' and options['task_policy'].allowed==(ProfileChoice.of(profile),)
    assert options['preference_store'] is view.controller.preferences and not view.transport.calls

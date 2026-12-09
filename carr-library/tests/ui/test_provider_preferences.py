"""Execute real default-settings construction and handlers, not native proof."""
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as N

import pytest

from carr_library.provider_preferences import CAPABILITIES, ProviderPreferences
from carr_library.providers import ProfileStore, ProviderProfile
from carr_library.ui.provider_preferences import show_provider_preferences, UK


@pytest.fixture
def dialog(tmp_path, monkeypatch):
    def open_view(language, inspect):
        root = tmp_path / 'library'
        root.mkdir(exist_ok=True)
        store = ProfileStore(root / 'api-connections.json')
        first = store.save(ProviderProfile('first', 'Exact {name} & model', 'openai-compatible',
            'http://127.0.0.1:8080/v1', 'chosen-model', ('llm',), local=True))
        second = store.save(ProviderProfile('second', 'Second model', 'openai-compatible',
            'http://127.0.0.1:8081/v1', 'another-model', ('llm',), local=True))
        wx = ModuleType('wx')
        for index, name in enumerate(('DEFAULT_DIALOG_STYLE','RESIZE_BORDER','VERTICAL','HORIZONTAL',
                'ALL','EXPAND','TE_MULTILINE','TE_READONLY','ID_SAVE','ID_CANCEL','EVT_BUTTON')):
            setattr(wx, name, 1 << index)
        controls = []
        class Widget:
            def __init__(self, parent=None, *args, **kwargs):
                self.parent, self.name, self.title = parent, '', kwargs.get('title', '')
                self.value = kwargs.get('value', '')
                self.choices = kwargs.get('choices', [])
                self.selection, self.bindings, self.destroyed = -1, {}, False
                controls.append(self)
            def Add(self,*args): pass
            def SetSizer(self,*args): pass
            def SetName(self, value): self.name = value
            def SetEscapeId(self,value): self.escape = value
            def SetFocus(self): self.focused = True
            def SetSelection(self,value): self.selection = value
            def GetSelection(self): return self.selection
            def ChangeValue(self,value): self.value = value
            def Bind(self,event,handler): self.bindings[event] = handler
            def EndModal(self,value): self.result = value
            def Destroy(self): self.destroyed = True
            def ShowModal(self):
                inspect(N(root=root, first=first, second=second, store=store, window=self,
                          controls=controls, find=find, click=click, wx=wx))
        def find(name):
            matches = [c for c in controls if c.name == name]
            assert len(matches) == 1, (name, [c.name for c in controls])
            return matches[0]
        def click(name): find(name).bindings[wx.EVT_BUTTON](None)
        for name in ('Dialog','BoxSizer','StaticText','Choice','TextCtrl','Button'):
            setattr(wx,name,Widget)
        monkeypatch.setitem(sys.modules,'wx',wx)
        frame=N(library=N(root=root),ui_language=language)
        result=show_provider_preferences(frame)
        assert all(c.destroyed for c in controls if c.title)
        assert not (root/'api-operations.sqlite').exists()
        return root, result
    return open_view


def label(language, value):
    return UK.get(value,value) if language=='uk' else value


@pytest.mark.parametrize('language',['en','uk'])
def test_complete_native_control_model_saves_exact_default_and_mode(dialog, language):
    def inspect(view):
        choices=[c for c in view.controls if c.choices]
        assert len(choices)==len(CAPABILITIES)+1
        assert all(c.name for c in choices)
        assert all(c.selection==0 for c in choices)
        mode=view.find(label(language,'Default mode for new tasks'))
        mode.SetSelection(2)
        account=view.find('Типове підключення: Робота з текстом' if language=='uk' else 'Default account: Text reasoning')
        assert 'Exact {name} & model' in account.choices[1]
        account.SetSelection(2)
        view.click(label(language,'Save defaults'))
        assert view.window.result==view.wx.ID_SAVE
        state=ProviderPreferences(view.root)
        assert state.selection('llm')==(view.second,'HYBRID')
        assert view.store.profiles()==(view.first,view.second)
    _,result=dialog(language,inspect)
    assert result=={'saved':True,'warning':''}


@pytest.mark.parametrize('language',['en','uk'])
def test_cancel_is_a_real_noop_with_all_fields_inspectable(dialog,language):
    def inspect(view):
        view.find(label(language,'Default mode for new tasks')).SetSelection(1)
        view.click(label(language,'Cancel'))
        assert view.window.result==view.wx.ID_CANCEL
        assert not (view.root/'api-preferences.json').exists()
    _,result=dialog(language,inspect)
    assert result['saved'] is False


@pytest.mark.parametrize('language',['en','uk'])
def test_profile_change_while_dialog_open_refuses_and_focuses_status(dialog,language):
    def inspect(view):
        account=view.find('Типове підключення: Робота з текстом' if language=='uk' else 'Default account: Text reasoning')
        account.SetSelection(1)
        view.store.remove(view.first.id)
        view.click(label(language,'Save defaults'))
        status=view.find(label(language,'Provider defaults'))
        assert status.focused and status.value
        assert not (view.root/'api-preferences.json').exists()
    _,result=dialog(language,inspect)
    assert result['saved'] is False

"""The ordinary profile chooser keeps an explicit user choice and has no side effects."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.providers import ProviderProfile
from carr_library.research.local_model_profile import build_profile
from carr_library.ui import research_answers


@pytest.fixture
def picker(monkeypatch):
    state = SimpleNamespace(dialogs=[], result=1, override=None)
    class Choice:
        def __init__(self, parent, message, title, choices):
            self.parent, self.message, self.title = parent, message, title
            self.choices, self.selection, self.destroyed = tuple(choices), 0, False
            state.dialogs.append(self)
        def SetName(self, name): self.name = name
        def SetSelection(self, index): self.selection = index
        def ShowModal(self):
            if state.override is not None:
                self.selection = state.override
            return state.result
        def GetSelection(self): return self.selection
        def Destroy(self): self.destroyed = True
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        SingleChoiceDialog=Choice, ID_OK=1, ID_CANCEL=0))
    monkeypatch.setattr(research_answers, 'localize_dialog_buttons', Mock())
    monkeypatch.setattr(research_answers, 'ProfileStore',
        Mock(side_effect=AssertionError('The chooser must not register or save a profile.')))
    monkeypatch.setattr(research_answers, 'ProviderGateway',
        Mock(side_effect=AssertionError('The chooser must not contact a model.')))
    return state


def existing():
    return ProviderProfile('generic-local', 'Existing local connection', 'openai-compatible',
        'http://127.0.0.1:8080/v1', 'existing-model', ('llm',), local=True)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('override', [None, 0])
def test_fixed_research_route_is_preselected_but_user_choice_remains_explicit(picker, language, override):
    fixed = replace(build_profile(), id='user-chosen-id', name='Моя дослідницька модель')
    profiles = (existing(), fixed)
    picker.override = override
    selected = research_answers.ResearchDialogs().profile(SimpleNamespace(ui_language=language), profiles)
    assert selected is profiles[1 if override is None else 0]
    dialog, = picker.dialogs
    assert dialog.destroyed
    assert dialog.name == ('Local research model' if language == 'en' else 'Локальна модель для дослідження')
    assert fixed.name + '; ' + fixed.endpoint + '; ' + fixed.model in dialog.choices
    assert profiles == (profiles[0], fixed)


def test_missing_fixed_profile_preserves_the_explicit_existing_choice(picker):
    generic = existing()
    impostor = replace(build_profile(), endpoint='http://127.0.0.1:18090/v1')
    selected = research_answers.ResearchDialogs().profile(
        SimpleNamespace(ui_language='en'), (generic, impostor))
    assert selected is generic
    assert picker.dialogs[0].selection == 0 and picker.dialogs[0].destroyed


def test_cancelled_profile_choice_has_no_selected_profile(picker):
    picker.result = 0
    assert research_answers.ResearchDialogs().profile(
        SimpleNamespace(ui_language='uk'), (existing(), build_profile())) is None
    assert picker.dialogs[0].destroyed


@pytest.mark.parametrize('invalid', [-1, 2, True])
def test_invalid_profile_selection_is_refused_and_dialog_released(picker, invalid):
    picker.override = invalid
    with pytest.raises(ValueError, match='valid local profile'):
        research_answers.ResearchDialogs().profile(
            SimpleNamespace(ui_language='en'), (existing(), build_profile()))
    assert picker.dialogs[0].destroyed

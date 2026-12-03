"""Synthetic scope/edit regressions; no wx or private library required."""
from dataclasses import dataclass
from types import SimpleNamespace
import pytest
from carr_library.ui.research_actions import ResearchActions
from carr_library.ui.scope_bindings import scope_labels


@dataclass(frozen=True)
class Workspace:
    id: str = 'ws-A'
    name: str = 'Old {literal}'
    description: str = 'raw & description'


class Library:
    def __init__(self):
        self.current = Workspace()
        self.calls = []

    def workspaces(self):
        return [self.current]

    def rename_workspace(self, workspace, name, description):
        self.calls.append((workspace, name, description))
        self.current = Workspace(workspace, name, description)


class Choice:
    def __init__(self):
        self.items = ['old list']
        self.selection = 0
        self.focuses = 0

    def SetItems(self, items):
        self.items = list(items)

    def SetSelection(self, index):
        self.selection = index

    def SetFocus(self):
        self.focuses += 1


class Frame:
    def __init__(self, language):
        self.ui_language = language
        self.library = Library()
        self.active = ('ws-A', None)
        self.working = False
        self.busy = False
        self.book = object()
        self.evidence = SimpleNamespace(note='dirty note')
        self.choice = Choice()
        self.scopes = [('ws-A', None)]
        self._shell_rows = (('ws-A', None, 'Old {literal}'),)
        self.messages = []
        self.missing = False

    def report(self, text):
        self.messages.append(text)

    def _load_scopes(self):
        name = self.library.current.name
        rows = (('ws-B', 't-2', name), ('ws-A', None, name))
        if self.missing:
            rows = rows[:1]
        return rows, [(w, t) for w, t, _ in rows]


class Dialogs:
    def __init__(self, response, callback=lambda: None):
        self.response = response
        self.callback = callback
        self.args = None

    def fields(self, parent, title, fields):
        self.args = title, fields
        self.callback()
        return self.response

    def text(self, parent, title, label, value, *, multiline=False):
        self.args = title, label, value, multiline
        self.callback()
        return self.response


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('name', ['New {literal}', 'Нова & книжка', 'Café', 'Книжка\u00a02'])
def test_rename_keeps_scope_snapshot_and_draft(language, name):
    frame = Frame(language)
    book, evidence = frame.book, frame.evidence
    dialog = Dialogs({'name': name, 'description': 'raw {value} &'})
    ResearchActions(frame, dialog)._edit_library(include_name=True)
    assert frame.library.calls == [('ws-A', name, 'raw {value} &')]
    assert frame.scopes == [('ws-B', 't-2'), ('ws-A', None)]
    assert frame._shell_rows == frame._load_scopes()[0]
    assert frame.choice.selection == 1 and frame.choice.focuses == 1
    assert frame.book is book and frame.evidence is evidence and evidence.note == 'dirty note'
    assert all(label.startswith(name + ' (') for label in frame.choice.items)
    if language == 'uk':
        assert dialog.args[0] == 'Перейменувати бібліотеку або змінити опис'
        assert dialog.args[1][0][1] == 'Назва бібліотеки'
        assert frame.choice.items == [f'{name} (бібліотека ws-B; тема t-2)', f'{name} (бібліотека ws-A; лише бібліотека)']
        assert frame.messages[-1] == 'Назву й опис бібліотеки збережено.'
    else:
        assert dialog.args[0] == 'Rename or describe library'
        assert frame.choice.items == [f'{name} (library ws-B; topic t-2)', f'{name} (library ws-A; library only)']
        assert frame.messages[-1] == 'Library name and description saved.'
    assert dialog.args[1][0][2] == 'Old {literal}'
    assert dialog.args[1][1][2] == 'raw & description'
    # The next language switch can re-render the fresh raw rows, not the old title.
    assert all(label.startswith(name + ' (') for label in scope_labels(frame._shell_rows))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('include_name', [False, True])
def test_cancel_keeps_data_and_snapshot(language, include_name):
    frame = Frame(language)
    old = frame._shell_rows
    dialog = Dialogs(None)
    ResearchActions(frame, dialog)._edit_library(include_name=include_name)
    assert not frame.library.calls and frame._shell_rows is old
    assert frame.choice.items == ['old list'] and frame.choice.focuses == 1
    assert frame.messages[-1] == ('Редагування бібліотеки скасовано.' if language == 'uk' else 'Library edit cancelled.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_description_only_does_not_reload(language):
    frame = Frame(language)
    old = frame._shell_rows
    dialog = Dialogs('raw {new}')
    ResearchActions(frame, dialog)._edit_library(include_name=False)
    assert frame.library.calls == [('ws-A', 'Old {literal}', 'raw {new}')]
    assert frame._shell_rows is old and frame.choice.items == ['old list']
    assert frame.messages[-1] == ('Опис бібліотеки збережено.' if language == 'uk' else 'Library description saved.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_saved_but_scope_missing_is_not_success(language):
    frame = Frame(language)
    frame.missing = True
    old = frame._shell_rows
    ResearchActions(frame, Dialogs({'name': 'New', 'description': ''}))._edit_library(include_name=True)
    assert frame.library.calls and frame._shell_rows is old
    assert frame.choice.items == ['old list'] and frame.choice.focuses == 0
    assert frame.messages[-1].startswith('Дані бібліотеки збережено;' if language == 'uk' else 'Library details saved;')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_modal_stale_workspace_refused(language):
    frame = Frame(language)
    def changed():
        frame.library.current = Workspace(name='Someone else')
    dialog = Dialogs({'name': 'New', 'description': ''}, changed)
    ResearchActions(frame, dialog)._edit_library(include_name=True)
    assert not frame.library.calls and frame.choice.focuses == 0
    assert frame.messages[-1].startswith('Редагування бібліотеки не завершено:' if language == 'uk' else 'Library edit not completed:')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_existing_shell_translator_is_reused(language):
    frame = Frame(language)
    seen = []
    def translate(message, **values):
        seen.append(message)
        return message.format(**values)
    frame._shell_text = translate
    ResearchActions(frame, Dialogs({'name': 'New', 'description': ''}))._edit_library(include_name=True)
    assert 'library only' in seen and 'topic {topic}' in seen
    assert frame.choice.items == ['New (library ws-B; topic t-2)', 'New (library ws-A; library only)']

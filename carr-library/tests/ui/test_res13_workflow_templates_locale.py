"""Source-level locale/keyboard contracts using synthetic workflow rows and wx controls."""
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.ui.assistant_templates import create_templates_dialog


class Control:
    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.title = kwargs.get('title', '')
        self.label = kwargs.get('label', '')
        self.value = kwargs.get('value', '')
        self.name = ''
        self.enabled = True
        self.children = []
        self.rows = []
        self.selection = ()
        self.hidden = False
        if hasattr(parent, 'children'):
            parent.children.append(self)

    def GetParent(self): return self.parent
    def SetName(self, value): self.name = value
    def ChangeValue(self, value): self.value = value
    def Enable(self, value): self.enabled = value
    def Disable(self): self.enabled = False
    def Set(self, values): self.rows = values
    def GetSelections(self): return self.selection
    def Bind(self, *args): pass
    def Wrap(self, *args): pass
    def SetSizer(self, *args): pass
    def Add(self, *args): pass
    def IsModal(self): return False
    def Hide(self): self.hidden = True


class Queue:
    def __init__(self):
        self.pending = []

    def submit(self, work):
        result = Future()
        self.pending.append((work, result))
        return result

    def drain(self):
        while self.pending:
            work, result = self.pending.pop(0)
            try:
                value = work()
            except Exception as error:
                result.set_exception(error)
            else:
                result.set_result(value)


class Wx:
    DEFAULT_DIALOG_STYLE = RESIZE_BORDER = VERTICAL = HORIZONTAL = 1
    ALL = EXPAND = LB_EXTENDED = TE_MULTILINE = TE_READONLY = 2
    EVT_BUTTON = EVT_CLOSE = 3
    YES_NO = NO_DEFAULT = ICON_QUESTION = 4
    YES = ID_OK = 5
    ID_CLOSE = 6
    FD_OPEN = FD_FILE_MUST_EXIST = FD_SAVE = 8
    Dialog = StaticText = ListBox = TextCtrl = Button = BoxSizer = Control

    def __init__(self):
        self.prompts = []

    def CallAfter(self, callback): callback()

    def MessageBox(self, text, title, *args):
        self.prompts.append((text, title))
        return 0

    def TextEntryDialog(self, parent, text, title, value):
        self.prompts.append((text, title, value))
        return SimpleNamespace(ShowModal=lambda: 0, Destroy=lambda: None)

    def FileDialog(self, parent, title, **kwargs):
        self.prompts.append((title, kwargs['defaultFile'], kwargs['wildcard']))
        return SimpleNamespace(ShowModal=lambda: 0, Destroy=lambda: None)


NAME = 'Мій {literal} & план 日本語'


def open_dialog(language, *, plan=None, drain=True, error=None):
    owner = SimpleNamespace(ui_language=language)
    parent = Control(owner)
    wx = Wx()
    queue = Queue()
    row = SimpleNamespace(name=NAME, revision=7, steps=(1, 2), id='id', fingerprint='pin')
    def list_rows(**kwargs):
        if error is not None:
            raise error
        return [row]
    store = SimpleNamespace(list=list_rows)
    service = SimpleNamespace(app=SimpleNamespace(root=Path('synthetic-library')),
                              workflow_templates=lambda: store)
    dialog = create_templates_dialog(parent, service, executor=queue, is_current=lambda: True,
                                     current_plan=plan, wx_module=wx)
    if drain:
        queue.drain()
    return dialog, wx, queue, owner


@pytest.mark.parametrize('identity,expected,key', [
    ('load', 'Завантажити вибране як чернетку', 'L'),
    ('save', 'Зберегти план як новий', 'S'),
    ('update', 'Оновити вибране з плану', 'U'),
    ('rename', 'Перейменувати вибране', 'R'),
    ('remove', 'Видалити вибране', ''),
    ('import', 'Імпортувати шаблон', 'I'),
    ('export', 'Експортувати вибране', 'X'),
    ('refresh', 'Оновити список', 'F'),
    ('close', 'Закрити', 'C'),
])
def test_uk_button_label_and_spoken_name(identity, expected, key):
    dialog, _, _, _ = open_dialog('uk')
    button = dialog.template_controls['buttons'][identity]
    assert button.name == expected
    assert button.label == expected + (f' (&{key})' if key else '')


@pytest.mark.parametrize('language,title,name,status_name', [
    ('en', 'Saved workflow templates', 'Assistant workflow templates', 'Workflow template status and review'),
    ('uk', 'Збережені шаблони робочих процесів', 'Шаблони робочих процесів асистента', 'Стан і перегляд шаблонів робочих процесів'),
])
def test_dialog_uses_owning_frame_language(language, title, name, status_name):
    dialog, _, _, owner = open_dialog(language)
    assert (dialog.title, dialog.name, dialog.template_controls['status'].name) == (title, name, status_name)
    assert owner.ui_language == language


@pytest.mark.parametrize('language,expected', [('en', f'{NAME}; revision 7; 2 steps'),
                                               ('uk', f'{NAME}; ревізія 7; кроків: 2')])
def test_literal_name_and_row_counts(language, expected):
    dialog, _, _, _ = open_dialog(language)
    assert dialog.template_controls['rows'].rows == [expected]


@pytest.mark.parametrize('handler,expected', [
    ('load', 'Виберіть один або кілька збережених робочих процесів.'),
    ('rename', 'Виберіть рівно один збережений робочий процес.'),
    ('save', 'Перегляньте або виберіть збережений план, перш ніж зберігати його як робочий процес.'),
])
def test_known_validation_messages_are_localized(handler, expected):
    dialog, _, queue, _ = open_dialog('uk')
    dialog.template_handlers[handler]()
    assert dialog.template_controls['status'].value == expected
    assert not queue.pending


def test_unknown_error_retains_exact_diagnostics():
    raw = 'unknown diagnostic {id} & C:\\test\\шлях'
    dialog, _, _, _ = open_dialog('uk', error=ValueError(raw))
    assert dialog.template_controls['status'].value == raw


@pytest.mark.parametrize('handler,title', [('rename', 'Перейменувати шаблон робочого процесу'),
                                           ('remove', 'Видалити шаблон робочого процесу'),
                                           ('import', 'Імпортувати робочий процес як новий шаблон'),
                                           ('export', 'Експортувати шаблон робочого процесу')])
def test_modal_cancel_preserves_workflow_and_localizes_prompt(handler, title):
    dialog, wx, queue, _ = open_dialog('uk')
    dialog.template_controls['rows'].selection = (0,)
    dialog.template_handlers[handler]()
    assert title in wx.prompts[-1]
    if handler == 'rename' or handler == 'remove':
        assert NAME in str(wx.prompts[-1])
    if handler == 'import' or handler == 'export':
        assert wx.prompts[-1][1:] == ('workflow-template.json', 'JSON (*.json)|*.json')
    assert not queue.pending and dialog.template_result is None


def test_busy_close_prevents_late_status_delivery():
    dialog, _, queue, _ = open_dialog('uk', drain=False)
    controls = dialog.template_controls
    assert controls['status'].value == 'Читання збережених робочих процесів.'
    assert controls['buttons']['close'].enabled and not controls['rows'].enabled
    dialog.template_handlers['close']()
    queue.drain()
    assert dialog.hidden and dialog.template_result is None
    assert controls['status'].value == 'Читання збережених робочих процесів.'


def test_success_status_is_localized_without_granting_approval():
    dialog, _, _, _ = open_dialog('uk')
    assert dialog.template_controls['status'].value == (
        'Збережених робочих процесів: 1. Завантаження не виконує й не затверджує план.')
    assert dialog.template_result is None
    assert not dialog.template_controls['buttons']['save'].enabled
    assert not dialog.template_controls['buttons']['update'].enabled

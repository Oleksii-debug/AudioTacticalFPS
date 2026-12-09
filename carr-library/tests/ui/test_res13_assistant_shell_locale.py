"""Exercise the exact assistant constructor with synthetic wx controls, not native UI."""
import ast
import json
import os
from pathlib import Path
import runpy
import threading
from types import SimpleNamespace

import pytest


UI = Path(os.environ.get('RES13_SHELL_SOURCE',
    Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'))


class Control:
    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.label = kwargs.get('label', '')
        self.title = kwargs.get('title', '')
        self.value = kwargs.get('value', '')
        self.name = ''
        self.choices = kwargs.get('choices', [])
        self.selection = None
        self.enabled = True
        self.children = []
        self.handler = None
        self.destroyed = False
        if hasattr(parent, 'children'):
            parent.children.append(self)

    def SetName(self, value): self.name = value
    def SetSelection(self, value): self.selection = value
    def SetValue(self, value): self.value = value
    def Disable(self): self.enabled = False
    def Add(self, *args): pass
    def SetSizer(self, *args): pass
    def Bind(self, event, handler): self.handler = handler
    def Destroy(self): self.destroyed = True


class StaticText(Control): pass
class Button(Control): pass


class Wx:
    DEFAULT_DIALOG_STYLE = RESIZE_BORDER = VERTICAL = HORIZONTAL = 1
    ALL = EXPAND = LEFT = TOP = TE_MULTILINE = TE_READONLY = 2
    EVT_BUTTON = ID_OK = 3
    Dialog = TextCtrl = Choice = CheckBox = BoxSizer = Control
    StaticText = StaticText
    Button = Button

    def __init__(self):
        self.answer = self.ID_OK
        self.pickers = []
        self.path = 'C:/Синтетичні файли & test'

    def DirDialog(self, parent, title):
        picker = Control(parent, title=title)
        picker.ShowModal = lambda: self.answer
        picker.GetPath = lambda: self.path
        self.pickers.append(picker)
        return picker


def audio_helpers(tree, path):
    """Use the same source helpers now shared by the shell and consent text."""
    selected = [node for node in tree.body
                if (isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                    and target.id == '_AUDIO_DRAFT_UK' for target in node.targets))
                or (isinstance(node, ast.FunctionDef)
                    and node.name in ('_audio_draft_text', '_audio_selection_summary'))]
    module = ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[]))
    namespace = {'__package__': 'carr_library.ui', 'json': json}
    exec(compile(module, str(path), 'exec'), namespace)
    return namespace


def construct(tmp_path, language, active='two'):
    path = UI / 'assistant_dialog.py'
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    fn = next(node for node in tree.body
              if isinstance(node, ast.FunctionDef) and node.name == 'show_assistant')
    prefix = []
    for node in fn.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'report':
            break
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            prefix.append(node)
    fn.body = prefix + ast.parse('return locals()').body
    mapping = [node for node in tree.body if isinstance(node, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == '_UK' for t in node.targets)]
    module = ast.fix_missing_locations(ast.Module(body=mapping + [fn], type_ignores=[]))
    helper = runpy.run_path(str(UI / 'studio_dialog_language.py'),
                            run_name='carr_library.ui.studio_dialog_language')
    wx = Wx()
    ns = dict(wx=wx, Path=Path, threading=threading,
              ThreadPoolExecutor=lambda **kwargs: object(),
              dialog_translator=helper['dialog_translator'],
              accessible_caption=helper['accessible_caption'])
    ns.update(audio_helpers(tree, path))
    exec(compile(module, str(path), 'exec'), ns)
    rows = [SimpleNamespace(id='one', name='Назва & original'),
            SimpleNamespace(id='two', name='Second {literal}')]
    frame = SimpleNamespace(ui_language=language, active=(active,) if active else (),
                            library=SimpleNamespace(root=tmp_path, workspaces=lambda: rows))
    return ns['show_assistant'](frame), wx


@pytest.mark.parametrize('language,title', [
    ('en', 'Local assistant — review and run a bounded plan'),
    ('uk', 'Локальний асистент — перегляд і виконання обмеженого плану'),
])
def test_dialog_name(tmp_path, language, title):
    c, _ = construct(tmp_path, language)
    assert c['dialog'].title == c['dialog'].name == title


@pytest.mark.parametrize('language,first', [
    ('en', 'Create a new library / list libraries only'),
    ('uk', 'Створити нову бібліотеку / лише перелічити бібліотеки'),
])
def test_scope_preserves_literal_names(tmp_path, language, first):
    c, _ = construct(tmp_path, language)
    assert c['scope_choice'].choices == [first, 'Назва & original', 'Second {literal}']
    assert c['scope_choice'].selection == 2


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_no_active_scope(tmp_path, language):
    c, _ = construct(tmp_path, language, active=None)
    assert c['scope_choice'].selection == 0


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_mnemonic_uniqueness(tmp_path, language):
    c, _ = construct(tmp_path, language)
    labels = [x.label for x in c['dialog'].children if isinstance(x, (StaticText, Button))]
    keys = [label[label.index('&') + 1].upper() for label in labels if '&' in label]
    assert len(keys) == len(set(keys)) == 13
    assert set(keys) == set('LIOGVPMRAJHC') | {'Ч' if language == 'uk' else 'D'}


@pytest.mark.parametrize('language,expected', [
    ('en', ('Preview plan', 'Run / resume', 'Pause', 'Plan preview and actual results')),
    ('uk', ('Переглянути план', 'Запустити / продовжити', 'Призупинити', 'Перегляд плану та фактичні результати')),
])
def test_accessible_names_without_mnemonic(tmp_path, language, expected):
    c, _ = construct(tmp_path, language)
    assert tuple(c['buttons'][i].name for i in ('preview', 'run', 'pause')) + (c['review'].name,) == expected


@pytest.mark.parametrize('language,expected', [
    ('en', ('Choose input folder', 'Choose output folder', 'Choose a local folder')),
    ('uk', ('Вибрати вхідну папку', 'Вибрати вихідну папку', 'Виберіть локальну папку')),
])
@pytest.mark.parametrize('accepted', [True, False])
def test_folder_names_and_choice(tmp_path, language, expected, accepted):
    c, wx = construct(tmp_path, language)
    wx.answer = wx.ID_OK if accepted else -1
    for i, target in enumerate(('input_folder', 'output_folder')):
        button = c['folder_buttons'][i]
        assert button.label == button.name == expected[i]
        button.handler(None)
        assert c[target].value == (wx.path if accepted else '')
        assert wx.pickers[-1].title == expected[2]
        assert wx.pickers[-1].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_initial_approval_and_budget(tmp_path, language):
    c, _ = construct(tmp_path, language)
    assert c['instruction'].value == 'Покажи бібліотеки'
    assert tuple(c[key].value for key in ('budget', 'file_budget', 'deadline')) == ('1024', '5000', '3600')
    assert {key for key, btn in c['buttons'].items() if not btn.enabled} == {'schedule', 'disarm', 'studio', 'run', 'pause'}
    assert c['review'].value.startswith('ЛИШЕ ЛОКАЛЬНО.' if language == 'uk' else 'LOCAL ONLY.')


@pytest.mark.parametrize('language,expected', [
    ('en', ('Local schedules...', 'Workflow templates...', 'Open result in Audio Studio...')),
    ('uk', ('Локальні розклади...', 'Шаблони робочих процесів...', 'Відкрити результат в аудіостудії...')),
])
def test_secondary_buttons(tmp_path, language, expected):
    c, _ = construct(tmp_path, language)
    assert tuple(c['buttons'][i].name for i in ('schedules', 'templates', 'studio')) == expected


def test_reopen_new_language_without_rewriting_goal(tmp_path):
    en, _ = construct(tmp_path, 'en')
    uk, _ = construct(tmp_path, 'uk')
    assert en['instruction'].name != uk['instruction'].name
    assert en['instruction'].value == uk['instruction'].value
    assert en['frame'].ui_language == 'en' and uk['frame'].ui_language == 'uk'


@pytest.mark.parametrize('language,title,body', [
    ('en', 'Request a local proposal',
     'Send this goal to {endpoint} using {model}?\n\nOnly the goal, fixed planning instructions and any explicitly selected draft settings are sent. No library or source document is attached. Returned steps remain unapproved until you preview and run them.'),
    ('uk', 'Запитати локальну пропозицію',
     'Передати цю мету до {endpoint}, використовуючи модель {model}?\n\nПередаються лише мета, фіксовані інструкції планування та явно вибрані налаштування чернетки. Бібліотека або вихідний документ не додаються. Повернуті кроки залишаються незатвердженими, доки ви не переглянете й не запустите їх.'),
])
@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('select_script', [False, True])
def test_local_model_consent_preserves_literal_values(language, title, body, selected, select_script):
    path = UI / 'assistant_dialog.py'
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    mapping = next((ast.literal_eval(node.value) for node in tree.body
                    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name)
                    and t.id == '_UK' for t in node.targets)), {})
    helper = runpy.run_path(str(UI / 'studio_dialog_language.py'),
                            run_name='carr_library.ui.studio_dialog_language')
    translate = helper['dialog_translator'](SimpleNamespace(ui_language=language), mapping)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == 'MessageDialog']
    assert len(calls) == 1
    profile = SimpleNamespace(endpoint='http://127.0.0.1:8080/{literal}', model='model & {version}')
    wx = SimpleNamespace(YES_NO=1, NO_DEFAULT=2, ICON_QUESTION=4,
                         MessageDialog=lambda *args: args)
    namespace = audio_helpers(tree, path)
    namespace.update(wx=wx, dialog=object(), profile=profile, _=translate,
                     captured_selection=(SimpleNamespace(to_dict=lambda: {'title': 'Draft {raw}&'})
                                         if selected else None), ui_language=language)
    assignments = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'consent_message' for t in node.targets)]
    assert len(assignments) == 1
    namespace['select_script'] = select_script
    exec(compile(ast.Module(body=assignments, type_ignores=[]), str(path), 'exec'), namespace)
    args = eval(compile(ast.Expression(calls[0]), str(path), 'eval'), namespace)
    if select_script:
        body = ('Передати цю мету до {endpoint}, використовуючи модель {model}?\n\nТочний сценарій студії залишається локально. Передаються лише його ідентифікатор SHA-256, мета, фіксовані інструкції та вибрані параметри чернетки без тексту озвучки. Перегляд і запуск залишаються окремими.' if language == 'uk' else
                'Send this goal to {endpoint} using {model}?\n\nThe exact Studio script stays local. Only its SHA-256 identifier, the goal, fixed instructions and selected non-narration draft settings are sent. Review and Run remain separate.')
    summary = ('Параметри аудіо для наступної пропозиції моделі: Назва проєкту: "Draft {raw}&"'
               if language == 'uk' else
               'Audio settings for next model proposal: Project title: "Draft {raw}&"')
    assert args[1] == body.format(endpoint=profile.endpoint, model=profile.model) + (
        '\n\n' + summary if selected else '')
    assert args[2:] == (title, 7)


@pytest.mark.parametrize('language,caption', [
    ('en', 'Propose exact Studio script...'),
    ('uk', 'Запропонувати точний сценарій студії...'),
])
def test_selected_script_button_accessible_caption(tmp_path, language, caption):
    c, _ = construct(tmp_path, language)
    button = c['buttons']['model_script']
    assert button.label == button.name == caption
    assert button.enabled

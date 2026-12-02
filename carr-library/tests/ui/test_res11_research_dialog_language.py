"""Research routes use the selected language without translating source payloads.

Controlled wx objects exercise the complete dialog methods. These are source
contracts; native controls and NVDA require their separate execution evidence.
"""
import sys
import threading
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.academic_tools import AcademicActions, AcademicDialogs
from carr_library.ui.literature_matrix import make_matrix_dialog


@pytest.fixture
def wx(monkeypatch):
    module = ModuleType('wx')
    module.controls = []
    module.on_modal = lambda dialog: None

    class Control:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent = parent
            self.label = kwargs.get('label', args[1] if len(args) > 1 else '')
            self.title = kwargs.get('title', args[0] if args else '')
            self.value = kwargs.get('value', '')
            self.choices = list(kwargs.get('choices', ()))
            self.selection = -1
            self.name = ''
            self.enabled = True
            self.focused = self.destroyed = self.default = False
            self.kwargs = kwargs
            module.controls.append(self)

        def SetName(self, value): self.name = value
        def SetValue(self, value): self.value = value
        def ChangeValue(self, value): self.value = value
        def GetValue(self): return self.value
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def GetParent(self): return self.parent
        def GetPath(self): return module.path
        def SetFocus(self): self.focused = True
        def SetDefault(self): self.default = True
        def Enable(self, value): self.enabled = value
        def Clear(self): self.choices.clear(); self.selection = -1
        def Append(self, value): self.choices.append(value)
        def SetMinSize(self, value): pass
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape = value
        def SetInsertionPoint(self, value): pass
        def Add(self, *args): pass
        def Wrap(self, value): pass
        def Bind(self, *args): pass
        def Destroy(self): self.destroyed = True
        def EndModal(self, value): self.modal_result = value

        def ShowModal(self):
            module.on_modal(self)
            return module.modal_result

    for name in ('Dialog', 'StaticText', 'TextCtrl', 'CheckBox', 'Choice',
                 'Button', 'BoxSizer', 'WrapSizer', 'FileDialog', 'ListBox'):
        setattr(module, name, type(name, (Control,), {}))
    for i, name in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT',
            'RIGHT', 'BOTTOM', 'TOP', 'ALIGN_RIGHT', 'TE_READONLY', 'TE_MULTILINE',
            'LB_SINGLE', 'ID_OK', 'ID_CANCEL', 'FD_SAVE', 'EVT_BUTTON',
            'EVT_LISTBOX', 'EVT_CHECKBOX', 'EVT_CHOICE')):
        setattr(module, name, 1 << i)
    module.modal_result = module.ID_OK
    module.path = '/tmp/Результат {raw}.txt'
    monkeypatch.setitem(sys.modules, 'wx', module)
    return module


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('format_index,expected', [(0, 'markdown'), (1, 'text')])
def test_outline_options_keep_exact_tag_and_stable_format(wx, language, format_index, expected):
    raw_tag = '  Source {raw} / Україна  '
    wx.on_modal = lambda dialog: next(control for control in wx.controls
                                     if isinstance(control, wx.Choice)).SetSelection(format_index)
    result = AcademicDialogs().outline_options(NS(ui_language=language),
        include_descendants=False, tag_filter=raw_tag)
    assert result == (False, raw_tag.strip(), expected)
    dialog = next(control for control in wx.controls if isinstance(control, wx.Dialog))
    assert dialog.title == ('Експортувати план дослідження' if language == 'uk'
                            else 'Export research outline')
    assert dialog.destroyed and dialog.escape == wx.ID_CANCEL
    tag = next(control for control in wx.controls if isinstance(control, wx.TextCtrl))
    assert tag.value == raw_tag
    assert tag.name == ('Точна мітка для плану; порожнє поле включає всі мітки' if language == 'uk'
                        else 'Exact tag for outline; blank includes all tags')
    checkbox = next(control for control in wx.controls if isinstance(control, wx.CheckBox))
    assert checkbox.focused and checkbox.value is False
    buttons = [control for control in wx.controls if isinstance(control, wx.Button)]
    assert [control.name for control in buttons] == (
        ['Експортувати', 'Скасувати'] if language == 'uk' else ['Export', 'Cancel'])
    assert buttons[0].default


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancel_outline_options_has_no_export_request(wx, language):
    wx.modal_result = wx.ID_CANCEL
    assert AcademicDialogs().outline_options(NS(ui_language=language)) is None
    assert next(control for control in wx.controls if isinstance(control, wx.Dialog)).destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_save_picker_localizes_description_and_keeps_file_payload(wx, language):
    path = AcademicDialogs().save_path(NS(ui_language=language), kind='outline', format='text')
    picker = next(control for control in wx.controls if isinstance(control, wx.FileDialog))
    assert path == Path(wx.path)
    assert picker.title == ('Зберегти план дослідження' if language == 'uk' else 'Save research outline')
    assert picker.kwargs['defaultFile'] == 'research-outline.txt'
    assert picker.kwargs['wildcard'] == (
        'Звичайний текст (*.txt)|*.txt' if language == 'uk' else 'Plain text (*.txt)|*.txt')
    assert picker.destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_matrix_filter_and_evidence_commands_preserve_source(wx, language):
    evidence = NS(topic_id='root', topic_name='Topic {raw}', evidence_id='evidence-id',
        tags=('All themes', 'Тема {raw}'), note='Original note {raw}',
        quotes=('Exact quote.\r\nДругий рядок.',), citations=('A. Author, p. 3 {raw}',),
        locations=('page 3',))
    source = NS(edition_id='edition-id', revision_id='revision-id', title='All themes',
        author='Source {raw}', edition='First', volume='III', evidence=(evidence,))
    matrix = NS(topic_id='root', topic_name='Original topic {raw}',
        sections=(NS(topic_id='root', path=('Root {raw}', 'Topic')),), sources=(source,),
        themes=('All themes', 'Тема {raw}'))
    dialog = make_matrix_dialog(NS(ui_language=language), matrix, tag_filter='All themes')
    assert dialog.title == ('Порівняти джерела в цій темі' if language == 'uk'
                            else 'Compare sources in this topic')
    assert dialog.sources.name == ('Джерела й версії в огляді літератури' if language == 'uk'
                                   else 'Sources and versions in the literature review')
    assert dialog.chosen_tag() == 'All themes'
    assert dialog.tags.choices[0] == ('Усі теми' if language == 'uk' else 'All themes')
    assert dialog.tags.choices[1] == ('Мітка: All themes' if language == 'uk' else 'Tag: All themes')
    for value in (*evidence.quotes, *evidence.citations, evidence.note, source.title,
                  source.author, source.edition, source.volume, source.edition_id, source.revision_id):
        assert value in dialog.details.value
    assert ('Дослідницька нотатка, окремо від джерела:' if language == 'uk'
            else 'Research note, separate from the source:') in dialog.details.value
    assert dialog.sources.focused and dialog.open_button.enabled
    buttons = [control for control in wx.controls if isinstance(control, wx.Button)]
    mnemonics = [control.label.split('&', 1)[1][0].casefold()
                 for control in buttons if '&' in control.label]
    assert len(mnemonics) == len(set(mnemonics)) == 6
    dialog.finish('open_evidence')
    assert dialog.command.kind == 'open_evidence'
    assert dialog.command.evidence is evidence and dialog.command.tag_filter == 'All themes'
    assert dialog.modal_result == wx.ID_OK


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_missing_matrix_tag_keeps_scope_and_disables_open(wx, language):
    matrix = NS(topic_id='root', topic_name='Topic', sections=(), sources=(), themes=('Present',))
    dialog = make_matrix_dialog(NS(ui_language=language), matrix, tag_filter='Removed {raw}')
    assert dialog.chosen_tag() == 'Removed {raw}'
    assert dialog.tags.choices[-1] == (
        'Мітка: Removed {raw} (зараз немає збігів)' if language == 'uk'
        else 'Tag: Removed {raw} (no current matches)')
    assert not dialog.open_button.enabled and dialog.summary.focused
    dialog.finish('open_evidence')
    assert dialog.command is None
    assert dialog.summary.value == ('Спочатку виберіть доказ.' if language == 'uk'
                                    else 'Select an evidence item first.')


def test_actual_outline_export_language_switch_preserves_identical_source(tmp_path):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Research')
    topic = app.create_topic(workspace, 'Тема {raw}')
    app.add_text(workspace, 'Source {raw}', 'Exact retained source.\r\nДругий рядок.',
                 authors=('Author {raw}',))
    hit, = app.search(workspace, 'Exact retained source.')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Original note {raw}')
    reports, jobs = [], []
    frame = NS(library=app, active=(workspace, topic), ui_language='en', working=False,
               busy=False, _closing=False, cancel_event=threading.Event(), report=reports.append)
    def run_job(title, operation, done):
        jobs.append(title)
        done(operation())
    frame.run_job = run_job
    paths = iter((tmp_path / 'english.md', tmp_path / 'українська.md'))
    dialogs = NS(outline_options=lambda *args, **kwargs: (True, None, 'markdown'),
                 save_path=lambda *args, **kwargs: next(paths))
    actions = AcademicActions(frame, dialogs)
    actions.outline()
    frame.ui_language = 'uk'
    actions.outline()
    assert jobs == ['Exporting research outline', 'Експорт плану дослідження']
    assert reports[0].startswith('Export saved: ') and reports[1].startswith('Експорт збережено: ')
    original = (tmp_path / 'english.md').read_bytes()
    assert original == (tmp_path / 'українська.md').read_bytes()
    assert 'Exact retained source.' in original.decode('utf-8')
    assert 'Original note {raw}' in original.decode('utf-8')
    frame.working = True
    actions.outline()
    assert len(jobs) == 2
    assert reports[-1].startswith('Експорт плану недоступний: Дочекайтеся')

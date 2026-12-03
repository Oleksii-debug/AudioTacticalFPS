"""RES-13: outline localization leaves format IDs, paths and scope intact."""
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui.academic_tools import AcademicActions, AcademicDialogs
from carr_library.ui.progress_labels import caption


@pytest.fixture
def native_protocol(monkeypatch):
    state = SimpleNamespace(selection=0, result=1, controls=[], file=None)

    class Control:
        def __init__(self, *args, **kwargs):
            self.label = kwargs.get('label', '')
            self.value = kwargs.get('value', '')
            self.title = kwargs.get('title', '')
            self.choices = kwargs.get('choices')
            self.destroyed = False
            self.name = None
            self.args = args
            self.kwargs = kwargs
            state.controls.append(self)

        def SetValue(self, value): self.value = value
        def GetValue(self): return self.value
        def SetName(self, value): self.name = value
        def SetSelection(self, index): pass
        def GetSelection(self): return state.selection
        def ShowModal(self): return state.result
        def GetPath(self): return 'literal {path}.txt'
        def Destroy(self): self.destroyed = True
        def FindWindow(self, identity): return None
        def __getattr__(self, key): return lambda *args, **kwargs: None

    constants = dict(ID_OK=1, ID_CANCEL=2, OK=4, CANCEL=8, FD_SAVE=16,
                     VERTICAL=32, EXPAND=64, ALL=128, LEFT=256, RIGHT=512, ALIGN_RIGHT=1024)
    wx = SimpleNamespace(**constants)
    for name in ('Dialog', 'BoxSizer', 'StaticText', 'CheckBox', 'TextCtrl', 'Choice', 'FileDialog'):
        setattr(wx, name, Control)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return state


@pytest.mark.parametrize('language,title,choice', [
    ('uk', 'Експорт плану дослідження', 'Звичайний текст (.txt)'),
    ('en', 'Export research outline', 'Plain text (.txt)'),
])
@pytest.mark.parametrize('index,kind', [(0, 'markdown'), (1, 'text')])
def test_outline_option_labels_keep_canonical_format_and_tag(native_protocol, language, title, choice, index, kind):
    native_protocol.selection = index
    frame = SimpleNamespace(ui_language=language)
    result = AcademicDialogs().outline_options(frame, include_descendants=False, tag_filter='Exact {tag}')
    assert result == (False, 'Exact {tag}', kind)
    assert native_protocol.controls[0].title == title
    assert native_protocol.controls[0].destroyed
    assert any(control.choices and control.choices[1] == choice for control in native_protocol.controls)


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('invalid', [-1, 2, True])
def test_invalid_format_cannot_select_another_export(native_protocol, language, invalid):
    native_protocol.selection = invalid
    with pytest.raises(ValueError):
        AcademicDialogs().outline_options(SimpleNamespace(ui_language=language))
    assert native_protocol.controls[0].destroyed


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_cancel_before_format_admission(native_protocol, language):
    native_protocol.selection = -1
    native_protocol.result = 2
    assert AcademicDialogs().outline_options(SimpleNamespace(ui_language=language)) is None
    assert native_protocol.controls[0].destroyed


@pytest.mark.parametrize('language,expected', [('uk', 'Зберегти план дослідження'), ('en', 'Save research outline')])
def test_path_dialog_keeps_path_and_file_extension(native_protocol, language, expected):
    frame = SimpleNamespace(ui_language=language)
    path = AcademicDialogs().save_path(frame, kind='outline', format='text')
    control = native_protocol.controls[0]
    assert control.args[1] == expected
    assert control.kwargs['defaultFile'] == 'research-outline.txt'
    assert str(path) == 'literal {path}.txt'
    assert control.destroyed


@pytest.mark.parametrize('language,expected', [
    ('uk', 'Експорт плану скасовано. Файл не записано.'),
    ('en', 'Outline export cancelled. No file was written.'),
])
def test_cancelled_outline_feedback(language, expected):
    frame = SimpleNamespace(ui_language=language, working=False, busy=False,
        _closing=False, active=('workspace', 'topic'), library=object(),
        report=Mock(), run_job=Mock())
    dialogs = SimpleNamespace(outline_options=Mock(return_value=None), save_path=Mock())
    AcademicActions(frame, dialogs).outline()
    frame.report.assert_called_once_with(expected)
    frame.run_job.assert_not_called()
    dialogs.save_path.assert_not_called()


@pytest.mark.parametrize('title', ["Comparing saved sources","Exporting research outline","Exporting source comparison","Loading book metadata"])
def test_progress_titles_are_reversible_without_changing_canonical_title(title):
    assert caption('en', title) == title
    assert caption('uk', title) != title
    assert caption('en', title) == title

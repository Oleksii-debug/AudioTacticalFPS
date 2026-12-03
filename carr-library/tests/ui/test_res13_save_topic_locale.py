"""Isolated test of the actual desktop save-topic handler; no native UI claim."""
import ast
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.scope_bindings import scope_labels
from carr_library.ui.studio_dialog_language import dialog_translator


def _source(name):
    local = Path(__file__).with_name(name)
    return local if local.exists() else Path(__file__).resolve().parents[2] / 'src/carr_library/ui' / name


def _load():
    shell = ast.parse(_source('workspace_shell.py').read_text(encoding='utf-8'))
    mapping = next(ast.literal_eval(node.value) for node in shell.body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_SHELL_UK' for t in node.targets))
    desktop = ast.parse(_source('desktop_app.py').read_text(encoding='utf-8'))
    cls = next(node for node in desktop.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopSearchPanel')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'save_selected')
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetSelection.return_value = 1
    wx = SimpleNamespace(ID_OK=1, SingleChoiceDialog=Mock(return_value=chooser))
    env = dict(wx=wx, scope_labels=scope_labels)
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(_source('desktop_app.py')), 'exec'), env)
    return mapping, wx, chooser, env['save_selected']


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('modal,selection', [(1, 1), (0, 1), (1, -1), (1, True)])
def test_save_topic_locale_keeps_original_identity(lang, modal, selection):
    mapping, wx, chooser, save = _load()
    chooser.ShowModal.return_value, chooser.GetSelection.return_value = modal, selection
    library = Mock()
    library.topics.return_value = (SimpleNamespace(id='one', name='Історія {x}'),
                                    SimpleNamespace(id='two', name='Історія {x}'))
    frame = SimpleNamespace(ui_language=lang, working=False, library=library, active=('a', None),
                            cancel_event=Event(), run_job=Mock(), report=Mock(), evidence=None)
    frame._shell_text = dialog_translator(frame, mapping)
    panel = SimpleNamespace(frame=frame, bound_workspace='a', bound_topic=None,
                            model=SimpleNamespace(workspace='a'), _context_epoch=0,
                            selected=lambda: SimpleNamespace(workspace='a', ref='h', revision='r'), status=Mock())
    save(panel, None)
    args = wx.SingleChoiceDialog.call_args.args
    assert args[1:3] == (('Виберіть тему дослідження для цієї цитати.', 'Зберегти цитату') if lang == 'uk'
                         else ('Choose the research topic for this quotation.', 'Save quotation'))
    assert args[3] == (['Історія {x} (бібліотека a; тема one)', 'Історія {x} (бібліотека a; тема two)'] if lang == 'uk'
                       else ['Історія {x} (library a; topic one)', 'Історія {x} (library a; topic two)'])
    chooser.Destroy.assert_called_once()
    library.save_hit.assert_not_called()
    if modal == 1 and type(selection) is int and selection == 1:
        frame.run_job.call_args.args[1]()
        library.save_hit.assert_called_once_with('a', 'two', 'h', 'r', authorized_topic=None,
                                                 cancelled=frame.cancel_event.is_set)
    else:
        frame.run_job.assert_not_called()

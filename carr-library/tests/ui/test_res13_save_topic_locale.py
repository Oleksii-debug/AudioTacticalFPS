"""Isolated test of the actual desktop save-topic handler; no native UI claim."""
import ast
from pathlib import Path
from threading import Event
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.scope_bindings import scope_labels


def _source(name):
    local = Path(__file__).with_name(name)
    return local if local.exists() else Path(__file__).resolve().parents[2] / 'src/carr_library/ui' / name


def _load():
    search = ast.parse(_source('search_panel.py').read_text(encoding='utf-8'))
    parent = next(node for node in search.body if isinstance(node, ast.ClassDef) and node.name == 'SearchPanel')
    caption = next(node for node in parent.body if isinstance(node, ast.FunctionDef) and node.name == '_caption')
    desktop = ast.parse(_source('desktop_app.py').read_text(encoding='utf-8'))
    cls = next(node for node in desktop.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopSearchPanel')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'save_selected')
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetSelection.return_value = 1
    wx = SimpleNamespace(ID_OK=1, SingleChoiceDialog=Mock(return_value=chooser))
    env = dict(wx=wx, scope_labels=scope_labels)
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(_source('desktop_app.py')), 'exec'), env)
    exec(compile(ast.Module(body=[caption], type_ignores=[]), str(_source('search_panel.py')), 'exec'), env)
    return wx, chooser, env['save_selected'], env['_caption']


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('modal,selection', [(1, 1), (0, 1), (1, -1), (1, True)])
def test_save_topic_locale_keeps_original_identity(lang, modal, selection):
    wx, chooser, save, caption = _load()
    chooser.ShowModal.return_value, chooser.GetSelection.return_value = modal, selection
    library = Mock()
    library.topics.return_value = (SimpleNamespace(id='one', name='Історія {x}'),
                                    SimpleNamespace(id='two', name='Історія {x}'))
    frame = SimpleNamespace(ui_language=lang, working=False, library=library, active=('a', None),
                            cancel_event=Event(), run_job=Mock(), report=Mock(), evidence=None)
    panel = SimpleNamespace(frame=frame, bound_workspace='a', bound_topic=None,
                            model=SimpleNamespace(workspace='a'), _context_epoch=0,
                            selected=lambda: SimpleNamespace(workspace='a', ref='h', revision='r'), status=Mock())
    panel._caption = MethodType(caption, panel)
    save(panel, None)
    args = wx.SingleChoiceDialog.call_args.args
    assert args[1:3] == (('Виберіть тему дослідження для цієї цитати.', 'Зберегти цитату') if lang == 'uk'
                         else ('Choose the research topic for this quotation.', 'Save quotation'))
    assert args[3] == (['Історія {x} (бібліотека a; тема one)', 'Історія {x} (бібліотека a; тема two)'] if lang == 'uk'
                       else ['Історія {x} (library a; topic one)', 'Історія {x} (library a; topic two)'])
    chooser.SetName.assert_called_once_with('Зберегти цитату' if lang == 'uk' else 'Save quotation')
    chooser.Destroy.assert_called_once()
    library.save_hit.assert_not_called()
    if modal == 1 and type(selection) is int and selection == 1:
        assert frame.run_job.call_args.args[0] == ('Збереження перевіреної цитати' if lang == 'uk' else 'Saving verified quotation')
        frame.run_job.call_args.args[1]()
        library.save_hit.assert_called_once_with('a', 'two', 'h', 'r', authorized_topic=None,
                                                 cancelled=frame.cancel_event.is_set)
        frame.run_job.call_args.args[2]('saved-evidence')
        panel.status.ChangeValue.assert_called_once_with(
            'Цитату збережено. Відкрийте її тему, щоб додати дослідницькі нотатки.' if lang == 'uk'
            else 'Quotation saved. Open its topic to add research notes.')
        panel.status.SetFocus.assert_called_once()
    else:
        frame.run_job.assert_not_called()
        if modal == 1:
            prefix = 'Цитату не збережено: ' if lang == 'uk' else 'Quotation not saved: '
            assert panel.status.ChangeValue.call_args.args[0].startswith(prefix)
            panel.status.SetFocus.assert_called_once()
        else:
            panel.status.ChangeValue.assert_not_called()

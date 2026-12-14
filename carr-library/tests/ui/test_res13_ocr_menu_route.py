"""Run the actual menu method without importing the wx desktop at collection."""
import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.ui import ocr_model_manager


def _method():
    path = Path(importlib.util.find_spec('carr_library.ui.desktop_app').origin)
    source = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    cls = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame')
    fn = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'ocr_language_models')
    scope = {'__package__': 'carr_library.ui'}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), scope)
    return scope[fn.name]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('working', [False, True])
@pytest.mark.parametrize('busy', [False, True])
@pytest.mark.parametrize('closing', [False, True])
def test_ocr_menu_cannot_bypass_operation_or_shutdown(monkeypatch, language, working, busy, closing):
    show = Mock()
    monkeypatch.setattr(ocr_model_manager, 'show_ocr_model_manager', show)
    frame = SimpleNamespace(working=working, busy=busy, _closing=closing,
                            ui_language=language, report=Mock())
    _method()(frame, object())
    if closing:
        frame.report.assert_not_called()
        show.assert_not_called()
    elif working or busy:
        expected = ('Дочекайтеся завершення поточної операції або скасуйте її, перш ніж змінювати моделі OCR.'
                    if language == 'uk' else 'Wait for the current operation or cancel it before changing OCR models.')
        frame.report.assert_called_once_with(expected)
        show.assert_not_called()
    else:
        frame.report.assert_not_called()
        show.assert_called_once_with(frame)

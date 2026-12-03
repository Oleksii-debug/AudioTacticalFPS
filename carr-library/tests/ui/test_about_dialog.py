"""Headless handler contracts; actual native controls run in the Windows probe."""
import importlib.util
from pathlib import Path
from string import Formatter
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.component_notices import NoticeCatalog, NoticeDocument
from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.fixture
def ui(monkeypatch):
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/about_dialog.py'
    spec = importlib.util.spec_from_file_location('carr_library.ui._about_handler_test', source)
    module = importlib.util.module_from_spec(spec)
    wx = SimpleNamespace(Dialog=object, Window=SimpleNamespace(FindFocus=Mock(return_value=None)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    spec.loader.exec_module(module)
    return module


def host(language='uk'):
    return SimpleNamespace(ui_language=language, library=object(), cancel_event=Event(),
                           _closing=False, run_job=Mock(), report=Mock())


def test_notice_selection_displays_original_text_even_when_it_matches_a_ui_caption(ui):
    original = 'About and component licenses\nClose {version} & Україна'
    catalog = NoticeCatalog('1.0', 'a' * 40, (
        NoticeDocument('notices/LICENSE', 'first', 'b' * 64),
        NoticeDocument('notices/друга.txt', original, 'c' * 64)))
    dialog = object.__new__(ui.AboutDialog)
    dialog.catalog = catalog
    dialog.documents = SimpleNamespace(GetSelection=lambda: 1)
    dialog.text = Mock()
    dialog.select_document()
    dialog.text.SetValue.assert_called_once_with(original)
    dialog.text.SetInsertionPoint.assert_called_once_with(0)
    dialog.documents.GetSelection = lambda: -1
    dialog.select_document()
    dialog.text.SetValue.assert_called_once_with(original)


def test_about_reads_off_thread_and_restores_the_original_focus(ui, monkeypatch):
    frame = host()
    focus = Mock()
    ui.wx.Window.FindFocus.return_value = focus
    catalog = NoticeCatalog('1.0', None, ())
    read = Mock(return_value=catalog)
    dialog = Mock()
    dialog.__enter__ = Mock(return_value=dialog)
    dialog.__exit__ = Mock()
    create = Mock(return_value=dialog)
    monkeypatch.setattr(ui, 'read_notices', read)
    monkeypatch.setattr(ui, 'AboutDialog', create)
    ui.show_about(frame)
    title, operation = frame.run_job.call_args.args
    assert title == 'Читання повідомлень компонентів комплекту'
    read.assert_not_called()
    assert operation() is catalog
    assert not read.call_args.kwargs['cancelled']()
    frame.cancel_event.set()
    assert read.call_args.kwargs['cancelled']()
    frame.run_job.call_args.kwargs['done'](catalog)
    create.assert_called_once_with(frame, catalog)
    dialog.ShowModal.assert_called_once_with()
    focus.SetFocus.assert_called_once_with()


@pytest.mark.parametrize('change', ['closing', 'library'])
def test_late_about_completion_does_not_open_in_a_replaced_or_closed_workspace(ui, monkeypatch, change):
    frame, create = host(), Mock()
    monkeypatch.setattr(ui, 'AboutDialog', create)
    ui.show_about(frame)
    if change == 'closing':
        frame._closing = True
    else:
        frame.library = object()
    frame.run_job.call_args.kwargs['done'](NoticeCatalog('1.0', None, ()))
    create.assert_not_called()


def test_about_failure_is_localized_without_exposing_private_paths(ui):
    frame = host()
    ui.show_about(frame)
    frame.run_job.call_args.kwargs['failed'](OSError('secret /private/client/license.txt'))
    frame.report.assert_called_once_with(
        'Не вдалося прочитати повідомлення компонентів комплекту. Перевірте встановлену програму й повторіть спробу.')


def test_about_locale_preserves_template_fields_and_canonical_values(ui):
    fields = lambda value: [(name, spec, conv) for _, name, spec, conv in Formatter().parse(value)
                            if name is not None]
    for english, ukrainian in ui._UK.items():
        assert fields(english) == fields(ukrainian)
        assert dialog_translator(host('en'), ui._UK)(english) == english
    assert dialog_translator(host(), ui._UK)('Source commit: {commit}', commit='a' * 40) == 'Ревізія коду: ' + 'a' * 40

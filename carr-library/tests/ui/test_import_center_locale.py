"""Import Center chrome, actual saved batches and literal document identities."""
from copy import deepcopy
import sys
from threading import Event
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config
from carr_library.ui.import_center import batch_report, batch_summary, show_import_center
from carr_library.ui.import_center_labels import IMPORT_UK
from carr_library.ui.ocr_options import config_summary
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui.test_import_center import center, complete
from tests.ui.test_remaining_dialog_locale import native_double, preceding_label


@pytest.mark.parametrize('language,title,collection_name,status_name', [
    ('en', 'Import Center', 'Destination for new plans', 'Import Center status'),
    ('uk', 'Центр імпорту', 'Куди імпортувати за новими планами', 'Стан центру імпорту'),
])
def test_complete_native_constructor_keeps_real_saved_batch_and_source_unchanged(
        tmp_path, monkeypatch, language, title, collection_name, status_name):
    wx = native_double()
    base = wx.TextCtrl.__mro__[1]
    base.Wrap = lambda self, *args: None
    base.Layout = lambda self: None
    base.AddGrowableCol = lambda self, *args: None
    base.SetupScrolling = lambda self, **kwargs: None
    wx.FlexGridSizer = wx.GridSizer
    wx.ALIGN_CENTER_VERTICAL = 1 << 29

    class SpinCtrl(base):
        kind = 'SpinCtrl'
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.value = kwargs['initial']

    wx.SpinCtrl = SpinCtrl
    monkeypatch.setitem(sys.modules, 'wx', wx)
    lib = ModuleType('wx.lib')
    panel = ModuleType('wx.lib.scrolledpanel')
    panel.ScrolledPanel = wx.ScrolledWindow
    monkeypatch.setitem(sys.modules, 'wx.lib', lib)
    monkeypatch.setitem(sys.modules, 'wx.lib.scrolledpanel', panel)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Перевірка')
    collection = app.create_collection(workspace, 'Назва {name} & exact')
    source = tmp_path / 'Джерело {filename} & exact.txt'
    original = 'Незмінний {source} & text.\r\nNext.'.encode('utf-8')
    source.write_bytes(original)
    planned = app.plan_import_batch(workspace, (str(source),), collections=(collection,))
    frame = SimpleNamespace(library=app, ui_language=language, working=False,
                            cancel_event=Event(), book=None)
    views = []

    def inspect(view):
        views.append(view)
        assert view.title == title and view.collection.name == collection_name
        assert view.status.name == status_name
        assert view.collection_ids == [None, collection]
        assert 'Назва {name} & exact' in view.collection.items[1]
        assert source.name in view.rows.items[0] and source.name in view.details.value
        for field in (view.collection, view.languages, view.details, view.status):
            preceding_label(field)
        for field in (view.languages, view.details, view.status):
            assert field.style & wx.TE_MULTILINE and field.style & wx.TE_READONLY
        assert all(control.name and '&' not in control.name
                   for control in wx.created if control.kind == 'Button')
        assert view.batch == app.import_batch(workspace, planned['batch_id'])
        before = view.status.value
        frame.ui_language = 'uk' if language == 'en' else 'en'
        view.refresh()
        assert view.status.value == before
        assert view.batch['rows'][0]['state'] == 'queued'
        return wx.ID_CANCEL

    monkeypatch.setattr(wx.Dialog, 'ShowModal', inspect)
    show_import_center(frame, workspace)
    assert len(views) == 1 and views[0].destroyed and views[0].closed
    assert app.import_batch(workspace, planned['batch_id']) == planned
    assert source.read_bytes() == original


def test_ukrainian_batch_reports_keep_literal_filenames_ids_and_messages(center):
    center.frame.ui_language = 'uk'
    row = center.saved['first']['rows'][0]
    row['file'] = 'Файл {name} & source.txt'
    row['message'] = 'Opaque {diagnostic} & exact'
    saved = deepcopy(center.saved['first'])
    center.refresh()
    assert 'у черзі' in center.status.value
    assert row['file'] in center.rows.items[0] and row['file'] in center.details.value
    assert 'Файл: ' in center.details.value and row['message'] in center.details.value
    report = batch_report(saved, tr=center._t)
    assert report.startswith('Звіт про імпорт\n')
    assert row['file'] in report and row['message'] in report
    assert center.saved['first'] == saved
    center.report('Opaque {error} & unknown')
    assert center.status.value == 'Opaque {error} & unknown'


def test_ukrainian_deferred_plan_uses_original_collection_config_and_scoped_completion(center):
    center.frame.ui_language = 'uk'
    center.plan(('/Нова {folder} & exact',))
    assert center.frame.run_job.call_args.args[0] == 'Перевірка файлів і дублікатів'
    center.jobs[-1].operation()
    args, kwargs = center.library.plan_import_batch.call_args
    assert args == ('library', ('/Нова {folder} & exact',))
    assert kwargs['collections'] == ('selected-collection',)
    assert kwargs['config'] == Config(languages='eng+ukr+slk')
    complete(center, center.jobs[-1], center.saved['first'])
    assert center.status.value.startswith('План збережено. ')
    assert 'Імпортувати файли з черги' in center.status.value
    assert not center.busy and not center.cancel.enabled


def test_ukrainian_ocr_summary_preserves_model_codes_and_config():
    tr = dialog_translator(SimpleNamespace(ui_language='uk'), IMPORT_UK)
    config = Config(languages='eng+ukr', orientation=True, model_profile='best', rotation_clockwise=90)
    original = deepcopy(config)
    message = config_summary(config, tr=tr)
    assert 'Англійська [eng], Українська [ukr]' in message
    assert 'керовані моделі Best' in message and '90 градусів' in message
    assert 'перевірку орієнтації ввімкнено' in message
    assert config == original

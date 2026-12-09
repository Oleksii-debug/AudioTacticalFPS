"""Synthetic modal ownership tests; not native keyboard or NVDA evidence."""
import importlib.util
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest


@pytest.fixture
def ui(monkeypatch):
    root = Path(os.environ.get('RES13_METADATA_SOURCE_ROOT',
        Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'))
    wx = ModuleType('wx')
    wx.Dialog = object
    wx.ID_OK, wx.ID_CANCEL = 1, 2
    monkeypatch.setitem(sys.modules, 'wx', wx)
    for name in ('carr_library', 'carr_library.ui'):
        pkg = ModuleType(name)
        pkg.__path__ = [str(root)] if name.endswith('.ui') else []
        monkeypatch.setitem(sys.modules, name, pkg)
    for stem in ('studio_dialog_language', 'catalog_metadata_dialog'):
        name = 'carr_library.ui.' + stem
        spec = importlib.util.spec_from_file_location(name, root / (stem + '.py'))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
    return module, wx


class Control:
    def __init__(self):
        self.focuses = 0
        self.values = []

    def SetFocus(self): self.focuses += 1
    def SetValue(self, value): self.values.append(value)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('outcome', ['save', 'cancel'])
@pytest.mark.parametrize('change', ['same', 'edition', 'collection', 'target', 'tab',
    'page', 'closing', 'dead', 'workspace', 'library'])
def test_modal_return_does_not_replace_current_context(ui, monkeypatch, language, outcome, change):
    module, wx = ui
    original = ('all', 'target', 'edition-1')
    current = {'title': 'Original'}
    refreshes, writes, reports, destroyed = [], [], [], []
    panel = NS(workspace='w', ready=True, selected=original,
        books=Control(), status=Control())
    panel._selection = lambda: panel.selected
    def refresh(*, selection):
        refreshes.append(selection)
        panel.selected = selection
        return True
    panel.refresh = refresh
    book = NS(page=panel, tab=1)
    book.GetPage = lambda index: book.page
    book.GetSelection = lambda: book.tab
    def write(workspace, identity, **values):
        writes.append((workspace, identity, values))
    library = NS(edition_metadata=lambda workspace, identity: current, update_metadata=write)
    frame = NS(working=False, busy=False, _closing=False, book=book, library=library,
        ui_language=language, executor=object(), workspace='w', report=reports.append)
    frame._workspace = lambda: frame.workspace
    class Modal:
        def __init__(self, parent, metadata, *, save, executor):
            assert metadata is current
            self.save = save
        def ShowModal(self):
            if outcome == 'save':
                self.save(title='Changed')
            if change == 'edition': panel.selected = ('all', 'target', 'edition-2')
            elif change == 'collection': panel.selected = ('other', 'target', 'edition-1')
            elif change == 'target': panel.selected = ('all', 'other', 'edition-1')
            elif change == 'tab': book.tab = 0
            elif change == 'page': book.page = object()
            elif change == 'closing': frame._closing = True
            elif change == 'dead':
                def gone(): raise RuntimeError('destroyed control')
                panel._selection = gone
            elif change == 'workspace': frame.workspace = 'other'
            elif change == 'library': frame.library = object()
            return wx.ID_OK if outcome == 'save' else wx.ID_CANCEL
        def Destroy(self): destroyed.append(True)
    monkeypatch.setattr(module, 'MetadataDialog', Modal)
    module.edit_selected_book(frame)
    assert destroyed == [True]
    if outcome == 'save':
        assert writes == [('w', 'edition-1', {'expected_metadata': current, 'title': 'Changed'})]
    else:
        assert writes == []
    if change == 'same':
        assert refreshes == ([original] if outcome == 'save' else [])
        assert panel.status.focuses == (outcome == 'save')
        assert panel.books.focuses == (outcome == 'cancel')
        assert reports == []
    else:
        assert refreshes == []
        assert panel.status.focuses == panel.books.focuses == 0
        assert panel.status.values == []
        if outcome == 'save':
            expected = ('Метадані книжки збережено в початковій бібліотеці. Поточне представлення змінилося.'
                if language == 'uk' else 'Book metadata saved in the original library. The current view changed.')
            assert reports == [expected]
        else:
            assert reports == []

"""Headless handler regressions; native wx and NVDA are separate acceptance."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui.search_model import Hit, SearchModel
from carr_library.ui.search_result_notices import edition_display, factual_support_notice, source_verification_notice


@pytest.fixture
def panel():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/search_panel.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SearchPanel')
    clip = Mock()
    clip.Open.return_value = clip.SetData.return_value = clip.Flush.return_value = True
    wx = SimpleNamespace(Panel=object, TheClipboard=clip, TextDataObject=lambda value: value)
    env = {'wx': wx, 'SearchModel': SearchModel}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), 'exec'), env)
    p = object.__new__(env['SearchPanel'])
    p.model = SearchModel()
    p.model.set_workspace('library')
    h = Hit('library', 'ref', 'revision', 'Title A', 'Автор Б', 'Edition C',
            'Printed page unknown; physical 2', 'Точний текст\n“quote”', 'Citation token')
    p.model.replace('library', [h])
    p.verified_copy_service = Mock(side_effect=lambda w, ref, rev, field: getattr(h, field))
    p.grid, p.details, p.status = Mock(), Mock(), Mock()
    p.grid.selected_rows.return_value = [0]
    return p, h, clip


def test_readable_details_preserve_source_metadata_and_quote(panel):
    p, h, _ = panel
    p.on_selection(Mock())
    assert p.details.ChangeValue.call_args.args[0] == (
        source_verification_notice(None) + '\n' + factual_support_notice() + '\n\n' +
        f'Title: {h.title}\nAuthor: {h.author}\nEdition: {h.edition}\nPage: {h.page}'
        f'\nCitation: {h.citation}\n\nQuotation:\n{h.quote}')


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown', None])
def test_details_localize_only_headings_and_keep_exact_copy_payload(panel, language):
    from dataclasses import replace
    p, h, clip = panel
    h = replace(h, title='Title', author='Author', edition='Edition', page='Page',
                citation='Citation', quote='Quotation\r\nЦитата & source',
                reason='Retrieval information')
    p.model.replace('library', [h])
    p.verified_copy_service = Mock(side_effect=lambda w, ref, rev, field: getattr(h, field))
    p.frame = SimpleNamespace(ui_language=language)
    event = Mock()
    p.on_selection(event)
    labels = (('Назва', 'Автор', 'Видання', 'Сторінка', 'Бібліографічне посилання',
               'Цитата', 'Відомості про пошук') if language == 'uk' else
              ('Title', 'Author', 'Edition', 'Page', 'Citation', 'Quotation',
               'Retrieval information'))
    assert p.details.ChangeValue.call_args.args[0] == (
        source_verification_notice(None, language) + '\n' + factual_support_notice(language) + '\n\n' +
        f'{labels[0]}: {h.title}\n{labels[1]}: {h.author}\n{labels[2]}: {h.edition}\n{labels[3]}: {h.page}'
        f'\n{labels[4]}: {h.citation}\n\n{labels[5]}:\n{h.quote}\n\n{labels[6]}:\n{h.reason}')
    p.details.SetInsertionPoint.assert_called_once_with(0)
    p.grid.focus_row.assert_not_called()
    event.Skip.assert_called_once_with()
    for field in ('quote', 'citation'):
        clip.reset_mock()
        p.copy(field)
        p.verified_copy_service.assert_called_with(h.workspace, h.ref, h.revision, field)
        clip.SetData.assert_called_once_with(getattr(h, field))
    assert p.model.hit(0) is h


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown', None])
def test_desktop_constructor_passes_frame_locale_to_grid_model(monkeypatch, language):
    """Execute all three real constructors with controlled wx widgets."""
    import sys

    class Panel:
        def __init__(self, parent):
            self.parent = parent

        def SetSizer(self, sizer):
            self.sizer = sizer

        def GetSizer(self):
            return self.sizer

    flags = ('VERTICAL HORIZONTAL ALL EXPAND TE_PROCESS_ENTER TE_MULTILINE TE_READONLY '
             'EVT_BUTTON EVT_TEXT_ENTER EVT_TEXT EVT_CHOICE').split()
    wx = SimpleNamespace(Panel=Panel, **{name: 0 for name in flags})
    for name in ('BoxSizer', 'FlexGridSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button'):
        setattr(wx, name, Mock(side_effect=lambda *args, **kwargs: Mock()))
    wx.dataview = SimpleNamespace(EVT_DATAVIEW_SELECTION_CHANGED=0, EVT_DATAVIEW_ITEM_ACTIVATED=0)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setitem(sys.modules, 'wx.dataview', wx.dataview)
    grid = Mock(side_effect=lambda *args, **kwargs: Mock())
    env = {'wx': wx, 'SearchModel': SearchModel, 'AccessibleGrid': grid, 'Hit': Hit}
    root = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    for filename, name in (('search_panel.py', 'SearchPanel'),
                           ('paged_search_panel.py', 'PagedSearchPanel'),
                           ('desktop_app.py', 'DesktopSearchPanel')):
        source = root / filename
        tree = ast.parse(source.read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), 'exec'), env)
    frame = SimpleNamespace(library=SimpleNamespace(collections=Mock(return_value=())))
    if language is not None:
        frame.ui_language = language
    services = SimpleNamespace(workspace='library', topic=None, search=Mock(),
                               load_context=Mock(), verified_copy=Mock())
    p = env['DesktopSearchPanel'](object(), frame, services)
    model = grid.call_args.args[1]
    assert p.frame is frame and model is p.model
    assert [c.label for c in model.columns()] == (
        ['Назва', 'Автор', 'Видання', 'Сторінка', 'Цитата'] if language == 'uk'
        else ['Title', 'Author', 'Edition', 'Page', 'Quotation'])
    assert model.column_names() == ['title', 'author', 'edition', 'page', 'quote']


def test_selection_loss_clears_details(panel):
    p, _, _ = panel
    p.grid.selected_rows.return_value = []
    p.on_selection(Mock())
    p.details.ChangeValue.assert_called_once_with('')


@pytest.mark.parametrize('field', ['quote', 'citation'])
@pytest.mark.parametrize('persisted', [True, False])
def test_clipboard_status_and_exact_payload(panel, field, persisted):
    p, h, clip = panel
    clip.Flush.return_value = persisted
    p.copy(field)
    clip.SetData.assert_called_once_with(getattr(h, field))
    clip.Close.assert_called_once()
    p.status.SetFocus.assert_called_once()
    message = p.status.ChangeValue.call_args.args[0]
    if persisted:
        assert message == 'Copied ' + field
    else:
        assert 'after exit' in message and message != 'Copied ' + field


def test_flush_exception_closes_clipboard(panel):
    p, _, clip = panel
    clip.Flush.side_effect = RuntimeError('flush failed')
    p.on_quote(None)
    clip.Close.assert_called_once()
    assert 'failed' in p.status.ChangeValue.call_args.args[0].lower()


def test_search_details_without_selection_event_and_repeated_search(panel):
    from dataclasses import replace
    p, h, _ = panel
    p.query, p.retrieval, p.result_mode = Mock(), Mock(), Mock()
    p.query.GetValue.return_value = 'quote'
    p.retrieval.GetSelection.return_value = p.result_mode.GetSelection.return_value = 0
    other = replace(h, title='Different title', quote='Новий текст', ref='other')
    p.search_service = Mock(side_effect=[[h], [other], []])
    # select_rows/focus_row are mocks: no wx selection event is emitted.
    for expected in (h, other):
        p.on_search(None)
        details = p.details.ChangeValue.call_args.args[0]
        for value in (expected.title, expected.author, expected.edition, expected.page,
                      expected.citation, expected.quote):
            assert value in details
        p.grid.focus_row.assert_called_with(0)
    p.on_search(None)
    assert p.details.ChangeValue.call_args.args[0] == ''
    p.status.SetFocus.assert_called_once()


def test_more_return_refreshes_details_without_selection_event(panel, monkeypatch):
    p, h, _ = panel
    wx = p.on_more.__func__.__globals__['wx']
    dialog, reader = Mock(), Mock()
    for name, value in dict(Dialog=Mock(return_value=dialog), TextCtrl=Mock(return_value=reader),
                            BoxSizer=Mock(), Button=Mock(), VERTICAL=1, TE_READONLY=2,
                            TE_MULTILINE=4, EXPAND=8, ALL=16, ID_CANCEL=32).items():
        monkeypatch.setattr(wx, name, value, raising=False)
    p.more_service = Mock(return_value='Original context: ' + h.quote)
    dialog.ShowModal.side_effect = lambda: p.details.ChangeValue('')
    p.on_more(None)
    p.grid.select_rows.assert_called_once_with([0])
    p.grid.focus_row.assert_called_once_with(0)
    assert h.quote in p.details.ChangeValue.call_args.args[0]
    assert h.citation in p.details.ChangeValue.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('verified', [True, False, None])
def test_search_details_distinguish_integrity_from_factual_support(panel, language, verified):
    from dataclasses import replace
    p, h, _ = panel
    h = replace(h, verified=verified, reason='Semantic model unavailable; using lexical thematic search.')
    p.model.replace('library', [h])
    p.frame = SimpleNamespace(ui_language=language)
    p._refresh_details()
    details = p.details.ChangeValue.call_args.args[0]
    assert details.startswith(source_verification_notice(verified, language) + '\n' +
                              factual_support_notice(language))
    assert h.quote in details and h.citation in details and h.reason in details
    assert details.index(factual_support_notice(language)) < details.index(h.quote)
    p.details.SetInsertionPoint.assert_called_once_with(0)


@pytest.mark.parametrize('language, expected', [('en', 'Unknown edition'), ('uk', 'Невідоме видання')])
@pytest.mark.parametrize('edition', ['', '  ', None])
def test_search_details_unknown_edition_keeps_citation_unchanged(panel, language, expected, edition):
    from dataclasses import replace
    p, h, clip = panel
    h = replace(h, edition=edition, verified=True)
    p.model.replace('library', [h])
    p.frame = SimpleNamespace(ui_language=language)
    p._refresh_details()
    heading = 'Видання' if language == 'uk' else 'Edition'
    assert heading + ': ' + expected in p.details.ChangeValue.call_args.args[0]
    assert h.page in p.details.ChangeValue.call_args.args[0]
    for field in ('quote', 'citation'):
        clip.reset_mock()
        p.copy(field)
        clip.SetData.assert_called_once_with(getattr(h, field))
    assert p.model.hit(0).edition == edition

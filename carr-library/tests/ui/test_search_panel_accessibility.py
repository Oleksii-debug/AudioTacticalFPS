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
            self.children = []

        def SetSizer(self, sizer):
            self.sizer = sizer

        def GetSizer(self):
            return self.sizer

    flags = ('VERTICAL HORIZONTAL ALL EXPAND TE_PROCESS_ENTER TE_MULTILINE TE_READONLY '
             'EVT_BUTTON EVT_TEXT_ENTER EVT_TEXT EVT_CHOICE').split()
    wx = SimpleNamespace(Panel=Panel, **{name: 0 for name in flags})
    def control(kind, *args, **kwargs):
        widget = Mock()
        widget.kind = kind
        widget.label = kwargs.get('label', '')
        widget.GetLabel.side_effect = lambda: widget.label
        widget.SetLabel.side_effect = lambda value: setattr(widget, 'label', value)
        widget.SetName.side_effect = lambda value: setattr(widget, 'control_name', value)
        widget.GetName.side_effect = lambda: widget.control_name
        if args and isinstance(args[0], Panel):
            siblings = args[0].children
            siblings.append(widget)

            def move(other, *, after):
                siblings.remove(widget)
                siblings.insert(siblings.index(other) + int(after), widget)

            widget.MoveBeforeInTabOrder.side_effect = lambda other: move(other, after=False)
            widget.MoveAfterInTabOrder.side_effect = lambda other: move(other, after=True)
        return widget
    for name in ('BoxSizer', 'FlexGridSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button'):
        setattr(wx, name, Mock(side_effect=lambda *a, kind=name, **kw: control(kind, *a, **kw)))
    wx.dataview = SimpleNamespace(EVT_DATAVIEW_SELECTION_CHANGED=0, EVT_DATAVIEW_ITEM_ACTIVATED=0)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setitem(sys.modules, 'wx.dataview', wx.dataview)
    grid = Mock(side_effect=lambda parent, *args, **kwargs: Mock(control=control('Grid', parent)))
    env = {'wx': wx, 'SearchModel': SearchModel, 'AccessibleGrid': grid, 'Hit': Hit}
    root = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    for filename, name in (('search_panel.py', 'SearchPanel'),
                           ('paged_search_panel.py', 'PagedSearchPanel'),
                           ('desktop_app.py', 'DesktopSearchPanel')):
        source = root / filename
        tree = ast.parse(source.read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), 'exec'), env)
    collection_name = 'All books in this library {literal} & Джерело'
    frame = SimpleNamespace(library=SimpleNamespace(collections=Mock(return_value=(('collection-id', collection_name),))))
    if language is not None:
        frame.ui_language = language
    services = SimpleNamespace(workspace='library', topic=None, search=Mock(),
                               load_context=Mock(), verified_copy=Mock())
    p = env['DesktopSearchPanel'](object(), frame, services)
    # This records actual constructor/reordering calls, not a native reader.
    # MSAA searches preceding native siblings for a field's static label.
    fields = (p.collection, *p.filters.values(), p.edition_scope, p.query,
              p.retrieval, p.result_mode, p.details, p.status)
    for widget in fields:
        index = p.children.index(widget)
        assert index > 0
        preceding = p.children[index - 1]
        assert preceding.kind == 'StaticText', ('Native label missing', widget.GetName())
        assert preceding.GetLabel() == widget.GetName(), ('Native label mismatch', widget.GetName())
    focusable = [widget for widget in p.children if widget.kind != 'StaticText']
    assert focusable[:12] == [p.collection, *p.filters.values(), p.edition_scope,
        p.clear_edition, p.query, p.advanced_builder, p.retrieval, p.result_mode, p.go]
    model = grid.call_args.args[1]
    assert p.frame is frame and model is p.model
    assert [c.label for c in model.columns()] == (
        ['Назва', 'Автор', 'Видання', 'Сторінка', 'Цитата'] if language == 'uk'
        else ['Title', 'Author', 'Edition', 'Page', 'Quotation'])
    assert model.column_names() == ['title', 'author', 'edition', 'page', 'quote']
    headings = {
        'Search words or phrase': 'Пошукові слова або фраза',
        'Search mode': 'Режим пошуку', 'Result mode': 'Подання результатів',
        'Selected result details': 'Відомості про вибраний результат',
        'Search status': 'Стан пошуку',
    }
    assert set(p.field_labels) == set(headings)
    for key, control in (('Search words or phrase', p.query), ('Search mode', p.retrieval),
                         ('Result mode', p.result_mode), ('Selected result details', p.details),
                         ('Search status', p.status)):
        assert control.GetName() == (headings[key] if language == 'uk' else key)
    assert [call.kwargs['label'] for call in wx.StaticText.call_args_list[:5]] == (
        list(headings.values()) if language == 'uk' else list(headings))
    assert [call.kwargs['choices'] for call in wx.Choice.call_args_list[:2]] == (
        [['Дослівний', 'Тематичний'], ['Короткі цитати', 'Тематичні уривки']] if language == 'uk'
        else [['Literal', 'Thematic'], ['Short quotations', 'Thematic excerpts']])
    assert grid.call_args.kwargs['label'] == ('Результати пошуку' if language == 'uk' else 'Search results')
    p.go.SetName.assert_called_once_with('Шукати' if language == 'uk' else 'Search')
    expected_buttons = (['Шукати (&E)', 'Докладніше (&M)', 'Копіювати цитату (&Q)',
                         'Копіювати бібліографічне посилання (&C)'] if language == 'uk' else
                        ['S&earch', '&More', 'Copy &quote', 'Copy &citation'])
    assert [call.kwargs['label'] for call in wx.Button.call_args_list[:4]] == expected_buttons
    assert p.collection_ids == [None, 'collection-id']
    p.collection.Append.assert_called_once_with(('Колекція: ' if language == 'uk' else 'Collection: ') + collection_name)
    p.collection.SetName.assert_called_once_with('Колекція для пошуку' if language == 'uk' else 'Search collection')
    p.retrieval.SetItems.assert_called_once_with(
        ['Точна фраза', 'Ціле слово', 'Усі слова на одній сторінці', 'Тематичний (локальні ключові слова)',
         'Семантичний (локальна модель)', 'Розширений (AND, OR, NOT, NEAR)'] if language == 'uk' else
        ['Exact phrase', 'Whole word', 'All words on one page', 'Thematic (local keywords)',
         'Semantic (local model)', 'Advanced (AND, OR, NOT, NEAR)'])
    assert p.MODES == ('phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced')
    for key, english, ukrainian in (('author', 'Author contains', 'Автор містить'),
                                   ('title', 'Title contains', 'Назва містить'),
                                   ('language', 'Language code', 'Код мови'), ('edition', 'Edition', 'Видання')):
        p.filters[key].SetName.assert_called_once_with(ukrainian if language == 'uk' else english)
    assert [call.kwargs['label'] for call in wx.Button.call_args_list[4:]] == (
        ['Зняти обмеження за вибраним виданням', 'Створити розширений запит (&A)', 'Зберегти вибрану цитату в темі (&T)',
         'Записати незалежну перевірку вибраної сторінки PDF', 'Відкрити файл оригінального джерела (&O)',
         'Попередня сторінка пошуку', 'Наступна сторінка пошуку'] if language == 'uk' else
        ['Clear selected edition', 'Build &advanced query', 'Save selected quotation to &topic',
         'Record independent review of selected PDF page', 'Open &original source file',
         'Previous search page', 'Next search page'])
    p.advanced_builder.SetName.assert_called_once_with('Створити розширений запит' if language == 'uk' else 'Build advanced query')


def test_selection_loss_clears_details(panel):
    p, _, _ = panel
    p.grid.selected_rows.return_value = []
    p.on_selection(Mock())
    p.details.ChangeValue.assert_called_once_with('')


@pytest.mark.parametrize('field', ['quote', 'citation'])
@pytest.mark.parametrize('persisted', [True, False])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_clipboard_status_and_exact_payload(panel, field, persisted, language):
    p, h, clip = panel
    p.frame = SimpleNamespace(ui_language=language)
    clip.Flush.return_value = persisted
    p.copy(field)
    clip.SetData.assert_called_once_with(getattr(h, field))
    clip.Close.assert_called_once()
    p.status.SetFocus.assert_called_once()
    message = p.status.ChangeValue.call_args.args[0]
    if language == 'uk':
        expected = 'Цитату скопійовано' if field == 'quote' else 'Бібліографічне посилання скопійовано'
        if not persisted:
            expected += '; доступність після виходу не підтверджено. Вставте перед закриттям.'
        assert message == expected
    elif persisted:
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


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_more_return_refreshes_details_without_selection_event(panel, monkeypatch, language):
    p, h, _ = panel
    p.frame = SimpleNamespace(ui_language=language)
    wx = p.on_more.__func__.__globals__['wx']
    dialog, reader = Mock(), Mock()
    created = []
    def make_caption(*args, **kwargs):
        created.append('caption')
        return Mock()
    def make_reader(*args, **kwargs):
        created.append('reader')
        return reader
    for name, value in dict(Dialog=Mock(return_value=dialog),
                            StaticText=Mock(side_effect=make_caption), TextCtrl=Mock(side_effect=make_reader),
                            BoxSizer=Mock(), Button=Mock(), VERTICAL=1, TE_READONLY=2,
                            TE_MULTILINE=4, EXPAND=8, ALL=16, ID_CANCEL=32).items():
        monkeypatch.setattr(wx, name, value, raising=False)
    context = 'Original source context {literal} & Джерело\n' + h.quote
    p.more_service = Mock(return_value=context)
    dialog.ShowModal.side_effect = lambda: p.details.ChangeValue('')
    p.on_more(None)
    p.grid.select_rows.assert_called_once_with([0])
    p.grid.focus_row.assert_called_once_with(0)
    assert h.quote in p.details.ChangeValue.call_args.args[0]
    assert h.citation in p.details.ChangeValue.call_args.args[0]
    p.more_service.assert_called_once_with(h.workspace, h.ref, h.revision)
    expected_title = 'Контекст оригінального джерела' if language == 'uk' else 'Original source context'
    assert wx.Dialog.call_args.kwargs['title'] == expected_title
    assert created == ['caption', 'reader']
    wx.StaticText.assert_called_once_with(dialog, label=expected_title)
    reader.SetName.assert_called_once_with(expected_title)
    assert wx.TextCtrl.call_args.kwargs['value'] == h.citation + '\n\n' + context
    assert wx.Button.call_args.args[1:] == (wx.ID_CANCEL, 'Назад (&B)' if language == 'uk' else '&Back')
    wx.Button.return_value.SetName.assert_called_once_with('Назад' if language == 'uk' else 'Back')
    dialog.Destroy.assert_called_once_with()


@pytest.mark.parametrize('language', ['en', 'uk', 'unsupported', None])
def test_workspace_status_uses_locale_without_changing_scope(panel, language):
    p, _, _ = panel
    p.frame = SimpleNamespace(ui_language=language)
    p.go = Mock()
    for scope, english, ukrainian in (
        ('library', 'Ready to search', 'Можна починати пошук'),
        (None, 'Select a library first', 'Спочатку виберіть бібліотеку'),
    ):
        p.set_workspace(scope)
        assert p.model.workspace == scope and p.model.row_count() == 0
        p.go.Enable.assert_called_with(bool(scope))
        p.status.ChangeValue.assert_called_with(ukrainian if language == 'uk' else english)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('retrieval', [0, 1])
@pytest.mark.parametrize('presentation', [0, 1])
def test_search_locale_keeps_query_and_machine_mode_tokens(panel, language, retrieval, presentation):
    p, hit, _ = panel
    p.frame = SimpleNamespace(ui_language=language)
    p.query, p.retrieval, p.result_mode = Mock(), Mock(), Mock()
    literal = 'Query {literal} & Джерело'
    p.query.GetValue.return_value = '  ' + literal + '  '
    p.retrieval.GetSelection.return_value = retrieval
    p.result_mode.GetSelection.return_value = presentation
    p.search_service = Mock(return_value=[hit])
    p.on_search(None)
    p.search_service.assert_called_once_with('library', literal, ('literal', 'thematic')[retrieval],
                                            ('short', 'thematic')[presentation], 100)
    assert p.model.hit(0) is hit
    p.grid.focus_row.assert_called_once_with(0)
    p.status.ChangeValue.assert_called_with('Результатів: 1' if language == 'uk' else '1 results')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('case, english, ukrainian', [
    ('query', 'Select a library and enter a query', 'Виберіть бібліотеку та введіть запит'),
    ('failed', 'Search failed. No results retained.', 'Пошук не вдався. Результати не збережено.'),
    ('empty', 'No results. Import books or change the query.', 'Результатів немає. Імпортуйте книжки або змініть запит.'),
    ('context', 'Context unavailable or selection invalid', 'Контекст недоступний або вибір некоректний'),
    ('source', 'Source verification failed. Search again or reopen the source. Nothing copied.',
     'Перевірка джерела не вдалася. Повторіть пошук або відкрийте джерело знову. Нічого не скопійовано.'),
    ('clipboard', 'Copy failed. Select one result and retry.', 'Не вдалося скопіювати. Виберіть один результат і повторіть.'),
], ids=['query', 'failed', 'empty', 'context', 'source', 'clipboard'])
def test_fixed_status_translates_after_the_intended_handler_path(panel, language, case, english, ukrainian):
    p, hit, clip = panel
    p.frame = SimpleNamespace(ui_language=language)
    p.query, p.retrieval, p.result_mode = Mock(), Mock(), Mock()
    p.query.GetValue.return_value = '' if case == 'query' else 'literal'
    p.retrieval.GetSelection.return_value = p.result_mode.GetSelection.return_value = 0
    p.search_service = Mock(return_value=[])
    if case in ('query', 'failed', 'empty'):
        if case == 'failed':
            p.search_service.side_effect = ValueError('Synthetic source failure')
        p.on_search(None)
        if case == 'query':
            p.search_service.assert_not_called()
            p.query.SetFocus.assert_called_once_with()
        else:
            p.search_service.assert_called_once_with('library', 'literal', 'literal', 'short', 100)
    elif case == 'context':
        p.more_service = Mock(side_effect=ValueError('Synthetic context failure'))
        p.on_more(None)
        p.more_service.assert_called_once_with(hit.workspace, hit.ref, hit.revision)
    else:
        if case == 'source':
            p.verified_copy_service.side_effect = ValueError('Synthetic changed source')
        else:
            clip.Open.return_value = False
        p.copy('quote')
        p.verified_copy_service.assert_called_once_with(hit.workspace, hit.ref, hit.revision, 'quote')
        clip.SetData.assert_not_called()
    p.status.ChangeValue.assert_called_with(ukrainian if language == 'uk' else english)
    if case != 'query':
        p.status.SetFocus.assert_called_once_with()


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

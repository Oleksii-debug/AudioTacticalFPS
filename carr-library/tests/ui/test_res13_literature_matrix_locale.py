"""RES-13: translated presentation must not change research data or exact scope."""
from types import SimpleNamespace
import pytest

from carr_library.ui.literature_matrix import (
    _UK, comparison_tags, evidence_text, theme_summary, visible_sources,
)
from carr_library.ui.studio_dialog_language import dialog_translator


def translator(language):
    return dialog_translator(SimpleNamespace(ui_language=language), _UK)


@pytest.fixture
def sample():
    row = SimpleNamespace(topic_id='root', topic_name='Тема {literal}', evidence_id='evidence-1',
        tags=('All themes', 'Мітка {name}'), note='Note {literal}\r\nПримітка',
        quotes=('Quote {number}\r\nЦитата', 'Another exact quote'),
        citations=('Citation {identity}', 'Second citation'))
    source = SimpleNamespace(title='Unknown title', author='Unknown author',
        edition='unknown', volume='2', edition_id='edition-1', revision_id='rev-1',
        evidence=(row,))
    return source, row


@pytest.mark.parametrize('language,caption', [('en', 'Exact quotation:'), ('uk', 'Точна цитата:')])
def test_exact_data_preserved(sample, language, caption):
    source, row = sample
    output = evidence_text(source, row, tr=translator(language))
    assert output.count(caption) == 2
    for value in (source.title, source.author, source.edition, row.topic_name, row.note,
                  *row.tags, *row.quotes, *row.citations, source.edition_id,
                  source.revision_id, row.evidence_id):
        assert value in output


@pytest.mark.parametrize('language,all_label,missing_label', [
    ('en', 'All themes', 'Tag: Missing {tag} (no current matches)'),
    ('uk', 'Усі теми', 'Мітка: Missing {tag} (немає поточних збігів)'),
])
def test_missing_tag_identity_preserved(language, all_label, missing_label):
    matrix = SimpleNamespace(themes=('All themes', 'Мітка {name}'))
    names, labels = comparison_tags(matrix, 'Missing {tag}', tr=translator(language))
    assert names == (None, 'All themes', 'Мітка {name}', 'Missing {tag}')
    assert labels[0] == all_label
    assert labels[-1] == missing_label
    assert labels[0] != labels[1]


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_scope_and_theme_counts(sample, language):
    source, row = sample
    matrix = SimpleNamespace(topic_id='root', sources=(source,))
    assert visible_sources(matrix, tag_filter='missing') == ()
    assert visible_sources(matrix, tag_filter='All themes') == ((source, (row,)),)
    summary = theme_summary(visible_sources(matrix), tr=translator(language))
    assert 'All themes:' in summary
    assert 'Мітка {name}:' in summary
    assert ('версій джерел: 1' if language == 'uk' else '1 source versions') in summary


@pytest.mark.parametrize('language,expected', [('en', 'Unknown title'), ('uk', 'Невідома назва')])
def test_only_missing_metadata_translated(sample, language, expected):
    source, row = sample
    source.title = None
    output = evidence_text(source, row, tr=translator(language))
    assert expected in output
    assert 'Unknown author' in output


def test_empty_summary_in_ukrainian():
    assert theme_summary((), tr=translator('uk')).startswith('У цих збережених матеріалах')


@pytest.fixture
def fake_wx(monkeypatch):
    """Deterministic controller checks only; not native Windows or NVDA."""
    import sys

    class Control:
        def __init__(self, *args, **kwargs):
            self.label = kwargs.get('label', '')
            self.value = kwargs.get('value', '')
            self.items = list(kwargs.get('choices', []))
            self.selection = -1
            self.focused = False
            self.enabled = True
            self.modal = None

        def SetValue(self, value): self.value = value
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def SetSelection(self, index): self.selection = index
        def GetSelection(self): return self.selection
        def Clear(self): self.items.clear(); self.selection = -1
        def Append(self, text): self.items.append(text)
        def SetFocus(self): self.focused = True
        def Enable(self, value): self.enabled = value
        def EndModal(self, value): self.modal = value
        def SetName(self, value): self.name = value
        def __getattr__(self, name): return lambda *args, **kwargs: None

    constants = ('VERTICAL HORIZONTAL EXPAND ALL LEFT RIGHT BOTTOM TOP TE_READONLY '
                 'TE_MULTILINE LB_SINGLE ID_CANCEL ID_OK EVT_BUTTON EVT_LISTBOX '
                 'EVT_CHECKBOX EVT_CHOICE').split()
    wx = SimpleNamespace(**{key: 1 << i for i, key in enumerate(constants)})
    for name in ('Dialog', 'BoxSizer', 'StaticText', 'CheckBox', 'Choice',
                 'TextCtrl', 'ListBox', 'WrapSizer', 'Button'):
        setattr(wx, name, Control)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('invalid', [-1, 999, True])
def test_invalid_tag_cannot_broaden_export(sample, fake_wx, language, invalid):
    from carr_library.ui.literature_matrix import make_matrix_dialog
    source, row = sample
    row.locations = ('Page 1',)
    matrix = SimpleNamespace(topic_id='root', topic_name='Topic', sections=(),
        themes=row.tags, sources=(source,))
    dlg = make_matrix_dialog(SimpleNamespace(ui_language=language), matrix,
                             tag_filter=row.tags[0])
    dlg.tags.SetSelection(invalid)
    dlg.finish('matrix_csv')
    assert dlg.command is None and dlg.modal is None
    assert dlg.tags.focused
    dlg.refilter()
    assert dlg.source_rows == () and not dlg.open_button.enabled


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_changed_filter_requires_refresh_before_dispatch(sample, fake_wx, language):
    from carr_library.ui.literature_matrix import make_matrix_dialog
    source, row = sample
    row.locations = ('Page 1',)
    matrix = SimpleNamespace(topic_id='root', topic_name='Topic', sections=(),
        themes=row.tags, sources=(source,))
    dlg = make_matrix_dialog(SimpleNamespace(ui_language=language), matrix)
    dlg.tags.SetSelection(1)
    dlg.finish('matrix_markdown')
    assert dlg.command is None
    dlg.finish('matrix_markdown')
    assert dlg.command.tag_filter == row.tags[0]
    assert dlg.command.kind == 'matrix_markdown'


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_stale_source_row_cannot_open_another_evidence(sample, fake_wx, language):
    from carr_library.ui.literature_matrix import make_matrix_dialog
    source, row = sample
    row.locations = ('Page 1',)
    other_row = SimpleNamespace(**{**vars(row), 'evidence_id': 'other-evidence'})
    other_source = SimpleNamespace(**{**vars(source), 'revision_id': 'rev-2',
                                    'evidence': (other_row,)})
    matrix = SimpleNamespace(topic_id='root', topic_name='Topic', sections=(),
        themes=row.tags, sources=(source, other_source))
    dlg = make_matrix_dialog(SimpleNamespace(ui_language=language), matrix)
    dlg.sources.SetSelection(1)
    dlg.finish('open_evidence')
    assert dlg.command is None
    dlg.on_source()
    dlg.finish('open_evidence')
    assert dlg.command.evidence is other_row


@pytest.mark.parametrize('language,summary,primary,secondary', [
    ('uk', 'Версій джерел: 2; збережених матеріалів: 1.',
     'Основне джерело 1 із 3', 'Пов’язане джерело 2 із 3'),
    ('en', '2 source versions; 1 saved evidence item.',
     'Primary source 1 of 3', 'Referenced source 2 of 3'),
])
def test_same_saved_note_has_distinct_spoken_source_groups(sample, fake_wx, language,
                                                            summary, primary, secondary):
    from carr_library.ui.literature_matrix import make_matrix_dialog
    from carr_library.research.topic_literature_matrix import MatrixSourceSpan
    source, row = sample
    row.locations = ('Page 1', 'Page 2')
    row.source_spans = (MatrixSourceSpan(1, 3, (object(),), ()),
                        MatrixSourceSpan(2, 3, (object(),), ()))
    linked = SimpleNamespace(**{**vars(row), 'quotes': ('Linked text',),
        'citations': ('Archive',), 'locations': ('Page 8',),
        'source_spans': (MatrixSourceSpan(3, 3, (object(),), ()),)})
    other = SimpleNamespace(**{**vars(source), 'revision_id': 'rev-2', 'evidence': (linked,)})
    matrix = SimpleNamespace(topic_id='root', topic_name='Topic', sections=(),
                             themes=row.tags, sources=(source, other))
    dlg = make_matrix_dialog(SimpleNamespace(ui_language=language), matrix)
    assert dlg.summary.value == summary
    detail = dlg.details.value
    assert detail.index(primary) < detail.index(row.quotes[0]) < detail.index(secondary) < detail.index(row.quotes[1])
    assert detail.count(row.note) == 1
    dlg.sources.SetSelection(1)
    dlg.on_source()
    assert secondary.replace('2', '3') in dlg.details.value
    assert 'Linked text' in dlg.details.value and row.quotes[0] not in dlg.details.value
    dlg.finish('open_evidence')
    assert dlg.command.evidence.evidence_id == row.evidence_id

"""Exact constructor and report methods with synthetic wx and provider records."""
import ast
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest


class Control:
    def __init__(self, *args, **kwargs):
        self.options = kwargs
        self.label = kwargs.get('label', args[2] if len(args) > 2 else '')
        self.title = kwargs.get('title', '')
        self.value = kwargs.get('value', '')
        self.name = ''
        self.items = list(kwargs.get('choices', []))
        self.pages = []
        self.focused = False
        self.index = -1
        self.bindings = []
        type(self).created.append(self)

    def Bind(self, event, handler): self.bindings.append((event, handler))
    def SetName(self, value): self.name = value
    def SetValue(self, value): self.value = value
    def SetMaxLength(self, value): self.max_length = value
    def Add(self, *args): pass
    def AddPage(self, page, label): self.pages.append(label)
    def SetSizer(self, value): pass
    def SetSelection(self, value): self.index = value
    def SetMinSize(self, value): pass
    def SetEscapeId(self, value): self.escape = value
    def SetFocus(self): self.focused = True


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def methods():
    root = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    source = Path(os.environ.get('RES13_DOI_LOCALE_SOURCE', root / 'acquisition_dialog.py'))
    resources = Path(os.environ.get('RES13_DOI_LOCALE_RESOURCES', root))
    lang = load_module(resources / 'studio_dialog_language.py', '_res13_doi_language')
    labels = load_module(resources / 'acquisition_labels.py', '_res13_doi_labels').ACQUISITION_UK
    tree = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == 'AcquisitionDialog')
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == '__init__']
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ('_value', 'metadata_text', 'source_text')]
    assert len(cls.body) == 1 and len(functions) == 3
    Control.created = []
    wx = SimpleNamespace(**{key: Control for key in ('Dialog', 'BoxSizer', 'StaticText',
        'TextCtrl', 'CheckBox', 'Button', 'Notebook', 'Panel', 'Choice')})
    for i, key in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT', 'RIGHT',
        'TOP', 'BOTTOM', 'ALIGN_RIGHT', 'TE_READONLY', 'TE_MULTILINE', 'ID_CANCEL', 'EVT_TEXT',
        'EVT_CHECKBOX', 'EVT_BUTTON', 'EVT_CHOICE', 'EVT_CLOSE')):
        setattr(wx, key, 1 << i)
    ns = dict(wx=wx, MAX_PREVIEW_CHARACTERS=2_000_000,
        PROVIDERS=(('crossref', 'Crossref'), ('europe_pmc', 'Europe PMC'), ('unpaywall', 'Unpaywall')),
        _collection_choices=tuple, ACQUISITION_UK=labels, dialog_translator=lang.dialog_translator,
        accessible_caption=lang.accessible_caption, _EN=lang.dialog_translator(None, labels))
    exec(compile(ast.Module(body=functions + [cls], type_ignores=[]), str(source), 'exec'), ns)
    for method in ('on_request_changed', 'on_online_changed', 'lookup', 'save_reference',
        'apply_metadata', 'on_source_changed', 'on_destination_scope_changed', 'on_rights_changed',
        'download_source', 'cancel_operation', 'close', 'on_close', '_enabled'):
        setattr(ns['AcquisitionDialog'], method, lambda self, event=None: None)
    return SimpleNamespace(**ns, labels=labels, lang=lang)


def dialog(methods, language='uk', title='Original {title} — Čas', collection='c1'):
    frame = SimpleNamespace(ui_language=language, library=object(), active=('w', 'topic'))
    selected = None if title is None else SimpleNamespace(title=title)
    return methods.AcquisitionDialog(frame, 'w', [('c1', 'No book selected'), ('c2', 'Колекція & {X}')],
        collection=collection, selected_metadata=selected)


@pytest.mark.parametrize('language,uk', [('uk', True), ('en', False), ('other', False)])
def test_dialog_titles_tabs_and_initial_focus(methods, language, uk):
    form = dialog(methods, language)
    assert form.title == ('Знайти джерело за DOI' if uk else 'Find a source by DOI')
    assert form.tabs.pages == (['Перегляд метаданих', 'Завантаження джерела'] if uk else
                               ['Metadata preview', 'Download source'])
    assert form.doi.focused and form.online.value is False and form.rights.value is False
    assert form._request == form._generation == 0 and not form.pending
    assert form.escape == methods.wx.ID_CANCEL


@pytest.mark.parametrize('attribute,expected', [
    ('doi', 'DOI або посилання служби DOI'),
    ('email', 'Ваша електронна адреса для Unpaywall'),
    ('metadata_preview', 'Повні метадані DOI та відомості про їх походження'),
    ('sources', 'Розташування джерела за даними постачальника'),
    ('source_preview', 'URL джерела, версія, ліцензія та заявлені умови доступу'),
    ('collection', 'Колекція для імпортованого джерела'),
    ('status', 'Стан отримання джерела за DOI'),
    ('rights', 'Я маю дозвіл на завантаження цього вибраного джерела'),
    ('online', 'Дозволити пошук за DOI та завантаження джерела через мережу в цьому вікні'),
])
def test_ukrainian_accessible_names(methods, attribute, expected):
    assert getattr(dialog(methods), attribute).name == expected


@pytest.mark.parametrize('attribute,key,mnemonic', [
    ('lookup_button', '&Look up DOI', 'L'), ('save_button', '&Save bibliographic reference', 'S'),
    ('apply_button', '&Apply metadata to selected book…', 'A'),
    ('download_button', '&Download selected PDF and import…', 'D'),
    ('cancel_button', 'Cancel &operation', 'O'), ('close_button', '&Close', 'C'),
])
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_buttons_preserve_mnemonics_and_clean_accessible_names(methods, attribute, key, mnemonic, language):
    control = getattr(dialog(methods, language), attribute)
    if language == 'uk':
        assert control.label == methods.labels[key]
        assert control.label.endswith(f' (&{mnemonic})')
    else:
        assert control.label == key
    assert control.name == methods.lang.accessible_caption(control.label)
    assert '&' not in control.name and len(control.bindings) == 1


@pytest.mark.parametrize('title', [None, '', 'Original {title} — Čas', 'No book selected', 'Назва & зміст'])
@pytest.mark.parametrize('collection', [None, 'c1', 'c2'])
def test_user_values_and_collection_ids_are_not_translated(methods, title, collection):
    form = dialog(methods, title=title, collection=collection)
    assert form.collection_ids == [None, 'c1', 'c2']
    assert form.collection.items == ['Поточна бібліотека; без колекції', 'No book selected', 'Колекція & {X}']
    assert form.collection.index == form.collection_ids.index(collection)
    expected = 'Книжку не вибрано' if title is None else 'Книжка без назви' if title == '' else title
    selected = next(c for c in Control.created if c.name == 'Книжка для оновлення метаданих')
    assert selected.value == 'Книжка для оновлення метаданих: ' + expected


@pytest.mark.parametrize('provider,label', [('crossref', 'Crossref'), ('europe_pmc', 'Europe PMC'), ('unpaywall', 'Unpaywall')])
def test_provider_names_remain_exact_and_offline_consent_unchanged(methods, provider, label):
    form = dialog(methods)
    control = form.providers[provider]
    assert control.label == label and control.name == 'Запит до ' + label
    assert control.value == (provider == 'crossref')
    assert form.online.value is False
    assert any('Приватні документи' in c.label for c in Control.created)


def fixture(*, cached=False, empty=False, claim=True):
    source = SimpleNamespace(provider='crossref', url='https://example.test/Čas.pdf',
        landing_url='https://example.test/{x}', format='pdf', version='acceptedVersion',
        license=None if empty else 'CC-BY-4.0', host_type='repository', reported_open_access=claim)
    metadata = SimpleNamespace(title='Not supplied', year=0, item_type='article-journal',
        container_title='Журнал {x}', publisher=None, volume='Ⅲ', issue='2', pages='2–4', language='uk',
        source_url='https://example.test/meta', authors=() if empty else ('Олена', 'Čas & {x}'),
        isbn=() if empty else ('9780306406157',), abstract='Рядок 1\nOriginal {abstract}',
        provider='crossref', doi='10.1234/uk', raw_sha256='a'*64, warnings=('Warning {value}',))
    preview = SimpleNamespace(metadata=metadata, doi=metadata.doi, cached=cached,
        fetched_utc='2026-12-01T10:00:00Z', provider_records=(metadata,), sources=() if empty else (source,),
        warnings=('Provider warning: untouched',))
    return preview, source


@pytest.mark.parametrize('cached', [True, False])
@pytest.mark.parametrize('empty', [True, False])
def test_metadata_localized_without_rewriting_provider_values(methods, cached, empty):
    preview, _ = fixture(cached=cached, empty=empty)
    tr = methods.lang.dialog_translator(SimpleNamespace(ui_language='uk'), methods.labels)
    result = methods.metadata_text(preview, tr)
    for text in ('Запропоновані метадані DOI', 'DOI: 10.1234/uk', 'Назва: Not supplied',
                 'Рік: 0', 'Видавець: Не надано', 'Журнал {x}', 'Рядок 1\nOriginal {abstract}',
                 'SHA-256 відповіді: ' + 'a'*64, 'Попередження постачальника: Warning {value}',
                 'Попередження: Provider warning: untouched', 'Метадані постачальника не підтверджують цитати'):
        assert text in result
    assert ('відповідь із кешу' if cached else 'новий запит') in result
    if empty:
        assert 'Автори в порядку постачальника:\nНе надано' in result and 'ISBN: Не надано' in result
    else:
        assert '1. Олена\n2. Čas & {x}' in result and 'ISBN: 9780306406157' in result


@pytest.mark.parametrize('claim,expected', [(True, 'Так, за даними постачальника'), (False, 'Ні'), (None, 'Невідомо')])
@pytest.mark.parametrize('empty', [True, False])
def test_source_claims_translated_but_not_upgraded_to_permission(methods, claim, expected, empty):
    _, source = fixture(claim=claim, empty=empty)
    tr = methods.lang.dialog_translator(SimpleNamespace(ui_language='uk'), methods.labels)
    result = methods.source_text(source, tr)
    assert 'Заявлений відкритий доступ: ' + expected in result
    assert 'Сам URL або заява про відкритий доступ не підтверджує наявність дозволу.' in result
    assert source.url in result and source.landing_url in result and source.version in result
    assert 'Ліцензія за даними постачальника: ' + ('Не надано' if empty else source.license) in result


@pytest.mark.parametrize('cached', [True, False])
@pytest.mark.parametrize('claim', [True, False, None])
def test_english_report_contract_is_preserved(methods, cached, claim):
    preview, source = fixture(cached=cached, claim=claim)
    text = methods.metadata_text(preview)
    assert text.startswith('DOI metadata proposal\nDOI: 10.1234/uk\nRetrieved at UTC: ')
    assert 'Title: Not supplied\nYear: 0' in text and 'Publisher: Not supplied' in text
    assert 'Result: ' + ('cached response' if cached else 'fresh lookup') in text
    assert 'Provider warning: Warning {value}' in text
    claim_text = {True: 'Yes, according to the provider', False: 'No', None: 'Unknown'}[claim]
    assert 'Reported open access: ' + claim_text in methods.source_text(source)

"""RES-13 academic locale: fixed UI text must not mutate bibliographic data."""
import ast
from pathlib import Path
from string import Formatter
from types import SimpleNamespace

import pytest

from carr_library.ui import academic_library_dialog as ui
from carr_library.ui.academic_labels import UK
from carr_library.ui.studio_dialog_language import dialog_translator


def translator(language):
    return dialog_translator(SimpleNamespace(ui_language=language), UK)


def sample():
    return SimpleNamespace(
        title='Book', authors=('Unknown', 'Автор {name}'), item_type='book',
        year='Unknown', container_title='Reading', publisher='Publisher',
        volume='II', issue='7', pages='xi–xx', doi='10.5555/test',
        isbn='ISBN', url='https://example.invalid/a', abstract='Not entered',
        reading_status='reading', priority='high', rating=4, progress=35,
        tags=('Reading', 'Україна'), notes='Unknown {literal}',
        edition_id='edition-01', archived=False, edition='Book', language='uk')


@pytest.mark.parametrize('language, heading, reading', [
    ('en', 'Title', 'Reading'), ('uk', 'Назва', 'Читається'),
])
def test_reference_display_localizes_only_ui_fields(language, heading, reading):
    row = sample()
    t = translator(language)
    text = ui.reference_details(row, translate=t)
    assert f'{heading}:\nBook' in text
    assert f'{t("Reading status")}:\n{reading}' in text
    assert 'Unknown {literal}' in text and 'Автор {name}' in text
    assert '10.5555/test' in text and 'xi–xx' in text
    assert 'Not entered' in text and 'https://example.invalid/a' in text
    assert ui.reference_labels([row], offset=200, translate=t) == [
        f'201. Book — Unknown; Автор {{name}}; Unknown; {t("Publication edition")}: Book; {reading}']
    assert f'{t("Edition")}: Book' in ui.book_link_labels([row], translate=t)[0]
    assert row.title == 'Book' and row.reading_status == 'reading'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_form_choices_and_user_text_are_not_translated(language):
    raw = ui.initial_fields()
    raw.update(title='Book', authors='Unknown\nАвтор {name}', tags='Reading\nReading',
               notes='Unknown {literal}', year='Unknown', progress='35', rating=4,
               reading_status='reading', priority='high')
    before = raw.copy()
    result = ui.form_values(raw, translate=translator(language))
    assert raw == before
    assert result['title'] == 'Book' and result['notes'] == 'Unknown {literal}'
    assert result['authors'] == ('Unknown', 'Автор {name}')
    assert result['tags'] == ('Reading',)
    assert (result['reading_status'], result['priority'], result['progress']) == ('reading', 'high', 35)


@pytest.mark.parametrize('field,value,expected', [
    ('progress', '20.5', 'ціле число'), ('rating', '6', 'ціле число'),
    ('title', '', 'Введіть назву'), ('reading_status', 'unknown', 'стан читання'),
])
def test_uk_validation_retains_draft(field, value, expected):
    raw = ui.initial_fields()
    raw.update(title='Book', authors='', tags='', notes='Нотатка {literal}')
    raw[field] = value
    before = raw.copy()
    with pytest.raises(ValueError, match=expected):
        ui.form_values(raw, translate=translator('uk'))
    assert raw == before


def test_translation_templates_preserve_all_format_fields():
    fields = lambda value: sorted(part[1] for part in Formatter().parse(value)
                                  if part[1] is not None)
    for source, translated in UK.items():
        assert translated and fields(source) == fields(translated), source
        if fields(source):
            values = {key: 'Book {literal}' for key in fields(source)}
            assert 'Book {literal}' in translator('uk')(source, **values)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_main_dialog_mnemonics_do_not_collide(language):
    t = translator(language)
    commands = ['&Apply filters', 'Clear &filters', '&Previous page', '&Next page',
                'New &reference', '&Edit reference', 'Archi&ve reference',
                '&Import bibliography', 'E&xport bibliography', '&Copy bibliography',
                'Find &duplicates', 'Reading &overview', 'Open lin&ked document',
                'Citation &styles', 'C&lose']
    def mnemonic(command):
        label = t(command)
        assert label.count('&') == 1
        key = label.split('&')[1][0].casefold()
        assert key == command.split('&')[1][0].casefold()
        return key
    keys = [mnemonic(command) for command in commands]
    assert len(set(keys)) == len(keys)
    assert mnemonic('Res&tore reference') not in set(keys) - {mnemonic('Archi&ve reference')}
    assert mnemonic('Cance&l operation') not in set(keys) - {mnemonic('C&lose')}


def test_literal_dialog_translation_keys_are_present():
    tree = ast.parse(Path(ui.__file__).read_text(encoding='utf-8'))
    fixed = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = ast.unparse(node.func)
        if name not in ('self._t', 't', 'dialog_translator(parent, UK)', 'dialog_translator(frame, UK)'):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            fixed.add(arg.value)
    unchanged = {'DOI', 'ISBN', 'URL'}
    assert not (fixed - UK.keys() - unchanged)
    assert len(fixed) >= 90


def test_nested_dialog_language_and_english_default():
    frame = SimpleNamespace(ui_language='uk')
    child = SimpleNamespace(GetParent=lambda: frame)
    t = dialog_translator(child, UK)
    frame.ui_language = 'en'
    assert t('Academic library') == 'Академічна бібліотека'
    assert dialog_translator(child, UK)('Academic library') == 'Academic library'
    assert dialog_translator(None, UK)('Academic library') == 'Academic library'

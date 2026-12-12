"""RIS publication-date loss is rejected before publishing any file."""
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.research.academic_library import _DEFAULTS, _export, _parse_import
from carr_library.research.export_file import capture_export_destination
from carr_library.ui.academic_labels import UK
from carr_library.ui.academic_library_dialog import AcademicController
from carr_library.ui.studio_dialog_language import dialog_translator


REFUSAL = 'RIS cannot preserve this publication date exactly; choose CSL JSON instead.'


def row(year, identity='reference-1'):
    return SimpleNamespace(**dict(_DEFAULTS, title='Джерело – Study – Štúdia',
        authors=('Ján Šimko',), year=year, edition='Друге', pages='iv–x',
        notes='PRIVATE-NOTE', workspace='library', id=identity))


@pytest.mark.parametrize('year', [
    '2020/2021', '2020/05/03', '2020/', '/2020', 'близько 950/951',
    ' 2020', '2020 ', '2020\u00a0', ' ', '\u00a02020',
])
def test_lossy_ris_date_refused_and_csl_exact(year):
    original = row(year)
    with pytest.raises(ValueError, match='RIS cannot preserve'):
        _export([original], 'ris', False)
    parsed, _ = _parse_import(_export([original], 'csl-json', False).encode(), 'csl-json')
    fields, _ = parsed[0]
    assert fields['year'] == year
    assert fields['edition'] == original.edition
    assert fields['notes'] == ''
    assert original.year == year


@pytest.mark.parametrize('year', [
    '', '0', '0001', '0099', '2026', '44 BCE', 'близько 950', '2020–2021', 'n.d.',
])
def test_exact_ris_date_and_metadata_roundtrip(year):
    original = row(year)
    data = _export([original], 'ris', False)
    parsed, _ = _parse_import(data.encode(), 'ris')
    fields, _ = parsed[0]
    for name in ('year', 'title', 'authors', 'edition', 'pages'):
        assert fields[name] == getattr(original, name)
    assert 'PRIVATE-NOTE' not in data


@pytest.mark.parametrize('date', ['2024/05/03', '2024/2025', '2024/'])
def test_external_ris_dates_keep_existing_year_only_warning(date):
    data = f'TY  - BOOK\nTI  - Study\nPY  - {date}\nER  -\n'.encode()
    [(fields, warnings)], _ = _parse_import(data, 'ris')
    assert fields['year'] == '2024'
    assert any('year only' in warning for warning in warnings)


@pytest.mark.parametrize('existing', [False, True])
def test_mixed_export_refused_without_publishing_or_changing_library(tmp_path, existing):
    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Source'))
    other = AcademicController(app, app.create_workspace('Other'))
    good = controller.create(dict(title='A valid date', year='2020'))
    bad = controller.create(dict(title='Z literal date', year='2020/2021',
                                 edition='Друге', notes='PRIVATE-NOTE'))
    foreign = other.create(dict(title='Other library', year='2021/2022'))
    target = tmp_path / 'bibliography.ris'
    if existing:
        target.write_bytes(b'old export')
    approval = capture_export_destination(target, private_root=app.root)
    with pytest.raises(ValueError, match='RIS cannot preserve'):
        controller.export_to(target, format='ris', approval=approval)
    assert target.exists() is existing
    if existing:
        assert target.read_bytes() == b'old export'
    assert not list(tmp_path.glob('.research-export-*'))
    assert controller.get(good.id) == good
    assert controller.get(bad.id) == bad
    assert other.get(foreign.id) == foreign
    assert 'Other library' not in controller.export(format='csl-json')
    assert 'PRIVATE-NOTE' not in controller.export(format='csl-json')
    assert 'A valid date' in controller.export(identity=good.id, format='ris')
    reopened = AcademicController(LibraryApp(app.root), controller.workspace)
    assert reopened.get(bad.id).year == '2020/2021'


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_date_refusal_translation(language):
    t = dialog_translator(SimpleNamespace(ui_language=language), UK)
    result = t('Bibliography not exported: {error}', error=t(REFUSAL))
    if language == 'uk':
        assert result == ('Бібліографію не експортовано: RIS не може точно зберегти '
                          'цю дату публікації; виберіть натомість CSL JSON.')
    else:
        assert result == 'Bibliography not exported: ' + REFUSAL


LINE_ENDING_REFUSAL = 'RIS cannot preserve these line endings exactly; choose CSL JSON instead.'


@pytest.mark.parametrize('field', ['abstract', 'notes'])
@pytest.mark.parametrize('body', [
    'Україна\rSlovensko', 'Study\r\nДослідження', '\rfirst\nlast\r\n',
    'Україна\nTY  - BOOK\r\nER  -\n',
])
def test_lossy_ris_multiline_refused_and_csl_exact(field, body):
    original = row('2026')
    setattr(original, field, body)
    with pytest.raises(ValueError, match='RIS cannot preserve these line endings'):
        _export([original], 'ris', True)
    [(fields, _)], _ = _parse_import(
        _export([original], 'csl-json', True).encode(), 'csl-json')
    assert fields[field] == body
    assert getattr(original, field) == body


@pytest.mark.parametrize('body', [
    '\nУкраїна\nSlovensko\n', 'Study\nTY  - BOOK\nER  -',
    '\n\n', ' a\tb\n      c\n',
])
def test_ris_lf_continuation_preserves_exact_text(body):
    original = row('2026')
    original.abstract = original.notes = body
    [(fields, _)], _ = _parse_import(
        _export([original], 'ris', True).encode(), 'ris')
    assert fields['abstract'] == fields['notes'] == body


def test_private_cr_note_not_examined_when_excluded():
    original = row('2026')
    original.notes = 'PRIVATE\r\nNOTE'
    for fmt in ('ris', 'csl-json'):
        wire = _export([original], fmt, False)
        [(fields, _)], _ = _parse_import(wire.encode(), fmt)
        assert fields['notes'] == ''
        assert 'PRIVATE' not in wire


@pytest.mark.parametrize('existing', [False, True])
def test_ris_multiline_refusal_preserves_destination_and_library(tmp_path, existing):
    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Source'))
    good = controller.create(dict(title='A valid abstract', abstract='Line\nTwo'))
    bad = controller.create(dict(title='Z CRLF abstract', abstract='Line\r\nTwo'))
    target = tmp_path / 'references.ris'
    if existing:
        target.write_bytes(b'old export')
    approval = capture_export_destination(target, private_root=app.root)
    with pytest.raises(ValueError, match='RIS cannot preserve these line endings'):
        controller.export_to(target, format='ris', approval=approval)
    assert target.exists() is existing
    if existing:
        assert target.read_bytes() == b'old export'
    assert not list(tmp_path.glob('.research-export-*'))
    assert controller.get(good.id) == good
    assert controller.get(bad.id) == bad
    reopened = AcademicController(LibraryApp(app.root), controller.workspace)
    assert reopened.get(bad.id).abstract == 'Line\r\nTwo'


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_line_ending_refusal_translation(language):
    t = dialog_translator(SimpleNamespace(ui_language=language), UK)
    result = t('Bibliography not exported: {error}', error=t(LINE_ENDING_REFUSAL))
    if language == 'uk':
        assert result == ('Бібліографію не експортовано: RIS не може точно зберегти '
                          'ці закінчення рядків; виберіть натомість CSL JSON.')
    else:
        assert result == 'Bibliography not exported: ' + LINE_ENDING_REFUSAL

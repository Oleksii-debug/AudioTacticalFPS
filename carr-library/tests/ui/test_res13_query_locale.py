"""Component tests for the existing query builder, not native NVDA evidence."""
from types import SimpleNamespace
import re

import pytest
from carr_library.ui import advanced_search as ui
import importlib.util
from pathlib import Path
import sys

_probe_spec = importlib.util.spec_from_file_location(
    f"{__name__}._query_builder_probe",
    Path(__file__).with_name("probe_advanced_query_builder.py"),
)
assert _probe_spec is not None and _probe_spec.loader is not None
_probe_module = importlib.util.module_from_spec(_probe_spec)
sys.modules[_probe_spec.name] = _probe_module
_probe_spec.loader.exec_module(_probe_module)
fake_wx = _probe_module.fake_wx


def form(language):
    wx = fake_wx()
    original = wx.Button

    def button(*args, **kwargs):
        control = original(*args, **kwargs)
        if len(args) == 3:
            control.label = args[2]
        return control

    wx.Button = button
    owner = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: owner)
    return wx, ui.QueryBuilderDialog(wx, parent, '"old" AND "Україна"'), owner


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_controls_and_mnemonics(language):
    wx, d, owner = form(language)
    buttons = (d.build_button, d.use_button, d.cancel_button, d.help_button)
    assert [re.search(r'&(\w)', b.label)[1] for b in buttons] == list('BUCH')
    assert wx.focus is d.fields['all_terms'] and d.dialog.escape == wx.ID_CANCEL
    assert d.current.GetValue() == '"old" AND "Україна"'
    assert all(c.style & wx.TE_READONLY and c.AcceptsFocusFromKeyboard()
               for c in (d.current, d.preview, d.status))
    controls = (*d.fields.values(), d.distance, d.preview, d.status, d.current, *buttons)
    if language == 'uk':
        assert d.dialog.kwargs['title'] == 'Конструктор розширеного пошукового запиту'
        assert all(re.search('[А-Яа-яІіЇїЄє]', c.name) for c in controls)
        assert all(re.search('[А-Яа-яІіЇїЄє]', b.label) for b in buttons)
        assert 'Введіть умови' in d.status.GetValue()
    else:
        assert d.dialog.kwargs['title'] == 'Advanced search query builder'
        assert d.status.GetValue() == 'Enter terms, then choose Build query.'
    assert owner.ui_language == language


@pytest.mark.parametrize('language', ['en', 'uk', 'unsupported'])
def test_query_review_and_literal_identity(language):
    wx, d, owner = form(language)
    d.fields['all_terms'].SetValue('Україна\r\nAND\nHe said "yes"')
    d.fields['near_left'].SetValue('Čas')
    d.fields['near_right'].SetValue(r'C:\books')
    expected = '"Україна" AND "AND" AND "He said ""yes""" AND ("Čas" NEAR/5 "C:\\books")'
    d.on_build()
    assert d.preview.GetValue() == expected and wx.focus is d.preview
    assert d.result is None and d.use_button.enabled
    d.on_use()
    assert d.result == expected and d.dialog.modal == wx.ID_OK
    assert owner.ui_language == language


@pytest.mark.parametrize('field', ['all_terms', 'any_terms', 'excluded_terms', 'near_left', 'near_right'])
@pytest.mark.parametrize('value,expected', [(None, 'має містити текст'), ('a'*501, '500 символів'), ('bad\x00text', 'керівний символ')])
def test_localized_field_validation(field, value, expected):
    wx, d, _ = form('uk')
    d.fields['all_terms'].SetValue('positive')
    d.fields[field].SetValue(value)
    d.on_build()
    assert expected in d.status.GetValue()
    assert d.fields[field].GetValue() == value
    assert wx.focus is d.status and not d.use_button.enabled
    assert d.preview.GetValue() == '' and d.result is None


@pytest.mark.parametrize('fields,distance,expected', [
    ({}, 5, 'позитивну умову'),
    ({'near_left': 'one'}, 5, 'обидві близькі фрази'),
    ({'all_terms': 'one'}, 101, 'цілим числом'),
    ({'all_terms': '\n'.join(['x']*33)}, 5, '32 умови'),
    ({'all_terms': 'x'*499}, 5, 'перевищує 500'),
])
def test_localized_query_validation(fields, distance, expected):
    wx, d, _ = form('uk')
    for key, value in fields.items():
        d.fields[key].SetValue(value)
    d.distance.SetValue(distance)
    d.on_build()
    assert expected in d.status.GetValue()
    assert wx.focus is d.status and not d.use_button.enabled
    assert d.result is None and d.dialog.modal == wx.ID_CANCEL


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_help_grammar_and_focus(language):
    wx, d, _ = form(language)
    d.on_help()
    help_reader = next(c for c in wx.controls if c.name in (
        'Advanced query syntax and builder help', 'Синтаксис розширеного запиту та довідка конструктора'))
    assert help_reader.style & wx.TE_READONLY and help_reader.insertion == 0
    assert '"railway" AND ("transport" OR "trade") AND NOT "fiction"' in help_reader.GetValue()
    assert '"railway" NEAR/5 "trade"' in help_reader.GetValue()
    if language == 'uk':
        assert 'Скасування залишає попередній запит незмінним' in help_reader.GetValue()
    else:
        assert help_reader.GetValue() == ui.QUERY_HELP
    assert wx.focus is d.help_button
    assert any(c.destroyed and c.kwargs.get('title') in (
        'Advanced query help', 'Довідка з розширеного пошуку') for c in wx.controls)


def test_changed_fields_require_new_review_without_focus_loss():
    wx, d, _ = form('uk')
    d.fields['all_terms'].SetValue('first')
    d.on_build()
    d.fields['all_terms'].SetValue('second')
    d.fields['all_terms'].SetFocus()
    d.on_change()
    assert wx.focus is d.fields['all_terms'] and not d.use_button.enabled
    assert 'Умови змінено' in d.status.GetValue()
    d.on_use()
    assert d.result is None and d.preview.GetValue() == '"second"'
    assert 'Запит побудовано' in d.status.GetValue() and wx.focus is d.preview
    d.on_use()
    assert d.result == '"second"'


def test_unknown_diagnostic_not_rewritten(monkeypatch):
    wx, d, _ = form('uk')
    def fail(**_):
        raise ValueError('External diagnostic: ДЖЕРЕЛО {raw}')
    monkeypatch.setattr(ui, 'build_query', fail)
    d.on_build()
    assert d.status.GetValue() == 'External diagnostic: ДЖЕРЕЛО {raw}'
    assert wx.focus is d.status

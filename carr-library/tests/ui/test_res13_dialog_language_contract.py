"""Pure localization boundary tests; no native accessibility claim."""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture(scope='module')
def lang():
    default = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/studio_dialog_language.py'
    source = Path(os.environ.get('RES13_DIALOG_LANGUAGE_SOURCE', default))
    spec = importlib.util.spec_from_file_location('_res13_dialog_language_contract', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('label,expected', [
    ('&Open', 'Open'), ('Save &as…', 'Save as…'), ('Закрити (&C)', 'Закрити'),
    ('Перемістити вгору (&U)', 'Перемістити вгору'), ('&Open (&O)', 'Open'),
    ('Research && development', 'Research & development'),
    ('Research && development (&R)', 'Research & development'),
    ('R&&D (&D)', 'R&D'), ('&&Open', '&Open'), ('&R&&D', 'R&D'),
    ('&&&Open', '&Open'), ('&&&&', '&&'), ('&&', '&'),
    ('Literal (&&)', 'Literal (&)'), ('(R&&D)', '(R&D)'),
    ('Ноти && текст (&N)', 'Ноти & текст'), ('&Édition && Čas (&E)', 'Édition & Čas'),
    ('Опис (&Ї)', 'Опис'), ('Number (&1)', 'Number'),
    ('Trailing &', 'Trailing &'), ('&', '&'), ('', ''),
    ('A (PDF)', 'A (PDF)'), ('DOI: 10.1234/uk', 'DOI: 10.1234/uk'),
    ('&A && B (&C)', 'A & B'), ('&&&A (&A)', '&A'),
])
def test_spoken_caption_preserves_literal_characters(lang, label, expected):
    assert lang.accessible_caption(label) == expected


class Parent:
    def __init__(self, language=None, parent=None):
        self.ui_language = language
        self.parent = parent
        self.calls = 0

    def GetParent(self):
        self.calls += 1
        return self.parent


@pytest.mark.parametrize('outer_language', ['en', 'uk', 'other', None])
@pytest.mark.parametrize('inner_language', ['en', 'uk', 'other', None])
@pytest.mark.parametrize('value', ['Čas & {unknown}', '10.1234/uk', 'Назва — Ω'])
def test_nearest_supported_interface_language_and_opaque_values(lang, outer_language, inner_language, value):
    outer = Parent(outer_language)
    inner = Parent(inner_language, outer)
    tr = lang.dialog_translator(inner, {'Record: {value}': 'Запис: {value}', 'Name': 'Назва'})
    selected = inner_language if inner_language in ('en', 'uk') else outer_language
    expected = 'Запис: ' if selected == 'uk' else 'Record: '
    assert tr('Record: {value}', value=value) == expected + value
    assert tr('provider: {unknown}') == 'provider: {unknown}'
    assert outer.ui_language == outer_language and inner.ui_language == inner_language
    if inner_language in ('en', 'uk'):
        assert inner.calls == outer.calls == 0


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_dialog_uses_captured_language_until_reopened(lang, language):
    frame = Parent(language)
    tr = lang.dialog_translator(frame, {'Open': 'Відкрити'})
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    assert tr('Open') == ('Відкрити' if language == 'uk' else 'Open')
    assert lang.dialog_translator(frame, {'Open': 'Відкрити'})('Open') == ('Open' if language == 'uk' else 'Відкрити')


@pytest.mark.parametrize('shape', ['self', 'cycle', 'none', 'no_getter'])
def test_missing_or_cyclic_parent_terminates_without_mutation(lang, shape):
    outer = Parent('unsupported')
    if shape == 'self':
        outer.parent = outer
        parent = outer
    elif shape == 'cycle':
        parent = Parent(parent=outer)
        outer.parent = parent
    elif shape == 'none':
        parent = None
    else:
        parent = SimpleNamespace(ui_language='unknown')
    tr = lang.dialog_translator(parent, {'Open': 'Відкрити'})
    assert tr('Open') == 'Open'
    assert outer.calls <= 1


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('count,size', [(0, 0), (1, 2**53 + 1), (1024, 2**63 - 1)])
def test_numeric_format_and_identity_are_preserved(lang, language, count, size):
    key = '{count}: {size:,} bytes / {digest}'
    tr = lang.dialog_translator(Parent(language), {key: '{count}: {size:,} байтів / {digest}'})
    digest = 'ab' * 32
    expected = f'{count}: {size:,} ' + ('байтів' if language == 'uk' else 'bytes') + ' / ' + digest
    assert tr(key, count=count, size=size, digest=digest) == expected

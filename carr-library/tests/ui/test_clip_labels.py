import re
from types import SimpleNamespace

import pytest

from carr_library.ui.clip_labels import accessible_caption, clip_error, clip_number, clip_translator


BUTTONS = (
    '&Add local audio', '&Save clip settings', '&Remove clip', '&Move to chapter',
    'Set chapter &duration', '&Preview saved clip', '&Copy clip', 'Cu&t clip',
    'Paste c&lip at start', 'Spl&it clip', '&Join adjacent clips',
    'Consolidate into &new audio', 'Cross&fade adjacent clips',
)


def translator(language):
    frame = SimpleNamespace(ui_language=language)
    dialog = SimpleNamespace(GetParent=lambda: frame)
    return clip_translator(dialog)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unique_access_keys(language):
    text = translator(language)
    captions = [text(button) for button in BUTTONS]
    keys = [re.search(r'&([A-Za-z])', caption)[1].upper() for caption in captions]
    assert keys == list('ASRMDPCTLIJNF')
    assert len(set(keys)) == len(BUTTONS)
    assert all('&' not in accessible_caption(c) and not accessible_caption(c).endswith(')') for c in captions)


@pytest.mark.parametrize('role, expected', [('sfx', 'Звукові ефекти'), ('ambience', 'Фон'),
                                             ('music', 'Музика'), ('microphone', 'Мікрофон')])
def test_track_captions(role, expected):
    assert translator('uk')(role) == expected
    assert translator('en')(role) == role


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_user_title_and_seconds(language):
    text = translator(language)
    title = 'music {source} Ґанок & ť'
    row = text('{title} — {track}, start {seconds:g}s', title=title, track=text('music'), seconds=1.25)
    assert row.startswith(title + ' — ')
    assert '1.25' in row
    assert text('{title} — {seconds:g}s', title=title, seconds=2).startswith(title + ' — ')


@pytest.mark.parametrize('value', ['1,25', '', 'word', None])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_invalid_number_names_field(value, language):
    text = translator(language)
    field = 'Crossfade duration, seconds'
    with pytest.raises(ValueError) as raised:
        clip_number(text, value, field)
    assert text(field) in str(raised.value)
    assert ('десяткову крапку' if language == 'uk' else 'decimal point') in str(raised.value)


@pytest.mark.parametrize('value, expected', [(' 1.25 ', 1.25), ('-2', -2), ('1e-6', 0.000001)])
def test_numeric_grammar_unchanged(value, expected):
    assert clip_number(translator('uk'), value, 'Clip start') == expected


@pytest.mark.parametrize('field, low, high', [('Clip pan', '-1', '1'), ('Split position', '1e-06', '86400'),
                                               ('Clip gain in dB', '-60', '12')])
def test_range_error_preserves_bounds(field, low, high):
    error = ValueError(f'{field} must be a finite number between {low} and {high}.')
    text = translator('uk')
    assert clip_error(text, error) == f'Поле «{text(field)}» має містити скінченне число від {low} до {high}.'
    assert clip_error(translator('en'), error) == str(error)


@pytest.mark.parametrize('message', ['unexpected {path}: C:/Ґанок.wav',
                                    'Foreign field must be a finite number between 0 and 1.'])
def test_unknown_error_preserved(message):
    assert clip_error(translator('uk'), ValueError(message)) == message


def test_parent_locale_and_cycle():
    frame = SimpleNamespace(ui_language='uk')
    dialog = SimpleNamespace(GetParent=lambda: frame)
    assert clip_translator(dialog)('Chapter') == 'Глава'
    assert frame.ui_language == 'uk'
    frame.ui_language = 'en'
    assert clip_translator(dialog)('Chapter') == 'Chapter'
    cyclic = SimpleNamespace()
    cyclic.GetParent = lambda: cyclic
    assert clip_translator(cyclic)('Chapter') == 'Chapter'


def test_file_filter_patterns_unchanged():
    source = 'PCM audio (*.wav;*.rf64)|*.wav;*.rf64|All files (*.*)|*.*'
    assert translator('uk')(source).split('|')[1::2] == source.split('|')[1::2]

"""RES-13: translate presentation only; keep script and effect authority intact."""
from types import SimpleNamespace
from string import Formatter

import pytest

from carr_library.audio.models import Effect, effect_controls
from carr_library.ui.audio_effects import effect_reference, effect_summary
from carr_library.ui.audio_studio import AudioStudioDialog, SCRIPT_HELP
from carr_library.ui.studio_labels import _UK, studio_text


DIRECTIVES = (
    '[role Narrator voice=sapi5:default pan=center language=en]',
    '# Chapter one',
    'Narrator: The door was closed.',
    '[pause 2]',
    '[music mood=calm tempo=90 gain=0.12 seed=0]',
    'model_manifest=profiles/<profile-id>.json',
)
SHORTCUTS = (
    'Ctrl+S', 'Ctrl+Shift+S', 'Ctrl+O', 'F6', 'Ctrl+Enter',
    'Ctrl+Alt+P', 'Ctrl+Alt+Left/Right', 'Ctrl+Alt+T',
    'Tab', 'Shift+Tab', 'Escape',
)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_help_dispatch_preserves_directives_and_keyboard_commands(language):
    calls = []
    dialog = SimpleNamespace(parent=SimpleNamespace(ui_language=language),
                             _show_text=lambda title, text: calls.append((title, text)))
    AudioStudioDialog.help(dialog)
    title, body = calls[0]
    assert len(calls) == 1
    assert title == ('Посібник зі сценарію та клавіатури аудіостудії'
                     if language == 'uk' else 'Audio Studio script and keyboard guide')
    assert all(value in body for value in (*DIRECTIVES, *SHORTCUTS))
    if language == 'uk':
        assert body.startswith('Дослівна начитка')
        assert 'Локальне керування ефектами' in body
        assert 'Literal narration reads' not in body
    else:
        assert body == SCRIPT_HELP + '\n\n' + effect_reference()
    assert body.endswith(effect_reference(language))


@pytest.mark.parametrize('kind', tuple(effect_controls()))
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_effect_reference_retains_canonical_codes_and_numeric_bounds(kind, language):
    lines = effect_reference(language).splitlines()
    start = lines.index(kind)
    block = lines[start + 1:]
    block = block[:block.index('')] if '' in block else block
    controls = effect_controls()[kind]
    if not controls:
        assert block == (['  Використовує обмежені типові налаштування FFmpeg.']
                         if language == 'uk' else ['  Uses the bounded FFmpeg default settings.'])
        return
    assert len(block) == len(controls)
    for line, (name, spec) in zip(block, controls.items()):
        default, minimum, maximum, unit = (spec[key] for key in ('default', 'minimum', 'maximum', 'unit'))
        expected = (f'  {name}: типове значення {default}; від {minimum} до {maximum} {unit}'
                    if language == 'uk' else f'  {name}: default {default}; {minimum} to {maximum} {unit}')
        assert line == expected


@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_chain_summary_is_localized_without_mutating_effect(enabled, language):
    effect = Effect('gain', (('gain_db', -6.25),), enabled=enabled)
    summary = effect_summary(effect, language)
    state = ('увімкнено' if enabled else 'обхід') if language == 'uk' else ('enabled' if enabled else 'bypassed')
    assert summary == f'gain — {state}: gain db -6.25'
    assert effect == Effect('gain', (('gain_db', -6.25),), enabled=enabled)
    default = effect_summary(Effect('declick'), language)
    assert default == ('declick — увімкнено: початкові типові параметри' if language == 'uk'
                       else 'declick — enabled: original defaults')


@pytest.mark.parametrize('key,values,expected', [
    ('Role: {name}', {'name': 'Ірина & Alice {role}'}, 'Роль: Ірина & Alice {role}'),
    ('Parameters for {kind} on {role}', {'kind': 'gain', 'role': 'Ірина {role}'},
     'Параметри ефекту gain для Ірина {role}'),
    ('Preset "{name}" saved separately. The project draft is not yet changed.',
     {'name': 'Ω {name} &'}, 'Пресет «Ω {name} &» збережено окремо. Чернетка проєкту ще не змінена.'),
    ('Preset "{name}" replaces the pending chain for {target}. Apply changes to keep it.',
     {'name': 'Ω {name}', 'target': 'Alice & Ірина'},
     'Пресет «Ω {name}» замінює очікуваний ланцюг для Alice & Ірина. Застосуйте зміни, щоб зберегти його.'),
])
def test_localized_templates_preserve_external_values(key, values, expected):
    assert studio_text('uk', key, **values) == expected
    assert studio_text('en', key, **values) == key.format(**values)


def test_effect_file_filter_retains_extension_and_unknown_errors_are_verbatim():
    assert studio_text('uk', 'Effect presets (*.json)|*.json') == 'Пресети ефектів (*.json)|*.json'
    error = 'FFmpeg error C:\\Ω\\{file}.wav'
    assert studio_text('uk', error) == error


def test_studio_translation_templates_keep_format_contract():
    formatter = Formatter()
    for source, translated in _UK.items():
        fields = lambda value: sorted((field, spec, conv) for _, field, spec, conv in formatter.parse(value)
                                      if field is not None)
        assert fields(source) == fields(translated), source

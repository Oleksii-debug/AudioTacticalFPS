"""Per-book presets bind inert reviewed settings, never a later UI selection."""
from types import SimpleNamespace

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService
from carr_library.audio.book_plan import capture_plan
from carr_library.audio.builtin_effect_presets import builtin_effect_presets
from carr_library.ui.book_batch_dialog import BookBatchDialog, BookWorkspace, _BOOK_UK, review_text
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.audio.test_book_plans import library


def preset_view(index, *, language='en'):
    view = BookBatchDialog.__new__(BookBatchDialog)
    view.frame = SimpleNamespace(ui_language=language)
    view.tr = dialog_translator(view.frame, _BOOK_UK)
    view.voices = ({'id': 'fixture:uk'},)
    view.voice = SimpleNamespace(GetSelection=lambda: 0)
    view.builtin_effect_presets = builtin_effect_presets()
    view.effect_presets = view.builtin_effect_presets
    view.effect_preset = SimpleNamespace(
        GetSelection=lambda: index,
        GetStringSelection=lambda: view.effect_presets[index - 1].name if 1 <= index <= len(view.effect_presets) else view.tr('No effects'))
    for name, value in {'language': 'uk', 'voice_rate': '2', 'pitch': '-1', 'volume': '0.8',
                        'pan': '-0.25', 'characters': '10000', 'pattern': '',
                        'template': '{index:04d} - {book} - {part}', 'first': '', 'last': ''}.items():
        setattr(view, name, SimpleNamespace(GetValue=lambda value=value: value))
    view.ignore_case = SimpleNamespace(GetValue=lambda: False)
    for name, value in {'mode': 'document', 'format': 'wav', 'rate': '8000'}.items():
        setattr(view, name, SimpleNamespace(GetStringSelection=lambda value=value: value))
    view.preview_values = []
    view.effect_preset_preview = SimpleNamespace(ChangeValue=view.preview_values.append)
    return view


@pytest.mark.parametrize('index', range(4))
def test_selected_preset_binds_exact_role_effects_without_changing_voice_controls(index):
    view = preset_view(index)
    # Display text is not the saved preset identity; retain the typed model name.
    view.effect_preset.GetStringSelection = lambda: 'Localized display label only'
    settings = view.settings()
    role = settings['role']
    assert settings['preset_name'] == ('' if index == 0 else builtin_effect_presets()[index - 1].name)
    assert role.effects == (() if index == 0 else builtin_effect_presets()[index - 1].effects)
    assert (role.voice, role.language, role.rate, role.pitch, role.volume, role.pan) == (
        'fixture:uk', 'uk', 2, -1, 0.8, -0.25)


@pytest.mark.parametrize('index', (-1, 4, 99))
def test_absent_or_stale_preset_selection_refuses_capture(index):
    with pytest.raises(ValueError, match='preset'):
        preset_view(index).settings()


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_preset_preview_lists_exact_numeric_chain_and_starts_no_work(language):
    view = preset_view(2, language=language)
    view.preset_changed()
    preview = view.preview_values[-1]
    for text in ('Далекий голос / Distant voice', 'frequency 100', 'frequency 2600',
                 'gain db -9', 'room ms 40', 'decay 0.4', 'mix 0.35'):
        assert text in preview
    assert ('увімкнено' if language == 'uk' else 'enabled') in preview
    assert not hasattr(view, 'groups') and not hasattr(view, 'library')


def test_no_effects_preview_is_localized_and_stale_selection_is_explicit():
    view = preset_view(0, language='uk')
    view.preset_changed()
    assert view.preview_values == ['Пресет ефектів: Без пресета ефектів\nБез звукових ефектів.']
    view.effect_preset = SimpleNamespace(GetSelection=lambda: -1)
    # The received dialog reports a refused selection through its ordinary
    # guarded dispatcher; the passive preview never performs work itself.
    view.busy = False
    view.guard = lambda: None
    diagnostics = []
    view.report = lambda message: diagnostics.append(view._text(str(message)))
    view.dispatch('preset_changed')
    assert diagnostics == ['Виберіть пресет ефектів або явно виберіть «Без пресета ефектів».']


def test_each_real_saved_book_keeps_its_preset_after_other_selection_and_reopen(library, tmp_path):
    app, scope, first, second = library
    view = preset_view(1)
    first_plan = capture_plan(app, scope, first['edition'], **view.settings())
    first_bytes = first_plan.to_dict()
    view.effect_preset = SimpleNamespace(GetSelection=lambda: 0)
    second_plan = capture_plan(app, scope, second['edition'], **view.settings())
    assert first_plan.to_dict() == first_bytes
    assert first_plan.role.effects == builtin_effect_presets()[0].effects
    assert second_plan.role.effects == ()
    books = BookAudioService(app, scope)
    state = BookWorkspace(BookBatchService(books))
    state.add(first_plan)
    state.add(second_plan)
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    _, batch, plans, outputs = state.snapshot()
    reviewed = state.service.review(batch, outputs, plans=plans)
    state.service.prepare(batch, outputs, plans=plans, approval=reviewed.fingerprint)
    state.load(batch.id)
    assert tuple(row['plan'].role.effects for row in state.rows) == (first_plan.role.effects, ())
    assert all(row['output'] is None for row in state.rows)
    assert state.rows[0]['plan'].source == first_plan.source
    assert state.rows[0]['plan'].fingerprint == first_plan.fingerprint
    report = review_text(batch, plans, reviewed, tr=view.tr, language='en')
    assert '1. highpass' in report and 'frequency 80' in report
    assert 'gain db 3' in report

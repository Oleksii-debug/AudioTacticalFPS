"""Ordinary batch settings persist inert per-book snapshots; no native/audio claim."""
from hashlib import sha256
from types import SimpleNamespace

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService
from carr_library.audio.book_plan import capture_plan
from carr_library.audio.builtin_effect_presets import builtin_effect_presets
from carr_library.audio.effect_editing import EffectPreset
from carr_library.audio.models import Effect
from carr_library.ui.book_batch_dialog import (
    BookBatchDialog, BookWorkspace, _BOOK_UK, review_text,
)
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.audio.test_book_plans import library


class Choice:
    def __init__(self, items, selected=0):
        self.items, self.selected = list(items), selected

    def GetSelection(self):
        return self.selected

    def SetSelection(self, selected):
        self.selected = selected

    def GetStringSelection(self):
        return self.items[self.selected]

    def SetItems(self, items):
        self.items = list(items)


class Text:
    def __init__(self, value=''):
        self.value = value

    def GetValue(self):
        return self.value

    def ChangeValue(self, value):
        self.value = value


def settings_view(library, language='en'):
    view = BookBatchDialog.__new__(BookBatchDialog)
    view.library, view.scope = library[0], (library[1], None)
    view.frame = SimpleNamespace(library=view.library, active=view.scope,
                                 ui_language=language, _closing=False)
    view.alive, view.busy = True, False
    view.dialog = object()
    view.tr = dialog_translator(view.frame, _BOOK_UK)
    view.voices = ({'id': 'fixture:uk'}, {'id': 'fixture:en'})
    view.voice = Choice(['Ukrainian', 'English'])
    view.language, view.voice_rate, view.pitch = Text('uk'), Text('1'), Text('0')
    view.volume, view.pan = Text('0.8'), Text('-0.2')
    view.mode, view.format, view.rate = Choice(['document']), Choice(['wav', 'flac']), Choice(['8000'])
    view.characters, view.pattern, view.template = Text('10000'), Text(), Text('{index:04d} - {book} - {part}')
    view.ignore_case = SimpleNamespace(GetValue=lambda: False)
    view.first, view.last = Text(), Text()
    view.builtin_effect_presets = builtin_effect_presets()
    view.effect_presets = view.builtin_effect_presets
    # These settings-only tests execute the owned worker immediately; the
    # ordinary dialog tests exercise real begin/Stop/scope/close fencing.
    view.begin = lambda label, operation, done: done(operation())
    view.effect_preset = Choice(['No effect preset', *(preset.name for preset in view.effect_presets)])
    view.effect_preset_preview, view.report_box = Text(), Text()
    return view


def picker(view, path, *, accepted=True):
    destroyed = []
    prompt = SimpleNamespace(ShowModal=lambda: int(accepted), GetPath=lambda: str(path),
                             Destroy=lambda: destroyed.append(True))
    view.wx = SimpleNamespace(ID_OK=1, NOT_FOUND=-1, FD_OPEN=2, FD_FILE_MUST_EXIST=4,
                               FileDialog=lambda *args, **kwargs: prompt)
    return destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_each_review_retains_its_preset_voice_and_format_after_save_reopen(library, tmp_path, language):
    view = settings_view(library, language)
    books = BookAudioService(library[0], library[1])
    state = BookWorkspace(BookBatchService(books))
    before = {path.name: sha256(path.read_bytes()).hexdigest()
              for path in library[0].assets_dir.iterdir()}
    presets = builtin_effect_presets()
    view.effect_preset.SetSelection(1)
    view.preset_changed()
    assert presets[0].name in view.effect_preset_preview.GetValue()
    first = capture_plan(library[0], library[1], library[2]['edition'], **view.settings())
    state.add(first)
    view.effect_preset.SetSelection(2)
    view.voice.SetSelection(1)
    view.language.ChangeValue('en')
    view.format.SetSelection(1)
    second = capture_plan(library[0], library[1], library[3]['edition'], **view.settings())
    state.add(second)
    view.effect_preset.SetSelection(0)
    assert view.settings()['role'].effects == () and view.settings()['preset_name'] == ''
    assert first.role.effects == presets[0].effects and first.preset_name == presets[0].name
    assert second.role.effects == presets[1].effects and second.preset_name == presets[1].name
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    _, batch, plans, outputs = state.snapshot()
    reviewed = state.service.review(batch, outputs, plans=plans)
    preview = review_text(batch, plans, reviewed, tr=view.tr, language=language)
    assert presets[0].name in preview and presets[1].name in preview
    assert 'highpass' in preview and 'reverb' in preview
    assert ('Пресет ефектів:' if language == 'uk' else 'Effect preset:') in preview
    state.service.prepare(batch, outputs, plans=plans, approval=reviewed.fingerprint)
    state.load(batch.id)
    reopened = tuple(row['plan'] for row in state.rows)
    assert [plan.to_dict() for plan in reopened] == [first.to_dict(), second.to_dict()]
    assert [(plan.role.voice, plan.format) for plan in reopened] == [('fixture:uk', 'wav'), ('fixture:en', 'flac')]
    assert all(plan.project(1).roles == (plan.role,) for plan in reopened)
    assert all(row['output'] is None for row in state.rows) and state.reviewed is None
    assert before == {path.name: sha256(path.read_bytes()).hexdigest()
                      for path in library[0].assets_dir.iterdir()}


def test_saved_custom_preset_is_a_snapshot_not_an_external_file_reference(library, tmp_path):
    view = settings_view(library, 'uk')
    preset = EffectPreset('Мій тихий голос', (Effect('gain', (('gain_db', -4),)),
                                             Effect('highpass', (('frequency', 120),), enabled=False)))
    path = tmp_path / 'Мій пресет.json'
    path.write_text(preset.to_text(), encoding='utf-8')
    destroyed = picker(view, path)
    view.dispatch('load_preset')
    assert destroyed and view.selected_effect_preset() == preset
    plan = capture_plan(library[0], library[1], library[2]['edition'], **view.settings())
    books = BookAudioService(library[0], library[1])
    books.save(plan)
    path.write_text(EffectPreset(preset.name, (Effect('gain', (('gain_db', 8),)),)).to_text(), encoding='utf-8')
    reopened = books.load(plan.id)
    assert reopened.preset_name == preset.name and reopened.role.effects == preset.effects
    assert str(path) not in str(reopened.to_dict())
    assert reopened.project(1).roles == (plan.role,)
    assert reopened.role.effects[1].enabled is False


def test_cancelled_picker_retains_choice_but_invalid_replacement_revokes_it(library, tmp_path):
    view = settings_view(library)
    view.effect_preset.SetSelection(2)
    view.preset_changed()
    before = view.effect_preset_preview.GetValue()
    path = tmp_path / 'invalid.json'
    path.write_text('{"schema":"not-a-preset"}', encoding='utf-8')
    cancelled = picker(view, path, accepted=False)
    view.dispatch('load_preset')
    assert cancelled and view.effect_preset.GetSelection() == 2
    assert view.effect_preset_preview.GetValue() == before
    confirmed = picker(view, path)
    view.dispatch('load_preset')
    assert confirmed and view.effect_preset.GetSelection() == -1
    with pytest.raises(ValueError, match='Choose an effect preset'):
        view.settings()
    view.effect_preset.SetSelection(0)
    view.dispatch('preset_changed')
    assert view.settings()['role'].effects == ()
    assert 'No audio effects.' in view.effect_preset_preview.GetValue()


def test_source_scope_is_rechecked_after_preset_file_picker(library, tmp_path):
    view = settings_view(library)
    view.effect_preset.SetSelection(1)
    destroyed = picker(view, tmp_path / 'not-read.json')
    # The path is captured while the dialog is owned; guard runs before the
    # actual loader. A changed scope must leave the previous choice untouched.
    view.wx.FileDialog = lambda *args, **kwargs: SimpleNamespace(
        ShowModal=lambda: (setattr(view.frame, 'library', object()), 1)[1],
        GetPath=lambda: str(tmp_path / 'not-read.json'), Destroy=lambda: destroyed.append(True))
    view.dispatch('load_preset')
    assert destroyed and view.effect_preset.GetSelection() == 1
    assert 'active library changed' in view.report_box.GetValue()

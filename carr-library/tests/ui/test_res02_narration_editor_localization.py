"""Native reading-editor callbacks retain source and revision authority in UK/EN."""
import itertools
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

from carr_library.reader.narration import NarrationStore, new_project
from carr_library.ui import narration_editor as ui
from carr_library.ui.narration_editor_labels import editor_translator, provenance_text, status_text


class Dialogs:
    def __init__(self, *, choices=(), texts=(), fields=()):
        self.choices, self.texts, self.field_values = map(iter, (choices, texts, fields))
        self.seen_choices, self.seen_texts, self.seen_fields, self.seen_shows = [], [], [], []

    def choose(self, parent, title, label, choices):
        self.seen_choices.append((title, label, tuple(choices)))
        return next(self.choices)

    def text(self, parent, title, label, value='', **kwargs):
        self.seen_texts.append((title, label, value, kwargs))
        return next(self.texts)

    def fields(self, parent, title, fields):
        self.seen_fields.append((title, tuple(fields)))
        return next(self.field_values)

    def show(self, parent, title, text):
        self.seen_shows.append((title, text))


def open_view(monkeypatch, store, project, language, ready, *, dialogs=None, files=(),
              studio_factory=None, guard=lambda: None):
    ids, queue = itertools.count(1), []
    seen = NS(buttons=[], texts=[], files=[], dialogs=[], timers=[])
    paths = iter(files)

    class Window:
        def __init__(self, parent=None, *, value='', style=0, label='', title='', **kwargs):
            self.parent, self.style, self.label, self.title = parent, style, label, title
            self.value = value.replace('\r\n', '\n')
            self.handlers, self.identity, self.enabled = {}, next(ids), True
            self.name, self.selection, self.position, self.destroyed = '', (0, 0), 0, False
        def GetParent(self): return self.parent
        def Bind(self, event, handler, *args, **kwargs): self.handlers[event] = handler
        def Enable(self, value=True): self.enabled = bool(value)
        def IsEnabled(self): return self.enabled
        def GetId(self): return self.identity
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value.replace('\r\n', '\n')
        def SetValue(self, value):
            self.ChangeValue(value)
            self.handlers['text'](NS(Skip=lambda: None))
        def GetWindowStyleFlag(self): return self.style
        def SetWindowStyleFlag(self, value): self.style = value
        def SetName(self, value): self.name = value
        def SetMinSize(self, value): pass
        def SetInsertionPoint(self, value): self.position = value
        def GetInsertionPoint(self): return self.position
        def GetRange(self, first, last): return self.value[first:last]
        def GetSelection(self): return self.selection
        def SetSelection(self, first, last): self.selection = first, last
        def ShowPosition(self, value): self.position = value
        def SetFocus(self): seen.focus = self
        def SetTitle(self, value): self.title = value
        def SetAcceleratorTable(self, value): self.accelerators = value
        def SetSizer(self, value): pass
        def SetEscapeId(self, value): self.escape = value
        def EndModal(self, value): pass
        def Destroy(self): self.destroyed = True
        def ShowModal(self):
            while queue:
                queue.pop(0)()
            return 1

    def factory(bucket):
        def make(*args, **kwargs):
            control = Window(*args, **kwargs)
            bucket.append(control)
            return control
        return make

    class Picker(Window):
        def __init__(self, parent, title, **kwargs):
            super().__init__(parent, title=title, **kwargs)
            self.options, self.path = kwargs, next(paths)
            seen.files.append(self)
        def GetPath(self): return str(self.path)
        def ShowModal(self): return 1 if self.path is not None else 0

    class Timer:
        def __init__(self, *args): self.running = False; seen.timers.append(self)
        def StartOnce(self, *args): self.running = True
        def Stop(self): self.running = False

    constants = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
        'LEFT', 'RIGHT', 'TOP', 'BOTTOM', 'ALL', 'EXPAND', 'TE_MULTILINE',
        'TE_READONLY', 'TE_PROCESS_TAB', 'ACCEL_CTRL', 'ACCEL_SHIFT', 'ACCEL_ALT',
        'ACCEL_NORMAL', 'WXK_F3', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_SAVE')
    wx = NS(**{name: 1 << index for index, name in enumerate(constants)},
        Dialog=factory(seen.dialogs), TextCtrl=factory(seen.texts), StaticText=Window,
        Button=factory(seen.buttons), FileDialog=Picker,
        BoxSizer=lambda *args: NS(Add=lambda *args, **kwargs: None),
        WrapSizer=lambda *args: NS(Add=lambda *args, **kwargs: None),
        Timer=Timer, ID_OK=1, EVT_BUTTON='button', EVT_MENU='menu', EVT_TIMER='timer',
        EVT_CLOSE='close', EVT_TEXT='text', EVT_WINDOW_DESTROY='destroy',
        EVT_SYS_COLOUR_CHANGED='system-colour', AcceleratorTable=lambda rows: rows,
        CallAfter=lambda action, *args: queue.append(lambda: action(*args)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    frame = NS(ui_language=language)
    parent = NS(GetParent=lambda: frame)
    def on_ready(dialog, controller, controls):
        seen.controller, seen.controls = controller, controls
        ready(seen, dialog, controller, controls)
    result = ui.open_narration_editor(parent, store, project, dialogs=dialogs or Dialogs(), guard=guard,
        on_ready=on_ready, studio_factory=studio_factory,
        appearance_factory=lambda *args, **kwargs: NS(notice='', close=lambda: None))
    assert seen.dialogs[0].destroyed
    assert all(not timer.running for timer in seen.timers)
    return result, seen


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_editor_names_normalize_save_and_history_keep_raw_source(monkeypatch, tmp_path, language):
    root = tmp_path / 'library'
    root.mkdir()
    store = NarrationStore(root)
    original = '  Exact {source} & text.\r\n\r\n\r\nДругий  рядок.\r\n'
    project = new_project(original, title='Назва {title} & original')
    dialogs = Dialogs(choices=(1,))
    uk = language == 'uk'

    def ready(seen, dialog, controller, controls):
        assert dialog.ui_language == language
        assert dialog.title == ('Копія для читання — ' if uk else 'Reading copy — ') + project.title
        assert controls['editor'].name == ('Редагована копія для читання (не джерело цитат)' if uk else
                                           'Editable reading copy (not quotation evidence)')
        assert controls['original'].name == ('Початковий текст (лише читання)' if uk else 'Original text (read only)')
        assert controls['save'].name == ('Зберегти проєкт (Ctrl+S)' if uk else 'Save project (Ctrl+S)')
        assert controls['close'].name == ('Закрити' if uk else 'Close')
        assert all(button.name and '&' not in button.name for button in seen.buttons)
        assert controls['editor'].GetValue() == original.replace('\r\n', '\n')
        controls['normalize'].handlers['button']()
        assert controller.project.revisions[-1].label == 'Normalize spacing'
        assert controller.project.original_text == original
        assert ('Застосовано до копії для читання.' if uk else 'Applied to reading copy.') in controls['status'].GetValue()
        controls['save'].handlers['button']()
        assert controls['status'].GetValue() == ('Проєкт читання збережено. Початкове джерело не змінено.' if uk else
                                                 'Reading project saved. Original source unchanged.')
        controls['compare'].handlers['button']()
        report = dialogs.seen_shows[-1][1]
        assert project.original_sha256 in report
        assert ('Похідний діапазон не підтверджує' if uk else 'no claim of exact source-word alignment') in report
        if not uk:
            assert report == ui.comparison_text(controller.candidate())
        controls['close'].handlers['button']()

    result, seen = open_view(monkeypatch, store, project, language, ready, dialogs=dialogs)
    assert result.original_text == original and result.title == project.title
    assert store.load(project.id)[0] == result
    assert result.revisions[-1].label == 'Normalize spacing'
    assert dialogs.seen_choices[0][0] == ('Нормалізація пробілів' if uk else 'Normalize spacing')
    assert dialogs.seen_choices[0][2] == (('Прочитати запропонований текст', 'Застосувати запропоновану зміну', 'Скасувати') if uk else
                                        ('Read the proposed text', 'Apply the proposed change', 'Cancel'))
    assert dialogs.seen_shows[-1][0] == ('Порівняння оригіналу й копії для читання' if uk else 'Original and reading-copy comparison')
    # Keyboard command identities stay on the same buttons in both locales.
    assert seen.dialogs[0].accelerators[0][2] == seen.controls['save'].GetId()


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_rule_form_retains_patterns_scope_and_saved_revision_labels(monkeypatch, tmp_path, language):
    root = tmp_path / 'library'
    root.mkdir()
    store, project = NarrationStore(root), new_project('Source {raw} & text')
    values = {'written': r'(Source)\s+', 'spoken': r'\1 {spoken} & ', 'language': 'en-US', 'voice_id': 'voice:{ID}&raw'}
    dialogs = Dialogs(choices=(3,), fields=(values,))
    uk = language == 'uk'

    def ready(seen, dialog, controller, controls):
        seen.buttons[5].handlers['button']()
        rule, = controller.project.rules
        assert (rule.written, rule.spoken, rule.language, rule.voice_id) == (
            values['written'], values['spoken'], 'en-US', 'voice:{ID}&raw')
        assert rule.regex and rule.ignore_case and rule.language_scope
        assert controller.pending_text == project.original_text
        assert controls['status'].GetValue() == ('Заміну для вимови додано. Перегляньте зміни перед застосуванням.' if uk else
                                                 'Pronunciation replacement added. Preview before applying.')
        controls['save'].handlers['button']()
        controls['close'].handlers['button']()

    result, _ = open_view(monkeypatch, store, project, language, ready, dialogs=dialogs)
    assert result.original_text == project.original_text
    assert result.revisions == project.revisions
    assert result.rules[0].written == values['written']
    assert tuple(key for key, _, _, _ in dialogs.seen_fields[0][1]) == ('written', 'spoken', 'language', 'voice_id')
    assert dialogs.seen_fields[0][0] == ('Додати заміну для вимови' if uk else 'Add pronunciation replacement')
    assert dialogs.seen_choices[0][2][-1] == ('Регулярний вираз, без урахування регістру' if uk else 'Regular expression, ignore case')


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_save_as_and_export_keep_user_title_path_and_exact_bytes(monkeypatch, tmp_path, language):
    root = tmp_path / 'library'
    root.mkdir()
    store, project = NarrationStore(root), new_project('Unchanged {source}\r\n')
    title, output = 'Save project and close {user title}', tmp_path / 'Експорт {copy}.txt'
    dialogs = Dialogs(texts=(title,))
    uk = language == 'uk'

    def ready(seen, dialog, controller, controls):
        controls['save'].handlers['button']()
        controls['save_as'].handlers['button']()
        assert controller.project.title == title and controller.project.id != project.id
        assert dialog.title.endswith(title)
        seen.buttons[10].handlers['button']()
        assert output.read_bytes() == project.original_text.encode('utf-8')
        assert controls['status'].GetValue().startswith('Текст для читання експортовано' if uk else 'UTF-8 reading text exported')
        controls['save_all'].handlers['button']()
        assert controls['status'].GetValue() == ('Незбережених чернеток немає. Завершені зміни вже збережено.' if uk else
                                                 'No unsaved drafts. Completed changes are already stored.')
        controls['close'].handlers['button']()

    result, seen = open_view(monkeypatch, store, project, language, ready, dialogs=dialogs, files=(output,))
    assert result.title == title and result.original_text == project.original_text
    assert store.load(project.id)[0].title == project.title
    assert seen.files[0].destroyed and seen.files[0].path == output
    assert seen.files[0].title == ('Експорт тексту для читання в UTF-8' if uk else 'Export UTF-8 reading text')
    assert dialogs.seen_texts[0][2] == project.title


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_unsaved_close_cancel_keeps_edits_and_localizes_options(monkeypatch, tmp_path, language):
    root = tmp_path / 'library'
    root.mkdir()
    store, project = NarrationStore(root), new_project('Exact source')
    dialogs = Dialogs(choices=(2, 1))
    edited = 'Changed {copy} & words'
    uk = language == 'uk'

    def ready(seen, dialog, controller, controls):
        controls['editor'].SetValue(edited)
        controls['close'].handlers['button']()
        assert controller.pending_text == edited and not dialog.destroyed
        assert not (root / 'narration-projects').exists()
        controls['close'].handlers['button']()

    result, _ = open_view(monkeypatch, store, project, language, ready, dialogs=dialogs)
    assert store.load(project.id, draft=True)[0].current_text == edited
    assert result.original_text == 'Exact source'
    assert dialogs.seen_choices[0][0] == ('Незбережена копія для читання' if uk else 'Unsaved reading copy')
    assert dialogs.seen_choices[0][2] == (('Зберегти проєкт і закрити', 'Зберегти чернетку для відновлення й закрити', 'Продовжити редагування') if uk else
                                        ('Save project and close', 'Keep recovery draft and close', 'Keep editing'))


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_recovery_picker_retains_project_identity_title_and_digest(monkeypatch, tmp_path, language):
    root = tmp_path / 'library'
    root.mkdir()
    store, project = NarrationStore(root), new_project('Original', title='Cancel {title} & raw')
    controller = ui.NarrationController(store, project)
    controller.save()
    controller.set_text('Recovered {text}')
    controller.autosave()
    dialogs, opened = Dialogs(choices=(0, 0)), []
    monkeypatch.setattr(ui, 'open_narration_editor', lambda *args, **kwargs: opened.append((args, kwargs)))
    ui.show_narration_projects(NS(ui_language=language), store, dialogs=dialogs)
    assert opened[0][0][2].current_text == 'Recovered {text}'
    assert opened[0][0][2].id == project.id
    assert opened[0][1]['expected_digest'] == controller.saved_digest
    assert opened[0][1]['draft_digest'] == controller.draft_digest
    choice = dialogs.seen_choices[0][2][0]
    assert choice.startswith(project.title) and choice.endswith(project.id)
    assert ('чернетка для відновлення' if language == 'uk' else 'recovery draft') in choice


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_provenance_and_warning_keep_opaque_identifiers_and_errors(language):
    tr = editor_translator(NS(ui_language=language))
    path = 'C:/Private {path}/Оригінал.txt'
    project = new_project('Exact original', original_path=path)
    displayed = provenance_text(project, tr)
    assert path in displayed
    assert ('не є перевіреною цитатою' if language == 'uk' else 'not a verified quotation') in displayed
    if language == 'en':
        assert displayed == project.provenance
    diagnostic = 'Do not translate {error} & C:/raw/path'
    result = status_text(tr, 'Reading project saved. Original source unchanged. The recovery draft was retained: ' + diagnostic)
    assert result.endswith(diagnostic)
    assert ('Чернетку для відновлення залишено:' if language == 'uk' else 'recovery draft was retained:') in result
    assert status_text(tr, diagnostic) == diagnostic


@pytest.mark.parametrize('language', ('uk', 'en'))
def test_real_studio_handoff_inherits_nested_language_without_changing_text(monkeypatch, tmp_path, language):
    from carr_library.ui.audio_studio import _studio_text

    root = tmp_path / 'library'
    root.mkdir()
    original = 'Narration {text} & original\r\n'
    store, project = NarrationStore(root), new_project(original, title='Назва {title}')
    opened = []

    def factory(parent, controller):
        # Exercise the production Studio caption resolver with the actual
        # parent received by the editor's saved-project handoff.
        opened.append((parent, controller, _studio_text(NS(parent=parent), 'Audio Studio — Local only')))
        return NS(show=lambda: None)

    def ready(seen, dialog, controller, controls):
        controls['audio_studio'].handlers['button']()
        assert len(opened) == 1 and opened[0][0] is dialog
        assert opened[0][2] == ('Аудіостудія — лише локально' if language == 'uk' else 'Audio Studio — Local only')
        assert opened[0][1].script == original
        assert opened[0][1].draft.source_text == original
        assert store.load(project.id)[0].original_text == original
        controls['close'].handlers['button']()

    result, _ = open_view(monkeypatch, store, project, language, ready, studio_factory=factory)
    assert result.original_text == original and result.current_text == original


@pytest.mark.parametrize('language', ('en', 'uk', 'future', None))
def test_shared_language_lookup_keeps_nearest_supported_parent_and_cycle_fallback(language):
    from carr_library.ui.studio_dialog_language import dialog_language, dialog_translator

    owner = NS(ui_language='uk')
    child = NS(ui_language=language, GetParent=lambda: owner)
    nested = NS(GetParent=lambda: child)
    expected = language if language in ('en', 'uk') else 'uk'
    assert dialog_language(nested) == expected
    translate = dialog_translator(nested, {'Caption': 'Підпис'})
    assert translate('Caption') == ('Підпис' if expected == 'uk' else 'Caption')
    owner.GetParent = lambda: nested
    owner.ui_language = 'future'
    child.ui_language = None
    assert dialog_language(nested) == 'en'
    assert dialog_language(None) == 'en'
    # Existing translators still capture their original language, even if
    # parent properties later change or the parent graph becomes cyclic.
    assert translate('Caption') == ('Підпис' if expected == 'uk' else 'Caption')


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('reason,localized', [
    ('save completion was not confirmed', 'завершення збереження не підтверджено'),
    ('save failed; draft retained', 'збереження не вдалося; чернетку залишено'),
    ('the open document changed during saving', 'відкритий документ змінився під час збереження'),
])
def test_current_save_failure_reasons_keep_literal_labels_and_diagnostics(language, reason, localized):
    from carr_library.ui.narration_editor_labels import save_summary_text
    from carr_library.ui.save_all import SaveSummary

    unknown = 'Opaque error {literal} & C:/Україна/path'
    summary = SaveSummary(('Saved {literal}',),
                          (('Save All', reason), ('Cancel {label} & raw', unknown)), True)
    tr = editor_translator(NS(ui_language=language))
    result = save_summary_text(summary, tr)
    assert 'Save All: ' + (localized if language == 'uk' else reason) in result
    assert 'Cancel {label} & raw: ' + unknown in result
    assert summary.remaining == (('Save All', reason), ('Cancel {label} & raw', unknown))
    assert summary.cancelled and summary.saved == ('Saved {literal}',)
    if language == 'en':
        assert result == summary.message()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action,english,ukrainian', [
    ('save', '', ''),
    ('audio_studio', 'Audio Studio was not opened or could not finish: ',
     'Аудіостудія не відкрилася або не змогла завершити роботу: '),
    ('close', 'Reading copy remains open because saving did not complete. ',
     'Копія для читання залишається відкритою, оскільки збереження не завершилося. '),
    ('autosave', 'Recovery draft could not be saved. Your editor remains open: ',
     'Не вдалося зберегти чернетку для відновлення. Редактор залишається відкритим: '),
], ids=['save', 'audio-studio', 'close', 'autosave'])
@pytest.mark.parametrize('error_type,diagnostic,localized', [
    (ValueError, 'The library changed. Open the reading copy again.',
     'Бібліотека змінилася. Відкрийте копію для читання знову.'),
    (InterruptedError, 'Opening the reading copy was cancelled.',
     'Відкриття копії для читання скасовано.'),
], ids=['scope-changed', 'cancelled'])
def test_owned_guard_failure_is_localized_by_editor_and_retry_preserves_source(
        monkeypatch, tmp_path, language, action, english, ukrainian,
        error_type, diagnostic, localized):
    root = tmp_path / 'library'
    root.mkdir()
    store = NarrationStore(root)
    original = 'Original {literal} Ω / Knižnica'
    project = new_project(original)
    refused = False
    edited = 'Retained reading edit {literal} Ω'

    def guard():
        if refused:
            raise error_type(diagnostic)

    def ready(seen, dialog, controller, controls):
        nonlocal refused
        controls['editor'].SetValue(edited)
        refused = True
        if action == 'autosave':
            dialog.handlers['timer'](None)
        else:
            controls[action].handlers['button']()
        expected = ukrainian + localized if language == 'uk' else english + diagnostic
        assert controls['status'].GetValue() == expected
        assert not dialog.destroyed and controls['editor'].GetValue() == edited
        assert controller.pending_text == original
        assert controller.project.original_text == original and controller.saved_digest is None
        assert not (root / 'narration-projects').exists()
        refused = False
        controls['save'].handlers['button']()
        assert controls['status'].GetValue() == (
            'Проєкт читання збережено. Початкове джерело не змінено.' if language == 'uk'
            else 'Reading project saved. Original source unchanged.')
        controls['close'].handlers['button']()

    result, _ = open_view(monkeypatch, store, project, language, ready,
                          dialogs=Dialogs(choices=(0,)), guard=guard)
    saved, _ = store.load(project.id)
    assert saved == result and saved.original_text == original and saved.current_text == edited

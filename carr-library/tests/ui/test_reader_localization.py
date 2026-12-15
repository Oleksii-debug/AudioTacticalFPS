"""Reader UI language at real source/state and PCM boundaries; native probes are separate."""
from hashlib import sha256
from string import Formatter
from types import MethodType, SimpleNamespace

import pytest

from carr_library.ui.live_reading import LiveReadingDialog
from carr_library.ui.reader_labels import UK, reader_text, reader_translator
from carr_library.ui.reading_shortcuts import ReaderKeyboardAdapter
from carr_library.ui.studio_dialog_language import accessible_caption
from tests.ui.test_live_reading import window as live_window, drain
from tests.ui.test_reader_command_dispatch import reader
from tests.ui.test_reading_desk_actions import source, Frame, Dialogs


@pytest.mark.parametrize('language, expected', [('en', 'Read aloud'), ('uk', 'Читати вголос')])
def test_nested_dialog_uses_owner_language_and_preserves_authored_template_values(language, expected):
    frame = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: frame)
    authored = 'Source {rate!r}: Україна 😀 & <tag>\r\nExact.'
    assert accessible_caption(reader_text(parent, '&Read aloud')) == expected
    assert reader_text(parent, 'Read aloud — {title}', title=authored).endswith(authored)
    assert reader_text(parent, authored) == authored
    assert frame.ui_language == language


def test_unknown_owner_and_parent_cycle_keep_the_english_default():
    cycle = SimpleNamespace(ui_language='unrecognized')
    cycle.GetParent = lambda: cycle
    assert reader_text(cycle, 'Reading operation status') == 'Reading operation status'


def test_translations_preserve_all_format_fields_and_numeric_precision():
    def fields(value):
        return [(name, spec, conversion) for _, name, spec, conversion in Formatter().parse(value)
                if name is not None]
    for source, translated in UK.items():
        assert fields(source) == fields(translated), source


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('message, translated', [
    ('Choose a regular local file without links.',
     'Виберіть звичайний локальний файл без посилань.'),
    ('This document exceeds the configured loading memory budget.',
     'Цей документ перевищує встановлений ліміт пам’яті для завантаження.'),
    ('The selected document could not be opened safely.',
     'Не вдалося безпечно відкрити вибраний документ.'),
    ('The selected document changed while opening.',
     'Вибраний документ змінився під час відкриття.'),
    ('The selected document changed while reading.',
     'Вибраний документ змінився під час читання.'),
])
def test_reading_state_import_worker_uses_captured_language_for_snapshot_errors(
        source, tmp_path, monkeypatch, language, message, translated):
    from carr_library.reader import narration_text
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.reading_desk import ReadingActions

    app, workspace, _, desk, _ = source
    state = ReadingState(app.root)
    state.remember(desk.page(2).location)
    before = state.path.read_bytes()
    target = tmp_path / 'reading-state.json'
    target.write_text(state.export_state(workspace), encoding='utf-8')
    frame = Frame(app, workspace)
    frame.ui_language = language
    pending = []
    frame.run_job = lambda title, operation, done: pending.append(operation)

    def rejected_snapshot(*args, **kwargs):
        raise ValueError(message) from OSError('Private local cause must not become the status.')

    monkeypatch.setattr(narration_text, 'read_document', rejected_snapshot)
    ReadingActions(frame, dialogs=Dialogs(path=target)).import_state()
    assert len(pending) == 1
    frame.ui_language = 'uk' if language == 'en' else 'en'
    with pytest.raises(ValueError) as failed:
        pending[0]()
    assert str(failed.value) == (translated if language == 'uk' else message)
    assert failed.value.__cause__ is None and failed.value.__suppress_context__
    assert state.path.read_bytes() == before


def test_ukrainian_page_display_keeps_exact_source_navigation_resume_and_guard(reader):
    reader.parent = SimpleNamespace(ui_language='uk')
    navigation = reader.controller.go(2)
    reader._page(navigation)
    assert reader.text.value == reader.source.raw.split('\f')[1]
    assert reader.source.state.resume(reader.source.workspace, reader.source.edition).index == 2
    assert 'Позиція читання 2 з 2.' in reader.location.value
    assert 'а не курсор програми екранного доступу' in reader.location.value
    assert reader.status.value.startswith('Місце в джерелі завантажено.')
    assert 'F1' in reader.status.value
    before = (reader.text.value, tuple(reader.controller.history))
    pending = reader.controller.go(1)
    reader.cancelled.set()
    with pytest.raises(TimeoutError):
        reader._page(pending)
    assert (reader.text.value, tuple(reader.controller.history)) == before
    assert reader.source.state.resume(reader.source.workspace, reader.source.edition).index == 2
    assert reader.source.library._selections == {}


def test_localized_reader_error_preserves_unknown_diagnostics_and_source(reader):
    reader.parent = SimpleNamespace(ui_language='uk')
    original = reader.text.value
    reader._error(ValueError('Open a reading position first.'))
    assert reader.status.value == 'Спочатку відкрийте позицію читання.'
    detail = 'Identity rejected: {"path":"private:{source}"}; Україна'
    reader._error(ValueError(detail))
    assert reader.status.value == detail
    assert reader.text.value == original and reader.status.focused


def test_keyboard_guide_reuses_existing_translation_without_changing_ids_or_bindings():
    from carr_library.ui.keyboard_settings import KeyboardManager
    manager = KeyboardManager(SimpleNamespace(ui_language='uk'))
    before = tuple((command.command_id, manager.shortcut(command.command_id))
                   for command in manager.registry.commands('reader'))
    adapter = ReaderKeyboardAdapter.__new__(ReaderKeyboardAdapter)
    adapter.manager = manager
    guide = adapter.guide()
    assert 'Читати вголос із цього джерела' in guide
    assert 'Read aloud from' not in guide
    assert tuple((command.command_id, manager.shortcut(command.command_id))
                 for command in manager.registry.commands('reader')) == before


def test_ukrainian_live_reader_status_keeps_real_pcm_span_and_explicit_voice_locale(live_window):
    view, registry, broker, queue, _, selected, _ = live_window
    frame = SimpleNamespace(ui_language='uk')
    view.parent = SimpleNamespace(GetParent=lambda: frame)
    messages = []
    view.status = SimpleNamespace(ChangeValue=messages.append)
    view._say = MethodType(LiveReadingDialog._say, view)
    source = view.source
    settings = view.session.settings
    view._prepare(False)
    drain(view, queue)
    excerpt = view.session.current
    assert excerpt is not None and excerpt.path.is_file() and excerpt.frames > 0
    assert messages[-1].startswith('Підготовлено символи 0–')
    assert 'часові мітки слів недоступні' in messages[-1]
    assert settings == view.session.settings and settings.language == 'en'
    assert settings.voice == 'fixture:voice'
    assert view.source == view.session.text == source
    assert excerpt.text_sha256 == sha256(source[excerpt.selection.start:excerpt.selection.end].encode('utf-8')).hexdigest()
    assert selected[-1] == (excerpt.selection.start, excerpt.selection.end)
    assert not view.playing and not view.player.calls
    view.where()
    assert messages[-1].startswith('Місце в джерелі 1 з 1.')
    assert 'а не вирівнювання на рівні слів' in messages[-1]
    view.close()
    drain(view, queue, predicate=lambda item: item.closed)
    assert not excerpt.path.exists() and broker.snapshot()['leases'] == []


def test_cleanup_warning_uses_captured_language_without_native_parent_access_on_worker(live_window):
    from threading import get_ident
    view, _, broker, queue, messages, _, _ = live_window
    ui_thread = get_ident()
    frame = SimpleNamespace(ui_language='uk')

    class NativeParent:
        def GetParent(self):
            assert get_ident() == ui_thread, 'A worker accessed the native parent.'
            return frame

    view.parent = NativeParent()
    view._translate = reader_translator(view.parent)

    def failed_checkpoint():
        raise OSError('Readonly {source} position')

    view.session.checkpoint = failed_checkpoint
    view.close()
    drain(view, queue, predicate=lambda item: item.closed)
    assert view.warning == 'Не вдалося зберегти останню завершену позицію курсора: Readonly {source} position'
    assert view.session is None and broker.snapshot()['leases'] == []

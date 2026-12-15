"""Real converted files continue into the existing saved reading-copy owner."""
from hashlib import sha256
from threading import Event
from types import SimpleNamespace

from docx import Document
import pytest

from carr_library.application import LibraryApp
from carr_library.conversion import ConversionService
from carr_library.reader.narration import NarrationStore, revise
from carr_library.ui import document_conversion as ui


@pytest.fixture
def converted(tmp_path):
    originals = tmp_path / 'Оригінали'
    originals.mkdir()
    docx = originals / 'Перша книжка.docx'
    document = Document()
    document.add_paragraph('First original marker. Ґанок їжак. Knižnica ľščť.')
    document.save(docx)
    html = originals / 'Друга книжка.html'
    html.write_text('<!doctype html><meta charset="utf-8"><p>Second original marker. '
                    'Україна ľščť.</p>', encoding='utf-8')
    before = {path: path.read_bytes() for path in (docx, html)}
    output = tmp_path / 'Готові тексти'
    output.mkdir()
    results = ConversionService(output, input_roots=(docx, html)).extract_many((docx, html))
    library = LibraryApp(tmp_path / 'Бібліотека')
    workspace = library.create_workspace('Перша')
    reports = []
    frame = SimpleNamespace(library=library, active=(workspace, None), _closing=False,
                            working=False, cancel_event=Event(), report=reports.append,
                            ui_language='uk')
    return frame, results, before, reports


def run_inline(frame, title, operation, *, done, failed):
    frame.cancel_event.clear()
    try:
        value = operation()
    except Exception as error:
        failed(error)
    else:
        done(value)


def test_real_conversion_selection_opens_and_reopens_existing_reading_copy(converted, monkeypatch):
    from carr_library.ui import narration_editor
    frame, results, originals, messages = converted
    selected = results[1]
    expected = selected.path.read_bytes().decode('utf-8')
    opened = []
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 1)

    def editor(parent, store, project, *, guard, on_ready):
        guard()
        assert parent is frame and isinstance(store, NarrationStore)
        assert project.original_text == expected
        assert 'Second original marker.' in project.original_text
        assert project.original_path == str(selected.path)
        assert project.source_location is None and project.workspace is None
        assert project.original_sha256 == selected.report['text_sha256']
        digest = store.save(project)
        edited = revise(project, project.current_text + '\nMy separate reading edit.')
        saved = store.save(edited, expected_digest=digest)
        reopened, actual = NarrationStore(frame.library.root).load(project.id)
        assert actual == saved and reopened == edited
        assert reopened.original_text == expected
        opened.append(project.id)

    monkeypatch.setattr(narration_editor, 'open_narration_editor', editor)
    frame.run_job = lambda title, operation, **callbacks: run_inline(frame, title, operation, **callbacks)
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert len(opened) == 1 and not messages
    assert frame.library.browse(frame.active[0]) == ()
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    assert selected.path.read_bytes().decode('utf-8') == expected
    for result in results:
        assert result.report['verified_for_quotation'] is False
        assert sha256(result.path.read_bytes()).hexdigest() == result.report['text_sha256']


def test_keep_completed_files_does_not_start_reader_or_save_project(converted, monkeypatch):
    frame, results, originals, messages = converted
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: None)
    frame.run_job = lambda *args, **kwargs: pytest.fail('Keeping files must not start a reading job.')
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert not (frame.library.root / 'narration-projects').exists()
    assert all(result.path.is_file() and result.report_path.is_file() for result in results)
    assert not messages and all(path.read_bytes() == raw for path, raw in originals.items())


@pytest.mark.parametrize('changed', ['text', 'report'])
def test_changed_completed_pair_is_preserved_and_refused_before_reader(converted, monkeypatch, changed):
    from carr_library.ui import narration_editor
    frame, results, originals, messages = converted
    result = results[0]
    path = result.path if changed == 'text' else result.report_path
    raw = path.read_bytes()
    path.write_bytes((b'X' + raw[1:]) if changed == 'text' else raw + b' ')
    changed_bytes = path.read_bytes()
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda *args, **kwargs: pytest.fail('Changed conversion reached the reader.'))
    frame.run_job = lambda title, operation, **callbacks: run_inline(frame, title, operation, **callbacks)
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert len(messages) == 1 and 'змінився' in messages[0]
    assert path.read_bytes() == changed_bytes
    assert not (frame.library.root / 'narration-projects').exists()
    assert all(path.read_bytes() == raw for path, raw in originals.items())


def test_library_change_during_choice_keeps_outputs_and_starts_no_reading_job(converted, monkeypatch):
    frame, results, originals, messages = converted
    selected_scope = frame.active
    other_workspace = frame.library.create_workspace('Інша')

    def choose(*args, **kwargs):
        frame.active = (other_workspace, None)
        return 0

    monkeypatch.setattr(ui, 'choose_completed_document', choose)
    frame.run_job = lambda *args, **kwargs: pytest.fail('Changed library must not start the reader.')
    ui.open_completed_documents(frame, results, library=frame.library, active=selected_scope)
    assert len(messages) == 1 and 'Бібліотека змінилася' in messages[0]
    assert not (frame.library.root / 'narration-projects').exists()
    assert all(result.path.is_file() and result.report_path.is_file() for result in results)


def test_cancel_after_preparation_does_not_open_a_late_reader(converted, monkeypatch):
    from carr_library.ui import narration_editor
    frame, results, originals, messages = converted
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda *args, **kwargs: pytest.fail('Cancelled result opened a late reader.'))

    def queued(title, operation, *, done, failed):
        value = operation()
        frame.cancel_event.set()
        done(value)

    frame.run_job = queued
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert len(messages) == 1 and 'скасовано' in messages[0]
    assert not (frame.library.root / 'narration-projects').exists()
    assert all(result.path.is_file() and result.report_path.is_file() for result in results)


def test_completed_text_keeps_exact_utf8_characters_and_cancel_precedes_read(tmp_path, monkeypatch):
    from carr_library.conversion import service
    source = tmp_path / 'Текст.txt'
    source.write_bytes('Ґанок\r\nKnižnica\fУкраїна\r'.encode('utf-8'))
    output = tmp_path / 'output'
    output.mkdir()
    result = ConversionService(output, input_roots=(source,)).extract(source, 'reading.txt')
    assert ui.completed_reading_project(result).original_text == source.read_bytes().decode('utf-8')
    monkeypatch.setattr(service, 'regular_file',
                        lambda *args, **kwargs: pytest.fail('Cancellation must precede file access.'))
    with pytest.raises(InterruptedError):
        ui.completed_reading_project(result, cancelled=lambda: True)


def test_document_conversion_action_hands_completed_results_to_the_reader(tmp_path, monkeypatch):
    from tests.conversion.test_conversion_ui import fake_ui
    source = tmp_path / 'Оригінал.txt'
    source.write_text('The completed document is ready to read.', encoding='utf-8')
    destination = tmp_path / 'output'
    destination.mkdir()
    library = LibraryApp(tmp_path / 'library')
    workspace = library.create_workspace('Current')
    frame = SimpleNamespace(library=library, active=(workspace, None), _closing=False,
                            working=False, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    frame.run_job = lambda title, operation, **callbacks: run_inline(frame, title, operation, **callbacks)
    received = []

    def continue_reading(parent, results, *, library, active):
        assert parent is frame and library is frame.library and active == frame.active
        assert len(results) == 1
        project = ui.completed_reading_project(results[0])
        assert project.original_text == source.read_text(encoding='utf-8')
        received.append(results[0])

    monkeypatch.setattr(ui, 'open_completed_documents', continue_reading)
    ui.convert_documents(frame)
    assert len(received) == 1 and received[0].report_path.is_file()


@pytest.mark.parametrize('initial', ['en', 'uk'])
def test_reading_handoff_uses_canonical_progress_title(converted, monkeypatch, initial):
    from carr_library.ui.progress_labels import caption
    frame, results, originals, messages = converted
    frame.ui_language = initial
    titles = []
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    frame.run_job = lambda title, operation, **callbacks: titles.append(title)
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert titles == ['Checking completed reading text']
    assert caption('en', titles[0]) == 'Checking completed reading text'
    assert caption('uk', titles[0]) == 'Перевірка готового тексту для читання'
    assert not messages


@pytest.mark.parametrize('initial,delivery,diagnostic,expected', [
    ('en', 'uk', 'Opening the reading copy was cancelled.',
     'Перетворені файли збережені. Не вдалося відкрити копію для читання: Відкриття копії для читання скасовано.'),
    ('uk', 'en', 'Opening the reading copy was cancelled.',
     'Converted files were kept. The reading copy could not open: Opening the reading copy was cancelled.'),
    ('en', 'uk', 'Зовнішній {literal} Ω / Knižnica',
     'Перетворені файли збережені. Не вдалося відкрити копію для читання: Зовнішній {literal} Ω / Knižnica'),
    ('uk', 'en', 'Зовнішній {literal} Ω / Knižnica',
     'Converted files were kept. The reading copy could not open: Зовнішній {literal} Ω / Knižnica'),
], ids=['cancel-en-to-uk', 'cancel-uk-to-en', 'literal-en-to-uk', 'literal-uk-to-en'])
def test_deferred_reading_handoff_error_uses_delivery_language(
        converted, monkeypatch, initial, delivery, diagnostic, expected):
    frame, results, originals, messages = converted
    frame.ui_language = initial
    pending = []
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    frame.run_job = lambda title, operation, **callbacks: pending.append(callbacks['failed'])
    before = {path: path.read_bytes() for result in results
              for path in (result.path, result.report_path)}
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert len(pending) == 1 and not messages
    frame.ui_language = delivery
    pending[0](RuntimeError(diagnostic))
    assert messages == [expected]
    assert all(path.read_bytes() == raw for path, raw in before.items())
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    assert not (frame.library.root / 'narration-projects').exists()


@pytest.mark.parametrize('initial,delivery', [('uk', 'en'), ('en', 'uk')])
@pytest.mark.parametrize('boundary', ['prepare', 'reader'])
@pytest.mark.parametrize('interruption', ['workspace', 'cancelled'])
def test_queued_reading_handoff_refusal_uses_delivery_language(
        converted, monkeypatch, initial, delivery, boundary, interruption):
    from carr_library.ui import narration_editor
    frame, results, originals, messages = converted
    frame.ui_language = initial
    pending = []
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    monkeypatch.setattr(narration_editor, 'open_narration_editor',
                        lambda *args, **kwargs: pytest.fail('A retired handoff opened the reader.'))
    frame.run_job = lambda title, operation, **callbacks: pending.append((operation, callbacks))
    before = {path: path.read_bytes() for result in results
              for path in (result.path, result.report_path)}
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    assert len(pending) == 1 and not messages
    operation, callbacks = pending[0]
    project = operation() if boundary == 'reader' else None
    if interruption == 'workspace':
        frame.active = (frame.library.create_workspace('Changed while queued'), None)
    else:
        frame.cancel_event.set()
    if boundary == 'reader':
        frame.ui_language = delivery
    trigger = operation if boundary == 'prepare' else lambda: callbacks['done'](project)
    with pytest.raises(ValueError if interruption == 'workspace' else InterruptedError) as refused:
        trigger()
    # A worker may fail before the UI changes language, then deliver later.
    frame.ui_language = delivery
    callbacks['failed'](refused.value)
    diagnostic = ('The library changed. Open the reading copy again.' if interruption == 'workspace'
                  else 'Opening the reading copy was cancelled.')
    expected = ('Converted files were kept. The reading copy could not open: ' + diagnostic
                if delivery == 'en' else
                'Перетворені файли збережені. Не вдалося відкрити копію для читання: '
                + ('Бібліотека змінилася. Відкрийте копію для читання знову.'
                   if interruption == 'workspace' else 'Відкриття копії для читання скасовано.'))
    assert messages == [expected]
    assert all(path.read_bytes() == raw for path, raw in before.items())
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    assert not (frame.library.root / 'narration-projects').exists()


@pytest.mark.parametrize('initial,delivery,expected', [
    ('uk', 'en', 'The library changed. Open the reading copy again.'),
    ('en', 'uk', 'Бібліотека змінилася. Відкрийте копію для читання знову.'),
], ids=['uk-to-en', 'en-to-uk'])
def test_queued_reading_handoff_keeps_open_reader_guard_in_its_display_language(
        converted, monkeypatch, initial, delivery, expected):
    from carr_library.ui import narration_editor
    from carr_library.ui.narration_editor_labels import editor_translator, status_text
    frame, results, originals, messages = converted
    frame.ui_language = initial
    pending = []
    opened = []
    monkeypatch.setattr(ui, 'choose_completed_document', lambda *args, **kwargs: 0)
    frame.run_job = lambda title, operation, **callbacks: pending.append((operation, callbacks))

    def editor(parent, store, project, *, guard, on_ready):
        guard()
        tr = editor_translator(parent)
        frame.active = (frame.library.create_workspace('Changed in the open reader'), None)
        with pytest.raises(ValueError) as refused:
            guard()
        assert str(refused.value) == 'The library changed. Open the reading copy again.'
        opened.append(status_text(tr, str(refused.value)))

    monkeypatch.setattr(narration_editor, 'open_narration_editor', editor)
    ui.open_completed_documents(frame, results, library=frame.library, active=frame.active)
    operation, callbacks = pending[0]
    project = operation()
    frame.ui_language = delivery
    callbacks['done'](project)
    assert opened == [expected] and not messages
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    assert not (frame.library.root / 'narration-projects').exists()


# Deterministic Stop injection after actual bounded filesystem reads.
@pytest.mark.parametrize('which', ['text', 'report'])
def test_completed_reading_copy_stops_during_real_read_and_retries(tmp_path, monkeypatch, which):
    from contextlib import contextmanager
    from carr_library.conversion import service
    source = tmp_path / 'Оригінал.txt'
    raw = ('Ґанок і бібліотека. Knižnica.\r\n' * 30000).encode('utf-8')
    source.write_bytes(raw)
    output = tmp_path / 'Готові тексти'
    output.mkdir()
    result = ConversionService(output, input_roots=(source,)).extract(source, 'reading.txt')
    before = {path: path.read_bytes() for path in (source, result.path, result.report_path)}
    real_reader = service.verified_reader
    stop = Event()
    reads = []
    target = result.path if which == 'text' else result.report_path

    @contextmanager
    def observed(path, **kwargs):
        with real_reader(path, **kwargs) as stream:
            if path != target:
                yield stream
                return
            class Reader:
                def read(self, size):
                    block = stream.read(size)
                    reads.append(size)
                    stop.set()
                    # If receipt validation also fails, Stop at the actual
                    # read settlement must retain priority over classification.
                    if which == 'report':
                        return b'X' + block[1:]
                    return block
            yield Reader()

    monkeypatch.setattr(service, 'verified_reader', observed)
    with pytest.raises(InterruptedError):
        service.read_completed_text(result, cancelled=stop.is_set)
    assert len(reads) == 1 and 0 < reads[0] <= 65536
    assert all(path.read_bytes() == value for path, value in before.items())
    monkeypatch.setattr(service, 'verified_reader', real_reader)
    stop.clear()
    assert service.read_completed_text(result, cancelled=stop.is_set) == raw.decode('utf-8')
    assert all(path.read_bytes() == value for path, value in before.items())


def test_conversion_hash_pre_cancel_and_eof_stop_do_not_read_or_accept(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from carr_library.conversion import service
    path = tmp_path / 'Дані.txt'
    raw = b'abc' * 400000
    path.write_bytes(raw)
    real_reader = service.verified_reader
    stop = Event()
    reads = []
    opened = []

    @contextmanager
    def observed(selected, **kwargs):
        opened.append(selected)
        with real_reader(selected, **kwargs) as stream:
            class Reader:
                def read(self, size):
                    reads.append(size)
                    block = stream.read(size)
                    if not block:
                        stop.set()
                    return block
            yield Reader()

    monkeypatch.setattr(service, 'verified_reader', observed)
    stop.set()
    with pytest.raises(InterruptedError):
        service._hash(path, stop.is_set)
    assert not opened and not reads
    stop.clear()
    with pytest.raises(InterruptedError):
        service._hash(path, stop.is_set)
    assert opened == [path] and len(reads) == 3
    assert path.read_bytes() == raw
    monkeypatch.setattr(service, 'verified_reader', real_reader)
    stop.clear()
    assert service._hash(path, stop.is_set) == sha256(raw).hexdigest()

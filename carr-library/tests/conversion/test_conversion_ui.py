"""Portable orchestration checks; these are not native keyboard acceptance."""
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.ui import document_conversion as ui


def fake_ui(monkeypatch, sources, destination, frame):
    destroyed, messages = [], []
    class Dialog:
        def __init__(self, values):
            self.values = values
        def ShowModal(self):
            return 1
        def GetPaths(self):
            return [str(value) for value in self.values]
        def GetPath(self):
            return str(self.values[0])
        def Destroy(self):
            destroyed.append(self)
    wx = SimpleNamespace(ID_OK=1, FD_OPEN=1, FD_FILE_MUST_EXIST=2, FD_MULTIPLE=4,
        FileDialog=lambda *a, **k: Dialog(sources), DirDialog=lambda *a, **k: Dialog((destination,)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setitem(sys.modules, 'carr_library.ui.desktop_app',
                        SimpleNamespace(show_text=lambda *args: messages.append(args)))
    from carr_library.ui import ocr_options
    from carr_library.extract.page_ocr import Config
    monkeypatch.setattr(ocr_options, 'choose_ocr_config', lambda *args: Config())
    frame.report = messages.append
    return destroyed, messages


def test_ui_selects_exact_files_and_uses_existing_job_cancel_event(tmp_path, monkeypatch):
    source = tmp_path / 'selected.txt'
    neighbor = tmp_path / 'not-selected.txt'
    source.write_bytes(b'original')
    neighbor.write_bytes(b'neighbor')
    destination = tmp_path / 'output'
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    destroyed, messages = fake_ui(monkeypatch, (source,), destination, frame)
    captured = {}
    real_service = ui.ConversionService

    class InspectService(real_service):
        def extract_many(self, sources, *, cancelled, progress):
            captured['inputs'] = self.input_roots
            captured['cancelled'] = cancelled()
            assert self.input_roots == (source,)
            assert cancelled() is True
            return super().extract_many(sources, cancelled=cancelled, progress=progress)

    monkeypatch.setattr(ui, 'ConversionService', InspectService)
    def run_job(title, operation, done, failed):
        captured['title'] = title
        frame.cancel_event.set()
        try:
            operation()
        except InterruptedError as error:
            failed(error)
        else:
            raise AssertionError('The existing cancellation event was ignored.')
    frame.run_job = run_job
    ui.convert_documents(frame)
    assert captured['cancelled'] is True
    assert len(destroyed) == 2
    assert list(destination.iterdir()) == []
    assert any(isinstance(message, str) and 'stopped' in message for message in messages)


def test_ui_does_not_write_unregistered_files_inside_library(tmp_path, monkeypatch):
    library = tmp_path / 'library'
    library.mkdir()
    source = tmp_path / 'selected.txt'
    source.write_bytes(b'original')
    frame = SimpleNamespace(_closing=False, working=False, library=SimpleNamespace(root=library),
                            cancel_event=Event())
    destroyed, messages = fake_ui(monkeypatch, (source,), library, frame)
    frame.run_job = lambda *a, **k: (_ for _ in ()).throw(AssertionError('Invalid destination reached worker.'))
    ui.convert_documents(frame)
    assert len(destroyed) == 2
    assert any(isinstance(message, str) and 'outside the research library' in message for message in messages)
    assert list(library.iterdir()) == []


def test_image_selection_uses_existing_model_dialog_and_cancel_starts_no_job(tmp_path, monkeypatch):
    from carr_library.ui import ocr_options
    source, destination = tmp_path / 'selected.tiff', tmp_path / 'output'
    source.write_bytes(b'not yet parsed')
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    choices = []
    monkeypatch.setattr(ocr_options, 'choose_model_config',
                        lambda *a, **k: choices.append(k) or None)
    frame.run_job = lambda *a, **k: (_ for _ in ()).throw(AssertionError('Cancelled model choice started a worker.'))
    ui.convert_documents(frame)
    assert choices == [{'preset_root': None}]
    assert list(destination.iterdir()) == []


def test_rtf_converter_picker_cancel_does_not_activate_a_path_tool(tmp_path, monkeypatch):
    source, destination = tmp_path / 'selected.rtf', tmp_path / 'output'
    source.write_bytes(b'{\\rtf1\\ansi Original}')
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    monkeypatch.setattr(ui, 'choose_pandoc', lambda frame: None)
    frame.run_job = lambda *a, **k: (_ for _ in ()).throw(AssertionError('Cancelled converter choice started a worker.'))
    ui.convert_documents(frame)
    assert list(destination.iterdir()) == []


def test_native_flow_passes_both_explicit_selections_to_the_current_service(tmp_path, monkeypatch):
    from carr_library.ui import ocr_options
    from carr_library.extract.page_ocr import Config
    sources = (tmp_path / 'selected.rtf', tmp_path / 'selected.png')
    for source in sources:
        source.write_bytes(b'selected document')
    destination = tmp_path / 'output'
    destination.mkdir()
    executable = tmp_path / 'chosen-pandoc'
    executable.write_bytes(b'selected executable')
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, sources, destination, frame)
    chosen_config = Config(languages='eng', dpi=240)
    monkeypatch.setattr(ocr_options, 'choose_model_config', lambda *a, **k: chosen_config)
    monkeypatch.setattr(ui, 'choose_pandoc', lambda frame: executable)
    captured = {}
    class Service:
        def __init__(self, root, **options):
            captured.update(root=root, **options)
        def extract_many(self, selected, **options):
            captured['executed_sources'] = selected
            assert options['cancelled']() is False
            return ()
    monkeypatch.setattr(ui, 'ConversionService', Service)
    frame.run_job = lambda title, operation, **callbacks: operation()
    ui.convert_documents(frame)
    assert captured['root'] == destination and captured['input_roots'] == sources
    assert captured['image_ocr'] is True and captured['ocr_config'] is chosen_config
    assert captured['pandoc'] == executable and captured['executed_sources'] == sources


def test_office_picker_cancel_starts_no_worker_or_output(tmp_path, monkeypatch):
    source, destination = tmp_path / 'selected.doc', tmp_path / 'output'
    source.write_bytes(b'selected original')
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    monkeypatch.setattr(ui, 'choose_office', lambda frame: None)
    frame.run_job = lambda *a, **k: (_ for _ in ()).throw(AssertionError('Cancelled office choice started a job.'))
    ui.convert_documents(frame)
    assert list(destination.iterdir()) == [] and source.read_bytes() == b'selected original'


def test_office_choice_and_shared_application_broker_reach_existing_worker(tmp_path, monkeypatch):
    from carr_library.operations import ResourceBroker
    source, destination, library = tmp_path / 'selected.wpd', tmp_path / 'output', tmp_path / 'library'
    source.write_bytes(b'selected original')
    destination.mkdir()
    library.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=SimpleNamespace(root=library),
                            cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    selected = tmp_path / 'office/program/soffice'
    monkeypatch.setattr(ui, 'choose_office', lambda frame: selected)
    broker, captured = object(), {}
    def for_app(root, *, cancelled):
        assert root == library and cancelled.__self__ is frame.cancel_event
        return broker
    monkeypatch.setattr(ResourceBroker, 'for_app', for_app)
    class Service:
        def __init__(self, root, **options): captured.update(root=root, **options)
        def extract_many(self, inputs, **options):
            captured.update(executed_sources=inputs, broker=options['broker'])
            return ()
    monkeypatch.setattr(ui, 'ConversionService', Service)
    frame.run_job = lambda title, operation, **callbacks: operation()
    ui.convert_documents(frame)
    assert captured['office'] == selected and captured['broker'] is broker
    assert captured['input_roots'] == captured['executed_sources'] == (source,)


def test_book_converter_picker_cancel_starts_no_worker_or_output(tmp_path, monkeypatch):
    source, destination = tmp_path / 'selected.azw3', tmp_path / 'output'
    source.write_bytes(b'explicitly selected document, not yet parsed')
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    monkeypatch.setattr(ui, 'choose_calibre', lambda frame: None)
    frame.run_job = lambda *a, **k: (_ for _ in ()).throw(AssertionError('Cancelled book tool choice started a job.'))
    ui.convert_documents(frame)
    assert list(destination.iterdir()) == []


def test_selected_book_tool_reaches_existing_service_and_shared_application_broker(tmp_path, monkeypatch):
    from carr_library.operations import ResourceBroker
    source, destination, library = tmp_path / 'selected.djvu', tmp_path / 'output', tmp_path / 'library'
    source.write_bytes(b'explicitly selected document, not yet parsed')
    destination.mkdir()
    library.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=SimpleNamespace(root=library),
                            cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    selected = tmp_path / 'calibre/ebook-convert.exe'
    monkeypatch.setattr(ui, 'choose_calibre', lambda frame: selected)
    broker = object()
    monkeypatch.setattr(ResourceBroker, 'for_app', lambda *a, **k: broker)
    captured = {}
    class Service:
        def __init__(self, root, **options):
            captured.update(root=root, **options)
        def extract_many(self, selected_sources, **options):
            captured.update(executed_sources=selected_sources, **options)
            return ()
    monkeypatch.setattr(ui, 'ConversionService', Service)
    frame.run_job = lambda title, operation, **callbacks: operation()
    ui.convert_documents(frame)
    assert captured['calibre'] == selected and captured['broker'] is broker
    assert captured['input_roots'] == (source,) and captured['executed_sources'] == (source,)
    assert captured['office'] is None and captured['pandoc'] is None and captured['image_ocr'] is False


def test_book_tool_is_never_requested_for_existing_text_reader(tmp_path, monkeypatch):
    source, destination = tmp_path / 'selected.txt', tmp_path / 'output'
    source.write_text('Current supported reader.', encoding='utf-8')
    destination.mkdir()
    frame = SimpleNamespace(_closing=False, working=False, library=None, cancel_event=Event())
    fake_ui(monkeypatch, (source,), destination, frame)
    monkeypatch.setattr(ui, 'choose_calibre', lambda *a: (_ for _ in ()).throw(
        AssertionError('An ordinary text file requested an optional runtime.')))
    captured = {}
    class Service:
        def __init__(self, root, **options):
            captured.update(options)
        def extract_many(self, selected_sources, **options):
            return ()
    monkeypatch.setattr(ui, 'ConversionService', Service)
    frame.run_job = lambda title, operation, **callbacks: operation()
    ui.convert_documents(frame)
    assert captured['calibre'] is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accept', [True, False])
@pytest.mark.parametrize('picker,english,ukrainian,patterns', [
    ('choose_pandoc', 'Select installed Pandoc executable for sandboxed RTF reading',
     'Виберіть установлений виконуваний файл Pandoc для ізольованого читання RTF',
     ['*.exe;*', '*']),
    ('choose_office', 'Select installed LibreOffice program/soffice executable',
     'Виберіть установлений виконуваний файл LibreOffice program/soffice',
     ['soffice.exe;soffice.com;soffice', '*']),
    ('choose_calibre', 'Select installed Calibre ebook-convert executable',
     'Виберіть установлений виконуваний файл Calibre ebook-convert',
     ['ebook-convert.exe;ebook-convert', '*']),
])
def test_local_runtime_picker_preserves_filter_and_selection(
        tmp_path, monkeypatch, language, accept, picker, english, ukrainian, patterns):
    chosen = tmp_path / 'Рушій {Ω}.exe'
    frame = SimpleNamespace(ui_language=language)
    calls = []

    class Dialog:
        def __init__(self, parent, title, *, wildcard, style):
            assert parent is frame and style == 3
            calls.append((title, wildcard))
        def ShowModal(self):
            return 1 if accept else 0
        def GetPath(self):
            return str(chosen)
        def Destroy(self):
            calls.append('destroy')

    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        FileDialog=Dialog, ID_OK=1, FD_OPEN=1, FD_FILE_MUST_EXIST=2))
    result = getattr(ui, picker)(frame)
    assert result == (chosen if accept else None)
    title, wildcard = calls[0]
    assert title == (ukrainian if language == 'uk' else english)
    assert wildcard.split('|')[1::2] == patterns
    assert wildcard.split('|')[-2] == ('Усі файли' if language == 'uk' else 'All files')
    assert calls[1:] == ['destroy']


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_conversion_picker_captions_keep_exact_source_filters(tmp_path, monkeypatch, language):
    source, destination = tmp_path / 'Україна {Ω}.txt', tmp_path / 'Папка {Ω}'
    frame = SimpleNamespace(_closing=False, working=False, library=None,
                            cancel_event=Event(), ui_language=language)
    destroyed, messages = fake_ui(monkeypatch, (source,), destination, frame)
    wx = sys.modules['wx']
    file_dialog, dir_dialog = wx.FileDialog, wx.DirDialog
    captions = []
    def file_picker(parent, title, **options):
        captions.append((title, options['wildcard'], options['style']))
        return file_dialog(parent, title, **options)
    def folder_picker(parent, title, **options):
        captions.append((title,))
        return dir_dialog(parent, title, **options)
    monkeypatch.setattr(wx, 'FileDialog', file_picker)
    monkeypatch.setattr(wx, 'DirDialog', folder_picker)

    from carr_library.ui import ocr_options
    monkeypatch.setattr(ocr_options, 'choose_ocr_config', lambda *args: None)
    frame.run_job = lambda *a, **k: pytest.fail('Declined configuration started work.')
    ui.convert_documents(frame)
    assert len(destroyed) == 2 and not messages
    title, wildcard, style = captions[0]
    assert style == wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE
    assert wildcard.split('|')[1] == (
        '*.azw;*.azw3;*.chm;*.djvu;*.lit;*.mobi;*.prc;*.tcr;*.doc;*.ppt;*.xls;'
        '*.wpd;*.pdb;*.rtf;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp')
    assert wildcard.split('|')[3] == ui.file_dialog_wildcard().split('|')[1]
    if language == 'uk':
        assert title == 'Виберіть документи для нового тексту читання'
        assert wildcard.startswith('Вибрані документи старих форматів і растрові зображення|')
        assert wildcard.split('|')[2].startswith('Підтримувані документи (')
        assert captions[1] == ('Виберіть папку для нових файлів читання та звітів про походження',)
    else:
        assert title == 'Choose documents for new reading text'
        assert captions[1] == ('Choose the folder for new reading files and provenance reports',)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('outcome', ['done', 'partial', 'empty'])
def test_conversion_receipts_follow_current_language_and_preserve_paths(
        tmp_path, monkeypatch, language, outcome):
    source, destination = tmp_path / 'Оригінал Ω.txt', tmp_path / 'Папка {Ω}'
    result = SimpleNamespace(path=destination / 'Текст {Ω}.txt',
                             report_path=destination / 'Звіт {Ω}.json')
    frame = SimpleNamespace(_closing=False, working=False, library=None,
                            cancel_event=Event(), ui_language='en' if language == 'uk' else 'uk')
    destroyed, messages = fake_ui(monkeypatch, (source,), destination, frame)
    diagnostic = 'External Ω {literal} diagnostic'

    class Service:
        def __init__(self, root, **options):
            assert root == destination and options['input_roots'] == (source,)
        def extract_many(self, sources, *, cancelled, progress):
            assert sources == (source,) and not cancelled()
            if outcome != 'empty':
                progress(1, result)
            if outcome != 'done':
                raise ValueError(diagnostic)
            return (result,)

    monkeypatch.setattr(ui, 'ConversionService', Service)
    def run_job(title, operation, done, failed):
        assert title == 'Converting reading documents'  # shared progress key
        frame.ui_language = language
        try:
            value = operation()
        except ValueError as error:
            failed(error)
        else:
            done(value)
    frame.run_job = run_job
    ui.convert_documents(frame)
    assert len(destroyed) == 2 and len(messages) == 1
    if outcome == 'done':
        owner, title, body = messages[0]
        assert owner is frame
        assert title == ('Перетворення документів завершено' if language == 'uk'
                         else 'Document conversion complete')
        assert str(result.path) in body and str(result.report_path) in body
        assert ('Створено файлів для читання: 1.' if language == 'uk'
                else 'Created 1 reading file(s).') in body
        assert ('неперевіреним для цитування' if language == 'uk'
                else 'unverified for quotation') in body
    else:
        assert diagnostic in messages[0]
        assert messages[0].startswith('Перетворення документів зупинено: ' if language == 'uk'
                                      else 'Document conversion stopped: ')
        if outcome == 'partial':
            assert str(destination) in messages[0]
            assert ('Уже завершено пар файл/звіт: 1' if language == 'uk'
                    else 'Already completed: 1 file/report pair(s)') in messages[0]
        else:
            assert ('не підтверджено завершення жодної пари' if language == 'uk'
                    else 'No file/report pairs were confirmed complete') in messages[0]


def test_busy_and_private_output_refusal_are_localized_without_admitting_work(tmp_path, monkeypatch):
    library = tmp_path / 'library'
    library.mkdir()
    frame = SimpleNamespace(_closing=False, working=True, library=SimpleNamespace(root=library),
                            cancel_event=Event(), ui_language='uk')
    destroyed, messages = fake_ui(monkeypatch, (tmp_path / 'input.txt',), library, frame)
    frame.run_job = lambda *a, **k: pytest.fail('Refused conversion started work.')
    ui.convert_documents(frame)
    assert not destroyed and messages == [
        'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».']
    frame.working = False
    ui.convert_documents(frame)
    assert len(destroyed) == 2
    assert messages[-1].startswith('Не вдалося розпочати перетворення документів. ')
    assert 'за межами дослідницької бібліотеки' in messages[-1]
    assert not list(library.iterdir())


def test_conversion_progress_preserves_canonical_title_and_localizes_display():
    from carr_library.ui.progress_labels import caption
    title = 'Converting reading documents'
    assert caption('en', title) == title
    assert caption('uk', title) == 'Перетворення документів для читання'

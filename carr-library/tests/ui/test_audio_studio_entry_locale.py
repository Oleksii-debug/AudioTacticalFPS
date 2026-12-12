"""Outer Studio entry presentation with real source reads and held result delivery.

Native menus, providers and keys have a separate Windows gate. These cases keep
the source store real while controlling only the GUI job-delivery boundary.
"""
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.ui.audio_studio import AudioStudioActions, AudioStudioDialog
from carr_library.ui.progress_labels import caption


JOB = 'Preparing a separate narration copy of the selected source'
RAW = 'First literal {source}&.\fДругий незмінний текст Ω.'
TITLE = 'Книжка {1}& Ω'
EXPECTED = {
    'en': {
        'open_busy': 'Wait for the library operation or cancel it before opening Audio Studio.',
        'open_error': 'Audio Studio could not open: ',
        'source_error': 'Narration source was not opened: ',
        'source_busy': 'Wait for the library operation or cancel it first.',
        'selection': 'Select a book in Books and Collections first.',
        'stale': 'Narration import discarded because the selected source changed or was cancelled.',
        'cancelled': 'Narration import cancelled.',
        'job': JOB,
    },
    'uk': {
        'open_busy': 'Дочекайтеся завершення операції бібліотеки або скасуйте її, перш ніж відкривати аудіостудію.',
        'open_error': 'Не вдалося відкрити аудіостудію: ',
        'source_error': 'Джерело для озвучення не відкрито: ',
        'source_busy': 'Спочатку дочекайтеся завершення операції бібліотеки або скасуйте її.',
        'selection': 'Спочатку виберіть книжку в розділі «Книжки й колекції».',
        'stale': 'Імпорт тексту для озвучення відхилено, оскільки вибране джерело змінилося або операцію скасовано.',
        'cancelled': 'Імпорт тексту для озвучення скасовано.',
        'job': 'Підготовка окремої копії вибраного джерела для озвучення',
    },
}


@pytest.fixture
def entry(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source scope Ω')
    record = app.add_text(workspace, TITLE, RAW)
    selected = [None, None, record['edition']]
    panel = SimpleNamespace(workspace=workspace, ready=True, _selection=lambda: tuple(selected))
    reports, jobs, opened = [], [], []
    frame = SimpleNamespace(ui_language='en', library=app, active=(workspace, None),
        working=False, busy=False, _closing=False, _workspace=lambda: workspace,
        book=SimpleNamespace(GetPage=lambda index: panel), cancel_event=Event(), report=reports.append)

    def run_job(label, operation, done=None, failed=None):
        jobs.append((label, operation, done, failed))
        return object()

    class Studio:
        def __init__(self, parent, controller):
            assert parent is frame
            self.controller = controller

        def show(self):
            opened.append(self.controller)

    frame.run_job = run_job
    actions = AudioStudioActions(frame, studio_factory=Studio)
    yield SimpleNamespace(frame=frame, panel=panel, selected=selected, app=app, workspace=workspace,
        record=record, reports=reports, jobs=jobs, opened=opened, actions=actions)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_open_preserves_empty_project_identity_and_root(entry, language):
    entry.frame.ui_language = language
    entry.actions.open()
    assert len(entry.opened) == 1 and not entry.jobs and not entry.reports
    controller = entry.opened[0]
    assert controller.private_root == entry.app.root
    assert controller.script == controller.draft.source_text == '' and not controller.dirty
    assert controller.input_kind == 'narration' and controller.source_reference is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['working', 'busy', '_closing'])
def test_open_refusal_keeps_existing_guard_and_localizes_owned_notice(entry, language, state):
    entry.frame.ui_language = language
    setattr(entry.frame, state, True)
    entry.actions.open()
    assert not entry.opened and not entry.jobs
    assert entry.reports == ([] if state == '_closing' else [EXPECTED[language]['open_busy']])


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_open_failure_preserves_literal_external_detail(entry, language):
    detail = 'External Ω {path}& C:\\Users\\Ім’я\\source.txt'
    entry.frame.ui_language = language
    def refused(*args):
        raise OSError(detail)
    entry.actions.studio_factory = refused
    entry.actions.open()
    assert entry.reports == [EXPECTED[language]['open_error'] + detail]
    assert not entry.opened and not entry.jobs


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['working', 'busy', '_closing', 'no_panel', 'workspace', 'not_ready', 'no_edition'])
def test_selected_source_refusal_retains_scope_and_selection_guards(entry, language, state):
    entry.frame.ui_language = language
    if state in ('working', 'busy', '_closing'):
        setattr(entry.frame, state, True)
        reason = 'source_busy'
    else:
        reason = 'selection'
        if state == 'no_panel':
            entry.frame.book = None
        elif state == 'workspace':
            entry.panel.workspace = 'foreign-workspace'
        elif state == 'not_ready':
            entry.panel.ready = False
        else:
            entry.selected[2] = None
    entry.actions.from_selected_book()
    assert entry.reports == [EXPECTED[language]['source_error'] + EXPECTED[language][reason]]
    assert not entry.jobs and not entry.opened and entry.app._selections == {}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_source_read_preserves_literal_pages_revision_and_canonical_job_key(entry, language):
    entry.frame.ui_language = language
    entry.actions.from_selected_book()
    assert len(entry.jobs) == 1
    label, operation, done, failed = entry.jobs[0]
    assert label == JOB and caption(language, label) == EXPECTED[language]['job']
    assert callable(failed)
    controller = operation()
    done(controller)
    assert entry.opened == [controller] and not entry.reports
    assert controller.title == TITLE and controller.script == controller.draft.source_text == RAW
    assert controller.source_reference['edition'] == entry.record['edition']
    assert controller.source_reference['workspace'] == entry.workspace
    assert controller.source_reference['kind'] == 'library-source-reading-copy'
    assert len(controller.source_reference['pages']) == 2
    first, second = controller.source_reference['pages']
    assert first['source_start'] == 0 and first['source_end'] == len(RAW.split('\f')[0])
    assert second['source_start'] == first['source_end'] + 1 and second['source_end'] == len(RAW)
    controller.draft.edit_text('Only the performance copy changes.')
    assert controller.draft.source_text == RAW and entry.app._selections == {}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('change', ['closing', 'library', 'no_active', 'workspace', 'panel', 'selection', 'cancel'])
def test_late_delivery_rejects_changed_owner_and_keeps_captured_language(entry, language, change):
    entry.frame.ui_language = language
    entry.actions.from_selected_book()
    _, operation, done, _ = entry.jobs[0]
    controller = operation()
    entry.frame.ui_language = 'uk' if language == 'en' else 'en'
    if change == 'closing':
        entry.frame._closing = True
    elif change == 'library':
        entry.frame.library = object()
    elif change == 'no_active':
        entry.frame.active = None
    elif change == 'workspace':
        entry.frame.active = ('another-workspace', None)
    elif change == 'panel':
        entry.frame.book = SimpleNamespace(GetPage=lambda index: object())
    elif change == 'selection':
        entry.selected[2] = 'another-edition'
    else:
        entry.frame.cancel_event.set()
    done(controller)
    assert not entry.opened and entry.reports == [EXPECTED[language]['stale']]
    assert controller.draft.source_text == RAW and entry.app._selections == {}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cancelled', [False, True])
def test_async_failure_uses_captured_language_and_preserves_unknown_diagnostics(entry, language, cancelled):
    entry.frame.ui_language = language
    entry.actions.from_selected_book()
    _, _, _, failed = entry.jobs[0]
    entry.frame.ui_language = 'uk' if language == 'en' else 'en'
    detail = 'External {1}& Ω; source C:\\Книжка.txt'
    error = InterruptedError('Narration import cancelled.') if cancelled else OSError(detail)
    failed(error)
    expected = EXPECTED[language]['cancelled'] if cancelled else detail
    assert entry.reports == [EXPECTED[language]['source_error'] + expected]
    assert not entry.opened and entry.app._selections == {}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_shared_progress_preserves_job_identity_and_translates_owned_cancel_reason(language):
    assert caption(language, JOB) == EXPECTED[language]['job']
    assert caption(language, 'Narration import cancelled.') == EXPECTED[language]['cancelled']
    assert caption(language, 'External {job}& Ω') == 'External {job}& Ω'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('available', [False, True])
def test_initial_voice_notice_localizes_only_owned_caption_and_keeps_details_and_ids(language, available):
    rows = [{'id': 'voice:{1}&Ω', 'name': 'Назва {voice}&', 'languages': ['uk', 'sk'], 'available': True}] if available else []
    detail = 'Literal runtime {detail}& Ω\nC:\\Голоси\\profile.json'
    items, selected, messages, jobs = [], [], [], []
    def voices(**kwargs):
        assert kwargs['reload'] is False and callable(kwargs['cancelled'])
        return rows
    def run(label, action, done, *, allow_draft_edits=False):
        assert allow_draft_edits
        jobs.append(label)
        done(action())
    view = SimpleNamespace(parent=SimpleNamespace(ui_language=language),
        controller=SimpleNamespace(voice='voice:{1}&Ω', voices=voices, voice_status=lambda: detail),
        voice=SimpleNamespace(SetItems=items.extend, SetSelection=selected.append, GetSelection=lambda: -1),
        voice_rows=[],
        cancelled=Event(), wx=SimpleNamespace(NOT_FOUND=-1), _run=run,
        _message=lambda text, **kwargs: messages.append((text, kwargs)))
    AudioStudioDialog.reload_voices(view)
    prefix = {
        ('en', True): 'Local voices loaded. Choose a voice for this project.',
        ('en', False): 'No local voice is available. Install/configure a supported local voice and reload.',
        ('uk', True): 'Локальні голоси завантажено. Виберіть голос для цього проєкту.',
        ('uk', False): 'Немає доступного локального голосу. Установіть або налаштуйте підтримуваний локальний голос і оновіть список.',
    }[language, available]
    assert messages == [(prefix + '\n' + detail, {'focus': False})]
    assert jobs == ['Discovering installed local voices'] and view.voice_rows == rows
    assert items == (['Назва {voice}& — uk, sk — voice:{1}&Ω'] if available else [])
    assert selected == ([0] if available else [])

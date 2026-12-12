"""Exercise exact desktop dispatch and status strings without importing wx.

These are synthetic source checks, not native focus or NVDA evidence.
"""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest


CASES = (
    ('ocr_language_models', 'busy', 'Wait for the current operation or cancel it before changing OCR models.',
     'Дочекайтеся завершення поточної операції або скасуйте її, перш ніж змінювати моделі OCR.'),
    ('build_advanced_query', 'busy', 'An operation is already running. Wait or choose Cancel current operation.',
     'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».'),
    ('build_advanced_query', 'empty', 'Open a library or research topic before building a query.',
     'Відкрийте бібліотеку або дослідницьку тему, перш ніж створювати запит.'),
    ('_open_data_root', 'busy', 'An operation is already running. Wait or choose Cancel current operation.',
     'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».'),
    ('unarchive_library', 'empty', 'There are no archived libraries.', 'Немає архівованих бібліотек.'),
    ('import_books', 'cancel', 'Import cancelled.', 'Імпорт скасовано.'),
    ('resume_import', 'empty', 'There are no interrupted imports in this library.',
     'У цій бібліотеці немає перерваних імпортів.'),
    ('review_pending_import', 'empty', 'There are no pending imported pages in this library.',
     'У цій бібліотеці немає імпортованих сторінок, що очікують перевірки.'),
    ('review_pending_import', 'no-page',
     'This import has no page awaiting review. Choose Resume interrupted import to continue it.',
     'У цьому імпорті немає сторінки, що очікує перевірки. Виберіть «Продовжити перерваний імпорт».'),
    ('edit_tags', 'saved', 'Evidence tags saved. Your research note is unchanged.',
     'Мітки джерельних свідчень збережено. Вашу дослідницьку нотатку не змінено.'),
    ('on_close', 'busy', 'An operation is running. Cancel it or wait before closing.',
     'Операція триває. Скасуйте її або дочекайтеся завершення, перш ніж закривати програму.'),
)


@pytest.fixture
def desktop(monkeypatch):
    from carr_library.ui import progress_labels
    from carr_library.extract.document_formats import file_dialog_wildcard
    source = Path(progress_labels.__file__).with_name('desktop_app.py')
    parsed = ast.parse(source.read_text(encoding='utf-8'))
    frame = next(n for n in parsed.body if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    frame.bases, frame.keywords = [], []
    names = {case[0] for case in CASES} | {
        '_library_text', '_library_context', '_require_library_context', '_return_library_focus'}
    frame.body = [n for n in frame.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {node.name for node in frame.body} == names
    destroyed, reports, jobs, vetoes = [], [], [], []
    dialog = NS(ShowModal=lambda: 1, GetPaths=lambda: ['fixture.pdf'],
                GetSelection=lambda: 0, SetName=lambda name: None,
                Destroy=lambda: destroyed.append(True))
    wx = NS(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_MULTIPLE=8,
            FileDialog=lambda *a, **k: dialog, SingleChoiceDialog=lambda *a, **k: dialog,
            CallAfter=lambda *a: pytest.fail('Unexpected deferred close'))
    monkeypatch.setitem(sys.modules, 'carr_library.ui.ocr_options',
                        NS(choose_ocr_config=lambda *a: None))
    monkeypatch.setitem(sys.modules, 'carr_library.ui.save_all',
                        NS(defer_close=lambda *a, **k: False))
    env = dict(__package__='carr_library.ui', wx=wx,
               file_dialog_wildcard=file_dialog_wildcard, text_dialog=lambda *a, **k: 'tag')
    exec(compile(ast.Module(body=[frame], type_ignores=[]), str(source), 'exec'), env)
    value = env['DesktopFrame']()
    value.report = reports.append
    value.working = value._closing = False
    value.book = value.active = None
    value._workspace = lambda: 'workspace'
    value._topic = lambda: ('workspace', 'topic')
    value.library = NS(root=Path('/synthetic-library'), workspaces=lambda **k: [], import_requests=lambda *a: [],
                       evidence_tags=lambda *a: ())
    def run_job(title, operation, done, *a, **k):
        # The real dispatch callback is evaluated, not a duplicate implementation.
        jobs.append(title)
        done(None)
    value.run_job = run_job
    event = NS(CanVeto=lambda: True, Veto=lambda: vetoes.append(True))
    return NS(value=value, reports=reports, destroyed=destroyed, jobs=jobs, vetoes=vetoes, event=event)


@pytest.mark.parametrize('method,state,en,uk', CASES, ids=[f'{m}-{s}' for m,s,_,_ in CASES])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_dispatch_reports_localized_fixed_message(desktop, method, state, en, uk, language):
    case = desktop
    value = case.value
    value.ui_language = language
    value.working = state == 'busy'
    if state == 'no-page':
        value.library.import_requests = lambda *a: [
            dict(state='quarantined', file='Fixture & Ω.pdf', request_id='fixture')]
    if state == 'saved':
        row = NS(evidence_id='evidence')
        value.evidence = NS(_selected=lambda: row, displayed=row)
        value.book = NS(GetCurrentPage=lambda: value.evidence)
    result = getattr(value, method)(case.event)
    assert case.reports == [uk if language == 'uk' else en]
    assert len(case.destroyed) == (1 if state in ('cancel', 'no-page') else 0)
    assert len(case.jobs) == (1 if state in ('no-page', 'saved') else 0)
    assert len(case.vetoes) == (1 if method == 'on_close' else 0)
    if method == '_open_data_root':
        assert result is False
    assert value.working == (state == 'busy')


def test_missing_locale_defaults_to_english(desktop):
    desktop.value.build_advanced_query(None)
    assert desktop.reports == ['Open a library or research topic before building a query.']

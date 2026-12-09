"""RES-13 component-level tests with explicit synthetic service/control peers."""
from types import SimpleNamespace
import threading

import pytest

from carr_library.ui import research_actions as actions


class Control:
    def __init__(self):
        self.focuses = 0

    def SetFocus(self):
        self.focuses += 1


class Library:
    def __init__(self):
        self.anchor = SimpleNamespace(quote='Дослівно {text} & café')
        self.row = SimpleNamespace(evidence_id='id-7', anchor=self.anchor,
                                   anchors=(self.anchor,), note='Raw {note} &')
        self.tags = ('Old {tag} &',)
        self.writes = []
        self.requests = [{'request_id': 'req-7', 'file': 'Книга {raw}.docx',
                          'state': 'cancelled'}]
        self.resumes = []

    def evidence(self, *scope):
        return [self.row]

    def evidence_tags(self, *scope):
        return self.tags

    def set_evidence_tags(self, *args):
        self.writes.append(args)
        self.tags = args[-1]

    def evidence_with_tag(self, *args):
        self.query = args
        return [self.row] if args[-1] in self.tags else []

    def import_requests(self, workspace):
        return list(self.requests)

    def resume_import(self, workspace, request_id, *, cancelled):
        self.resumes.append((workspace, request_id, cancelled()))
        return {'state': 'complete', 'message': 'Raw {detail} &'}


class Frame:
    def __init__(self, language):
        self.ui_language = language
        self.library = Library()
        self.active = ('ws-7', 'topic-7')
        self.working = self.busy = self._closing = False
        self.choice, self.status = Control(), Control()
        self.evidence = SimpleNamespace(workspace='ws-7', topic='topic-7',
            displayed=self.library.row, _selected=lambda: self.library.row,
            _dirty=lambda: True, note=Control(), items=Control())
        self.book = None
        self.cancel_event = threading.Event()
        self.messages, self.jobs = [], []

    def report(self, text):
        self.messages.append(text)

    def run_job(self, title, operation, done):
        self.jobs.append((title, operation, done))


class Dialog:
    def __init__(self, answer=None, during=lambda: None):
        self.answer, self.during = answer, during
        self.calls, self.shown = [], []

    def text(self, parent, *args, **kwargs):
        self.calls.append(args)
        self.during()
        return self.answer

    choose = text

    def show(self, parent, title, value):
        self.shown.append((title, value))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state, english, ukrainian', [
    ('complete', 'complete', 'завершено'),
    ('cancelled', 'cancelled', 'скасовано'),
    ('failed', 'failed', 'помилка'),
    ('quarantined', 'quarantined', 'очікує перевірки'),
    ('future-state', 'future-state', 'future-state'),
])
def test_resume_localizes_chrome_preserving_request_and_raw_detail(language, state, english, ukrainian):
    frame = Frame(language)
    dialog = Dialog(0)
    actions.ResearchActions(frame, dialog).resume_import()
    title, prompt, labels = dialog.calls[0]
    assert title == ('Продовжити перерваний імпорт' if language == 'uk' else 'Resume interrupted import')
    assert labels == ['1. Книга {raw}.docx — ' + ('скасовано' if language == 'uk' else 'cancelled')]
    job, operation, done = frame.jobs[0]
    assert job == 'Resuming import'
    from carr_library.ui.progress_labels import caption
    assert caption(language, job) == ('Продовження імпорту' if language == 'uk' else 'Resuming import')
    frame.cancel_event.set()
    operation()
    assert frame.library.resumes == [('ws-7', 'req-7', True)]
    done({'state': state, 'message': 'Raw {detail} &'})
    prefix = 'Імпорт' if language == 'uk' else 'Import of'
    assert frame.messages[-1].startswith(f'{prefix} Книга {{raw}}.docx: {ukrainian if language == "uk" else english}. Raw {{detail}} &')
    if state == 'quarantined':
        assert ('Перевірити імпортовану сторінку' if language == 'uk' else 'Review pending imported page') in frame.messages[-1]


@pytest.mark.parametrize('initial, final', [('en', 'uk'), ('uk', 'en')])
def test_import_completion_uses_live_locale(initial, final):
    frame = Frame(initial)
    actions.ResearchActions(frame, Dialog(0)).resume_import()
    frame.ui_language = final
    frame.jobs[0][2]({'state': 'complete'})
    assert frame.messages[-1] == ('Імпорт Книга {raw}.docx: завершено.' if final == 'uk' else
                                  'Import of Книга {raw}.docx: complete.')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('answer', [None, -1, True, 2])
def test_import_invalid_or_cancel_never_starts(language, answer):
    frame = Frame(language)
    actions.ResearchActions(frame, Dialog(answer)).resume_import()
    assert not frame.jobs and not frame.library.resumes
    if answer is None:
        assert frame.messages[-1] == ('Продовження імпорту скасовано.' if language == 'uk' else 'Import resume cancelled.')
        assert frame.choice.focuses == 1
    else:
        assert frame.messages[-1].startswith('Продовження імпорту не завершено:' if language == 'uk' else 'Import resume not completed:')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_import_list(language):
    frame = Frame(language)
    frame.library.requests = []
    dialog = Dialog(0)
    actions.ResearchActions(frame, dialog).resume_import()
    assert not dialog.calls and not frame.jobs
    assert frame.messages[-1] == ('У цій бібліотеці немає перерваних імпортів.' if language == 'uk' else
                                  'There are no interrupted imports in this library.')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('answer', [None, '', 'Новий {tag} &\nRail\nRail'])
def test_tag_edit_exact_data_cancel_and_dirty_focus(language, answer):
    frame = Frame(language)
    dialog = Dialog(answer)
    actions.ResearchActions(frame, dialog).edit_evidence_tags()
    assert dialog.calls[0][0] == ('Редагувати мітки вибраного джерельного свідчення' if language == 'uk' else 'Edit tags for selected evidence')
    assert dialog.calls[0][2] == 'Old {tag} &'
    assert frame.evidence.note.focuses == 1 and frame.evidence.items.focuses == 0
    if answer is None:
        assert frame.library.writes == []
        assert frame.messages[-1] == ('Редагування міток джерельного свідчення скасовано.' if language == 'uk' else 'Evidence tag edit cancelled.')
    else:
        tags = ('Новий {tag} &', 'Rail') if answer else ()
        assert frame.library.writes == [('ws-7', 'topic-7', 'id-7', tags)]
        assert frame.messages[-1] == (f'Міток збережено для вибраного джерельного свідчення: {len(tags)}.' if language == 'uk' else
                                      f'{len(tags)} tags saved for the selected quotation.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_tag_edit_rejects_stale_values(language):
    frame = Frame(language)
    dialog = Dialog('new', during=lambda: setattr(frame.library, 'tags', ('other',)))
    actions.ResearchActions(frame, dialog).edit_evidence_tags()
    assert not frame.library.writes
    assert frame.messages[-1].startswith('Редагування міток джерельного свідчення не завершено:' if language == 'uk' else 'Evidence tag edit not completed:')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('empty', [False, True])
def test_view_and_find_tag_keep_raw_quote_citation_note(language, empty, monkeypatch):
    monkeypatch.setattr(actions, 'format_citation', lambda anchor: 'Author {raw} & 2026')
    frame = Frame(language)
    if empty:
        frame.library.tags = ()
    dialog = Dialog('Old {tag} &')
    handler = actions.ResearchActions(frame, dialog)
    handler.view_evidence_tags()
    title, value = dialog.shown[0]
    assert title == ('Переглянути мітки вибраного джерельного свідчення' if language == 'uk' else 'Tags for selected evidence')
    assert value == (('Це джерельне свідчення не має міток.' if language == 'uk' else 'This quotation has no tags.') if empty else '1. Old {tag} &')
    handler.find_evidence_by_tag()
    title, value = dialog.shown[1]
    assert title == ('Джерельні свідчення з міткою Old {tag} &' if language == 'uk' else 'Evidence tagged Old {tag} &')
    assert frame.library.query == ('ws-7', 'topic-7', 'Old {tag} &')
    if empty:
        assert value == ('У вибраній темі немає збережених джерельних свідчень із цією міткою.' if language == 'uk' else
                         'No saved evidence has this tag in the selected topic.')
    else:
        assert 'Дослівно {text} & café' in value and 'Raw {note} &' in value and 'Author {raw} & 2026' in value
        assert ('Дослівна цитата:' if language == 'uk' else 'Exact quotation:') in value
    assert not frame.library.writes and frame.evidence.note.focuses == 2


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_find_cancel_and_scope_rejection(language):
    frame = Frame(language)
    dialog = Dialog()
    handler = actions.ResearchActions(frame, dialog)
    handler.find_evidence_by_tag()
    assert not dialog.shown and frame.evidence.note.focuses == 1
    assert frame.messages[-1] == ('Пошук джерельних свідчень за міткою скасовано.' if language == 'uk' else 'Evidence tag search cancelled.')
    dialog.answer = 'Old {tag} &'
    dialog.during = lambda: setattr(frame, 'active', ('ws-other', 'topic-other'))
    handler.find_evidence_by_tag()
    assert not dialog.shown and not hasattr(frame.library, 'query')
    assert frame.messages[-1].startswith('Пошук джерельних свідчень за міткою не завершено:' if language == 'uk' else 'Evidence tag search not completed:')


@pytest.mark.parametrize('initial, final', [('en', 'uk'), ('uk', 'en')])
def test_tag_search_after_modal_language_switch_uses_one_locale(initial, final, monkeypatch):
    monkeypatch.setattr(actions, 'format_citation', lambda anchor: 'Author {raw}')
    frame = Frame(initial)
    dialog = Dialog('Old {tag} &', during=lambda: setattr(frame, 'ui_language', final))
    actions.ResearchActions(frame, dialog).find_evidence_by_tag()
    title, value = dialog.shown[0]
    assert title == ('Джерельні свідчення з міткою Old {tag} &' if final == 'uk' else
                     'Evidence tagged Old {tag} &')
    assert ('Дослівна цитата:' if final == 'uk' else 'Exact quotation:') in value
    assert 'Author {raw}' in value and 'Дослівно {text} & café' in value
    assert frame.library.query == ('ws-7', 'topic-7', 'Old {tag} &')

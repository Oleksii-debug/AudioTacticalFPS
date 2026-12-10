"""Real retained-source/export contracts with controlled modal choices; native proof is separate."""
import ast
from copy import deepcopy
from html import escape
import importlib.util
from pathlib import Path
from string import Formatter
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.document_formats import file_dialog_wildcard
from carr_library.research.export_file import (capture_export_destination, export_completion,
    validate_export_path_syntax, write_binary_export, write_export)
from carr_library.ui.desktop_dialog_labels import (
    _UK, desktop_dialog_translator, document_wildcard, import_result_summary)
from carr_library.ui.import_center import row_details


@pytest.fixture
def route(tmp_path):
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    frame = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    names = {'add_text', 'import_books', 'export_topic', 'check_installation'}
    frame.bases, frame.keywords = [], []
    frame.body = [n for n in frame.body if isinstance(n, ast.FunctionDef) and n.name in names]
    dialogs, jobs, reports, shown = [], [], [], []
    state = NS(paths=[], path=str(tmp_path / 'topic.md'), selected=0, modal=1, on_show=lambda: None)

    class Picker:
        def __init__(self, parent, title, **kwargs):
            self.parent, self.title, self.options, self.destroyed = parent, title, kwargs, False
            dialogs.append(self)
        def ShowModal(self):
            state.on_show()
            return state.modal
        def GetPaths(self): return state.paths
        def GetPath(self): return state.path
        def GetFilterIndex(self): return state.selected
        def Destroy(self): self.destroyed = True

    env = dict(__package__='carr_library.ui', Path=Path,
        wx=NS(FileDialog=Picker, ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_MULTIPLE=8, FD_SAVE=16),
        file_dialog_wildcard=file_dialog_wildcard, validate_export_path_syntax=validate_export_path_syntax,
        approve_export_destination=lambda parent, target, *, private_root:
            capture_export_destination(target, private_root=private_root),
        write_export=write_export, write_binary_export=write_binary_export, export_completion=export_completion,
        show_text=lambda parent, title, text: shown.append((title, text)))
    exec(compile(ast.Module(body=[frame], type_ignores=[]), str(source), 'exec'), env)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source scope {literal} & Україна')
    topic = app.create_topic(workspace, 'Topic {literal} & Україна')
    original = 'Railway exact {source} & Україна.\nSecond original line.'
    imported = app.add_text(workspace, 'Source title {literal}', original)
    hit, = app.search(workspace, 'Railway exact {source} & Україна.')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Separate note {literal} & Україна')
    value = env['DesktopFrame']()
    value.ui_language, value.library, value.active = 'en', app, (workspace, topic)
    value.book, value.cancel_event = None, Event()
    value._workspace, value._topic = lambda: workspace, lambda: (workspace, topic)
    value.report = reports.append
    value.run_job = lambda title, operation, done=None, failed=None, **options: jobs.append(
        NS(title=title, operation=operation, done=done, failed=failed, options=options))
    return NS(frame=value, env=env, app=app, workspace=workspace, topic=topic, jobs=jobs, reports=reports,
        dialogs=dialogs, state=state, shown=shown, original=original,
        original_path=app.assets.resolve(imported['asset']), tmp=tmp_path)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_add_original_text_preserves_every_character_and_captured_prompts(route, language):
    r, calls = route, []
    title, text = 'Added title {name} & Україна', ' Exact {source}\r\nПривіт & <text>.\n'
    r.frame.ui_language = language
    def entry(parent, caption, prompt, **options):
        calls.append((caption, prompt, options))
        parent.ui_language = 'uk' if language == 'en' else 'en'
        return title if len(calls) == 1 else text
    r.env['text_dialog'] = entry
    r.frame.add_text(None)
    assert calls == ([('Add original text', 'Source title', {}),
        ('Original source text', 'Enter the original text exactly. Notes belong in Evidence and Notes.', {'multiline': True})]
        if language == 'en' else [('Додати оригінальний текст', 'Назва джерела', {}),
        ('Оригінальний текст джерела', 'Введіть оригінальний текст без змін. Нотатки додавайте в розділі «Цитати й нотатки».', {'multiline': True})])
    job, = r.jobs
    assert job.title == 'Saving original text'
    result = job.operation()
    assert result['state'] == 'complete' and r.app.assets.resolve(result['asset']).read_bytes() == text.encode('utf-8')
    assert r.original_path.read_bytes() == r.original.encode('utf-8')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('cancel_stage', [0, 1])
def test_text_cancel_never_schedules_or_changes_originals(route, language, cancel_stage):
    r, calls = route, []
    r.frame.ui_language = language
    def entry(*args, **kwargs):
        calls.append(True)
        return None if len(calls) - 1 == cancel_stage else 'Title {literal}'
    r.env['text_dialog'] = entry
    before = r.app.database.read_bytes()
    r.frame.add_text(None)
    assert not r.jobs and len(calls) == cancel_stage + 1 and r.app.database.read_bytes() == before
    assert r.original_path.read_bytes() == r.original.encode('utf-8')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_actual_import_keeps_original_and_captured_completion(route, language):
    r = route
    r.frame.ui_language = language
    path = r.tmp / 'Import {file} & Україна.txt'
    raw = b'\xef\xbb\xbf' + 'Native import {literal} & Україна.\r\n'.encode('utf-8')
    path.write_bytes(raw)
    r.state.paths = [str(path)]
    r.frame.import_books(None)
    dialog, = r.dialogs
    assert dialog.title == ('Import locally owned books' if language == 'en' else 'Імпортувати локальні книжки')
    assert dialog.options['wildcard'].split('|')[1] == file_dialog_wildcard().split('|')[1]
    assert dialog.destroyed
    job, = r.jobs
    assert job.title == 'Importing books' and job.options == dict(progress_unit='files')
    r.frame.ui_language = 'uk' if language == 'en' else 'en'
    result = job.operation()
    assert result[0]['state'] == 'complete'
    job.done(result)
    assert r.reports == ['1 of 1 books imported. ' if language == 'en' else 'Імпортовано книжок: 1 із 1. ']
    assert path.read_bytes() == raw and r.original_path.read_bytes() == r.original.encode('utf-8')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('format,index,suffix', [('markdown', 0, '.md'), ('ris', 2, '.ris'), ('html', 6, '.html')])
def test_actual_export_preserves_original_quote_note_and_captured_status(route, language, format, index, suffix):
    r = route
    r.frame.ui_language = language
    r.state.path, r.state.selected = str(r.tmp / ('export' + suffix)), index
    expected = r.app.export_topic(r.workspace, r.topic, format=format)
    before = r.app.database.read_bytes()
    r.frame.export_topic(None)
    dialog, = r.dialogs
    assert dialog.title == ('Export topic' if language == 'en' else 'Експортувати тему') and dialog.destroyed
    assert dialog.options['wildcard'].split('|')[1::2] == ['*.md','*.txt','*.ris','*.bib','*.csv','*.docx','*.html']
    job, = r.jobs
    assert job.title == 'Exporting verified topic'
    r.frame.ui_language = 'uk' if language == 'en' else 'en'
    result = job.operation()
    job.done(result)
    assert Path(r.state.path).read_text(encoding='utf-8') == expected
    assert r.original_path.read_bytes() == r.original.encode('utf-8') and r.app.database.read_bytes() == before
    note = 'Separate note {literal} & Україна'
    assert ((escape(note, quote=False) if format == 'html' else note) in expected) is (format != 'ris')
    assert r.reports and r.reports[-1].startswith((
        'Bibliography exported.' if format == 'ris' else 'Research document exported' if format == 'html' else 'Topic exported')
        if language == 'en' else ('Бібліографію експортовано.' if format == 'ris' else
            'Дослідницький документ експортовано' if format == 'html' else 'Тему експортовано'))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('rejection', ['cancel', 'format', 'extension', 'scope', 'private'])
def test_export_refusals_do_not_schedule_or_publish(route, language, rejection):
    r = route
    r.frame.ui_language = language
    if rejection == 'cancel': r.state.modal = 0
    elif rejection == 'format': r.state.selected = 9
    elif rejection == 'extension': r.state.selected = 6
    elif rejection == 'scope': r.state.on_show = lambda: setattr(r.frame, 'active', (r.workspace, 'different-topic'))
    elif rejection == 'private': r.state.path = str(r.app.root / 'forbidden.md')
    before = r.app.database.read_bytes()
    r.frame.export_topic(None)
    assert not r.jobs and not Path(r.state.path).exists() and r.dialogs[0].destroyed
    assert r.app.database.read_bytes() == before and r.original_path.read_bytes() == r.original.encode('utf-8')
    if rejection == 'cancel':
        assert not r.reports
    else:
        assert r.reports[-1].startswith('Export not completed: ' if language == 'en' else 'Експорт не завершено: ')
        if language == 'uk':
            assert not any(token in r.reports[-1] for token in ('Choose ', 'The selected ', 'Export again '))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_late_export_stop_keeps_original_and_has_localized_failure(route, language, monkeypatch):
    r = route
    r.frame.ui_language = language
    original_export = r.app.export_topic
    def rendered_then_stopped(*args, **kwargs):
        result = original_export(*args, **kwargs)
        r.frame.cancel_event.set()
        return result
    monkeypatch.setattr(r.app, 'export_topic', rendered_then_stopped)
    r.frame.export_topic(None)
    job, = r.jobs
    with pytest.raises(TimeoutError) as failure:
        job.operation()
    job.failed(failure.value)
    assert not Path(r.state.path).exists() and r.original_path.read_bytes() == r.original.encode('utf-8')
    assert r.reports[-1] == ('Export not completed: Export cancelled; the destination was not changed.' if language == 'en' else
        'Експорт не завершено: Експорт скасовано; файл призначення не змінено.')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('build_id', [None, '01234acde567'])
def test_real_installation_self_check_uses_captured_result_language(route, language, build_id, monkeypatch):
    from carr_library import installed_setup
    calls = []
    def read_build():
        calls.append(True)
        return build_id
    monkeypatch.setattr(installed_setup, 'installed_build_id', read_build)
    r = route
    r.frame.ui_language = language
    r.frame.check_installation(None)
    job, = r.jobs
    assert job.title == 'Checking this installation'
    assert not calls
    result = job.operation()
    assert result['status'] == 'PASS' and len(result['checks']) == 9
    assert calls == [True]
    r.frame.ui_language = 'uk' if language == 'en' else 'en'
    job.done(result)
    title, body = r.shown[-1]
    assert title == ('Installation check' if language == 'en' else 'Перевірка встановлення')
    assert calls == [True]
    expected_id = (build_id or ('unavailable' if language == 'en' else 'недоступний'))
    assert body.splitlines()[0] == ('Build ID: ' if language == 'en' else 'Номер збірки: ') + expected_id
    assert body.endswith('All checks passed.' if language == 'en' else 'Усі перевірки пройдено.')
    assert ('exact quotation' if language == 'en' else 'точна цитата') in body
    assert result['native_gui'] == result['windows_nvda'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_details_translate_owned_chrome_and_leave_values_literal(language):
    tr = desktop_dialog_translator(NS(ui_language=language))
    row = dict(file='File {raw} & Україна', state='quarantined', message='Diagnostic {error} & <raw>',
        result=dict(error='Other {data} & Україна', warnings=['logical_locator_not_page','markdown_markup_preserved']),
        duplicate_of='Original {id}', manifest=dict(size=17))
    before = deepcopy(row)
    text = row_details(row, tr=tr)
    assert row == before and all(value in text for value in (row['file'], row['message'], row['result']['error'], row['duplicate_of']))
    assert ('File: ' if language == 'en' else 'Файл: ') in text
    assert ('Extraction notes:' if language == 'en' else 'Примітки щодо видобування:') in text
    assert ('Locations are logical segments' if language == 'en' else 'Позиції позначають логічні сегменти') in text
    if language == 'en': assert text == row_details(row)
    summary = import_result_summary([row], tr)
    assert row['file'] in summary and row['message'] in summary


def test_translation_templates_and_existing_supported_suffixes_are_preserved():
    fields = lambda value: {key for _,key,_,_ in Formatter().parse(value) if key is not None}
    for english, ukrainian in _UK.items():
        assert fields(english) == fields(ukrainian), english
    raw = file_dialog_wildcard()
    assert document_wildcard(raw, desktop_dialog_translator(NS(ui_language='en'))) == raw
    assert document_wildcard(raw, desktop_dialog_translator(NS(ui_language='uk'))).split('|')[1] == raw.split('|')[1]


@pytest.mark.parametrize('text,rich', [('a'*4096,False), ('a'*4095+'\n',True), ('Україна '+('🙂'*2050)+'\nExact {source}',True)])
def test_long_native_report_uses_document_control_without_changing_content(text, rich, monkeypatch):
    from carr_library.ui import research_actions
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    func = next(n for n in ast.parse(source.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name == 'show_text')
    observed = {}
    def record(*args, **kwargs):
        observed.update(kwargs)
        return NS(SetName=lambda name: observed.update(name=name), SetInsertionPoint=lambda pos: observed.update(position=pos), SetFocus=lambda: observed.update(focus=True))
    dialog = NS(SetSizer=lambda value: None, SetEscapeId=lambda value: None, ShowModal=lambda: observed.update(modal=True), Destroy=lambda: observed.update(destroyed=True))
    wx = NS(Platform='__WXMSW__', VERTICAL=1, LEFT=2, RIGHT=4, TOP=8, ALL=16, EXPAND=32, ID_CANCEL=1,
            TE_READONLY=64, TE_MULTILINE=128, TE_RICH2=256, Dialog=lambda *a,**k: dialog,
            BoxSizer=lambda *a: NS(Add=lambda *a: None), StaticText=lambda *a,**k: None, TextCtrl=record)
    monkeypatch.setattr(research_actions,'close_dialog_button',lambda *a: None)
    env = dict(__package__='carr_library.ui', wx=wx)
    exec(compile(ast.Module(body=[func],type_ignores=[]),str(source),'exec'),env)
    env['show_text'](None,'Exact report',text)
    assert observed == dict(value=text, style=64|128|(256 if rich else 0), name='Exact report',position=0,focus=True,modal=True,destroyed=True)


@pytest.fixture
def long_report_provider_contract():
    # Pure observation-contract fixture; actual Windows providers are required
    # by the separate native gate. No production control or value is replaced.
    path = Path(__file__).resolve().parents[2] / 'scripts/windows_basic_desktop_dialog_smoke.py'
    spec = importlib.util.spec_from_file_location('basic_provider_contract', path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    expected = ('Literal {source} & Україна \U0001f600\n' * 200) + 'Exact final \f marker'
    uia = expected.replace('\n', '\r')
    msaa = (uia + '\r').encode('utf-16-le')[:4095 * 2].decode('utf-16-le', errors='surrogatepass')
    target = dict(control='report', hwnd=123, expected_name='Report', expected_uia_role=50030,
        expected_msaa_role=42, expected_value=expected, expected_focus=True, expected_enabled=True,
        expected_readonly=True, value_pattern='text', native_class='RICHEDIT50W')
    def value(text, method):
        return dict(result='OBSERVED', complete=True, value=text, method=method, limit=65536,
            utf16_units=len(text.encode('utf-16-le', errors='surrogatepass')) // 2)
    row = dict(control='report', hwnd=123,
        uia=dict(result='OBSERVED', name='Report', role=50030, enabled=True, focusable=True, has_focus=True,
            value_observation=value(uia, 'IUIAutomationTextPattern.DocumentRange.GetText')),
        msaa=dict(result='OBSERVED', name='Report', role=42, state=0x100000 | 0x40 | 4,
            value_observation=value(msaa, 'IAccessible.accValue(CHILDID_SELF)')))
    return helper, target, row


def test_long_report_full_text_and_limited_legacy_value_remain_distinct(long_report_provider_contract):
    helper, target, row = long_report_provider_contract
    before = deepcopy(row)
    result = helper.provider_conformance(target, row, allow_legacy_limit=True)
    assert row == before and row['msaa']['value_observation']['complete'] is True
    assert result['uia']['result'] == 'OBSERVED_FULL_VALUE' and result['uia']['complete'] is True
    assert result['msaa']['result'] == 'OBSERVED_LIMITED_PREFIX' and result['msaa']['complete'] is False
    assert result['msaa']['provider_limit_utf16'] == result['msaa']['utf16_units'] == 4095
    assert row['uia']['value_observation']['value'].endswith('Exact final \f marker')


@pytest.mark.parametrize('damage', [
    'uia-truncated', 'uia-unavailable', 'uia-error', 'uia-wrong-method',
    'msaa-prefix', 'msaa-short', 'msaa-long', 'uia-focus', 'msaa-focus', 'not-report',
])
def test_legacy_value_limit_never_admits_incomplete_or_wrong_native_evidence(long_report_provider_contract, damage):
    helper, target, row = long_report_provider_contract
    uia, msaa = row['uia']['value_observation'], row['msaa']['value_observation']
    if damage == 'uia-truncated':
        uia['value'] = msaa['value']
        uia['utf16_units'] = 4095
    elif damage in ('uia-unavailable', 'uia-error'):
        uia['result'] = 'UNAVAILABLE' if damage == 'uia-unavailable' else 'ERROR'
    elif damage == 'uia-wrong-method':
        uia['method'] = 'IUIAutomationValuePattern.CurrentValue'
    elif damage == 'msaa-prefix':
        msaa['value'] = '!' + msaa['value'][1:]
    elif damage in ('msaa-short', 'msaa-long'):
        count = 4094 if damage == 'msaa-short' else 4096
        msaa['value'] = uia['value'].encode('utf-16-le')[:count * 2].decode('utf-16-le', errors='surrogatepass')
        msaa['utf16_units'] = count
    elif damage == 'uia-focus':
        row['uia']['has_focus'] = False
    elif damage == 'msaa-focus':
        row['msaa']['state'] &= ~4
    before = deepcopy(row)
    with pytest.raises(AssertionError):
        helper.provider_conformance(target, row, allow_legacy_limit=damage != 'not-report')
    assert row == before


@pytest.mark.parametrize('entered', [False, True], ids=['empty', 'literal-source'])
def test_multiline_entry_probe_requires_editable_document_and_complete_values(long_report_provider_contract, entered):
    # Pure probe-contract replay of the actual editable RichEdit failure. These
    # small controls provide observation inputs, not a native-execution claim.
    helper, _, original_row = long_report_provider_contract
    class Field:
        value = ''
        def GetId(self): return 3000
        def GetHandle(self): return 123
        def HasFocus(self): return True
        def IsEditable(self): return True
        def IsMultiLine(self): return True
        def GetValue(self): return self.value
        def GetWindowStyleFlag(self): return 256
    class Label:
        def GetLabel(self): return 'Original source'
    field, visible = Field(), [True]
    button = lambda identity: NS(GetId=lambda: identity, GetHandle=lambda: identity,
                                 HasFocus=lambda: False)
    dialog = NS(FindWindow=button)
    observed = []
    def wait(predicate, *args):
        result = predicate()
        assert result
        if False: yield
        return result
    def providers(phase, targets):
        target = targets[0]
        assert phase == 'text_entry' and target['expected_readonly'] is False
        assert target['expected_uia_role'] == 50030 and target['value_pattern'] == 'text'
        assert target['native_class'] == 'RICHEDIT50W' and target['expected_value'] == field.value
        row = deepcopy(original_row)
        row.update(control=target['control'], hwnd=target['hwnd'])
        row['msaa']['state'] &= ~0x40
        for layer in ('uia', 'msaa'):
            row[layer]['name'] = target['expected_name']
            raw = field.value.replace('\n', '\r') + ('\r' if layer == 'msaa' else '')
            row[layer]['value_observation'].update(value=raw,
                utf16_units=len(raw.encode('utf-16-le', errors='surrogatepass')) // 2)
        before = deepcopy(row)
        conformance = helper.provider_conformance(target, row)
        assert row == before and all(conformance[layer]['complete'] is True for layer in ('uia', 'msaa'))
        observed.append(conformance)
    probe = NS(wx=NS(TextCtrl=Field, StaticText=Label, TE_RICH2=256, ID_OK=5100,
            ID_CANCEL=5101, WXK_ESCAPE=27),
        modal=lambda title: dialog if visible[0] else None, children=lambda parent: [field, Label()], wait=wait,
        native=NS(title=lambda title: True, text=lambda hwnd, **kwargs: 'RICHEDIT50W'),
        type_text=lambda title, value: setattr(field, 'value', value),
        key=lambda title, key: visible.__setitem__(0, False),
        case='add_body_cancel', report={'text_inputs': []}, labels={'ok': 'OK', 'cancel': 'Cancel'}, providers=providers)
    probe.target = lambda control, name, **kwargs: helper.Probe.target(probe, control, name, **kwargs)
    assert list(helper.Probe.text_entry(probe, 'Original source text', 'Original source',
        helper.BODY if entered else None, multiline=True, cancel=True)) == []
    assert len(observed) == 1 and visible == [False]
    assert field.value == (helper.BODY if entered else '')


def test_editable_document_cannot_use_readonly_report_legacy_limit(long_report_provider_contract):
    helper, target, row = long_report_provider_contract
    target['expected_readonly'] = False
    row['msaa']['state'] &= ~0x40
    before = deepcopy(row)
    with pytest.raises(AssertionError):
        helper.provider_conformance(target, row, allow_legacy_limit=True)
    assert row == before


@pytest.fixture
def file_type_observation(long_report_provider_contract):
    # Pure native-observation contract. The Windows gate supplies real handles,
    # UI mode, list state and keyboard observations; these are explicit inputs.
    helper, _, _ = long_report_provider_contract
    state = dict(dialog_hwnd=100, foreground_hwnd=100, foreground_pid=77, combo_hwnd=123,
        combo_pid=77, combo_class='ComboBox', combo_enabled=True, item_hwnd=0, item_pid=0,
        list_hwnd=124, list_pid=77, list_visible=False, focus_hwnd=123, dropped=False,
        selected_index=2, current_label='RIS (*.ris)', extended_ui=True)
    expected = dict(dialog=100,combo=123,pid=77,dropped=False,index=2,label='RIS (*.ris)')
    return helper, state, expected


def test_extended_combo_opening_is_not_a_committed_file_type(file_type_observation):
    helper, final, expected = file_type_observation
    opened = dict(final, dropped=True, list_visible=True, selected_index=0,
        current_label='Markdown (*.md)', focus_hwnd=124)
    assert helper.file_type_state_matches(opened,dialog=100,combo=123,pid=77,dropped=True)
    assert not helper.file_type_state_matches(opened,dialog=100,combo=123,pid=77,dropped=True,index=1)
    pending = dict(opened, selected_index=2)
    assert not helper.file_type_state_matches(pending,**expected)
    before = deepcopy(final)
    assert helper.file_type_state_matches(final,**expected) and final == before


@pytest.mark.parametrize('damage', ['foreign-list','focus','index','label','still-open'])
def test_file_type_commit_refuses_wrong_owner_focus_or_uncommitted_selection(file_type_observation, damage):
    helper, state, expected = file_type_observation
    if damage == 'foreign-list': state['list_pid'] = 88
    elif damage == 'focus': state['focus_hwnd'] = 999
    elif damage == 'index': state['selected_index'] = 1
    elif damage == 'label': state['current_label'] = 'Markdown (*.md)'
    else: state.update(dropped=True,list_visible=True)
    before = deepcopy(state)
    assert helper.file_type_state_matches(state,**expected) is False and state == before

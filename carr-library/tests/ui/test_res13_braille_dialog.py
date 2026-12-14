"""Synthetic dialog admission, locale and receipt tests; no native wx or NVDA."""
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.reader import braille_export, narration
from carr_library.research.export_file import ExportReceipt
from carr_library.ui import document_conversion, export_destination, research_actions


@pytest.fixture
def route(monkeypatch, tmp_path):
    calls = []
    original = SimpleNamespace(root=tmp_path / 'library')
    frame = SimpleNamespace(library=original, working=False, busy=False,
                            _closing=False, ui_language='en', cancel_event=Event())
    frame.report = lambda text: calls.append(('report', text))
    frame.run_job = lambda title, operation, done, failed: calls.append(('job', title, operation, done, failed))
    source, target = tmp_path / 'джерело.txt', tmp_path / 'результат.txt'
    receipt, approval = ExportReceipt(tmp_path / 'published.txt'), object()
    state = SimpleNamespace(index=0, output=0, dimensions={'cells': '40', 'lines': '25'},
                            stop=None, mutate=lambda stage: None, approve=True, shown=[], paths=[])
    wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8)

    class FileDialog:
        def __init__(self, parent, title, **kwargs):
            self.stage = 'source' if kwargs['style'] & wx.FD_OPEN else 'target'
            calls.append((self.stage, title, kwargs))
            state.mutate(self.stage + '-create')

        def ShowModal(self):
            state.shown.append(self.stage)
            state.mutate(self.stage)
            return 0 if state.stop == self.stage else wx.ID_OK

        def GetPath(self):
            state.paths.append(self.stage)
            state.mutate(self.stage + '-path')
            return str(source if self.stage == 'source' else target)

        def Destroy(self):
            calls.append(('destroy', self.stage))
            state.mutate(self.stage + '-destroy')

    class NativeDialogs:
        def choose(self, parent, title, label, choices):
            stage = 'table' if len(choices) == len(braille_export.TABLES) else 'format'
            calls.append((stage, title, label, choices))
            state.mutate(stage)
            return None if state.stop == stage else state.index if stage == 'table' else state.output

        def fields(self, parent, title, fields):
            calls.append(('layout', title, fields))
            state.mutate('layout')
            return None if state.stop == 'layout' else dict(state.dimensions)

    def approve(parent, path, *, private_root):
        calls.append(('approve', path, private_root))
        state.mutate('approve')
        return approval if state.approve else None

    def export(source, target, **kwargs):
        calls.append(('export', source, target, kwargs))
        return receipt

    wx.FileDialog = FileDialog
    monkeypatch.setitem(sys.modules, 'wx', wx)
    monkeypatch.setattr(research_actions, 'NativeDialogs', NativeDialogs)
    monkeypatch.setattr(export_destination, 'approve_export_destination', approve)
    monkeypatch.setattr(narration, 'protect_original_path', lambda *args: calls.append(('protect', *args)))
    real_export = braille_export.export_reading_file
    monkeypatch.setattr(braille_export, 'export_reading_file', export)
    return SimpleNamespace(frame=frame, calls=calls, state=state, source=source, target=target,
                           original=original, receipt=receipt, approval=approval, real_export=real_export)


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('index', range(len(braille_export.TABLES)))
def test_locale_does_not_change_table_identity_or_approved_path(route, language, index):
    route.frame.ui_language = language
    route.state.index = index
    document_conversion.export_braille(route.frame)
    source = next(c for c in route.calls if c[0] == 'source')
    table = next(c for c in route.calls if c[0] == 'table')
    target = next(c for c in route.calls if c[0] == 'target')
    job = next(c for c in route.calls if c[0] == 'job')
    if language == 'uk':
        assert source[1].startswith('Виберіть') and table[1].startswith('Виберіть')
        assert 'Англійська' in table[3][1] and 'зі скороченнями' in table[3][2]
        assert target[1].startswith('Експорт')
    else:
        assert source[1].startswith('Choose') and table[1].startswith('Choose')
        assert table[3] == tuple(label for _, label in braille_export.TABLES)
        assert target[1].startswith('Export')
    assert source[2]['wildcard'].endswith('|*.txt') and target[2]['wildcard'].endswith('|*.txt')
    assert target[2]['defaultFile'] == route.source.stem + '.braille.txt'
    assert job[1] == ('Локальне перетворення тексту читання на шрифт Брайля Unicode' if language == 'uk'
                      else 'Translating reading text to Unicode Braille locally')
    job[3](job[2]())
    exported = next(c for c in route.calls if c[0] == 'export')
    assert exported[1:3] == (route.source, route.target)
    assert exported[3]['table'] == braille_export.TABLES[index][0]
    assert exported[3]['approval'] is route.approval
    assert exported[3]['private_root'] == route.original.root
    assert exported[3]['output_format'] == 'unicode'
    assert (exported[3]['cells_per_line'], exported[3]['lines_per_page']) == (40, 25)
    assert not exported[3]['cancelled']()
    assert str(route.receipt.path) in route.calls[-1][1]
    assert ('експортовано' if language == 'uk' else 'exported') in route.calls[-1][1]


@pytest.mark.parametrize('stage', ['source', 'table', 'format', 'target', 'approve'])
@pytest.mark.parametrize('change', ['library', 'root', 'busy', 'closing'])
def test_modal_state_change_prevents_job(route, stage, change):
    def mutate(current):
        if current == stage:
            if change == 'library':
                route.frame.library = SimpleNamespace(root=route.original.root)
            elif change == 'root':
                route.original.root = route.original.root / 'other'
            elif change == 'busy':
                route.frame.busy = True
            else:
                route.frame._closing = True
    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('job', 'export') for c in route.calls)
    if stage != 'approve':
        assert not any(c[0] == 'approve' for c in route.calls)
    opened = [c[0] for c in route.calls if c[0] in ('source', 'target')]
    assert [c[1] for c in route.calls if c[0] == 'destroy'] == opened


@pytest.mark.parametrize('stage', ['source', 'table', 'format', 'target', 'approve'])
def test_decline_at_every_stage_does_not_schedule(route, stage):
    route.state.stop = stage
    route.state.approve = stage != 'approve'
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('job', 'export') for c in route.calls)


@pytest.mark.parametrize('index', [-1, 4, True, '0'])
def test_invalid_choice_rejected_before_target_picker(route, index):
    route.state.index = index
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('target', 'approve', 'job') for c in route.calls)
    assert 'could not start' in route.calls[-1][1]


def test_missing_library_reports_localized_error_without_dialog(route):
    route.frame.library = None
    route.frame.ui_language = 'uk'
    document_conversion.export_braille(route.frame)
    assert route.calls == [('report', 'Спочатку відкрийте бібліотеку.')]


def test_worker_cancellation_checks_close_and_root_change(route):
    document_conversion.export_braille(route.frame)
    job = next(c for c in route.calls if c[0] == 'job')
    job[2]()
    cancelled = route.calls[-1][3]['cancelled']
    assert not cancelled()
    route.frame.cancel_event.set()
    assert cancelled()
    route.frame.cancel_event.clear()
    route.frame._closing = True
    assert cancelled()
    route.frame._closing = False
    route.original.root = route.original.root / 'changed'
    assert cancelled()



_MODAL_BOUNDARIES = [
    'source-create', 'source', 'source-path', 'source-destroy', 'table', 'format',
    'target-create', 'target', 'target-path', 'target-destroy', 'approve',
]


@pytest.mark.parametrize('stage', _MODAL_BOUNDARIES)
def test_reentrant_menu_event_does_not_open_another_export(route, stage):
    entered = False

    def mutate(current):
        nonlocal entered
        if current == stage and not entered:
            entered = True
            document_conversion.export_braille(route.frame)

    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert entered
    for kind in ('source', 'table', 'format', 'target', 'approve', 'job'):
        assert sum(c[0] == kind for c in route.calls) == 1


@pytest.mark.parametrize('stage', _MODAL_BOUNDARIES)
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_native_failure_is_reported_and_next_export_can_start(route, stage, language):
    route.frame.ui_language = language

    def mutate(current):
        if current == stage:
            raise RuntimeError('synthetic native failure')

    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert not any(c[0] == 'job' for c in route.calls)
    prefix = 'Не вдалося розпочати' if language == 'uk' else 'Braille export could not start'
    assert any(c[0] == 'report' and c[1].startswith(prefix)
               and 'synthetic native failure' in c[1] for c in route.calls)
    route.state.mutate = lambda current: None
    document_conversion.export_braille(route.frame)
    assert sum(c[0] == 'job' for c in route.calls) == 1


@pytest.mark.parametrize('stage', ['source', 'table', 'format', 'target', 'approve'])
def test_decline_releases_modal_guard_for_next_export(route, stage):
    route.state.stop = stage
    route.state.approve = stage != 'approve'
    document_conversion.export_braille(route.frame)
    assert not any(c[0] == 'job' for c in route.calls)
    route.state.stop = None
    route.state.approve = True
    document_conversion.export_braille(route.frame)
    assert sum(c[0] == 'job' for c in route.calls) == 1



@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('warning', [None, 'Synthetic retained staging cleanup warning.'])
def test_publication_receipt_uses_path_and_preserves_cleanup_warning(route, language, warning):
    route.frame.ui_language = language
    document_conversion.export_braille(route.frame)
    job = next(c for c in route.calls if c[0] == 'job')
    receipt = ExportReceipt(route.receipt.path, warning)
    job[3](receipt)
    message = (f'Шрифт Брайля Unicode експортовано до {receipt.path}.' if language == 'uk'
               else f'Unicode Braille exported to {receipt.path}.')
    assert route.calls[-1] == ('report', message + (' ' + warning if warning else ''))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index', range(len(braille_export.TABLES)))
def test_brf_uses_exact_selected_table_layout_destination_and_captured_locale(route, language, index):
    route.frame.ui_language = language
    route.state.index, route.state.output = index, 1
    route.state.dimensions = {'cells': '37', 'lines': '22'}
    document_conversion.export_braille(route.frame)
    target = next(c for c in route.calls if c[0] == 'target')
    layout = next(c for c in route.calls if c[0] == 'layout')
    assert target[2]['defaultFile'] == route.source.stem + '.brf'
    assert target[2]['wildcard'].endswith('|*.brf')
    assert [row[0] for row in layout[2]] == ['cells', 'lines']
    assert [row[2] for row in layout[2]] == ['40', '25']
    job = next(c for c in route.calls if c[0] == 'job')
    assert job[1] == ('Локальне перетворення тексту читання на шестикрапковий BRF' if language == 'uk'
                      else 'Translating reading text to six-dot BRF locally')
    route.frame.ui_language = 'en' if language == 'uk' else 'uk'
    job[3](job[2]())
    exported = next(c for c in route.calls if c[0] == 'export')
    assert exported[1:3] == (route.source, route.target)
    assert exported[3]['table'] == braille_export.TABLES[index][0]
    assert exported[3]['output_format'] == 'brf'
    assert (exported[3]['cells_per_line'], exported[3]['lines_per_page']) == (37, 22)
    assert exported[3]['approval'] is route.approval
    assert exported[3]['private_root'] == route.original.root
    assert route.calls[-1] == ('report',
        (f'Шестикрапковий BRF експортовано до {route.receipt.path}: 37 клітинок у рядку, 22 рядків на сторінці.'
         if language == 'uk' else
         f'Six-dot BRF exported to {route.receipt.path}: 37 cells per line, 22 lines per page.'))


@pytest.mark.parametrize('stage', ['format', 'layout'])
def test_declined_new_format_stage_cannot_create_output_authority(route, stage):
    route.state.output, route.state.stop = 1, stage
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('target', 'approve', 'job') for c in route.calls)
    assert route.frame._braille_export_modal_active is False


@pytest.mark.parametrize('choice', [-1, 2, True, 0.5, '1'])
def test_invalid_format_selection_is_refused_before_save_dialog(route, choice):
    route.state.output = choice
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('layout', 'target', 'approve', 'job') for c in route.calls)
    assert any(c[0] == 'report' and 'Choose Unicode Braille or six-dot BRF' in c[1] for c in route.calls)


@pytest.mark.parametrize('dimensions', [
    {'cells': '0', 'lines': '25'}, {'cells': '256', 'lines': '25'},
    {'cells': '40', 'lines': '0'}, {'cells': '40', 'lines': '101'},
    {'cells': '40.5', 'lines': '25'}, {'cells': '', 'lines': '25'},
])
def test_invalid_page_dimensions_cannot_open_destination_or_start_translation(route, dimensions):
    route.state.output, route.state.dimensions = 1, dimensions
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('target', 'approve', 'job') for c in route.calls)
    assert route.calls[-1][0] == 'report'


@pytest.mark.parametrize('change', ['library', 'root', 'busy', 'closing'])
def test_layout_modal_cannot_resume_after_its_owning_scope_is_revoked(route, change):
    route.state.output = 1
    def mutate(stage):
        if stage == 'layout':
            if change == 'library':
                route.frame.library = SimpleNamespace(root=route.original.root)
            elif change == 'root':
                route.original.root = route.original.root / 'new'
            elif change == 'busy':
                route.frame.busy = True
            else:
                route.frame._closing = True
    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert not any(c[0] in ('target', 'approve', 'job') for c in route.calls)
    assert route.frame._braille_export_modal_active is False


def test_layout_modal_reentry_is_ignored_and_does_not_duplicate_a_job(route):
    route.state.output = 1
    route.state.mutate = lambda stage: document_conversion.export_braille(route.frame) if stage == 'layout' else None
    document_conversion.export_braille(route.frame)
    for kind in ('source', 'table', 'format', 'layout', 'target', 'approve', 'job'):
        assert sum(c[0] == kind for c in route.calls) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_worker_brf_refusal_keeps_captured_language_and_literal_values(route, language):
    route.frame.ui_language = language
    route.state.output = 1
    document_conversion.export_braille(route.frame)
    job = next(c for c in route.calls if c[0] == 'job')
    route.frame.ui_language = 'en' if language == 'uk' else 'uk'
    job[4](braille_export.BrailleFormatError(
        'BRF line {line} has {cells} cells; the selected width is {width}. Reflow the source or choose Unicode Braille.',
        line=3, cells=41, width=40))
    expected = ('Не вдалося експортувати шрифт Брайля: Рядок BRF 3 містить 41 клітинок; вибрана ширина — 40. '
                'Змініть переноси в джерелі або виберіть шрифт Брайля Unicode.' if language == 'uk' else
                'Braille export failed: BRF line 3 has 41 cells; the selected width is 40. '
                'Reflow the source or choose Unicode Braille.')
    assert route.calls[-1] == ('report', expected)
    job[4](ValueError('Original {opaque detail} & Україна'))
    assert route.calls[-1][1].endswith('Original {opaque detail} & Україна')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('guard', ['original', 'private'])
def test_actual_destination_guards_keep_files_and_localize_only_owned_diagnostics(route, monkeypatch, language, guard):
    import os
    from carr_library.research.export_file import capture_export_destination
    raw = 'Original {literal source} & Україна'.encode('utf-8')
    route.source.write_bytes(raw)
    route.frame.ui_language = language
    route.state.mutate = lambda stage: setattr(route.frame, 'ui_language', 'uk' if language == 'en' else 'en') if stage == 'target' else None
    monkeypatch.setattr(narration, 'protect_original_path', braille_export.protect_original_path)
    if guard == 'original':
        os.link(route.source, route.target)
    else:
        route.original.root = route.target.parent
        monkeypatch.setattr(export_destination, 'approve_export_destination',
            lambda parent, path, *, private_root: capture_export_destination(path, private_root=private_root))
    document_conversion.export_braille(route.frame)
    prefix = 'Braille export could not start: ' if language == 'en' else 'Не вдалося розпочати експорт шрифтом Брайля: '
    english = ('The original source file is immutable. Choose a separate reading-copy or project filename.' if guard == 'original'
               else 'Choose an export destination outside the private library folder.')
    ukrainian = ('Початковий файл джерела незмінний. Виберіть окреме ім’я файла копії для читання або проєкту.' if guard == 'original'
                 else 'Виберіть місце експорту поза приватною папкою бібліотеки.')
    assert route.calls[-1] == ('report', prefix + (english if language == 'en' else ukrainian))
    assert not any(row[0] in ('job', 'export') for row in route.calls)
    assert route.source.read_bytes() == raw
    if guard == 'original':
        assert route.target.read_bytes() == raw
    else:
        assert not route.target.exists()
    route.calls.clear()
    route.frame.ui_language = language
    monkeypatch.setattr(narration, 'protect_original_path', lambda *args: None)
    literal = 'Unknown {original path} & Україна'
    def opaque_error(*args, **kwargs):
        raise OSError(literal)
    monkeypatch.setattr(export_destination, 'approve_export_destination', opaque_error)
    document_conversion.export_braille(route.frame)
    assert route.calls[-1] == ('report', prefix + literal)
    assert not any(row[0] in ('job', 'export') for row in route.calls)
    assert route.source.read_bytes() == raw


@pytest.mark.parametrize('stage', ['source-create', 'source', 'target-create', 'target'])
@pytest.mark.parametrize('change', ['library', 'root', 'busy', 'closing'])
def test_revoked_picker_is_not_shown_or_queried_after_native_boundary(route, stage, change):
    def mutate(current):
        if current == stage:
            if change == 'library':
                route.frame.library = SimpleNamespace(root=route.original.root)
            elif change == 'root':
                route.original.root = route.original.root / 'new'
            elif change == 'busy':
                route.frame.busy = True
            else:
                route.frame._closing = True
    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    picker = stage.split('-')[0]
    if stage.endswith('-create'):
        assert picker not in route.state.shown
    assert picker not in route.state.paths
    assert not any(c[0] == 'job' for c in route.calls)
    assert route.frame._braille_export_modal_active is False


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['source', 'source-path', 'target', 'target-path'])
@pytest.mark.parametrize('failure', [OSError, ValueError, RuntimeError])
def test_picker_dual_failure_preserves_primary_cleanup_and_safe_retry(route, language, stage, failure):
    route.frame.ui_language = language
    picker = stage.split('-')[0]
    route.source.write_bytes(b'original')
    route.target.write_bytes(b'prior output')
    primary = 'primary {detail} Україна'
    secondary = 'secondary {cleanup} &'

    def mutate(current):
        if current == stage:
            raise failure(primary)
        if current == picker + '-destroy':
            raise RuntimeError(secondary)

    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    prefix = ('Braille export could not start: ' if language == 'en' else
              'Не вдалося розпочати експорт шрифтом Брайля: ')
    cleanup = ('Braille file picker cleanup also failed: ' if language == 'en' else
               'Також не вдалося закрити діалог вибору файла шрифту Брайля: ')
    assert [c[1] for c in route.calls if c[0] == 'report'] == [
        prefix + primary + ' ' + cleanup + secondary]
    assert not any(c[0] in ('approve', 'job', 'export') for c in route.calls)
    assert route.calls.count(('destroy', picker)) == 1
    assert not route.frame._braille_export_modal_active
    assert route.source.read_bytes() == b'original'
    assert route.target.read_bytes() == b'prior output'

    route.state.mutate = lambda stage: None
    document_conversion.export_braille(route.frame)
    jobs = [c for c in route.calls if c[0] == 'job']
    assert len(jobs) == 1
    jobs[0][3](jobs[0][2]())
    exports = [c for c in route.calls if c[0] == 'export']
    assert len(exports) == 1 and exports[0][1:3] == (route.source, route.target)
    assert exports[0][3]['approval'] is route.approval
    assert route.source.read_bytes() == b'original'
    assert route.target.read_bytes() == b'prior output'


@pytest.mark.parametrize('picker', ['source', 'target'])
@pytest.mark.parametrize('decline', [False, True])
def test_picker_cleanup_only_failure_blocks_export_and_allows_next_open(route, picker, decline):
    route.state.stop = picker if decline else None

    def mutate(stage):
        if stage == picker + '-destroy':
            raise RuntimeError('cleanup only')

    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert route.calls[-1] == ('report', 'Braille export could not start: cleanup only')
    assert not any(c[0] in ('approve', 'job', 'export') for c in route.calls)
    assert route.calls.count(('destroy', picker)) == 1
    assert not route.frame._braille_export_modal_active
    route.state.stop = None
    route.state.mutate = lambda stage: None
    document_conversion.export_braille(route.frame)
    assert sum(c[0] == 'job' for c in route.calls) == 1


@pytest.mark.parametrize('output_format,expected', [
    ('unicode', '⠁\n⠃\n'.encode('utf-8')), ('brf', b'A\r\nB\r\n'),
])
def test_real_file_publication_after_failed_picker_reopen(route, monkeypatch, output_format, expected):
    from carr_library.research.export_file import capture_export_destination
    route.original.root.mkdir()
    original = b'first\r\nsecond\r\n'
    route.source.write_bytes(original)
    route.target.write_bytes(b'prior approved work')
    route.state.output = int(output_format == 'brf')
    monkeypatch.setattr(braille_export, 'export_reading_file', route.real_export)
    monkeypatch.setattr(braille_export, 'translate_text', lambda *args, **kwargs: '⠁\n⠃\n')
    monkeypatch.setattr(export_destination, 'approve_export_destination',
        lambda parent, path, *, private_root: capture_export_destination(path, private_root=private_root))

    def mutate(stage):
        if stage == 'target-path':
            raise OSError('primary target read')
        if stage == 'target-destroy':
            raise RuntimeError('secondary target cleanup')

    route.state.mutate = mutate
    document_conversion.export_braille(route.frame)
    assert 'primary target read' in route.calls[-1][1]
    assert 'secondary target cleanup' in route.calls[-1][1]
    assert not any(c[0] == 'job' for c in route.calls)
    assert route.source.read_bytes() == original
    assert route.target.read_bytes() == b'prior approved work'

    route.state.mutate = lambda stage: None
    document_conversion.export_braille(route.frame)
    jobs = [c for c in route.calls if c[0] == 'job']
    assert len(jobs) == 1
    receipt = jobs[0][2]()
    jobs[0][3](receipt)
    assert receipt.path == route.target and receipt.cleanup_warning is None
    assert route.target.read_bytes() == expected
    assert route.source.read_bytes() == original
    assert set(route.target.parent.iterdir()) == {route.original.root, route.source, route.target}

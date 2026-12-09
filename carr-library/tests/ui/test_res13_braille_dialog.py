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
    frame.run_job = lambda title, operation, done: calls.append(('job', title, operation, done))
    source, target = tmp_path / 'джерело.txt', tmp_path / 'результат.txt'
    receipt, approval = ExportReceipt(tmp_path / 'published.txt'), object()
    state = SimpleNamespace(index=0, stop=None, mutate=lambda stage: None, approve=True)
    wx = SimpleNamespace(ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8)

    class FileDialog:
        def __init__(self, parent, title, **kwargs):
            self.stage = 'source' if kwargs['style'] & wx.FD_OPEN else 'target'
            calls.append((self.stage, title, kwargs))
            state.mutate(self.stage + '-create')

        def ShowModal(self):
            state.mutate(self.stage)
            return 0 if state.stop == self.stage else wx.ID_OK

        def GetPath(self):
            state.mutate(self.stage + '-path')
            return str(source if self.stage == 'source' else target)

        def Destroy(self):
            calls.append(('destroy', self.stage))
            state.mutate(self.stage + '-destroy')

    class NativeDialogs:
        def choose(self, parent, title, label, choices):
            calls.append(('table', title, label, choices))
            state.mutate('table')
            return None if state.stop == 'table' else state.index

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
    monkeypatch.setattr(braille_export, 'export_reading_file', export)
    return SimpleNamespace(frame=frame, calls=calls, state=state, source=source, target=target,
                           original=original, receipt=receipt, approval=approval)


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
    assert job[1] == 'Translating reading text to Unicode Braille locally'
    job[3](job[2]())
    exported = next(c for c in route.calls if c[0] == 'export')
    assert exported[1:3] == (route.source, route.target)
    assert exported[3]['table'] == braille_export.TABLES[index][0]
    assert exported[3]['approval'] is route.approval
    assert exported[3]['private_root'] == route.original.root
    assert not exported[3]['cancelled']()
    assert str(route.receipt.path) in route.calls[-1][1]
    assert ('експортовано' if language == 'uk' else 'exported') in route.calls[-1][1]


@pytest.mark.parametrize('stage', ['source', 'table', 'target', 'approve'])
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


@pytest.mark.parametrize('stage', ['source', 'table', 'target', 'approve'])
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
    'source-create', 'source', 'source-path', 'source-destroy', 'table',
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
    for kind in ('source', 'table', 'target', 'approve', 'job'):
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


@pytest.mark.parametrize('stage', ['source', 'table', 'target', 'approve'])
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


@pytest.mark.parametrize('kind', ['source', 'target'])
@pytest.mark.parametrize('boundary', ['create', 'modal'])
@pytest.mark.parametrize('change', ['library', 'root', 'busy', 'closing'])
def test_revoked_picker_is_not_shown_or_read(route, kind, boundary, change):
    """The native wrapper can dispatch events during construction or ShowModal."""
    visited = []
    revoked_at = kind + '-create' if boundary == 'create' else kind

    def mutate(stage):
        visited.append(stage)
        if stage != revoked_at:
            return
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
    assert revoked_at in visited
    if boundary == 'create':
        assert kind not in visited
    assert kind + '-path' not in visited
    assert visited.count(kind + '-destroy') == 1
    assert not any(c[0] in ('approve', 'job', 'export') for c in route.calls)
    assert not route.frame._braille_export_modal_active

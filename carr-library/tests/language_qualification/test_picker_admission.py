"""Headless native consumer regression with real persisted evidence reports."""
import json
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.ui import language_matrix as module
from carr_library.ui.language_matrix_labels import MATRIX_UK
from carr_library.ui.studio_dialog_language import dialog_translator


class Control:
    def __init__(self):
        self.enabled = True
        self.value = ''
        self.focused = False

    def Enable(self):
        self.enabled = True

    def Disable(self):
        self.enabled = False

    def ChangeValue(self, value):
        self.value = value

    def SetFocus(self):
        self.focused = True


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['busy', 'closing', 'library', 'retired',
    'picker_error', 'destroy_refused', 'destroy_error', 'picker_and_destroy_error',
    'cancel_destroy_error', 'start_refused', 'cancel', 'normal'])
def test_evidence_picker_admission_retains_old_report_and_allows_retry(
        tmp_path, monkeypatch, language, boundary):
    controller = module.LanguageMatrixController()
    row = dict(language_id=controller.catalog.search('Українська')[0].id,
        capability='asr', locale='uk-UA', engine='metadata fixture',
        runtime_identity='synthetic runtime', source_commit='a' * 40,
        proof_sha256='b' * 64, result='failed', detail='Synthetic older observation.')
    report = dict(schema='carr.language-run-evidence/1',
                  catalog_sha256=controller.catalog.source.sha256, observations=[row])
    old = tmp_path / 'old.json'
    new = tmp_path / 'new.json'
    old.write_text(json.dumps(report), encoding='utf-8')
    new.write_text(json.dumps({**report, 'observations': [
        {**row, 'proof_sha256': 'c' * 64, 'detail': 'Synthetic later observation.'}]}), encoding='utf-8')
    old_bytes, new_bytes = old.read_bytes(), new.read_bytes()
    controller.set_evidence(module.parse_run_evidence(json.loads(old_bytes), controller.catalog))
    prior, matrix = controller.evidence, controller.matrix
    library = SimpleNamespace(root=tmp_path)
    host = SimpleNamespace(library=library, _closing=False, working=False,
                           busy=False, cancel_event=Event())
    jobs, destroyed = [], []
    attempt = boundary

    def run_job(title, work, done, failed):
        if attempt == 'start_refused' or host._closing or host.working:
            return None
        jobs.append((work, done, failed))
        return object()
    host.run_job = run_job

    class Picker:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            if attempt == 'busy':
                host.working = True
            elif attempt == 'closing':
                host._closing = True
            elif attempt == 'library':
                host.library = SimpleNamespace(root=tmp_path / 'other')
            elif attempt == 'retired':
                dialog._alive = False
            elif attempt in ('picker_error', 'picker_and_destroy_error'):
                raise RuntimeError('Original picker failure {literal}')
            return 0 if attempt in ('cancel', 'cancel_destroy_error') else 1

        def GetPath(self):
            return str(new)

        def Destroy(self):
            destroyed.append(self)
            if attempt == 'destroy_refused':
                return False
            if attempt in ('destroy_error', 'picker_and_destroy_error', 'cancel_destroy_error'):
                raise RuntimeError('Original cleanup failure {literal}')

    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(Dialog=object,
        FileDialog=Picker, ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4))
    native = module._native_dialog_type()
    dialog = SimpleNamespace(_alive=True, pending=False, GetParent=lambda: host,
        controller=controller, tr=dialog_translator(SimpleNamespace(ui_language=language), MATRIX_UK),
        evidence_button=Control(), refresh_button=Control(), cancel_button=Control(),
        summary=Control(), status=Control(), filter=lambda: None)
    dialog.cancel_button.Disable()
    dialog.status.ChangeValue('Prior view status')
    native.open_evidence(dialog)
    assert len(destroyed) == 1
    assert old.read_bytes() == old_bytes and new.read_bytes() == new_bytes
    assert controller.evidence is prior and controller.matrix is matrix
    if boundary != 'normal':
        assert not jobs and not dialog.pending
        assert dialog.evidence_button.enabled and dialog.refresh_button.enabled
        assert not dialog.cancel_button.enabled and not dialog.status.focused
        if boundary in ('cancel', 'retired'):
            assert dialog.status.value == 'Prior view status'
        elif boundary in ('picker_error', 'picker_and_destroy_error'):
            expected = dialog.tr('Local evidence was not updated. ') + 'Original picker failure {literal}'
            if boundary == 'picker_and_destroy_error':
                expected += dialog.tr(' Dialog cleanup also failed: ') + 'Original cleanup failure {literal}'
            assert dialog.status.value == expected
        elif boundary == 'destroy_refused':
            assert dialog.status.value == (dialog.tr('Local evidence was not updated. ')
                + dialog.tr('The native dialog could not close.'))
        elif boundary in ('destroy_error', 'cancel_destroy_error'):
            assert dialog.status.value == (dialog.tr('Local evidence was not updated. ')
                + 'Original cleanup failure {literal}')
        elif boundary == 'library':
            assert dialog.status.value.endswith('The library changed.' if language == 'en' else 'Бібліотека змінилася.')
        elif boundary == 'start_refused':
            assert dialog.status.value.endswith('The evidence load could not start.' if language == 'en' else 'Не вдалося розпочати завантаження доказів виконання.')
        else:
            assert dialog.status.value == dialog.tr('Finish or cancel the current operation before loading evidence.')
        if boundary == 'retired':
            return
        host.working = host._closing = False
        host.library = library
        attempt = 'normal'
        native.open_evidence(dialog)
        assert len(destroyed) == 2
    assert len(jobs) == 1 and dialog.pending
    work, done, failed = jobs[0]
    result = work()  # Ordinary local JSON read, parser and real catalog checks.
    done(result)
    assert controller.evidence == result and result[0].proof_sha256 == 'c' * 64
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.evidence_button.enabled and dialog.refresh_button.enabled
    assert dialog.status.focused
    assert old.read_bytes() == old_bytes and new.read_bytes() == new_bytes


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['refused_closing', 'refused_busy', 'sync_failure',
    'retired', 'sync_success', 'async_success'])
def test_inventory_refresh_refusal_preserves_records_and_retry(
        tmp_path, monkeypatch, language, boundary):
    import ast
    from pathlib import Path
    from carr_library.audio.engines import Voice

    controller = module.LanguageMatrixController()
    row = dict(language_id=controller.catalog.search('Українська')[0].id,
        capability='asr', locale='uk-UA', engine='metadata fixture',
        runtime_identity='synthetic runtime', source_commit='a' * 40,
        proof_sha256='b' * 64, result='failed', detail='Synthetic older observation.')
    report = tmp_path / 'old.json'
    report.write_text(json.dumps(dict(schema='carr.language-run-evidence/1',
        catalog_sha256=controller.catalog.source.sha256, observations=[row])), encoding='utf-8')
    old_bytes = report.read_bytes()
    controller.set_evidence(module.parse_run_evidence(json.loads(old_bytes), controller.catalog))
    old = module.InstalledVoiceInventory((Voice('fixture:old', 'Old voice',
        ('en',), 'fixture'),), ('Old notice',), 'previous metadata')
    controller.set_inventory(old)
    evidence, matrix = controller.evidence, controller.matrix
    library = SimpleNamespace(root=tmp_path)
    reports, jobs, probes = [], [], []
    host = SimpleNamespace(library=library, _closing=False, working=False,
        busy=False, ui_language=language, cancel_event=Event(), report=reports.append)
    attempt = boundary

    # The actual DesktopFrame admission method returns None for closing or
    # working frames without running the worker or calling its callbacks.
    source = Path(module.__file__).with_name('desktop_app.py')
    method = next(node for node in ast.walk(ast.parse(source.read_text(encoding='utf-8')))
                  if isinstance(node, ast.FunctionDef) and node.name == 'run_job')
    env = dict(__package__='carr_library.ui')
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), env)

    def run_job(title, work, done, failed):
        if attempt in ('refused_closing', 'refused_busy'):
            host._closing = attempt == 'refused_closing'
            host.working = attempt == 'refused_busy'
            return env['run_job'](host, title, work, done, failed)
        if attempt == 'sync_failure':
            failed(RuntimeError('Original submission failure {literal}'))
            return None
        if attempt == 'sync_success':
            done(work())
            return None
        jobs.append((work, done, failed))
        return object()
    host.run_job = run_job

    voice = Voice('fixture:new', 'New voice', ('uk-UA',), 'fixture')
    def registry(selected_library):
        probes.append(selected_library)
        return SimpleNamespace(voices=lambda **kwargs: (voice,), notices=('New notice',))
    monkeypatch.setattr(module, '_voice_registry', registry)
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(Dialog=object))
    native = module._native_dialog_type()
    dialog = SimpleNamespace(_alive=boundary != 'retired', pending=False,
        GetParent=lambda: host, controller=controller,
        tr=dialog_translator(SimpleNamespace(ui_language=language), MATRIX_UK),
        evidence_button=Control(), refresh_button=Control(), cancel_button=Control(),
        summary=Control(), status=Control(), inventory=Control(), filter=lambda: None)
    dialog.inventory.SetInsertionPoint = lambda position: None
    dialog.cancel_button.Disable()
    dialog.status.ChangeValue('Prior view status')
    native.refresh(dialog)
    if boundary not in ('sync_success', 'async_success'):
        assert controller.inventory is old and controller.matrix is matrix
        assert controller.evidence is evidence and report.read_bytes() == old_bytes
        assert not probes and not jobs and not dialog.pending
        assert dialog.refresh_button.enabled and dialog.evidence_button.enabled
        assert not dialog.cancel_button.enabled and not dialog.status.focused
        if boundary == 'retired':
            assert dialog.status.value == 'Prior view status'
            return
        if boundary == 'sync_failure':
            assert dialog.status.value.endswith('Original submission failure {literal}')
        else:
            assert dialog.status.value == (dialog.tr('Voice inventory was not updated. ')
                + dialog.tr('The voice inventory refresh could not start.'))
        host._closing = host.working = False
        attempt = 'async_success'
        native.refresh(dialog)
    if attempt == 'async_success':
        assert len(jobs) == 1 and dialog.pending
        assert controller.inventory is old and controller.matrix is matrix
        work, done, failed = jobs[0]
        done(work())
    assert probes == [library] and controller.inventory.voices == (voice,)
    assert controller.inventory.notices == ('New notice',)
    assert controller.evidence is evidence and report.read_bytes() == old_bytes
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.refresh_button.enabled and dialog.evidence_button.enabled
    assert not dialog.status.focused
    assert dialog.status.value.startswith(dialog.tr('Local inventory updated: {count} voices. Use Ctrl+Tab for details. No exact bindings or acoustic tests were added.', count=1))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('boundary', ['normal', 'modal_error', 'destroy_refused',
    'destroy_error', 'shutdown_error', 'modal_and_cleanup_error'])
def test_language_evidence_view_settles_native_lifetime_and_keeps_primary_error(
        monkeypatch, language, boundary):
    events, reports = [], []
    host = SimpleNamespace(ui_language=language, report=reports.append)
    tr = dialog_translator(host, MATRIX_UK)

    class Dialog:
        def ShowModal(self):
            events.append('show')
            if boundary in ('modal_error', 'modal_and_cleanup_error'):
                raise RuntimeError('Original modal failure {literal}')

        def shutdown(self):
            events.append('shutdown')
            if boundary in ('shutdown_error', 'modal_and_cleanup_error'):
                raise RuntimeError('Original shutdown failure {literal}')

        def Destroy(self):
            events.append('destroy')
            if boundary == 'destroy_refused':
                return False
            if boundary in ('destroy_error', 'modal_and_cleanup_error'):
                raise RuntimeError('Original destroy failure {literal}')

    monkeypatch.setattr(module, '_native_dialog_type', lambda: lambda *args: Dialog())
    module.show_language_matrix(host)
    assert events == ['show', 'shutdown', 'destroy']
    if boundary == 'normal':
        assert not reports
        return
    assert len(reports) == 1
    if boundary in ('modal_error', 'modal_and_cleanup_error'):
        expected = tr('Language evidence view could not open. ') + 'Original modal failure {literal}'
        if boundary == 'modal_and_cleanup_error':
            expected += (tr(' Dialog cleanup also failed: ') + 'Original shutdown failure {literal}'
                + tr(' Dialog cleanup also failed: ') + 'Original destroy failure {literal}')
    else:
        expected = tr('Language evidence view did not close cleanly. ')
        if boundary == 'destroy_refused':
            expected += tr('The native dialog could not close.')
        elif boundary == 'destroy_error':
            expected += 'Original destroy failure {literal}'
        else:
            expected += 'Original shutdown failure {literal}'
    assert reports == [expected]

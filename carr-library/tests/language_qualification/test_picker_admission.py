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
    'picker_error', 'start_refused', 'cancel', 'normal'])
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
            elif attempt == 'picker_error':
                raise RuntimeError('Original picker failure {literal}')
            return 0 if attempt == 'cancel' else 1

        def GetPath(self):
            return str(new)

        def Destroy(self):
            destroyed.append(self)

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
        elif boundary == 'picker_error':
            assert dialog.status.value.endswith('Original picker failure {literal}')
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

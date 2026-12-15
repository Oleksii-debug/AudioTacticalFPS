"""A returned read-only result must not replace a view after its user cancels."""
import json
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.ui import language_matrix as module
from carr_library.ui.language_matrix_labels import MATRIX_UK
from carr_library.ui.studio_dialog_language import dialog_translator


def inventory(label):
    return module.InstalledVoiceInventory((), (label,), 'synthetic metadata')


def frame(tmp_path):
    jobs = []

    def run_job(title, work, done, failed):
        job = (work, done, failed)
        jobs.append(job)
        return job  # A real admitted desktop job returns a non-None Future.

    host = SimpleNamespace(library=SimpleNamespace(root=tmp_path), _closing=False,
        working=False, busy=False, cancel_event=Event(), run_job=run_job)
    return host, jobs


@pytest.mark.parametrize('previous', [False, True])
def test_inventory_late_cancel_preserves_original_view(tmp_path, previous):
    host, jobs = frame(tmp_path)
    controller = module.LanguageMatrixController()
    if previous:
        controller.set_inventory(inventory('original inventory'))
    before_inventory, before_matrix = controller.inventory, controller.matrix
    completed = []
    module.request_voice_inventory(host, controller, completed=completed.append,
                                   failed=lambda error: None)
    returned = inventory('returned, not accepted')
    host.cancel_event.set()
    with pytest.raises(InterruptedError, match='cancelled'):
        jobs[0][1](returned)
    assert controller.inventory is before_inventory
    assert controller.matrix is before_matrix
    assert not completed


def test_inventory_uncancelled_result_reaches_controller(tmp_path):
    host, jobs = frame(tmp_path)
    controller = module.LanguageMatrixController()
    completed = []
    module.request_voice_inventory(host, controller, completed=completed.append,
                                   failed=lambda error: None)
    returned = inventory('returned and accepted')
    jobs[0][1](returned)
    assert controller.inventory is returned and completed == [returned]
    assert controller.matrix.summary()['qualified_entries'] == 0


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


def evidence_fixture(tmp_path, monkeypatch, language, *, previous=False, run_worker=True):
    host, jobs = frame(tmp_path)
    controller = module.LanguageMatrixController()
    language_id = controller.catalog.search('Українська')[0].id
    row = dict(language_id=language_id, capability='asr', locale='uk-UA', engine='metadata fixture',
        runtime_identity='synthetic runtime', source_commit='a' * 40, proof_sha256='b' * 64,
        result='failed', detail='Synthetic record; no actual speech execution.')
    report = dict(schema='carr.language-run-evidence/1', catalog_sha256=controller.catalog.source.sha256,
                  observations=[row])
    if previous:
        controller.set_evidence(module.parse_run_evidence({**report, 'observations': [
            {**row, 'proof_sha256': 'c' * 64, 'detail': 'Earlier synthetic record.'}]}, controller.catalog))
    path = tmp_path / 'evidence.json'
    path.write_text(json.dumps(report), encoding='utf-8')

    class Picker:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return 1

        def GetPath(self):
            return str(path)

        def Destroy(self):
            pass

    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(Dialog=object, FileDialog=Picker,
        ID_OK=1, FD_OPEN=2, FD_FILE_MUST_EXIST=4))
    native = module._native_dialog_type()
    dialog = SimpleNamespace(_alive=True, pending=False, GetParent=lambda: host, controller=controller,
        tr=dialog_translator(SimpleNamespace(ui_language=language), MATRIX_UK),
        evidence_button=Control(), refresh_button=Control(), cancel_button=Control(),
        summary=Control(), status=Control(), filter=lambda: None)
    native.open_evidence(dialog)
    assert dialog.pending and not dialog.evidence_button.enabled and dialog.cancel_button.enabled
    assert len(jobs) == 1
    # Execute ordinary local JSON admission, then leave its GUI result queued.
    observations = jobs[0][0]() if run_worker else None
    return native, dialog, host, jobs[0], observations


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('previous', [False, True])
def test_evidence_late_cancel_keeps_previous_records(tmp_path, monkeypatch, language, previous):
    native, dialog, host, job, observations = evidence_fixture(tmp_path, monkeypatch, language, previous=previous)
    before_evidence, before_matrix = dialog.controller.evidence, dialog.controller.matrix
    native.cancel(dialog)
    job[1](observations)
    assert dialog.controller.evidence is before_evidence and dialog.controller.matrix is before_matrix
    assert not dialog.pending and dialog.evidence_button.enabled and dialog.refresh_button.enabled
    assert not dialog.cancel_button.enabled and not dialog.status.focused
    assert ('cancelled' if language == 'en' else 'скасовано') in dialog.status.value
    assert dialog.controller.matrix.summary()['qualified_entries'] == 0


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_evidence_uncancelled_result_is_accepted(tmp_path, monkeypatch, language):
    native, dialog, host, job, observations = evidence_fixture(tmp_path, monkeypatch, language)
    job[1](observations)
    assert dialog.controller.evidence == observations and dialog.status.focused
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.controller.matrix.summary()['qualified_entries'] == 0
    assert dialog.controller.matrix.summary()['execution_observations'] == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_closed_evidence_dialog_does_not_apply_queued_record(tmp_path, monkeypatch, language):
    native, dialog, host, job, observations = evidence_fixture(tmp_path, monkeypatch, language, previous=True)
    before = dialog.controller.matrix
    native.shutdown(dialog)
    job[1](observations)
    assert host.cancel_event.is_set() and not dialog._alive
    assert dialog.controller.matrix is before and not dialog.status.focused


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_original_worker_error_is_preserved_after_cancel(tmp_path, monkeypatch, language):
    native, dialog, host, job, observations = evidence_fixture(tmp_path, monkeypatch, language, previous=True)
    before = dialog.controller.matrix
    native.cancel(dialog)
    job[2](ValueError('Original input failure'))
    assert 'Original input failure' in dialog.status.value
    assert dialog.controller.matrix is before
    assert not dialog.pending and dialog.evidence_button.enabled and not dialog.cancel_button.enabled


@pytest.mark.parametrize('language, phase, cancelled, terminal', [
    ('en', 'Reading local language execution evidence',
     'Cancellation requested for the current local operation.',
     'Local evidence was not updated. The evidence load was cancelled.'),
    ('uk', 'Читання локальних доказів виконання для мов',
     'Запитано скасування поточної локальної операції.',
     'Локальні докази не оновлено. Завантаження доказів виконання скасовано.'),
])
def test_pending_evidence_phase_survives_filter_and_cancel(tmp_path, monkeypatch, language,
                                                            phase, cancelled, terminal):
    native, dialog, host, job, observations = evidence_fixture(
        tmp_path, monkeypatch, language, previous=True)
    before = dialog.controller.evidence
    assert dialog.status.value == phase
    # Exercise the actual filter method with the same controller. Filtering
    # remains available but must not overwrite the pending operation status.
    dialog.regions = dialog.capabilities = dialog.status_filter = SimpleNamespace(
        GetSelection=lambda: 0)
    dialog.search = SimpleNamespace(GetValue=lambda: 'Українська')
    selections = []
    dialog.languages = SimpleNamespace(Set=lambda rows: selections.append(rows),
                                       SetSelection=lambda index: None)
    dialog.details = SimpleNamespace(ChangeValue=lambda text: None,
                                     SetInsertionPoint=lambda index: None)
    native.filter(dialog)
    assert len(dialog.rows) == 1 and len(selections) == 1
    assert dialog.status.value == phase and dialog.cancel_button.enabled
    native.cancel(dialog)
    native.filter(dialog)
    assert dialog.status.value == cancelled
    # A worker may observe Stop before or after it returns. Known errors are
    # localized; an unknown raw diagnostic is covered by the existing test.
    job[2](InterruptedError('The evidence load was cancelled.'))
    assert dialog.status.value == terminal
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.controller.evidence is before and not dialog.status.focused


@pytest.mark.parametrize('language, phase', [
    ('en', 'Enumerating configured local adapters. The canonical language selection is unchanged.'),
    ('uk', 'Перелік налаштованих локальних адаптерів. Канонічний вибір мов не змінено.'),
])
def test_pending_inventory_phase_survives_filter(tmp_path, monkeypatch, language, phase):
    host, jobs = frame(tmp_path)
    controller = module.LanguageMatrixController()
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(Dialog=object))
    native = module._native_dialog_type()
    dialog = SimpleNamespace(_alive=True, pending=False, GetParent=lambda: host, controller=controller,
        tr=dialog_translator(SimpleNamespace(ui_language=language), MATRIX_UK),
        evidence_button=Control(), refresh_button=Control(), cancel_button=Control(),
        summary=Control(), inventory=Control(), status=Control())
    dialog.regions = dialog.capabilities = dialog.status_filter = SimpleNamespace(
        GetSelection=lambda: 0)
    dialog.search = SimpleNamespace(GetValue=lambda: 'Українська')
    dialog.languages = SimpleNamespace(Set=lambda rows: None, SetSelection=lambda index: None)
    dialog.details = SimpleNamespace(ChangeValue=lambda text: None, SetInsertionPoint=lambda index: None)
    dialog.inventory.SetInsertionPoint = lambda index: None
    dialog.filter = lambda: native.filter(dialog)
    native.refresh(dialog)
    assert len(jobs) == 1 and dialog.pending and dialog.status.value == phase
    dialog.filter()
    assert len(dialog.rows) == 1 and dialog.status.value == phase
    result = inventory('fixture metadata, not language qualification')
    jobs[0][1](result)
    assert controller.inventory is result and not dialog.pending
    assert not dialog.cancel_button.enabled and dialog.refresh_button.enabled
    assert dialog.status.value.startswith('Local inventory updated:' if language == 'en'
                                          else 'Локальний реєстр оновлено:')
    assert controller.matrix.summary()['qualified_entries'] == 0


@pytest.mark.parametrize('language, expected', [
    ('en', 'Local evidence was not updated. Choose a local path, not a mapped network drive.'),
    ('uk', 'Локальні докази не оновлено. Виберіть локальний шлях, а не підключений мережевий диск.'),
])
def test_evidence_mapped_drive_rejected_before_io(tmp_path, monkeypatch, language, expected):
    """Actual shared guard, simulated Win32 drive type; never mount a share."""
    from pathlib import Path
    from carr_library.audio import jobs as audio_jobs, model_manifest
    native, dialog, host, job, _ = evidence_fixture(
        tmp_path, monkeypatch, language, previous=True, run_worker=False)
    before_evidence, before_matrix = dialog.controller.evidence, dialog.controller.matrix
    queried = []
    def remote(anchor):
        queried.append(anchor)
        return 4
    def forbidden(*args, **kwargs):
        pytest.fail('A rejected mapped drive reached filesystem admission or JSON reading.')
    with monkeypatch.context() as scoped:
        scoped.setattr(model_manifest, 'sys', SimpleNamespace(platform='win32'))
        scoped.setattr(model_manifest, '_windows_drive_type', remote)
        scoped.setattr(Path, 'lstat', forbidden)
        scoped.setattr(audio_jobs, 'read_json', forbidden)
        with pytest.raises(model_manifest.ModelManifestError, match='mapped network drive') as caught:
            job[0]()
    assert queried == [tmp_path.anchor]
    job[2](caught.value)
    assert dialog.status.value == expected
    assert dialog.controller.evidence is before_evidence and dialog.controller.matrix is before_matrix
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.refresh_button.enabled and dialog.evidence_button.enabled
    assert dialog.controller.matrix.summary()['qualified_entries'] == 0


@pytest.mark.parametrize('language, invalid, expected', [
    ('en', 'unknown', 'Local evidence was not updated. Select a stable language ID from the canonical catalog.'),
    ('uk', 'unknown', 'Локальні докази не оновлено. Виберіть стабільний ідентифікатор мови з канонічного каталогу.'),
    ('en', 'duplicate', 'Local evidence was not updated. Supply distinct bounded language execution observations.'),
    ('uk', 'duplicate', 'Локальні докази не оновлено. Надайте неповторювані записи мовних виконань у межах установлених обмежень.'),
])
def test_evidence_catalog_rejection_is_localized_and_atomic(tmp_path, monkeypatch, language, invalid, expected):
    from dataclasses import replace
    native, dialog, host, job, observations = evidence_fixture(
        tmp_path, monkeypatch, language, previous=True)
    before_evidence, before_matrix = dialog.controller.evidence, dialog.controller.matrix
    rejected = ((replace(observations[0], language_id='unknown-selected-id'),)
                if invalid == 'unknown' else observations + observations)
    job[1](rejected)
    assert dialog.status.value == expected
    assert dialog.controller.evidence is before_evidence and dialog.controller.matrix is before_matrix
    assert not dialog.pending and not dialog.cancel_button.enabled
    assert dialog.refresh_button.enabled and dialog.evidence_button.enabled
    assert dialog.controller.matrix.summary()['qualified_entries'] == 0

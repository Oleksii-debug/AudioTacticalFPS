"""Real canonical catalog/controller checks; inventory fixtures are metadata only."""
from dataclasses import FrozenInstanceError
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import Voice as EngineVoice
from carr_library.ui import language_matrix as matrix_module


def Voice(identifier, name, engine, language, license='Synthetic metadata fixture'):
    return EngineVoice(identifier, name, (language,), engine, license=license)
from carr_library.ui.language_matrix import (
    CAPABILITY_LABELS, InstalledVoiceInventory, LanguageMatrixController,
    collect_installed_voices, request_voice_inventory,
)


def test_initial_view_and_filters_never_discover_voices(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Initial catalog rendering must not discover a local voice.")

    monkeypatch.setattr(matrix_module, "_voice_registry", forbidden)
    controller = LanguageMatrixController()
    assert len(controller.filter()) == 135
    assert len(controller.filter(region="europe")) == 37
    assert [row.language.label_uk for row in controller.filter("УКРАЇН")] == ["Українська"]
    assert len(controller.filter(capability="tts", status="unsupported")) == 135
    assert controller.filter(status="verified") == ()
    assert controller.inventory is None
    summary = controller.summary()
    assert "Canonical selected entries: 135" in summary
    assert "125 resource entries" in summary
    assert "acoustic tests reported there: 0" in summary
    assert "Qualified language entries: 0" in summary
    assert "Not enumerated" in summary


def test_all_25_capabilities_full_source_labels_and_geography_are_readable():
    controller = LanguageMatrixController()
    selected, = controller.filter("Китайська — стандартна мандаринська")
    detail = controller.details(selected)
    assert selected.language.label_uk in detail
    assert len(selected.capabilities) == len(CAPABILITY_LABELS) == 25
    assert all(label in detail for label in CAPABILITY_LABELS.values())
    assert "Canonical locale: not supplied" in detail
    assert "Canonical voice ID: not supplied" in detail
    assert controller.catalog.source.url in detail
    assert all(association.source_text in detail for association in selected.language.associations)
    assert all(country in detail for country in selected.language.countries)


def test_execution_records_keep_asr_and_cloning_separate_without_qualifying_the_language():
    from carr_library.language_qualification import parse_run_evidence

    controller = LanguageMatrixController()
    row, = controller.filter("Українська")
    record = dict(language_id=row.language.id, capability='asr', locale='uk', engine='Fixture local engine',
                  runtime_identity='Pinned fixture', source_commit='a' * 40, proof_sha256='b' * 64,
                  result='failed', detail='The test voice was recognized in a different language.')
    bundle = {'schema': 'carr.language-run-evidence/1', 'catalog_sha256': controller.catalog.source.sha256,
              'observations': [record, {**record, 'result': 'passed', 'proof_sha256': 'c' * 64,
                                       'detail': 'A separate run recognized the selected words.'}]}
    controller.set_evidence(parse_run_evidence(bundle, controller.catalog))
    controller.set_inventory(synthetic_inventory())
    found, = controller.filter(capability='asr', status='executed')
    assert found.language.id == row.language.id
    assert [value.result for value in found.capability('asr').observations] == ['failed', 'passed']
    assert found.capability('voice_cloning').status == 'untested'
    assert 'Evidence SHA-256 ' + 'c' * 64 in controller.details(found)
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert controller.matrix.summary()['execution_observations'] == 2
    with pytest.raises(ValueError, match='canonical language catalog'):
        parse_run_evidence({**bundle, 'catalog_sha256': '0' * 64}, controller.catalog)


def test_filter_preserves_canonical_order_and_preferred_selection_when_hidden():
    controller = LanguageMatrixController()
    ukrainian, = controller.filter("Українська")
    controller.select(ukrainian.language.id)
    all_rows = controller.filter()
    assert all_rows[controller.selection_index(all_rows)].language.id == ukrainian.language.id
    african = controller.filter(region="africa")
    assert [row.language.order for row in african] == sorted(row.language.order for row in african)
    assert controller.selection_index(african) == 0
    assert controller.selected_id == ukrainian.language.id
    assert controller.selection_index(()) == -1
    restored = controller.filter()
    assert restored[controller.selection_index(restored)].language.id == ukrainian.language.id


def synthetic_inventory():
    # Declared metadata for boundary tests, not synthetic pronunciation evidence.
    return InstalledVoiceInventory((
        Voice("fixture-uk", "Українська", "metadata-fixture", "uk-UA", license="Synthetic metadata fixture"),
        Voice("fixture-en", "Англійська", "metadata-fixture", "en", license="Synthetic metadata fixture"),
    ), ("A configured adapter was unavailable.",), "2026-11-26T00:00:00+00:00")


def test_inventory_counts_stay_separate_and_never_infer_language_bindings():
    controller = LanguageMatrixController()
    before = [row.language.id for row in controller.filter()]
    inventory = synthetic_inventory()
    controller.set_inventory(inventory)
    assert [row.language.id for row in controller.filter()] == before
    values = controller.matrix.summary()
    assert values["selected_entries"] == 135 and values["qualified_entries"] == 0
    assert values["entries_with_declared_voice_matches"] == values["distinct_matched_voices"] == 0
    assert values["unmatched_voices"] == 2
    assert len(controller.filter(capability="tts", status="unsupported")) == 135
    text = controller.inventory_text()
    assert "Enumerated voices: 2" in text and "uk-UA" in text
    assert "No automatic language bindings" in text and inventory.notices[0] in text
    assert "Voices enumerated on this installation: 2" in controller.summary()
    with pytest.raises(FrozenInstanceError):
        inventory.enumerated_at = "changed"


def test_explicit_refresh_schedules_configured_registry_on_existing_frame_worker(tmp_path, monkeypatch):
    calls = []
    voices = synthetic_inventory().voices

    def loader(library):
        calls.append(library)
        return SimpleNamespace(voices=lambda **kwargs: voices, notices=["Configured adapter notice"])

    monkeypatch.setattr(matrix_module, "_voice_registry", loader)
    jobs = []
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path / "chosen-library"), cancel_event=Event(),
        working=False, busy=False, _closing=False,
        run_job=lambda title, operation, done, failed: jobs.append((title, operation, done, failed)))
    controller = LanguageMatrixController()
    completed, errors = [], []
    assert not calls and not jobs
    request_voice_inventory(frame, controller, completed=completed.append, failed=errors.append)
    assert not calls and len(jobs) == 1  # It has only been scheduled, not executed on the GUI thread.
    _, operation, done, failed = jobs[0]
    inventory = operation()
    assert calls == [frame.library]
    assert controller.inventory is None
    done(inventory)
    assert completed == [inventory] and not errors
    assert controller.inventory == inventory and controller.matrix.summary()["qualified_entries"] == 0


def test_cancelled_enumeration_retains_previous_inventory(tmp_path, monkeypatch):
    cancel = Event()
    calls = []

    def loader(library):
        calls.append(library)
        cancel.set()
        return SimpleNamespace(voices=lambda **kwargs: synthetic_inventory().voices, notices=[])

    monkeypatch.setattr(matrix_module, "_voice_registry", loader)
    controller = LanguageMatrixController()
    previous = synthetic_inventory()
    controller.set_inventory(previous)
    library = SimpleNamespace(root=tmp_path / "stateful-library")
    with pytest.raises(InterruptedError):
        collect_installed_voices(library, cancelled=cancel.is_set)
    assert len(calls) == 1 and controller.inventory is previous
    with pytest.raises(InterruptedError):
        collect_installed_voices(library, cancelled=cancel.is_set)
    assert len(calls) == 1


def test_changed_library_or_busy_frame_cannot_apply_an_old_inventory(tmp_path):
    jobs = []
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path / "first"), cancel_event=Event(),
        working=True, busy=False, _closing=False,
        run_job=lambda title, operation, done, failed: jobs.append((operation, done)))
    controller = LanguageMatrixController()
    with pytest.raises(ValueError, match="current operation"):
        request_voice_inventory(frame, controller, completed=lambda result: None, failed=lambda error: None)
    assert not jobs
    frame.working = False
    request_voice_inventory(frame, controller, completed=lambda result: None, failed=lambda error: None)
    frame.library = SimpleNamespace(root=tmp_path / "second")
    with pytest.raises(ValueError, match="changed"):
        jobs[0][1](synthetic_inventory())
    assert controller.inventory is None


def test_existing_registry_notice_records_are_readable_without_language_inference(monkeypatch, tmp_path):
    voice = EngineVoice("fixture:one", "Declared voice", ("uk-UA", "en-US"), "fixture")
    calls = []
    def voices(**kwargs):
        calls.append(kwargs)
        return (voice,)
    monkeypatch.setattr(matrix_module, "_voice_registry",
        lambda library: SimpleNamespace(voices=voices,
            notices=[{"engine": "fixture", "available": False, "reason": "Optional pack is absent"}]))
    inventory = collect_installed_voices(SimpleNamespace(root=tmp_path))
    assert calls[0]["refresh"] is True and callable(calls[0]["cancelled"])
    assert inventory.notices == ("fixture: Optional pack is absent",)
    controller = LanguageMatrixController()
    controller.set_inventory(inventory)
    assert "uk-UA, en-US" in controller.inventory_text()
    assert controller.matrix.summary()["qualified_entries"] == 0


# RES-13: interface language must never become a voice or evidence qualification.
def _matrix_translator(language):
    from carr_library.ui.language_matrix_labels import MATRIX_UK
    from carr_library.ui.studio_dialog_language import dialog_translator
    return dialog_translator(SimpleNamespace(ui_language=language), MATRIX_UK)


@pytest.mark.parametrize('language,summary,detail,inventory', [
    ('en', 'Canonical selected entries: 135', 'Capability evidence: 25 categories',
     'Installed voices have not been enumerated'),
    ('uk', 'Канонічні вибрані записи: 135', 'Докази можливостей: категорій — 25',
     'Установлені голоси ще не перелічено'),
])
def test_res13_language_matrix_localized_presentation_keeps_catalog_source(language, summary, detail, inventory, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Rendering must not enumerate voices.')
    monkeypatch.setattr(matrix_module, '_voice_registry', forbidden)
    controller = LanguageMatrixController()
    tr = _matrix_translator(language)
    row, = controller.filter('Українська')
    assert summary in controller.summary(tr)
    assert detail in controller.details(row, tr)
    assert ('Indexing: Untested' if language == 'en' else 'Індексація: Не перевірено') in controller.details(row, tr)
    assert inventory in controller.inventory_text(tr)
    assert row.language.label_uk in controller.details(row, tr)
    assert controller.catalog.source.url in controller.details(row, tr)
    assert all(association.source_text in controller.details(row, tr)
               for association in row.language.associations)
    assert controller.inventory is None
    assert controller.matrix.summary()['qualified_entries'] == 0


def test_res13_language_matrix_uk_inventory_retains_raw_adapter_identity_and_unmatched_voices():
    controller = LanguageMatrixController()
    inventory = synthetic_inventory()
    controller.set_inventory(inventory)
    tr = _matrix_translator('uk')
    text = controller.inventory_text(tr)
    assert 'Перелічено голосів: 2' in text
    assert 'Автоматичних мовних прив’язок не створено.' in text
    assert 'Кваліфіковані мовні записи: 0' in controller.summary(tr)
    for voice in inventory.voices:
        assert voice.name in text and voice.engine in text and voice.license in text
        assert all(tag in text for tag in voice.languages)
    assert inventory.notices[0] in text
    assert controller.matrix.summary()['unmatched_voices'] == 2


def test_res13_language_matrix_uk_execution_details_preserve_proof_and_raw_diagnostics():
    from carr_library.language_qualification import parse_run_evidence
    controller = LanguageMatrixController()
    row, = controller.filter('Українська')
    record = dict(language_id=row.language.id, capability='asr', locale='uk-UA', engine='fixture',
                  runtime_identity='Pinned {runtime}', source_commit='a' * 40, proof_sha256='b' * 64,
                  result='failed', detail='Synthetic diagnostic {do not format}.')
    report = parse_run_evidence(dict(schema='carr.language-run-evidence/1',
        catalog_sha256=controller.catalog.source.sha256, observations=[record]), controller.catalog)
    controller.set_evidence(report)
    tr = _matrix_translator('uk')
    row, = controller.filter(capability='asr', status='executed')
    text = controller.details(row, tr)
    assert 'Транскрипція мовлення: Виконання задокументовано' in text
    for value in (record['runtime_identity'], record['source_commit'], record['proof_sha256'],
                  record['detail'], record['locale'], record['engine']):
        assert value in text
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert 'Імпортовані спостереження виконання: 1' in controller.summary(tr)


def test_res13_language_matrix_dictionary_and_mnemonics_are_complete():
    from string import Formatter
    from carr_library.ui.language_matrix_labels import MATRIX_UK
    from carr_library.ui.studio_dialog_language import accessible_caption
    from carr_library.ui.progress_labels import caption
    for source, translation in MATRIX_UK.items():
        fields = lambda value: sorted(field for _, field, _, _ in Formatter().parse(value)
                                      if field is not None)
        assert translation and source != translation
        assert fields(source) == fields(translation)
    assert set(matrix_module.CAPABILITY_LABELS.values()) <= set(MATRIX_UK)
    assert set(matrix_module.STATUS_LABELS.values()) <= set(MATRIX_UK)
    labels = ('&Search selected languages or countries', '&Region filter', '&Capability filter',
              'Evidence s&tatus filter', 'Re&fresh installed voices', 'Open local &execution evidence...',
              'Cancel local &operation', 'C&lose')
    for language in ('en', 'uk'):
        tr = _matrix_translator(language)
        keys = [tr(label).split('&')[1][0].casefold() for label in labels]
        assert len(keys) == len(set(keys)) == 8
        assert all('&' not in accessible_caption(tr(label)) for label in labels)
    assert caption('uk', 'Enumerating configured local voices') == 'Перелік налаштованих локальних голосів'
    assert caption('uk', 'Reading local language execution evidence') == 'Читання локальних доказів виконання для мов'


@pytest.mark.parametrize('stage', ['voices', 'notices', 'none'])
def test_res15_late_inventory_cancellation(monkeypatch, stage):
    cancel = Event()
    calls = []
    voice = synthetic_inventory().voices[0]

    class Registry:
        def voices(self, **kwargs):
            calls.append('voices')
            assert kwargs['refresh'] is True and callable(kwargs['cancelled'])
            if stage == 'voices':
                cancel.set()
            return (voice,)

        @property
        def notices(self):
            calls.append('notices')
            if stage == 'notices':
                cancel.set()
            return ({'engine': 'fixture', 'reason': 'Optional pack absent'},)

    monkeypatch.setattr(matrix_module, '_voice_registry', lambda library: Registry())
    if stage == 'none':
        result = collect_installed_voices(object(), cancelled=cancel.is_set)
        assert result.voices == (voice,)
        assert result.notices == ('fixture: Optional pack absent',)
    else:
        with pytest.raises(InterruptedError, match='cancelled'):
            collect_installed_voices(object(), cancelled=cancel.is_set)
    assert calls == (['voices'] if stage == 'voices' else ['voices', 'notices'])


# Complete ordinary UI explanations, while imported proof bytes stay raw.
def test_language_matrix_uk_explanations_do_not_leak_english_policy_copy():
    controller = LanguageMatrixController()
    tr = _matrix_translator('uk')
    row, = controller.filter('Українська')
    before = controller.matrix.to_dict()
    text = controller.details(row, tr)
    assert 'Доказів кваліфікації саме цієї мови ще не записано.' in text
    assert 'Для явно заданої точної мовної прив’язки не надано підтвердженого локального голосу.' in text
    assert 'No language-specific qualification evidence' not in text
    assert 'No confirmed local voice was supplied' not in text
    assert 'Ідентичність вибору: Мова' in text
    # Cover each canonical note: their language/variety cautions are UI copy.
    for selected in controller.filter():
        translated = controller.details(selected, tr)
        assert all(note not in translated for note in selected.language.identity_notes)
        assert all(association.source_text in translated
                   for association in selected.language.associations)
    assert controller.matrix.to_dict() == before
    assert controller.matrix.summary()['qualified_entries'] == 0


@pytest.mark.parametrize('result,caption', [
    ('passed', 'У звіті перевірку пройдено'),
    ('failed', 'У звіті перевірку не пройдено'),
])
def test_language_matrix_uk_report_result_and_declaration_keep_raw_evidence(result, caption):
    from carr_library.language_qualification import parse_run_evidence
    controller = LanguageMatrixController()
    row, = controller.filter('Англійська')
    raw_detail = 'Synthetic untouched diagnostic {braces}: failed and passed.'
    record = dict(language_id=row.language.id, capability='tts', locale='en-US', engine='Exact engine',
                  runtime_identity='Pinned {runtime}', source_commit='a' * 40, proof_sha256='b' * 64,
                  result=result, detail=raw_detail)
    evidence = parse_run_evidence(dict(schema='carr.language-run-evidence/1',
        catalog_sha256=controller.catalog.source.sha256, observations=[record]), controller.catalog)
    controller.set_evidence(evidence)
    row, = controller.filter(capability='tts', status='executed')
    before = controller.matrix.to_dict()
    uk = controller.details(row, _matrix_translator('uk'))
    en = controller.details(row, _matrix_translator('en'))
    assert f'en-US · Exact engine · {caption}. {raw_detail}' in uk
    assert 'Для зазначеної перевірки та конфігурації доступні записи локального виконання.' in uk
    assert 'Декларація: Немає підтвердженої локальної підтримки' in uk
    assert 'Для явно заданої точної мовної прив’язки не надано підтвердженого локального голосу.' in uk
    assert 'Національні варіанти вимови відокремлено' in uk
    assert 'Ідентичність вибору: Мова з національними варіантами' in uk
    assert 'Local execution records are available for the identified test and configuration.' in en
    assert ('Reported pass' if result == 'passed' else 'Reported failure') in en
    for value in (record['locale'], record['engine'], record['runtime_identity'],
                  record['source_commit'], record['proof_sha256'], raw_detail):
        assert value in uk and value in en
    assert controller.evidence == evidence and controller.matrix.to_dict() == before
    assert row.capability('tts').status == 'executed'
    assert controller.matrix.summary()['qualified_entries'] == 0

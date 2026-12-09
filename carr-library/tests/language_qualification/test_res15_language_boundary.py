"""Synthetic cross-module metadata contracts; never acoustic acceptance."""
from dataclasses import asdict

import pytest

from carr_library.audio.engines import Voice
from carr_library.language_qualification import (
    CatalogError, DeclaredLanguageBinding, build_capability_matrix, load_catalog,
    parse_run_evidence,
)
from carr_library.ui.language_matrix import InstalledVoiceInventory, LanguageMatrixController


def _voice(count):
    tags = tuple(f'en-x-t{i:04d}' for i in range(count - 1)) + ('en',)
    return Voice('fixture:wide', 'Synthetic declared metadata', tags, 'fixture')


@pytest.mark.parametrize('count', [256, 257, 512, 646, 1024])
def test_registry_inventory_boundary_preserves_exact_binding(count):
    catalog = load_catalog()
    english = catalog.search('Англійська')[0]
    voice = _voice(count)
    matrix = build_capability_matrix(catalog=catalog, voices=(voice,), bindings=(
        DeclaredLanguageBinding(english.id, 'en', 'Synthetic explicit association'),
    ))
    row, = matrix.search(capability='tts', status='candidate')
    assert row.language.id == english.id
    assert len(row.voices) == 1 and row.voices[0].matched_tag == 'en'
    assert matrix.summary()['selected_entries'] == 135
    assert matrix.summary()['qualified_entries'] == 0


def test_reject_inventory_over_existing_profile_bound():
    with pytest.raises(CatalogError, match='metadata'):
        build_capability_matrix(voices=(_voice(1025),))


def _reports(catalog, language_id, capability):
    record = dict(language_id=language_id, capability=capability, locale='en',
                  engine='fixture', runtime_identity='Synthetic metadata only',
                  source_commit='a' * 40, proof_sha256='b' * 64, result='failed',
                  detail='Synthetic observation, not actual synthesis.')
    return parse_run_evidence(dict(schema='carr.language-run-evidence/1',
        catalog_sha256=catalog.source.sha256, observations=[record,
            {**record, 'proof_sha256': 'c' * 64, 'result': 'passed'}]), catalog)


def test_recorded_execution_retains_exact_declared_voice_and_status():
    catalog = load_catalog()
    english = catalog.search('Англійська')[0]
    binding = DeclaredLanguageBinding(english.id, 'en', 'Explicit fixture association')
    reports = _reports(catalog, english.id, 'tts')
    before = build_capability_matrix(catalog=catalog, voices=(_voice(646),),
                                     bindings=(binding,)).search('Англійська')[0].capability('tts')
    matrix = build_capability_matrix(catalog=catalog, voices=(_voice(646),),
                                     bindings=(binding,), evidence=reports)
    row, = matrix.search(capability='tts', status='executed')
    after = row.capability('tts')
    assert after.status == 'executed'
    assert after.declaration_status == before.status == 'candidate'
    assert after.declaration_detail == before.detail
    assert after.voice_ids == before.voice_ids
    assert tuple(r.result for r in after.observations) == ('failed', 'passed')
    assert asdict(after)['declaration_status'] == 'candidate'
    assert matrix.summary()['qualified_entries'] == 0
    assert row.capability('voice_cloning').status == 'untested'


def test_controller_shows_declaration_and_execution_without_auto_binding():
    controller = LanguageMatrixController()
    english = controller.catalog.search('Англійська')[0]
    controller.set_inventory(InstalledVoiceInventory((_voice(646),), (), 'synthetic'))
    reports = _reports(controller.catalog, english.id, 'tts')
    controller.set_evidence(reports)
    row, = controller.filter(capability='tts', status='executed')
    cap = row.capability('tts')
    assert cap.declaration_status == 'unsupported'
    assert cap.voice_ids == ()
    assert cap.observations == reports
    detail = controller.details(row)
    assert 'Speech synthesis: Execution recorded' in detail
    assert 'Declaration: No confirmed local support' in detail
    assert 'Evidence SHA-256 ' + 'b' * 64 in detail
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert all(c.declaration_status is not None and c.declaration_detail is not None
               for entry in controller.matrix.entries for c in entry.capabilities)

@pytest.mark.parametrize('capability', ['indexing', 'lexical_retrieval', 'semantic_retrieval'])
def test_indexing_and_retrieval_observations_do_not_qualify_each_other(capability):
    controller = LanguageMatrixController()
    english = controller.catalog.search('Англійська')[0]
    assert len(controller.filter(capability='indexing', status='untested')) == 135
    assert controller.filter(capability='indexing', status='verified') == ()
    reports = _reports(controller.catalog, english.id, capability)
    controller.set_evidence(reports)
    row, = controller.filter(capability=capability, status='executed')
    assert row.language.id == english.id
    assert row.capability(capability).observations == reports
    assert row.capability(capability).declaration_status == 'untested'
    for other in {'indexing', 'lexical_retrieval', 'semantic_retrieval'} - {capability}:
        assert row.capability(other).status == 'untested'
        assert row.capability(other).observations == ()
        assert controller.filter(capability=other, status='executed') == ()
    controller.set_inventory(InstalledVoiceInventory((_voice(646),), (), 'synthetic'))
    row, = controller.filter(capability=capability, status='executed')
    assert row.capability(capability).observations == reports
    assert controller.matrix.summary()['qualified_entries'] == 0
    assert controller.matrix.summary()['execution_observations'] == 2

"""Strict observation contracts; these do not claim Windows keyboard execution."""
import importlib.util
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.backup_merge import preview_merge, merge_backups


spec = importlib.util.spec_from_file_location('res12_merge_journey',
    Path(__file__).with_name('native_res12_merge_journey.py'))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def button(**values):
    return dict(hwnd=23, class_name='Button', visible=True, enabled=True,
                text='Open later', control_id=0, owned=True, **values)


def test_default_focus_speech_requires_actual_synthesis_from_exact_observed_button():
    rows = [dict(kind='synth_speech', text='Open later button', focus={'window_handle': 23})]
    assert probe.spoken_from_control(rows, 'Open later', 23)
    assert not probe.spoken_from_control(rows, 'Merge complete', 23)


@pytest.mark.parametrize('row', [
    dict(kind='generated_speech', text='Open later button', focus={'window_handle': 23}),
    dict(kind='synth_speech', text='Open later button', focus={'window_handle': 24}),
    dict(kind='synth_speech', text='Open merged library button', focus={'window_handle': 23}),
    dict(kind='synth_speech', text='Open later button'),
    dict(kind='synth_speech', text=None, focus={'window_handle': 23}),
])
def test_default_focus_speech_refuses_generated_wrong_control_or_missing_evidence(row):
    assert not probe.spoken_from_control([row], 'Open later', 23)


@pytest.mark.parametrize('identifier', [0, 7, 5104])
def test_owned_completion_button_accepts_exact_negative_caption_and_admissible_id(identifier):
    row = button(); row['control_id'] = identifier
    assert probe.semantic_button([row], 'Open later', affirmative=False) == 23


@pytest.mark.parametrize('change', [dict(text='Open merged library'), dict(class_name='Static'),
    dict(visible=False), dict(enabled=False), dict(control_id=6), dict(owned=False)])
def test_completion_observer_refuses_wrong_or_inactive_native_control(change):
    row = button(); row.update(change)
    with pytest.raises(AssertionError, match='ambiguous or contradictory'):
        probe.semantic_button([row], 'Open later', affirmative=False)


def test_completion_observer_refuses_duplicate_exact_caption():
    with pytest.raises(AssertionError, match='ambiguous'):
        probe.semantic_button([button(), button()], 'Open later', affirmative=False)


def test_default_no_observer_waits_for_control_creation_and_real_focus_without_moving_it():
    assert probe.focused_negative_button([], 'Open later', 0) is None
    assert probe.focused_negative_button([button()], 'Open later', 0) is None
    assert probe.focused_negative_button([button()], 'Open later', 24) is None
    assert probe.focused_negative_button([button()], 'Open later', 23) == 23


@pytest.mark.parametrize('change', [dict(visible=False), dict(enabled=False), dict(owned=False)])
def test_default_no_observer_never_accepts_inactive_or_foreign_matching_focus(change):
    row = button(); row.update(change)
    assert probe.focused_negative_button([row], 'Open later', 23) is None


def test_default_no_observer_refuses_contradictory_semantic_identity_even_with_focus():
    row = button(); row['control_id'] = 6
    with pytest.raises(AssertionError, match='contradictory'):
        probe.focused_negative_button([row], 'Open later', 23)


def menu(ids):
    return SimpleNamespace(GetMenuItems=lambda: [
        SimpleNamespace(IsSeparator=lambda value=value: value is None, GetId=lambda value=value: value)
        for value in ids])


def test_menu_signature_retains_complete_native_identity_without_separators():
    assert probe.menu_signature(menu([17, None, 21, 33])) == (17, 21, 33)


@pytest.mark.parametrize('identifiers', [[], [None], [17, 17]])
def test_empty_or_duplicate_native_menu_identity_is_refused(identifiers):
    with pytest.raises(AssertionError, match='empty or ambiguous'):
        probe.menu_signature(menu(identifiers))


def published(tmp_path, *, component_choice='first'):
    data = probe.fixture(tmp_path / 'fixture')
    destination = tmp_path / 'merged'
    args = (data['folders'][0], data['checksums'][0], data['folders'][1], data['checksums'][1], destination)
    review = preview_merge(*args)
    assert len(review['conflicts']) == 2 and not review['blockers']
    assert {row['kind'] for row in review['conflicts']} == {'catalog', 'component'}
    merge_backups(*args, review_sha256=review['review_sha256'],
                  decisions={row['id']: 'second' if row['kind'] == 'catalog' else component_choice
                             for row in review['conflicts']})
    return data, destination


def test_native_result_oracle_reads_actual_catalog_search_citation_and_losing_history(tmp_path):
    data, destination = published(tmp_path)
    result = probe.verify_result(data, destination)
    assert result['exact_source_and_citation'] and result['losing_note_retained']
    assert result['input_backups_unchanged'] and result['nonconflicting_topics'] == 3
    assert result['passive_preferences_retained'] and result['preferences_require_explicit_recovery']
    assert result['preferences_origin'] == str(data['source_root'])
    assert result['restored_preferences_inactive'] and result['active_preferences_mode'] == 'LOCAL_ONLY'
    assert result['opposite_component_choice'] and result['losing_component_retained']
    assert set(result['decisions'].values()) == {'first', 'second'}


def test_native_result_oracle_refuses_valid_but_unselected_saved_component(tmp_path):
    data, destination = published(tmp_path, component_choice='second')
    with pytest.raises(AssertionError, match='explicitly selected first saved component'):
        probe.verify_result(data, destination)


def test_native_result_oracle_refuses_changed_input_even_when_published_graph_is_valid(tmp_path):
    data, destination = published(tmp_path)
    (data['folders'][0] / 'unexpected.txt').write_text('changed')
    with pytest.raises(AssertionError, match='reviewed backup changed'):
        probe.verify_result(data, destination)


def test_native_result_oracle_refuses_corrupted_losing_version(tmp_path):
    data, destination = published(tmp_path)
    archive, = (destination / 'state/merge-history').iterdir()
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    losing, = [row for row in manifest['entries'] if row['kind'] == 'catalog']
    path = archive / 'files' / losing['sha256']
    path.write_bytes(path.read_bytes() + b'changed')
    with pytest.raises(ValueError):
        probe.verify_result(data, destination)


def test_native_result_oracle_refuses_corrupted_losing_saved_component(tmp_path):
    data, destination = published(tmp_path)
    archive, = (destination / 'state/merge-history').iterdir()
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    losing, = [row for row in manifest['entries'] if row['kind'] == 'component']
    path = archive / 'files' / losing['sha256']
    path.write_bytes(data['reading_bytes'][0])
    with pytest.raises(ValueError):
        probe.verify_result(data, destination)


def test_native_result_oracle_refuses_runtime_authority_in_new_library(tmp_path):
    data, destination = published(tmp_path)
    (destination / 'api-connections.json').write_text('{"profiles": []}')
    with pytest.raises(AssertionError, match='provider credentials'):
        probe.verify_result(data, destination)


@pytest.mark.parametrize('change', ['missing', 'rewritten'])
def test_native_result_oracle_refuses_lost_or_rewritten_provider_choices(tmp_path, change):
    data, destination = published(tmp_path)
    path = destination / 'api-preferences.json'
    if change == 'missing':
        path.unlink()
    else:
        value = json.loads(path.read_bytes())
        value['library_root'] = str(destination)
        path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(AssertionError, match='lost or changed the exact passive'):
        probe.verify_result(data, destination)


@pytest.mark.parametrize('change', ['active-marker', 'remote-mode'])
def test_native_result_oracle_refuses_active_or_misclassified_restored_preferences(
        tmp_path, monkeypatch, change):
    from carr_library.provider_preferences import ProviderPreferences, ProviderPreferenceStore
    data, destination = published(tmp_path)
    actual = ProviderPreferenceStore(destination).load()
    changed = (replace(actual, restored_inactive=False) if change == 'active-marker' else
               replace(actual, preferences=ProviderPreferences('HYBRID')))
    monkeypatch.setattr(ProviderPreferenceStore, 'load', lambda self, project='library': changed)
    with pytest.raises(AssertionError, match='became active without explicit recovery review'):
        probe.verify_result(data, destination)

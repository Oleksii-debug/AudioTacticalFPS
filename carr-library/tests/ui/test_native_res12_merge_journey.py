"""Strict observation contracts; these do not claim Windows keyboard execution."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.backup_merge import preview_merge, merge_backups


spec = importlib.util.spec_from_file_location('res12_merge_journey',
    Path(__file__).with_name('native_res12_merge_journey.py'))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def caption_observations():
    controls, rows = {}, []
    for index, (key, (caption, role)) in enumerate(probe.CONTROL_CAPTIONS.items(), 1):
        controls[key] = dict(hwnd=index, caption=caption, role=role)
        focus = dict(window_handle=index, process_id=17, states=['FOCUSED'],
                     name=caption, role=role)
        if key == 'inventory':
            focus.update(name='Research note: retained source', role='LISTITEM')
            rows.append(dict(kind='generated_speech', pid=19, synth='espeak',
                             text=caption + ' list', focus=focus))
        else:
            rows.append(dict(kind='focus', pid=19, **focus))
        rows.append(dict(kind='synth_speech', pid=19, synth='espeak',
                         text=caption + (' list' if key == 'inventory' else ' control'),
                         focus=dict(focus)))
    return controls, rows


def test_native_captions_require_all_five_observed_names_and_the_list_parent_caption():
    controls, rows = caption_observations()
    result = probe.native_caption_evidence(rows, controls, product_pid=17, nvda_pid=19)
    assert set(result) == set(probe.CONTROL_CAPTIONS)
    assert result['inventory']['observation'] == 'native_parent_list_caption'
    assert all(value['event'] in rows for value in result.values())
    assert all(value['synth_event'] in rows and value['synth_event']['kind'] == 'synth_speech'
               and value['event'] != value['synth_event'] for value in result.values())
    assert probe.native_caption_evidence(rows[2:], controls, product_pid=17, nvda_pid=19) is None


@pytest.mark.parametrize('key', probe.CONTROL_CAPTIONS)
def test_each_caption_requires_actual_synthesis_not_generated_text_or_focus_only(key):
    controls, rows = caption_observations()
    speech = next(row for row in rows if row['kind'] == 'synth_speech'
                  and row['focus']['window_handle'] == controls[key]['hwnd'])
    speech['kind'] = 'generated_speech'
    assert probe.native_caption_evidence(rows, controls, product_pid=17, nvda_pid=19) is None


@pytest.mark.parametrize('change', [
    {'name': None}, {'name': 'Merge summary'}, {'role': 'EDITABLETEXT'},
    {'window_handle': 99}, {'process_id': 99}, {'pid': 99}, {'states': []}, {'states': None},
])
@pytest.mark.parametrize('target', ['native', 'synth'])
def test_choice_caption_refuses_null_wrong_foreign_or_unfocused_native_name(change, target):
    controls, rows = caption_observations()
    for row in rows:
        focus = row if row['kind'] == 'focus' else row['focus']
        if focus.get('role') == 'COMBOBOX' and (target == 'native' or row['kind'] == 'synth_speech'):
            (row if 'pid' in change else focus).update(change)
    assert probe.native_caption_evidence(rows, controls, product_pid=17, nvda_pid=19) is None


@pytest.mark.parametrize('change', [
    {'text': 'list'}, {'text': 'Research note: Conflicts and immutable blockers'},
    {'synth': 'silence'}, {'pid': 99}, {'kind': 'requested_speech'},
])
@pytest.mark.parametrize('target', ['native', 'synth'])
def test_list_caption_refuses_missing_quoted_foreign_or_requested_text(change, target):
    controls, rows = caption_observations()
    for row in rows:
        if (row.get('focus', {}).get('role') == 'LISTITEM'
                and (target == 'native' or row['kind'] == 'synth_speech')):
            row.update(change)
    assert probe.native_caption_evidence(rows, controls, product_pid=17, nvda_pid=19) is None


def test_native_caption_events_before_this_review_cannot_supply_a_later_review():
    controls, before = caption_observations()
    _, current = caption_observations()
    for row in current:
        if row['kind'] == 'focus':
            row['name'] = None
        else:
            row['text'] = 'list'
    events = before + current
    assert probe.native_caption_evidence(events[len(before):], controls,
                                         product_pid=17, nvda_pid=19) is None


def test_native_caption_synthesis_before_this_review_cannot_supply_a_later_review():
    controls, before = caption_observations()
    _, current = caption_observations()
    current = [row for row in current if row['kind'] != 'synth_speech']
    events = before + current
    assert probe.native_caption_evidence(events[len(before):], controls,
                                         product_pid=17, nvda_pid=19) is None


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

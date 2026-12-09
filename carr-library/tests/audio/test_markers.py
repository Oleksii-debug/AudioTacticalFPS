"""Current production marker wire, parser and exact passive edit boundaries."""
from dataclasses import replace
import json

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.markers import MarkerEditor, preserve_marker_bindings
from carr_library.audio.models import Marker, ProductionPlan, SAMPLE_RATES, canonical, digest
from carr_library.audio.production import parse_script, plan_narration


SOURCES = {
    1: '[pause .25]',
    2: '[duration 1]\n[pause .25]',
    3: '[master mix=.5]\n[pause .25]',
}


def marked(version=1):
    source = '[marker id=m scene=scene-000001 position=.125 label="Перевірити ďalej"]\n' + SOURCES[version]
    return parse_script(source)


def test_marker_roundtrip_preserves_selected_take_and_line_delivery():
    source = SOURCES[3] + '\n[take clip-take.wav]\n[delivery profile=question]\nNarrator: Check the take?'
    original = parse_script(source)
    editor = MarkerEditor(source)
    saved = editor.apply(dict(action='add', scene_id='scene-000001', position=.1, label='Take'))
    plan = parse_script(saved['script'])
    assert plan.render_schema_version == 3
    assert plan.scenes == original.scenes
    assert ProductionPlan.from_dict(json.loads(canonical(plan.to_dict()))) == plan


@pytest.mark.parametrize('version', [1, 2, 3])
def test_legacy_wire_is_independent_exact_data_without_marker_fields(version):
    source = SOURCES[version]
    expected = {
        'title': 'Audio project', 'original_script': source,
        'roles': [{'name': 'Narrator', 'voice': 'sapi5:default', 'language': 'en',
                   'pan': 0.0, 'rate': 0, 'pitch': 0, 'volume': 1.0, 'effects': []}],
        'scenes': [{'id': 'scene-000001', 'title': 'Audio project',
                    'events': [{'id': 'event-00000001', 'seconds': .25, 'kind': 'pause'}],
                    'music': None}],
        'output_format': 'wav', 'sample_rate': 48000, 'export_stems': True,
        'disk_budget_bytes': 32 * 1024**3, 'schema_version': version, 'input_kind': 'script'}
    if version >= 2:
        expected['scenes'][0].update(clips=[], minimum_duration=1.0 if version == 2 else 0.0)
    if version == 3:
        expected.update(master_effects=[], master_mix=.5)
    actual = parse_script(source)
    assert canonical(actual.to_dict()) == canonical(expected)
    assert digest(actual.to_dict()) == digest(expected)
    assert {'markers', 'audio_schema_version'}.isdisjoint(actual.to_dict())
    assert actual.render_schema_version == version
    assert ProductionPlan.from_dict(json.loads(canonical(expected))) == actual


@pytest.mark.parametrize('version', [1, 2, 3])
def test_version_four_retains_the_exact_old_audio_contract_and_events(version):
    original, current = parse_script(SOURCES[version]), marked(version)
    assert current.schema_version == 4 and current.render_schema_version == version
    assert current.markers == (Marker('m', 'scene-000001', .125, 'Перевірити ďalej'),)
    assert replace(current, original_script=original.original_script,
                   schema_version=version, markers=(), audio_schema_version=None) == original
    wire = json.loads(canonical(current.to_dict()))
    assert wire['markers'] == [{'id': 'm', 'scene_id': 'scene-000001',
                                'position': .125, 'label': 'Перевірити ďalej'}]
    assert wire['audio_schema_version'] == version
    assert ('master_effects' in wire) == (version == 3)
    assert ('clips' in wire['scenes'][0]) == (version >= 2)
    assert ProductionPlan.from_dict(wire) == current


@pytest.mark.parametrize('fault', [
    'missing-markers', 'missing-audio-version', 'boolean-audio-version', 'future-audio-version',
    'string-audio-version', 'hidden-clips', 'hidden-master', 'not-a-list', 'too-many',
    'missing-id', 'extra-field', 'unsafe-id', 'missing-scene', 'duplicate-id',
    'boolean-position', 'nan-position', 'off-grid', 'negative', 'beyond-year',
    'empty-label', 'long-label', 'multiline-label', 'not-text-label',
])
def test_closed_marker_wire_refuses_every_unreviewed_shape_or_hidden_audio(fault):
    value = json.loads(canonical(marked().to_dict()))
    row = value['markers'][0]
    if fault == 'missing-markers':
        del value['markers']
    elif fault == 'missing-audio-version':
        del value['audio_schema_version']
    elif fault == 'boolean-audio-version':
        value['audio_schema_version'] = True
    elif fault == 'future-audio-version':
        value['audio_schema_version'] = 4
    elif fault == 'string-audio-version':
        value['audio_schema_version'] = '1'
    elif fault == 'hidden-clips':
        value['scenes'][0]['clips'] = []
    elif fault == 'hidden-master':
        value['master_effects'], value['master_mix'] = [], 1
    elif fault == 'not-a-list':
        value['markers'] = {}
    elif fault == 'too-many':
        value['markers'] *= 1025
    elif fault == 'missing-id':
        del row['id']
    elif fault == 'extra-field':
        row['execute'] = 'must never become authority'
    elif fault == 'unsafe-id':
        row['id'] = '../foreign'
    elif fault == 'missing-scene':
        row['scene_id'] = 'scene-000099'
    elif fault == 'duplicate-id':
        value['markers'].append(dict(row))
    elif fault == 'boolean-position':
        row['position'] = True
    elif fault == 'nan-position':
        row['position'] = float('nan')
    elif fault == 'off-grid':
        row['position'] = 1 / 96000
    elif fault == 'negative':
        row['position'] = -1
    elif fault == 'beyond-year':
        row['position'] = 31536001
    elif fault == 'empty-label':
        row['label'] = ' '
    elif fault == 'long-label':
        row['label'] = 'x' * 257
    elif fault == 'multiline-label':
        row['label'] = 'one\u2028two'
    else:
        row['label'] = None
    with pytest.raises(ValueError):
        ProductionPlan.from_dict(value)


@pytest.mark.parametrize('version', [1, 2, 3, 'narration'])
def test_direct_construction_cannot_hide_markers_in_legacy_or_literal_projects(version):
    marker = Marker('m', 'scene-000001', 0, 'Zero')
    if version == 'narration':
        plan = plan_narration('Exact literal [marker] words.')
        with pytest.raises(ValueError, match='structured'):
            replace(plan, schema_version=4, audio_schema_version=1,
                    markers=(replace(marker, scene_id=plan.scenes[0].id),))
    else:
        plan = parse_script(SOURCES[version])
        with pytest.raises(ValueError, match='legacy'):
            replace(plan, markers=(marker,))
        with pytest.raises(ValueError, match='legacy'):
            ProductionPlan.from_dict({**plan.to_dict(), 'markers': [], 'audio_schema_version': version})


@pytest.mark.parametrize('directive', [
    '[marker]', '[marker id=m scene=scene-000001 position=0]',
    '[marker id=m scene=scene-000001 position=0 label=one hidden=yes]',
    '[marker id=m id=n scene=scene-000001 position=0 label=one]',
    '[marker id=m scene=scene-000002 position=0 label=one]',
    '[marker id=m scene=scene-000001 position=nan label=one]',
    '[marker id=m scene=scene-000001 position=-1 label=one]',
    '[marker id=m scene=scene-000001 position=.000001 label=one]',
    '[marker id=m scene=scene-000001 position=0 label=""]',
    '[marker id=m scene=scene-000001 position=0 label=one]\n'
    '[marker id=m scene=scene-000001 position=1 label=two]',
])
def test_marker_directive_is_closed_and_never_becomes_an_event(directive):
    with pytest.raises(ValueError):
        parse_script(directive + '\n[pause .25]')


def test_actual_editor_add_edit_remove_and_noop_preserve_exact_nonmarker_source():
    source = '[output sample_rate=8000]\r\n# Перша\r\n[pause .25]\r\n# Druhá\r\n[pause .5]'
    first = MarkerEditor(source)
    added = first.apply({'action': 'add', 'scene_id': 'scene-000002',
                         'position': 12.5, 'label': 'Нотатка "review"'})
    plan = parse_script(added['script'])
    marker = plan.markers[0]
    assert marker.id == added['marker_id']
    assert marker.scene_id == 'scene-000002' and marker.position == 12.5
    assert plan.scenes == first.plan.scenes and plan.roles == first.plan.roles
    assert added['script'].split('\r\n', 1)[1] == source
    editor = MarkerEditor(added['script'])
    noop = editor.apply({'action': 'edit', 'marker_id': marker.id,
                         'position': marker.position, 'label': marker.label})
    assert noop['script'] == added['script']
    changed = editor.apply({'action': 'edit', 'marker_id': marker.id,
                            'position': 1 / 8000, 'label': 'Перевірено ďalej'})
    after = parse_script(changed['script'])
    assert after.markers[0].id == marker.id and after.markers[0].scene_id == marker.scene_id
    assert after.markers[0].position == 1 / 8000
    removed = MarkerEditor(changed['script']).apply({'action': 'remove', 'marker_id': marker.id})
    assert removed['script'] == source and parse_script(source) == first.plan
    assert removed['marker_id'] is None


@pytest.mark.parametrize('stop', ['true', 'interrupt', 'timeout'])
def test_marker_edit_preserves_original_cancellation_and_exact_unedited_snapshot(stop):
    editor = MarkerEditor('[pause .25]')
    original = InterruptedError('Actual marker stop object') if stop == 'interrupt' else TimeoutError('Actual marker deadline')
    calls = []
    def cancelled():
        calls.append(True)
        if len(calls) == 2:
            if stop == 'true':
                return True
            raise original
        return False
    with pytest.raises(RenderCancelled if stop == 'true' else type(original)) as caught:
        editor.apply({'action': 'add', 'scene_id': 'scene-000001',
                      'position': 0, 'label': 'Stopped'}, cancelled=cancelled)
    if stop != 'true':
        assert caught.value is original
    assert len(calls) == 2 and editor.original == '[pause .25]' and editor.plan.markers == ()
    assert parse_script(editor.apply({'action': 'add', 'scene_id': 'scene-000001',
                                      'position': 0, 'label': 'Retry'})['script']).markers


@pytest.mark.parametrize('change', ['rename', 'remove', 'reorder', 'duplicate-delete', 'duplicate-swap'])
def test_retained_scene_ids_cannot_be_reused_by_an_ambiguous_script_edit(change):
    duplicate = change.startswith('duplicate-')
    source = '# One\nFirst.\n# ' + ('One' if duplicate else 'Two') + '\nSecond.'
    added = MarkerEditor(source).apply({'action': 'add', 'scene_id': 'scene-000001',
                                        'position': 0, 'label': 'Bound'})['script']
    if change == 'rename':
        updated = added.replace('# One', '# Renamed')
    elif change in ('remove', 'duplicate-delete'):
        updated = added.replace('# One\nFirst.\n', '')
    elif change == 'reorder':
        updated = added.replace('# One\nFirst.\n# Two\nSecond.', '# Two\nSecond.\n# One\nFirst.')
    else:
        updated = added.replace('First.', 'Temporary.').replace('Second.', 'First.').replace('Temporary.', 'Second.')
    with pytest.raises(ValueError, match='scene|ambiguous'):
        preserve_marker_bindings(added, updated)
    assert parse_script(added).markers[0].scene_id == 'scene-000001'


def test_unique_scene_text_edits_and_marker_only_duplicate_changes_remain_explicit():
    source = '# One\nFirst.\n# Two\nSecond.'
    added = MarkerEditor(source).apply({'action': 'add', 'scene_id': 'scene-000001',
                                        'position': 0, 'label': 'Bound'})['script']
    preserve_marker_bindings(added, added.replace('First.', 'Edited words.'))
    repeated = added.replace('# Two', '# One')
    marker = parse_script(repeated).markers[0]
    renamed = MarkerEditor(repeated).apply({'action': 'edit', 'marker_id': marker.id,
                                           'position': 0, 'label': 'New label'})['script']
    preserve_marker_bindings(repeated, renamed)
    preserve_marker_bindings(repeated, repeated)


@pytest.mark.parametrize('edit_request', [
    {'action': 'execute'}, {'action': 'remove', 'marker_id': 'foreign'},
    {'action': 'add', 'scene_id': 'scene-000099', 'position': 0, 'label': 'Foreign'},
    {'action': 'add', 'scene_id': 'scene-000001', 'position': True, 'label': 'Boolean'},
    {'action': 'add', 'scene_id': 'scene-000001', 'position': 0, 'label': 'New', 'file': 'foreign'},
    {'action': 'edit', 'marker_id': 'm', 'scene_id': 'scene-000002', 'position': 0, 'label': 'Moved'},
])
def test_editor_request_cannot_change_an_unselected_scene_or_add_authority(edit_request):
    editor = MarkerEditor(marked().original_script)
    before = canonical(editor.plan.to_dict())
    with pytest.raises(ValueError):
        editor.apply(edit_request)
    assert canonical(editor.plan.to_dict()) == before


def test_all_supported_sample_grids_and_exact_collection_limit_remain_passive():
    for rate in SAMPLE_RATES:
        plan = parse_script('[output sample_rate=' + str(rate) + ']\n[pause .25]')
        rows = tuple(Marker('m' + str(index), 'scene-000001', index / rate, 'x' * 256)
                     for index in range(1024))
        current = replace(plan, schema_version=4, audio_schema_version=1, markers=rows)
        assert ProductionPlan.from_dict(json.loads(canonical(current.to_dict()))) == current
        assert current.scenes == plan.scenes
        with pytest.raises(ValueError, match='1024'):
            replace(current, markers=rows + (Marker('overflow', 'scene-000001', 0, 'Extra'),))
        with pytest.raises(ValueError, match='sample'):
            replace(current, markers=(Marker('off', 'scene-000001', .5 / rate, 'Half a sample'),))

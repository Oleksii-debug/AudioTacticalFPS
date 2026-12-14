"""Editing passive markers must retain the music plan's version and source."""
import pytest
from carr_library.audio.markers import MarkerEditor
from carr_library.audio.production import parse_script


@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
@pytest.mark.parametrize('operation', ['add', 'edit', 'remove'])
def test_description_only_music_marker_edit_preserves_audio_and_source(engine, operation):
    body = ('[music engine=' + engine + ' model_manifest=local.json '
            'description="Спокійний вступ ďalej"]\r\n[pause .25]')
    original = parse_script(body)
    marker = '[marker id=m scene=scene-000001 position=0 label=Before]\r\n'
    source = body if operation == 'add' else marker + body
    editor = MarkerEditor(source)
    request = ({'action': 'add', 'scene_id': 'scene-000001', 'position': .125, 'label': 'Новий'}
               if operation == 'add' else
               {'action': 'edit', 'marker_id': 'm', 'position': .125, 'label': 'Новий'}
               if operation == 'edit' else {'action': 'remove', 'marker_id': 'm'})
    result = editor.apply(request)
    after = parse_script(result['script'])
    assert after.schema_version == 4
    assert after.render_schema_version == original.render_schema_version
    assert after.scenes == original.scenes and after.roles == original.roles
    assert after.scenes[0].music.description == 'Спокійний вступ ďalej'
    assert after.scenes[0].music.direction is None
    if operation == 'remove':
        assert after.markers == () and result['marker_id'] is None
        assert result['script'] == body
    else:
        assert len(after.markers) == 1 and after.markers[0].label == 'Новий'
        assert after.markers[0].position == .125 and after.markers[0].id == result['marker_id']
        assert result['script'].split('\r\n', 1)[1] == body
        assert MarkerEditor(result['script']).apply({'action': 'remove', 'marker_id': result['marker_id']})['script'] == body
    assert editor.original == source


@pytest.mark.parametrize('body,version', [('[pause .25]', 1), ('[music genre=ambient]\n[pause .25]', 4)])
def test_marker_remove_keeps_legacy_and_direction_only_music_contract(body, version):
    original = parse_script(body)
    assert original.schema_version == version
    added = MarkerEditor(body).apply({'action': 'add', 'scene_id': 'scene-000001', 'position': 0, 'label': 'Control'})
    removed = MarkerEditor(added['script']).apply({'action': 'remove', 'marker_id': added['marker_id']})
    assert removed['script'] == body
    assert parse_script(removed['script']) == original


def test_description_marker_invalid_grid_does_not_change_original_and_retry_succeeds():
    source = '[music engine=ace-step model_manifest=local.json description=Intro]\n[pause .25]'
    editor = MarkerEditor(source)
    with pytest.raises(ValueError, match='sample grid'):
        editor.apply({'action': 'add', 'scene_id': 'scene-000001', 'position': .000001, 'label': 'Invalid'})
    assert editor.original == source and editor.plan.markers == ()
    result = editor.apply({'action': 'add', 'scene_id': 'scene-000001', 'position': 0, 'label': 'Retry'})
    assert parse_script(result['script']).scenes == editor.plan.scenes

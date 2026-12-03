"""Marker detection must agree with the structured parser, not just LF syntax."""
import pytest
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.markers import MarkerEditor, has_markers, preserve_marker_bindings
from carr_library.audio.production import parse_script

SEPARATORS = ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029']
SPELLINGS = ['marker', ' marker', '"marker"', "'marker'", 'm"ar"ker', r'mar\ker']


def marked(separator, spelling='marker', first='Перша', second='Druhá'):
    return separator.join([f'# {first}', 'Narrator: First?', f'[{spelling} id=m scene=scene-000001 position=0 label="Перевірити"]',
                           f'# {second}', 'Narrator: Second.'])


@pytest.mark.parametrize('separator', SEPARATORS)
@pytest.mark.parametrize('spelling', SPELLINGS)
def test_detection_and_scene_binding_agree_with_parser(separator, spelling):
    source = marked(separator, spelling)
    plan = parse_script(source)
    assert len(plan.markers) == 1 and plan.markers[0].id == 'm'
    assert has_markers(source)
    swapped = marked(separator, spelling, first='Druhá', second='Перша')
    with pytest.raises(ValueError, match='marked scene structure'):
        preserve_marker_bindings(source, swapped)
    # Normal line-text changes and deliberate marker deletion remain legal.
    preserve_marker_bindings(source, source.replace('First?', 'First!'))
    preserve_marker_bindings(source, separator.join(line for line in source.splitlines() if not line.startswith('[')))


@pytest.mark.parametrize('separator', SEPARATORS)
def test_insert_and_remove_marker_preserve_original_source(separator):
    source = separator.join(['# Перша', 'Narrator: First?', '# Druhá', 'Narrator: Second.'])
    editor = MarkerEditor(source)
    added = editor.apply(dict(action='add', scene_id='scene-000002', position=0, label='Перевірка'))
    assert added['script'].split(separator, 1)[1] == source
    assert parse_script(added['script']).scenes == editor.plan.scenes
    changed = MarkerEditor(added['script']).apply(dict(action='edit', marker_id=added['marker_id'], position=.25, label='Зміна'))
    assert changed['script'].split(separator, 1)[1] == source
    removed = MarkerEditor(changed['script']).apply(dict(action='remove', marker_id=added['marker_id']))
    assert removed['script'] == source


@pytest.mark.parametrize('source', [None, '', 'Narrator: [marker id=m]', '[markerish id=m]', '[music mood=calm]', '["other]', 'prefix [marker]'])
def test_nonmarkers_are_not_detected(source):
    assert not has_markers(source)


@pytest.mark.parametrize('source', ['[marker id=m', '["marker" label="unterminated', '[ marker label="unterminated'])
def test_malformed_marker_still_requires_full_parser(source):
    assert has_markers(source)


def test_noop_edit_observes_late_cancel():
    editor = MarkerEditor(marked('\n'))
    calls = iter((False, True))
    with pytest.raises(RenderCancelled):
        editor.apply(dict(action='edit', marker_id='m', position=0, label='Перевірити'), cancelled=lambda: next(calls))
    assert editor.original == marked('\n')

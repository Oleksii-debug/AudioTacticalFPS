"""Ordinary Studio music editing with controlled dialogs; no native UI claim."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from carr_library.audio.production import parse_script, replace_music_description
from carr_library.ui import scene_music
from carr_library.ui.audio_studio import StudioController
from carr_library.ui.studio_labels import studio_text


REF = 'profiles/' + 'a' * 32 + '.json'
DESCRIPTION = 'Тихе піаніно відповідає флейті; "світанок" 🎵'


def script(separator='\r\n'):
    return separator.join((
        '# Arrival', f'[music engine=ace-step model_manifest={REF} mood=calm gain=0.1]',
        'Narrator: Незмінна репліка. 🎵', '# Departure',
        f'[music engine=musicgen model_manifest=profiles/other.json description="Keep this music."]',
        'Narrator: Other unchanged words.',
    ))


def studio_for(tmp_path, source, language='en'):
    root = tmp_path / 'private'
    root.mkdir(exist_ok=True)
    controller = StudioController(private_root=root)
    controller.new(source, input_kind='script')
    errors, notices, refresh = [], [], []
    return SimpleNamespace(controller=controller, parent=SimpleNamespace(ui_language=language),
        dialog=object(), script=object(), busy=False, closed=False, close_pending=False,
        _capture=lambda: None, _refresh_text=lambda: refresh.append(True),
        _message=lambda value, **kwargs: notices.append(value), _error=errors.append,
        errors=errors, notices=notices, refresh=refresh)


@pytest.mark.parametrize('separator', ['\n', '\r', '\r\n', '\x85', '\u2028', '\u2029'])
def test_scene_edit_preserves_other_directives_and_every_spoken_character(separator):
    source = script(separator)
    before = parse_script(source)
    revised = replace_music_description(source, 'scene-000001', DESCRIPTION)
    after = parse_script(revised)
    assert after.roles == before.roles and after.scenes[1] == before.scenes[1]
    assert replace(after.scenes[0].music, description='') == before.scenes[0].music
    assert after.scenes[0].events == before.scenes[0].events
    old_lines, new_lines = source.splitlines(keepends=True), revised.splitlines(keepends=True)
    assert len(new_lines) == len(old_lines)
    assert new_lines[:1] == old_lines[:1] and new_lines[2:] == old_lines[2:]
    assert new_lines[1].endswith(separator)
    assert replace_music_description(revised, 'scene-000001', DESCRIPTION) == revised
    cleared = parse_script(replace_music_description(revised, 'scene-000001', ''))
    assert cleared.scenes == before.scenes


def test_last_music_directive_is_edited_without_changing_inactive_earlier_cue():
    first = f'[music engine=ace-step model_manifest={REF} description="Earlier ignored choice."]\n'
    source = first + f'[music engine=musicgen model_manifest=profiles/b.json]\n[pause .2]'
    revised = replace_music_description(source, 'scene-000001', DESCRIPTION)
    assert revised.startswith(first)
    assert parse_script(revised).scenes[0].music.description == DESCRIPTION
    assert parse_script(revised).scenes[0].music.engine == 'musicgen'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', [
    'confirm', 'clear', 'cancel', 'script-change', 'project-change', 'controller-change',
    'defaults-change', 'draft-change', 'edit-generation', 'closed', 'closing', 'busy',
])
def test_named_description_edit_is_scoped_cancellable_and_saved(tmp_path, monkeypatch, language, action):
    source = script()
    if action == 'clear':
        source = replace_music_description(source, 'scene-000001', 'Remove this choice.')
    studio = studio_for(tmp_path, source, language)
    controller = studio.controller
    before = controller.plan()
    offset = source.index('Незмінна') + 1
    monkeypatch.setattr(scene_music, 'selected_source_offsets', lambda control, original: (offset, offset))
    tr = lambda value, **values: studio_text(language, value, **values)
    prompts = []

    class Dialogs:
        def fields(self, parent, title, fields, explanation=''):
            prompts.append((parent, title, fields, explanation))
            if action == 'script-change':
                controller.edit_script(source + '\r\nNarrator: Another edit.')
            elif action == 'project-change':
                controller.project_id = 'b' * 32
            elif action == 'controller-change':
                studio.controller = StudioController(private_root=controller.private_root)
                studio.controller.new('Replacement project.', input_kind='script')
            elif action == 'defaults-change':
                controller.language = 'uk'
            elif action == 'draft-change':
                controller.draft = type(controller.draft).from_dict(controller.draft.to_dict())
            elif action == 'edit-generation':
                studio._save_edit_generation = 1
            elif action in ('closed', 'busy'):
                setattr(studio, action, True)
            elif action == 'closing':
                studio.close_pending = True
            return None if action == 'cancel' else {'description': '' if action == 'clear' else DESCRIPTION}

    monkeypatch.setattr(scene_music, 'NativeDialogs', Dialogs)
    scene_music.show_scene_music_description(studio)
    assert len(prompts) == 1
    parent, title, fields, explanation = prompts[0]
    assert parent is studio.dialog and title == tr('Music description for this scene')
    assert fields == (('description', tr('Instrumental description (one line, at most 8,000 characters; empty clears)'),
                       before.scenes[0].music.description, False),)
    assert 'Arrival' in explanation and 'ace-step' in explanation
    assert controller.draft.source_text == source
    if action in ('confirm', 'clear'):
        after = controller.plan()
        assert not studio.errors and len(studio.notices) == len(studio.refresh) == 1
        assert after.scenes[0].music.description == ('' if action == 'clear' else DESCRIPTION)
        assert replace(after.scenes[0].music, description=before.scenes[0].music.description) == before.scenes[0].music
        assert after.scenes[0].events == before.scenes[0].events and after.scenes[1] == before.scenes[1]
        saved = controller.save(tmp_path / 'scene.json')
        reopened = StudioController(private_root=controller.private_root).open(saved)
        assert reopened.plan() == after and reopened.draft.source_text == source
        assert controller.undo_preparation() and controller.script == source
    elif action in ('cancel', 'closed', 'closing'):
        assert not studio.errors and not studio.notices and not studio.refresh
        assert controller.script == source
    else:
        assert len(studio.errors) == 1 and not studio.notices and not studio.refresh
        assert str(studio.errors[0]) == tr('The Studio draft changed while editing music. Choose the scene again.')
        assert controller.plan().scenes[0].music.description == before.scenes[0].music.description


@pytest.mark.parametrize('selection', ['first-header', 'first-music', 'first-words', 'second-header', 'second-words', 'final'])
def test_cursor_resolves_requested_scene_without_spoken_line_requirement(tmp_path, monkeypatch, selection):
    source = script('\u2028')
    studio = studio_for(tmp_path, source)
    position = {'first-header': 0, 'first-music': source.index('[music'),
                'first-words': source.index('Незмінна'), 'second-header': source.index('# Departure'),
                'second-words': source.index('Other unchanged'), 'final': len(source)}[selection]
    monkeypatch.setattr(scene_music, 'selected_source_offsets', lambda control, original: (position, position))
    captured, scene = scene_music._scene_at_cursor(studio, lambda value: value)
    assert captured == source and scene.title == ('Arrival' if selection.startswith('first') else 'Departure')


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('trailing_lines', [1, 3])
def test_cursor_after_final_line_ending_still_selects_last_scene(
        tmp_path, monkeypatch, ending, trailing_lines):
    source = script(ending) + ending * trailing_lines
    studio = studio_for(tmp_path, source)
    position = len(source)
    monkeypatch.setattr(scene_music, 'selected_source_offsets', lambda control, original: (position, position))
    captured, scene = scene_music._scene_at_cursor(studio, lambda value: value)
    assert captured == source and scene.title == 'Departure'
    assert studio.controller.script == studio.controller.draft.source_text == source


@pytest.mark.parametrize('bad', ['x' * 8001, 'two\nlines', 'broken\x00text', '\ud800'])
def test_invalid_description_preserves_current_draft(tmp_path, monkeypatch, bad):
    source = script()
    studio = studio_for(tmp_path, source)
    monkeypatch.setattr(scene_music, 'selected_source_offsets', lambda control, original: (0, 0))
    monkeypatch.setattr(scene_music, 'NativeDialogs', lambda: SimpleNamespace(
        fields=lambda *args, **kwargs: {'description': bad}))
    scene_music.show_scene_music_description(studio)
    assert len(studio.errors) == 1 and not studio.notices and not studio.refresh
    assert studio.controller.script == studio.controller.draft.source_text == source


@pytest.mark.parametrize('source', ['Narrator: Dry scene.', '[music mood=calm]\n[pause .1]'])
def test_unconfigured_neural_cue_does_not_open_description_dialog(tmp_path, monkeypatch, source):
    studio = studio_for(tmp_path, source, 'uk')
    monkeypatch.setattr(scene_music, 'selected_source_offsets', lambda control, original: (0, 0))
    monkeypatch.setattr(scene_music, 'NativeDialogs', lambda: pytest.fail('No neural cue is selected.'))
    scene_music.show_scene_music_description(studio)
    assert [str(error) for error in studio.errors] == [studio_text('uk',
        'Choose a configured local ACE-Step or MusicGen cue for this scene first.')]
    assert studio.controller.script == source

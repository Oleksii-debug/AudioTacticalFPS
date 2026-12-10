"""Edit a local neural cue's description through the ordinary Studio draft."""
from ..audio.production import parse_script, replace_music_description
from .live_reading import selected_source_offsets
from .research_actions import NativeDialogs
from .studio_labels import studio_text


def _scene_at_cursor(studio, tr):
    studio._capture()
    controller = studio.controller
    if controller.input_kind != 'script':
        raise ValueError(tr('Choose Structured production script before editing scene music.'))
    controller.draft.assert_source()
    script = controller.script
    start, end = selected_source_offsets(studio.script, script)
    if start != end and len(script[start:end].splitlines(keepends=True)) != 1:
        raise ValueError(tr('Place the cursor on one line in the scene whose music you want to edit.'))
    position = 0
    for index, line in enumerate(script.splitlines(keepends=True)):
        position += len(line)
        if start < position or (start == position == len(script) and line.splitlines() == [line]):
            break
    else:
        raise ValueError(tr('Place the cursor on one line in the scene whose music you want to edit.'))
    ranges = []
    plan = parse_script(script, voice=controller.voice, language=controller.language, _ranges=ranges)
    for scene, (first, last) in zip(plan.scenes, ranges):
        if max(0, first - 1) <= index < last:
            if scene.music is None or scene.music.engine not in ('ace-step', 'musicgen'):
                raise ValueError(tr('Choose a configured local ACE-Step or MusicGen cue for this scene first.'))
            return script, scene
    raise ValueError(tr('Place the cursor on one line in the scene whose music you want to edit.'))


def _draft_identity(controller):
    return (controller.project_id, controller.private_root, controller.script,
            controller.voice, controller.language, controller.input_kind, dict(controller.output_settings))


def show_scene_music_description(studio):
    if studio.busy or studio.closed or getattr(studio, 'close_pending', False):
        return
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    tr = lambda message, **values: studio_text(language, message, **values)
    try:
        script, scene = _scene_at_cursor(studio, tr)
        controller = studio.controller
        draft = controller.draft
        edit_generation = getattr(studio, '_save_edit_generation', 0)
        identity = _draft_identity(controller)
        values = NativeDialogs().fields(studio.dialog, tr('Music description for this scene'),
            (('description', tr('Instrumental description (one line, at most 8,000 characters; empty clears)'),
              scene.music.description, False),),
            explanation=tr('Scene: {scene}. Engine: {engine}.\n'
                'Describe the instruments, atmosphere or musical response. '
                'The existing local profile and composition settings stay selected. '
                'Review the plan, save, then Render / resume to generate the changed cue.',
                scene=scene.title, engine=scene.music.engine))
        if values is None or studio.closed or getattr(studio, 'close_pending', False):
            return
        selected_source_offsets(studio.script, script)
        if (studio.busy or studio.controller is not controller or controller.draft is not draft
                or getattr(studio, '_save_edit_generation', 0) != edit_generation
                or _draft_identity(controller) != identity):
            raise ValueError(tr('The Studio draft changed while editing music. Choose the scene again.'))
        revised = replace_music_description(script, scene.id, values['description'],
                                             voice=controller.voice, language=controller.language)
        if controller.edit_script(revised):
            studio._refresh_text()
            studio._message(tr('Music description for {scene} updated. Press Ctrl+S to save.',
                               scene=scene.title), focus=True)
    except (OSError, RuntimeError, ValueError) as exc:
        studio._error(exc)

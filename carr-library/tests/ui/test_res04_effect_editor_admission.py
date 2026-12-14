"""Effect placement and replacement-preset authority; no native wx claim."""
import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio.builtin_effect_presets import builtin_effect_presets
from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script
from carr_library.ui import audio_effects
from carr_library.ui.studio_labels import studio_text


@pytest.mark.parametrize('source', [
    'Plain words.\nNarrator: Later.',
    '# First\nПерші слова.\n# Second\nNarrator: Later.',
    '  Exact plain words.  \r\nNarrator: Later.\r\n',
    'C:\\books\\document.wav\nNarrator: Later.',
    '[language uk]\nТочні слова.\nNarrator: Later.',
    '[delivery profile=dry]\nPlain words.\nNarrator: Later.',
    '[take local.wav]\nPlain words.\nNarrator: Later.',
    'Alice: First.\nPlain words.\nNarrator: Later.',
    'Plain words.\n[language uk]\nNarrator: Пізніше.',
    'Plain words.\n\n[delivery profile=question]\nNarrator: Later?',
    'Narrator: Only explicit.',
    'Plain words only.',
    '[role Narrator pan=left]\nPlain words.\nNarrator: Later.',
    '[effect Narrator gain gain_db=-2]\nPlain words.\nNarrator: Later.',
])
def test_first_effect_on_mixed_narration_preserves_all_events(source):
    editor = RoleEffectEditor(source, voice='local:test', language='uk')
    effect = Effect('gain', (('gain_db', -4),))
    editor.add('Narrator', effect)
    changed = editor.script()
    plan = parse_script(changed, voice='local:test', language='uk')
    assert plan.scenes == editor.plan.scenes
    assert plan.roles[0].effects == (*editor.plan.roles[0].effects, effect)
    assert plan.roles[0].voice == 'local:test'
    assert plan.roles[1:] == editor.plan.roles[1:]
    assert plan.schema_version == editor.plan.schema_version
    assert ''.join(line for line in changed.splitlines(keepends=True)
                   if 'gain_db=-4]' not in line) == source
    reopened = RoleEffectEditor(changed, voice='local:test', language='uk')
    reopened.bypass('Narrator', len(plan.roles[0].effects)-1)
    bypassed = parse_script(reopened.script(), voice='local:test', language='uk')
    assert bypassed.scenes == plan.scenes
    assert bypassed.roles[0].effects[-1].enabled is False
    reopened.remove('Narrator', len(plan.roles[0].effects)-1)
    assert reopened.script() == source


class Control:
    def __init__(self, value='', enabled=False):
        self.value, self.enabled = value, enabled

    def ChangeValue(self, value):
        self.value = value

    def GetValue(self):
        return self.value

    def Enable(self, value):
        self.enabled = value


def preset_harness(tmp_path):
    # Execute the actual nested callback with controlled dialog and loader peers.
    tree = ast.parse(inspect.getsource(audio_effects.show_effect_editor))
    callbacks = {node.name: node for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef)
                 and node.name in ('preview_preset', 'preset_action')}
    factory = ast.parse('def factory():\n    loaded = None\n    return preset_action\n')
    factory.body[0].body[1:1] = [callbacks['preview_preset'], callbacks['preset_action']]
    ast.fix_missing_locations(factory)
    editor = RoleEffectEditor('Exact words.')
    old = EffectPreset('Prior', (Effect('gain', (('gain_db', -3),)),))
    new = EffectPreset('New', (Effect('gain', (('gain_db', -6),)),))
    preview = Control('No preset loaded.')
    name = Control()
    button = Control()
    messages = []
    selection = SimpleNamespace(path=tmp_path / 'old.json', cancelled=False, index=0)
    paths = {tmp_path / 'old.json': old, tmp_path / 'new.json': new}
    destroyed = []

    def picker(*args, **kwargs):
        return SimpleNamespace(ShowModal=lambda: 0 if selection.cancelled else 1,
                               GetPath=lambda: str(selection.path), GetSelection=lambda: selection.index,
                               SetName=lambda name: None, Destroy=lambda: destroyed.append(True))

    def load(path):
        value = paths[path]
        if isinstance(value, Exception):
            raise value
        return value

    ns = dict(wx=SimpleNamespace(FileDialog=picker, SingleChoiceDialog=picker, ID_OK=1, FD_SAVE=2,
                                 FD_OPEN=4, FD_FILE_MUST_EXIST=8),
              dialog=SimpleNamespace(IsModal=lambda: True), Path=Path,
              _owned_effect_dialog=audio_effects._owned_effect_dialog, current_role=lambda: 'Narrator', editor=editor,
              refresh=lambda: None, report=messages.append, target_name=str,
              preset_name=name, preview=preview, buttons={'apply_preset': button},
              load_preset=load, builtin_effect_presets=builtin_effect_presets,
              language='en', tr=lambda message, **values: studio_text('en', message, **values),
              effect_summary=lambda effect, language='en': effect.kind)
    exec(compile(factory, '<preset callback>', 'exec'), ns)
    return SimpleNamespace(action=ns['factory'](), editor=editor, preview=preview,
                           name=name, button=button, messages=messages, selection=selection,
                           paths=paths, old=old, new=new, destroyed=destroyed)


@pytest.mark.parametrize('error', [ValueError('bad schema'), OSError('missing file'), RuntimeError('read failed')])
def test_failed_replacement_revokes_previous_preset(tmp_path, error):
    ui = preset_harness(tmp_path)
    ui.action('load_preset')
    assert ui.button.enabled and ui.old.name in ui.preview.value
    ui.selection.path = tmp_path / 'broken.json'
    ui.paths[ui.selection.path] = error
    ui.action('load_preset')
    assert not ui.button.enabled
    assert ui.preview.value == 'No preset loaded.'
    assert ui.name.value == ui.old.name  # Separate name for saving is retained.
    assert ui.messages[-1] is error
    ui.action('apply_preset')  # A queued/programmatic click must also be refused.
    assert ui.editor.effects('Narrator') == ()
    assert 'Load and check' in str(ui.messages[-1])
    ui.selection.path = tmp_path / 'new.json'
    ui.action('load_preset')
    assert ui.button.enabled and ui.new.name in ui.preview.value
    ui.action('apply_preset')
    assert ui.editor.effects('Narrator') == ui.new.effects
    assert len(ui.destroyed) == 3


def test_cancelled_picker_retains_reviewed_candidate(tmp_path):
    ui = preset_harness(tmp_path)
    ui.action('load_preset')
    ui.selection.cancelled = True
    ui.action('load_preset')
    assert ui.button.enabled and ui.old.name in ui.preview.value
    ui.action('apply_preset')
    assert ui.editor.effects('Narrator') == ui.old.effects
    assert len(ui.destroyed) == 2


def test_no_preset_cannot_apply(tmp_path):
    ui = preset_harness(tmp_path)
    ui.action('apply_preset')
    assert not ui.button.enabled and ui.editor.effects('Narrator') == ()
    assert 'Load and check' in str(ui.messages[-1])

@pytest.mark.parametrize('index', range(3))
def test_builtin_preview_and_failed_external_replacement(tmp_path, index):
    ui = preset_harness(tmp_path)
    ui.selection.index = index
    ui.action('builtin_preset')
    selected = builtin_effect_presets()[index]
    assert ui.button.enabled and selected.name in ui.preview.value
    assert ui.editor.effects('Narrator') == ()
    ui.selection.path = tmp_path / 'broken.json'
    ui.paths[ui.selection.path] = ValueError('bad schema')
    ui.action('load_preset')
    assert not ui.button.enabled and ui.preview.value == 'No preset loaded.'
    ui.action('apply_preset')
    assert ui.editor.effects('Narrator') == ()
    ui.action('builtin_preset')
    ui.action('apply_preset')
    assert ui.editor.effects('Narrator') == selected.effects


def test_cancelled_builtin_picker_preserves_external_preview(tmp_path):
    ui = preset_harness(tmp_path)
    ui.action('load_preset')
    ui.selection.cancelled = True
    ui.action('builtin_preset')
    assert ui.button.enabled and ui.old.name in ui.preview.value
    ui.action('apply_preset')
    assert ui.editor.effects('Narrator') == ui.old.effects

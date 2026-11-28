"""Role edits and preset files exercise actual parser/draft/publication boundaries."""
from dataclasses import replace
import json

import pytest

from carr_library.audio import effect_editing
from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor, load_preset, save_preset
from carr_library.audio.ffmpeg import effect_filters
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script
from carr_library.reader.narration_text import NarrationDraft
from carr_library.research.export_file import capture_export_destination


def role(plan, name='Narrator'):
    return next(item for item in plan.roles if item.name == name)


def test_no_change_preserves_every_source_character_and_legacy_parameter_spelling():
    source = '\r\n [effect Narrator highpass frequency=8e1] \r\n# Chapter\r\nNarrator: Ірина — точні слова.\r\n'
    editor = RoleEffectEditor(source)
    assert editor.script() == source
    editor.move('Narrator', 0, 0)
    assert editor.script() == source


def test_reorder_keeps_effect_spelling_and_non_effect_lines_in_original_order():
    source = ('[role Alice pan=left]\r\n'
              ' [effect Alice highpass frequency=8e1] \r\n'
              '[role Alice pan=right]\r\n'
              '[effect Alice gain gain_db=-3]\r\n'
              '[effect Narrator tempo factor=1.1]\r\n'
              '\r\n# Exact chapter\r\nAlice:  Exact words. \r\nNarrator: Unchanged.')
    editor = RoleEffectEditor(source)
    editor.move('Alice', 1, 0)
    changed = editor.script()
    expected = ('[role Alice pan=left]\r\n'
                '[effect Alice gain gain_db=-3]\r\n'
                ' [effect Alice highpass frequency=8e1] \r\n'
                '[role Alice pan=right]\r\n'
                '[effect Narrator tempo factor=1.1]\r\n'
                '\r\n# Exact chapter\r\nAlice:  Exact words. \r\nNarrator: Unchanged.')
    assert changed == expected
    before, after = parse_script(source), parse_script(changed)
    assert before.scenes == after.scenes
    assert role(before, 'Narrator') == role(after, 'Narrator')
    assert role(after, 'Alice').pan == 1
    assert [item.kind for item in role(after, 'Alice').effects] == ['gain', 'highpass']


def test_implicit_unicode_role_is_declared_at_its_first_speech_without_reordering_roles():
    source = "Narrator: Before.\nОлена's voice: Ті самі слова.\nІрина: Після."
    editor = RoleEffectEditor(source, voice='local:test', language='uk')
    editor.add("Олена's voice", Effect('gain', (('gain_db', -4),), enabled=False))
    after = parse_script(editor.script(), voice='local:test', language='uk')
    assert [item.name for item in after.roles] == list(editor.roles)
    assert after.scenes == editor.plan.scenes
    assert role(after, "Олена's voice").voice == 'local:test'
    assert role(after, "Олена's voice").language == 'uk'
    assert editor.script().startswith('Narrator: Before.\n')
    assert editor.script().endswith("Олена's voice: Ті самі слова.\nІрина: Після.")


def test_bypass_edit_remove_and_multi_role_apply_are_one_reversible_draft_change():
    source = ('[role Alice]\n[effect Alice highpass frequency=80]\n'
              '[effect Narrator gain gain_db=-3]\nAlice: Exact source.\nNarrator: After.')
    draft = NarrationDraft(source, source_id='reviewed-source')
    editor = RoleEffectEditor(draft.text)
    editor.bypass('Alice', 0)
    editor.edit('Alice', 0, Effect('highpass', (('frequency', 120),), enabled=False))
    editor.remove('Narrator', 0)
    updated = editor.script()
    assert 'enabled=false' in updated and '[effect Narrator' not in updated
    assert draft.edit_text(updated, reason='Explicit role effect-chain edit')
    assert draft.source_text == source and draft.source_id == 'reviewed-source'
    assert draft.assert_source() is None
    restored = NarrationDraft.from_dict(draft.to_dict())
    assert restored.text == updated and len(restored.edits) == 1
    assert restored.undo() and restored.text == source
    assert restored.redo() and restored.text == updated
    assert role(parse_script(updated), 'Alice').effects == (
        Effect('highpass', (('frequency', 120.0),), enabled=False),)


def test_multiple_role_changes_scan_and_parse_only_once_on_accept(monkeypatch):
    calls = []
    real = effect_editing.parse_script
    monkeypatch.setattr(effect_editing, 'parse_script',
                        lambda *args, **kwargs: (calls.append(1), real(*args, **kwargs))[1])
    source = '\n'.join(f'Role{index}: words' for index in range(63))
    editor = RoleEffectEditor(source)
    assert len(calls) == 1
    assert editor.script() == source and len(calls) == 1
    for name in editor.roles:
        editor.add(name, Effect('gain', enabled=False))
    after = real(editor.script())
    assert len(calls) == 2
    assert len(after.roles) == 64 and all(len(item.effects) == 1 for item in after.roles)
    assert after.scenes == editor.plan.scenes


@pytest.mark.parametrize('operation', ['overflow', 'foreign', 'negative', 'bool', 'bad_move', 'untyped'])
def test_invalid_chain_change_is_atomic(operation):
    source = '[effect Narrator gain]\n' * 16 + 'Narrator: Exact.'
    editor = RoleEffectEditor(source)
    actions = {
        'overflow': lambda: editor.add('Narrator', Effect('gain')),
        'foreign': lambda: editor.add('Other', Effect('gain')),
        'negative': lambda: editor.remove('Narrator', -1),
        'bool': lambda: editor.bypass('Narrator', True),
        'bad_move': lambda: editor.move('Narrator', 0, 16),
        'untyped': lambda: editor.set_chain('Narrator', (object(),)),
    }
    with pytest.raises((TypeError, ValueError)):
        actions[operation]()
    assert editor.script() == source


@pytest.mark.parametrize('option', ['enabled=1', 'enabled=True', 'enabled=', 'enabled=false enabled=true',
                                   'enabled=false frequency=nan', 'enabled=false frequency=-1'])
def test_bypassed_directive_still_requires_exact_boolean_and_valid_parameters(option):
    with pytest.raises(ValueError):
        parse_script(f'[effect Narrator highpass {option}]\nWords.')


def test_bypass_reaches_existing_renderer_without_losing_saved_parameters():
    plan = parse_script('[effect Narrator gain gain_db=-12 enabled=false]\nWords.')
    saved = plan.to_dict()
    assert saved['roles'][0]['effects'][0]['enabled'] is False
    assert effect_filters(plan.roles[0].effects) == []
    editor = RoleEffectEditor(plan.original_script)
    editor.bypass('Narrator', 0)
    enabled = role(parse_script(editor.script())).effects
    assert effect_filters(enabled) == ['volume=-12.00000000dB']


def test_exact_numeric_preset_roundtrip_replaces_only_selected_chain(tmp_path):
    private = tmp_path / 'library'
    private.mkdir()
    destination = tmp_path / 'Warm voice.json'
    preset = EffectPreset('Теплий голос', (Effect('gain', (('gain_db', -3),)),
                         Effect('compressor', (('ratio', 2.5), ('mix', .4)), enabled=False)))
    approval = capture_export_destination(destination, private_root=private)
    save_preset(destination, preset, private_root=private, approval=approval)
    restored = load_preset(destination)
    assert restored == preset
    editor = RoleEffectEditor('[role Alice]\n[effect Narrator gain]\nAlice: words.')
    before = role(editor.plan)
    editor.apply_preset('Alice', restored)
    assert role(parse_script(editor.script()), 'Alice').effects == preset.effects
    assert role(parse_script(editor.script())) == before
    assert set(json.loads(destination.read_text(encoding='utf-8'))) == {'schema', 'name', 'effects'}


@pytest.mark.parametrize('mutation', ['extra', 'voice', 'enabled', 'duplicate_parameter', 'unknown_effect',
                                     'name', 'too_many', 'not_list', 'nonfinite'])
def test_preset_schema_is_inert_strict_and_bounded(mutation):
    raw = json.loads(EffectPreset('Voice', (Effect('gain'),)).to_text())
    if mutation == 'extra':
        raw['worker'] = 'evil.exe'
    elif mutation == 'voice':
        raw['effects'][0]['voice'] = 'external'
    elif mutation == 'enabled':
        raw['effects'][0]['enabled'] = 'false'
    elif mutation == 'duplicate_parameter':
        raw['effects'][0]['parameters'] = [['gain_db', 1], ['gain_db', 2]]
    elif mutation == 'unknown_effect':
        raw['effects'][0]['kind'] = 'amovie'
    elif mutation == 'name':
        raw['name'] = 'bad\nname'
    elif mutation == 'too_many':
        raw['effects'] *= 17
    elif mutation == 'not_list':
        raw['effects'] = {}
    else:
        raw['effects'][0]['parameters'] = [['gain_db', float('nan')]]
    with pytest.raises((ValueError, TypeError)):
        EffectPreset.from_dict(raw)


@pytest.mark.parametrize('raw', [
    b'{"schema":"carr-role-effect-preset/1","name":"A","name":"B","effects":[]}',
    b'{"schema":"carr-role-effect-preset/1","name":"A","effects":[],"run":true}',
    b' ' * (64 * 1024 + 1),
], ids=['duplicate-name', 'unknown-field', 'oversized-preset'])
def test_actual_preset_file_reader_rejects_ambiguity_and_oversize(tmp_path, raw):
    path = tmp_path / 'preset.json'
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        load_preset(path)


def test_preset_publication_keeps_absent_destination_approval(tmp_path):
    private = tmp_path / 'library'
    private.mkdir()
    path = tmp_path / 'preset.json'
    approval = capture_export_destination(path, private_root=private)
    path.write_bytes(b'another writer')
    with pytest.raises((FileExistsError, ValueError)):
        save_preset(path, EffectPreset('Empty dry chain', ()), private_root=private, approval=approval)
    assert path.read_bytes() == b'another writer'


def test_preset_cannot_be_written_to_private_library_or_without_approval(tmp_path):
    private = tmp_path / 'library'
    private.mkdir()
    preset = EffectPreset('Dry', ())
    with pytest.raises(ValueError):
        capture_export_destination(private / 'preset.json', private_root=private)
    with pytest.raises(ValueError):
        save_preset(tmp_path / 'preset.json', preset, private_root=private, approval=None)
    assert not list(private.iterdir()) and not (tmp_path / 'preset.json').exists()


def test_empty_preset_is_an_explicit_clear_not_an_automatic_activation():
    source = '[effect Narrator gain gain_db=-3]\nExact.'
    editor = RoleEffectEditor(source)
    preset = EffectPreset('Dry', ())
    assert editor.script() == source
    editor.apply_preset('Narrator', preset)
    assert editor.script() == 'Exact.'



def test_graphic_equalizer_roundtrips_role_master_presets_and_unchanged_source(tmp_path):
    from carr_library.audio.models import ProductionPlan
    source = '[role Alice]\r\nAlice: Exact original words.\r\nNarrator: Unchanged.'
    editor = RoleEffectEditor(source)
    role_effect = Effect('graphic_equalizer', (('band_250_db', -3), ('band_1000_db', 6)))
    master_effect = Effect('graphic_equalizer', (('band_4000_db', -2),), enabled=False)
    editor.add('Alice', role_effect)
    editor.add(None, master_effect)
    accepted = editor.script()
    plan = parse_script(accepted)
    assert plan.scenes == parse_script(source).scenes
    assert role(plan, 'Alice').effects == (role_effect,)
    assert role(plan, 'Narrator') == role(parse_script(source), 'Narrator')
    assert plan.master_effects == (master_effect,)
    assert ProductionPlan.from_dict(plan.to_dict()) == plan
    private = tmp_path / 'library'
    private.mkdir()
    destination = tmp_path / 'graphic-preset.json'
    preset = editor.preset('Alice', 'Ten-band numeric settings')
    save_preset(destination, preset, private_root=private,
                approval=capture_export_destination(destination, private_root=private))
    assert load_preset(destination).effects == (role_effect,)
    before = editor.script()
    editor.bypass('Alice', 0)
    bypassed = parse_script(editor.script())
    assert role(bypassed, 'Alice').effects == (replace(role_effect, enabled=False),)
    assert bypassed.scenes == plan.scenes and bypassed.master_effects == plan.master_effects
    editor.bypass('Alice', 0)
    assert editor.script() == before


def test_scene_targets_append_after_every_legacy_role_and_master_target():
    editor = RoleEffectEditor('# Same\nAlice: First.\n# Same\nAlice: Second.')
    assert editor.targets[:len(editor.roles) + 1] == (*editor.roles, None)
    assert editor.targets[-2:] == (('scene', 'scene-000001'), ('scene', 'scene-000002'))
    assert editor.script() == editor.original_script


def test_scene_chain_and_dry_wet_edit_keep_other_scene_and_source_words_exact():
    source = ('[role Alice voice=fixture:a]\r\n# Same\r\nAlice:  First 😀.  \r\n'
              '# Same\r\nAlice:  Second українською.  \r\n')
    editor = RoleEffectEditor(source)
    target = ('scene', 'scene-000002')
    editor.add(target, Effect('equalizer', (('frequency', 500), ('gain_db', -2), ('q', 1))))
    editor.add(target, Effect('gain', (('gain_db', -3),)))
    editor.move(target, 1, 0)
    editor.bypass(target, 1)
    editor.set_scene_mix(target[1], .25)
    updated = editor.script()
    before, after = parse_script(source), parse_script(updated)
    assert updated.startswith('[role Alice voice=fixture:a]\r\n# Same\r\nAlice:  First 😀.  \r\n')
    assert updated.endswith('Alice:  Second українською.  \r\n')
    assert after.scenes[0] == before.scenes[0]
    assert after.scenes[1].events == before.scenes[1].events
    assert after.scenes[1].effects == editor.effects(target)
    assert after.scenes[1].mix == .25 and after.master_enabled is False


def test_scene_extension_keeps_existing_master_chain_and_processing_enabled():
    source = '[master mix=.5]\n[master-effect gain gain_db=-3]\n# First\nOriginal.'
    editor = RoleEffectEditor(source)
    editor.add(('scene', 'scene-000001'), Effect('gain', (('gain_db', -2),)))
    updated = parse_script(editor.script())
    assert updated.schema_version == 4 and updated.master_enabled is True
    assert updated.master_effects == editor.plan.master_effects
    assert updated.master_mix == .5
    editor.add(None, Effect('highpass', (('frequency', 80),)))
    final = parse_script(editor.script())
    assert final.master_enabled and final.master_effects == editor.effects(None)
    assert final.scenes[0].effects == updated.scenes[0].effects


def test_music_directions_edit_only_one_exact_scene_and_preserve_engine_selection():
    from carr_library.audio.models import MusicCue, MusicDirection
    source = '[music mood=calm seed=4]\nNarrator: First.\n# Next\n[music mood=sad seed=7]\nNarrator: Second.'
    editor = RoleEffectEditor(source)
    old = editor.plan.scenes[1].music
    changed = replace(old, direction=MusicDirection('classical', 'strings', 'D', 'minor', '3/4', .4, .1, .2))
    editor.set_music('scene-000002', changed)
    final = parse_script(editor.script())
    assert final.scenes[0] == editor.plan.scenes[0]
    assert final.scenes[1].music == changed
    assert final.scenes[1].events == editor.plan.scenes[1].events
    assert final.scenes[1].music.engine == old.engine and final.scenes[1].music.seed == 7
    editor.set_music('scene-000002', None)
    removed = parse_script(editor.script())
    assert removed.scenes[0].music == editor.plan.scenes[0].music
    assert removed.scenes[1].music is None


@pytest.mark.parametrize('explicit', [True, False])
def test_route_rewrite_preserves_role_order_words_and_unchanged_settings(explicit):
    source = ('[role Alice pan=.25 voice=fixture:a]\n' if explicit else '')
    source += 'Narrator: Before.\nAlice: Exact words.\nBob: Other words.'
    editor = RoleEffectEditor(source)
    editor.set_route('Alice', 'right', 1, 0)
    final = parse_script(editor.script())
    assert [role.name for role in final.roles] == [role.name for role in editor.plan.roles]
    assert final.roles[0] == editor.plan.roles[0] and final.roles[-1] == editor.plan.roles[-1]
    before = next(role for role in editor.plan.roles if role.name == 'Alice')
    assert next(role for role in final.roles if role.name == 'Alice') == replace(
        before, route='right', stem_channels=1, pan=0)
    assert final.scenes == editor.plan.scenes
    assert all(line in editor.script() for line in ('Narrator: Before.', 'Alice: Exact words.', 'Bob: Other words.'))


@pytest.mark.parametrize('name', ['Sound effects', 'Music (dry)'])
def test_mono_voice_stem_cannot_reuse_a_non_voice_stem_label(name):
    from carr_library.audio.models import Role
    assert Role(name).stem_channels == 2
    with pytest.raises(ValueError, match='reserved'):
        Role(name, stem_channels=1)

def test_reverted_extensions_keep_role_and_master_acceptance_on_the_existing_single_parse_path(monkeypatch):
    from carr_library.audio.models import MusicCue

    calls = []
    real = effect_editing.parse_script
    monkeypatch.setattr(effect_editing, 'parse_script',
                        lambda *args, **kwargs: (calls.append(1), real(*args, **kwargs))[1])
    source = '[role Alice]\n# First\nAlice: Exact first words.\n# Second\nNarrator: Exact second words.'
    editor = RoleEffectEditor(source)
    scene = editor.plan.scenes[0]
    original_role = role(editor.plan, 'Alice')
    editor.set_route('Alice', 'right', 1, 0)
    editor.set_route('Alice', original_role.route, original_role.stem_channels, original_role.pan)
    editor.add(('scene', scene.id), Effect('gain', (('gain_db', -3),)))
    editor.remove(('scene', scene.id), 0)
    editor.set_scene_mix(scene.id, .25)
    editor.set_scene_mix(scene.id, scene.mix)
    editor.set_music(scene.id, MusicCue())
    editor.set_music(scene.id, scene.music)
    assert editor.script() == source and len(calls) == 1

    effect = Effect('gain', (('gain_db', -2),))
    editor.add('Alice', effect)
    editor.add(None, effect)
    accepted = real(editor.script())
    assert len(calls) == 2
    assert role(accepted, 'Alice').effects == accepted.master_effects == (effect,)
    assert accepted.scenes == editor.plan.scenes
    assert (role(accepted, 'Alice').route, role(accepted, 'Alice').stem_channels,
            role(accepted, 'Alice').pan) == editor.routes['Alice']


@pytest.mark.parametrize('field', ['pan', 'stem_channels', 'scene_mix'])
def test_unchanged_numeric_values_do_not_bypass_typed_extension_validation(monkeypatch, field):
    source = '[role Alice stem_channels=1]\nAlice: Exact words.'
    editor = RoleEffectEditor(source)
    if field == 'pan':
        editor.routes['Alice'] = ('stereo', 1, False)
    elif field == 'stem_channels':
        editor.routes['Alice'] = ('stereo', True, 0)
    else:
        editor.scene_mixes[editor.plan.scenes[0].id] = True
    def no_parse(*args, **kwargs):
        raise AssertionError('Invalid captured extension data must fail its typed validation first.')
    monkeypatch.setattr(effect_editing, 'parse_script', no_parse)
    with pytest.raises(ValueError):
        editor.script()
    assert editor.original_script == source

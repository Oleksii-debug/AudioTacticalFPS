"""Bounded role and master edits in the existing production script and draft.

Only effect directives and a necessary implicit-role declaration are inserted
or replaced. Spoken words, scene directions and immutable narration sources are
never regenerated from a parsed plan. Presets are inert numeric data, selected
explicitly and applied only to the chosen chain. ``None`` is the master target;
it cannot collide with a role whose actual name happens to contain "Master".
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import shlex

from .jobs import read_json
from .models import Effect, Role, MusicCue, master_chain, number
from .production import parse_script


PRESET_SCHEMA = 'carr-role-effect-preset/1'
MAX_PRESET_BYTES = 64 * 1024
MAX_EFFECTS = 16


def _chain(effects):
    if not isinstance(effects, tuple):
        raise ValueError('An effect chain must be a tuple of typed effects.')
    Role('Effect validation', effects=effects)
    return effects


def effect_directive(role, effect):
    """Serialize typed data through the parser's quoted, numeric grammar."""
    Role(role, effects=(effect,))
    parameters = ''.join(f' {name}={value!r}' for name, value in effect.parameters)
    enabled = '' if effect.enabled else ' enabled=false'
    return f'[effect {shlex.quote(role)} {effect.kind}{parameters}{enabled}]'


def master_directive(effect):
    master_chain((effect,))
    parameters = ''.join(f' {name}={value!r}' for name, value in effect.parameters)
    enabled = '' if effect.enabled else ' enabled=false'
    return f'[master-effect {effect.kind}{parameters}{enabled}]'


def _ending(line):
    if line.endswith('\r\n'):
        return '\r\n'
    if line.endswith('\r'):
        return '\r'
    if line.endswith('\n'):
        return '\n'
    return ''


def _rewrite_script(script, plan, chains, *, master_effects, master_mix, voice, language):
    changed = {role.name: role for role in plan.roles if role.effects != chains[role.name]}
    master_changed = (plan.master_effects, plan.master_mix) != (master_effects, master_mix)
    if not changed and not master_changed:
        return script
    lines = script.splitlines(keepends=True)
    positions = {name: [] for name in changed}
    declarations = {name: [] for name in changed}
    first_speech = {}
    master_positions, master_configuration = [], []
    # One bounded scan, independent of the number of selected roles.
    for index, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith('[') and line.endswith(']'):
            parts = shlex.split(line[1:-1], posix=True)
            if parts and parts[0] == 'master-effect':
                master_positions.append(index)
            elif parts and parts[0] == 'master':
                master_configuration.append(index)
            if len(parts) >= 2 and parts[1] in changed:
                if parts[0] == 'effect':
                    positions[parts[1]].append(index)
                elif parts[0] == 'role':
                    declarations[parts[1]].append(index)
        elif not line.startswith('# ') and ':' in line:
            name = line.split(':', 1)[0]
            if name in changed:
                first_speech.setdefault(name, index)
    default_ending = next((_ending(line) for line in lines if _ending(line)), '\n')
    insertions, omitted = {}, set()
    for name, role in changed.items():
        selected, declared = positions[name], declarations[name]
        if len(selected) != len(role.effects):
            raise ValueError('The effect directives no longer match the current plan.')
        insertion = (selected[0] if selected else declared[-1] + 1
                     if declared else first_speech.get(name, 0))
        ending = (_ending(lines[insertion]) if insertion < len(lines) else '') or default_ending
        available = list(zip(role.effects, (lines[index] for index in selected)))
        added = []
        effects = _chain(chains[name])
        if effects and not declared and name != 'Narrator':
            added.append(f'[role {shlex.quote(name)}]{ending}')
        for effect in effects:
            matching = next((index for index, (old, _) in enumerate(available) if old == effect), None)
            if matching is None:
                added.append(effect_directive(name, effect) + ending)
            else:
                raw = available.pop(matching)[1]
                added.append(raw if _ending(raw) else raw + ending)
        insertions.setdefault(insertion, []).extend(added)
        omitted.update(selected)
    if master_changed:
        if len(master_positions) != len(plan.master_effects):
            raise ValueError('The master directives no longer match the current plan.')
        master_chain(master_effects)
        number(master_mix, 0, 1, 'Master dry/wet mix')
        selected = sorted((*master_positions, *master_configuration))
        insertion = selected[0] if selected else 0
        ending = (_ending(lines[insertion]) if insertion < len(lines) else '') or default_ending
        if master_configuration and master_mix == plan.master_mix:
            raw = lines[master_configuration[0]]
            added = [raw if _ending(raw) else raw + ending]
        else:
            added = [f'[master mix={master_mix!r}]{ending}']
        available = list(zip(plan.master_effects, (lines[index] for index in master_positions)))
        for effect in master_effects:
            matching = next((index for index, (old, _) in enumerate(available) if old == effect), None)
            if matching is None:
                added.append(master_directive(effect) + ending)
            else:
                raw = available.pop(matching)[1]
                added.append(raw if _ending(raw) else raw + ending)
        # Master directives precede role insertions at the same source offset.
        insertions[insertion] = added + insertions.get(insertion, [])
        omitted.update(selected)
    result = []
    for index in range(len(lines) + 1):
        added = insertions.get(index)
        if added:
            if result and not _ending(result[-1]):
                result[-1] += default_ending
            result.extend(added)
        if index < len(lines) and index not in omitted:
            result.append(lines[index])
    updated = ''.join(result)
    after = parse_script(updated, voice=voice, language=language)
    expected = replace(plan, original_script=updated,
                       roles=tuple(replace(role, effects=chains[role.name]) for role in plan.roles),
                       master_effects=master_effects, master_mix=master_mix,
                       schema_version=max(plan.schema_version, 3) if master_changed else plan.schema_version,
                       master_enabled=(plan.master_enabled or master_changed) if plan.schema_version == 4 else False)
    if after != expected:
        raise ValueError('The effect edit would change another part of the production plan.')
    return updated



def _scene_target(scene_id):
    return ('scene', scene_id)


def _music_directive(cue):
    if cue is None:
        return '[music off]'
    values = cue.to_dict()
    direction = values.pop('direction', {})
    values.update(direction)
    options = ''.join(' ' + key + '=' + shlex.quote(str(value))
                      for key, value in values.items() if value is not None)
    return '[music' + options + ']'


def _extension_state(plan, editor):
    roles = tuple(replace(role, route=editor.routes[role.name][0],
                          stem_channels=editor.routes[role.name][1], pan=editor.routes[role.name][2]) for role in plan.roles)
    scenes = tuple(replace(scene, effects=editor.effects(_scene_target(scene.id)),
                           mix=editor.scene_mixes[scene.id], music=editor.scene_music[scene.id])
                   for scene in plan.scenes)
    return roles, scenes


def _rewrite_extensions(script, editor):
    """Change only selected typed directives, then compare the complete parsed plan."""
    # Role/master-only edits were already validated by _rewrite_script. Keep
    # unchanged extension data on that single-parse path, without skipping
    # the same typed Role/Scene validation for the captured editor state.
    if _extension_state(editor.plan, editor) == (editor.plan.roles, editor.plan.scenes):
        return script
    ranges = []
    plan = parse_script(script, voice=editor.voice, language=editor.language, _ranges=ranges)
    roles, scenes = _extension_state(plan, editor)
    if roles == plan.roles and scenes == plan.scenes:
        return script
    lines = script.splitlines(keepends=True)
    ending = next((_ending(line) for line in lines if _ending(line)), '\n')
    insertions, omitted = {}, set()
    declarations, first_speech = {}, {}
    for index, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith('[') and line.endswith(']'):
            parts = shlex.split(line[1:-1], posix=True)
            if len(parts) >= 2 and parts[0] == 'role':
                declarations.setdefault(parts[1], []).append(index)
        elif not line.startswith('# ') and ':' in line:
            first_speech.setdefault(line.split(':', 1)[0], index)
        elif line and not line.startswith('# '):
            first_speech.setdefault('Narrator', index)
    for old, role in zip(plan.roles, roles):
        if (old.route, old.stem_channels, old.pan) == (role.route, role.stem_channels, role.pan):
            continue
        declared = declarations.get(role.name, ())
        at = declared[-1] + 1 if declared else first_speech.get(role.name, 0)
        insertions.setdefault(at, []).append(
            f'[role {shlex.quote(role.name)} route={role.route} stem_channels={role.stem_channels} pan={role.pan!r}]{ending}')
    for old, scene, (first, last) in zip(plan.scenes, scenes, ranges):
        effect_changed = (old.effects, old.mix) != (scene.effects, scene.mix)
        music_changed = old.music != scene.music
        if not (effect_changed or music_changed):
            continue
        selected = []
        for index in range(first, last):
            line = lines[index].strip()
            if line.startswith('[') and line.endswith(']'):
                parts = shlex.split(line[1:-1], posix=True)
                if parts and ((effect_changed and parts[0] in ('scene', 'scene-effect'))
                              or (music_changed and parts[0] == 'music')):
                    selected.append(index)
        at = min(selected) if selected else first
        added = []
        if effect_changed:
            added.append(f'[scene mix={scene.mix!r}]{ending}')
            for effect in scene.effects:
                parameters = ''.join(f' {name}={value!r}' for name, value in effect.parameters)
                enabled = '' if effect.enabled else ' enabled=false'
                added.append(f'[scene-effect {effect.kind}{parameters}{enabled}]{ending}')
        if music_changed:
            added.append(_music_directive(scene.music) + ending)
        insertions.setdefault(at, []).extend(added)
        omitted.update(selected)
    result = []
    for index in range(len(lines) + 1):
        if insertions.get(index):
            if result and not _ending(result[-1]):
                result[-1] += ending
            result.extend(insertions[index])
        if index < len(lines) and index not in omitted:
            result.append(lines[index])
    updated = ''.join(result)
    after = parse_script(updated, voice=editor.voice, language=editor.language)
    expected = replace(plan, original_script=updated, roles=roles, scenes=scenes,
                       schema_version=after.schema_version,
                       master_enabled=(plan.schema_version == 3 or plan.master_enabled)
                       if after.schema_version == 4 else False)
    if after != expected:
        raise ValueError('The selected scene, music or routing edit would change another part of the plan.')
    return updated


class RoleEffectEditor:
    """An isolated working copy; accepting is one ordinary draft edit."""

    def __init__(self, script, *, voice='sapi5:default', language='en'):
        self.original_script = script
        self.voice, self.language = voice, language
        self.plan = parse_script(script, voice=voice, language=language)
        self.roles = tuple(role.name for role in self.plan.roles)
        self.targets = (*self.roles, None, *(_scene_target(scene.id) for scene in self.plan.scenes))
        self._effects = {role.name: role.effects for role in self.plan.roles}
        self._effects[None] = self.plan.master_effects
        self.master_mix = self.plan.master_mix
        self.routes = {role.name: (role.route, role.stem_channels, role.pan) for role in self.plan.roles}
        self.scene_mixes = {scene.id: scene.mix for scene in self.plan.scenes}
        self.scene_music = {scene.id: scene.music for scene in self.plan.scenes}
        self._effects.update((_scene_target(scene.id), scene.effects) for scene in self.plan.scenes)

    def effects(self, role):
        if role not in self._effects:
            raise ValueError('Choose a role from the current production plan or the master.')
        return self._effects[role]

    def set_chain(self, role, effects):
        self.effects(role)
        candidate = master_chain(effects) if role is None or type(role) is tuple else _chain(effects)
        self._effects[role] = candidate

    def set_master_mix(self, value):
        self.master_mix = number(value, 0, 1, 'Master dry/wet mix')

    def set_scene_mix(self, scene_id, value):
        if scene_id not in self.scene_mixes:
            raise ValueError('Choose a scene from the current plan.')
        self.scene_mixes[scene_id] = number(value, 0, 1, 'Scene dry/wet mix')

    def set_music(self, scene_id, cue):
        if scene_id not in self.scene_music or cue is not None and type(cue) is not MusicCue:
            raise ValueError('Choose typed music settings for a current scene.')
        self.scene_music[scene_id] = cue

    def set_route(self, role, route, stem_channels, pan=None):
        original = next((item for item in self.plan.roles if item.name == role), None)
        if original is None:
            raise ValueError('Choose a role from the current plan.')
        checked = replace(original, route=route, stem_channels=stem_channels,
                          pan=original.pan if pan is None else pan)
        self.routes[role] = (checked.route, checked.stem_channels, checked.pan)

    def _index(self, role, index):
        effects = self.effects(role)
        if type(index) is not int or not 0 <= index < len(effects):
            raise ValueError('Choose an effect in the current role chain.')
        return effects

    def add(self, role, effect):
        if not isinstance(effect, Effect):
            raise ValueError('Choose a typed audio effect.')
        self.set_chain(role, (*self.effects(role), effect))

    def edit(self, role, index, effect):
        effects = self._index(role, index)
        if not isinstance(effect, Effect):
            raise ValueError('Choose a typed audio effect.')
        self.set_chain(role, (*effects[:index], effect, *effects[index + 1:]))

    def move(self, role, index, destination):
        effects = self._index(role, index)
        if type(destination) is not int or not 0 <= destination < len(effects):
            raise ValueError('Choose a position within the current effect chain.')
        moved = list(effects)
        moved.insert(destination, moved.pop(index))
        self.set_chain(role, tuple(moved))

    def bypass(self, role, index):
        effects = self._index(role, index)
        self.edit(role, index, replace(effects[index], enabled=not effects[index].enabled))

    def remove(self, role, index):
        effects = self._index(role, index)
        self.set_chain(role, (*effects[:index], *effects[index + 1:]))

    def preset(self, role, name):
        return EffectPreset(name, self.effects(role))

    def apply_preset(self, role, preset):
        if not isinstance(preset, EffectPreset):
            raise ValueError('Choose a validated effect preset.')
        self.set_chain(role, preset.effects)

    def script(self):
        updated = _rewrite_script(self.original_script, self.plan, self._effects,
                                  master_effects=self.effects(None), master_mix=self.master_mix,
                                  voice=self.voice, language=self.language)
        return _rewrite_extensions(updated, self)


@dataclass(frozen=True)
class EffectPreset:
    name: str
    effects: tuple[Effect, ...]

    def __post_init__(self):
        if (not isinstance(self.name, str) or not self.name.strip()
                or self.name != self.name.strip() or len(self.name) > 120
                or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in self.name)):
            raise ValueError('Name the preset in one to 120 visible characters.')
        try:
            self.name.encode('utf-8')
        except UnicodeError as exc:
            raise ValueError('The preset name contains invalid Unicode.') from exc
        _chain(self.effects)

    def to_dict(self):
        return {'schema': PRESET_SCHEMA, 'name': self.name,
                'effects': [asdict(effect) for effect in self.effects]}

    def to_text(self):
        raw = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True,
                         indent=2, allow_nan=False) + '\n'
        if len(raw.encode('utf-8')) > MAX_PRESET_BYTES:
            raise ValueError('The effect preset exceeds its size budget.')
        return raw

    @classmethod
    def from_dict(cls, value):
        if (type(value) is not dict or set(value) != {'schema', 'name', 'effects'}
                or value['schema'] != PRESET_SCHEMA or type(value['effects']) is not list
                or len(value['effects']) > MAX_EFFECTS):
            raise ValueError('Choose a supported, bounded role-effect preset.')
        effects = []
        for item in value['effects']:
            if type(item) is not dict or set(item) != {'kind', 'parameters', 'enabled'}:
                raise ValueError('A preset contains an invalid effect record.')
            effects.append(Effect.from_dict(item))
        return cls(value['name'], tuple(effects))


def load_preset(path):
    return EffectPreset.from_dict(read_json(Path(path), limit=MAX_PRESET_BYTES))


def save_preset(path, preset, *, private_root, approval, cancelled=lambda: False):
    """Use the same immutable native destination approval as other exports."""
    from ..research.export_file import write_export

    if not isinstance(preset, EffectPreset) or approval is None:
        raise ValueError('Review the preset and its selected export destination before saving.')
    return write_export(Path(path), preset.to_text(), private_root=private_root,
                        approval=approval, cancelled=cancelled)

"""Typed script-to-audio orchestration with durable, independently cached steps."""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import asdict, replace
import hashlib
from html import escape
import inspect
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import tempfile
import time
from time import monotonic as _production_clock
import unicodedata
import uuid

from . import ffmpeg as audio
from .engines import speech_segment_limit, synthesize_with_resources
from .export_measurement import ENCODED_MEASUREMENT_REVISION, encoded_measurement_matches
from .peak_guard import encode_peak_guard, peak_guard_matches
from .media_conversion import _cancellation_queries
from .jobs import (ChunkCache, RenderCancelled, atomic_json, checked_directory,
                   check_cancelled, file_identity, project_lock, publish_new,
                   publish_noreplace, read_json, read_json_bytes, decode_json_bytes,
                   regular_file, sha256_file, verified_reader,
                   _close_stage_resource, _json_bytes, _sha256_stream)
from ..native_file_metadata import stream_change_time
from .models import (Clip, Delivery, DELIVERY_BOUNDS, Effect, Line, Marker, MAX_MARKERS,
                     MusicCue, MusicDirection, Pause, ProductionPlan, Role, Scene,
                     Sound, canonical, digest, text)
from .production_markers import playback_markers, retained_markers_match


# Version 1 could seal a step before detecting a changed external input.
PIPELINE_VERSION = 2
DEFAULT_SPEECH_SEGMENT_LIMIT = 7000
SUBTITLE_FORMATS_REVISION = 1
MAX_SUBTITLE_BYTES = 128 * 1024 ** 2


SCRIPT_HELP = '''Local audio script format
[master mix=0.5]
[master-effect compressor threshold_db=-20 ratio=3]
# Chapter title
[role Narrator voice="sapi5:default" pan=center language=en]
[role Alice voice="sapi5:default" pan=left]
[role Bob voice="sapi5:default" pan=right]
[music mood=calm tempo=90 gain=0.15 seed=7]
Narrator: This exact text will be spoken.
Alice: Hello.
[pause 2]
Bob: Hello again.
[take alternate.wav]
[delivery profile=dry tempo=1.02 pitch=-0.55 gain=0.9 pause_after=0.23]
Alice: This line uses a selected local recording.
[sound door.wav gain=0.5 pan=right]
[clip rain.wav id=rain-bed start=0 trim_start=1 duration=20 gain_db=-18 track=ambience fade_in=1 fade_out=2]
[duration 25]

Clips overlay the chapter timeline without moving spoken lines. Supported clip
tracks: sfx, ambience, music, microphone. Clip start and trim are seconds;
duration is optional (remaining source). Pan is -1 to 1; gain is -60 to +12 dB.
Up to 32 local PCM WAV/RF64 clips per chapter. Ambience/music duck under foreground.

Plain lines use Narrator. Put local PCM WAV effects in the project's assets
folder. Use [music off] for a dry scene. Supported role settings: voice,
language, pan (-1 to 1, left/center/right), rate (-10 to 10), pitch (-10 to
10), volume (0 to 1), stem_layout=mono or stereo (default stereo).\nMono role stems are an isolated 0.5L+0.5R fold-down; master pan is unchanged.\nUnsupported voice controls fail explicitly.
Use [language uk] before a spoken line to keep the role's voice and override
the synthesis language on that line.
[effect Narrator highpass frequency=80]
[effect Narrator compressor threshold_db=-20 ratio=3 attack_ms=20 release_ms=250]
[output format=wav sample_rate=48000 stems=true disk_budget_mb=32768]
Effects: highpass, lowpass, equalizer, gate, compressor, delay, denoise, gain,
lowshelf, highshelf, notch, limiter, declick, declip, deesser, reverb, chorus,
tempo, pitch, width, loudness. Controls are numeric and bounded.
Use enabled=false to bypass an effect while retaining its place and parameters.
[effect Narrator gain gain_db=-3 enabled=false]
[effect Narrator pitch semitones=2]
[effect Narrator tempo factor=1.1]
[effect Narrator loudness target_lufs=-18 peak_db=-1 range_lu=7]
Reverb uses four reflections. Pitch is independent of output sample rate.
Optional master directives must precede every timeline event. They create a
version-three plan and process the complete stereo programme once, in order.
Master dry/wet is a linear blend from 0 (dry) to 1 (processed). There is no
automatic gain normalization; a 0.95 safety limiter controls excess peaks.
Tempo and pitch remain role-only so measured subtitle/chapter frames stay fixed.
Master effect tails stop at the final programme boundary. Chapter WAVs are exact
frame slices of the processed master; stems are labelled pre-master.
Output formats: wav, flac, mp3, opus, m4a, m4b, aiff, ogg, aac, wma.
Optional MusicGen: [music engine=musicgen model_manifest=musicgen/manifest.json]
Optional SoundFont: [music engine=fluidsynth model_manifest=fluidsynth/manifest.json]
Optional ACE-Step: [music engine=ace-step model_manifest=ace-step/manifest.json]
For either neural engine, add description="Quiet strings answering a distant piano."
to the music directive. Descriptions are saved with the scene and its render recipe.
Procedural and FluidSynth cues use the supported composition choices instead.
The manifest and its reviewed assets must be installed under project/models.
This is a guided local script parser. It does not interpret arbitrary prose
as editing instructions and never executes shell commands or document code.
'''


def _options(tokens, allowed):
    result = {}
    for token in tokens:
        if '=' not in token:
            raise ValueError('Use name=value for directive settings.')
        key, value = token.split('=', 1)
        if key not in allowed or key in result or not value:
            raise ValueError(f'Unknown, empty or repeated directive setting: {key}')
        result[key] = value
    return result


def _pan(value):
    return {'left': -1.0, 'center': 0.0, 'right': 1.0}.get(value, None) if value in ('left', 'center', 'right') else float(value)


def _effect_options(kind, tokens):
    from .models import EFFECT_PARAMETERS
    if kind not in EFFECT_PARAMETERS:
        raise ValueError('Choose a supported effect.')
    parameters = _options(tokens, (*EFFECT_PARAMETERS[kind], 'enabled'))
    enabled = parameters.pop('enabled', 'true')
    if enabled not in ('true', 'false'):
        raise ValueError('Effect enabled must be true or false.')
    return Effect(kind, tuple((key, float(value)) for key, value in parameters.items()),
                  enabled=enabled == 'true')


def parse_script(script, *, title='Audio project', voice='sapi5:default', language='en', _ranges=None,
                 _line_sources=None, _role_sources=None):
    """Parse explicit, bounded instructions; preserve the original script verbatim."""
    text(script, 'Script', 16 * 1024 * 1024)
    roles = {'Narrator': Role('Narrator', voice=voice, language=language)}
    scenes, events, scene_title, music = [], [], title, None
    clips, minimum_duration, scene_start, version = [], 0.0, 0, 1
    serial = 0
    settings = {}
    used_roles = set()
    master_effects, master_configured = [], False
    markers = []
    selected_take = take_line = delivery = delivery_line = None
    line_language = language_line = None

    def event_id():
        nonlocal serial
        serial += 1
        return f'event-{serial:08d}'

    def finish(end):
        nonlocal events, clips, minimum_duration
        if events or clips or minimum_duration:
            scenes.append(Scene(f'scene-{len(scenes)+1:06d}', scene_title, tuple(events), music,
                                tuple(clips), minimum_duration))
            if _ranges is not None:
                _ranges.append((scene_start, end))
            events, clips, minimum_duration = [], [], 0.0

    script_lines = script.splitlines()
    for lineno, original in enumerate(script_lines, 1):
        line = original.strip()
        if not line:
            continue
        try:
            pending = take_line or delivery_line or language_line
            if line.startswith('# '):
                if pending is not None:
                    raise ValueError(f'The directive on line {pending} must precede a spoken line.')
                finish(lineno - 1)
                scene_start = lineno
                scene_title, music = line[2:].strip(), None
                text(scene_title, 'Chapter title', 500)
                continue
            if line.startswith('['):
                if not line.endswith(']'):
                    raise ValueError('Close the production directive with ].')
                parts = shlex.split(line[1:-1], posix=True)
                if not parts:
                    raise ValueError('Empty production directive.')
                kind = parts[0]
                if pending is not None and kind not in ('take', 'delivery', 'language'):
                    raise ValueError(f'The directive on line {pending} must precede a spoken line.')
                if kind == 'pause' and len(parts) == 2:
                    events.append(Pause(event_id(), float(parts[1])))
                elif kind == 'take' and len(parts) == 2:
                    if take_line is not None:
                        raise ValueError('Set one selected take per line.')
                    selected_take, take_line = parts[1], lineno
                    version = 3
                elif kind == 'delivery':
                    if delivery_line is not None:
                        raise ValueError('Set one delivery per spoken line.')
                    options = _options(parts[1:], ('profile', *DELIVERY_BOUNDS))
                    for name in DELIVERY_BOUNDS.keys() & options.keys():
                        options[name] = float(options[name])
                    delivery, delivery_line = Delivery(**options), lineno
                    version = 3
                elif kind == 'language' and len(parts) == 2:
                    if language_line is not None:
                        raise ValueError('Set one synthesis language per spoken line.')
                    line_language, language_line = parts[1], lineno
                    version = 3
                elif kind == 'role' and len(parts) >= 2:
                    name = parts[1]
                    if name in used_roles:
                        raise ValueError('Define role settings before that role speaks. Use a different role name for a later voice change.')
                    p = _options(parts[2:], ('voice', 'language', 'pan', 'rate', 'pitch', 'volume', 'stem_layout'))
                    for key in ('rate', 'pitch'):
                        if key in p:
                            p[key] = int(p[key])
                    for key in ('volume',):
                        if key in p:
                            p[key] = float(p[key])
                    if 'pan' in p:
                        p['pan'] = _pan(p['pan'])
                    roles[name] = replace(roles.get(name, Role(name, voice=voice, language=language)), **p)
                    if _role_sources is not None:
                        _role_sources[name] = (lineno, parts)
                elif kind == 'music':
                    if events:
                        raise ValueError('Set scene music before its first event. Start a new chapter to change the music later.')
                    if parts[1:] == ['off']:
                        music = None
                    else:
                        fields = ('genre', 'instrumentation', 'key', 'mode', 'meter',
                                  'intensity', 'fade_in', 'fade_out')
                        p = _options(parts[1:], ('mood', 'tempo', 'gain', 'seed', 'engine',
                                                 'model_manifest', 'description', *fields))
                        direction = {key: p.pop(key) for key in fields if key in p}
                        if direction:
                            for key in ('intensity', 'fade_in', 'fade_out'):
                                if key in direction:
                                    direction[key] = float(direction[key])
                            p['direction'] = MusicDirection(**direction)
                        for key in ('tempo', 'seed'):
                            if key in p:
                                p[key] = int(p[key])
                        if 'gain' in p:
                            p['gain'] = float(p['gain'])
                        music = MusicCue(**p)
                elif kind == 'sound' and len(parts) >= 2:
                    p = _options(parts[2:], ('gain', 'pan'))
                    if 'gain' in p:
                        p['gain'] = float(p['gain'])
                    if 'pan' in p:
                        p['pan'] = _pan(p['pan'])
                    events.append(Sound(event_id(), parts[1], **p))
                elif kind == 'marker':
                    if len(markers) >= MAX_MARKERS:
                        raise ValueError('Choose at most 1024 scene markers.')
                    options = _options(parts[1:], ('id', 'scene', 'position', 'label'))
                    if len(options) != 4:
                        raise ValueError('A marker requires id, scene, position and label.')
                    markers.append(Marker(options['id'], options['scene'],
                                          float(options['position']), options['label']))
                elif kind == 'clip' and len(parts) >= 2:
                    p = _options(parts[2:], ('id', 'start', 'gain_db', 'pan', 'track', 'trim_start',
                                            'duration', 'fade_in', 'fade_out', 'title'))
                    for key in ('start', 'gain_db', 'trim_start', 'duration', 'fade_in', 'fade_out'):
                        if key in p:
                            p[key] = float(p[key])
                    if 'pan' in p:
                        p['pan'] = _pan(p['pan'])
                    clip_id = p.pop('id', None) or ('clip-' + event_id())
                    clips.append(Clip(clip_id, parts[1], **p))
                    version = max(version, 2)
                elif kind == 'duration' and len(parts) == 2:
                    if minimum_duration:
                        raise ValueError('Set the chapter minimum duration once.')
                    minimum_duration = float(parts[1])
                    from .models import number, MAX_CLIP_SECONDS
                    number(minimum_duration, 0.000001, MAX_CLIP_SECONDS, 'Chapter minimum duration')
                    version = max(version, 2)
                elif kind in ('master', 'master-effect'):
                    if scenes or events or clips or minimum_duration:
                        raise ValueError('Define master processing before the first timeline event.')
                    if kind == 'master':
                        if master_configured:
                            raise ValueError('Set master dry/wet mix once.')
                        parameters = _options(parts[1:], ('mix',))
                        settings['master_mix'] = float(parameters.get('mix', 1))
                        master_configured = True
                    elif len(parts) >= 2:
                        from .models import master_chain
                        candidate = _effect_options(parts[1], parts[2:])
                        master_chain((*master_effects, candidate))
                        master_effects.append(candidate)
                    else:
                        raise ValueError('Choose a master effect.')
                    version = 3
                elif kind == 'effect' and len(parts) >= 3:
                    from .models import EFFECT_PARAMETERS
                    role_name, effect_name = parts[1:3]
                    if role_name in used_roles:
                        raise ValueError('Define a role effect before that role speaks.')
                    if role_name not in roles or effect_name not in EFFECT_PARAMETERS:
                        raise ValueError('Declare the role and choose a supported effect first.')
                    effect = _effect_options(effect_name, parts[3:])
                    roles[role_name] = replace(roles[role_name], effects=(*roles[role_name].effects, effect))
                elif kind == 'output':
                    p = _options(parts[1:], ('format', 'sample_rate', 'stems', 'disk_budget_mb'))
                    if 'format' in p:
                        settings['output_format'] = p['format']
                    if 'sample_rate' in p:
                        settings['sample_rate'] = int(p['sample_rate'])
                    if 'stems' in p:
                        if p['stems'] not in ('true', 'false'):
                            raise ValueError('Stems must be true or false.')
                        settings['export_stems'] = p['stems'] == 'true'
                    if 'disk_budget_mb' in p:
                        settings['disk_budget_bytes'] = int(p['disk_budget_mb']) * 1024 ** 2
                else:
                    raise ValueError(f'Unsupported production directive: {kind}')
                continue
            name, content = 'Narrator', original
            if ':' in line:
                prefix, spoken = line.split(':', 1)
                if prefix in roles or (len(prefix) <= 80 and not any(c in prefix for c in '/\\[]')):
                    name, content = prefix, spoken.removeprefix(' ')
            roles.setdefault(name, Role(name, voice=voice, language=language))
            event = Line(event_id(), name, content, selected_take=selected_take, delivery=delivery,
                         language=line_language)
            events.append(event)
            if _line_sources is not None:
                _line_sources[lineno] = (event, take_line, delivery_line, language_line)
            used_roles.add(name)
            selected_take = take_line = delivery = delivery_line = None
            line_language = language_line = None
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f'Script line {lineno}: {exc}') from exc
    pending = take_line or delivery_line or language_line
    if pending is not None:
        raise ValueError(f'Script line {pending}: The directive must precede a spoken line.')
    finish(len(script_lines))
    if version == 3:
        settings['master_effects'] = tuple(master_effects)
    versioned = bool(markers) or any(scene.music and (scene.music.direction or scene.music.description)
                                    for scene in scenes)
    if versioned:
        settings.update(markers=tuple(markers), audio_schema_version=version)
    return ProductionPlan(title, script, tuple(roles.values()), tuple(scenes),
                          schema_version=4 if versioned else version, **settings)


def replace_line_take(script, lineno, asset, *, voice='sapi5:default', language='en'):
    """Insert or replace a take directive without rewriting the spoken text."""
    sources = {}
    parse_script(script, voice=voice, language=language, _line_sources=sources)
    if lineno not in sources:
        raise ValueError('Place the cursor in one spoken line.')
    event, directive_line, _, _ = sources[lineno]
    if asset is None and directive_line is None:
        raise ValueError('This line already uses voice synthesis.')
    if asset == event.selected_take:
        return script
    replace(event, selected_take=asset)
    directive = None if asset is None else '[take ' + shlex.quote(asset) + ']'
    result = _edit_line_directive(script, lineno, directive_line, directive)
    parse_script(result, voice=voice, language=language)
    return result


def replace_line_delivery(script, lineno, delivery, *, voice='sapi5:default', language='en'):
    """Set or clear a line's delivery using the existing source-preserving script."""
    if delivery is not None and type(delivery) is not Delivery:
        raise ValueError('Use a validated line delivery.')
    sources = {}
    parse_script(script, voice=voice, language=language, _line_sources=sources)
    if lineno not in sources:
        raise ValueError('Place the cursor in one spoken line.')
    event, _, existing, _ = sources[lineno]
    if delivery == event.delivery:
        return script
    directive = None
    if delivery is not None:
        fields = [f'profile={delivery.profile}']
        for name in DELIVERY_BOUNDS:
            value = getattr(delivery, name)
            if value is not None:
                fields.append(f'{name}={value}')
        directive = '[delivery ' + ' '.join(fields) + ']'
    result = _edit_line_directive(script, lineno, existing, directive)
    parse_script(result, voice=voice, language=language)
    return result


def replace_line_language(script, lineno, selected_language, *, voice='sapi5:default', language='en'):
    """Set or clear only the synthesis language of one spoken line."""
    sources = {}
    parse_script(script, voice=voice, language=language, _line_sources=sources)
    if lineno not in sources:
        raise ValueError('Place the cursor in one spoken line.')
    event, _, _, existing = sources[lineno]
    if selected_language == event.language:
        return script
    replace(event, language=selected_language)
    directive = None if selected_language is None else '[language ' + selected_language + ']'
    result = _edit_line_directive(script, lineno, existing, directive)
    parse_script(result, voice=voice, language=language)
    return result


def _edit_line_directive(script, lineno, existing, directive):
    lines = script.splitlines(keepends=True)
    index = (existing or lineno) - 1
    if directive is None:
        del lines[index]
    else:
        if directive.splitlines() != [directive]:
            raise ValueError('A production directive must fit on one script line.')
        line = lines[index]
        # Match the same Unicode line boundaries as parse_script. For an
        # unterminated final line, inherit its preceding line ending.
        ending = line[len(line.splitlines()[0]):]
        if not ending and index:
            previous = lines[index - 1]
            ending = previous[len(previous.splitlines()[0]):]
        ending = ending or '\n'
        new_line = directive + ending
        if existing is not None:
            lines[index] = new_line
        else:
            lines.insert(index, new_line)
    return ''.join(lines)


def replace_role_voice(script, role_name, selected_voice, selected_language, *,
                       voice='sapi5:default', language='en'):
    """Set one role's voice and locale without rewriting the dialogue or effects."""
    return _replace_role_settings(script, role_name,
        {'voice': selected_voice, 'language': selected_language}, voice=voice, language=language)


def replace_music_description(script, scene_id, description, *, voice='sapi5:default', language='en'):
    """Edit one scene's active music directive without changing spoken text."""
    ranges = []
    plan = parse_script(script, voice=voice, language=language, _ranges=ranges)
    selected = next(((scene, bounds) for scene, bounds in zip(plan.scenes, ranges)
                     if scene.id == scene_id), None)
    if selected is None or selected[0].music is None:
        raise ValueError('Choose a scene with a configured music cue.')
    scene, (start, end) = selected
    cue = replace(scene.music, description=description)
    if cue == scene.music:
        return script
    if description and description.splitlines() != [description]:
        raise ValueError('A music description must fit on one script line.')
    active = None
    lines = script.splitlines(keepends=True)
    for index in range(start, end):
        line = lines[index].strip()
        if line.startswith('[') and line.endswith(']'):
            tokens = shlex.split(line[1:-1], posix=True)
            if tokens and tokens[0] == 'music':
                active = index + 1, tokens
    if active is None:
        raise ValueError('Choose a scene with a configured music cue.')
    lineno, tokens = active
    settings = [token for token in tokens[1:] if not token.startswith('description=')]
    if description:
        settings.append('description=' + description)
    revised = _edit_line_directive(script, lineno, lineno, '[' + shlex.join(['music', *settings]) + ']')
    parse_script(revised, voice=voice, language=language)
    return revised


def replace_role_stem_layout(script, role_name, layout, *, voice='sapi5:default', language='en'):
    """Change only the role's independent exported stem, preserving master pan."""
    return _replace_role_settings(script, role_name, {'stem_layout': layout},
                                  voice=voice, language=language)


def _replace_role_settings(script, role_name, selected, *, voice, language):
    line_sources, role_sources = {}, {}
    plan = parse_script(script, voice=voice, language=language,
                        _line_sources=line_sources, _role_sources=role_sources)
    role = next((item for item in plan.roles if item.name == role_name), None)
    if role is None:
        raise ValueError('Choose a role from the current production plan.')
    candidate = replace(role, **selected)
    if candidate == role:
        return script
    if any(isinstance(value, str) and any(mark in value for mark in ('\r', '\n', '\t'))
           for value in selected.values()):
        raise ValueError('A voice or language must fit in one script directive.')
    existing, tokens = role_sources.get(role_name, (None, ['role', role_name]))
    if existing is None:
        for number, (line, *directives) in line_sources.items():
            if line.role == role_name:
                first = min(value for value in (number, *directives) if value is not None)
                break
        else:
            raise ValueError('Place the cursor on a spoken line of that role.')
    else:
        first = existing
    settings = [token for token in tokens[2:] if not token.startswith(tuple(key + '=' for key in selected))]
    directive = '[' + shlex.join([*tokens[:2], *settings,
                                 *(key + '=' + str(getattr(candidate, key)) for key in selected)]) + ']'
    result = _edit_line_directive(script, first, existing, directive)
    parse_script(result, voice=voice, language=language)
    return result


def add_role_effect(script, role_name, effect, *, voice='sapi5:default', language='en'):
    """Insert a typed effect before speech without rewriting the user's text."""
    if not isinstance(effect, Effect) or not effect.enabled:
        raise ValueError('Choose an enabled typed effect to add to the script.')
    line_sources = {}
    plan = parse_script(script, voice=voice, language=language, _line_sources=line_sources)
    role = next((item for item in plan.roles if item.name == role_name), None)
    if role is None:
        raise ValueError('Choose a role from the current production plan.')
    if len(role.effects) >= 16:
        raise ValueError('This role already has the maximum 16 effects.')
    lines = script.splitlines(keepends=True)
    insertion, declared = 0, False
    for index, original in enumerate(lines):
        line = original.strip()
        if line.startswith('[') and line.endswith(']'):
            parts = shlex.split(line[1:-1])
            if len(parts) >= 2 and parts[0].lower() in ('role', 'effect') and parts[1] == role_name:
                insertion = index + 1
                declared = declared or parts[0].lower() == 'role'
    if not declared and role_name != 'Narrator':
        # Introduce an implicit role where it first spoke, rather than at
        # the start of the script (which would reorder unrelated roles).
        for number, (event, *directives) in line_sources.items():
            if event.role == role_name:
                insertion = min(value for value in (number, *directives) if value is not None) - 1
                break
        else:
            raise ValueError('Place the cursor on a spoken line of that role.')

    def separator(raw):
        return raw[len(raw.splitlines()[0]):]

    # Preserve the physical line boundaries already used by the parser.
    # Prefer the preceding line, then the following line, then any existing
    # separator; only invent LF if the entire source has none.
    preceding = separator(lines[insertion - 1]) if insertion else ''
    following = separator(lines[insertion]) if insertion < len(lines) else ''
    ending = preceding or following or next((sep for raw in lines if (sep := separator(raw))), '\n')
    name = shlex.quote(role_name)
    prefix = f'[role {name}]{ending}' if not declared and role_name != 'Narrator' else ''
    parameters = ''.join(f' {key}={value!r}' for key, value in effect.parameters)
    directive = f'{prefix}[effect {name} {effect.kind}{parameters}]{ending}'
    if insertion and not preceding:
        lines[insertion - 1] += ending
    lines.insert(insertion, directive)
    result = ''.join(lines)
    # Keep the same parser and all its per-role/resource/ordering validation.
    parse_script(result, voice=voice, language=language)
    return result


def plan_narration(text, *, title='Narration', voice='sapi5:default', language='en'):
    """Plan literal reading without interpreting any source text as commands.

    Form-feed represents a source segment boundary only. The exact source string,
    including every separator, is retained; each text chunk carries checked
    code-point offsets into it. Empty source segments remain explicit scenes and
    receive one silent output frame because WAV files cannot contain zero
    accepted audio frames. No punctuation, role label, heading or bracketed
    passage is removed or turned into a production instruction.
    """
    from .models import text as validate_text
    source = validate_text(text, 'Narration text', 16 * 1024 * 1024, allow_formfeed=True)
    if source.count('\f') >= 100000:
        raise ValueError('The narration contains too many source segments; split it into separate projects.')
    role = Role('Narrator', voice=voice, language=language)
    scenes, offset = [], 0
    for page_number, page in enumerate(source.split('\f'), 1):
        events, position = [], offset
        # Empty/whitespace chunks remain source-bound data. The renderer emits
        # silence without asking a speech engine to interpret an empty request.
        for part_number, part in enumerate(speech_segments(page) or ('',), 1):
            end = position + len(part)
            events.append(Line(f'segment-{page_number:06d}-text-{part_number:06d}',
                role.name, part, literal=True, source_start=position, source_end=end))
            position = end
        scenes.append(Scene(f'segment-{page_number:06d}', f'Source segment {page_number}', tuple(events)))
        offset += len(page) + 1
    return ProductionPlan(title, source, (role,), tuple(scenes), input_kind='narration')


def _read_json(path, limit=16 * 1024 ** 2, *, _content=None):
    if _content is None:
        return read_json(path, limit=limit)
    if type(limit) is not int or limit < 1 or type(_content) is not bytes or len(_content) > limit:
        raise ValueError('Invalid production JSON content allowance.')
    return decode_json_bytes(_content)


MAX_PLAN_JSON_BYTES = 16 * 1024 ** 2


def save_plan(plan, path):
    if not isinstance(plan, ProductionPlan):
        raise ValueError('Expected a validated production plan.')
    atomic_json(path, plan.to_dict(), limit=MAX_PLAN_JSON_BYTES)


def load_plan(path):
    return ProductionPlan.from_dict(_read_json(path, limit=MAX_PLAN_JSON_BYTES))


def _rounded_milliseconds(frames, rate):
    whole, remainder = divmod(frames * 1000, rate)
    # Exact integer round-to-nearest, ties-to-even (the previous round rule).
    return whole + int(2 * remainder > rate or (2 * remainder == rate and whole % 2 == 1))


def _timestamp_ms(ms, *, srt=False):
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}{"," if srt else "."}{ms:03}'


def _timestamp(frames, rate, *, srt=False):
    return _timestamp_ms(_rounded_milliseconds(frames, rate), srt=srt)


def _srt_interval(start_frame, end_frame, rate):
    """Keep every positive measured interval visible on the millisecond grid."""
    if (type(start_frame) is not int or type(end_frame) is not int or type(rate) is not int
            or rate <= 0 or start_frame < 0 or end_frame <= start_frame):
        raise ValueError('Subtitle requires a positive measured frame interval and sample rate.')
    start = _rounded_milliseconds(start_frame, rate)
    end = _rounded_milliseconds(end_frame, rate)
    if start == end:
        # SRT cannot represent every PCM boundary. Only widen a collapsed cue,
        # outward by less than one millisecond at either end. Adjacent very
        # short cues can overlap; do not move the canonical frame timeline.
        start = start_frame * 1000 // rate
        end = (end_frame * 1000 + rate - 1) // rate
    return f'{_timestamp_ms(start, srt=True)} --> {_timestamp_ms(end, srt=True)}'


def _subtitle_timing_revision(plan, *, cancelled=lambda: False):
    # Duration is not known before synthesis (and takes may be arbitrarily
    # short). Invalidate only completed speech exports, not audio chunk keys.
    for scene in plan.scenes:
        check_cancelled(cancelled)
        for event in scene.events:
            check_cancelled(cancelled)
            if isinstance(event, Line):
                return 1
    check_cancelled(cancelled)
    return None


def _srt_payload(role, text):
    # SRT payload is a display derivative. Physical line breaks in literal
    # source text can otherwise become new subtitle headers. The timeline
    # retains the exact original role, text and code-point offsets.
    return ' '.join((role + ': ' + text).splitlines())


def _srt_document(subtitles, rate, *, cancelled=lambda: False):
    srt = []
    for index, item in enumerate(subtitles, 1):
        check_cancelled(cancelled)
        srt.extend([str(index), _srt_interval(item['start_frame'], item['end_frame'], rate),
                    _srt_payload(item['role'], item['text']), ''])
    check_cancelled(cancelled)
    return '\n'.join(srt)


def _subtitle_chunks(subtitles, rate, format, *, cancelled=lambda: False):
    """Measured line derivatives; never infer word or phoneme timing.

    WebVTT shares SRT's positive, bounded millisecond intervals. Basic LRC
    carries only starts, rounded down to centiseconds. LRC has no portable
    text escape, so square/angle brackets become their fullwidth counterparts
    in that display derivative. Exact role/text/frame data stays in timeline.json.
    """
    if format not in ('vtt', 'lrc'):
        raise ValueError('Choose WebVTT or measured-line LRC.')
    check_cancelled(cancelled)
    yield 'WEBVTT\n\n' if format == 'vtt' else '[re:Resonance measured line starts]\n'
    prior = -1
    for index, item in enumerate(subtitles, 1):
        check_cancelled(cancelled)
        start, end = item['start_frame'], item['end_frame']
        # Also validate LRC's unrepresented end and the shared source order.
        interval = _srt_interval(start, end, rate)
        if start < prior:
            raise ValueError('Measured subtitle lines must be in chronological order.')
        prior = start
        payload = _srt_payload(item['role'], item['text'])
        if format == 'vtt':
            # Source markup/timestamp tokens are literal display text.
            yield f'{index}\n{interval.replace(",", ".")}\n{escape(payload, quote=False)}\n\n'
        else:
            centiseconds = start * 100 // rate
            minutes, rest = divmod(centiseconds, 6000)
            seconds, fraction = divmod(rest, 100)
            payload = payload.translate(str.maketrans('[]<>', '［］＜＞'))
            yield f'[{minutes:02d}:{seconds:02d}.{fraction:02d}]{payload}\n'
    check_cancelled(cancelled)


def _write_subtitle_new(path, subtitles, rate, format, *, cancelled, reserve):
    """Admit exact bytes before creation; hold at most one bounded cue at a time."""
    total = 0
    admitted = hashlib.sha256()
    for chunk in _subtitle_chunks(subtitles, rate, format, cancelled=cancelled):
        encoded = chunk.encode('utf-8')
        total += len(encoded)
        if total > MAX_SUBTITLE_BYTES:
            raise ValueError('The subtitle derivative exceeds its 128 MiB byte allowance.')
        admitted.update(encoded)
    check_cancelled(cancelled)
    reserve(total)
    check_cancelled(cancelled)
    written = 0
    observed = hashlib.sha256()
    with Path(path).open('xb') as stream:
        for chunk in _subtitle_chunks(subtitles, rate, format, cancelled=cancelled):
            encoded = chunk.encode('utf-8')
            written += len(encoded)
            if written > total:
                raise RuntimeError('The measured subtitle derivative changed during publication.')
            observed.update(encoded)
            stream.write(encoded)
        if written != total or observed.digest() != admitted.digest():
            raise RuntimeError('The measured subtitle derivative changed during publication.')
        check_cancelled(cancelled)
        stream.flush()
        os.fsync(stream.fileno())
    check_cancelled(cancelled)


def subtitle_artifact_names(result):
    """Retain historical SRT receipts; require both new files when versioned."""
    if 'subtitle_formats_revision' not in result:
        return ('subtitles.srt',)
    revision = result['subtitle_formats_revision']
    if type(revision) is not int or revision != SUBTITLE_FORMATS_REVISION:
        raise ValueError('Unsupported completed subtitle format revision.')
    return ('subtitles.srt', 'subtitles.vtt', 'subtitles.lrc')


def _subtitle_run_revision(plan, *, cancelled=lambda: False):
    # Only invalidate completed exports whose serialized payload changes.
    # Audio cache keys and ordinary single-line export identities stay intact.
    for scene in plan.scenes:
        check_cancelled(cancelled)
        for event in scene.events:
            check_cancelled(cancelled)
            if isinstance(event, Line) and _srt_payload(event.role, event.text) != event.role + ': ' + event.text:
                return 1
    check_cancelled(cancelled)
    return None


def speech_segments(value, maximum=DEFAULT_SPEECH_SEGMENT_LIMIT):
    """Bound requests at sentence/word boundaries without dropping a character.

    Splitting is an execution detail. The source and line-level subtitle retain
    the full exact string; this is not a paraphrasing or punctuation model.
    """
    if not isinstance(value, str) or type(maximum) is not int or maximum < 1:
        raise ValueError('Invalid speech segment limit or text.')
    pieces, start = [], 0
    while start < len(value):
        end = min(len(value), start + maximum)
        if end < len(value):
            lower = start + maximum // 2
            stops = [value.rfind(marker, lower, end) for marker in ('. ', '! ', '? ', '\n', ' ', '\t')]
            boundary = max(stops)
            if boundary >= lower:
                end = boundary + 1
        # Do not detach stress marks or other combining marks from the base
        # character at a forced engine boundary. Keep the hard length limit.
        if end < len(value) and unicodedata.category(value[end]).startswith('M'):
            while end > start and unicodedata.category(value[end]).startswith('M'):
                end -= 1
            if end == start:
                raise ValueError('A combined character exceeds the speech segment limit.')
        # Treat CRLF as one physical line break. Moving the boundary left
        # keeps exact source offsets and does not exceed the engine limit.
        if end < len(value) and value[end - 1:end + 1] == '\r\n':
            end -= 1
            if end == start:
                raise ValueError('A CRLF line break exceeds the speech segment limit.')
        pieces.append(value[start:end])
        start = end
    return tuple(pieces)


def _speech_segment_revision(plan, segment_limits, *, cancelled):
    """Version completed output only; speech chunks remain keyed by exact text."""
    revision = None
    for scene in plan.scenes:
        check_cancelled(cancelled)
        for event in scene.events:
            check_cancelled(cancelled)
            if (isinstance(event, Line) and event.selected_take is None
                    and len(event.text) > segment_limits.get(event.role, DEFAULT_SPEECH_SEGMENT_LIMIT)):
                if '\r\n' in event.text:
                    revision = 2
                elif revision is None:
                    revision = 1
    check_cancelled(cancelled)
    return revision


def _metadata_title(value):
    # FFmetadata is a display derivative. The typed plan and timeline retain
    # the exact title. Treat CRLF/CR as line breaks, not deleted characters.
    value = str(value).replace('\r\n', '\n').replace('\r', '\n')
    # FFmpeg's ffmetadata demuxer treats a terminal backslash as a line
    # continuation even when doubled. An ASCII-space terminator prevents
    # the following [CHAPTER] header from being swallowed.
    return value + ' ' if value.endswith('\\') else value


def _metadata_escape(value):
    return _metadata_title(value).replace('\\', '\\\\').replace('\n', '\\\n').replace('=', '\\=').replace(';', '\\;').replace('#', '\\#')


def _chapter_metadata_revision(plan, *, cancelled=lambda: False):
    # Only affected exports receive a new completed-run identity. Keep their
    # previous files and the existing audio chunk keys unchanged.
    check_cancelled(cancelled)
    if plan.output_format == 'mp3':
        # Every historical chaptered MP3 may have an invalid ID3v2.4 table.
        # Re-encode the listening copy from the existing PCM chunk cache.
        return 2
    if _metadata_title(plan.title) != plan.title.replace('\r', ''):
        return 1
    for scene in plan.scenes:
        check_cancelled(cancelled)
        if _metadata_title(scene.title) != scene.title.replace('\r', ''):
            return 1
    check_cancelled(cancelled)
    return None


def _chapter_metadata_document(title, chapters, rate, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    metadata = [';FFMETADATA1', 'title=' + _metadata_escape(title)]
    for chapter in chapters:
        check_cancelled(cancelled)
        metadata += ['[CHAPTER]', f'TIMEBASE=1/{rate}',
            f"START={chapter['start_frame']}", f"END={chapter['end_frame']}", 'title=' + _metadata_escape(chapter['title'])]
    check_cancelled(cancelled)
    return '\n'.join(metadata) + '\n'


def _validate_chaptered_export(plan):
    # The current FFmpeg MP3 muxer writes one flat CTOC whose child count is
    # one byte. Preserve larger editable projects; reject only this export.
    if plan.output_format == 'mp3' and len(plan.scenes) > 255:
        raise ValueError('Chaptered MP3 supports at most 255 chapters per file. '
                         'Choose M4B or WAV, or split the project into parts.')


def _write_text_new(path, value):
    # Caller writes only inside its private stage. Final directory is published last.
    with Path(path).open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


class _ConflictingPlanReceipt(ValueError):
    """A completed production names a different plan and must remain untouched."""


def _verified_output(directory, run_key, cancelled, *, plan, book_source=None,
                     reject_conflicting_plan=False, content_cancelled=None):
    # Stop takes precedence over an ordinary invalid/missing completion receipt.
    # In particular, do not treat a cancelled check as permission to quarantine.
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    check_cancelled(cancelled)
    result = _inspect_verified_output(directory, run_key, cancelled, plan=plan,
        book_source=book_source, reject_conflicting_plan=reject_conflicting_plan,
        content_cancelled=content_cancelled)
    check_cancelled(cancelled if result is None else content_cancelled)
    return result


def _verify_output_snapshots(snapshots, *, cancelled=lambda: False, content_cancelled=None):
    # Timestamps can coincide after an in-place write. Re-read the admitted
    # bytes and EOF against the original digest, using one reader and at most
    # 1 MiB per read. Every freshness pass therefore costs one full read per
    # artifact; it does not retain one descriptor per chapter.
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    # Legacy observers may write files. Complete them before reading any final
    # bytes; only an explicit pure query or direct Event.is_set runs below.
    for _ in snapshots:
        check_cancelled(cancelled)
    check_cancelled(cancelled)
    for path, identity, native_time, checksum in snapshots:
        check_cancelled(content_cancelled)
        with verified_reader(path, expected_identity=identity) as stream:
            if (stream_change_time(stream) != native_time
                    or _sha256_stream(stream, identity[2], cancelled=content_cancelled) != checksum):
                raise RuntimeError('A completed production artifact changed during verification.')
    check_cancelled(content_cancelled)


def _stem_inventory_matches(plan, result, cancelled):
    """The receipt cannot decide which tracks the reviewed plan requested."""
    roles, tracks = set(), set()
    sound = music = False
    if plan.export_stems:
        for scene in plan.scenes:
            check_cancelled(cancelled)
            music = music or scene.music is not None
            for event in scene.events:
                check_cancelled(cancelled)
                if isinstance(event, Line):
                    roles.add(event.role)
                elif isinstance(event, Sound):
                    sound = True
            for clip in scene.clips:
                check_cancelled(cancelled)
                tracks.add(clip.track)
    count = len(roles) + len(tracks) + int(sound) + int(music)
    expected = [f'stem-{index:03d}.wav' for index in range(1, count + 1)]
    stems = result.get('stem_names')
    if stems != expected:
        return False
    # Historical receipts may lack labels, but a present label map must
    # identify each stem exactly once and never silently duplicate a track.
    if 'stem_labels' in result:
        labels = result['stem_labels']
        if (not isinstance(labels, dict) or set(labels) != set(expected)
                or any(not isinstance(label, str) or not label.strip() for label in labels.values())
                or len(set(labels.values())) != count):
            return False
    # Current production receipts carry source and plan identity. Their labels
    # are not arbitrary display strings: file order and track ownership come
    # from the typed plan. Keep historical receipts without provenance
    # compatible with the older count/one-to-one contract.
    if 'plan_sha256' in result or 'source_sha256' in result:
        if result.get('stem_labels') != _expected_stem_label_map(plan, roles, cancelled):
            return False
    channels = _expected_stem_channel_map(plan, roles, cancelled)
    if 'stem_channels' in result:
        actual = result['stem_channels']
        if (type(actual) is not dict or any(type(value) is not int for value in actual.values())
                or actual != channels):
            return False
    elif 1 in channels.values():
        return False
    return True


def _expected_stem_label_map(plan, used_roles, cancelled):
    """Project the first-appearance export order without trusting a receipt."""
    if not plan.export_stems:
        return {}
    role_names = [role.name for role in plan.roles if role.name in used_roles]
    sound, music = _auxiliary_stem_labels(role_names)
    ordered = {}
    for scene in plan.scenes:
        check_cancelled(cancelled)
        scene_labels = dict.fromkeys(role_names)
        has_sound = False
        for event in scene.events:
            check_cancelled(cancelled)
            has_sound = has_sound or isinstance(event, Sound)
        if has_sound:
            scene_labels[sound] = None
        if scene.music is not None:
            scene_labels[music] = None
        tracks = set()
        for clip in scene.clips:
            check_cancelled(cancelled)
            tracks.add(clip.track)
        for track in ('sfx', 'ambience', 'music', 'microphone'):
            if track in tracks:
                label = 'Clip track: ' + track
                while label in scene_labels:
                    label = 'Clips / ' + label
                scene_labels[label] = None
        ordered.update(scene_labels)
    suffix = ' (pre-master)' if plan.render_schema_version >= 3 else ''
    check_cancelled(cancelled)
    return {f'stem-{index:03d}.wav': label + suffix
            for index, label in enumerate(ordered, 1)}


def _expected_stem_channel_map(plan, used_roles, cancelled):
    """Derive channel counts from the typed plan, never the completion receipt."""
    suffix = ' (pre-master)' if plan.render_schema_version >= 3 else ''
    mono = {role.name + suffix for role in plan.roles
            if role.name in used_roles and role.stem_layout == 'mono'}
    return {name: 1 if label in mono else 2 for name, label in
            _expected_stem_label_map(plan, used_roles, cancelled).items()}


def _fluid_midi_publication_names(plan, cancelled):
    """FluidSynth produces a deterministic original SMF alongside its PCM."""
    names = set()
    for index, scene in enumerate(plan.scenes, 1):
        check_cancelled(cancelled)
        cue = getattr(scene, 'music', None)
        if cue is not None and cue.engine == 'fluidsynth':
            names.update((f'music-{index:06d}.mid', f'music-{index:06d}.music.json'))
    return names


def _measure_master_snapshot(master, *, ffmpeg, cancelled):
    """Retain one master identity across both meters and the sealed hash."""
    check_cancelled(cancelled)
    with verified_reader(master) as stream:
        identity = file_identity(os.fstat(stream.fileno()))
        native_time = stream_change_time(stream)
        measurements = audio.measure_peak(master, cancelled=cancelled)
        check_cancelled(cancelled)
        measurements.update(audio.measure_loudness(master, ffmpeg=ffmpeg, cancelled=cancelled))
        check_cancelled(cancelled)
        checksum = sha256_file(master, cancelled=cancelled, expected_identity=identity,
                               expected_change_time=native_time)
        check_cancelled(cancelled)
    return measurements, (master, identity, native_time, checksum)


def _master_measurements_match(report, frames, rate):
    """Check the typed PCM16 and loudness contract of a hash-bound receipt."""
    if not isinstance(report, dict):
        return False

    def finite(value):
        try:
            return type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            return False

    if any(type(report.get(key)) is not int or report[key] != value
           for key, value in (('frames', frames), ('sample_rate', rate), ('channels', 2))):
        return False
    duration = report.get('duration_seconds')
    if not finite(duration) or duration != frames / rate:
        return False
    peak = report.get('peak')
    if not finite(peak) or not 0 <= peak <= 1:
        return False
    # The actual PCM16 peak is an integer magnitude divided by 32768.
    magnitude = peak * 32768
    if magnitude != int(magnitude) or report.get('clipped') is not (magnitude >= 32767):
        return False
    # A clipped PCM master cannot be a successfully published production.
    if report['clipped']:
        return False
    for key in ('integrated_lufs', 'true_peak_dbfs'):
        if key not in report or (report[key] is not None and not finite(report[key])):
            return False
    spread = report.get('loudness_range_lu')
    if not finite(spread) or spread < 0:
        return False
    method = report.get('measurement')
    return (method == 'FFmpeg loudnorm input measurements'
            or (0 < frames < rate and report['true_peak_dbfs'] is not None
                and method == 'FFmpeg loudnorm input measurements; true peak only uses zero padding to one second'))


def _require_measured_master(snapshot, output_snapshots):
    if snapshot not in output_snapshots:
        raise RuntimeError('The PCM master changed after its audio measurements.')


def _collect_output_records(directory, *, cancelled):
    files, snapshots = [], []
    for path in sorted(directory.iterdir()):
        check_cancelled(cancelled)
        with verified_reader(path) as stream:
            info = os.fstat(stream.fileno())
            identity = file_identity(info)
            native_time = stream_change_time(stream)
            checksum = sha256_file(path, cancelled=cancelled, expected_identity=identity)
            check_cancelled(cancelled)
            files.append({'name': path.name, 'size': info.st_size, 'sha256': checksum})
            snapshots.append((path, identity, native_time, checksum))
    return files, snapshots


def _write_output_receipt(marker, result, *, cancelled):
    check_cancelled(cancelled)
    expected = hashlib.sha256(_json_bytes(result)).hexdigest()
    atomic_json(marker, result)
    check_cancelled(cancelled)
    with verified_reader(marker) as stream:
        identity = file_identity(os.fstat(stream.fileno()))
        native_time = stream_change_time(stream)
        if sha256_file(marker, cancelled=cancelled, expected_identity=identity) != expected:
            raise RuntimeError('The production completion receipt changed during publication.')
        check_cancelled(cancelled)
        return marker, identity, native_time, expected


def _publish_verified_output(staged_output, output_dir, snapshots, *, cancelled, source_guard,
                             input_guard=lambda: None, content_cancelled=None):
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    expected_names = {path.name for path, _, _, _ in snapshots}

    def publication_guard():
        if cancelled():
            return True
        source_guard()
        if cancelled():
            return True
        directory_identity = file_identity(staged_output.lstat())
        remaining = set(expected_names)
        with os.scandir(staged_output) as entries:
            for entry in entries:
                check_cancelled(cancelled)
                if entry.name not in remaining:
                    raise RuntimeError('The staged production artifact inventory changed during publication.')
                remaining.remove(entry.name)
        if remaining:
            raise RuntimeError('The staged production artifact inventory changed during publication.')
        recheck_inputs = input_guard()
        _verify_output_snapshots(snapshots, cancelled=cancelled, content_cancelled=content_cancelled)
        check_cancelled(cancelled)
        if recheck_inputs is not None:
            recheck_inputs()
        check_cancelled(cancelled)
        if file_identity(staged_output.lstat()) != directory_identity:
            raise RuntimeError('The staged production artifact inventory changed during publication.')
        if cancelled():
            return True
        # Source/input checks and the final observer above may alter earlier
        # outputs. Finish both sets again with pure Stop only. This adds one
        # bounded content read per snapshot on each native publication guard.
        _verify_output_snapshots(snapshots, cancelled=content_cancelled,
                                 content_cancelled=content_cancelled)
        if recheck_inputs is not None:
            recheck_inputs(_observe=False)
        if file_identity(staged_output.lstat()) != directory_identity:
            raise RuntimeError('The staged production artifact inventory changed during publication.')
        return bool(content_cancelled())

    publish_noreplace(staged_output, output_dir, cancelled=publication_guard)


def _inspect_verified_output(directory, run_key, cancelled, *, plan, book_source=None,
                             reject_conflicting_plan=False, content_cancelled=None):
    marker = directory / 'complete.json'
    if not marker.exists():
        return None
    try:
        check_cancelled(cancelled)
        # A completion receipt binds the entire set, not just independently
        # valid files. Keep bounded snapshots rather than one open descriptor
        # per chapter (a plan may contain up to 100,000 chapters).
        with verified_reader(marker) as stream:
            identity = file_identity(os.fstat(stream.fileno()))
            native_time = stream_change_time(stream)
            # Decode and hash the same bounded strict JSON snapshot. A later
            # stream read cannot authorize bytes different from this result.
            content = read_json_bytes(marker, limit=16 * 1024**2)
            result = _read_json(marker, _content=content)
            check_cancelled(cancelled)
            checksum = hashlib.sha256(content).hexdigest()
            del content
            snapshots = [(marker, identity, native_time, checksum)]
        if (not isinstance(result, dict) or type(result.get('schema_version')) is not int
                or result['schema_version'] != 1 or result.get('run_key') != run_key
                or result.get('status') != 'complete'):
            return None
        # Historical receipts may omit provenance. A present identity must
        # agree with the reviewed plan, not merely with the receipt's run key.
        if 'plan_sha256' in result and result['plan_sha256'] != digest(plan.to_dict()):
            if reject_conflicting_plan:
                check_cancelled(cancelled)
                _verify_output_snapshots(snapshots, cancelled=cancelled, content_cancelled=content_cancelled)
                check_cancelled(cancelled)
                raise _ConflictingPlanReceipt(
                    'The completed production has a different typed-plan receipt.')
            return None
        if (('source_sha256' in result and result['source_sha256'] != plan.source_sha256)
                or ('input_kind' in result and result['input_kind'] != plan.input_kind)):
            return None
        expected_output = 'master.' + plan.output_format
        if result.get('output_name') != expected_output:
            return None
        frames = result.get('frames')
        duration = result.get('duration_seconds')
        if (type(frames) is not int or frames < 0 or type(result.get('sample_rate')) is not int
                or result['sample_rate'] != plan.sample_rate or type(duration) not in (int, float)
                or duration != frames / plan.sample_rate):
            return None
        stems = result.get('stem_names')
        records = result.get('files')
        if (not isinstance(stems, list) or not isinstance(records, list)
                or not _stem_inventory_matches(plan, result, cancelled)):
            return None
        required = {expected_output, 'master.wav', 'timeline.json', 'chapters.ffmeta',
                    *subtitle_artifact_names(result), *stems}
        for index in range(1, len(plan.scenes) + 1):
            check_cancelled(cancelled)
            required.add(f'chapter-{index:06d}.wav')
        required.update(_fluid_midi_publication_names(plan, cancelled))
        names = set()
        for record in records:
            check_cancelled(cancelled)
            if not isinstance(record, dict):
                return None
            name, size, checksum = record.get('name'), record.get('size'), record.get('sha256')
            if (not isinstance(name, str) or not name or Path(name).name != name or name in ('.', '..')
                    or any(char in name for char in ('/', '\\', ':', '\x00')) or name in names
                    or type(size) is not int or size < 0 or not isinstance(checksum, str)
                    or len(checksum) != 64 or any(char not in '0123456789abcdef' for char in checksum)):
                return None
            names.add(name)
        if (not required.issubset(names)
                or set(stems) != {name for name in names if name.startswith('stem-') and name.endswith('.wav')}):
            return None
        # A book export carries one additional, caller-bound provenance file.
        # Do not relax ordinary render inventories or allow receipt collisions.
        if book_source is not None:
            companion = directory / 'book-source.json'
            if type(book_source) is not dict or companion.name in names:
                return None
            with verified_reader(companion) as stream:
                identity = file_identity(os.fstat(stream.fileno()))
                native_time = stream_change_time(stream)
                content = read_json_bytes(companion, limit=4 * 1024**2)
                if canonical(_read_json(companion, limit=4 * 1024**2, _content=content)) != canonical(book_source):
                    return None
                check_cancelled(cancelled)
                checksum = hashlib.sha256(content).hexdigest()
                del content
                snapshots.append((companion, identity, native_time, checksum))
            check_cancelled(cancelled)
        for record in records:
            check_cancelled(cancelled)
            path = directory / record['name']
            with verified_reader(path) as stream:
                info = os.fstat(stream.fileno())
                identity = file_identity(info)
                native_time = stream_change_time(stream)
                if (info.st_size != record['size'] or sha256_file(
                        path, cancelled=cancelled, expected_identity=identity) != record['sha256']):
                    return None
                snapshots.append((path, identity, native_time, record['sha256']))
        # Historical completions predate the master measurement digest. When
        # present, it must agree with the exact master bytes verified above.
        if 'measurement_sha256' in result and (
                result.get('measurement_artifact') != 'master.wav'
                or result['measurement_sha256'] != next(
                    row['sha256'] for row in records if row['name'] == 'master.wav')
                or not _master_measurements_match(result.get('measurements'), frames, plan.sample_rate)):
            return None
        if expected_output != 'master.wav' and (
                result.get('measurement_artifact') != 'master.wav' or not encoded_measurement_matches(
                    result.get('encoded_measurements'), expected_output, records)
                or not peak_guard_matches(result.get('encoded_peak_guard'), result.get('encoded_measurements'))):
            return None
        check_cancelled(cancelled)
        # Geometry reads belong inside the same verified file-set snapshot.
        if not _completed_stem_geometry_matches(directory, result, plan.sample_rate, cancelled=cancelled):
            return None
        check_cancelled(cancelled)
        if not retained_markers_match(directory, plan, result, cancelled):
            return None
        check_cancelled(cancelled)
        # A previously hashed file or the receipt may have changed while a
        # later artifact was being inspected.
        # Check the exact directory inventory before the final file snapshots
        # so enumeration cannot reopen a post-verification write window.
        # Retain directory identity across that scan and the final snapshots.
        directory_identity = file_identity(directory.lstat())
        remaining = names | {marker.name}
        if book_source is not None:
            remaining.add('book-source.json')
        with os.scandir(directory) as entries:
            for entry in entries:
                check_cancelled(cancelled)
                if entry.name not in remaining:
                    return None
                remaining.remove(entry.name)
        check_cancelled(cancelled)
        if remaining:
            return None
        check_cancelled(cancelled)
        _verify_output_snapshots(snapshots, cancelled=cancelled, content_cancelled=content_cancelled)
        check_cancelled(content_cancelled)
        if file_identity(directory.lstat()) != directory_identity:
            return None
        return result
    except (InterruptedError, TimeoutError, _ConflictingPlanReceipt):
        # A deadline is not evidence that an otherwise retained export is corrupt.
        raise
    except (OSError, ValueError, KeyError, TypeError, OverflowError, json.JSONDecodeError):
        return None


def _export_stems(scene_stems, scene_audio, staged_output, *, quiet, sample_rate,
                  pre_master=False, cancelled=lambda: False, mono_roles=(), ffmpeg=None):
    """Keep every exported track aligned; only explicitly selected roles fold down."""
    check_cancelled(cancelled)
    if len(scene_stems) != len(scene_audio):
        raise RuntimeError('Stem inventory does not match the measured chapters.')
    all_stems = {}
    total_frames = 0
    for stems, (_, scene_info) in zip(scene_stems, scene_audio):
        check_cancelled(cancelled)
        frames = scene_info['frames']
        if (scene_info['sample_rate'], scene_info['channels']) != (sample_rate, 2):
            raise RuntimeError('Chapter geometry does not match the production format.')
        total_frames += frames
        for name, (_, info) in stems.items():
            check_cancelled(cancelled)
            if (info['frames'], info['sample_rate'], info['channels']) != (frames, sample_rate, 2):
                raise RuntimeError('A stem does not match its measured chapter geometry.')
            all_stems[name] = None
    stem_names, stem_labels = [], {}
    for index, name in enumerate(all_stems, 1):
        check_cancelled(cancelled)
        parts = []
        for stems, (_, scene_info) in zip(scene_stems, scene_audio):
            check_cancelled(cancelled)
            path, info = stems[name] if name in stems else quiet(scene_info['frames'])
            check_cancelled(cancelled)
            if (info['frames'], info['sample_rate'], info['channels']) != (scene_info['frames'], sample_rate, 2):
                raise RuntimeError('A stem part does not match its measured chapter geometry.')
            parts.append(path)
        filename = f'stem-{index:03d}.wav'
        output = staged_output / filename
        check_cancelled(cancelled)
        channels = 1 if name in mono_roles else 2
        if channels == 1:
            # Keep stereo master, scene cache and panned role chunks unchanged.
            with tempfile.TemporaryDirectory(prefix='.mono-stem-', dir=staged_output) as temp:
                stereo = Path(temp) / 'stereo.wav'
                audio.concatenate(parts, stereo, cancelled=cancelled)
                audio.downmix_stereo_stem(stereo, output, ffmpeg=ffmpeg, cancelled=cancelled)
        else:
            audio.concatenate(parts, output, cancelled=cancelled)
        check_cancelled(cancelled)
        measured = audio.wav_info(output)
        check_cancelled(cancelled)
        if (measured.frames, measured.rate, measured.channels) != (total_frames, sample_rate, channels):
            raise RuntimeError('The assembled stem does not match the master geometry.')
        stem_names.append(filename)
        stem_labels[filename] = name + (' (pre-master)' if pre_master else '')
    check_cancelled(cancelled)
    return stem_names, stem_labels


def _completed_stem_geometry_matches(directory, result, sample_rate, *, cancelled):
    """Recheck WAV geometry after the existing complete-receipt hash checks."""
    check_cancelled(cancelled)
    frames = result.get('frames')
    if type(frames) is not int or frames <= 0 or result.get('sample_rate') != sample_rate:
        return False
    channels = result.get('stem_channels', {name: 2 for name in result['stem_names']})
    if (type(channels) is not dict or set(channels) != set(result['stem_names'])
            or any(type(value) is not int or value not in (1, 2) for value in channels.values())):
        return False
    for name in ('master.wav', *result['stem_names']):
        check_cancelled(cancelled)
        try:
            info = audio.wav_info(directory / name)
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, ValueError):
            check_cancelled(cancelled)
            return False
        check_cancelled(cancelled)
        if (info.frames, info.rate, info.channels) != (frames, sample_rate, channels.get(name, 2)):
            return False
    return True


def _public_result(result, directory):
    return {**result, 'output': str(directory / result['output_name']),
            'manifest': str(directory / 'complete.json'),
            'subtitles': str(directory / 'subtitles.srt'),
            'subtitle_files': {Path(name).suffix[1:]: str(directory / name)
                               for name in subtitle_artifact_names(result)},
            'stems': [str(directory / name) for name in result['stem_names']]}


def _production_music_manifest(root, reference, engine_name, *, resolver, cancelled):
    from .model_manifest import LocalModelManifest
    from .music import _verify_music_manifest
    if resolver is None:
        location = checked_directory(root / 'models').joinpath(*reference.split('/'))
        model = LocalModelManifest.load(location, engine=engine_name)
    else:
        model = resolver(reference, engine_name, cancelled=cancelled)
        if not isinstance(model, LocalModelManifest) or model.engine != engine_name:
            raise ValueError('The selected music profile belongs to another engine.')
    _verify_music_manifest(model, cancelled)
    return model


def render_project(plan, project_dir, *, engine, ffmpeg, cancelled=lambda: False,
                   on_status=lambda message: None, music_manifest_resolver=None,
                   broker=None, operation_id=None, source_guard=None, pause_requested=None,
                   content_cancelled=None):
    """Render actual local audio and checkpoints; successful chunks survive errors.

    The desktop supplies its shared library broker. Standalone callers can pass
    their existing broker explicitly. No path is guessed as a library root.
    The saved broker production_seconds limit covers each complete render
    attempt, including preflight, admission, pause and publication checks.
    A later explicit resume starts a new attempt; completed checkpoints survive.
    Final content reads accept a pure ``content_cancelled`` query; an original
    Event.is_set is inferred before resource/budget wrappers hide its identity.
    Other legacy cancellation observers run before the final content fence.
    """
    started = _production_clock()
    if not isinstance(plan, ProductionPlan):
        raise ValueError('Expected a validated production plan.')
    if plan.synthesis_roles and not callable(getattr(engine, 'synthesize', None)):
        raise ValueError('Choose a configured local speech engine.')
    if source_guard is not None and not callable(source_guard):
        raise ValueError('Use an explicit callable source guard.')
    if pause_requested is not None and not callable(pause_requested):
        raise ValueError('Use an explicit callable production pause control.')
    source_guard = source_guard or (lambda: None)
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    if broker is not None:
        from ..operations import ResourceBroker
        if not isinstance(broker, ResourceBroker):
            raise TypeError('Use the shared typed local resource coordinator.')
        # Snapshot the user's whole-attempt allowance before preflight. It is
        # not renewed per segment, on admission, on pause or during export.
        seconds = broker.limits.production_seconds
        if seconds:
            deadline = started + seconds
            original_cancelled, original_content = cancelled, content_cancelled

            def expired():
                return _production_clock() >= deadline

            # The final content fence may poll only this pure clock and the
            # original pure Stop query, never the arbitrary observer.
            cancelled = lambda: expired() or original_cancelled()
            content_cancelled = lambda: expired() or original_content()
    check_cancelled(cancelled)
    _validate_chaptered_export(plan)
    check_cancelled(cancelled)
    source_guard()
    check_cancelled(cancelled)
    root = checked_directory(project_dir, create=True)
    check_cancelled(cancelled)
    with project_lock(root):
        check_cancelled(cancelled)
        if broker is None:
            return _render_locked(plan, root, engine=engine, ffmpeg=ffmpeg, cancelled=cancelled,
                                  on_status=on_status, music_manifest_resolver=music_manifest_resolver,
                                  source_guard=source_guard, pause_requested=pause_requested,
                                  content_cancelled=content_cancelled)
        from ..operations import ResourceBroker, ResourceCancelled, ResourceConflict
        from ..operations.admission import production_request
        if not isinstance(broker, ResourceBroker):
            raise TypeError('Use the shared typed local resource coordinator.')
        models, devices, sounds = {}, [], {}
        for scene in plan.scenes:
            check_cancelled(cancelled)
            cue = scene.music
            if cue is not None and cue.model_manifest is not None:
                key = (cue.model_manifest, cue.engine)
                if key not in models:
                    model = _production_music_manifest(root, *key,
                        resolver=music_manifest_resolver, cancelled=cancelled)
                    check_cancelled(cancelled)
                    models[key] = model.manifest_sha256
                    if cue.engine in ('musicgen', 'ace-step'):
                        devices.append(model.settings.get('device', 'cpu'))
            for event in (*scene.events, *scene.clips):
                check_cancelled(cancelled)
                name = event.selected_take if isinstance(event, Line) else getattr(event, 'asset', None)
                if name is not None and name not in sounds:
                    asset = checked_directory(root / 'assets') / name
                    check_cancelled(cancelled)
                    regular_file(asset)
                    check_cancelled(cancelled)
                    sounds[name] = audio.wav_info(asset).seconds
                    check_cancelled(cancelled)

        def admitted_music(reference, engine_name, *, cancelled):
            check_cancelled(cancelled)
            model = _production_music_manifest(root, reference, engine_name,
                resolver=music_manifest_resolver, cancelled=cancelled)
            check_cancelled(cancelled)
            if model.manifest_sha256 != models.get((reference, engine_name)):
                raise ResourceConflict('The music profile changed after resource admission. Review and run again.')
            return model

        check_cancelled(cancelled)
        request = production_request(plan, root, broker.limits,
                                     music_devices=devices, sound_seconds=sounds, cancelled=cancelled)
        check_cancelled(cancelled)
        identity = operation_id or 'studio:' + hashlib.sha256(str(root).encode('utf-8')).hexdigest()[:32]
        on_status('Waiting for shared local resources.')
        check_cancelled(cancelled)
        try:
            with broker.reserve(request, operation_id=identity, cancelled=cancelled, timeout=60) as lease:
                check_cancelled(lease.cancelled)
                # A replacement WAV can change the reservation while waiting.
                for name, duration in sounds.items():
                    check_cancelled(lease.cancelled)
                    asset = checked_directory(root / 'assets') / name
                    check_cancelled(lease.cancelled)
                    measured = audio.wav_info(asset).seconds
                    check_cancelled(lease.cancelled)
                    if measured != duration:
                        raise ResourceConflict('A selected sound changed while waiting for resources.')
                check_cancelled(lease.cancelled)
                return _render_locked(plan, root, engine=engine, ffmpeg=ffmpeg,
                    cancelled=lease.cancelled, on_status=on_status,
                    music_manifest_resolver=admitted_music, source_guard=source_guard,
                    pause_requested=pause_requested, resource_lease=lease,
                    content_cancelled=content_cancelled)
        except ResourceCancelled as exc:
            raise InterruptedError('Audio production stopped while waiting for shared resources.') from exc


def _dry_music_stem(core, music, output, *, ffmpeg, gain, cancelled):
    """Export the generated bed without speech placement or ducking."""
    from .clip_audio import mix_tracks
    return mix_tracks(core, (), output, ffmpeg=ffmpeg, music=music,
                      music_gain=gain, duck=False, cancelled=cancelled)


def _music_stem_cache_identity(plan):
    """Do not reuse completed exports made with mono voice placement."""
    if plan.export_stems and any(scene.music is not None for scene in plan.scenes):
        return {'music_stem_revision': 1}
    return {}


def _auxiliary_stem_labels(role_names):
    """Allocate stable non-dialogue labels once for the complete programme."""
    used = set(role_names)
    labels = []
    for label in ('Sound effects', 'Music (dry)'):
        while label in used:
            label = 'Auxiliary / ' + label
        used.add(label)
        labels.append(label)
    return tuple(labels)


def _render_role_usage(plan, *, cancelled):
    used_roles, synthesized_roles = set(), set()
    for scene in plan.scenes:
        check_cancelled(cancelled)
        for event in scene.events:
            check_cancelled(cancelled)
            if isinstance(event, Line):
                used_roles.add(event.role)
                if event.selected_take is None:
                    synthesized_roles.add(event.role)
    check_cancelled(cancelled)
    return used_roles, synthesized_roles


def _extended_voice_resample_run(plan, roles, *, cancelled):
    # Source geometry is only known after synthesis. Revisit completed runs
    # only if an actual line can use the newly admitted fixed-effect route.
    for scene in plan.scenes:
        check_cancelled(cancelled)
        for event in scene.events:
            check_cancelled(cancelled)
            if (isinstance(event, Line)
                    and (event.delivery is None or event.delivery.settings()[:2] == (1, 0))
                    and audio.extended_short_voice_resample_chain(roles[event.role].effects)):
                return True
    return False


def _render_input_inventory(plan, root, *, cancelled, selected_music_model):
    assets, asset_identities = {}, {}
    music_models, music_identities = {}, {}
    composer_identity = None
    for scene in plan.scenes:
        check_cancelled(cancelled)
        if scene.music is not None:
            if composer_identity is None:
                from . import music as local_music
                composer_identity = {'implementation_sha256': sha256_file(local_music.__file__, cancelled=cancelled),
                                     'version': local_music.COMPOSER_VERSION}
            if scene.music.model_manifest is not None and scene.music.model_manifest not in music_models:
                check_cancelled(cancelled)
                model = selected_music_model(scene.music.model_manifest, scene.music.engine)
                check_cancelled(cancelled)
                music_models[scene.music.model_manifest] = model
                music_identities[scene.music.model_manifest] = model.cache_identity()
                check_cancelled(cancelled)
            elif (scene.music.model_manifest is not None
                  and music_models[scene.music.model_manifest].engine != scene.music.engine):
                raise ValueError('A music manifest cannot be shared by different music engines.')
        for events in (scene.events, scene.clips):
            for event in events:
                check_cancelled(cancelled)
                name = event.selected_take if isinstance(event, Line) else getattr(event, 'asset', None)
                if name is not None and name not in assets:
                    asset = checked_directory(root / 'assets') / name
                    asset_identities[name] = file_identity(regular_file(asset))
                    check_cancelled(cancelled)
                    audio.wav_info(asset)
                    check_cancelled(cancelled)
                    assets[name] = sha256_file(asset, cancelled=cancelled, expected_identity=asset_identities[name])
    check_cancelled(cancelled)
    return assets, asset_identities, music_models, music_identities, composer_identity


def _verify_render_assets(root, assets, identities, *, cancelled, content_cancelled=None):
    """Retain input digests and re-read their admitted bytes on each recheck.

    Equal native timestamps cannot authorize a one-hash cache. Each recheck
    adds one full read per input, bounded by its original size plus one EOF
    byte, with cooperative Stop checks and at most one retained reader.
    """
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    check_cancelled(cancelled)
    snapshots = []
    if assets:
        folder = checked_directory(root / 'assets')
        for name, digest_value in assets.items():
            check_cancelled(cancelled)
            path, identity = folder / name, identities[name]
            # Hold the existing verified reader across hashing so the native
            # change-time stamp actually belongs to the validated input bytes.
            with verified_reader(path, expected_identity=identity) as stream:
                native_time = stream_change_time(stream)
                if sha256_file(path, cancelled=cancelled, expected_identity=identity) != digest_value:
                    raise RuntimeError('A retained audio input changed before publication. Restart the production.')
            snapshots.append((path, identity, native_time, digest_value))

    def recheck(*, _observe=True):
        # An earlier input can change while a later input or an output is
        # reviewed. Metadata remains a useful early refusal, while the retained
        # digest supplies content authority even when every timestamp matches.
        if _observe:
            for _ in snapshots:
                check_cancelled(cancelled)
            check_cancelled(cancelled)
        for path, identity, native_time, checksum in snapshots:
            check_cancelled(content_cancelled)
            with verified_reader(path, expected_identity=identity) as stream:
                if (stream_change_time(stream) != native_time
                        or _sha256_stream(stream, identity[2], cancelled=content_cancelled) != checksum):
                    raise RuntimeError('A retained audio input changed before publication. Restart the production.')
        check_cancelled(content_cancelled)

    return recheck


def _guard_render_budget(cache, requested_cancelled, *, clock=time.monotonic):
    """Poll cancellation on every call; space expensive scans after completion."""
    last_budget_check = None

    def guarded_cancelled():
        nonlocal last_budget_check
        if requested_cancelled():
            return True
        now = clock()
        if last_budget_check is None or now - last_budget_check >= 0.25:
            cache.reserve(0)
            # A large inventory may take longer than the polling interval.
            # Starting the interval before the scan caused every subsequent
            # PCM/hash cancellation callback to perform another full scan.
            last_budget_check = clock()
            return requested_cancelled()
        return False

    return guarded_cancelled


def _lease_content_query(lease, content_cancelled):
    """Poll an owned lease's existing state without its arbitrary observer."""
    from ..operations.broker import ResourceLease
    # Injected legacy leases keep their original observer/checkpoint protocol.
    # Only the known coordinator lease has these internal state guarantees.
    if type(lease) is not ResourceLease:
        return content_cancelled

    def stopped():
        return (bool(content_cancelled()) or lease._released
                or lease._pid != os.getpid() or lease._stopped
                or (lease._thermal_monitor is not None
                    and lease._thermal_monitor.fault() is not None)
                or (lease._timeout is not None
                    and time.monotonic() - lease._started >= lease._timeout))

    return stopped


def _render_locked(plan, root, *, engine, ffmpeg, cancelled, on_status, music_manifest_resolver=None,
                   source_guard=lambda: None, pause_requested=None, resource_lease=None,
                   content_cancelled=None):
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    # ResourceLease.cancelled invokes the arbitrary original observer. Preserve
    # its existing owned-state/deadline guards without that callback below.
    content_cancelled = _lease_content_query(resource_lease, content_cancelled)
    check_cancelled(cancelled)
    source_guard()
    cache = ChunkCache(root / 'cache', cancelled=cancelled, disk_budget_bytes=plan.disk_budget_bytes,
                       budget_root=root)
    cache.reserve(0)
    # Paused jobs poll the caller directly without rescanning the inventory.
    requested_cancelled = cancelled
    cancelled = _guard_render_budget(cache, requested_cancelled)
    roles = {role.name: role for role in plan.roles}
    identities, segment_limits = {}, {}
    used_roles, synthesized_roles = _render_role_usage(plan, cancelled=cancelled)
    role_names = [r.name for r in plan.roles if r.name in used_roles]
    sound_stem, music_stem = _auxiliary_stem_labels(role_names)
    for role in plan.roles:
        if role.name not in synthesized_roles:
            continue
        check_cancelled(cancelled)
        limit = speech_segment_limit(engine, role.voice, cancelled=cancelled)
        if limit is not None and limit < DEFAULT_SPEECH_SEGMENT_LIMIT:
            segment_limits[role.name] = limit
        identify = getattr(engine, 'cache_identity', None)
        # Unknown engines cannot reuse prior speech across process invocations.
        check_cancelled(cancelled)
        if callable(identify):
            try:
                inspect.signature(identify).bind(role.voice, cancelled=cancelled)
            except (TypeError, ValueError):
                identities[role.name] = identify(role.voice)
            else:
                identities[role.name] = identify(role.voice, cancelled=cancelled)
        else:
            identities[role.name] = {'unverified_engine_session': uuid.uuid4().hex}
        check_cancelled(cancelled)
    processor = audio.ffmpeg_identity(ffmpeg, cancelled=cancelled)

    def selected_music_model(reference, engine_name):
        return _production_music_manifest(root, reference, engine_name,
            resolver=music_manifest_resolver, cancelled=cancelled)

    assets, asset_identities, music_models, music_identities, composer_identity = _render_input_inventory(
        plan, root, cancelled=cancelled, selected_music_model=selected_music_model)

    asset_review = None

    def verify_assets():
        nonlocal asset_review
        if asset_review is None:
            asset_review = _verify_render_assets(root, assets, asset_identities, cancelled=cancelled,
                                                 content_cancelled=content_cancelled)
        asset_review()
        return asset_review

    run_settings = {'pipeline_version': PIPELINE_VERSION, 'plan': plan.to_dict(), 'engines': identities,
                      'processor': processor, 'assets': assets, 'music_models': music_identities,
                      'composer': composer_identity, 'mix_revision': audio.MIX_REVISION}
    # Old FluidSynth completions omitted the generated original MIDI companion.
    # Keep historical exports and unrelated engine identities intact.
    if _fluid_midi_publication_names(plan, cancelled):
        run_settings['fluidsynth_midi_publication_revision'] = 1
    # Old renders may have lost samples through nominally neutral atempo.
    # Only plans actually using such role effects need a new completion key.
    if any(audio.neutral_timing_effect(effect)
           for name in used_roles for effect in roles[name].effects):
        run_settings['neutral_timing_revision'] = 1
    run_settings.update(audio.loudness_cache_identity(effect for role in plan.roles for effect in role.effects))
    run_settings.update(audio.denoise_cache_identity(effect for role in plan.roles for effect in role.effects))
    # The source rate/length of synthesized speech is unknown until it exists.
    # Revisit completed runs with voice/sound events, while preserving raw
    # synthesis and unaffected processed-chunk keys.
    if any(isinstance(event, (Line, Sound)) for scene in plan.scenes for event in scene.events):
        run_settings['short_voice_resample_revision'] = audio.SHORT_VOICE_RESAMPLE_REVISION
    if _extended_voice_resample_run(plan, roles, cancelled=cancelled):
        run_settings['short_voice_resample_effect_revision'] = audio.SHORT_VOICE_RESAMPLE_EFFECT_REVISION
    # A changed segment boundary changes the produced speech, even when the
    # engine's own identity is unchanged. Keep old keys for default geometry.
    effective_limits = {
        event.role: segment_limits[event.role]
        for scene in plan.scenes for event in scene.events
        if isinstance(event, Line) and event.selected_take is None and event.role in segment_limits
        and len(event.text) > segment_limits[event.role]
    }
    if effective_limits:
        run_settings['speech_segment_limits'] = effective_limits
    # Revisit long synthesized lines under the current boundary-safe splitter.
    # Preserve short-line and selected-take completed identities.
    segment_revision = _speech_segment_revision(plan, segment_limits, cancelled=cancelled)
    if segment_revision is not None:
        run_settings['speech_segment_revision'] = segment_revision
    # Old completed exports with collided labels are not reusable. Individual
    # audio chunks retain their existing content-addressed recipe identities.
    if plan.export_stems and (sound_stem, music_stem) != ('Sound effects', 'Music (dry)'):
        run_settings['stem_routing_revision'] = 1
    if plan.render_schema_version >= 3:
        from .mastering import MASTER_REVISION
        run_settings['master_revision'] = MASTER_REVISION
    # A completed master must not bypass a newer clip DSP recipe. Keep the
    # legacy identity of clip-free renders and leave historical outputs intact.
    if any(scene.clips for scene in plan.scenes):
        from .clip_audio import CLIP_MIX_REVISION, positioned_music_mix_identity
        run_settings['clip_revision'] = CLIP_MIX_REVISION
        run_settings.update(positioned_music_mix_identity(
            any(scene.clips and scene.music is not None for scene in plan.scenes)))
    run_settings.update(_music_stem_cache_identity(plan))
    run_settings.update(audio.generated_music_mix_identity(any(scene.music is not None for scene in plan.scenes)))
    subtitle_revision = _subtitle_run_revision(plan, cancelled=cancelled)
    if subtitle_revision is not None:
        run_settings['subtitle_revision'] = subtitle_revision
    subtitle_timing_revision = _subtitle_timing_revision(plan, cancelled=cancelled)
    if subtitle_timing_revision is not None:
        run_settings['subtitle_timing_revision'] = subtitle_timing_revision
    # Add derivatives to a new completed export. Existing audio/chapter cache
    # keys, saved typed plans and historical completion directories are unchanged.
    run_settings['subtitle_formats_revision'] = SUBTITLE_FORMATS_REVISION
    run_settings.update(audio.limiter_cache_identity(effect for role in plan.roles for effect in role.effects))
    if plan.master_mix != 0:
        run_settings.update(audio.limiter_cache_identity(plan.master_effects))
        run_settings.update(audio.denoise_cache_identity(plan.master_effects))
    metadata_revision = _chapter_metadata_revision(plan, cancelled=cancelled)
    if metadata_revision is not None:
        run_settings['chapter_metadata_revision'] = metadata_revision
    # Version only the completed encoded export, not the reusable audio chunks.
    if plan.output_format != 'wav':
        run_settings['encoded_measurement_revision'] = ENCODED_MEASUREMENT_REVISION
        run_settings['encoded_peak_guard_revision'] = 1
    run_settings.update(audio.mp3_gapless_cache_identity(plan.output_format, plan.sample_rate))
    if plan.output_format in ('m4a', 'm4b'):
        run_settings['aac_mov_timing_revision'] = audio.AAC_MOV_TIMING_REVISION
    run_key = digest(run_settings)
    renders = checked_directory(root / 'renders', create=True)
    output_dir = renders / run_key
    if output_dir.is_symlink():
        raise ValueError('Unsafe existing output directory.')
    if output_dir.exists():
        if not output_dir.is_dir():
            raise ValueError('The output destination is not a directory.')
        recheck_assets = verify_assets()
        previous = _verified_output(output_dir, run_key, cancelled, plan=plan,
                                    reject_conflicting_plan=True, content_cancelled=content_cancelled)
        # A newly recomputed versioned run cannot be satisfied by a downgraded
        # receipt. Genuine old runs keep their different identity and remain
        # readable through the historical completion/publication routes.
        if previous and previous.get('subtitle_formats_revision') != SUBTITLE_FORMATS_REVISION:
            previous = None
        if previous:
            source_guard()
            recheck_assets()
            check_cancelled(cancelled)
            # The source guard and final observer ran after the first output
            # review. Revalidate their result with pure Stop before reuse.
            confirmed = _verified_output(output_dir, run_key, content_cancelled, plan=plan,
                                         reject_conflicting_plan=True, content_cancelled=content_cancelled)
            recheck_assets(_observe=False)
            if confirmed != previous:
                raise RuntimeError('The retained production changed before reuse.')
            # The run key above was recomputed from this exact typed plan,
            # current input identities and engines before accepting old audio.
            # Only that successful resume may bind a legacy completion marker.
            plan_hash = digest(plan.to_dict())
            if 'plan_sha256' in previous and previous['plan_sha256'] != plan_hash:
                raise ValueError('The completed production has a different typed-plan receipt.')
            if 'plan_sha256' not in previous:
                previous = {**previous, 'plan_sha256': plan_hash}
                atomic_json(output_dir / 'complete.json', previous)
            # Repair a journal left running/failed by death after directory move.
            atomic_json(root / 'render-journal.json', {'schema_version': 1, 'run_key': run_key,
                'state': 'complete', 'output': str(output_dir / previous['output_name']),
                'duration_seconds': previous['duration_seconds'], 'source_sha256': plan.source_sha256,
                'message': 'Verified previously published production.'})
            on_status('This exact production is already complete; verified its output checksums.')
            return _public_result(previous, output_dir)
        check_cancelled(cancelled)
        quarantine = checked_directory(root / 'quarantine', create=True)
        check_cancelled(cancelled)
        output_dir.rename(quarantine / (run_key + '.' + uuid.uuid4().hex))
    journal = root / 'render-journal.json'
    atomic_json(root / ('plan-' + run_key + '.json'), plan.to_dict())
    state = {'schema_version': 1, 'run_key': run_key, 'state': 'running', 'completed_steps': 0,
             'scene_count': len(plan.scenes), 'source_sha256': plan.source_sha256}
    atomic_json(journal, state)
    completed = 0
    scene_audio, scene_stems, chapters, subtitles, timeline, music_companions = [], [], [], [], [], []
    position = 0

    def wait_for_production():
        check_cancelled(cancelled)
        if pause_requested is None or not pause_requested():
            return
        message = 'Production paused at a safe checkpoint. Completed audio is saved.'
        state.update(state='paused', message=message)
        atomic_json(journal, state)
        on_status(message)
        while pause_requested():
            check_cancelled(requested_cancelled)
            time.sleep(.1)
        check_cancelled(cancelled)
        message = 'Production resumed from the saved checkpoint.'
        state.update(state='running', message=message)
        atomic_json(journal, state)
        on_status(message)

    def checkpoint(message):
        nonlocal completed
        completed += 1
        state.update(completed_steps=completed, message=message)
        atomic_json(journal, state)
        on_status(message)
        wait_for_production()

    try:
        with _close_stage_resource(tempfile.TemporaryDirectory(prefix='.work-', dir=root),
                label='Audio production workspace', close=lambda directory: directory.cleanup()) as temporary:
            temp = Path(temporary.name)

            def verify_dependencies(dependencies, identities=None):
                identities = identities or [file_identity(regular_file(path)) for path, _ in dependencies]
                for (path, metadata), identity in zip(dependencies, identities):
                    if sha256_file(path, cancelled=cancelled, expected_identity=identity) != metadata['sha256']:
                        raise RuntimeError('A cached audio input changed before its dependent step was sealed.')
                return identities

            def cached(settings, create, *, provenance=None, estimate=0, companions=(), dependencies=()):
                wait_for_production()
                key = digest({'pipeline_version': PIPELINE_VERSION, **settings})
                ready = cache.get(key)
                if ready is not None:
                    if companions and {item['name'] for item in ready[1].get('companions', ())} != {
                            key + suffix for suffix in companions}:
                        raise ValueError('The cached music companion inventory differs from the requested recipe.')
                    return ready
                # A generated stage and its independent sealed copy can coexist.
                cache.reserve(estimate * 2 + 65536)
                identities = verify_dependencies(dependencies)
                stage = temp / (key + '.wav')
                if stage.exists():
                    stage.unlink()
                with ExitStack() as cleanup:
                    # Preserve Stop/engine errors if any temporary component
                    # cannot be removed, while attempting every component.
                    paths = (stage, *(stage.with_suffix(suffix) for suffix in companions))
                    for path in reversed(paths):
                        cleanup.enter_context(_close_stage_resource(path, label='Audio step stage',
                            close=lambda leaf: leaf.unlink(missing_ok=True)))
                    create(stage)
                    check_cancelled(cancelled)
                    verify_dependencies(dependencies, identities)
                    cache.reserve(0)
                    result = cache.seal(key, stage, provenance=provenance, companions=companions)
                    checkpoint('Completed and saved an audio step.')
                    return result

            def quiet(frames):
                return cached({'kind': 'silence', 'frames': frames, 'rate': plan.sample_rate},
                    lambda path: audio.silence(path, frames, sample_rate=plan.sample_rate, cancelled=cancelled),
                    estimate=frames * 4 + 80)

            for scene_index, scene in enumerate(plan.scenes):
                wait_for_production()
                on_status(f'Rendering chapter {scene_index+1} of {len(plan.scenes)}: {scene.title}')
                segments, timed, stem_parts = [], [], {name: [] for name in [*role_names, sound_stem]}
                local_position = 0
                for event in scene.events:
                    check_cancelled(cancelled)
                    role_name = None
                    pause_after = 0
                    if isinstance(event, Line):
                        role = roles[event.role]
                        spoken_language = event.language or role.language
                        # Reuse the canonical dry processing recipe, not an
                        # old processed chunk containing nominally neutral DSP.
                        effects = tuple(effect for effect in role.effects
                                        if not audio.neutral_timing_effect(effect))
                        gain = 1.0
                        if event.delivery is not None:
                            tempo, pitch, gain, pause_after = event.delivery.settings()
                            if tempo != 1:
                                effects += (Effect('tempo', (('factor', tempo),)),)
                            if pitch:
                                effects += (Effect('pitch', (('semitones', pitch),)),)
                            pause_after = round(pause_after * plan.sample_rate)
                        spoken_parts = []
                        if event.selected_take is None:
                            limit = segment_limits.get(role.name, DEFAULT_SPEECH_SEGMENT_LIMIT)
                            pieces = speech_segments(event.text, limit) or ('',)
                        else:
                            pieces = ()
                            name = event.selected_take
                            asset = checked_directory(root / 'assets') / name
                            identity = asset_identities[name]
                            source_hash = assets[name]
                            if sha256_file(asset, cancelled=cancelled, expected_identity=identity) != source_hash:
                                raise RuntimeError('A selected dialogue recording changed during production.')
                            raw_info = audio.wav_info(asset)
                            take_settings = {'kind': 'selected_dialogue_take', 'source_sha256': source_hash,
                                'sample_rate': plan.sample_rate, 'pan': role.pan, 'gain': role.volume * gain,
                                'effects': [asdict(e) for e in effects], 'processor': processor}
                            take_settings.update(audio.loudness_cache_identity(effects))
                            take_settings.update(audio.limiter_cache_identity(effects))
                            take_settings.update(audio.denoise_cache_identity(effects))
                            take_settings.update(audio.short_voice_resample_cache_identity(
                                raw_info.rate, raw_info.frames, plan.sample_rate, effects))
                            spoken_parts.append(cached(take_settings,
                                lambda path: audio.process_voice(asset, path, ffmpeg=ffmpeg, sample_rate=plan.sample_rate,
                                    pan=role.pan, gain=role.volume * gain, effects=effects, cancelled=cancelled,
                                    expected_identity=identity),
                                estimate=round(raw_info.seconds * plan.sample_rate * 4) + 80,
                                dependencies=((asset, {'sha256': source_hash}),),
                                provenance={'kind': 'selected_dialogue_take', 'source_sha256': source_hash}))
                        for piece in pieces:
                            if not piece.strip():
                                spoken_parts.append(quiet(1))
                                continue
                            speech_settings = {'kind': 'speech', 'text': piece, 'voice': role.voice,
                                               'language': spoken_language, 'rate': role.rate, 'pitch': role.pitch,
                                               'volume': role.volume, 'engine': identities[role.name]}
                            raw, raw_info = cached(speech_settings,
                                lambda path, content=piece, r=role, locale=spoken_language: synthesize_with_resources(
                                    engine, content, path, resource_lease=resource_lease,
                                    voice=r.voice, language=locale, rate=r.rate,
                                    pitch=r.pitch, volume=r.volume, cancelled=cancelled),
                                provenance={'kind': 'speech', 'engine': identities[role.name], 'text_sha256': hashlib.sha256(piece.encode('utf-8')).hexdigest()})
                            processing = {'kind': 'voice_processing', 'raw_sha256': raw_info['sha256'],
                                'sample_rate': plan.sample_rate, 'pan': role.pan, 'effects': [asdict(e) for e in effects],
                                'processor': processor}
                            processing.update(audio.loudness_cache_identity(effects))
                            processing.update(audio.limiter_cache_identity(effects))
                            processing.update(audio.denoise_cache_identity(effects))
                            processing.update(audio.short_voice_resample_cache_identity(
                                raw_info['sample_rate'], raw_info['frames'], plan.sample_rate, effects))
                            if gain != 1:
                                processing['gain'] = gain
                            processed = cached(processing,
                                lambda path: audio.process_voice(raw, path, ffmpeg=ffmpeg,
                                    sample_rate=plan.sample_rate, pan=role.pan, gain=gain, effects=effects,
                                    cancelled=cancelled),
                                estimate=round(raw_info['frames'] / raw_info['sample_rate'] * plan.sample_rate * 4) + 80,
                                dependencies=((raw, raw_info),))
                            spoken_parts.append(processed)
                        if len(spoken_parts) == 1:
                            chunk, info = spoken_parts[0]
                        else:
                            chunk, info = cached({'kind': 'long_line', 'parts': [i['sha256'] for _, i in spoken_parts]},
                                lambda path: audio.concatenate([p for p, _ in spoken_parts], path, cancelled=cancelled),
                                estimate=sum(i['frames'] for _, i in spoken_parts) * 4 + 80,
                                dependencies=spoken_parts)
                        role_name = role.name
                        subtitles.append({'role': role.name, 'text': event.text, 'start_frame': position + local_position,
                                          'end_frame': position + local_position + info['frames'], 'event_id': event.id,
                                          'literal_narration': event.literal, 'source_start': event.source_start,
                                          'source_end': event.source_end,
                                          'timing': 'Measured line boundaries; word timings unavailable.'})
                    elif isinstance(event, Pause):
                        chunk, info = quiet(max(1, round(event.seconds * plan.sample_rate)))
                    else:
                        asset_root = checked_directory(root / 'assets')
                        asset = asset_root / event.asset
                        raw_info = audio.wav_info(asset)
                        source_hash = sha256_file(asset, cancelled=cancelled,
                            expected_identity=asset_identities[event.asset])
                        if source_hash != assets[event.asset]:
                            raise RuntimeError('A sound asset changed during the production. Restart to use the new version.')
                        chunk, info = cached({'kind': 'sound', 'source_sha256': source_hash,
                            'sample_rate': plan.sample_rate, 'pan': event.pan, 'gain': event.gain, 'processor': processor,
                            **audio.short_voice_resample_cache_identity(raw_info.rate, raw_info.frames, plan.sample_rate)},
                            lambda path, source=asset, e=event: audio.process_voice(source, path, ffmpeg=ffmpeg,
                                sample_rate=plan.sample_rate, pan=e.pan, gain=e.gain, cancelled=cancelled,
                                expected_identity=asset_identities[e.asset]),
                            estimate=round(raw_info.seconds * plan.sample_rate * 4) + 80,
                            dependencies=((asset, {'sha256': source_hash}),))
                        if sha256_file(asset, cancelled=cancelled,
                            expected_identity=asset_identities[event.asset]) != source_hash:
                            raise RuntimeError('A sound asset changed while it was being rendered. Restart the production.')
                        role_name = sound_stem
                    segments.append((chunk, info))
                    timed.append({'event_id': event.id, 'kind': type(event).__name__.lower(),
                                  'start_frame': local_position, 'frames': info['frames'], 'sha256': info['sha256']})
                    if isinstance(event, Line) and event.selected_take is not None:
                        timed[-1]['selected_take'] = {'asset': event.selected_take,
                                                     'source_sha256': assets[event.selected_take]}
                    if isinstance(event, Line) and event.delivery is not None:
                        timed[-1]['delivery'] = asdict(event.delivery)
                        timed[-1]['pause_after_frames'] = pause_after
                    if isinstance(event, Line) and event.language is not None:
                        timed[-1]['language'] = event.language
                    if plan.export_stems:
                        silent = None
                        for name in stem_parts:
                            if name == role_name:
                                stem_parts[name].append((chunk, info))
                            else:
                                silent = silent or quiet(info['frames'])
                                stem_parts[name].append(silent)
                    local_position += info['frames']
                    if pause_after:
                        silence = quiet(pause_after)
                        segments.append(silence)
                        if plan.export_stems:
                            for parts in stem_parts.values():
                                parts.append(silence)
                        local_position += pause_after
                positioned, clip_timeline = [], []
                scene_frames = max(local_position, round(scene.minimum_duration * plan.sample_rate))
                if scene.clips:
                    from .clip_audio import clip_window, process_clip, CLIP_MIX_REVISION
                    for clip in scene.clips:
                        check_cancelled(cancelled)
                        asset = checked_directory(root / 'assets') / clip.asset
                        raw_info = audio.wav_info(asset)
                        window = clip_window(clip, raw_info, plan.sample_rate)
                        stamp = asset_identities[clip.asset]
                        source_hash = sha256_file(asset, cancelled=cancelled, expected_identity=stamp)
                        if source_hash != assets[clip.asset]:
                            raise RuntimeError('A retained clip changed during production.')
                        chunk, info = cached({'kind': 'clip_processing', 'source_sha256': source_hash,
                            'clip': asdict(clip), 'sample_rate': plan.sample_rate, 'processor': processor,
                            'clip_revision': CLIP_MIX_REVISION},
                            lambda path, a=asset, c=clip, identity=stamp: process_clip(
                                a, path, c, ffmpeg=ffmpeg, sample_rate=plan.sample_rate,
                                cancelled=cancelled, expected_identity=identity),
                            estimate=window.frames * 4 + 80,
                            dependencies=((asset, {'sha256': source_hash}),))
                        if info['frames'] != window.frames:
                            raise ValueError('A clip checkpoint has different selected sample bounds.')
                        positioned.append((clip, chunk, info, window))
                        scene_frames = max(scene_frames, window.start_frame + info['frames'])
                        clip_timeline.append({'clip_id': clip.id, 'asset': clip.asset, 'track': clip.track,
                            'start_frame': window.start_frame, 'frames': info['frames'],
                            'sha256': info['sha256'], 'source_sha256': source_hash,
                            'source_rate': raw_info.rate, 'source_frames': raw_info.frames,
                            'source_start': window.source_start, 'source_end': window.source_end,
                            'fade_in': window.fade_in, 'fade_out': window.fade_out})
                scene_frames = max(1, scene_frames)
                if scene_frames > local_position:
                    tail = quiet(scene_frames - local_position)
                    segments.append(tail)
                    if plan.export_stems:
                        for parts in stem_parts.values():
                            parts.append(tail)
                core, core_info = cached({'kind': 'scene_narration', 'parts': [i['sha256'] for _, i in segments]},
                    lambda path: audio.concatenate([p for p, _ in segments], path, cancelled=cancelled),
                    estimate=scene_frames * 4 + 80, dependencies=segments)
                music_file = None
                music_info = None
                if scene.music is not None:
                    from .music import generate_music
                    cue = scene.music
                    cue_value = cue.to_dict()
                    direction_options = {'direction': cue.direction} if cue.direction is not None else {}
                    description_options = {'description': cue.description} if cue.description else {}
                    settings = {'kind': 'music', 'cue': cue_value, 'rate': plan.sample_rate,
                        'frames': scene_frames, 'processor': processor, 'composer': composer_identity,
                        'model': music_identities.get(cue.model_manifest)}
                    if cue.engine == 'fluidsynth':
                        # Revisit the old incomplete cache without overwriting its payload.
                        settings['fluidsynth_midi_publication_revision'] = 1
                    music_key = digest({'pipeline_version': PIPELINE_VERSION, **settings})
                    companions = (('.mid', '.music.json') if cue.engine in ('procedural', 'fluidsynth')
                                  else ('.music.json',))

                    def create_music(path):
                        # Persist the engine's own accepted chunks independently of
                        # this run's disposable staging folder.
                        work = checked_directory(root / 'music-jobs' / music_key, create=True)
                        generated = work / 'cue.wav'
                        valid = False
                        if generated.exists():
                            try:
                                record = _read_json(generated.with_suffix('.music.json'))
                                current = audio.wav_info(generated)
                                valid = (record.get('sha256') == sha256_file(generated, cancelled=cancelled)
                                    and current.frames == scene_frames and current.rate == plan.sample_rate
                                    and record.get('engine') == cue.engine and record.get('mood') == cue.mood
                                    and record.get('tempo') == cue.tempo and record.get('seed') == cue.seed
                                    and record.get('direction') == cue_value.get('direction')
                                    and record.get('description', '') == cue.description
                                    and all(generated.with_suffix(suffix).is_file() for suffix in companions))
                            except (ValueError, OSError, KeyError, TypeError):
                                valid = False
                        if not valid:
                            for old in (generated, *(generated.with_suffix(suffix) for suffix in companions)):
                                if old.exists() or old.is_symlink():
                                    if old.is_symlink():
                                        raise ValueError('Unsafe music checkpoint link.')
                                    old.rename(work / (old.name + '.invalid-' + uuid.uuid4().hex))
                            selected_model = music_models.get(cue.model_manifest)
                            if music_manifest_resolver is not None and cue.model_manifest is not None:
                                selected_model = selected_music_model(cue.model_manifest, cue.engine)
                                if selected_model.cache_identity() != music_identities[cue.model_manifest]:
                                    raise ValueError('The local music profile changed before generation.')
                            generate_music(generated, duration=scene_frames/plan.sample_rate, ffmpeg=ffmpeg,
                                mood=cue.mood, tempo=cue.tempo, seed=cue.seed, engine=cue.engine,
                                gain=0.35, sample_rate=plan.sample_rate, cancelled=cancelled,
                                manifest=selected_model, on_status=on_status,
                                content_cancelled=content_cancelled,
                                max_output_bytes=max(1, plan.disk_budget_bytes - cache.used),
                                **direction_options, **description_options)
                        publish_new(generated, path, cancelled=cancelled)
                        for suffix in companions:
                            publish_new(generated.with_suffix(suffix), path.with_suffix(suffix), cancelled=cancelled)

                    music_file, music_info = cached(settings, create_music,
                        provenance={'kind': 'generated_music', 'method': cue.engine, 'cue': cue_value,
                                    'model': music_identities.get(cue.model_manifest)},
                        estimate=scene_frames * 6 + 80, companions=companions)
                    music_companions.append((scene_index + 1, music_info))
                if positioned:
                    from .clip_audio import mix_tracks, CLIP_MIX_REVISION, positioned_music_mix_identity
                    mix_settings = {'kind': 'clip_scene_mix', 'voice_sha256': core_info['sha256'],
                        'clips': [{'sha256': info['sha256'], 'start_frame': window.start_frame,
                                   'track': clip.track} for clip, _, info, window in positioned],
                        'music_sha256': music_info['sha256'] if music_info else None,
                        'gain': scene.music.gain if scene.music else None, 'processor': processor,
                        'clip_revision': CLIP_MIX_REVISION, 'frames': scene_frames}
                    mix_settings.update(positioned_music_mix_identity(music_file is not None))
                    mix_settings.update(audio.generated_music_mix_identity(music_file is not None))
                    mixed, mixed_info = cached(mix_settings,
                        lambda path: mix_tracks(core,
                            [(chunk, window.start_frame, clip.track) for clip, chunk, _, window in positioned],
                            path, ffmpeg=ffmpeg, music=music_file,
                            music_gain=scene.music.gain if scene.music else 0, fade_music=True,
                            cancelled=cancelled),
                        estimate=scene_frames * 4 + 80,
                        dependencies=((core, core_info),) + tuple((chunk, info) for _, chunk, info, _ in positioned)
                                     + (((music_file, music_info),) if music_file else ()))
                else:
                    mixed, mixed_info = cached({'kind': 'scene_mix', 'voice_sha256': core_info['sha256'],
                        'music_sha256': music_info['sha256'] if music_info else None,
                        'gain': scene.music.gain if scene.music else None, 'processor': processor,
                        'mix_revision': audio.MIX_REVISION,
                        **audio.generated_music_mix_identity(music_file is not None)},
                        lambda path: audio.mix_scene(core, music_file, path, ffmpeg=ffmpeg,
                            music_gain=scene.music.gain if scene.music else 0, cancelled=cancelled), estimate=scene_frames * 4 + 80,
                        dependencies=((core, core_info),) + (((music_file, music_info),) if music_file else ()))
                scene_audio.append((mixed, mixed_info))
                stems = {}
                if plan.export_stems:
                    for name, parts in stem_parts.items():
                        if name == sound_stem and not any(isinstance(e, Sound) for e in scene.events):
                            continue
                        stem, metadata = cached({'kind': 'scene_stem', 'parts': [i['sha256'] for _, i in parts]},
                            lambda path, p=parts: audio.concatenate([f for f, _ in p], path, cancelled=cancelled),
                            estimate=scene_frames * 4 + 80, dependencies=parts)
                        stems[name] = (stem, metadata)
                    if music_file:
                        # Reuse the positioned mixer on silence: preserve stereo,
                        # gain and exact chapter frames, without ducking or speech pan.
                        empty, empty_info = quiet(scene_frames)
                        stem, metadata = cached({'kind': 'music_stereo_dry', 'raw_sha256': music_info['sha256'],
                            'gain': scene.music.gain, 'rate': plan.sample_rate, 'processor': processor,
                            'frames': scene_frames, 'music_stem_revision': 1},
                            lambda path: _dry_music_stem(empty, music_file, path, ffmpeg=ffmpeg,
                                gain=scene.music.gain, cancelled=cancelled), estimate=scene_frames * 4 + 80,
                            dependencies=((empty, empty_info), (music_file, music_info)))
                        stems[music_stem] = (stem, metadata)
                    if positioned:
                        from .clip_audio import mix_tracks, CLIP_MIX_REVISION
                        empty, empty_info = quiet(scene_frames)
                        for track in ('sfx', 'ambience', 'music', 'microphone'):
                            chosen = [(clip, chunk, info, window) for clip, chunk, info, window in positioned if clip.track == track]
                            if not chosen:
                                continue
                            stem, metadata = cached({'kind': 'clip_track_stem', 'track': track,
                                'clips': [{'sha256': info['sha256'], 'start_frame': window.start_frame}
                                          for _, _, info, window in chosen],
                                'frames': scene_frames, 'rate': plan.sample_rate, 'processor': processor,
                                'clip_revision': CLIP_MIX_REVISION},
                                lambda path, selected=chosen: mix_tracks(empty,
                                    [(chunk, window.start_frame, clip.track) for clip, chunk, _, window in selected],
                                    path, ffmpeg=ffmpeg, duck=False, cancelled=cancelled),
                                estimate=scene_frames * 4 + 80,
                                dependencies=((empty, empty_info),) + tuple((chunk, info) for _, chunk, info, _ in chosen))
                            label = 'Clip track: ' + track
                            while label in stems:
                                label = 'Clips / ' + label
                            stems[label] = (stem, metadata)
                scene_stems.append(stems)
                chapters.append({'id': scene.id, 'title': scene.title, 'start_frame': position,
                                 'end_frame': position + mixed_info['frames'], 'sample_rate': plan.sample_rate})
                row = {'scene_id': scene.id, 'events': timed}
                if plan.render_schema_version >= 2:
                    row['clips'] = clip_timeline
                    row['minimum_duration'] = scene.minimum_duration
                timeline.append(row)
                position += mixed_info['frames']
                checkpoint(f'Chapter {scene_index+1} is complete and saved.')

            cache.reserve(position * 4 * (2 + (4 if plan.render_schema_version >= 3 else 0) + (plan.output_format != 'wav')
                + (len(role_names) + 2 + (4 if any(s.clips for s in plan.scenes) else 0) if plan.export_stems else 0)) + 1024 ** 2)
            scene_identities = verify_dependencies(scene_audio)
            staged_output = checked_directory(temp / 'finished', create=True)
            master = staged_output / 'master.wav'
            master_report = None
            if plan.render_schema_version >= 3:
                from .mastering import MASTER_REVISION, process_master, split_master
                assembled, assembled_info = cached({'kind': 'master_assembly',
                    'parts': [info['sha256'] for _, info in scene_audio], 'rate': plan.sample_rate},
                    lambda path: audio.concatenate([p for p, _ in scene_audio], path,
                        cancelled=cancelled, on_status=on_status),
                    estimate=position * 4 + 80, dependencies=scene_audio)
                mastered, mastered_info = cached({'kind': 'master_processing',
                    'input_sha256': assembled_info['sha256'], 'effects': [asdict(e) for e in plan.master_effects],
                    'mix': plan.master_mix, 'processor': processor, 'master_revision': MASTER_REVISION,
                    **audio.limiter_cache_identity(plan.master_effects if plan.master_mix != 0 else ()),
                    **audio.denoise_cache_identity(plan.master_effects if plan.master_mix != 0 else ())},
                    lambda path: process_master(assembled, path, ffmpeg=ffmpeg,
                        effects=plan.master_effects, mix=plan.master_mix, cancelled=cancelled,
                        reserve=cache.reserve),
                    estimate=position * 4 + 80, dependencies=((assembled, assembled_info),))
                publish_new(mastered, master, cancelled=cancelled)
                if (mastered_info['frames'], mastered_info['sample_rate']) != (position, plan.sample_rate):
                    raise RuntimeError('The mastered cache changed the measured programme timeline.')
                master_report = {'revision': MASTER_REVISION, 'effects': json.loads(canonical([asdict(e) for e in plan.master_effects])),
                    'mix': plan.master_mix, 'input_sha256': assembled_info['sha256'],
                    'output_sha256': mastered_info['sha256'], 'frames': position,
                    'sample_rate': plan.sample_rate, 'tail_policy': 'trim at the measured programme end',
                    'mixing': 'linear dry/wet; no automatic gain normalization',
                    'limiter': '0.95 safety ceiling; automatic level disabled',
                    'chapter_audio': 'exact frame partitions of the processed master',
                    'stems': 'pre-master processing'}
            else:
                audio.concatenate([p for p, _ in scene_audio], master, cancelled=cancelled, on_status=on_status)
            measurements, master_snapshot = _measure_master_snapshot(
                master, ffmpeg=ffmpeg, cancelled=cancelled)
            if master_report is not None:
                from .master_loudness import master_loudness_report
                target_report = master_loudness_report(plan.master_effects, plan.master_mix, measurements)
                if target_report is not None:
                    master_report['loudness_target'] = target_report
            if measurements['clipped']:
                raise RuntimeError('The final output contains clipped samples; lower the mix level before exporting.')
            if not _master_measurements_match(measurements, position, plan.sample_rate):
                raise RuntimeError('The final PCM master measurements are invalid.')
            stem_names, stem_labels = [], {}
            if plan.export_stems:
                stem_names, stem_labels = _export_stems(
                    scene_stems, scene_audio, staged_output, quiet=quiet,
                    sample_rate=plan.sample_rate, pre_master=master_report is not None,
                    cancelled=cancelled, mono_roles={role.name for role in plan.roles
                        if role.name in used_roles and role.stem_layout == 'mono'}, ffmpeg=ffmpeg)
            if master_report is not None:
                split_master(master, tuple((item['start_frame'], item['end_frame']) for item in chapters),
                             staged_output, cancelled=cancelled)
            else:
                for index, ((path, _), identity) in enumerate(zip(scene_audio, scene_identities), 1):
                    publish_new(path, staged_output / f'chapter-{index:06d}.wav',
                                cancelled=cancelled, expected_identity=identity)
            for scene_number, music_info in music_companions:
                for item in music_info.get('companions', ()):
                    suffix = '.mid' if item['name'].endswith('.mid') else '.music.json'
                    publish_new(cache.root / item['name'], staged_output / f'music-{scene_number:06d}{suffix}', cancelled=cancelled)
            _write_text_new(staged_output / 'subtitles.srt',
                            _srt_document(subtitles, plan.sample_rate, cancelled=cancelled))
            for format in ('vtt', 'lrc'):
                _write_subtitle_new(staged_output / ('subtitles.' + format),
                    subtitles, plan.sample_rate, format, cancelled=cancelled, reserve=cache.reserve)
            measured_timeline = {'schema_version': plan.schema_version, 'sample_rate': plan.sample_rate,
                'source_sha256': plan.source_sha256, 'chapters': chapters, 'lines': subtitles, 'scenes': timeline}
            if plan.schema_version == 4:
                measured_timeline.update(audio_schema_version=plan.render_schema_version,
                                         markers=[asdict(marker) for marker in plan.markers])
            atomic_json(staged_output / 'timeline.json', measured_timeline)
            _write_text_new(staged_output / 'chapters.ffmeta',
                            _chapter_metadata_document(plan.title, chapters, plan.sample_rate,
                                                       cancelled=cancelled))
            output_name = 'master.wav'
            encoded_measurements = None
            encoded_peak_guard = None
            if plan.output_format != 'wav':
                output_name = 'master.' + plan.output_format
                encoded_measurements, encoded_peak_guard = encode_peak_guard(
                    master, staged_output / output_name, ffmpeg=ffmpeg, format=plan.output_format,
                    metadata=staged_output / 'chapters.ffmeta', cancelled=cancelled, on_status=on_status)
                if encoded_peak_guard['status'] == 'over_full_scale':
                    on_status('The lossless listening copy has a true peak above 0 dBTP; PCM was preserved.')
                elif encoded_peak_guard['status'] == 'unknown':
                    on_status('The decoded listening-copy true peak could not be measured.')
                elif encoded_peak_guard['status'] == 'corrected':
                    on_status(f"Listening-copy peak corrected with {encoded_peak_guard['gain_db']:.2f} dB gain; PCM master unchanged.")
            files, output_snapshots = _collect_output_records(staged_output, cancelled=cancelled)
            check_cancelled(cancelled)
            _require_measured_master(master_snapshot, output_snapshots)
            if master_report is not None and master_report['output_sha256'] != master_snapshot[3]:
                raise RuntimeError('The PCM master differs from the accepted mastering output.')
            if encoded_measurements is not None and (not encoded_measurement_matches(
                    encoded_measurements, output_name, files) or not peak_guard_matches(
                        encoded_peak_guard, encoded_measurements)):
                raise RuntimeError('The encoded output changed after its loudness measurement.')
            result = {'schema_version': 1, 'status': 'complete', 'run_key': run_key,
                      'input_kind': plan.input_kind,
                      'source_sha256': plan.source_sha256, 'plan_sha256': digest(plan.to_dict()),
                      'output_name': output_name,
                      'duration_seconds': position / plan.sample_rate, 'sample_rate': plan.sample_rate,
                      'frames': position, 'chapters': chapters, 'stem_names': stem_names, 'stem_labels': stem_labels,
                      'measurements': measurements, 'measurement_artifact': 'master.wav',
                      'measurement_sha256': master_snapshot[3],
                      'files': files, 'engines': identities, 'processor': processor,
                      'mix_revision': audio.MIX_REVISION,
                      'music_models': music_identities,
                      'subtitle_formats_revision': SUBTITLE_FORMATS_REVISION,
                      'limitations': ['Guided script parser; arbitrary natural-language planning is not enabled.',
                          'Line timing is measured; word alignment is unavailable.',
                          'WebVTT shares SRT millisecond intervals; LRC contains line starts rounded down to centiseconds, without ends or word alignment.',
                          'Subtitle line breaks are flattened. LRC square/angle brackets use fullwidth punctuation; exact original text remains in timeline.json.',
                          'Music uses only the explicitly selected local engine; quality and continuity require listening assessment.',
                          'Output measurements do not replace listening or Windows/NVDA acceptance.']}
            stem_channels = _expected_stem_channel_map(plan, used_roles, cancelled)
            if 1 in stem_channels.values():
                result['stem_channels'] = stem_channels
            if encoded_measurements is not None:
                result['encoded_measurements'] = encoded_measurements
                result['encoded_peak_guard'] = encoded_peak_guard
            if master_report is not None:
                result['master_processing'] = master_report
            if plan.markers:
                result['playback_markers'] = playback_markers(plan, chapters, position, cancelled)
            if not _fluid_midi_publication_names(plan, cancelled).issubset({item['name'] for item in files}):
                raise RuntimeError('The completed FluidSynth score is missing its original MIDI or provenance.')
            # New receipts must obey the same independent typed-plan and
            # measured master/stem contracts as retained receipts.
            if not _stem_inventory_matches(plan, result, cancelled):
                raise RuntimeError('The completed stem inventory does not match the production plan.')
            if not _completed_stem_geometry_matches(staged_output, result, plan.sample_rate, cancelled=cancelled):
                raise RuntimeError('The completed master or stem geometry does not match the production plan.')
            check_cancelled(cancelled)
            output_snapshots.append(_write_output_receipt(
                staged_output / 'complete.json', result, cancelled=cancelled))
            wait_for_production()
            check_cancelled(cancelled)
            cache.reserve(0)
            _publish_verified_output(staged_output, output_dir, output_snapshots,
                                     cancelled=cancelled, source_guard=source_guard,
                                     input_guard=verify_assets, content_cancelled=content_cancelled)
            state.update(state='complete', output=str(output_dir / output_name), duration_seconds=result['duration_seconds'])
            atomic_json(journal, state)
            on_status(f"Audio production complete: {result['duration_seconds']:.2f} seconds.")
            return _public_result(result, output_dir)
    except BaseException as exc:
        state.update(state='cancelled' if isinstance(exc, (RenderCancelled, InterruptedError)) else 'failed', message=str(exc)[:2000])
        try:
            atomic_json(journal, state)
        except Exception as recovery:
            # The journal is a recovery aid. A full disk or failed sync must
            # not replace Stop/the rendering failure that caused this write.
            # Completed chunks and published output keep their own receipts;
            # the ordinary resume path verifies them and repairs the journal.
            exc.add_note(f'Production recovery journal also failed ({type(recovery).__name__}); '
                         'the last saved status may be stale until the project is reopened.')
        raise

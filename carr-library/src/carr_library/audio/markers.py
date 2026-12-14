"""Named scene markers in the current structured Studio draft.

No asset, path or execution authority is accepted here. One accepted edit is
ordinary script text and uses the Studio draft's existing history and save CAS.
"""
from __future__ import annotations

from dataclasses import replace
import shlex
from uuid import uuid4

from .jobs import check_cancelled
from .models import Marker, MAX_MARKERS, digest
from .production import parse_script


def has_markers(script):
    """Use the production parser's line boundaries and directive tokenization."""
    if not isinstance(script, str):
        return False
    for raw in script.splitlines():
        line = raw.strip()
        if not line.startswith('['):
            continue
        body = line[1:-1] if line.endswith(']') else line[1:]
        # Read only the directive name: a malformed later argument must not
        # hide a marker from the full parser or from the scene-binding guard.
        lexer = shlex.shlex(body, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ''
        try:
            if lexer.get_token() == 'marker':
                return True
        except ValueError:
            continue
    return False


def marker_fingerprint(script, *, title, voice, language, input_kind, scope):
    return digest({'script': script, 'title': title, 'voice': voice,
                   'language': language, 'input_kind': input_kind, 'scope': scope})


def _lines(script, *, cancelled=lambda: False):
    lines, markers = script.splitlines(keepends=True), {}
    for index, raw in enumerate(lines):
        check_cancelled(cancelled)
        line = raw.strip()
        if not line.startswith('[') or not line.endswith(']'):
            continue
        parts = shlex.split(line[1:-1], posix=True)
        if parts and parts[0] == 'marker':
            parameters = dict(token.split('=', 1) for token in parts[1:])
            identity = parameters['id']
            if identity in markers:
                raise ValueError('The script contains duplicate marker directives.')
            markers[identity] = index
    return lines, markers


def _without_markers(script):
    lines, selected = _lines(script)
    omitted = set(selected.values())
    return ''.join(line for index, line in enumerate(lines) if index not in omitted)


def _audio(plan):
    if any(scene.music and (scene.music.direction or scene.music.description)
           for scene in plan.scenes):
        return replace(plan, original_script='', markers=())
    return replace(plan, original_script='', schema_version=plan.render_schema_version,
                   markers=(), audio_schema_version=None)


def _ending(raw):
    if raw.endswith('\r\n'):
        return '\r\n'
    return raw[-1:] if raw.endswith(('\n', '\r', '\x85', '\u2028', '\u2029')) else ''


def marker_directive(marker):
    if not isinstance(marker, Marker):
        raise ValueError('Choose a typed scene marker.')
    return ('[marker id=' + shlex.quote(marker.id) + ' scene=' + shlex.quote(marker.scene_id)
            + ' position=' + repr(marker.position) + ' label=' + shlex.quote(marker.label) + ']')


def preserve_marker_bindings(before, after, *, title='Audio project',
                             voice='sapi5:default', language='en'):
    """Refuse ordinal scene-ID reuse when a text edit retains named markers."""
    if before == after or not (has_markers(before) or has_markers(after)):
        return
    old = parse_script(before, title=title, voice=voice, language=language)
    current = parse_script(after, title=title, voice=voice, language=language)
    retained = {marker.id for marker in old.markers} & {marker.id for marker in current.markers}
    if not retained:
        return
    previous = {marker.id: marker for marker in old.markers}
    if any(marker.scene_id != previous[marker.id].scene_id
           for marker in current.markers if marker.id in retained):
        raise ValueError('Remove and review a marker before assigning it to another scene.')
    if tuple((scene.id, scene.title) for scene in old.scenes) != tuple(
            (scene.id, scene.title) for scene in current.scenes):
        raise ValueError('Keep the ordered marked scene structure, or remove and review its markers before editing the script.')
    title_counts = {}
    titles = {}
    for scene in old.scenes:
        title_counts[scene.title] = title_counts.get(scene.title, 0) + 1
        titles[scene.id] = scene.title
    if (any(title_counts[titles[previous[identity].scene_id]] > 1 for identity in retained)
            and _without_markers(before) != _without_markers(after)):
        raise ValueError('Repeated marked scene titles are ambiguous. Remove and review those markers before editing the script.')


class MarkerEditor:
    """A bounded, isolated metadata edit bound to one exact current draft."""

    def __init__(self, script, *, title='Audio project', voice='sapi5:default',
                 language='en', input_kind='script', scope='', cancelled=lambda: False):
        check_cancelled(cancelled)
        if input_kind != 'script':
            raise ValueError('Choose Structured production script explicitly before editing scene markers.')
        self.original = script
        self.title, self.voice, self.language, self.input_kind = title, voice, language, input_kind
        self.scope = scope
        self.fingerprint = marker_fingerprint(script, title=title, voice=voice,
            language=language, input_kind=input_kind, scope=scope)
        self.plan = parse_script(script, title=title, voice=voice, language=language)
        self.lines, self.positions = _lines(script, cancelled=cancelled)
        if set(self.positions) != {marker.id for marker in self.plan.markers}:
            raise ValueError('The marker directives do not match the typed plan.')
        self.newline = ('\r\n' if '\r\n' in script else
                        next((ending for line in self.lines if (ending := _ending(line))), '\n'))
        check_cancelled(cancelled)

    def apply(self, request, *, cancelled=lambda: False):
        check_cancelled(cancelled)
        if type(request) is not dict:
            raise ValueError('Choose one explicit scene-marker operation.')
        action = request.get('action')
        fields = {'add': {'action', 'scene_id', 'position', 'label'},
                  'edit': {'action', 'marker_id', 'position', 'label'},
                  'remove': {'action', 'marker_id'}}
        if type(action) is not str or action not in fields or set(request) != fields[action]:
            raise ValueError('Choose add, edit or remove with the exact marker fields.')
        old = None
        if action != 'add':
            old = next((marker for marker in self.plan.markers
                        if marker.id == request['marker_id']), None)
            if old is None:
                raise ValueError('Choose a marker from the current project.')
        if action == 'add':
            if len(self.plan.markers) >= MAX_MARKERS:
                raise ValueError('This project already has 1024 scene markers.')
            marker = Marker('marker-' + uuid4().hex, request['scene_id'],
                            request['position'], request['label'])
            # Put global metadata before existing lines without changing their endings.
            updated = marker_directive(marker) + self.newline + self.original
            # Parser order follows the explicit prefix, not an implicit sorted order.
            expected = (marker, *self.plan.markers)
            selected = marker.id
        elif action == 'edit':
            marker = replace(old, position=request['position'], label=request['label'])
            if marker == old:
                check_cancelled(cancelled)
                return {'script': self.original, 'marker_id': old.id,
                        'fingerprint': self.fingerprint}
            lines = list(self.lines)
            index = self.positions[old.id]
            lines[index] = marker_directive(marker) + _ending(lines[index])
            updated = ''.join(lines)
            expected = tuple(marker if item.id == old.id else item for item in self.plan.markers)
            selected = marker.id
        else:
            index = self.positions[old.id]
            updated = ''.join(line for number, line in enumerate(self.lines) if number != index)
            expected = tuple(item for item in self.plan.markers if item.id != old.id)
            selected = None
        check_cancelled(cancelled)
        after = parse_script(updated, title=self.title, voice=self.voice, language=self.language)
        if after.markers != expected or _audio(after) != _audio(self.plan):
            raise ValueError('The marker edit would change the current audio plan.')
        check_cancelled(cancelled)
        return {'script': updated, 'marker_id': selected, 'fingerprint': self.fingerprint}

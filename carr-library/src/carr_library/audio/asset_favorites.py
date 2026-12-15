"""Opt-in music/SFX selections kept in the existing Studio document and assets.

There is no second asset store. A favorite freezes a retained PCM selection,
its controls, the user's rights/source notice and an optional generated recipe.
"""
from dataclasses import asdict, dataclass, replace
import json
import re
from uuid import uuid4

from .models import Clip


MAX_FAVORITES = 128
MAX_FAVORITE_BYTES = 2 * 1024 ** 2
MAX_RECIPE_BYTES = 64 * 1024
_KEYS = {'id', 'name', 'clip', 'sha256', 'rights', 'provenance', 'recipe'}


def _text(value, label, maximum):
    if (type(value) is not str or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value)):
        raise ValueError('Enter a valid ' + label + '.')
    value.encode('utf-8')
    return value


def _recipe(value, digest):
    if value is None:
        return None
    if type(value) is not str or len(value.encode('utf-8')) > MAX_RECIPE_BYTES:
        raise ValueError('The generated audio recipe exceeds its metadata budget.')
    from ..reader.narration_text import decode_json
    payload = decode_json(value)
    if (type(payload) is not dict or type(payload.get('schema_version')) is not int
            or payload['schema_version'] != 1 or payload.get('sha256') != digest
            or payload.get('engine') not in ('procedural', 'procedural-sfx', 'fluidsynth', 'musicgen', 'ace-step')
            or type(payload.get('rights')) is not str or not payload['rights'].strip()):
        raise ValueError('Choose the generated music or sound recipe for these exact audio bytes.')
    return value


def validate_favorites(value):
    """Strict data-only schema; importing a project never follows recipe paths."""
    if type(value) is not list or len(value) > MAX_FAVORITES:
        raise ValueError('A project supports at most 128 saved audio favorites.')
    result, identities = [], set()
    for row in value:
        if type(row) is not dict or set(row) != _KEYS:
            raise ValueError('Unsupported saved audio favorite fields.')
        identity = row['id']
        if type(identity) is not str or not re.fullmatch('[0-9a-f]{32}', identity) or identity in identities:
            raise ValueError('Invalid or duplicate saved audio favorite identity.')
        identities.add(identity)
        digest = row['sha256']
        if type(digest) is not str or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('A saved audio favorite needs its exact PCM checksum.')
        if type(row['clip']) is not dict:
            raise ValueError('A saved audio favorite needs its retained clip settings.')
        clip = Clip(**row['clip'])
        if asdict(clip) != row['clip'] or clip.start != 0 or clip.track not in ('music', 'sfx', 'ambience'):
            raise ValueError('Save a music, sound-effect or ambience selection with a relative start of zero.')
        result.append({'id': identity, 'name': _text(row['name'], 'favorite name', 120),
            'clip': asdict(clip), 'sha256': digest,
            'rights': _text(row['rights'], 'rights and license notice', 4096),
            'provenance': _text(row['provenance'], 'audio source and credit', 4096),
            'recipe': _recipe(row['recipe'], digest)})
    if len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_FAVORITE_BYTES:
        raise ValueError('Saved audio favorites exceed the project metadata budget.')
    return result


def make_favorite(clipboard, fields, *, cancelled=lambda: False):
    """Freeze an existing verified clip; optional recipe selection is explicit."""
    from .jobs import check_cancelled
    from ..assistant.models import local_path
    from ..reader.narration_text import read_document
    if type(fields) is not dict or set(fields) != {'name', 'rights', 'provenance', 'recipe_path'}:
        raise ValueError('Review the favorite name, rights, source and optional recipe.')
    check_cancelled(cancelled)
    recipe = None
    path = fields['recipe_path']
    if type(path) is not str:
        raise ValueError('Choose a local generated audio recipe or leave its path empty.')
    if path.strip():
        selected = local_path(path.strip())
        check_cancelled(cancelled)
        payload = read_document(selected, byte_budget=MAX_RECIPE_BYTES)
        check_cancelled(cancelled)
        recipe = payload.decode('utf-8')
    check_cancelled(cancelled)
    name = _text(fields['name'], 'favorite name', 120)
    clip = replace(clipboard.clip, start=0, title=name)
    row = {'id': uuid4().hex, 'name': name, 'clip': asdict(clip),
           'sha256': clipboard.source_sha256, 'rights': fields['rights'],
           'provenance': fields['provenance'], 'recipe': recipe}
    return validate_favorites([row])[0]


@dataclass(frozen=True)
class SavedFavorite:
    """An exact reviewed managed document, never a project-supplied file path."""
    project_id: str
    project_title: str
    document_sha256: str
    encoded: str

    @property
    def value(self):
        return validate_favorites([json.loads(self.encoded)])[0]


def favorite_encoding(value):
    return json.dumps(validate_favorites([value])[0], ensure_ascii=False,
                      sort_keys=True, separators=(',', ':'), allow_nan=False)

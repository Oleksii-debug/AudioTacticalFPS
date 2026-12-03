"""Portable ASR definitions must remain typed and UTF-8 serializable."""
import json
from copy import deepcopy

import pytest

from carr_library.transcription_receipt import DEFAULT_SETTINGS
from carr_library.transcription_state import SCHEMA, validate_definition


def definition(size=1):
    relative = 'Ґанок/ім’я 🎙.wav'
    row = dict(path='inputs/root-0/' + relative, root='inputs/root-0',
               relative=relative, bytes=size, sha256='a' * 64)
    origin = dict(row, path='/synthetic/' + relative, root='/synthetic')
    return dict(schema=SCHEMA, id='d' * 32, title='Українська / English 🎙',
                created='2026-11-30T12:00:00+00:00', settings=dict(DEFAULT_SETTINGS),
                runtime_manifest_sha256='b' * 64, model_sha256='c' * 64,
                inputs=[row], source_provenance=[origin])


@pytest.mark.parametrize('size,wrong', [(1, True), (1, 1.0), (12, 12.0), (2**32, float(2**32))],
                         ids=['boolean', 'one-float', 'integer-float', 'large-float'])
def test_provenance_size_is_exact_integer(size, wrong):
    value = definition(size)
    value['source_provenance'][0]['bytes'] = wrong
    with pytest.raises(ValueError, match='provenance'):
        validate_definition(value)


@pytest.mark.parametrize('field', ['title', 'created', 'path', 'root'])
@pytest.mark.parametrize('surrogate', ['\ud800', '\udfff'], ids=['high', 'low'])
def test_escaped_surrogates_are_rejected_after_json_read(field, surrogate):
    value = definition()
    if field == 'title':
        value[field] += surrogate
    elif field == 'created':
        # fromisoformat accepts arbitrary date/time separator characters.
        value[field] = '2026-11-30' + surrogate + '12:00:00+00:00'
    else:
        value['source_provenance'][0][field] += surrogate
    loaded = json.loads(json.dumps(value, ensure_ascii=True))
    with pytest.raises(ValueError, match='Invalid transcription|Invalid original transcription'):
        validate_definition(loaded)


@pytest.mark.parametrize('size', [1, 12, 2**32, 32 * 1024**3])
def test_valid_integer_provenance_keeps_definition_unchanged(size):
    value = definition(size)
    snapshot = deepcopy(value)
    assert validate_definition(value, identity=value['id']) is value
    assert value == snapshot
    assert json.loads(json.dumps(value, ensure_ascii=False).encode('utf-8')) == value


@pytest.mark.parametrize('root,source', [
    ('/offline/архів', '/offline/архів/Ґанок/ім’я 🎙.wav'),
    ('D:\\архів', 'D:\\архів\\Ґанок\\ім’я 🎙.wav'),
])
def test_foreign_source_paths_are_inert_and_unicode_safe(root, source):
    value = definition()
    value['source_provenance'][0].update(root=root, path=source)
    assert validate_definition(value) == value

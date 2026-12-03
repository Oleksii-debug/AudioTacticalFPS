"""Adversarial saved-version, import, rendering and bounded-admission checks."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from carr_library import transcription_subtitles as edits
from tests.test_transcription_subtitles import (project, observation, saved_job,
    prepared_environment, real_protocol_child)


def test_expected_hash_cannot_authorize_overwriting_arbitrary_external_file(project, tmp_path):
    root = tmp_path / 'library'; root.mkdir()
    path = tmp_path / 'unrelated.json'
    original = b'{"ordinary":"unrelated user data"}\n'
    path.write_bytes(original)
    with pytest.raises(ValueError):
        edits.save_project(project, path, private_root=root, expected_sha256=sha256(original).hexdigest())
    assert path.read_bytes() == original


@pytest.mark.parametrize('change', ['id', 'source'])
def test_expected_hash_cannot_replace_a_different_project_or_source(project, tmp_path, change):
    root = tmp_path / 'library'; root.mkdir()
    path = tmp_path / 'existing-project.json'
    saved = edits.save_project(project, path, private_root=root)
    original = path.read_bytes()
    revised = deepcopy(project)
    if change == 'id':
        revised['id'] = 'd' * 32
    else:
        revised['source']['input_sha256'] = '5' * 64
    with pytest.raises(ValueError, match='different subtitle project or source'):
        edits.save_project(revised, path, private_root=root, expected_sha256=saved['sha256'])
    assert path.read_bytes() == original


def test_edit_between_project_read_and_export_approval_is_rejected(project, tmp_path, monkeypatch):
    root = tmp_path / 'library'; root.mkdir()
    path = tmp_path / 'project.json'
    saved = edits.save_project(project, path, private_root=root)
    capture = edits.capture_export_destination
    external = deepcopy(project)
    external['cues'][0]['text'] = 'Another writer owns this edit.'
    changed = edits._bytes(external)

    def altered(*args, **kwargs):
        path.write_bytes(changed)
        return capture(*args, **kwargs)

    monkeypatch.setattr(edits, 'capture_export_destination', altered)
    with pytest.raises(ValueError, match='changed elsewhere'):
        edits.save_project(project, path, private_root=root, expected_sha256=saved['sha256'])
    assert path.read_bytes() == changed


@pytest.mark.parametrize('speakers', ['AB', {'A': True}, None, 1])
def test_speaker_collection_must_not_silently_split_strings(project, speakers):
    with pytest.raises(ValueError, match='list or tuple'):
        edits.revise_cue(project, 0, text='Safe', start_ms=100, end_ms=1500, speakers=speakers)


@pytest.mark.parametrize('formats', [[[]], [{}], [None], ['txt', []]])
def test_malformed_format_collections_fail_before_creating_staging(project, tmp_path, formats):
    root = tmp_path / 'library'; root.mkdir()
    with pytest.raises(ValueError, match='distinct edited transcript formats'):
        edits.export_project(project, tmp_path / 'export', private_root=root, formats=formats)
    assert not (tmp_path / 'export').exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))


@pytest.mark.parametrize('mutation', [
    lambda r: r.update(extra='ignored metadata'),
    lambda r: r.pop('text'),
    lambda r: r.update(cues='not a list'),
    lambda r: r.update(text={}),
])
def test_speaker_observation_schema_is_closed(project, tmp_path, mutation):
    record = observation(project, [])
    mutation(record)
    path = tmp_path / 'speakers.json'; path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        edits.import_speakers(project, path)


def test_oversized_saved_representation_is_refused_at_load_not_first_edit(project, tmp_path, monkeypatch):
    # The format overhead is part of admission, even when the selected compact
    # file and its actual text fit. A small explicit budget keeps the boundary
    # regression inexpensive without allocating a large user project.
    raw = json.dumps(project, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    expanded = edits._bytes(project)
    assert len(raw) < len(expanded)
    monkeypatch.setattr(edits, 'MAX_BYTES', len(raw) + (len(expanded) - len(raw)) // 2)
    path = tmp_path / 'compact.json'; path.write_bytes(raw)
    with pytest.raises(ValueError, match='project exceeds'):
        edits.load_project(path)


def test_json_formatting_remains_cancellable_between_cues(project):
    checks = []

    def cancelled():
        checks.append(True)
        return len(checks) == 20

    with pytest.raises(InterruptedError):
        edits._bytes(project, cancelled=cancelled)
    assert len(checks) == 20


def test_escape_expansion_is_bounded_before_export_publication(project, tmp_path, monkeypatch):
    root = tmp_path / 'library'; root.mkdir()
    project['cues'][0]['text'] = '&' * 4000
    limit = len(edits._bytes(project)) + 100
    monkeypatch.setattr(edits, 'MAX_BYTES', limit)
    assert len(edits.render(project, 'txt')) < limit
    with pytest.raises(ValueError, match='rendered subtitle file exceeds'):
        edits.export_project(project, tmp_path / 'export', private_root=root, formats=['srt'])
    assert not (tmp_path / 'export').exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))


@pytest.mark.parametrize('raw', [b'{"unused":1e9999}', b'[' * 2000 + b']' * 2000],
                         ids=['nonfinite-number', 'deep-nesting'])
def test_unbounded_json_numbers_and_nesting_fail_with_validation_errors(raw):
    with pytest.raises(ValueError):
        edits._decode(raw)


@pytest.mark.parametrize('kind', ['array', 'object', 'mixed'])
def test_balanced_json_nesting_is_bounded_before_parser_allocation(monkeypatch, kind):
    value = 0
    for index in range(edits.MAX_JSON_DEPTH):
        value = [value] if kind == 'array' or kind == 'mixed' and index % 2 else {'value': value}
    raw = json.dumps(value).encode()
    assert edits._decode(raw) == value
    excessive = json.dumps([value]).encode()
    monkeypatch.setattr(edits.json, 'loads', lambda *args, **kwargs:
                        pytest.fail('Excess nesting reached the JSON parser.'))
    with pytest.raises(ValueError, match='nested too deeply'):
        edits._decode(excessive)


@pytest.mark.parametrize('text', ['[{}]' * 2000, '"\\' * 2000,
                                 'literal brackets [] {} and a trailing \\',
                                 'Україна 🙂 and an escaped quote "'],
                         ids=['literal-brackets', 'quotes-and-backslashes',
                              'trailing-backslash', 'unicode-and-quote'])
def test_json_depth_preserves_quoted_brackets_and_string_escapes(text):
    value = {'text': text, 'following': [{'value': 1}]}
    assert edits._decode(json.dumps(value, ensure_ascii=False).encode('utf-8')) == value


def test_escaped_string_cannot_hide_following_excessive_nesting():
    value = 0
    for _ in range(edits.MAX_JSON_DEPTH):
        value = [value]
    raw = json.dumps({'text': '"\\' + '[{}]' * 100, 'following': value}).encode()
    with pytest.raises(ValueError, match='nested too deeply'):
        edits._decode(raw)


def test_changed_definition_cannot_rebind_a_verified_transcript(
        prepared_environment, real_protocol_child, monkeypatch):
    app, _, source, identity, row, _ = saved_job(prepared_environment)
    original = source.read_bytes()
    completed = app.completed

    def changed(*args, **kwargs):
        summary = completed(*args, **kwargs)
        definition = app.definition(identity)
        definition['inputs'][0]['sha256'] = 'f' * 64
        definition['source_provenance'][0]['sha256'] = 'f' * 64
        edits.jobs.atomic_json(app._job(identity) / 'job.json', definition)
        return summary

    monkeypatch.setattr(app, 'completed', changed)
    with pytest.raises(ValueError, match='source definition changed'):
        edits.from_verified(app, identity, row['path'])
    assert source.read_bytes() == original

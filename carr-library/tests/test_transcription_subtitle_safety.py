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


@pytest.mark.parametrize('raw', [b'{"unused":1e9999}', b'[' * 2000 + b']' * 2000])
def test_unbounded_json_numbers_and_nesting_fail_with_validation_errors(raw):
    with pytest.raises(ValueError):
        edits._decode(raw)


@pytest.mark.parametrize('opening,closing', [(b'[', b']'), (b'{"child":', b'}')])
def test_json_nesting_has_an_explicit_interpreter_independent_bound(opening, closing):
    at_limit = opening * edits.MAX_JSON_DEPTH + b'0' + closing * edits.MAX_JSON_DEPTH
    value = edits._decode(at_limit)
    for _ in range(edits.MAX_JSON_DEPTH):
        value = value[0] if isinstance(value, list) else value['child']
    assert value == 0
    with pytest.raises(ValueError, match='nested too deeply'):
        edits._decode(opening + at_limit + closing)


def test_json_nesting_counts_containers_not_escaped_subtitle_text(project, tmp_path):
    text = 'Київ 😀 ' + ('[ { \\"quoted\\" } ] \\\\ ' * 100)
    project['cues'][0]['text'] = text
    raw = json.dumps(project, ensure_ascii=False).encode('utf-8')
    assert edits._decode(raw) == project
    path = tmp_path / 'brackets-in-text.json'
    path.write_bytes(raw)
    loaded, _ = edits.load_project(path)
    assert loaded['cues'][0]['text'] == text


def test_excessive_json_depth_is_rejected_before_decoder_allocation(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('The unbounded structure reached the JSON decoder.')

    monkeypatch.setattr(edits.json, 'loads', forbidden)
    with pytest.raises(ValueError, match='nested too deeply'):
        edits._decode(b'[' * (edits.MAX_JSON_DEPTH + 1) + b'0' + b']' * (edits.MAX_JSON_DEPTH + 1))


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


@pytest.mark.parametrize('name', [
    'transcript.txt', 'transcript.srt', 'transcript.vtt', 'transcript.json',
    'subtitle-project.json', 'edited-export.json', 'extra.txt',
])
def test_edited_export_rechecks_stage_after_directory_sync(project, tmp_path, monkeypatch, name):
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'export'
    original_sync = edits.jobs._sync_directory

    def sync(path):
        original_sync(path)
        if path.name.startswith('.subtitle-export-'):
            changed = path / name
            if name == 'extra.txt':
                changed.write_bytes(b'unexpected')
            else:
                data = changed.read_bytes()
                changed.write_bytes(bytes([data[0] ^ 1]) + data[1:])

    monkeypatch.setattr(edits.jobs, '_sync_directory', sync)
    with pytest.raises(ValueError, match='changed before publication|Unexpected file'):
        edits.export_project(project, target, private_root=root)
    assert not target.exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))


def test_edited_export_cancels_receipt_serialization(project, tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'export'
    state = {'stop': False, 'completed': False}
    original = edits._bytes

    def encode(value, **kwargs):
        if value.get('schema') == 'carr-edited-transcription-export/1':
            state['stop'] = True
            raw = original(value, **kwargs)
            state['completed'] = True
            return raw
        return original(value, **kwargs)

    monkeypatch.setattr(edits, '_bytes', encode)
    with pytest.raises(InterruptedError):
        edits.export_project(project, target, private_root=root, cancelled=lambda: state['stop'])
    assert not state['completed']
    assert not target.exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))



@pytest.mark.parametrize('index', [0, 1, 2])
def test_visible_zero_duration_is_not_published_as_webvtt(project, tmp_path, index):
    cue = project['cues'][index]
    cue['end_ms'] = cue['start_ms']
    before = deepcopy(project)
    with pytest.raises(edits.WebVttTimingError) as error:
        edits.render(project, 'vtt')
    assert error.value.cue_id == cue['id']
    assert json.loads(edits.render(project, 'json')) == before
    assert cue['text'] in edits.render(project, 'txt').decode()
    with pytest.raises(edits.SrtTimingError) as srt_error:
        edits.render(project, 'srt')
    assert srt_error.value.cue_id == cue['id']
    root = tmp_path / 'library'
    root.mkdir()
    with pytest.raises(edits.WebVttTimingError):
        edits.export_project(project, tmp_path / 'invalid', private_root=root)
    assert not (tmp_path / 'invalid').exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))
    assert project == before


def test_hidden_zero_duration_and_positive_overlap_remain_valid_webvtt(project):
    project['cues'][0].update(end_ms=100, text=' \n\t')
    project['cues'][1].update(end_ms=4500)
    output = edits.render(project, 'vtt').decode()
    assert '00:00:00.100 --> 00:00:00.100' not in output
    assert '00:00:01.500 --> 00:00:04.500' in output
    assert '00:00:04.000 --> 00:00:05.000' in output
    assert output.count(' --> ') == 2


def test_webvtt_after_explicit_timing_correction(project):
    project['cues'][0]['end_ms'] = project['cues'][0]['start_ms']
    corrected = edits.revise_cue(project, 0, text=project['cues'][0]['text'],
                                 start_ms=100, end_ms=101, speakers=[])
    assert '00:00:00.100 --> 00:00:00.101' in edits.render(corrected, 'vtt').decode()
    assert project['cues'][0]['end_ms'] == 100


def test_webvtt_timing_preflight_polls_cancellation(project):
    calls = []
    def cancelled():
        calls.append(True)
        return len(calls) == 2
    with pytest.raises(InterruptedError):
        edits.require_webvtt_timing(project, cancelled=cancelled)
    assert len(calls) == 2



@pytest.mark.parametrize('index', [0, 1, 2])
def test_srt_only_export_rejects_visible_zero_before_staging(project, tmp_path, monkeypatch, index):
    cue = project['cues'][index]
    cue['end_ms'] = cue['start_ms']
    before = deepcopy(project)
    root = tmp_path / 'library'
    root.mkdir()

    def unexpected_stage(*args, **kwargs):
        pytest.fail('A collapsed visible cue must be rejected before staging.')

    monkeypatch.setattr(edits, 'mkdtemp', unexpected_stage)
    with pytest.raises(edits.SrtTimingError) as error:
        edits.export_project(project, tmp_path / 'invalid', private_root=root, formats=('srt',))
    assert error.value.cue_id == cue['id']
    assert not (tmp_path / 'invalid').exists()
    assert project == before


def test_srt_hidden_zero_and_positive_overlap_are_preserved(project):
    project['cues'][0].update(end_ms=100, text=' \n\t', speakers=['Олена'])
    project['cues'][1]['end_ms'] = 4500
    output = edits.render(project, 'srt').decode()
    assert 'Олена' not in output
    assert '00:00:01,500 --> 00:00:04,500' in output
    assert '00:00:04,000 --> 00:00:05,000' in output
    assert output.count(' --> ') == 2


def test_srt_manual_one_millisecond_correction_preserves_source(project, tmp_path):
    project['cues'][0]['end_ms'] = 100
    corrected = edits.revise_cue(project, 0, text=project['cues'][0]['text'],
                                 start_ms=100, end_ms=101, speakers=[])
    root = tmp_path / 'library'
    root.mkdir()
    target = tmp_path / 'corrected'
    edits.export_project(corrected, target, private_root=root, formats=('srt',))
    assert '00:00:00,100 --> 00:00:00,101' in (target / 'transcript.srt').read_text('utf-8')
    assert project['cues'][0]['end_ms'] == 100


def test_srt_timing_preflight_polls_cancellation(project):
    calls = []
    def cancelled():
        calls.append(True)
        return len(calls) == 2
    with pytest.raises(InterruptedError):
        edits.require_srt_timing(project, cancelled=cancelled)
    assert len(calls) == 2

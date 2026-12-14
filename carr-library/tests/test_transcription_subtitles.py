"""Timed-edit data and real saved-job/CLI boundaries; no neural inference."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest

from carr_library import transcription_subtitles as edits
from carr_library.transcription_cli import main
from tests.test_transcription_service import prepared_environment, real_protocol_child


@pytest.fixture
def project():
    return dict(schema=edits.SCHEMA, id='a' * 32, title='Українські субтитри',
        duration_ms=5000, source=dict(job_id='b' * 32, run_id='c' * 32,
            completion_sha256='1' * 64, output_path='speech.json', output_sha256='2' * 64,
            input_path='inputs/root-1/recording.wav', input_sha256='3' * 64,
            original_cues_sha256='4' * 64), speaker_annotation=None,
        cues=[dict(id='cue-000001', start_ms=100, end_ms=1500, text='Добрий день.', speakers=[]),
              dict(id='cue-000002', start_ms=1500, end_ms=3000, text='Hello world.', speakers=[]),
              dict(id='cue-000003', start_ms=4000, end_ms=5000, text='Ще одна репліка.', speakers=[])])


def saved_job(prepared_environment):
    service, manifest, source, settings = prepared_environment(mode='timed_json', settings={'output_json': True})
    identity = service.prepare([source], manifest, settings)
    summary = service.run(identity, manifest, timeout=10)
    row = next(row for row in summary['outputs'] if row['format'] == 'json')
    return service, manifest, source, identity, row, summary


def test_real_saved_job_edits_export_and_reopen_without_runtime(prepared_environment, real_protocol_child, tmp_path):
    service, manifest, source, identity, row, summary = saved_job(prepared_environment)
    accepted_path = Path(summary['results_root']) / row['path']
    accepted = accepted_path.read_bytes()
    project = edits.from_verified(service, identity, row['path'])
    assert project['source']['input_sha256'] == sha256(source.read_bytes()).hexdigest()
    assert project['source']['completion_sha256'] == summary['completion_sha256']
    assert [cue['start_ms'] for cue in project['cues']] == [250, 2000]
    project = edits.revise_cue(project, 0, text='Виправлений текст.', start_ms=300, end_ms=1600, speakers=['Олена'])
    path = tmp_path / 'Український-проєкт.json'
    saved = edits.save_project(project, path, private_root=service.library_root)
    source.unlink()
    shutil.rmtree(manifest.parent)
    loaded, digest = edits.load_project(path)
    assert loaded == project and digest == saved['sha256']
    result = edits.export_project(loaded, tmp_path / 'edited', private_root=service.library_root)
    assert result['files'] == 6
    assert (tmp_path / 'edited/transcript.srt').read_text('utf-8').startswith('1\n00:00:00,300 --> 00:00:01,600\n[Олена] Виправлений текст.')
    assert (tmp_path / 'edited/transcript.vtt').read_text('utf-8').startswith('WEBVTT\n\n1\n00:00:00.300')
    assert accepted_path.read_bytes() == accepted
    assert service.completed(identity)['completion_sha256'] == summary['completion_sha256']
    receipt = json.loads((tmp_path / 'edited/edited-export.json').read_text())
    assert receipt['inference_performed'] is False and receipt['edited'] is True
    for output in receipt['outputs']:
        assert sha256((tmp_path / 'edited' / output['path']).read_bytes()).hexdigest() == output['sha256']


def test_changed_accepted_source_cannot_open_editor(prepared_environment, real_protocol_child):
    service, _, _, identity, row, summary = saved_job(prepared_environment)
    (Path(summary['results_root']) / row['path']).write_bytes(b'changed source')
    with pytest.raises((ValueError, RuntimeError)):
        edits.from_verified(service, identity, row['path'])


def test_source_and_edits_have_independent_mutable_records(project):
    before = deepcopy(project)
    revised = edits.revise_cue(project, 1, text='Corrected.', start_ms=1600, end_ms=3200, speakers=['Speaker 2'])
    assert project == before
    assert revised['source'] == project['source']
    assert revised['cues'][0] == project['cues'][0]
    assert revised['cues'][1]['text'] == 'Corrected.'


@pytest.mark.parametrize('bad', [True, -1, 1500.2, 5001, '100'])
def test_invalid_or_noninteger_timings_are_refused(project, bad):
    with pytest.raises(ValueError):
        edits.revise_cue(project, 0, text='Text', start_ms=bad, end_ms=1500, speakers=[])


def test_cross_cue_order_invalid_unicode_and_duplicate_speakers_are_refused(project):
    for change in (dict(start_ms=2000), dict(end_ms=99), dict(text='bad\x00text'),
                   dict(text='bad\ud800'), dict(speakers=['same', 'same'])):
        values = dict(text='Safe', start_ms=100, end_ms=1500, speakers=[])
        values.update(change)
        with pytest.raises(ValueError):
            edits.revise_cue(project, 0, **values)


def test_plain_payload_cannot_inject_subtitle_structure_or_markup(project):
    project['cues'][0]['text'] = '<script>&\n\n9\n00:00:00.000 --> 00:00:10.000'
    srt, vtt = (edits.render(project, format).decode() for format in ('srt', 'vtt'))
    assert '&lt;script&gt;&amp;' in srt and '--&gt;' in srt
    assert '&lt;script&gt;&amp;' in vtt and '--&gt;' in vtt
    assert srt.count('\n\n') == 3 and vtt.count('\n\n') == 4
    assert '<script>' in edits.render(project, 'txt').decode()


def test_empty_cue_is_retained_in_project_and_omitted_from_display_exports(project):
    project['cues'][1]['text'] = ' \n\t'
    assert len(json.loads(edits.render(project, 'json'))['cues']) == 3
    srt = edits.render(project, 'srt').decode()
    assert srt.count(' --> ') == 2 and '\n\n2\n00:00:04,000' in srt


def test_plain_text_keeps_reviewed_cue_layout_after_save_reopen_export(project, tmp_path):
    text = 'Перший абзац.\n\n \t\nДругий <&> абзац.\u2028Line EN.\u2029Кінець.\n'
    revised = edits.revise_cue(project, 0, text=text,
        start_ms=100, end_ms=1500, speakers=['Олена'])
    before = deepcopy(revised)
    root = tmp_path / 'library'
    root.mkdir()
    path = tmp_path / 'subtitle-project.json'
    saved = edits.save_project(revised, path, private_root=root)
    loaded, digest = edits.load_project(path)
    assert loaded == before and digest == saved['sha256']

    destination = tmp_path / 'exported'
    result = edits.export_project(loaded, destination, private_root=root)
    assert result['status'] == 'complete'
    expected = '[Олена] ' + text + '\nHello world.\nЩе одна репліка.\n'
    assert (destination / 'transcript.txt').read_bytes() == expected.encode('utf-8')
    assert json.loads((destination / 'subtitle-project.json').read_bytes()) == before
    assert loaded == before and revised == before

    # Timed formats still need unambiguous cue boundaries and literal markup.
    for format, separators in (('srt', 3), ('vtt', 4)):
        timed = (destination / ('transcript.' + format)).read_text('utf-8')
        assert timed.count('\n\n') == separators
        assert 'Другий &lt;&amp;&gt; абзац.\nLine EN.\nКінець.' in timed
    receipt = json.loads((destination / 'edited-export.json').read_bytes())
    assert receipt['inference_performed'] is False
    for output in receipt['outputs']:
        raw = (destination / output['path']).read_bytes()
        assert len(raw) == output['bytes'] and sha256(raw).hexdigest() == output['sha256']


def observation(project, rows):
    return dict(schema='res07-observation-v1', role='hypothesis', origin='observed_output',
        media_sha256=project['source']['input_sha256'], duration_ms=project['duration_ms'],
        text=None, cues=None, speakers=rows)


def test_bound_speaker_intervals_keep_overlap_and_boundary_touch_is_silent(project, tmp_path):
    rows = [dict(speaker='A', start_ms=100, end_ms=1000),
            dict(speaker='A', start_ms=500, end_ms=1500),
            dict(speaker='B', start_ms=1200, end_ms=3000)]
    path = tmp_path / 'speakers.json'
    path.write_text(json.dumps(observation(project, rows)))
    result = edits.import_speakers(project, path)
    assert [cue['speakers'] for cue in result['cues']] == [['A', 'B'], ['B'], []]
    assert all(cue['speakers'] == [] for cue in project['cues'])
    assert result['speaker_annotation']['sha256'] == sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('key,value', [('media_sha256', '5' * 64), ('duration_ms', 5001),
    ('origin', 'synthetic_control'), ('role', 'reference')])
def test_wrong_media_or_unobserved_speaker_data_is_refused(project, tmp_path, key, value):
    meta = observation(project, [])
    meta[key] = value
    path = tmp_path / 'wrong.json'
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        edits.import_speakers(project, path)


def test_save_has_expected_version_and_new_file_guards(project, tmp_path):
    root = tmp_path / 'library'; root.mkdir()
    path = tmp_path / 'project.json'
    first = edits.save_project(project, path, private_root=root)
    with pytest.raises(FileExistsError):
        edits.save_project(project, path, private_root=root)
    project['cues'][0]['text'] = 'Changed locally.'
    second = edits.save_project(project, path, private_root=root, expected_sha256=first['sha256'])
    assert second['sha256'] != first['sha256']
    with pytest.raises(ValueError, match='changed elsewhere'):
        edits.save_project(project, path, private_root=root, expected_sha256=first['sha256'])
    with pytest.raises(ValueError):
        edits.save_project(project, root / 'not-an-export.json', private_root=root)


def test_export_existing_or_linked_destination_is_never_replaced(project, tmp_path):
    root = tmp_path / 'library'; root.mkdir()
    target = tmp_path / 'existing'; target.mkdir()
    sentinel = target / 'keep'; sentinel.write_bytes(b'untouched')
    with pytest.raises(FileExistsError):
        edits.export_project(project, target, private_root=root)
    assert sentinel.read_bytes() == b'untouched'
    try:
        (tmp_path / 'alias').symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        return
    with pytest.raises((ValueError, FileExistsError)):
        edits.export_project(project, tmp_path / 'alias/new', private_root=root)


def test_export_cancel_before_publication_preserves_destination(project, tmp_path, monkeypatch):
    root = tmp_path / 'library'; root.mkdir()
    stop = [False]
    sync = edits.jobs._sync_directory
    def synced(path):
        sync(path)
        stop[0] = True
    monkeypatch.setattr(edits.jobs, '_sync_directory', synced)
    with pytest.raises(InterruptedError):
        edits.export_project(project, tmp_path / 'cancelled', private_root=root, cancelled=lambda: stop[0])
    assert not (tmp_path / 'cancelled').exists()
    assert not list(tmp_path.glob('.subtitle-export-*'))


def test_unicode_search_wraps_and_searches_speaker_labels(project):
    project['cues'][1]['speakers'] = ['Олена']
    assert edits.find_cue(project, 'добрий', after=2) == 0
    assert edits.find_cue(project, 'ОЛЕНА', after=0) == 1
    assert edits.find_cue(project, 'world', after=2, backwards=True) == 1
    assert edits.find_cue(project, 'absent') is None


def test_cli_create_edit_import_export_full_offline_path(prepared_environment, real_protocol_child, tmp_path, capsys):
    service, manifest, source, identity, row, _ = saved_job(prepared_environment)
    base = ['--data-dir', str(service.library_root)]
    original = tmp_path / 'timed.json'
    assert main(base + ['subtitle-project', identity, '--source-output', row['path'], '--output', str(original)]) == 0
    capsys.readouterr()
    source.unlink(); shutil.rmtree(manifest.parent)
    text = tmp_path / 'correction.txt'; text.write_text('Це виправлений сегмент.', encoding='utf-8')
    updated = tmp_path / 'updated.json'
    assert main(base + ['subtitle-update', '--project', str(original), '--cue-id', 'cue-000001',
        '--text-file', str(text), '--start', '00:00:00.300', '--end', '00:00:01.600',
        '--speaker', 'Олексій', '--output', str(updated)]) == 0
    capsys.readouterr()
    assert main(base + ['subtitle-show', '--project', str(updated), '--query', 'олексій']) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(result['matches']) == 1 and result['matches'][0]['start_ms'] == 300
    target = tmp_path / 'edited-CLI'
    assert main(base + ['subtitle-export', '--project', str(updated), '--output', str(target)]) == 0
    assert 'Це виправлений сегмент.' in (target / 'transcript.srt').read_text('utf-8')
    assert edits.load_project(original)[0]['cues'][0]['text'] == 'Добрий день.'


def test_split_preserves_unicode_text_ids_labels_and_source_with_overlapping_cues(project):
    project['cues'][0].update(id='cue-999999', text='А😀Б В', end_ms=3000, speakers=['Олена'])
    before = deepcopy(project)
    result = edits.split_cue(project, 0, at_ms=2000, text_index=2)
    assert project == before and result['source'] == project['source']
    assert [row['id'] for row in result['cues']] == ['cue-999999', 'cue-000002', 'cue-000001', 'cue-000003']
    first, second = result['cues'][0], result['cues'][2]
    assert first['text'] == 'А😀' and second['text'] == 'Б В'
    assert first['text'] + second['text'] == before['cues'][0]['text']
    assert (first['start_ms'], first['end_ms'], second['start_ms'], second['end_ms']) == (100, 2000, 2000, 3000)
    assert first['speakers'] == second['speakers'] == ['Олена']
    assert first['speakers'] is not second['speakers']


@pytest.mark.parametrize('at_ms,text_index', [(100, 6), (1500, 6), (True, 6), (800, True),
    (800, 0), (800, 12), (800, 1.5)])
def test_split_rejects_endpoints_nonintegers_and_empty_text_parts(project, at_ms, text_index):
    before = deepcopy(project)
    with pytest.raises(ValueError):
        edits.split_cue(project, 0, at_ms=at_ms, text_index=text_index)
    assert project == before


def test_split_cannot_create_blank_part_or_exceed_project_capacity(project, monkeypatch):
    project['cues'][0]['text'] = '   Hello'
    with pytest.raises(ValueError, match='nonempty'):
        edits.split_cue(project, 0, at_ms=800, text_index=3)
    monkeypatch.setattr(edits, 'MAX_CUES', len(project['cues']))
    with pytest.raises(ValueError, match='100,000'):
        edits.split_cue(project, 1, at_ms=2000, text_index=5)


def test_merge_keeps_first_id_outer_timing_all_text_and_distinct_speakers(project):
    project['cues'][0].update(end_ms=3200, speakers=['Олена', 'Богдан'])
    project['cues'][1]['speakers'] = ['Богдан', 'Софія']
    before = deepcopy(project)
    result = edits.merge_cues(project, 0)
    assert project == before and result['source'] == project['source']
    assert len(result['cues']) == 2 and result['cues'][1] == before['cues'][2]
    assert result['cues'][0] == dict(id='cue-000001', start_ms=100, end_ms=3200,
        text='Добрий день.\nHello world.', speakers=['Олена', 'Богдан', 'Софія'])
    with pytest.raises(ValueError):
        edits.merge_cues(project, len(project['cues']) - 1)


def test_merge_refuses_speaker_and_text_overflow_without_losing_either_cue(project):
    for text, labels in [('x' * 65536, []), ('safe', [str(i) for i in range(12)])]:
        candidate = deepcopy(project)
        candidate['cues'][0].update(text=text, speakers=labels)
        candidate['cues'][1]['speakers'] = ['different']
        before = deepcopy(candidate)
        with pytest.raises(ValueError):
            edits.merge_cues(candidate, 0)
        assert candidate == before


def test_cli_split_and_merge_saved_project_without_runtime(project, tmp_path, capsys):
    root = tmp_path / 'library'; root.mkdir()
    original = tmp_path / 'original.json'
    edits.save_project(project, original, private_root=root)
    before = original.read_bytes()
    split = tmp_path / 'split.json'
    merged = tmp_path / 'merged.json'
    base = ['--data-dir', str(root)]
    assert main(base + ['subtitle-split', '--project', str(original), '--cue-id', 'cue-000001',
        '--at', '00:00:00.800', '--text-index', '7', '--output', str(split)]) == 0
    capsys.readouterr()
    split_project, _ = edits.load_project(split)
    assert [row['text'] for row in split_project['cues'][:2]] == ['Добрий ', 'день.']
    assert main(base + ['subtitle-merge', '--project', str(split), '--cue-id', 'cue-000001',
        '--output', str(merged)]) == 0
    capsys.readouterr()
    merged_project, _ = edits.load_project(merged)
    assert merged_project['cues'][0]['text'] == 'Добрий \nдень.'
    assert len(merged_project['cues']) == len(project['cues'])
    assert original.read_bytes() == before and split.exists()


@pytest.mark.parametrize('mode', ['timed_json_edges', 'timed_json_empty'])
def test_editor_retains_complete_source_bridge_timing_contract(prepared_environment, real_protocol_child, mode):
    import runpy
    service, manifest, source, settings = prepared_environment(mode=mode, settings={'output_json': True})
    identity = service.prepare([source], manifest, settings)
    summary = service.run(identity, manifest, timeout=10)
    row = next(item for item in summary['outputs'] if item['format'] == 'json')
    raw = (Path(summary['results_root']) / row['path']).read_bytes()
    transcript = json.loads(raw)
    verified_segments = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/supplied_asr_v43_bridge.py'))['verified_segments']
    verified_segments(dict(transcript, detected_language='uk'), {'language': 'auto'})
    project = edits.from_verified(service, identity, row['path'])
    assert project['duration_ms'] == round(transcript['duration'] * 1000)
    assert project['source']['output_sha256'] == sha256(raw).hexdigest()
    assert [cue['text'] for cue in project['cues']] == [item['text'] for item in transcript['segments']]
    if mode == 'timed_json_edges':
        assert [(cue['start_ms'], cue['end_ms']) for cue in project['cues']] == [(250, 250), (2000, 4750)]
        before = deepcopy(project)
        with pytest.raises(edits.SrtTimingError) as error:
            edits.render(project, 'srt')
        assert error.value.cue_id == project['cues'][0]['id']
        assert json.loads(edits.render(project, 'json')) == before
        corrected = edits.revise_cue(project, 0, text=project['cues'][0]['text'],
                                     start_ms=250, end_ms=251, speakers=[])
        output = edits.render(corrected, 'srt').decode()
        assert '00:00:00,250 --> 00:00:00,251' in output
        assert '00:00:02,000 --> 00:00:04,750' in output
        assert project == before
    else:
        assert project['duration_ms'] == 0 and project['cues'] == []
        assert edits.render(project, 'srt') == b''


def test_retained_tail_has_same_one_second_limit_as_the_worker(project):
    project['cues'][-1]['end_ms'] = project['duration_ms'] + 1000
    assert edits.validate_project(project) is project
    project['cues'][-1]['end_ms'] += 1
    with pytest.raises(ValueError):
        edits.validate_project(project)


def test_empty_timing_interval_never_acquires_an_imported_speaker(project, tmp_path):
    project['cues'][0]['end_ms'] = project['cues'][0]['start_ms']
    path = tmp_path / 'speaker-observation.json'
    path.write_text(json.dumps(observation(project, [dict(speaker='A', start_ms=0, end_ms=3000)])))
    result = edits.import_speakers(project, path)
    assert [cue['speakers'] for cue in result['cues']] == [[], ['A'], []]


@pytest.mark.parametrize('backwards,expected', [(False, 0), (True, 2)])
def test_search_without_selection_starts_at_the_correct_end(project, backwards, expected):
    for cue in project['cues']:
        cue['speakers'] = ['Спільний мовець']
    assert edits.find_cue(project, 'СПІЛЬНИЙ', backwards=backwards) == expected


def test_reverse_search_wraps_and_accepts_empty_project(project):
    for cue in project['cues']:
        cue['speakers'] = ['Мовець']
    assert edits.find_cue(project, 'мовець', after=0, backwards=True) == 2
    assert edits.find_cue(project, 'мовець', after=2, backwards=True) == 1
    assert edits.find_cue(project, 'absent', backwards=True) is None
    project['cues'] = []
    assert edits.find_cue(project, 'мовець', backwards=True) is None


def test_depth_scan_honors_cancel_before_json_parser(monkeypatch):
    raw = b'{"text":"' + b'x' * (3 * 65536) + b'"}'
    calls = []
    def cancelled():
        calls.append(True)
        return len(calls) == 3
    def unexpected(*args, **kwargs):
        pytest.fail('JSON parser must not run after depth scan cancellation')
    monkeypatch.setattr(edits.json, 'loads', unexpected)
    with pytest.raises(InterruptedError):
        edits._decode(raw, cancelled=cancelled)
    assert len(calls) == 3


def test_cancel_after_json_parser_does_not_return_value(monkeypatch):
    stopped = False
    loads = json.loads
    def parse(*args, **kwargs):
        nonlocal stopped
        value = loads(*args, **kwargs)
        stopped = True
        return value
    monkeypatch.setattr(edits.json, 'loads', parse)
    with pytest.raises(InterruptedError):
        edits._decode(b'{"text":"safe"}', cancelled=lambda: stopped)


def test_read_cancels_after_one_bounded_block(tmp_path, monkeypatch):
    import io
    data = b'x' * (3 * 65536)
    path = tmp_path / 'subtitle.json'
    path.write_bytes(data)
    reads = []
    class TrackingStream(io.BytesIO):
        def read(self, size=-1):
            reads.append(size)
            return super().read(size)
    monkeypatch.setattr(edits.jobs, 'verified_reader', lambda path: TrackingStream(data))
    with pytest.raises(InterruptedError):
        edits._read(path, lambda: bool(reads))
    assert reads == [65536]


def test_read_preserves_multiblock_bytes(tmp_path):
    data = ('Українська 😀 English\n' * 20000).encode('utf-8')
    path = tmp_path / 'subtitles.json'
    path.write_bytes(data)
    assert edits._read(path, lambda: False) == data


@pytest.mark.parametrize('raw', [b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}',
                                b'[' * 33 + b'0' + b']' * 33])
def test_existing_json_rejections_remain(raw):
    with pytest.raises(ValueError):
        edits._decode(raw)


def test_depth_scan_preserves_bom_and_escaped_strings_at_block_boundary():
    text = 'x' * 65523 + '\\"{[😀]} Українська'
    raw = b'\xef\xbb\xbf' + json.dumps({'text': text}, ensure_ascii=False).encode('utf-8')
    assert edits._decode(raw) == {'text': text}


def test_load_project_honors_stop_between_read_and_decode(monkeypatch):
    monkeypatch.setattr(edits, '_read', lambda path, cancelled: b'not JSON')
    with pytest.raises(InterruptedError):
        edits.load_project('unused.json', cancelled=lambda: True)


def test_speaker_import_honors_stop_between_read_and_decode(project, monkeypatch):
    before = deepcopy(project)
    stopped = False
    def read(path, cancelled):
        nonlocal stopped
        stopped = True
        return b'not JSON'
    monkeypatch.setattr(edits, '_read', read)
    with pytest.raises(InterruptedError):
        edits.import_speakers(project, 'unused.json', cancelled=lambda: stopped)
    assert project == before


@pytest.mark.parametrize('phase,expected', [
    ('metadata', InterruptedError),
    ('eof', InterruptedError),
    ('limit', InterruptedError),
    ('normal', None),
    ('oversize', ValueError),
    ('settlement_error', RuntimeError),
])
def test_load_project_settles_stop_before_final_read_diagnostics(
        project, tmp_path, monkeypatch, phase, expected):
    from contextlib import contextmanager
    from types import SimpleNamespace

    path = tmp_path / 'субтитри.json'
    raw = edits._bytes(project)
    path.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    stopped, finalized = False, []
    real_regular, real_reader = edits.regular, edits.jobs.verified_reader

    def observe_size(value):
        nonlocal stopped
        info = real_regular(value)
        if phase == 'metadata':
            stopped = True
        if phase == 'limit':
            # A file may grow after the initial size observation.
            return SimpleNamespace(st_size=len(raw) - 1)
        return info

    @contextmanager
    def reader(value):
        nonlocal stopped
        with real_reader(value) as stream:
            class ReadBoundary:
                def read(self, size):
                    nonlocal stopped
                    block = stream.read(size)
                    if ((phase == 'eof' and not block)
                            or (phase == 'limit' and block)):
                        stopped = True
                    return block

            yield ReadBoundary()
            finalized.append(True)
            if ((phase in ('eof', 'limit') and stopped)
                    or phase == 'settlement_error'):
                raise RuntimeError('controlled final identity observation failure')

    with monkeypatch.context() as scoped:
        scoped.setattr(edits, 'regular', observe_size)
        scoped.setattr(edits.jobs, 'verified_reader', reader)
        if phase in ('metadata', 'limit', 'oversize'):
            scoped.setattr(edits, 'MAX_BYTES', len(raw) - 1)
        if expected is None:
            assert edits.load_project(path, cancelled=lambda: stopped) == (project, digest)
        else:
            with pytest.raises(expected):
                edits.load_project(path, cancelled=lambda: stopped)
        if phase in ('eof', 'limit'):
            assert not finalized

    assert path.read_bytes() == raw
    assert edits.load_project(path) == (project, digest)


@pytest.mark.parametrize('kind', ['stop', 'io', 'validation'])
@pytest.mark.parametrize('cleanup_mode', ['normal', 'remove', 'replace'])
def test_edited_export_retains_primary_through_owned_stage_cleanup(
        project, tmp_path, monkeypatch, kind, cleanup_mode):
    root = tmp_path / 'library'
    root.mkdir()
    saved_path = tmp_path / 'Старий проєкт.json'
    saved = edits.save_project(project, saved_path, private_root=root)
    old_bytes = saved_path.read_bytes()
    loaded, digest = edits.load_project(saved_path)
    assert loaded == project and digest == saved['sha256']
    target = tmp_path / 'Субтитри retry'
    stopped = False
    primary = {'stop': None, 'io': OSError('Primary subtitle I/O failure'),
               'validation': ValueError('Primary subtitle validation failure')}[kind]
    sync, remove = edits.jobs._sync_directory, shutil.rmtree
    stages = []
    displaced = tmp_path / 'retained-original-stage'

    def fail_after_sync(path):
        nonlocal stopped
        sync(path)
        if not path.name.startswith('.subtitle-export-'):
            return
        stages.append(path)
        if cleanup_mode == 'replace':
            path.rename(displaced)
            path.mkdir()
            (path / 'foreign.txt').write_bytes(b'Unrelated replacement must survive')
        if kind == 'stop':
            stopped = True
            return
        raise primary

    def fail_stage_remove(path, *args, **kwargs):
        if stages and Path(path) == stages[0]:
            raise OSError('Synthetic owned-stage cleanup failure')
        return remove(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(edits.jobs, '_sync_directory', fail_after_sync)
        if cleanup_mode == 'remove':
            patch.setattr(shutil, 'rmtree', fail_stage_remove)
        with pytest.raises(InterruptedError if kind == 'stop' else type(primary)) as caught:
            edits.export_project(loaded, target, private_root=root, cancelled=lambda: stopped)
        if kind == 'stop':
            assert 'Transcription stopped.' in str(caught.value)
        else:
            assert caught.value is primary
        notes = getattr(caught.value, '__notes__', ())
        assert any('stage cleanup also failed' in note for note in notes) == (cleanup_mode != 'normal')

    assert not target.exists()
    stage, = stages
    retained = None
    if cleanup_mode == 'normal':
        assert not stage.exists()
    elif cleanup_mode == 'replace':
        assert (stage / 'foreign.txt').read_bytes() == b'Unrelated replacement must survive'
        retained = displaced
    else:
        retained = stage
    old_receipt = (retained / 'edited-export.json').read_bytes() if retained else None
    assert saved_path.read_bytes() == old_bytes
    assert edits.load_project(saved_path) == (project, digest)

    stopped = False
    result = edits.export_project(loaded, target, private_root=root, cancelled=lambda: stopped)
    assert result['status'] == 'complete' and result['files'] == 6
    receipt = json.loads((target / 'edited-export.json').read_bytes())
    assert receipt['source'] == project['source'] and receipt['inference_performed'] is False
    assert {row['path'] for row in receipt['outputs']} == {
        'transcript.txt', 'transcript.srt', 'transcript.vtt', 'transcript.json', 'subtitle-project.json'}
    for row in receipt['outputs']:
        raw = (target / row['path']).read_bytes()
        assert len(raw) == row['bytes'] and sha256(raw).hexdigest() == row['sha256']
        expected = (edits._bytes(project) if row['path'] == 'subtitle-project.json'
                    else edits.render(project, Path(row['path']).suffix[1:]))
        assert raw == expected
    assert edits.load_project(target / 'subtitle-project.json')[0] == project
    assert saved_path.read_bytes() == old_bytes
    if retained:
        assert (retained / 'edited-export.json').read_bytes() == old_receipt
    if cleanup_mode == 'replace':
        assert (stage / 'foreign.txt').read_bytes() == b'Unrelated replacement must survive'

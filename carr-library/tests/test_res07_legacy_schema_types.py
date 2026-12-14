"""Inert legacy ASR admission: malformed JSON must raise ValueError, not crash."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from threading import Event

import pytest

from carr_library import legacy_transcription as recovery
from carr_library import legacy_transcription_schema as schema
from tests.storage.legacy_transcription_fixture import canonical_data


BAD = [None, False, 7, 1.5, [], {}]
IDS = ['null', 'bool', 'int', 'float', 'list', 'object']


def admit(saved, path, value):
    name = path.relative_to(saved.root).as_posix()
    return schema.validate(name, json.dumps(value, ensure_ascii=False).encode('utf-8'))


@pytest.mark.parametrize('bad', BAD, ids=IDS)
def test_profile_fingerprint_type(tmp_path, bad):
    saved = canonical_data(tmp_path, complete=True)
    saved.profile['fingerprint'] = bad
    with pytest.raises(ValueError):
        admit(saved, saved.profile_path, saved.profile)


@pytest.mark.parametrize('field', ['retained_path', 'receipt', 'source_id', 'formats'])
@pytest.mark.parametrize('bad', BAD, ids=IDS)
def test_job_field_type(tmp_path, field, bad):
    saved = canonical_data(tmp_path, complete=True)
    if field == 'retained_path':
        saved.job['sources'][0][field] = bad
    else:
        saved.job['results'][0][field] = [bad] if field == 'formats' else bad
    with pytest.raises(ValueError):
        admit(saved, saved.job_root / 'job.json', saved.job)


@pytest.mark.parametrize('formats', [[], ['txt', 'txt'], ['txt', 'bad'], ['txt'] * 10000],
                         ids=['empty', 'duplicate', 'unknown', 'oversized'])
def test_bad_format_inventory(tmp_path, formats):
    saved = canonical_data(tmp_path, complete=True)
    saved.job['results'][0]['formats'] = formats
    with pytest.raises(ValueError):
        admit(saved, saved.job_root / 'job.json', saved.job)


@pytest.mark.parametrize('formats', [['txt'], ['srt', 'vtt'], ['txt', 'srt', 'vtt', 'json']],
                         ids=['single', 'subset', 'all'])
def test_valid_profile_and_job_schema(tmp_path, formats):
    saved = canonical_data(tmp_path, complete=True)
    saved.job['results'][0]['formats'] = formats
    assert admit(saved, saved.profile_path, saved.profile) == saved.profile
    # This is the single-file schema, not a cross-file receipt check.
    assert admit(saved, saved.job_root / 'job.json', saved.job) == saved.job


def _bytes(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('boundary', ['eof', 'close', 'final_stat'])
@pytest.mark.parametrize('edited', [False, True])
def test_historical_read_stop_after_final_retained_observation(tmp_path, monkeypatch, boundary, edited):
    saved = canonical_data(tmp_path, complete=True)
    snapshot = recovery.capture_live(tmp_path, tmp_path)
    row, = recovery.jobs(tmp_path)
    assert row['reference']['archive'] == snapshot.archive_id
    _, resolve = recovery._archive_source(tmp_path, row['reference'])
    relative = (saved.job['edits'][saved.source['id']]['path'] if edited
                else saved.job['results'][0]['receipt'])
    target = resolve('state/transcription/jobs/' + saved.job['id'] + '/' + relative)
    archive = tmp_path / recovery.DIRECTORY
    retained = _bytes(archive)
    live = _bytes(saved.namespace)
    real_reader, real_regular = recovery.verified_reader, recovery.regular
    reads = 0
    stopped = Event()
    trigger = None

    @contextmanager
    def observed(path, **kwargs):
        nonlocal reads
        match = Path(path) == target
        if match:
            reads += 1
        last = match and reads == trigger
        with real_reader(path, **kwargs) as stream:
            class Reader:
                def read(self, *args, **kw):
                    data = stream.read(*args, **kw)
                    if last and boundary == 'eof' and not data:
                        stopped.set()
                    return data

                def __getattr__(self, name):
                    return getattr(stream, name)
            yield Reader() if last else stream
        if last and boundary == 'close':
            stopped.set()

    def regular(path, **kwargs):
        info = real_regular(path, **kwargs)
        if Path(path) == target and reads == trigger and boundary == 'final_stat':
            stopped.set()
        return info

    monkeypatch.setattr(recovery, 'verified_reader', observed)
    expected = recovery.read_transcript(tmp_path, row['reference'], saved.source['id'], edited=edited)
    assert expected['text'] == ('Збережена окрема правка.' if edited else saved.text)
    assert expected['historical'] is True and expected['citation_authority'] is False
    assert reads >= 2
    trigger, reads = reads, 0
    monkeypatch.setattr(recovery, 'regular', regular)
    with pytest.raises(InterruptedError, match='cancelled'):
        recovery.read_transcript(tmp_path, row['reference'], saved.source['id'],
                                 edited=edited, cancelled=stopped.is_set)
    assert stopped.is_set() and reads == trigger
    assert _bytes(archive) == retained and _bytes(saved.namespace) == live
    trigger, reads = None, 0
    stopped.clear()
    assert recovery.read_transcript(tmp_path, row['reference'], saved.source['id'],
                                    edited=edited, cancelled=stopped.is_set) == expected
    assert _bytes(archive) == retained and _bytes(saved.namespace) == live

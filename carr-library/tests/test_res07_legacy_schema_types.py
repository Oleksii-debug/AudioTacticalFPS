"""Inert legacy ASR admission: malformed JSON must raise ValueError, not crash."""
import json

import pytest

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

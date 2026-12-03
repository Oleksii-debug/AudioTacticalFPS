"""Pure saved-ASR authority, including portable output tree conflicts."""
from copy import deepcopy

import pytest

from carr_library.assistant.transcription_model import (
    PROTOCOL, completed_result, export_receipt, job_identity, validate_checkpoint,
)
from carr_library.transcription_receipt import DEFAULT_SETTINGS


def fixture(*, windows=False, paths=('text.txt', 'text.srt')):
    record = {'id': 'a' * 32, 'plan': {'scope': {
        'output_root': r'C:\output' if windows else '/output',
        'max_bytes': 100000, 'max_files': 5,
    }}}
    settings = dict(DEFAULT_SETTINGS, output_srt=True)
    arguments = dict(path=r'C:\input\мовлення.wav' if windows else '/input/мовлення.wav',
                     name='test', runtime_manifest_sha256='b' * 64, settings=settings)
    binding = dict(job_id=job_identity(record['id'], 0), source=arguments['path'],
        size=12, sha256='c' * 64, runtime_manifest_sha256='b' * 64,
        model_sha256='d' * 64, settings=deepcopy(settings),
        destination=r'C:\output\test' if windows else '/output/test')
    summary = dict(protocol=PROTOCOL, run_id='e' * 32, completion_sha256='f' * 64,
        job_config_sha256='1' * 64, runtime_manifest_sha256='b' * 64,
        model_sha256='d' * 64, outputs=[
            dict(path=path, format=fmt, source_indexes=[0], bytes=1, sha256='2' * 64)
            for path, fmt in zip(paths, ('txt', 'srt'))])
    intent = dict(transcription=binding, definition_sha256='3' * 64,
                  transcription_export=export_receipt(binding['job_id'], summary))
    checkpoint = dict(status='complete', intent=intent, result=completed_result(intent))
    return record, arguments, checkpoint


def validate(values):
    record, args, checkpoint = values
    return validate_checkpoint(record, 0, args, checkpoint)


@pytest.mark.parametrize('field,value', [
    ('beam_size', True), ('beam_size', 1.0), ('parallel_files', True),
    ('parallel_files', 1.0), ('output_txt', 1), ('output_srt', 1.0),
    ('vad_filter', 1), ('include_headers', 0), ('output_vtt', 0.0),
    ('multilingual', 0), ('condition_on_previous_text', 1.0),
])
def test_saved_settings_have_exact_reviewed_json_types(field, value):
    values = fixture()
    values[2]['intent']['transcription']['settings'][field] = value
    with pytest.raises(ValueError, match='reviewed plan'):
        validate(values)


@pytest.mark.parametrize('field,value', [
    ('historical', 1), ('historical', 1.0),
    ('runtime_current_verified', 0), ('runtime_current_verified', 0.0),
])
def test_result_flags_have_exact_types(field, value):
    values = fixture()
    values[2]['result'][field] = value
    with pytest.raises(ValueError, match='transcript result'):
        validate(values)


@pytest.mark.parametrize('paths', [
    ('x.txt', 'x.txt/y.srt'),
    ('x.txt', 'X.TXT/y.srt'), ('x.srt/y.txt', 'x.srt'),
    ('A/É.txt', 'a/E\u0301.TXT/x.srt'), ('Straße.txt', 'STRASSE.TXT/x.srt'),
    ('a/B.srt/inner.txt', 'A/b.srt'),
])
@pytest.mark.parametrize('windows', [False, True])
def test_file_directory_conflict_is_refused(paths, windows):
    with pytest.raises(ValueError, match='collide'):
        validate(fixture(windows=windows, paths=paths))


@pytest.mark.parametrize('paths', [
    ('x.txt', 'x.srt'), ('a/x.txt', 'a/x.srt'),
    ('x.txt/y.txt', 'x.srt'), ('x.txt', 'x.txt-extra/y.srt'),
    ('Книга/голос.txt', 'Книга/голос.srt'),
])
@pytest.mark.parametrize('windows', [False, True])
def test_distinct_portable_outputs_are_preserved(paths, windows):
    values = fixture(windows=windows, paths=paths)
    validate(values)
    values[2]['intent']['transcription']['settings'] = dict(reversed(list(
        values[2]['intent']['transcription']['settings'].items())))
    validate(values)


@pytest.mark.parametrize('value', [2, False, '1', None, []])
def test_wrong_reviewed_setting_remains_refused(value):
    values = fixture()
    values[2]['intent']['transcription']['settings']['beam_size'] = value
    with pytest.raises(ValueError):
        validate(values)


@pytest.mark.parametrize('phase', ['prepared', 'export-pending'])
def test_unfinished_checkpoints_can_still_resume(phase):
    values = fixture()
    values[2]['result'] = None
    values[2]['status'] = 'running'
    if phase == 'prepared':
        del values[2]['intent']['transcription_export']
    validate(values)


@pytest.mark.parametrize('windows', [False, True])
def test_all_four_formats_and_exact_artifact_budget(windows):
    record, args, checkpoint = fixture(windows=windows)
    intent = checkpoint['intent']
    args['settings'].update(output_vtt=True, output_json=True)
    intent['transcription']['settings'] = deepcopy(args['settings'])
    intent['transcription_export']['outputs'].extend([
        dict(path=f'Книга/голос.{fmt}', format=fmt, source_indexes=[0], bytes=17, sha256='4' * 64)
        for fmt in ('vtt', 'json')])
    checkpoint['result'] = completed_result(intent)
    artifacts = checkpoint['result']['artifacts']
    scope = record['plan']['scope']
    scope['max_bytes'] = sum(row['size'] for row in artifacts)
    scope['max_files'] = len(artifacts)
    validate((record, args, checkpoint))
    scope['max_bytes'] -= 1
    with pytest.raises(ValueError, match='budget'):
        validate((record, args, checkpoint))
    scope['max_bytes'] += 1
    scope['max_files'] -= 1
    with pytest.raises(ValueError, match='budget'):
        validate((record, args, checkpoint))


@pytest.mark.parametrize('paths', [
    ('report.TXT', 'report.SRT'), ('Книга/голос.Txt', 'Книга/голос.SrT'),
])
@pytest.mark.parametrize('windows', [False, True])
def test_uppercase_suffixes_match_completion_receipt_contract(paths, windows):
    validate(fixture(windows=windows, paths=paths))


@pytest.mark.parametrize('paths', [
    ('Book/a.txt', 'book/b.srt'), ('É/a.txt', 'E\u0301/b.srt'),
    ('Книга/Teil/a.txt', 'Книга/TEIL/b.srt'),
    ('Straße/a.txt', 'STRASSE/b.srt'),
])
@pytest.mark.parametrize('windows', [False, True])
def test_directory_alias_spellings_are_rejected(paths, windows):
    with pytest.raises(ValueError, match='ambiguous spellings'):
        validate(fixture(windows=windows, paths=paths))

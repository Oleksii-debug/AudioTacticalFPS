"""Synthetic, independently pinned batch observations; no model inference."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest
import score_batch_observations as batch
from score_observation import SCHEMA


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pin(path):
    return dict(path=path.name, sha256=digest(path))


def create_case(root, case_id, language, mode, condition, expected, actual,
                *, duration=1000, cues=None, speakers=None):
    media = root / (case_id + '.wav')
    with wave.open(str(media), 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        out.writeframes(bytes(duration * 32))
    return annotations(root, case_id, language, mode, condition, media, expected, actual,
                       duration=duration, cues=cues, speakers=speakers)


def annotations(root, case_id, language, mode, condition, media, expected, actual,
                *, duration=1000, cues=None, speakers=None):
    case = dict(id=case_id, language=language, mode=mode, condition=condition, media=pin(media))
    for i, (role, text) in enumerate((('reference', expected), ('hypothesis', actual))):
        path = root / (case_id + '-' + role + '.json')
        obj = dict(schema=SCHEMA, origin='synthetic_control', role=role, text=text,
                   media_sha256=digest(media), duration_ms=duration,
                   cues=None if cues is None else cues[i], speakers=None if speakers is None else speakers[i])
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
        case[role] = pin(path)
    return case


def manifest(root, cases):
    path = root / 'batch.json'
    path.write_text(json.dumps(dict(schema=batch.SCHEMA, cases=cases)), encoding='utf-8')
    return path


def run(path, **options):
    return batch.score_batch(path, expected_manifest_sha256=digest(path), **options)


def interval(key, label, start, end):
    return {key: label, 'start_ms': start, 'end_ms': end}


@pytest.fixture
def cases(tmp_path):
    return [create_case(tmp_path, 'uk', 'uk', 'manual-uk', 'clean', 'привіт світ', 'привіт'),
            create_case(tmp_path, 'en', 'en', 'auto', 'quiet', 'one two three four', 'one two three four'),
            create_case(tmp_path, 'mixed', 'mixed', 'multilingual', 'noisy', 'hello світ', 'hello world'),
            create_case(tmp_path, 'silent', 'none', 'auto', 'silence', '', 'false words')]


def test_pooled_wer_separate_languages_and_silence(tmp_path, cases):
    report = run(manifest(tmp_path, cases))
    total = report['overall']['wer']
    assert total['reference_words'] == 8 and total['word_errors'] == 4
    assert total['word_error_rate'] == .5 and total['spoken_only_word_error_rate'] == .25
    assert total['zero_reference_insertions'] == 2
    by_language = report['by_language']
    assert by_language['uk']['wer']['word_error_rate'] == .5
    assert by_language['en']['wer']['word_error_rate'] == 0
    assert by_language['mixed']['wer']['word_error_rate'] == .5
    assert by_language['none']['wer']['word_error_rate'] is None
    assert report['by_mode']['auto']['wer']['word_error_rate'] == .5
    assert report['by_language_mode']['en']['auto']['wer']['word_error_rate'] == 0
    assert report['by_media_kind']['pcm']['wer']['reference_words'] == 8
    assert report['overall']['der']['status'] == 'NOT_RUN'
    assert report['inference'] == 'NOT_RUN' and report['acceptance'] == 'NOT_CERTIFIED'
    assert report['scenario_labels'] == 'DECLARED_NOT_VERIFIED'
    assert report['provenance'] == 'DECLARED_NOT_AUTHENTICATED'
    assert report['independent_runs'] == report['model_identity'] == 'NOT_VERIFIED'
    assert report['by_reference_origin']['synthetic_control']['wer']['cases_measured'] == 4
    # Compact report must not repeat private transcript text or paths.
    raw = json.dumps(report, ensure_ascii=False)
    assert 'привіт' not in raw and 'false words' not in raw and str(tmp_path) not in raw


def test_der_and_cue_timing_use_pooled_denominators(tmp_path):
    r = interval('speaker', 'R', 0, 1000)
    h = interval('speaker', 'H', 0, 800)
    extra = interval('speaker', 'Q', 300, 500)
    cues = ([interval('id','one',100,400), interval('id','missing',500,600)],
            [interval('id','one',120,390), interval('id','extra',700,800)])
    first = create_case(tmp_path,'first','en','auto','overlap','a','a',cues=cues,
                        speakers=([r,extra],[h]))
    second = create_case(tmp_path,'second','en','auto','clean',None,None,
                         speakers=([],[interval('speaker','X',0,100)]))
    report = run(manifest(tmp_path,[first,second]))['overall']
    assert report['wer']['cases_measured'] == 1 and report['wer']['cases_not_run'] == 1
    der = report['der']
    assert der['reference_speaker_ms'] == 1200 and der['error_speaker_ms'] == 500
    assert der['der'] == 500/1200 and der['zero_reference_false_alarm_ms'] == 100
    timing = report['cue_timing']
    assert timing['matched_cues'] == 1 and timing['missing_cues'] == timing['extra_cues'] == 1
    assert timing['mean_absolute_boundary_error_ms'] == 15 and timing['max_absolute_boundary_error_ms'] == 20
    assert timing['cases_measured'] == 1 and timing['cases_not_run'] == 1


@pytest.mark.parametrize('bad', ['id','language','mode','condition','extra','duplicate','no_cases','pin','path','alias'])
def test_invalid_manifest_is_rejected(tmp_path,cases,bad):
    if bad == 'id': cases[0]['id'] = 'a b'
    if bad == 'language': cases[0]['language'] = 'unsupported'
    if bad == 'mode': cases[0]['mode'] = 'unknown'
    if bad == 'condition': cases[0]['condition'] = 'unknown'
    if bad == 'extra': cases[0]['unreviewed'] = True
    if bad == 'duplicate': cases[1]['id'] = cases[0]['id']
    if bad == 'no_cases': cases = []
    if bad == 'pin': cases[0]['media']['sha256'] = 'not-a-digest'
    if bad == 'path': cases[0]['media']['path'] = '../outside.wav'
    if bad == 'alias': cases[0]['hypothesis'] = cases[0]['reference']
    with pytest.raises(ValueError):
        run(manifest(tmp_path,cases))


@pytest.mark.parametrize('key',['media','reference','hypothesis'])
def test_expected_digest_is_checked_before_scoring(tmp_path,cases,monkeypatch,key):
    cases[0][key]['sha256'] = '0'*64
    monkeypatch.setattr(batch,'score_pcm',lambda *a,**kw: pytest.fail('Unpinned input reached scorer'))
    with pytest.raises(ValueError,match='digest'):
        run(manifest(tmp_path,cases))


def test_manifest_pin_and_strict_json(tmp_path,cases):
    p = manifest(tmp_path,cases)
    with pytest.raises(ValueError,match='manifest'):
        batch.score_batch(p,expected_manifest_sha256='0'*64)
    p.write_text(p.read_text()[:-1]+',"schema":"'+batch.SCHEMA+'"}')
    with pytest.raises(ValueError,match='Duplicate'):
        run(p)


def test_changed_earlier_case_cannot_be_returned(tmp_path,cases,monkeypatch):
    real = batch.score_pcm
    def modified(media,*a,**kw):
        result = real(media,*a,**kw)
        if Path(media).name == 'en.wav':
            path = tmp_path / cases[0]['hypothesis']['path']
            path.write_bytes(path.read_bytes()+b' ')
        return result
    monkeypatch.setattr(batch,'score_pcm',modified)
    with pytest.raises(ValueError,match='changed'):
        run(manifest(tmp_path,cases))


def test_changed_manifest_cannot_be_returned(tmp_path,cases,monkeypatch):
    p = manifest(tmp_path,cases)
    real = batch.score_pcm
    def modified(*a,**kw):
        result = real(*a,**kw)
        p.write_bytes(p.read_bytes()+b' ')
        return result
    monkeypatch.setattr(batch,'score_pcm',modified)
    with pytest.raises(ValueError,match='changed'):
        run(p)


def test_cancelled_before_processing(tmp_path,cases):
    with pytest.raises(InterruptedError):
        run(manifest(tmp_path,cases),cancelled=lambda:True)


def test_aggregate_byte_budget(tmp_path,cases,monkeypatch):
    monkeypatch.setattr(batch,'MAX_TOTAL_BYTES',1)
    with pytest.raises(ValueError,match='budget'):
        run(manifest(tmp_path,cases))


def test_video_requires_decoder_before_scoring(tmp_path,cases,monkeypatch):
    path = tmp_path/'clip.mp4'; path.write_bytes(b'fake clip')
    cases[0]['media'] = pin(path)
    monkeypatch.setattr(batch,'score_video',lambda *a,**kw: pytest.fail('Missing decoder reached scorer'))
    with pytest.raises(ValueError,match='FFprobe and FFmpeg'):
        run(manifest(tmp_path,cases))


def test_real_mov_pcm_video_batch(tmp_path):
    ffmpeg,ffprobe = shutil.which('ffmpeg'),shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Independent local FFmpeg and FFprobe required for video fixture')
    video = tmp_path/'clip.mov'
    subprocess.run([ffmpeg,'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=32x32:r=25:d=1',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration=1',
                    '-c:v','mpeg4','-c:a','pcm_s16le','-shortest',str(video)],check=True,timeout=20)
    case = annotations(tmp_path,'video','en','auto','clean',video,'hello','hello')
    report = run(manifest(tmp_path,[case]),ffmpeg=ffmpeg,ffprobe=ffprobe)
    assert report['cases'][0]['media_kind'] == 'video'
    assert report['cases'][0]['media_verification'] == 'MEASURED_PCM_FRAMES'
    assert report['overall']['wer']['word_error_rate'] == 0


def test_separate_provenance_groups_are_not_certification(tmp_path, cases):
    case = cases[0]
    for key, origin in (('reference','independent_review'), ('hypothesis','observed_output')):
        path = tmp_path / case[key]['path']
        data = json.loads(path.read_text())
        data['origin'] = origin
        path.write_text(json.dumps(data),encoding='utf-8')
        case[key] = pin(path)
    report = run(manifest(tmp_path,cases))
    assert report['by_reference_origin']['independent_review']['wer']['cases_measured'] == 1
    assert report['by_hypothesis_origin']['synthetic_control']['wer']['cases_measured'] == 3
    assert report['provenance'] == 'DECLARED_NOT_AUTHENTICATED'
    assert report['inference'] == 'NOT_RUN'


def test_cancellation_at_final_pool_is_not_success(tmp_path,cases,monkeypatch):
    real = batch._pool
    calls = 0
    def pool(rows):
        nonlocal calls
        calls += 1
        return real(rows)
    monkeypatch.setattr(batch,'_pool',pool)
    path = manifest(tmp_path,cases)
    run(path)
    final_call, calls = calls, 0
    with pytest.raises(InterruptedError):
        run(path,cancelled=lambda:calls >= final_call)


def test_mutation_during_aggregation_cannot_return_success(tmp_path,cases,monkeypatch):
    real = batch._pool
    def pool(rows):
        result = real(rows)
        path = tmp_path / cases[0]['hypothesis']['path']
        path.write_bytes(path.read_bytes()+b' ')
        return result
    monkeypatch.setattr(batch,'_pool',pool)
    with pytest.raises(ValueError,match='changed'):
        run(manifest(tmp_path,cases))


def test_repeated_inputs_are_explicitly_counted(tmp_path,cases):
    duplicate = dict(cases[0],id='duplicate',mode='auto')
    report = run(manifest(tmp_path,[cases[0],duplicate,cases[1]]))
    assert report['input_reuse'] == dict(cases=3,unique_media_digests=1,
        unique_observation_triples=2,repeated_observation_cases=1)
    assert report['overall']['wer']['cases_measured']==3
    assert report['independent_runs']=='NOT_VERIFIED'


def test_processing_budget_counts_repeated_inputs(tmp_path,cases,monkeypatch):
    repeated = dict(cases[0],id='repeat')
    size = sum((tmp_path/item['path']).stat().st_size for key,item in cases[0].items() if key in batch.INPUTS)
    monkeypatch.setattr(batch,'MAX_TOTAL_CASE_BYTES',size,raising=False)
    monkeypatch.setattr(batch,'score_pcm',lambda *a,**kw:pytest.fail('Oversize repeated workload reached scorer'))
    with pytest.raises(ValueError,match='processing byte budget'):
        run(manifest(tmp_path,[cases[0],repeated]))


# Shared JSON admission: all three qualification inputs use the same depth gate.
@pytest.mark.parametrize('kind', ['annotation', 'supplied', 'batch'])
@pytest.mark.parametrize('depth', [33, 1500])
def test_qualification_json_depth_rejected_before_decode(tmp_path, monkeypatch, kind, depth):
    from score_observation import annotation
    from supplied_json_observation import _read_json
    path = tmp_path / 'deep.json'
    path.write_bytes(b'[' * depth + b'0' + b']' * depth)
    def forbidden(*args, **kwargs):
        pytest.fail('over-depth JSON reached decoder')
    monkeypatch.setattr(json, 'loads', forbidden)
    with pytest.raises(ValueError, match='nested too deeply'):
        if kind == 'annotation':
            annotation(path, 'reference', 'a' * 64, lambda: False)
        elif kind == 'supplied':
            _read_json(path, lambda: False)
        else:
            batch._load(path, digest(path), lambda: False)


@pytest.mark.parametrize('kind', ['annotation', 'supplied', 'batch'])
def test_qualification_json_quoted_brackets_do_not_count_as_depth(tmp_path, kind):
    from score_observation import annotation
    from supplied_json_observation import _read_json
    text = 'Україна " \\ [ {' * 64 + '\\"' + ']' * 64 + ' English'
    path = tmp_path / 'quoted.json'
    if kind == 'annotation':
        row = dict(schema=SCHEMA, role='reference', origin='synthetic_control',
                   media_sha256='a' * 64, duration_ms=1000, text=text,
                   cues=None, speakers=None)
        path.write_text(json.dumps(row, ensure_ascii=False), encoding='utf-8')
        assert annotation(path, 'reference', 'a' * 64, lambda: False)[1] == row
    elif kind == 'supplied':
        row = {'text': text, 'segments': []}
        path.write_text(json.dumps(row, ensure_ascii=False), encoding='utf-8')
        assert _read_json(path, lambda: False)[1] == row
    else:
        path.write_text(json.dumps(dict(schema=batch.SCHEMA, cases=[{'text': text}]),
                                   ensure_ascii=False), encoding='utf-8')
        assert batch._load(path, digest(path), lambda: False)[1] == [{'text': text}]


def test_qualification_json_accepts_exact_depth_limit(tmp_path):
    from supplied_json_observation import _read_json
    path = tmp_path / 'boundary.json'
    path.write_bytes(b'[' * 32 + b'0' + b']' * 32)
    value = _read_json(path, lambda: False)[1]
    for _ in range(32):
        assert type(value) is list and len(value) == 1
        value = value[0]
    assert value == 0


@pytest.mark.parametrize('literal', [b'1e999', b'NaN', b'"\\ud800"', b'{"x":0,"x":1}'])
def test_qualification_batch_rejects_nonfinite_unicode_or_duplicate(tmp_path, literal):
    path = tmp_path / 'invalid.json'
    path.write_bytes(b'{"schema":"res07-observation-batch-v1","cases":[' + literal + b']}')
    with pytest.raises(ValueError):
        batch._load(path, digest(path), lambda: False)


def test_qualification_json_cancellation_inside_preflight(monkeypatch):
    import score_observation as scoring
    # The quoted string spans several scan blocks; no JSON decoder invocation is allowed.
    raw = b'"' + b'x' * (3 * 65536) + b'"'
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 3
    def forbidden(*args, **kwargs):
        pytest.fail('cancelled JSON reached decoder')
    monkeypatch.setattr(json, 'loads', forbidden)
    with pytest.raises(InterruptedError):
        scoring.decode_qualification_json(raw, object_pairs_hook=dict,
                                          parse_constant=lambda value: None, cancelled=cancelled)
    assert calls == 3


def test_qualification_json_escape_across_scan_block():
    from score_observation import decode_qualification_json
    # Opening quote + payload place an escaping backslash at byte 65535.
    raw = b'"' + b'x' * 65534 + b'\\"' + b'[' * 64 + b'"'
    expected = 'x' * 65534 + '"' + '[' * 64
    assert decode_qualification_json(raw, object_pairs_hook=dict,
                                     parse_constant=lambda value: None, cancelled=lambda: False) == expected


def test_qualification_json_normalizes_decoder_recursion_failure(monkeypatch):
    from score_observation import decode_qualification_json
    def fail(*args, **kwargs):
        raise RecursionError('decoder recursion')
    monkeypatch.setattr(json, 'loads', fail)
    with pytest.raises(ValueError, match='nested too deeply'):
        decode_qualification_json(b'[]', object_pairs_hook=dict,
                                  parse_constant=lambda value: None, cancelled=lambda: False)


@pytest.mark.parametrize('kind', ['replace', 'modify', 'remove'])
def test_earlier_input_changed_after_final_digest(tmp_path, cases, monkeypatch, kind):
    p = manifest(tmp_path, cases)
    target = tmp_path / cases[0]['hypothesis']['path']
    original = batch.read_bound
    def read(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        # Manifest is read with retain=True on admission and without retain
        # only after all inputs have passed the final content check.
        if path == p and not kwargs.get('retain', False):
            if kind == 'replace':
                staged = target.with_suffix('.replacement')
                staged.write_bytes(target.read_bytes())
                staged.replace(target)
            elif kind == 'modify':
                target.write_bytes(target.read_bytes() + b' ')
            else:
                target.unlink()
        return result
    monkeypatch.setattr(batch, 'read_bound', read)
    with pytest.raises(ValueError, match='changed'):
        run(p)


def test_same_content_manifest_replacement_is_rejected(tmp_path, cases, monkeypatch):
    p = manifest(tmp_path, cases)
    original = batch._pool
    replaced = False
    def pool(rows):
        nonlocal replaced
        result = original(rows)
        if not replaced:
            staged = p.with_suffix('.replacement')
            staged.write_bytes(p.read_bytes())
            staged.replace(p)
            replaced = True
        return result
    monkeypatch.setattr(batch, '_pool', pool)
    with pytest.raises(ValueError, match='changed'):
        run(p)

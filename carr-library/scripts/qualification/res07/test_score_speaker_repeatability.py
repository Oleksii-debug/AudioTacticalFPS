import hashlib
import itertools
import json
import random
import wave

import pytest
import score_speaker_repeatability as module
from score_speaker_repeatability import compare_speakers, score_repeatability


def row(label, start, end):
    return dict(speaker=label, start_ms=start, end_ms=end)


def compare(a, b):
    return compare_speakers(a, b, duration_ms=1000)


def test_renamed_labels_not_literal():
    a = [row('A', 0, 500), row('B', 500, 1000)]
    b = [row('X', 0, 500), row('Y', 500, 1000)]
    r = compare(a, b)
    assert r['aligned_disagreement'] == 0
    assert r['literal_disagreement'] == 1
    assert r['second_to_first_optimal_mapping'] == {'X':'A', 'Y':'B'}
    assert r['mapping_is_identity_evidence'] is False


def test_label_swap():
    a = [row('A', 0, 500), row('B', 500, 1000)]
    b = [row('B', 0, 500), row('A', 500, 1000)]
    assert compare(a,b)['aligned_disagreement'] == 0
    assert compare(a,b)['literal_disagreement'] == 1


def test_fragmentation_duplicate_and_overlap():
    a = [row('A',0,800), row('B',400,1000)]
    b = [row('A',0,400), row('A',400,800), row('A',200,600), row('B',400,1000)]
    r = compare(a,b)
    assert r['first_speaker_ms'] == r['second_speaker_ms'] == 1400
    assert r['literal_disagreement'] == r['aligned_disagreement'] == 0


def test_split_identity():
    a = [row('A',0,1000)]
    b = [row('A',0,500), row('B',500,1000)]
    r = compare(a,b)
    assert r['aligned_disagreement'] == r['literal_disagreement'] == .5
    assert r['aligned_confusion_speaker_ms'] == 500
    assert r['count_disagreement_speaker_ms'] == 0


def test_missing_overlap():
    a = [row('A',0,1000), row('B',400,1000)]
    b = [row('A',0,1000)]
    r = compare(a,b)
    assert r['aligned_disagreement'] == pytest.approx(600/2600)
    assert r['count_disagreement_speaker_ms'] == 600
    assert r['aligned_confusion_speaker_ms'] == 0
    assert compare(b,a)['aligned_disagreement'] == r['aligned_disagreement']


def test_both_silent_undefined():
    r = compare([],[])
    assert r['aligned_disagreement'] is r['literal_disagreement'] is None


@pytest.mark.parametrize('reverse',[False,True])
def test_one_silent(reverse):
    a,b = [],[row('A',100,200)]
    r = compare(b,a) if reverse else compare(a,b)
    assert r['aligned_disagreement'] == r['literal_disagreement'] == 1


@pytest.mark.parametrize('bad',[[row('A',0,1001)], [row('A',1,1)], [row('',1,2)],
                                [row(str(i),0,1) for i in range(13)]])
def test_existing_validation(bad):
    with pytest.raises(ValueError):
        compare([],bad)


def test_independent_discrete_oracle():
    # Independent brute-force matching over discrete 100-ms frames. Small
    # speaker sets permit every one-to-one assignment, including zero weights.
    rng = random.Random(7011)
    def make():
        rows=[]
        for _ in range(rng.randrange(9)):
            start=rng.randrange(10)
            rows.append(row(rng.choice('ABC'),100*start,100*rng.randrange(start+1,11)))
        return rows
    def frames(rows):
        return [{r['speaker'] for r in rows if r['start_ms'] <= t < r['end_ms']}
                for t in range(0,1000,100)]
    for _ in range(500):
        a,b = make(),make()
        x,y = frames(a),frames(b)
        total=sum(len(p)+len(q) for p,q in zip(x,y))
        literal=sum(len(p&q) for p,q in zip(x,y))
        correct=max(sum(sum(mapping[s] in p for s in q) for p,q in zip(x,y))
                    for perm in itertools.permutations('ABC')
                    for mapping in [dict(zip('ABC',perm))])
        result=compare(a,b)
        assert result['aligned_common_speaker_ms']==100*correct
        assert result['literal_common_speaker_ms']==100*literal
        assert result['aligned_disagreement']==((total-2*correct)/total if total else None)
        assert result['literal_disagreement']==((total-2*literal)/total if total else None)
        assert compare(b,a)['aligned_disagreement']==result['aligned_disagreement']


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path):
    media=tmp_path/'a.wav'
    with wave.open(str(media),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes(b'\0\0'*16000)
    a,b=tmp_path/'a.json',tmp_path/'b.json'
    def write(p, **changes):
        item=dict(schema='res07-observation-v1',role='hypothesis',origin='synthetic_control',
                  media_sha256=digest(media),duration_ms=1000,text=None,cues=None,
                  speakers=[row('A',0,1000)])
        item.update(changes)
        p.write_text(json.dumps(item),encoding='utf-8')
    write(a);write(b,speakers=[row('X',0,1000)])
    def run(**changes):
        options=dict(expected_media_sha256=digest(media),expected_first_sha256=digest(a),
                     expected_second_sha256=digest(b))
        options.update(changes)
        return score_repeatability(media,a,b,**options)
    return media,a,b,write,run


def test_file_binding(case):
    *_,run=case
    r=run()
    assert r['comparison']['aligned_disagreement']==0
    assert r['comparison']['literal_disagreement']==1
    assert r['independent_runs']=='NOT_VERIFIED'
    assert r['accuracy']=='NOT_MEASURED' and r['inference']=='NOT_RUN'


def test_same_bytes_not_proof_of_independence(case):
    _,a,b,_,run=case
    b.write_bytes(a.read_bytes())
    r=run()
    assert r['observation_bytes_identical'] is True
    assert r['independent_runs']=='NOT_VERIFIED'


@pytest.mark.parametrize('changes',[dict(role='reference'),dict(speakers=None),
    dict(media_sha256='0'*64),dict(duration_ms=999),dict(duration_ms=True)])
def test_reject_bad_observations(case,changes):
    _,_,b,write,run=case
    write(b,**changes)
    with pytest.raises(ValueError): run()


@pytest.mark.parametrize('field',['expected_media_sha256','expected_first_sha256','expected_second_sha256'])
def test_reject_wrong_digest(case,field):
    *_,run=case
    with pytest.raises(ValueError): run(**{field:'0'*64})


def test_reject_same_file(case):
    media,a,_,_,_=case
    with pytest.raises(ValueError,match='separate'):
        score_repeatability(media,a,a,expected_media_sha256=digest(media),
                            expected_first_sha256=digest(a),expected_second_sha256=digest(a))


def test_false_pcm_duration(case):
    _,a,b,write,run=case
    write(a,duration_ms=2000);write(b,duration_ms=2000)
    with pytest.raises(ValueError): run()


def test_changed_during_scoring(case,monkeypatch):
    _,_,b,write,run=case
    original=module.compare_speakers
    def mutate(*args,**kwargs):
        result=original(*args,**kwargs)
        write(b,speakers=[])
        return result
    monkeypatch.setattr(module,'compare_speakers',mutate)
    with pytest.raises(ValueError,match='changed'):run()


def test_cancellation(case):
    *_,run=case
    with pytest.raises(InterruptedError): run(cancelled=lambda:True)


def test_cancel_during_literal_overlap(monkeypatch):
    original=module._literal_overlap
    def cancel(a,b,cancelled):return original(a,b,lambda:True)
    monkeypatch.setattr(module,'_literal_overlap',cancel)
    with pytest.raises(InterruptedError):compare([row('A',0,1000)],[row('A',0,1000)])


@pytest.mark.parametrize('suffix', ['mov', 'mp4'])
def test_real_video_repeatability(tmp_path, suffix):
    import shutil
    import subprocess
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Independent local decoder required')
    media = tmp_path / ('clip.' + suffix)
    codec = 'pcm_s16le' if suffix == 'mov' else 'aac'
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=c=black:s=32x32:r=25:d=1', '-f', 'lavfi', '-i',
                    'sine=frequency=440:sample_rate=16000:duration=1', '-c:v', 'mpeg4',
                    '-c:a', codec, '-shortest', str(media)], check=True, timeout=20)
    paths = []
    for i, labels in enumerate(('AB', 'XY')):
        path = tmp_path / f'{i}.json'
        path.write_text(json.dumps(dict(schema='res07-observation-v1', role='hypothesis',
                        origin='synthetic_control', media_sha256=digest(media), duration_ms=1000,
                        text=None, cues=None, speakers=[row(labels[0],0,800),row(labels[1],400,1000)])),
                        encoding='utf-8')
        paths.append(path)
    options = dict(expected_media_sha256=digest(media), expected_first_sha256=digest(paths[0]),
                   expected_second_sha256=digest(paths[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)
    result = score_repeatability(media, *paths, **options)
    assert result['comparison']['aligned_disagreement'] == 0
    assert result['comparison']['literal_disagreement'] == 1
    assert result['comparison']['first_speaker_ms'] == 1400
    assert result['video_verification']['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
    assert result['accuracy'] == 'NOT_MEASURED' and result['independent_runs'] == 'NOT_VERIFIED'
    assert 'pcm_verification' not in result
    # Both original annotations must match the actual media timeline.
    for path in paths:
        data = json.loads(path.read_text()); data['duration_ms'] = 1001
        path.write_text(json.dumps(data), encoding='utf-8')
    options.update(expected_first_sha256=digest(paths[0]), expected_second_sha256=digest(paths[1]))
    with pytest.raises(ValueError, match='duration'):
        score_repeatability(media, *paths, **options)


@pytest.mark.parametrize('options', [{}, {'ffprobe':'ffprobe'}, {'ffmpeg':'ffmpeg'}])
def test_video_requires_both_decoders(case, options):
    media,a,b,_,_ = case
    video = media.with_suffix('.mp4'); media.rename(video)
    with pytest.raises(ValueError, match='FFprobe and FFmpeg'):
        score_repeatability(video,a,b,expected_media_sha256=digest(video),
                            expected_first_sha256=digest(a),expected_second_sha256=digest(b),**options)


def test_video_bad_media_pin_does_not_decode(case, monkeypatch):
    media,a,b,_,_ = case
    video = media.with_suffix('.mov'); media.rename(video)
    # Bind annotation declarations to a wrong pin to exercise actual media validation.
    for path in (a,b):
        data = json.loads(path.read_text()); data['media_sha256'] = '0'*64
        path.write_text(json.dumps(data),encoding='utf-8')
    monkeypatch.setattr(module,'probe_snapshot',lambda *a,**kw: pytest.fail('Unpinned video decoded'))
    with pytest.raises(ValueError,match='SHA-256'):
        score_repeatability(video,a,b,expected_media_sha256='0'*64,
                            expected_first_sha256=digest(a),expected_second_sha256=digest(b),
                            ffprobe='ffprobe',ffmpeg='ffmpeg')


def test_video_corrupt_bytes_rejected(case):
    import shutil
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Independent local decoder required')
    media,a,b,_,_ = case
    video = media.with_suffix('.mov'); media.rename(video)
    with pytest.raises(ValueError):
        score_repeatability(video,a,b,expected_media_sha256=digest(video),
                            expected_first_sha256=digest(a),expected_second_sha256=digest(b),
                            ffprobe=ffprobe,ffmpeg=ffmpeg)


@pytest.mark.parametrize('which', [0, 1])
def test_identical_observation_replacement_during_scoring_is_rejected(case, monkeypatch, which):
    _, a, b, _, run = case
    b.write_bytes(a.read_bytes())
    target = (a, b)[which]
    original = module.compare_speakers
    def replace(*args, **kwargs):
        result = original(*args, **kwargs)
        staged = target.with_suffix('.replacement')
        staged.write_bytes(target.read_bytes())
        staged.replace(target)
        return result
    monkeypatch.setattr(module, 'compare_speakers', replace)
    with pytest.raises(ValueError, match='changed'):
        run()


def test_observation_alias_created_during_scoring_is_rejected(case, monkeypatch):
    import os
    _, a, b, _, run = case
    b.write_bytes(a.read_bytes())
    original = module.compare_speakers
    def alias(*args, **kwargs):
        result = original(*args, **kwargs)
        staged = b.with_suffix('.alias')
        try:
            os.link(a, staged)
        except OSError as error:
            pytest.skip('Hard links unavailable: ' + str(error))
        staged.replace(b)
        return result
    monkeypatch.setattr(module, 'compare_speakers', alias)
    with pytest.raises(ValueError, match='separate'):
        run()


def test_first_observation_replaced_after_its_final_digest(case, monkeypatch):
    _, a, b, _, run = case
    original = module.read_bound
    def mutate(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path == b and not kwargs.get('retain', False):
            staged = a.with_suffix('.replacement')
            staged.write_bytes(a.read_bytes())
            staged.replace(a)
        return result
    monkeypatch.setattr(module, 'read_bound', mutate)
    with pytest.raises(ValueError, match='changed'):
        run()


def test_cancel_before_accessing_missing_observation(case):
    media, a, b, _, _ = case
    pins = dict(expected_media_sha256=digest(media), expected_first_sha256=digest(a),
                expected_second_sha256=digest(b))
    b.unlink()
    with pytest.raises(InterruptedError):
        score_repeatability(media, a, b, cancelled=lambda: True, **pins)


@pytest.mark.parametrize('when', ['during_scoring', 'after_media_digest'])
@pytest.mark.parametrize('same_bytes', [True, False])
def test_media_replaced_during_repeatability(case, monkeypatch, when, same_bytes):
    media, _, second, _, run = case
    def replace_media():
        staged = media.with_suffix('.replacement')
        raw = media.read_bytes()
        staged.write_bytes(raw if same_bytes else raw[:-1] + b'\x01')
        staged.replace(media)
    if when == 'during_scoring':
        original = module.compare_speakers
        def mutate(*args, **kwargs):
            result = original(*args, **kwargs)
            replace_media()
            return result
        monkeypatch.setattr(module, 'compare_speakers', mutate)
    else:
        original = module.read_bound
        def mutate(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path == second and not kwargs.get('retain', False):
                replace_media()
            return result
        monkeypatch.setattr(module, 'read_bound', mutate)
    with pytest.raises(ValueError, match='[Cc]hanged'):
        run()


def test_cancel_after_final_observation_identity_check(case, monkeypatch):
    *_, run = case
    cancelled = False
    original = module._observation_pair
    calls = 0
    def pair(*args, **kwargs):
        nonlocal cancelled, calls
        result = original(*args, **kwargs)
        calls += 1
        if calls == 2:
            cancelled = True
        return result
    monkeypatch.setattr(module, '_observation_pair', pair)
    with pytest.raises(InterruptedError):
        run(cancelled=lambda: cancelled)
    assert calls == 2


def test_real_video_repeatability_selected_audio(tmp_path):
    """Two equal-duration tracks must never share observation authority."""
    import shutil
    import subprocess
    from score_observation import SELECTED_SCHEMA, SELECTED_AUDIO_FIELDS
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Independent local decoder required')
    media = tmp_path / 'two-tracks.mov'
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error',
                    '-f', 'lavfi', '-i', 'color=c=black:s=32x32:r=25:d=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=16000:duration=1',
                    '-map', '0:v:0', '-map', '1:a:0', '-map', '2:a:0',
                    '-c:v', 'mpeg4', '-c:a', 'pcm_s16le', str(media)],
                   check=True, timeout=20)
    media_hash = digest(media)
    bindings = []
    for index in (1, 2):
        pcm = subprocess.check_output([ffmpeg, '-nostdin', '-v', 'error',
                                       '-i', str(media), '-map', '0:' + str(index),
                                       '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
                                      timeout=20)
        assert len(pcm) == 32000
        bindings.append(dict(audio_stream_index=index,
                             decoded_pcm_s16le_sha256=hashlib.sha256(pcm).hexdigest(),
                             decoded_sample_rate_hz=16000, decoded_channels=1,
                             decoded_pcm_frames=16000))
    assert bindings[0]['decoded_pcm_s16le_sha256'] != bindings[1]['decoded_pcm_s16le_sha256']
    assert set(bindings[0]) == set(SELECTED_AUDIO_FIELDS)
    first, second = tmp_path / 'first.json', tmp_path / 'second.json'
    def write(path, binding, labels='AB', **changes):
        item = dict(schema=SELECTED_SCHEMA, role='hypothesis', origin='synthetic_control',
                    media_sha256=media_hash, duration_ms=1000, text=None, cues=None,
                    speakers=[row(labels[0], 0, 800), row(labels[1], 400, 1000)],
                    selected_audio=binding)
        item.update(changes)
        path.write_text(json.dumps(item), encoding='utf-8')
    def run(index, **changes):
        options = dict(expected_media_sha256=media_hash,
                       expected_first_sha256=digest(first), expected_second_sha256=digest(second),
                       ffprobe=ffprobe, ffmpeg=ffmpeg, audio_stream_index=index)
        options.update(changes)
        return score_repeatability(media, first, second, **options)
    for binding in bindings:
        write(first, binding)
        write(second, binding, 'XY')
        result = run(binding['audio_stream_index'])
        assert result['selected_audio'] == binding
        assert result['video_verification']['annotation_binding'] == 'MATCHED_DECLARED_IDENTITY'
        assert result['comparison']['aligned_disagreement'] == 0
        assert result['comparison']['literal_disagreement'] == 1
        assert result['comparison']['first_speaker_ms'] == 1400
        assert result['independent_runs'] == 'NOT_VERIFIED'
        assert result['accuracy'] == 'NOT_MEASURED'
    write(first, bindings[0])
    write(second, bindings[1])
    for index in (1, 2):
        with pytest.raises(ValueError, match='selected audio'):
            run(index)
    for key, wrong in [('audio_stream_index', 2),
                       ('decoded_pcm_s16le_sha256', '0' * 64),
                       ('decoded_sample_rate_hz', 8000), ('decoded_channels', True),
                       ('decoded_pcm_frames', 15999)]:
        write(second, dict(bindings[0], **{key: wrong}))
        with pytest.raises(ValueError, match='selected audio'):
            run(1)
    write(second, bindings[0])
    with pytest.raises(ValueError, match='schema'):
        run(None)
    with pytest.raises(ValueError, match='digest'):
        run(1, expected_second_sha256='0' * 64)
    with pytest.raises(ValueError, match='Selected audio stream'):
        run(0)


@pytest.mark.parametrize('index', [False, True, -1, 65536, 1.0, '1'])
def test_invalid_repeatability_selected_stream_index(case, index):
    media, a, b, _, _ = case
    video = media.with_suffix('.mov')
    media.rename(video)
    with pytest.raises(ValueError, match='absolute stream index'):
        score_repeatability(video, a, b, expected_media_sha256=digest(video),
                            expected_first_sha256=digest(a), expected_second_sha256=digest(b),
                            ffprobe='unused', ffmpeg='unused', audio_stream_index=index)


def test_repeatability_selected_audio_rejects_wav(case):
    *_, run = case
    with pytest.raises(ValueError, match='MOV/MP4'):
        run(audio_stream_index=1)

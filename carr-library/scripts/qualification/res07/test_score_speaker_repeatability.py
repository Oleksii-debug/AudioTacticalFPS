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

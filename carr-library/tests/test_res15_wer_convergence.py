"""Preserve WER while composing known silence and cancellable review."""
import pytest
from carr_library import transcription_quality as q

@pytest.mark.parametrize('recognized,count', [('',0),('!!!',0),('Hello',1),('Привіт world!',2)])
def test_known_silence(recognized,count):
    report=q.review_recognized_words('',recognized,allow_empty_reference=True)
    assert report['reference_words']==0
    assert report['word_error_rate'] is None
    assert report['word_errors']==report['insertions']==count
    assert report['deletions']==report['substitutions']==0
    assert report['matches']==(count==0)

@pytest.mark.parametrize('expected,flag',[('',False),('!!!',True),(' ',True),('',1)])
def test_empty_rejected(expected,flag):
    with pytest.raises(ValueError): q.review_recognized_words(expected,'Hello',allow_empty_reference=flag)

@pytest.mark.parametrize('stop',[1,2,3,4,5,6,7,8,9,10])
def test_cancel_boundaries(stop):
    calls=[]
    def cancelled():
        calls.append(1)
        return len(calls)>=stop
    with pytest.raises(InterruptedError): q.review_recognized_words('a b c d e f g h','a x y z e f g h',cancelled=cancelled)
    assert len(calls)==stop

def test_cancel_before_tokenization(monkeypatch):
    def forbidden(*args): pytest.fail('tokenization after stop')
    monkeypatch.setattr(q,'_words',forbidden)
    with pytest.raises(InterruptedError): q.review_recognized_words('a','b',cancelled=lambda:True)

def test_cancel_after_match_region(monkeypatch):
    original=q.SequenceMatcher.find_longest_match
    stopped=[]
    def match(self,*args,**kwargs):
        value=original(self,*args,**kwargs)
        stopped.append(True)
        return value
    monkeypatch.setattr(q.SequenceMatcher,'find_longest_match',match)
    with pytest.raises(InterruptedError): q.review_recognized_words('a b c','a x c',cancelled=lambda:bool(stopped))
    assert len(stopped)==1

@pytest.mark.parametrize('ref,hyp,errors',[('a b','a b',0),('a b','b a',2),('a b','a',1),('a','a b',1),('a','b',1),('П’ять слів в Украї́ні!',"п'ять слів в Україні.",0),('日本語','日本語',0),('3,14','3,14',0),('a b c','',3)])
def test_old_wer(ref,hyp,errors):
    report=q.review_recognized_words(ref,hyp)
    assert report['word_errors']==errors
    assert report['substitutions']+report['deletions']+report['insertions']==errors
    assert report['word_error_rate']==errors/report['reference_words']

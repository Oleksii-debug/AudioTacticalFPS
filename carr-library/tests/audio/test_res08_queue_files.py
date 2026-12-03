from dataclasses import replace
from hashlib import sha256
import os
import wave

import pytest
from carr_library.audio import playlist as p
from carr_library.audio.jobs import RenderCancelled

PROJECT = 'a' * 32

@pytest.fixture
def retained(tmp_path):
    audio=tmp_path / 'Аудіо'
    assets=audio / 'assets'
    assets.mkdir(parents=True)
    draft=assets / 'draft.wav'
    with wave.open(str(draft),'wb') as target:
        target.setnchannels(2)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(b'\x11\x00\x22\x00'*100)
    raw=draft.read_bytes()
    digest=sha256(raw).hexdigest()
    path=assets / (digest+'.wav')
    draft.rename(path)
    item=p.QueueItem(path.name,'Розділ 1',digest,len(raw),100,16000,2)
    return audio,path,raw,p.QueueState(PROJECT,(item,))


def test_retained_pcm_repeat(retained):
    audio,path,raw,state=retained
    state=replace(state,items=(state.items[0],replace(state.items[0],label='Розділ 2')))
    pins=p.verify_items(audio,p.parse_queue(state.payload(),PROJECT))
    assert len(pins)==2 and pins[0]==pins[1]
    assert path.read_bytes()==raw


def test_missing_retained_pcm(retained):
    audio,path,raw,state=retained
    path.unlink()
    with pytest.raises((OSError,ValueError)):
        p.verify_items(audio,state)


def test_same_size_substitution(retained):
    audio,path,raw,state=retained
    before=path.stat()
    path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
    with pytest.raises(ValueError):
        p.verify_items(audio,state)


def test_truncated_retained_pcm(retained):
    audio,path,raw,state=retained
    path.write_bytes(raw[:-2])
    with pytest.raises(ValueError):
        p.verify_items(audio,state)


def test_hardlink_retained_pcm(retained):
    audio,path,raw,state=retained
    try:
        os.link(path,audio/'assets'/'alias.wav')
    except OSError:
        pytest.skip('Hard links unavailable on this filesystem')
    with pytest.raises(ValueError):
        p.verify_items(audio,state)


def test_wrong_pcm_receipt(retained):
    audio,path,raw,state=retained
    with pytest.raises(ValueError):
        p.verify_items(audio,replace(state,items=(replace(state.items[0],frames=99),)))


def test_cancel_after_final_stamp(retained,monkeypatch):
    audio,path,raw,state=retained
    original=p._stamp
    calls=0
    def stamp(path):
        nonlocal calls
        result=original(path)
        calls+=1
        return result
    monkeypatch.setattr(p,'_stamp',stamp)
    with pytest.raises(RenderCancelled):
        p.verify_items(audio,state,cancelled=lambda:calls>=2)
    assert path.read_bytes()==raw

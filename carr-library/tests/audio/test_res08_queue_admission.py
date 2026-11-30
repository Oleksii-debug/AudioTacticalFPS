import pytest
from carr_library.audio import playlist as p
from carr_library.audio.jobs import RenderCancelled

PROJECT = 'a' * 32
HASH = 'b' * 64

def row(**changes):
    return dict(asset=HASH + '.wav', label='Розділ 1', sha256=HASH,
                bytes=444, frames=100, sample_rate=16000, channels=2) | changes

def payload(*rows):
    value = p.QueueState(PROJECT).payload()
    value['items'] = list(rows)
    return value

@pytest.mark.parametrize('rate', [1, 7999, 192001, 384000])
def test_invalid_rate(rate):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(sample_rate=rate)), PROJECT)

@pytest.mark.parametrize('rate', [8000, 16000, 44100, 96000, 192000])
def test_valid_rate(rate):
    assert p.parse_queue(payload(row(sample_rate=rate)), PROJECT).items[0].sample_rate == rate

@pytest.mark.parametrize('channels,frames,size', [(1,1,44),(2,1,46),(1,100,243),(2,100,443)])
def test_pcm_needs_header(channels, frames, size):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(channels=channels, frames=frames, bytes=size)), PROJECT)

@pytest.mark.parametrize('channels', [1,2])
def test_exact_header_and_data(channels):
    size=44+100*channels*2
    assert p.parse_queue(payload(row(channels=channels,bytes=size)), PROJECT).items[0].bytes == size

@pytest.mark.parametrize('change', [dict(bytes=448),dict(frames=99),dict(sample_rate=44100),dict(channels=1)])
def test_duplicate_geometry_conflict(change):
    with pytest.raises(ValueError):
        p.parse_queue(payload(row(),row(**change)), PROJECT)

def test_duplicate_labels_preserved():
    state=p.parse_queue(payload(row(),row(label='Розділ 2')),PROJECT)
    assert len(state.items)==2 and state.items[0].asset==state.items[1].asset
    assert state.items[0].label != state.items[1].label

def test_cancelled_empty_queue(tmp_path):
    with pytest.raises(RenderCancelled):
        p.verify_items(tmp_path,p.QueueState(PROJECT),cancelled=lambda:True)

def test_cancelled_missing_queue(tmp_path):
    with pytest.raises(RenderCancelled):
        p.inspect_queue(tmp_path,PROJECT,cancelled=lambda:True)

def test_cancel_during_missing_queue_read(tmp_path,monkeypatch):
    flag=False
    def read(path):
        nonlocal flag
        flag=True
        return None,None
    monkeypatch.setattr(p,'_read',read)
    with pytest.raises(RenderCancelled):
        p.inspect_queue(tmp_path,PROJECT,cancelled=lambda:flag)

def test_empty_and_missing_without_cancel(tmp_path):
    assert p.verify_items(tmp_path,p.QueueState(PROJECT))==()
    assert p.inspect_queue(tmp_path,PROJECT) is None

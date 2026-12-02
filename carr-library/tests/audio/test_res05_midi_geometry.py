"""Independent SMF geometry and long score writer regression coverage (no audio backend)."""
import struct
import pytest
from carr_library.audio.music import _write_midi
from carr_library.audio.models import MusicDirection


def parse_score(path):
    data = path.read_bytes()
    assert data[:14] == b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480)
    assert data[14:18] == b'MTrk'
    assert int.from_bytes(data[18:22], 'big') == len(data)-22
    i, tick = 22, 0
    events = []
    while i < len(data):
        delta = 0
        for _ in range(4):
            b = data[i]; i += 1
            delta = (delta << 7) | (b & 127)
            if b < 128:
                break
        else:
            raise AssertionError('invalid VLQ')
        tick += delta
        status = data[i]; i += 1
        if status == 255:
            kind, length = data[i:i+2]; i += 2
            payload = data[i:i+length]; i += length
            events.append((tick, status, kind, payload))
        elif status in (192, 193):
            events.append((tick, status, data[i], None)); i += 1
        else:
            assert status in (128,129,144,145)
            pitch, velocity = data[i:i+2]; i += 2
            assert pitch < 128 and velocity < 128
            events.append((tick,status,pitch,velocity))
    assert i == len(data)
    assert events[-1][1:] == (255,47,b'')
    return events


@pytest.mark.parametrize('rate,tempo', [(8000,30),(22050,137.3),(48000,90),(96000,240)])
@pytest.mark.parametrize('meter', ['3/4','4/4','6/8'])
def test_score_geometry(tmp_path, rate, tempo, meter):
    direction=MusicDirection(meter=meter, instrumentation='strings', key='Eb', mode='minor')
    frames=round(rate*21.125)
    args=dict(frames=frames,sample_rate=rate,mood='bright',tempo=tempo,seed=13,cancelled=lambda:False,direction=direction)
    a,b=tmp_path/'a.mid',tmp_path/'b.mid'
    _write_midi(a,**args); _write_midi(b,**args)
    assert a.read_bytes()==b.read_bytes()
    events=parse_score(a)
    assert events[:5]==[(0,255,81,round(60_000_000/tempo).to_bytes(3,'big')),(0,255,88,bytes((int(meter[0]),2 if meter[-1]=='4' else 3,24,8))),(0,255,89,b'\xfa\x01'),(0,192,48,None),(0,193,48,None)]
    active=set()
    for tick,status,pitch,velocity in events[5:-1]:
        key=(status&15,pitch)
        if status&240==144:
            assert velocity>0 and key not in active
            active.add(key)
        else:
            assert key in active
            active.remove(key)
    assert not active
    assert abs(events[-1][0]-round(frames/rate*tempo/60*480)) <= 1


def test_two_hour_midi_stream(tmp_path):
    path=tmp_path/'long.mid'
    _write_midi(path,frames=7200*48000,sample_rate=48000,mood='energetic',tempo=173.5,seed=19,cancelled=lambda:False,direction=MusicDirection(meter='6/8',genre='electronic'))
    events=parse_score(path)
    assert events[-1][0]==round(7200*173.5/60*480)
    assert 100000 < path.stat().st_size < 5000000

"""Finalized ASF extent: real WMA packets, malformed headers and cancellation."""
import hashlib
import shutil
import struct
import subprocess as sp

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError

def read8(data, pos): return struct.unpack_from('<Q', data, pos)[0]
def set8(data, pos, value): struct.pack_into('<Q',data,pos,value)
def read4(data, pos): return struct.unpack_from('<I',data,pos)[0]
def set4(data, pos, value): struct.pack_into('<I',data,pos,value)

def geometry(b):
    end=read8(b,16); p=30
    while p<end:
        if b[p:p+16]==bytes.fromhex('a1dcab8c47a9cf118ee400c00c205365'): break
        p+=read8(b,p+16)
    assert p<end
    return p,end,read4(b,p+92),read8(b,end+40)

@pytest.fixture(scope='module', params=[(codec,rate,ch,bitrate,seconds) for codec in ('wmav1','wmav2') for rate in (22050,44100,48000) for ch in (1,2) for bitrate in (64,128) for seconds in (1.3,3.1)])
def material(request,tmp_path_factory):
    codec,rate,ch,bitrate,seconds=request.param
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    directory=tmp_path_factory.mktemp('asf'); file=directory/'Українська назва.wma'
    sp.run([ffmpeg,'-hide_banner','-v','error','-f','lavfi','-i',f'sine=frequency=444:sample_rate={rate}:duration={seconds}','-ac',str(ch),'-c:a',codec,'-b:a',f'{bitrate}k','-metadata','title=Тест Ω','-y',str(file)],check=True,capture_output=True,timeout=30)
    b=file.read_bytes();p,e,packet,n=geometry(b)
    assert n>=2 and packet>0 and read8(b,e+16)==50+n*packet
    return b,p,e,packet,n

def transform(material, mode):
    b,p,e,packet,n=material
    b=bytearray(b)
    if mode=='valid': pass
    elif mode=='truncated': b=b[:-packet]
    elif mode=='outer_rewritten':
        b=b[:-packet];set8(b,p+40,len(b))
    elif mode=='both_sizes_rewritten':
        b=b[:-packet];set8(b,p+40,len(b));set8(b,e+16,len(b)-e)
    elif mode=='count_mismatch': set8(b,e+40,n-1)
    elif mode=='both_counts_lowered':
        set8(b,e+40,n-1);set8(b,p+56,n-1)
    elif mode=='data_extra_byte':
        size=read8(b,e+16)
        b[e+size:e+size]=b'\0'
        set8(b,e+16,size+1);set8(b,p+40,len(b))
    elif mode=='inverted_packet_bounds': set4(b,p+92,packet+1)
    elif mode=='data_id_mismatch': b[e+24]^=1
    elif mode=='broadcast':
        set4(b,p+88,1);set8(b,p+40,0);set8(b,p+56,0);set8(b,e+16,0);set8(b,e+40,0)
    else: raise AssertionError(mode)
    return b

@pytest.mark.parametrize('mode',['valid','truncated','outer_rewritten','both_sizes_rewritten','count_mismatch','both_counts_lowered','data_extra_byte','inverted_packet_bounds','data_id_mismatch','broadcast'])
def test_asf_extent(material,mode,tmp_path):
    b=transform(material,mode)
    file=tmp_path/'input.wma';file.write_bytes(b)
    digest=hashlib.sha256(b).digest()
    with file.open('rb') as f:
        f.seek(9)
        if mode in ('valid','broadcast'):
            worker.check_declared_extent(f,'asf',cancelled=lambda:False)
        else:
            with pytest.raises(AudioError,match='ASF extent'):worker.check_declared_extent(f,'asf',cancelled=lambda:False)
        assert f.tell()==9
    assert hashlib.sha256(file.read_bytes()).digest()==digest

@pytest.mark.parametrize('cancel_at',range(1,8))
def test_cancel(material,cancel_at,tmp_path):
    b,*_=material;file=tmp_path/'input.wma';file.write_bytes(b)
    counter=0
    def cancelled():
        nonlocal counter
        counter+=1
        return counter>=cancel_at
    with file.open('rb') as f:
        f.seek(7)
        with pytest.raises(InterruptedError):worker.check_declared_extent(f,'asf',cancelled=cancelled)
        assert f.tell()==7


@pytest.fixture(scope='module')
def asf_read_stop_material(tmp_path_factory):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path_factory.mktemp('asf-read-stop') / 'Україна Ω.wma'
    sp.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i',
            'sine=frequency=444:sample_rate=44100:duration=2', '-c:a', 'wmav2',
            '-b:a', '128k', '-y', str(path)], check=True, capture_output=True, timeout=30)
    original = path.read_bytes()
    return original, *geometry(original)


@pytest.mark.parametrize('mode', ['unknown', 'short-header', 'invalid-object',
                                  'valid-object', 'short-properties', 'valid-properties',
                                  'broadcast', 'invalid-data', 'valid-data'])
def test_stop_after_asf_header_read_before_settlement(asf_read_stop_material, mode, tmp_path):
    original, p, e, packet, n = asf_read_stop_material
    b = bytearray(original)
    if mode == 'unknown':
        b[:16] = b'\0' * 16
    elif mode == 'short-header':
        b = b[:20]
    elif mode == 'invalid-object':
        set8(b, p + 16, 0)
    elif mode == 'broadcast':
        b = transform(asf_read_stop_material, 'broadcast')
    elif mode == 'invalid-data':
        b = transform(asf_read_stop_material, 'data_id_mismatch')
    if mode in ('unknown', 'short-header'):
        target = (0, 30)
    elif mode in ('invalid-object', 'valid-object'):
        target = (p, 24)
    elif mode in ('short-properties', 'valid-properties'):
        target = (p + 24, 80)
    else:
        target = (e, 50)
    source = tmp_path / 'Україна Ω.wma'
    source.write_bytes(b)
    digest = hashlib.sha256(b).digest()

    class StopOnRead:
        stopped = False
        armed = True
        further_reads = 0

        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            position = self.stream.tell()
            if self.stopped:
                self.further_reads += 1
            result = self.stream.read(size)
            if self.armed and (position, size) == target:
                self.stopped = True
                if mode == 'short-properties':
                    return result[:-1]
            return result

    with source.open('rb') as raw:
        raw.seek(7)
        stream = StopOnRead(raw)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, 'asf', cancelled=lambda: stream.stopped)
        assert stream.stopped and stream.further_reads == 0 and raw.tell() == 7
        stream.stopped = stream.armed = False
        if mode in ('short-header', 'invalid-object', 'invalid-data'):
            with pytest.raises(AudioError, match='ASF extent'):
                worker.check_declared_extent(stream, 'asf', cancelled=lambda: stream.stopped)
        else:
            assert worker.check_declared_extent(stream, 'asf', cancelled=lambda: stream.stopped) is None
        assert raw.tell() == 7
    assert hashlib.sha256(source.read_bytes()).digest() == digest

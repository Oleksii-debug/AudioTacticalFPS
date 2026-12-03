"""Reject WAVs whose declared speech differs between wave and FFmpeg."""
import shutil
import struct
import subprocess
import wave
import pytest
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.kx47_voice_profile import _read_wav


def riff_chunk(name, payload, *, pad=True):
    return name + struct.pack('<I', len(payload)) + payload + (b'\0' if pad and len(payload) % 2 else b'')


def fixture(path, width, channels, rate=8000, frames=17, *, fault=None, padded=True):
    align=channels*width
    fmt=struct.pack('<HHIIHH',1,channels,rate,rate*align,align,width*8)
    audio=b'\x11'*(frames*align)
    data=riff_chunk(b'fmt ',fmt)+riff_chunk(b'data',audio,pad=padded)
    if fault=='duplicate_data':
        data+=riff_chunk(b'data',b'\x22'*(frames*align))
    elif fault=='duplicate_fmt':
        data+=riff_chunk(b'fmt ',fmt)
    elif fault=='trailing_short_header':
        data+=b'JUNK'
    elif fault=='truncated_metadata':
        data+=b'JUNK'+struct.pack('<I',20)+b'xx'
    elif fault=='trailing_metadata':
        data+=riff_chunk(b'JUNK',b'x')
    elif fault=='short_riff':
        pass
    declared=len(data)+4-(2 if fault=='short_riff' else 0)
    path.write_bytes(b'RIFF'+struct.pack('<I',declared)+b'WAVE'+data)
    return path


@pytest.mark.parametrize('width',[1,2,3,4])
@pytest.mark.parametrize('channels',[1,2])
@pytest.mark.parametrize('fault',['duplicate_data','duplicate_fmt','trailing_short_header','truncated_metadata','short_riff'])
def test_ambiguous_or_incomplete_container(tmp_path,width,channels,fault):
    path=fixture(tmp_path/'reference.wav',width,channels,fault=fault)
    with pytest.raises(ValueError):
        _read_wav(path)


@pytest.mark.parametrize('width',[1,2,3,4])
@pytest.mark.parametrize('channels',[1,2])
@pytest.mark.parametrize('padded',[False,True])
def test_valid_reference_widths_and_final_padding(tmp_path,width,channels,padded):
    path=fixture(tmp_path/'reference.wav',width,channels,padded=padded)
    _read_wav(path)
    if width!=2:
        with pytest.raises(ValueError):
            wav_info(path)
    else:
        assert wav_info(path).frames==17


@pytest.mark.parametrize('width',[1,2,3,4])
@pytest.mark.parametrize('channels',[1,2])
def test_valid_trailing_metadata(tmp_path,width,channels):
    path=fixture(tmp_path/'reference.wav',width,channels,fault='trailing_metadata')
    _read_wav(path)


def test_native_ffmpeg_and_wave_ambiguous_data(tmp_path):
    binary=shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Native FFmpeg is unavailable')
    path=tmp_path/'ambiguous.wav'
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,24000,0,'NONE','not compressed'))
        stream.writeframes(b'\x11\x00'*72000)
    raw=bytearray(path.read_bytes())
    raw.extend(riff_chunk(b'data',b'\x22\x00'*24000))
    struct.pack_into('<I',raw,4,len(raw)-8)
    path.write_bytes(raw)
    with wave.open(str(path),'rb') as stream:
        assert stream.getnframes()==72000
    decoded=subprocess.run([binary,'-v','error','-i',str(path),'-f','s16le','-acodec','pcm_s16le','-'],
                           capture_output=True,timeout=10)
    # FFmpeg versions may choose different chunks or reject the container.
    # Admission must reject it regardless; record the actual decoder result.
    if decoded.returncode == 0:
        assert len(decoded.stdout) % 2 == 0
    print('Python frames=72000; FFmpeg returncode=',decoded.returncode,
          'frames=',len(decoded.stdout)//2)
    with pytest.raises(ValueError):
        _read_wav(path,minimum=1.5,maximum=60)

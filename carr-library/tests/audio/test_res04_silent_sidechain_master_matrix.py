"""Native positioned mix, exact PCM timing and ducking qualification."""
from array import array
from hashlib import sha256
import math
import shutil
import sys
import wave
import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.clip_audio import mix_tracks
from carr_library.audio.models import SAMPLE_RATES

@pytest.fixture
def ffmpeg():
    path = shutil.which('ffmpeg')
    if not path:
        pytest.skip('Native FFmpeg required')
    return path

def write(path, rate, frames, fn, channels=2):
    values = array('h', (fn(i, c) for i in range(frames) for c in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(values.tobytes())
    return path

def pcm(path, info=None):
    # Python 3.11 wave cannot read valid PCM WAVE_FORMAT_EXTENSIBLE.
    # Reuse the production parser's verified data range; still compare every
    # native output sample and reject an incomplete read.
    info = audio.wav_info(path) if info is None else info
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        data = stream.read(info.data_size)
    assert len(data) == info.data_size == info.frames * info.channels * 2
    return data


def read(path):
    info = audio.wav_info(path)
    assert info.channels == 2
    values = array('h')
    values.frombytes(pcm(path, info))
    if sys.byteorder != 'little':
        values.byteswap()
    return info, values[::2], values[1::2]

@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('track', ['ambience', 'music'])
@pytest.mark.parametrize('length,start,tail', [(1,0,0),(1,1,0),(1,1023,1),(17,0,0),(257,3,11),(1023,1,0),(1024,1023,0),(1025,1024,17)])
def test_silent_dialogue_does_not_duck_positioned_bed(tmp_path, ffmpeg, rate, track, length, start, tail):
    n = length + start + tail
    core = write(tmp_path/'core.wav', rate, n, lambda i,c:0)
    clip = write(tmp_path/'clip.wav', rate, length, lambda i,c:(1000+i%97)*(1 if c==0 else -2))
    paths = (core, clip)
    hashes = [sha256(p.read_bytes()).digest() for p in paths]
    out = tmp_path/'mix.wav'
    mix_tracks(core, [(clip,start,track)], out, ffmpeg=ffmpeg, duck=True)
    info,left,right = read(out)
    assert (info.frames,info.channels,info.rate)==(n,2,rate)
    expected = [0]*start + [1000+i%97 for i in range(length)] + [0]*tail
    assert list(left)==expected
    assert list(right)==[-2*i for i in expected]
    assert [sha256(p.read_bytes()).digest() for p in paths]==hashes

@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('generated_channels', [1,2])
def test_dialogue_bed_reaction_ducking(tmp_path, ffmpeg, rate, generated_channels):
    n=2*rate
    def tone(i, hz, amplitude):
        return round(amplitude*math.sin(2*math.pi*hz*i/rate))
    core=write(tmp_path/'dialogue.wav',rate,n,lambda i,c:tone(i,440,12000) if rate//2<=i<rate else 0)
    ambience=write(tmp_path/'ambience.wav',rate,n,lambda i,c:tone(i,250,1000))
    music=write(tmp_path/'music.wav',rate,n,lambda i,c:tone(i,750,5000),generated_channels)
    reaction=write(tmp_path/'reaction.wav',rate,rate//4,lambda i,c:tone(i,1200,3000))
    paths=(core,ambience,music,reaction)
    hashes=[sha256(p.read_bytes()).digest() for p in paths]
    rows=[(ambience,0,'ambience'),(reaction,rate+rate//4,'sfx')]
    def amplitude(samples,hz,begin,end):
        return abs(sum(samples[i]*complex(math.cos(2*math.pi*hz*i/rate),-math.sin(2*math.pi*hz*i/rate)) for i in range(begin,end)))*2/(end-begin)
    outputs=[]
    for duck in (False,True):
        out=tmp_path/f'mix-{duck}.wav'
        mix_tracks(core,rows,out,ffmpeg=ffmpeg,music=music,music_gain=.5,duck=duck)
        info,left,right=read(out)
        assert (info.frames,info.channels,info.rate)==(n,2,rate)
        assert left==right
        outputs.append(left)
    dry,ducked=outputs
    begin,end=3*rate//4,rate
    dry_music=amplitude(dry,750,begin,end)
    duck_music=amplitude(ducked,750,begin,end)
    assert dry_music>1000 and duck_music < dry_music*.6
    assert amplitude(ducked,440,begin,end)>11000
    assert amplitude(ducked,750,rate//8,3*rate//8)>dry_music*.9
    assert amplitude(ducked,1200,rate+rate//4,rate+rate//2)>2700
    assert [sha256(p.read_bytes()).digest() for p in paths]==hashes
    print(rate, generated_channels, 'music reduction dB',20*math.log10(duck_music/dry_music))

    from carr_library.audio.mastering import process_master, split_master
    from carr_library.audio.models import Effect
    from carr_library.audio.master_loudness import master_loudness_report
    mix_path=tmp_path/'mix-True.wav'
    raw=audio.measure_loudness(mix_path,ffmpeg=ffmpeg)
    assert raw['integrated_lufs'] is not None and raw['true_peak_dbfs'] is not None
    assert raw['true_peak_dbfs']<0
    effects=(Effect('loudness',(('target_lufs',-18),('peak_db',-1))),)
    master=tmp_path/'master.wav'
    process_master(mix_path,master,ffmpeg=ffmpeg,effects=effects)
    info,left,right=read(master)
    assert (info.frames,info.channels,info.rate)==(n,2,rate)
    result=audio.measure_loudness(master,ffmpeg=ffmpeg)
    report=master_loudness_report(effects,1,result)
    assert report['status']=='within_target', report
    assert not audio.measure_peak(master)['clipped']
    folder=tmp_path/'chapters';folder.mkdir()
    cuts=(0,rate//2,rate+1,n)
    chapters=split_master(master,list(zip(cuts,cuts[1:])),folder)
    assert b''.join(map(pcm,chapters))==pcm(master)
    assert [audio.wav_info(p).frames for p in chapters]==[b-a for a,b in zip(cuts,cuts[1:])]
    print(rate, generated_channels, 'raw',raw, 'master',result)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('rf64', ['never', 'always'])
def test_pcm_fixture_reads_native_wav_without_stdlib_reader(tmp_path, ffmpeg, rate, rf64, monkeypatch):
    import subprocess
    expected = [1000 + i % 97 for i in range(1025)]
    source = write(tmp_path/'input.wav', rate, len(expected), lambda i,c:expected[i] if c == 0 else -2*expected[i])
    target = tmp_path/'native.wav'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
                    '-protocol_whitelist', 'file', '-i', str(source), '-c:a', 'pcm_s16le',
                    '-rf64', rf64, '-f', 'wav', '-n', str(target)], check=True, timeout=20)
    assert target.read_bytes()[:4] == (b'RF64' if rf64 == 'always' else b'RIFF')
    # Deliberately disallow stdlib wave reads on all versions, so the 3.11
    # compatibility guarantee is also exercised by newer Python versions.
    def no_wave_reader(*args, **kwargs):
        raise AssertionError('The fixture must not depend on wave.open for native PCM')
    monkeypatch.setattr(wave, 'open', no_wave_reader)
    info, left, right = read(target)
    assert (info.frames, info.rate, info.channels) == (len(expected), rate, 2)
    assert list(left) == expected and list(right) == [-2*i for i in expected]
    assert pcm(target) == pcm(source)

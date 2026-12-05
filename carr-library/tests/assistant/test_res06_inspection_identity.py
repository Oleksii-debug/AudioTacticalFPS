"""Identity, byte budget and cancellation for the finite player.inspect tool."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import io
import wave
import pytest
from carr_library.assistant.models import Scope, Step
from carr_library.assistant.local_tools import execute
from carr_library.audio import ffmpeg, jobs


def pcm(path, *, rate=16000, frames=800, channels=1):
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        out.writeframes(b'\x11\x00' * frames * channels)
    return path


def inspect(path, *, scope=None, cancelled=lambda: False):
    return execute(None, Step('player.inspect', {'path': str(path)}),
                   scope or Scope(input_roots=(path.parent,)), workspace=None,
                   cancelled=cancelled)


@pytest.mark.parametrize('rate,channels,frames', [(8000,1,1),(16000,1,800),(44100,2,900),(48000,2,400000)])
def test_real_pcm_receipt(tmp_path, rate, channels, frames):
    source=pcm(tmp_path/'Запис.wav',rate=rate,channels=channels,frames=frames)
    before=source.read_bytes()
    result=inspect(source)
    assert result['audio']['rate']==rate
    assert result['audio']['channels']==channels
    assert result['audio']['frames']==frames
    assert result['seconds']==frames/rate
    assert result['size']==len(before)
    assert result['sha256']==sha256(before).hexdigest()
    assert result['playback_started'] is False
    assert source.read_bytes()==before


def test_missing_source(tmp_path):
    with pytest.raises((ValueError, FileNotFoundError)):
        inspect(tmp_path/'missing.wav')


def test_source_budget(tmp_path):
    path=pcm(tmp_path/'source.wav')
    with pytest.raises(ValueError):
        inspect(path,scope=Scope(input_roots=(tmp_path,),max_bytes=path.stat().st_size-1))


def test_unapproved_source(tmp_path):
    approved=tmp_path/'approved';approved.mkdir()
    path=pcm(tmp_path/'source.wav')
    with pytest.raises(PermissionError):
        inspect(path,scope=Scope(input_roots=(approved,)))


def test_hardlink_refusal(tmp_path):
    path=pcm(tmp_path/'source.wav');alias=tmp_path/'alias.wav'
    try:
        alias.hardlink_to(path)
    except OSError:
        pytest.skip('hard links unavailable')
    with pytest.raises(ValueError): inspect(path)


def test_header_identity_bound(tmp_path, monkeypatch):
    path=pcm(tmp_path/'source.wav')
    identity=jobs.file_identity(jobs.regular_file(path))
    real=ffmpeg.wav_info
    received=[]
    def header(value, **kwargs):
        received.append(kwargs.get('expected_identity'))
        return real(value, **kwargs)
    monkeypatch.setattr(ffmpeg,'wav_info',header)
    inspect(path)
    assert received==[identity]


def test_header_rejects_replaced_source(tmp_path):
    path=pcm(tmp_path/'source.wav',rate=16000)
    identity=jobs.file_identity(jobs.regular_file(path))
    other=pcm(tmp_path/'other.wav',rate=48000)
    other.replace(path)
    with pytest.raises(RuntimeError,match='changed'):
        ffmpeg.wav_info(path,expected_identity=identity)


@pytest.mark.parametrize('phase',['scope','stat','reader','header'])
def test_cancelled_before_next_io(tmp_path, monkeypatch, phase):
    path=pcm(tmp_path/'source.wav'); scope=Scope(input_roots=(tmp_path,))
    stopped=False
    def stop_here(name):
        nonlocal stopped
        if phase==name: stopped=True
    old_input=Scope.input; old_stat=jobs.regular_file; old_reader=jobs.verified_reader; old_header=ffmpeg.wav_info
    def guard(name):
        if stopped: pytest.fail('Cancelled inspection started '+name)
    def selected(self,value):
        result=old_input(self,value);stop_here('scope');return result
    def stat(value):
        guard('stat');result=old_stat(value);stop_here('stat');return result
    @contextmanager
    def reader(value,**kwargs):
        guard('reader')
        with old_reader(value,**kwargs) as stream:
            stop_here('reader')
            yield SimpleNamespace(read=lambda n: (guard('read'), stream.read(n))[1])
    def header(value,**kwargs):
        guard('header');result=old_header(value,**kwargs);stop_here('header');return result
    monkeypatch.setattr(Scope,'input',selected)
    monkeypatch.setattr(jobs,'regular_file',stat)
    monkeypatch.setattr(jobs,'verified_reader',reader)
    monkeypatch.setattr(ffmpeg,'wav_info',header)
    with pytest.raises(InterruptedError):
        inspect(path,scope=scope,cancelled=lambda:stopped)


def test_hash_reads_only_admitted_bytes(tmp_path, monkeypatch):
    path=pcm(tmp_path/'source.wav');before=path.read_bytes()
    # Controlled reader simulates additional bytes arriving after admission.
    # Native verified_reader independently rejects source mutation at exit.
    calls=[];stream=io.BytesIO(before+b'growth'*200)
    @contextmanager
    def reader(*args,**kwargs):
        yield SimpleNamespace(read=lambda n:(calls.append(n),stream.read(n))[1])
    monkeypatch.setattr(jobs,'verified_reader',reader)
    result=inspect(path)
    assert calls==[len(before)]
    assert result['sha256']==sha256(before).hexdigest()
    assert result['size']==len(before)


def test_short_read_never_yields_receipt(tmp_path,monkeypatch):
    path=pcm(tmp_path/'source.wav'); data=path.read_bytes()[:-2]
    @contextmanager
    def reader(*args,**kwargs): yield io.BytesIO(data)
    monkeypatch.setattr(jobs,'verified_reader',reader)
    with pytest.raises(RuntimeError,match='truncated'):
        inspect(path)


@pytest.mark.parametrize('change', ['replace', 'append', 'remove', 'hardlink', 'unchanged'])
def test_final_nonstopping_probe_preserves_source_authority(tmp_path, monkeypatch, change):
    path = pcm(tmp_path / 'source.wav')
    before = path.read_bytes()
    replacement = pcm(tmp_path / 'replacement.wav', rate=48000)
    old_reader = jobs.verified_reader
    depth, closed, mutated = 0, False, False

    @contextmanager
    def reader(value, **kwargs):
        nonlocal depth, closed
        depth += 1
        try:
            with old_reader(value, **kwargs) as stream:
                yield stream
        finally:
            depth -= 1
            if depth == 0:
                closed = True

    def probe():
        nonlocal mutated
        if closed and not mutated:
            mutated = True
            if change == 'replace':
                replacement.replace(path)
            elif change == 'append':
                with path.open('ab') as stream:
                    stream.write(b'changed')
            elif change == 'remove':
                path.unlink()
            elif change == 'hardlink':
                try:
                    (tmp_path / 'alias.wav').hardlink_to(path)
                except OSError:
                    pytest.skip('hard links unavailable')
        return False

    monkeypatch.setattr(jobs, 'verified_reader', reader)
    if change == 'unchanged':
        result = inspect(path, cancelled=probe)
        assert result['sha256'] == sha256(before).hexdigest()
        assert result['playback_started'] is False
        assert path.read_bytes() == before
    else:
        with pytest.raises((RuntimeError, FileNotFoundError), match='changed|No such file|cannot find'):
            inspect(path, cancelled=probe)
    assert mutated

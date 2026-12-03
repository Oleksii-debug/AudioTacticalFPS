"""Exercise exact staged bytes across the direct OpenVoice child boundary."""
from hashlib import sha256
from pathlib import Path
import os
import wave
import pytest
from carr_library.audio import kx47_voice_profile as adapter
from carr_library.audio import openvoice_npz
from test_openvoice_direct_semantics import toolkit, profile


def pcm(path, value=100, rate=8000, channels=1, width=2):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        sample = value.to_bytes(width, 'little', signed=width != 1)
        stream.writeframes(sample * (rate * 2 * channels))


def operation(toolkit, tmp_path, action, **kwargs):
    root, recording, python = toolkit
    source = tmp_path / 'selected.npz'
    checksum = profile(source)
    output = tmp_path / ('out.npz' if action == 'enroll' else 'out.wav')
    if action == 'enroll':
        call = lambda: adapter.create_voice_profile(root, [recording], output, python=python, **kwargs)
    else:
        call = lambda: adapter.transfer_voice_profile(root, recording, source, output, python=python,
                                                     expected_profile_sha256=checksum, **kwargs)
    return call, output, recording, source


def worker(action, output):
    if action == 'enroll':
        profile(output)
    else:
        pcm(output)


@pytest.mark.parametrize('action,member', [('enroll','1.wav'),('transfer','1.wav'),('transfer','2.npz')])
@pytest.mark.parametrize('mutation', ['replace','rewrite'])
def test_progress_cannot_substitute_staged_input(toolkit,tmp_path,monkeypatch,action,member,mutation):
    called = []
    def progress(message):
        if message.startswith(('Creating','Transferring')):
            path = next(tmp_path.glob('.kx47-*')) / member
            substitute = path.with_suffix('.alternate')
            if member.endswith('.npz'):
                profile(substitute, schema=2)
            else:
                pcm(substitute, value=200)
            if mutation == 'replace':
                os.replace(substitute, path)
            else:
                path.write_bytes(substitute.read_bytes())
    def child(*args, output, **kwargs):
        called.append(True)
        worker(action,output)
    monkeypatch.setattr(adapter,'run_engine',child)
    call,out,recording,source = operation(toolkit,tmp_path,action,progress=progress)
    originals = recording.read_bytes(),source.read_bytes()
    with pytest.raises((ValueError,RuntimeError),match='changed'):
        call()
    assert not called and not out.exists()
    assert (recording.read_bytes(),source.read_bytes()) == originals
    assert not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action,member', [('enroll','1.wav'),('transfer','1.wav'),('transfer','2.npz')])
@pytest.mark.parametrize('restore',[False,True])
def test_staged_input_mutation_inside_child_blocks_publication(toolkit,tmp_path,monkeypatch,action,member,restore):
    def child(*args,output,**kwargs):
        path = output.parent/member
        original = path.read_bytes()
        path.write_bytes(original+b'x')
        if restore:
            path.write_bytes(original)
        worker(action,output)
    monkeypatch.setattr(adapter,'run_engine',child)
    call,out,recording,source = operation(toolkit,tmp_path,action)
    if os.name == 'nt':
        with pytest.raises(PermissionError) as denied:
            call()
        assert Path(denied.value.filename).name == member
    else:
        with pytest.raises(RuntimeError,match='changed'):
            call()
    assert not out.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action',['enroll','transfer'])
@pytest.mark.parametrize('mutation',['replace','rewrite','restore'])
def test_result_cannot_change_between_review_and_receipt(toolkit,tmp_path,monkeypatch,action,mutation):
    monkeypatch.setattr(adapter,'run_engine',lambda *a,output,**k:worker(action,output))
    digest = adapter.digest_file
    changed = False
    def substitute(path,**kwargs):
        nonlocal changed
        # First runtime recheck occurs after the stage geometry/structure review.
        if Path(path).name == 'перенести_голос.py' and not changed:
            stages=list(tmp_path.glob('.kx47-*'))
            if stages:
                result=stages[0]/('result.npz' if action=='enroll' else 'result.wav')
                if result.exists():
                    changed=True
                    previous=result.read_bytes()
                    other=result.with_suffix('.alternate')
                    if action=='enroll': profile(other,schema=2)
                    else: pcm(other,value=0)
                    if mutation=='replace': os.replace(other,result)
                    else:
                        result.write_bytes(other.read_bytes())
                        if mutation=='restore': result.write_bytes(previous)
        return digest(path,**kwargs)
    monkeypatch.setattr(adapter,'digest_file',substitute)
    call,out,_,_=operation(toolkit,tmp_path,action)
    if os.name == 'nt':
        with pytest.raises(PermissionError) as denied:
            call()
        expected = 'result.npz' if action == 'enroll' else 'result.wav'
        assert expected in {Path(p).name for p in (denied.value.filename, denied.value.filename2) if p}
    else:
        with pytest.raises(RuntimeError,match='changed'):
            call()
    assert changed and not out.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action',['enroll','transfer'])
def test_unchanged_staged_inputs_and_output_keep_receipt(toolkit,tmp_path,monkeypatch,action):
    monkeypatch.setattr(adapter,'run_engine',lambda *a,output,**k:worker(action,output))
    call,out,recording,source=operation(toolkit,tmp_path,action)
    result=call()
    assert result['sha256']==sha256(out.read_bytes()).hexdigest()
    assert result['inputs_sha256'][0]==sha256(recording.read_bytes()).hexdigest()
    if action=='transfer': assert result['inputs_sha256'][1]==sha256(source.read_bytes()).hexdigest()
    else: openvoice_npz.check_embedding(out,result['sha256'])
    assert not list(tmp_path.glob('.kx47-*'))

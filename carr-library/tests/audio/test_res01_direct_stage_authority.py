"""Exercise exact staged bytes across the direct OpenVoice child boundary."""
from hashlib import sha256
from pathlib import Path
import os
import wave
import pytest
from carr_library.audio import kx47_voice_profile as adapter
from carr_library.audio import openvoice_npz
from tests.audio.test_openvoice_direct_semantics import toolkit, profile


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


@pytest.mark.parametrize('action,member', [('enroll', adapter._ENCODER),
    ('transfer', adapter._ENCODER), ('transfer', adapter._CONVERTERS[0])])
@pytest.mark.parametrize('mutation', ['rewrite', 'replace', 'remove'])
def test_progress_cannot_substitute_staged_model(toolkit, tmp_path, monkeypatch, action, member, mutation):
    called = []
    def progress(message):
        if message.startswith(('Creating', 'Transferring')):
            path = next(tmp_path.glob('.kx47-*')) / 'models' / 'OpenVoiceV2' / member
            if mutation == 'remove':
                path.unlink()
            elif mutation == 'replace':
                substitute = path.with_suffix('.alternate')
                substitute.write_bytes(b'changed model')
                os.replace(substitute, path)
            else:
                path.write_bytes(b'changed model')
    def child(*args, output, **kwargs):
        called.append(True)
        worker(action, output)
    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, recording, source = operation(toolkit, tmp_path, action, progress=progress)
    original_models = toolkit[0] / 'Моделі' / 'OpenVoiceV2'
    originals = {p.name: p.read_bytes() for p in original_models.iterdir()}
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        call()
    assert not called and not out.exists() and not list(tmp_path.glob('.kx47-*'))
    assert {p.name: p.read_bytes() for p in original_models.iterdir()} == originals


@pytest.mark.parametrize('action,member', [('enroll', adapter._ENCODER),
    ('transfer', adapter._ENCODER), ('transfer', adapter._CONVERTERS[0])])
@pytest.mark.parametrize('restore', [False, True])
def test_staged_model_mutation_inside_child_blocks_publication(toolkit, tmp_path, monkeypatch, action, member, restore):
    def child(*args, output, **kwargs):
        path = output.parent / 'models' / 'OpenVoiceV2' / member
        original = path.read_bytes()
        path.write_bytes(original + b'x')
        if restore:
            path.write_bytes(original)
        worker(action, output)
    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, _, _ = operation(toolkit, tmp_path, action)
    if os.name == 'nt':
        with pytest.raises(PermissionError) as denied:
            call()
        assert Path(denied.value.filename).name == member
    else:
        with pytest.raises(RuntimeError, match='changed'):
            call()
    assert not out.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('timing', ['progress', 'child'])
@pytest.mark.parametrize('mutation', ['add-marker', 'remove-marker', 'add-preferred-converter'])
def test_worker_cannot_select_unreviewed_model_inventory(toolkit, tmp_path, monkeypatch, timing, mutation):
    original_models = toolkit[0] / 'Моделі' / 'OpenVoiceV2'
    if mutation == 'remove-marker':
        (original_models / adapter._OPTIMIZED).touch()
    elif mutation == 'add-preferred-converter':
        (original_models / adapter._CONVERTERS[0]).rename(original_models / adapter._CONVERTERS[1])
    originals = {p.name: p.read_bytes() for p in original_models.iterdir()}
    called = []
    def change(directory):
        if mutation == 'add-marker':
            (directory / adapter._OPTIMIZED).touch()
        elif mutation == 'remove-marker':
            (directory / adapter._OPTIMIZED).unlink()
        else:
            (directory / adapter._CONVERTERS[0]).write_bytes(b'unreviewed higher priority model')
    def progress(message):
        if timing == 'progress' and message.startswith('Transferring'):
            change(next(tmp_path.glob('.kx47-*')) / 'models' / 'OpenVoiceV2')
    def child(*args, output, **kwargs):
        called.append(True)
        if timing == 'child':
            change(output.parent / 'models' / 'OpenVoiceV2')
        worker('transfer', output)
    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, _, _ = operation(toolkit, tmp_path, 'transfer', progress=progress)
    if os.name == 'nt' and timing == 'child' and mutation == 'remove-marker':
        with pytest.raises(PermissionError):
            call()
    else:
        with pytest.raises((ValueError, RuntimeError), match='changed'):
            call()
    assert bool(called) == (timing == 'child')
    assert not out.exists() and not list(tmp_path.glob('.kx47-*'))
    assert {p.name: p.read_bytes() for p in original_models.iterdir()} == originals


@pytest.mark.parametrize('optimized', [False, True])
def test_reviewed_model_inventory_preserves_fallback_converter(toolkit, tmp_path, monkeypatch, optimized):
    root, _, python = toolkit
    directory = root / 'Моделі' / 'OpenVoiceV2'
    (directory / adapter._CONVERTERS[0]).rename(directory / adapter._CONVERTERS[1])
    if optimized:
        (directory / adapter._OPTIMIZED).touch()
    expected = adapter.openvoice_transfer_identity(root, python=python)
    def child(*args, output, **kwargs):
        staged = output.parent / 'models' / 'OpenVoiceV2'
        assert (staged / adapter._OPTIMIZED).exists() is optimized
        assert {p.name for p in staged.iterdir()} == {p.name for p in directory.iterdir()}
        worker('transfer', output)
    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, _, _ = operation(toolkit, tmp_path, 'transfer', expected_runtime=expected)
    result = call()
    assert result['runtime_model'] == {
        'weights': expected['weights'], 'offline_optimized': optimized}
    assert out.exists() and not list(tmp_path.glob('.kx47-*'))

@pytest.mark.parametrize('action', ['enroll', 'transfer'])
@pytest.mark.parametrize('fault', ['replace', 'rewrite', 'stop', 'none'])
def test_publication_first_probe_preserves_reviewed_result(toolkit, tmp_path, monkeypatch, action, fault):
    # The real publisher calls the cancellation callback before it admits its
    # source. A valid but different output at that point must not acquire the
    # digest computed for the original stage by the adapter.
    monkeypatch.setattr(adapter, 'run_engine', lambda *a, output, **k: worker(action, output))
    original_publish = adapter.publish_noreplace
    stage = None
    fired = False

    def cancelled():
        nonlocal fired
        if stage is None or fired:
            return False
        fired = True
        if fault == 'stop':
            return True
        if fault in ('replace', 'rewrite'):
            alternate = stage.with_suffix('.alternate')
            if action == 'enroll':
                profile(alternate, schema=2)
            else:
                pcm(alternate, value=200)
            if fault == 'replace':
                os.replace(alternate, stage)
            else:
                before = stage.stat()
                stage.write_bytes(alternate.read_bytes())
                # Ensure a distinct timestamp even on coarse filesystems.
                os.utime(stage, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        return False

    def publish(source, destination, **kwargs):
        nonlocal stage
        stage = source
        return original_publish(source, destination, **kwargs)

    monkeypatch.setattr(adapter, 'publish_noreplace', publish)
    call, out, recording, source = operation(toolkit, tmp_path, action, cancelled=cancelled)
    originals = recording.read_bytes(), source.read_bytes()
    if fault == 'none':
        receipt = call()
        assert receipt['sha256'] == sha256(out.read_bytes()).hexdigest()
    else:
        expected = InterruptedError if fault == 'stop' else ValueError
        with pytest.raises(expected):
            call()
        assert not out.exists()
    assert fired
    assert (recording.read_bytes(), source.read_bytes()) == originals
    assert not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
def test_publication_first_probe_cannot_redirect_parent(toolkit, tmp_path, monkeypatch, action):
    from carr_library.audio import cleanup

    monkeypatch.setattr(adapter, 'run_engine', lambda *a, output, **k: worker(action, output))
    directory = tmp_path / 'selected-output'
    directory.mkdir()
    original_publish = adapter.publish_noreplace
    stage = None
    fired = False
    saved = tmp_path / 'original-parent'
    replacement = tmp_path / 'replacement-parent'
    staged_bytes = None

    def cancelled():
        nonlocal fired, staged_bytes
        if stage is not None and not fired:
            fired = True
            directory.rename(saved)
            directory.mkdir()
            # Preserve the reviewed stage inode but substitute its parent.
            (saved / stage.parent.name).rename(stage.parent)
            staged_bytes = stage.read_bytes()
            (directory / 'unrelated.bin').write_bytes(b'independent replacement bytes')
        return False

    def publish(source, destination, **kwargs):
        nonlocal stage
        stage = source
        return original_publish(source, destination, **kwargs)

    monkeypatch.setattr(adapter, 'publish_noreplace', publish)
    call, out, recording, source = operation(toolkit, directory, action, cancelled=cancelled)
    originals = recording.read_bytes(), source.read_bytes()
    try:
        with pytest.raises(ValueError, match='parent changed') as caught:
            call()
        assert fired and not out.exists() and not (saved / out.name).exists()
        assert (recording.read_bytes(), (saved / source.name).read_bytes()) == originals
        assert 'KX-47 private scratch cleanup failed; local cleanup is still required.' in caught.value.__notes__
        # The same stage inode under a substituted parent is not authority to
        # recursively delete it. Keep the original error and retained bytes.
        assert stage.is_file() and stage.read_bytes() == staged_bytes
        assert cleanup.retry_retained_private_cleanup() == 1
        assert stage.read_bytes() == staged_bytes
        assert (directory / 'unrelated.bin').read_bytes() == b'independent replacement bytes'
    finally:
        # Restore the exact original identities before the explicit retry.
        # This is test-owned synthetic directory restoration, not automatic
        # product recovery of an arbitrary substituted parent.
        if saved.is_dir():
            if stage is not None and stage.parent.is_dir():
                stage.parent.rename(saved / stage.parent.name)
            directory.rename(replacement)
            saved.rename(directory)
        pending = cleanup.retry_retained_private_cleanup()
    assert pending == 0
    assert not list(directory.glob('.kx47-*'))
    assert not out.exists()
    assert (recording.read_bytes(), source.read_bytes()) == originals
    assert (replacement / 'unrelated.bin').read_bytes() == b'independent replacement bytes'


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
@pytest.mark.parametrize('entry', ['script', 'interpreter'])
@pytest.mark.parametrize('mutation', ['rewrite', 'replace'])
def test_progress_cannot_substitute_entry_file(toolkit, tmp_path, monkeypatch, action, entry, mutation):
    root, _, _ = toolkit
    executable = tmp_path / 'fixture-python.exe'
    executable.write_bytes(b'reviewed synthetic interpreter')
    script = root / 'Інструменти' / 'перенести_голос.py'
    path = script if entry == 'script' else executable
    original = path.read_bytes()
    called = []

    def progress(message):
        if message.startswith(('Creating', 'Transferring')):
            changed = b'x' + original[1:]
            if mutation == 'replace':
                substitute = path.with_suffix('.alternate')
                substitute.write_bytes(changed)
                os.replace(substitute, path)
            else:
                path.write_bytes(changed)

    def child(*args, output, **kwargs):
        called.append(True)
        path.write_bytes(original)  # Old post-child-only check would accept this.
        worker(action, output)

    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, recording, selected = operation((root, toolkit[1], executable), tmp_path, action,
                                                progress=progress)
    inputs = recording.read_bytes(), selected.read_bytes()
    with pytest.raises((ValueError, RuntimeError), match='changed before launch'):
        call()
    assert not called and not out.exists() and not list(tmp_path.glob('.kx47-*'))
    assert (recording.read_bytes(), selected.read_bytes()) == inputs


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
@pytest.mark.parametrize('entry', ['script', 'interpreter'])
def test_entry_reader_rejects_child_rewrite_and_restore(toolkit, tmp_path, monkeypatch, action, entry):
    root, _, _ = toolkit
    executable = tmp_path / 'fixture-python.exe'
    executable.write_bytes(b'reviewed synthetic interpreter')
    path = root / 'Інструменти' / 'перенести_голос.py' if entry == 'script' else executable
    original = path.read_bytes()
    called = []

    def child(*args, output, **kwargs):
        called.append(True)
        path.write_bytes(b'x' + original[1:])
        path.write_bytes(original)
        worker(action, output)

    monkeypatch.setattr(adapter, 'run_engine', child)
    call, out, _, _ = operation((root, toolkit[1], executable), tmp_path, action)
    if os.name == 'nt':
        with pytest.raises(PermissionError):
            call()
    else:
        with pytest.raises(RuntimeError, match='changed'):
            call()
    assert called == [True] and not out.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
@pytest.mark.parametrize('probe', [1, 2])
def test_publication_rejects_same_size_result_with_restored_mtime(toolkit, tmp_path, monkeypatch, action, probe):
    # The actual publisher checks Stop before admission and after flushing.
    # Windows path stat can keep the same creation time, inode, length and
    # mtime after this write. A receipt must still bind the original bytes.
    monkeypatch.setattr(adapter, 'run_engine', lambda *a, output, **k: worker(action, output))
    original_publish = adapter.publish_noreplace
    stage = None
    probes = 0
    fired = False

    def cancelled():
        nonlocal probes, fired
        if stage is None:
            return False
        probes += 1
        if probes != probe:
            return False
        alternate = stage.with_suffix('.alternate')
        if action == 'enroll':
            profile(alternate, schema=2)
        else:
            pcm(alternate, value=200)
        before = stage.stat()
        original = stage.read_bytes()
        replacement = alternate.read_bytes()
        assert len(replacement) == len(original) and replacement != original
        stage.write_bytes(replacement)
        os.utime(stage, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = stage.stat()
        assert (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) == (
            before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        fired = True
        return False

    def publish(source, destination, **kwargs):
        nonlocal stage
        stage = source
        return original_publish(source, destination, **kwargs)

    monkeypatch.setattr(adapter, 'publish_noreplace', publish)
    call, out, recording, selected = operation(toolkit, tmp_path, action, cancelled=cancelled)
    inputs = recording.read_bytes(), selected.read_bytes()
    with pytest.raises((ValueError, RuntimeError), match='changed'):
        call()
    assert fired and not out.exists()
    assert (recording.read_bytes(), selected.read_bytes()) == inputs
    assert not list(tmp_path.glob('.kx47-*'))

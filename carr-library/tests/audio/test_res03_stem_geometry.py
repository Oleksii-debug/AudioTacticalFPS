import wave
from pathlib import Path

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled


def write_pcm(path, frames, rate, channels, sample=0):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample.to_bytes(2, 'little', signed=True) * frames * channels)
    return path, {'frames': frames, 'sample_rate': rate, 'channels': channels}


def make_scene(tmp_path, rate, chapters):
    scene_audio, scene_stems = [], []
    for index in range(chapters):
        frames = 17 + index
        scene_audio.append(write_pcm(tmp_path / f'm{index}.wav', frames, rate, 2))
        stems = {'A': write_pcm(tmp_path / f'a{index}.wav', frames, rate, 2, index + 1)}
        if index % 2 == 0:
            stems['Reaction'] = write_pcm(tmp_path / f'b{index}.wav', frames, rate, 2, -index - 1)
        scene_stems.append(stems)
    return scene_stems, scene_audio


def execute(tmp_path, rate, stems, scenes, *, cancelled=lambda: False, pre_master=False, quiet=None):
    output = tmp_path / 'output'
    output.mkdir()
    if quiet is None:
        quiet = lambda frames: write_pcm(tmp_path / f'quiet-{frames}.wav', frames, rate, 2)
    return production._export_stems(stems, scenes, output, quiet=quiet,
                                    sample_rate=rate, pre_master=pre_master, cancelled=cancelled)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('chapters', [1, 2, 24])
@pytest.mark.parametrize('pre_master', [False, True])
def test_exact_stem_geometry(tmp_path, rate, chapters, pre_master):
    stems, scenes = make_scene(tmp_path, rate, chapters)
    names, labels = execute(tmp_path, rate, stems, scenes, pre_master=pre_master)
    assert names == ['stem-001.wav', 'stem-002.wav']
    suffix = ' (pre-master)' if pre_master else ''
    assert labels == dict(zip(names, ['A' + suffix, 'Reaction' + suffix]))
    for name, label in zip(names, ['A', 'Reaction']):
        expected = b''
        for stem, (_, info) in zip(stems, scenes):
            if label in stem:
                with wave.open(str(stem[label][0]), 'rb') as stream:
                    expected += stream.readframes(info['frames'])
            else:
                expected += b'\0' * info['frames'] * 4
        with wave.open(str(tmp_path / 'output' / name), 'rb') as stream:
            assert (stream.getframerate(), stream.getnchannels()) == (rate, 2)
            assert stream.readframes(stream.getnframes()) == expected


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('index', [0, 11, 23])
@pytest.mark.parametrize('kind', ['short', 'long', 'rate', 'mono'])
def test_reject_inconsistent_part_before_output(tmp_path, rate, index, kind):
    stems, scenes = make_scene(tmp_path, rate, 24)
    frames = scenes[index][1]['frames']
    bad = write_pcm(tmp_path / 'bad.wav', frames + (kind == 'long') - (kind == 'short'),
                    44100 if kind == 'rate' else rate, 1 if kind == 'mono' else 2)
    stems[index]['A'] = bad
    with pytest.raises(RuntimeError, match='chapter geometry'):
        execute(tmp_path, rate, stems, scenes)
    assert not list((tmp_path / 'output').iterdir())


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('delta', [-1, 1])
def test_reject_inventory_length_mismatch(tmp_path, rate, delta):
    stems, scenes = make_scene(tmp_path, rate, 24)
    if delta < 0:
        stems.pop()
    else:
        stems.append(stems[-1])
    with pytest.raises(RuntimeError, match='inventory'):
        execute(tmp_path, rate, stems, scenes)
    assert not list((tmp_path / 'output').iterdir())


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('limit', [1, 5, 15, 30, 60, 90])
def test_stop_inventory_and_part_selection(tmp_path, rate, limit, monkeypatch):
    stems, scenes = make_scene(tmp_path, rate, 24)
    calls = 0
    operations = []
    def stop():
        nonlocal calls
        calls += 1
        return calls >= limit
    def no_concatenate(*args, **kwargs):
        operations.append('concatenate')
        raise AssertionError('cancelled inventory reached concatenate')
    monkeypatch.setattr(production.audio, 'concatenate', no_concatenate)
    with pytest.raises(RenderCancelled):
        execute(tmp_path, rate, stems, scenes, cancelled=stop)
    assert not operations
    assert calls == limit
    assert not list((tmp_path / 'output').iterdir())


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('kind', ['short', 'long', 'rate', 'mono'])
def test_reject_corrupt_assembled_geometry(tmp_path, rate, kind, monkeypatch):
    stems, scenes = make_scene(tmp_path, rate, 2)
    def corrupt(inputs, output, **kwargs):
        frames = sum(info['frames'] for _, info in scenes)
        write_pcm(output, frames + (kind == 'long') - (kind == 'short'),
                  44100 if kind == 'rate' else rate, 1 if kind == 'mono' else 2)
        return output
    monkeypatch.setattr(production.audio, 'concatenate', corrupt)
    with pytest.raises(RuntimeError, match='master geometry'):
        execute(tmp_path, rate, stems, scenes)


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('kind', ['short', 'long', 'rate', 'mono'])
def test_reject_inconsistent_silence(tmp_path, rate, kind):
    stems, scenes = make_scene(tmp_path, rate, 2)
    def quiet(frames):
        return write_pcm(tmp_path / 'bad-quiet.wav', frames + (kind == 'long') - (kind == 'short'),
                         44100 if kind == 'rate' else rate, 1 if kind == 'mono' else 2)
    with pytest.raises(RuntimeError, match='chapter geometry'):
        execute(tmp_path, rate, stems, scenes, quiet=quiet)
    assert not (tmp_path / 'output' / 'stem-002.wav').exists()


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('delta', [1, 5, 10])
def test_reject_compensating_chapter_length_errors(tmp_path, rate, delta):
    stems, scenes = make_scene(tmp_path, rate, 2)
    for i, adjustment in enumerate((delta, -delta)):
        stems[i]['A'] = write_pcm(tmp_path / f'bad{i}.wav', scenes[i][1]['frames'] + adjustment, rate, 2)
    with pytest.raises(RuntimeError, match='chapter geometry'):
        execute(tmp_path, rate, stems, scenes)
    assert not list((tmp_path / 'output').iterdir())


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('trigger', ['quiet', 'concat', 'header'])
def test_stop_after_final_stage_callback(tmp_path, rate, trigger, monkeypatch):
    stems, scenes = make_scene(tmp_path, rate, 2)
    stop = False
    real_concat = production.audio.concatenate
    real_header = production.audio.wav_info
    def quiet(frames):
        nonlocal stop
        result = write_pcm(tmp_path / 'quiet.wav', frames, rate, 2)
        if trigger == 'quiet':
            stop = True
        return result
    def concat(inputs, output, **kwargs):
        nonlocal stop
        result = real_concat(inputs, output, **kwargs)
        if trigger == 'concat':
            stop = True
        return result
    def header(path, **kwargs):
        nonlocal stop
        result = real_header(path, **kwargs)
        if trigger == 'header' and Path(path).name == 'stem-001.wav':
            stop = True
        return result
    monkeypatch.setattr(production.audio, 'concatenate', concat)
    monkeypatch.setattr(production.audio, 'wav_info', header)
    with pytest.raises(RenderCancelled):
        execute(tmp_path, rate, stems, scenes, cancelled=lambda: stop, quiet=quiet)
    assert not (tmp_path / 'output' / 'stem-002.wav').exists()


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('bad_name', ['master.wav', 'stem-001.wav', 'stem-002.wav'])
@pytest.mark.parametrize('kind', ['short', 'long', 'rate', 'mono', 'corrupt'])
def test_reject_existing_hash_valid_wrong_geometry(tmp_path, rate, bad_name, kind):
    import hashlib
    names = ['master.wav', 'stem-001.wav', 'stem-002.wav']
    for name in names:
        frames, hz, channels = 100, rate, 2
        if name == bad_name:
            if kind == 'corrupt':
                (tmp_path / name).write_bytes(b'not audio')
                continue
            frames += (kind == 'long') - (kind == 'short')
            hz = (48000 if rate != 48000 else 44100) if kind == 'rate' else rate
            channels = 1 if kind == 'mono' else 2
        write_pcm(tmp_path / name, frames, hz, channels)
    result = {'frames': 100, 'sample_rate': rate, 'stem_names': names[1:],
              'files': [{'name': name, 'size': (tmp_path / name).stat().st_size,
                         'sha256': hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()} for name in names]}
    # The existing receipt hash checks alone accept every listed artifact.
    assert all(hashlib.sha256((tmp_path / x['name']).read_bytes()).hexdigest() == x['sha256'] for x in result['files'])
    assert not production._completed_stem_geometry_matches(tmp_path, result, rate, cancelled=lambda: False)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('stems', [0, 1, 3])
def test_accept_valid_existing_geometry(tmp_path, rate, stems):
    names = [f'stem-{i+1:03d}.wav' for i in range(stems)]
    for name in ['master.wav', *names]:
        write_pcm(tmp_path / name, 100, rate, 2)
    result = {'frames': 100, 'sample_rate': rate, 'stem_names': names}
    assert production._completed_stem_geometry_matches(tmp_path, result, rate, cancelled=lambda: False)


@pytest.mark.parametrize('rate', [8000, 22050, 48000, 96000])
@pytest.mark.parametrize('limit', [1, 2, 3, 4, 5, 6, 7])
def test_stop_existing_geometry_recheck(tmp_path, rate, limit):
    names = ['stem-001.wav', 'stem-002.wav']
    for name in ['master.wav', *names]:
        write_pcm(tmp_path / name, 100, rate, 2)
    result = {'frames': 100, 'sample_rate': rate, 'stem_names': names}
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= limit
    with pytest.raises(RenderCancelled):
        production._completed_stem_geometry_matches(tmp_path, result, rate, cancelled=stop)
    assert calls == limit

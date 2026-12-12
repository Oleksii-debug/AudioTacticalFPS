"""Exercise the actual complete receipt guard with physical chapter PCM."""
import hashlib
import json
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import _verified_output, parse_script
from carr_library.audio.production_markers import playback_markers

def _wav(path, frames):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, 8000, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00\x01\x00' * frames)

def _fixture(root, marked=True):
    script = '[output format=wav sample_rate=8000 stems=false]\n'
    if marked:
        script += '[marker id=m scene=scene-000002 position=0 label="Review"]\n'
    script += '# First\n[pause 0.1]\n# Second\n[pause 0.1]'
    plan = parse_script(script)
    chapters = [dict(id=scene.id, title=scene.title, sample_rate=8000,
                     start_frame=i*800, end_frame=(i+1)*800)
                for i, scene in enumerate(plan.scenes)]
    records = []
    for name in ('master.wav', 'chapter-000001.wav', 'chapter-000002.wav',
                 'timeline.json', 'subtitles.srt', 'chapters.ffmeta'):
        path = root / name
        if path.suffix == '.wav':
            _wav(path, 1600 if name == 'master.wav' else 800)
        else:
            path.write_text('fixture', encoding='utf-8')
        records.append(dict(name=name, size=path.stat().st_size,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    result = dict(schema_version=1, status='complete', run_key='key',
                  output_name='master.wav', frames=1600, sample_rate=8000,
                  duration_seconds=0.2, stem_names=[], files=records,
                  chapters=chapters)
    if marked:
        result['playback_markers'] = playback_markers(plan, chapters, 1600, lambda: False)
    return plan, result

def _write(root, result):
    (root / 'complete.json').write_text(json.dumps(result), encoding='utf-8')

@pytest.mark.parametrize('fault', ['valid', 'missing', 'label', 'frame', 'bool-frame',
                                  'rebalanced', 'title', 'unmarked-forged', 'legacy'])
def test_verified_output_marker_authority(tmp_path, fault):
    plan, result = _fixture(tmp_path, marked=fault not in ('unmarked-forged', 'legacy'))
    if fault == 'missing':
        result.pop('playback_markers')
    elif fault == 'label':
        result['playback_markers'][0]['label'] = 'Forged'
    elif fault == 'frame':
        result['playback_markers'][0]['frame'] += 1
    elif fault == 'bool-frame':
        result['playback_markers'][0]['frame'] = True
    elif fault == 'rebalanced':
        result['chapters'][0]['end_frame'] += 1
        result['chapters'][1]['start_frame'] += 1
        result['playback_markers'] = playback_markers(plan, result['chapters'], 1600, lambda: False)
    elif fault == 'title':
        result['chapters'][0]['title'] = 'Forged'
    elif fault == 'unmarked-forged':
        result['playback_markers'] = [{'frame': 0, 'label': 'Forged'}]
    _write(tmp_path, result)
    actual = _verified_output(tmp_path, 'key', lambda: False, plan=plan)
    assert actual == (result if fault in ('valid', 'legacy') else None)

def test_stop_during_marker_geometry_propagates(tmp_path, monkeypatch):
    from carr_library.audio import production_markers
    plan, result = _fixture(tmp_path)
    _write(tmp_path, result)
    def stop(*args, **kwargs):
        raise RenderCancelled('Stop marker verification')
    monkeypatch.setattr(production_markers, 'retained_markers_match', stop)
    # The production module imported the same helper by name; bind that entry.
    from carr_library.audio import production
    monkeypatch.setattr(production, 'retained_markers_match', stop)
    with pytest.raises(RenderCancelled):
        _verified_output(tmp_path, 'key', lambda: False, plan=plan)


@pytest.mark.parametrize('fault', ['valid', 'rebalanced', 'title', 'long-pcm', 'short-pcm', 'legacy'])
def test_unmarked_complete_receipt_binds_declared_chapters(tmp_path, fault):
    plan, result = _fixture(tmp_path, marked=False)
    if fault == 'rebalanced':
        result['chapters'][0]['end_frame'] += 1
        result['chapters'][1]['start_frame'] += 1
    elif fault == 'title':
        result['chapters'][0]['title'] = 'Forged'
    elif fault in ('long-pcm', 'short-pcm'):
        name = 'chapter-000001.wav'
        path = tmp_path / name
        _wav(path, 801 if fault == 'long-pcm' else 799)
        record = next(row for row in result['files'] if row['name'] == name)
        record.update(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    elif fault == 'legacy':
        result.pop('chapters')
    _write(tmp_path, result)
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    actual = _verified_output(tmp_path, 'key', lambda: False, plan=plan)
    assert actual == (result if fault in ('valid', 'legacy') else None)
    assert before == {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}


@pytest.mark.parametrize('marked', (False, True))
@pytest.mark.parametrize('identity', ('valid', 'source', 'plan', 'kind', 'labels', 'legacy'))
@pytest.mark.parametrize('chapter_fault', ('valid', 'title', 'rebalanced', 'long-pcm', 'short-pcm'))
def test_provenance_and_measured_chapters_jointly(tmp_path, marked, identity, chapter_fault):
    """Neither matching source identity nor matching chapter PCM substitutes for the other."""
    from carr_library.audio.models import digest

    plan, result = _fixture(tmp_path, marked=marked)
    if identity != 'legacy':
        result.update(source_sha256=plan.source_sha256, plan_sha256=digest(plan.to_dict()),
                      input_kind=plan.input_kind, stem_labels={})
    if identity == 'source':
        result['source_sha256'] = '0' * 64
    elif identity == 'plan':
        result['plan_sha256'] = '0' * 64
    elif identity == 'kind':
        result['input_kind'] = 'unrelated'
    elif identity == 'labels':
        result.pop('stem_labels')
    if chapter_fault == 'title':
        result['chapters'][0]['title'] = 'Forged'
    elif chapter_fault == 'rebalanced':
        result['chapters'][0]['end_frame'] += 1
        result['chapters'][1]['start_frame'] += 1
        if marked:
            result['playback_markers'] = playback_markers(plan, result['chapters'], 1600, lambda: False)
    elif chapter_fault in ('long-pcm', 'short-pcm'):
        name = 'chapter-000001.wav'
        path = tmp_path / name
        _wav(path, 801 if chapter_fault == 'long-pcm' else 799)
        record = next(row for row in result['files'] if row['name'] == name)
        record.update(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    _write(tmp_path, result)
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    actual = _verified_output(tmp_path, 'key', lambda: False, plan=plan)
    expected = result if identity in ('valid', 'legacy') and chapter_fault == 'valid' else None
    assert actual == expected
    assert before == {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}


@pytest.mark.parametrize('marked', (False, True))
@pytest.mark.parametrize('phase', ('master-geometry', 'marker-master', 'chapter-1', 'chapter-2'))
@pytest.mark.parametrize('kind', (TimeoutError, OSError))
def test_retained_pcm_deadline_is_not_corruption(tmp_path, monkeypatch, marked, phase, kind):
    """Distinguish a deadline from invalid PCM at every nested receipt boundary."""
    from carr_library.audio import production

    plan, receipt = _fixture(tmp_path, marked=marked)
    _write(tmp_path, receipt)
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    real_info = production.audio.wav_info
    names = []
    error = kind('Injected one-shot PCM verification failure')
    target = {'master-geometry': 1, 'marker-master': 2, 'chapter-1': 3, 'chapter-2': 4}[phase]

    def read(path):
        names.append(path.name)
        if len(names) == target:
            raise error
        return real_info(path)

    monkeypatch.setattr(production.audio, 'wav_info', read)
    if kind is TimeoutError:
        with pytest.raises(TimeoutError) as caught:
            _verified_output(tmp_path, 'key', lambda: False, plan=plan)
        assert caught.value is error
    else:
        assert _verified_output(tmp_path, 'key', lambda: False, plan=plan) is None
    assert names == ['master.wav', 'master.wav', 'chapter-000001.wav', 'chapter-000002.wav'][:target]
    assert before == {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    monkeypatch.setattr(production.audio, 'wav_info', real_info)
    assert _verified_output(tmp_path, 'key', lambda: False, plan=plan) == receipt


@pytest.mark.parametrize('marked', (False, True))
def test_one_shot_deadline_during_marker_callback_propagates(tmp_path, monkeypatch, marked):
    """A subsequent False cancellation probe must not erase the first deadline."""
    from carr_library.audio import production

    plan, receipt = _fixture(tmp_path, marked=marked)
    _write(tmp_path, receipt)
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    real_verify = production.retained_markers_match
    deadline = TimeoutError('One-shot review deadline')
    calls = []

    def boundary(directory, plan, result, cancelled):
        def stop():
            calls.append(True)
            if len(calls) == 2:
                raise deadline
            return cancelled()
        return real_verify(directory, plan, result, stop)

    monkeypatch.setattr(production, 'retained_markers_match', boundary)
    with pytest.raises(TimeoutError) as caught:
        _verified_output(tmp_path, 'key', lambda: False, plan=plan)
    assert caught.value is deadline
    assert len(calls) == 2
    assert before == {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    monkeypatch.setattr(production, 'retained_markers_match', real_verify)
    assert _verified_output(tmp_path, 'key', lambda: False, plan=plan) == receipt


@pytest.mark.parametrize('fault', ['valid', 'long-chapter', 'short-chapter', 'bad-rate', 'mono'])
def test_legacy_receipt_cannot_bypass_chapter_pcm_validation(tmp_path, fault):
    plan, receipt = _fixture(tmp_path, marked=False)
    receipt.pop('chapters')
    path = tmp_path / 'chapter-000002.wav'
    if fault != 'valid':
        frames = {'long-chapter': 801, 'short-chapter': 799}.get(fault, 800)
        rate = 16000 if fault == 'bad-rate' else 8000
        channels = 1 if fault == 'mono' else 2
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * channels * frames)
        record = next(row for row in receipt['files'] if row['name'] == path.name)
        record.update(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    _write(tmp_path, receipt)
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    assert _verified_output(tmp_path, 'key', lambda: False, plan=plan) == (receipt if fault == 'valid' else None)
    assert before == {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}

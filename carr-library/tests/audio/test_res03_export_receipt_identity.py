"""Receipt identity at the normal book export and saved-completion boundaries."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import copy
import json
import math
import os
import struct
from pathlib import Path
import shutil
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import book_export
from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_plan import encode
from carr_library.audio.models import digest
from carr_library.audio.production import plan_narration
from carr_library.audio.peak_guard import encode_peak_guard


RUN = 'a' * 64


class Book:
    def __init__(self, project):
        self._project = project

    def project(self, index):
        assert index == 1
        return self._project

    def job_id(self, index):
        return 'b' * 32

    def reference(self, index):
        return {'index': index, 'title': 'Розділ'}

    def provenance(self, index):
        return {'part': {'index': index}}


class Broker:
    @contextmanager
    def reserve(self, request, *, operation_id, cancelled, timeout):
        yield SimpleNamespace(cancelled=cancelled, checkpoint=lambda: None)


def fixture(tmp_path, chapters=2, fmt='wav', *, signal=False):
    project = replace(plan_narration('\f'.join(['Текст.'] * chapters), title='Book'),
                      export_stems=False, output_format=fmt)
    plan = Book(project)
    root = tmp_path / 'managed'
    source = root / 'renders' / RUN
    source.mkdir(parents=True)
    names = ['master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta']
    names += [f'chapter-{i:06d}.wav' for i in range(1, chapters + 1)]
    if fmt != 'wav':
        names.append('master.' + fmt)
    files = []
    measurements = guard = None
    chapter_frames = project.sample_rate // 10
    frames = chapter_frames * chapters
    pcm = []
    if signal:
        for chapter in range(chapters):
            frequency = 220 + chapter * 10
            data = bytearray()
            for i in range(chapter_frames):
                sample = round(2000 * math.sin(2 * math.pi * frequency * i / project.sample_rate))
                data.extend(struct.pack('<hh', sample, sample))
            pcm.append(bytes(data))
    else:
        pcm = [b'\x00\x00\x00\x00' * chapter_frames] * chapters
    for name in names:
        path = source / name
        if name.endswith('.wav'):
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((2, 2, project.sample_rate, 0, 'NONE', 'not compressed'))
                stream.writeframes(pcm[int(path.stem.split('-')[1]) - 1]
                                   if name.startswith('chapter-') else b''.join(pcm))
        elif name == 'master.mp3':
            ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
            if not ffmpeg.is_file():
                pytest.skip('Requires an installed FFmpeg executable for the measured MP3 receipt')
            measurements, guard = encode_peak_guard(source / 'master.wav', path,
                                                    ffmpeg=ffmpeg, format='mp3')
        else:
            # Receipt-level fixture only; subtitle quality is not asserted.
            path.write_bytes(('synthetic ' + name).encode())
        files.append({'name': name, 'size': path.stat().st_size,
                      'sha256': sha256(path.read_bytes()).hexdigest()})
    receipt = {'schema_version': 1, 'run_key': RUN, 'status': 'complete',
               'output_name': 'master.' + fmt, 'frames': frames,
               'sample_rate': project.sample_rate, 'duration_seconds': frames / project.sample_rate,
               'stem_names': [], 'stem_labels': {}, 'files': files, 'plan_sha256': digest(project.to_dict()),
               'source_sha256': project.source_sha256, 'input_kind': project.input_kind,
               'extra': {'count': 1}}
    if fmt == 'mp3':
        receipt.update(measurement_artifact='master.wav', encoded_measurements=measurements,
                       encoded_peak_guard=guard)
    (source / 'complete.json').write_bytes(encode(receipt))
    (root / 'render-journal.json').write_bytes(encode({'schema_version': 1, 'state': 'complete',
        'run_key': RUN, 'source_sha256': project.source_sha256}))
    (root / ('plan-' + RUN + '.json')).write_bytes(encode(project.to_dict()))
    parent = tmp_path / 'export'
    parent.mkdir()
    parent, identity = book_export.output_parent(parent, root)
    target = parent / book_export.output_name(plan, 1)
    shutil.copytree(source, target)
    provenance = book_export._provenance(plan, 1, receipt)
    (target / 'book-source.json').write_bytes(encode(provenance))
    return plan, root, source, parent, identity, target, receipt, provenance


def reuse(f, cancelled=lambda: False):
    plan, root, _, parent, identity, _, _, _ = f
    return book_export.export_part(plan, 1, {'run_key': RUN}, root, parent, identity,
                                   broker=Broker(), cancelled=cancelled)


@pytest.mark.parametrize('chapters,fmt', [(1, 'wav'), (3, 'wav'), (2, 'mp3')])
def test_source_reuse_and_saved_completion(tmp_path, chapters, fmt):
    f = fixture(tmp_path, chapters, fmt)
    plan, root, source, _, _, target, receipt, _ = f
    assert book_export._source(plan, 1, {'run_key': RUN}, root, lambda: False) == (source, receipt)
    assert reuse(f)['reused'] is True
    out = BookAudioService._saved_completion(None, plan, 1, root, broker=Broker(),
                                              cancelled=lambda: False, source_guard=lambda: None)
    assert out['run_key'] == RUN
    assert Path(out['output']) == source / receipt['output_name']
    assert (target / 'complete.json').read_bytes() == encode(receipt)


@pytest.mark.parametrize('damage', ['missing_measurements', 'wrong_hash', 'missing_guard', 'wrong_decision'])
def test_mp3_receipt_rejects_missing_or_inconsistent_measurement(tmp_path, damage):
    f = fixture(tmp_path, 2, 'mp3')
    plan, root, source, _, _, _, receipt, _ = f
    changed = copy.deepcopy(receipt)
    if damage == 'missing_measurements':
        changed.pop('encoded_measurements')
    elif damage == 'wrong_hash':
        changed['encoded_measurements']['sha256'] = '0' * 64
    elif damage == 'missing_guard':
        changed.pop('encoded_peak_guard')
    else:
        changed['encoded_peak_guard']['status'] = 'not-a-valid-decision'
    marker = source / 'complete.json'
    marker.write_bytes(encode(changed))
    with pytest.raises(ValueError, match='completed managed audio differs'):
        book_export._source(plan, 1, {'run_key': RUN}, root, lambda: False)
    assert marker.read_bytes() == encode(changed)


@pytest.mark.parametrize('field,value', [('quotation_authority', 0), ('quotation_authority', 0.0),
    ('index', True), ('index', 1.0), ('count', True), ('count', 1.0)])
def test_changed_json_types_are_not_receipt_identity(tmp_path, field, value):
    f = fixture(tmp_path)
    target, receipt, provenance = f[-3:]
    if field == 'count':
        changed = copy.deepcopy(receipt)
        changed['extra'][field] = value
        assert changed == receipt
        path = target / 'complete.json'
    else:
        changed = copy.deepcopy(provenance)
        if field == 'index':
            changed['reference'][field] = value
        else:
            changed[field] = value
        assert changed == provenance
        path = target / 'book-source.json'
    path.write_bytes(encode(changed))
    with pytest.raises(ValueError):
        reuse(f)
    assert path.read_bytes() == encode(changed)


def test_formatting_does_not_change_identity(tmp_path):
    f = fixture(tmp_path)
    (f[-3] / 'book-source.json').write_text(json.dumps(f[-1], indent=2, ensure_ascii=True), encoding='utf-8')
    assert reuse(f)['reused'] is True


def test_stop_after_verification_does_not_sync_export(tmp_path, monkeypatch):
    f = fixture(tmp_path)
    flag = [False]
    synced = []
    original = book_export._verified_output
    def verify(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path == f[-3]:
            flag[0] = True
        return result
    monkeypatch.setattr(book_export, '_verified_output', verify)
    monkeypatch.setattr(book_export, '_sync_directory', synced.append)
    with pytest.raises(InterruptedError):
        reuse(f, lambda: flag[0])
    assert not synced


@pytest.mark.parametrize('original_value,changed_value', [(1, True), (1, 1.0), (0, False), (0, 0.0)])
def test_new_export_rejects_source_receipt_type_change_during_copy(
        tmp_path, monkeypatch, original_value, changed_value):
    f = fixture(tmp_path)
    plan, root, source, parent, identity, target, receipt, _ = f
    shutil.rmtree(target)
    receipt['extra']['count'] = original_value
    marker = source / 'complete.json'
    marker.write_bytes(encode(receipt))
    original = book_export._source
    calls = []

    def source_review(*args, **kwargs):
        calls.append(True)
        if len(calls) == 2:
            changed = copy.deepcopy(receipt)
            changed['extra']['count'] = changed_value
            assert changed == receipt and encode(changed) != encode(receipt)
            marker.write_bytes(encode(changed))
        return original(*args, **kwargs)

    monkeypatch.setattr(book_export, '_source', source_review)
    with pytest.raises(ValueError, match='accepted production changed during export'):
        reuse(f)
    assert len(calls) == 2
    assert not target.exists()
    assert not list(parent.glob('.book-export-*'))
    assert type(json.loads(marker.read_bytes())['extra']['count']) is type(changed_value)
    for row in receipt['files']:
        assert sha256((source / row['name']).read_bytes()).hexdigest() == row['sha256']


def test_new_export_accepts_source_receipt_formatting_only(tmp_path, monkeypatch):
    f = fixture(tmp_path)
    _, _, source, parent, _, target, receipt, provenance = f
    shutil.rmtree(target)
    original = book_export._source
    calls = []

    def source_review(*args, **kwargs):
        calls.append(True)
        if len(calls) == 2:
            (source / 'complete.json').write_text(
                json.dumps(receipt, indent=2, ensure_ascii=True), encoding='utf-8')
        return original(*args, **kwargs)

    monkeypatch.setattr(book_export, '_source', source_review)
    result = reuse(f)
    assert result['status'] == 'complete' and result['reused'] is False
    assert len(calls) == 2
    assert not list(parent.glob('.book-export-*'))
    assert encode(json.loads((target / 'complete.json').read_bytes())) == encode(receipt)
    assert encode(json.loads((target / 'book-source.json').read_bytes())) == encode(provenance)
    for row in receipt['files']:
        assert sha256((target / row['name']).read_bytes()).hexdigest() == row['sha256']
    assert reuse(f)['reused'] is True


@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('change', ['type', 'value', 'format', 'pcm'])
def test_book_export_rechecks_source_after_destination_review(
        tmp_path, monkeypatch, existing, change):
    f = fixture(tmp_path)
    _, _, source, parent, _, target, receipt, provenance = f
    if not existing:
        shutil.rmtree(target)
    marker = source / 'complete.json'
    original = book_export._existing
    calls = []

    def snapshot(directory):
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}

    before = snapshot(target) if existing else None

    def review(*args, **kwargs):
        original(*args, **kwargs)
        calls.append(True)
        changed = copy.deepcopy(receipt)
        if change == 'type':
            changed['extra']['count'] = True
        elif change == 'value':
            changed['extra']['count'] = 2
        elif change == 'pcm':
            path = source / 'master.wav'
            data = bytearray(path.read_bytes())
            data[-1] ^= 1
            path.write_bytes(data)
        if change == 'format':
            marker.write_text(json.dumps(changed, indent=3), encoding='utf-8')
        else:
            marker.write_bytes(encode(changed))

    monkeypatch.setattr(book_export, '_existing', review)
    if change == 'format':
        result = reuse(f)
        assert result['status'] == 'complete' and result['reused'] is existing
        assert encode(json.loads((target / 'complete.json').read_bytes())) == encode(receipt)
        assert encode(json.loads((target / 'book-source.json').read_bytes())) == encode(provenance)
    else:
        with pytest.raises(ValueError, match='accepted production changed|completed managed audio differs'):
            reuse(f)
        assert target.exists() is existing
    assert len(calls) == 1
    assert not list(parent.glob('.book-export-*'))
    if existing:
        assert snapshot(target) == before
    for row in receipt['files']:
        actual = sha256((source / row['name']).read_bytes()).hexdigest()
        assert (actual != row['sha256']) is (change == 'pcm' and row['name'] == 'master.wav')


@pytest.mark.parametrize('point,damage', [
    ('directory', False), ('inventory', False),
    ('complete.json', False), ('complete.json', True),
    ('book-source.json', False), ('book-source.json', True),
    ('verify', False), ('verify', True), ('sync', False), ('none', False),
])
def test_export_receipt_stop_between_validation_steps(tmp_path, monkeypatch, point, damage):
    """Physical files with controlled verification/stop boundaries; no codec claim."""
    path = tmp_path / 'book'
    path.mkdir()
    receipt = {'run_key': RUN, 'files': [{'name': 'master.wav'}]}
    provenance = {'quotation_authority': False}
    with wave.open(str(path / 'master.wav'), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00' * 160)
    (path / 'complete.json').write_bytes(encode(receipt))
    (path / 'book-source.json').write_bytes(encode(provenance))
    before = {p.name: sha256(p.read_bytes()).hexdigest() for p in path.iterdir()}
    events = []
    stopped = False
    seen = 0
    project = object()
    original_directory = book_export.checked_directory
    original_regular = book_export.regular_file
    original_read = book_export.read_json
    original_sync = book_export._sync_directory

    def observe(name):
        nonlocal stopped
        events.append(name)
        if point == name:
            stopped = True

    def directory(p):
        value = original_directory(p)
        observe('directory')
        return value

    def regular(p):
        nonlocal seen
        value = original_regular(p)
        seen += 1
        observe('inventory' if seen == 3 else 'file')
        return value

    def read(p, *, limit):
        value = original_read(p, limit=limit)
        observe(p.name)
        return {'changed': True} if damage and point == p.name else value

    content_query = lambda: False

    def verify(p, key, cancelled, *, plan, book_source, content_cancelled):
        assert content_cancelled is content_query
        assert p == path and key == RUN and plan is project and book_source is provenance
        observe('verify')
        return {'changed': True} if damage and point == 'verify' else receipt

    def sync(p):
        original_sync(p)
        observe('sync')

    monkeypatch.setattr(book_export, 'checked_directory', directory)
    monkeypatch.setattr(book_export, 'regular_file', regular)
    monkeypatch.setattr(book_export, 'read_json', read)
    monkeypatch.setattr(book_export, '_verified_output', verify)
    monkeypatch.setattr(book_export, '_sync_directory', sync)
    expected = ['directory', 'file', 'file', 'inventory',
                'complete.json', 'book-source.json', 'verify', 'sync']
    if point == 'none':
        book_export._existing(path, receipt, provenance, lambda: stopped, project=project,
                              content_cancelled=content_query)
    else:
        with pytest.raises(InterruptedError, match='Book export verification cancelled'):
            book_export._existing(path, receipt, provenance, lambda: stopped, project=project,
                              content_cancelled=content_query)
        expected = expected[:expected.index(point) + 1]
    assert events == expected
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in path.iterdir()} == before



def test_native_mp3_new_export_and_reuse_twelve_chapters(tmp_path):
    """Encode actual nonzero, distinct synthetic PCM; this is not speech inference."""
    f = fixture(tmp_path, 12, 'mp3', signal=True)
    _, _, source, parent, _, target, receipt, provenance = f

    def read_pcm(path):
        with wave.open(str(path), 'rb') as stream:
            assert stream.getnchannels() == 2 and stream.getsampwidth() == 2
            assert stream.getframerate() == receipt['sample_rate']
            return stream.readframes(stream.getnframes())

    chapters = [read_pcm(source / f'chapter-{i:06d}.wav') for i in range(1, 13)]
    assert len(set(chapters)) == 12 and all(any(pcm) for pcm in chapters)
    assert read_pcm(source / 'master.wav') == b''.join(chapters)
    assert receipt['encoded_measurements']['sha256'] == sha256((source / 'master.mp3').read_bytes()).hexdigest()
    before = {p.name: sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
    shutil.rmtree(target)
    result = reuse(f)
    assert result['status'] == 'complete' and result['reused'] is False
    assert reuse(f)['reused'] is True
    assert not list(parent.glob('.book-export-*'))
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in source.iterdir()} == before
    for row in receipt['files']:
        assert sha256((target / row['name']).read_bytes()).hexdigest() == row['sha256']
    assert encode(json.loads((target / 'complete.json').read_bytes())) == encode(receipt)
    assert encode(json.loads((target / 'book-source.json').read_bytes())) == encode(provenance)


@pytest.mark.parametrize('location', ['source', 'target'])
@pytest.mark.parametrize('damage', ['truncated', 'same-size'])
def test_native_mp3_changed_encoded_bytes_are_not_reused(tmp_path, location, damage):
    f = fixture(tmp_path, 12, 'mp3', signal=True)
    _, _, source, parent, _, target, _, _ = f
    path = (source if location == 'source' else target) / 'master.mp3'
    data = path.read_bytes()
    stat = path.stat()
    if damage == 'truncated':
        changed = data[:-1]
    else:
        changed = data[:-1] + bytes([data[-1] ^ 1])
    path.write_bytes(changed)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    before = {p: sha256(p.read_bytes()).hexdigest()
              for directory in (source, target) for p in directory.iterdir()}
    with pytest.raises(ValueError):
        reuse(f)
    assert {p: sha256(p.read_bytes()).hexdigest()
            for directory in (source, target) for p in directory.iterdir()} == before
    assert path.read_bytes() == changed
    assert not list(parent.glob('.book-export-*'))

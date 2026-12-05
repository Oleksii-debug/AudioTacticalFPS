"""A completed render may not assert a different plan, source or input kind."""
import hashlib
import itertools
import json
import wave

import pytest

from carr_library.audio.models import digest
from carr_library.audio.production import _verified_output, parse_script

FIELDS = ('source_sha256', 'plan_sha256', 'input_kind')
PRESENCE = tuple(itertools.product((False, True), repeat=len(FIELDS)))


def make_receipt(root, *, chapters=2, with_book=False):
    script = '[output format=wav sample_rate=8000 stems=false]\n' + '\n'.join(
        f'# Chapter {i+1}\nAlice: Текст {i+1}.' for i in range(chapters))
    plan = parse_script(script)
    frames = chapters * 80
    names = ['master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta']
    names += [f'chapter-{i+1:06d}.wav' for i in range(chapters)]
    records = []
    for name in names:
        path = root / name
        if path.suffix == '.wav':
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((2, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00\x00\x01\x00' * (80 if name.startswith('chapter-') else frames))
        else:
            path.write_text('fixture', encoding='utf-8')
        raw = path.read_bytes()
        records.append(dict(name=name, size=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    receipt = dict(schema_version=1, run_key='key', status='complete', output_name='master.wav',
                   frames=frames, sample_rate=8000, duration_seconds=frames/8000,
                   stem_names=[], stem_labels={}, files=records)
    correct = dict(source_sha256=plan.source_sha256, plan_sha256=digest(plan.to_dict()),
                   input_kind=plan.input_kind)
    book = {'part': {'index': 1}} if with_book else None
    if book is not None:
        (root / 'book-source.json').write_text(json.dumps(book), encoding='utf-8')
    return plan, receipt, correct, book


def verify(root, plan, data, book):
    marker = root / 'complete.json'
    marker.write_text(json.dumps(data), encoding='utf-8')
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in root.iterdir()}
    result = _verified_output(root, 'key', lambda: False, plan=plan, book_source=book)
    assert {p.name: hashlib.sha256(p.read_bytes()).digest() for p in root.iterdir()} == before
    return result


@pytest.mark.parametrize('chapters', (1, 3))
@pytest.mark.parametrize('with_book', (False, True))
@pytest.mark.parametrize('presence', PRESENCE)
def test_correct_or_legacy_identity(tmp_path, chapters, with_book, presence):
    plan, receipt, correct, book = make_receipt(tmp_path, chapters=chapters, with_book=with_book)
    receipt.update({field: correct[field] for field, present in zip(FIELDS, presence) if present})
    assert verify(tmp_path, plan, receipt, book) == receipt


@pytest.mark.parametrize('with_book', (False, True))
@pytest.mark.parametrize('field', FIELDS)
@pytest.mark.parametrize('bad', (None, True, 1, [], {}, '', '0' * 64, 'narration'))
@pytest.mark.parametrize('other_fields', (False, True))
def test_present_identity_cannot_disagree(tmp_path, with_book, field, bad, other_fields):
    plan, receipt, correct, book = make_receipt(tmp_path, with_book=with_book)
    if other_fields:
        receipt.update(correct)
    assert bad != correct[field]
    receipt[field] = bad
    assert verify(tmp_path, plan, receipt, book) is None


@pytest.mark.parametrize('with_book', (False, True))
def test_changed_source_with_same_geometry_is_not_same_plan(tmp_path, with_book):
    plan, receipt, correct, book = make_receipt(tmp_path, with_book=with_book)
    receipt.update(correct)
    changed = parse_script('[output format=wav sample_rate=8000 stems=false]\n'
                           '# Chapter 1\nAlice: Інший текст.\n# Chapter 2\nAlice: Інший текст.')
    assert plan.source_sha256 != changed.source_sha256
    assert verify(tmp_path, changed, receipt, book) is None



@pytest.mark.parametrize('chapters', (1, 3, 24))
@pytest.mark.parametrize('with_book', (False, True))
@pytest.mark.parametrize('stop_at', ('first', 'middle', 'last', 'never'))
@pytest.mark.parametrize('with_chapter_metadata', (False, True))
def test_receipt_snapshot_recheck_stops_at_file_boundary(tmp_path, monkeypatch, chapters, with_book, stop_at, with_chapter_metadata):
    """Stop during the final snapshot pass must not reopen the remaining artifacts."""
    from contextlib import contextmanager
    from carr_library.audio import production
    from carr_library.audio.jobs import RenderCancelled

    plan, receipt, correct, book = make_receipt(tmp_path, chapters=chapters, with_book=with_book)
    receipt.update(correct)
    if with_chapter_metadata:
        receipt['chapters'] = [dict(id=scene.id, title=scene.title, sample_rate=8000,
                                    start_frame=i*80, end_frame=(i+1)*80)
                               for i, scene in enumerate(plan.scenes)]
    (tmp_path / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    total = len(receipt['files']) + 1 + int(with_book)
    limit = {'first': 1, 'middle': total // 2, 'last': total, 'never': total + 1}[stop_at]
    opened, closed = [], []
    stop = False
    original_reader = production.verified_reader

    @contextmanager
    def reader(path, *, expected_identity=None):
        nonlocal stop
        with original_reader(path, expected_identity=expected_identity) as stream:
            if expected_identity is not None:
                opened.append(path.name)
            yield stream
        if expected_identity is not None:
            assert stream.closed
            closed.append(path.name)
            if len(closed) == limit:
                stop = True

    monkeypatch.setattr(production, 'verified_reader', reader)
    if stop_at == 'never':
        assert production._verified_output(tmp_path, 'key', lambda: stop, plan=plan, book_source=book, content_cancelled=lambda: stop) == receipt
    else:
        with pytest.raises(RenderCancelled):
            production._verified_output(tmp_path, 'key', lambda: stop, plan=plan, book_source=book, content_cancelled=lambda: stop)
    assert opened == closed
    assert len(opened) == min(limit, total)
    assert len(set(opened)) == len(opened)
    assert {p.name: hashlib.sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()} == before

"""A completed render may not assert a different plan, source or input kind."""
import hashlib
import itertools
import json
import wave

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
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


def verify(root, plan, data, book, *, cancelled=lambda: False, **options):
    marker = root / 'complete.json'
    marker.write_text(json.dumps(data), encoding='utf-8')
    before = {p.name: hashlib.sha256(p.read_bytes()).digest() for p in root.iterdir()}
    try:
        return _verified_output(root, 'key', cancelled, plan=plan, book_source=book, **options)
    finally:
        assert {p.name: hashlib.sha256(p.read_bytes()).digest() for p in root.iterdir()} == before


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


@pytest.mark.parametrize('bad', (None, True, 1, [], {}, '', '0' * 64, 'narration'))
def test_explicit_resume_refuses_conflicting_plan_before_any_publication(tmp_path, bad):
    plan, receipt, correct, book = make_receipt(tmp_path)
    receipt.update(correct)
    receipt['plan_sha256'] = bad
    with pytest.raises(ValueError, match='different typed-plan'):
        verify(tmp_path, plan, receipt, book, reject_plan_conflict=True)


@pytest.mark.parametrize('with_plan_binding', (False, True), ids=('legacy-missing-plan', 'current-plan'))
def test_explicit_resume_keeps_verified_legacy_and_current_receipts(tmp_path, with_plan_binding):
    plan, receipt, correct, book = make_receipt(tmp_path)
    receipt.update(correct)
    if not with_plan_binding:
        del receipt['plan_sha256']
    assert verify(tmp_path, plan, receipt, book, reject_plan_conflict=True) == receipt


def test_stop_takes_precedence_over_an_explicit_plan_conflict(tmp_path, monkeypatch):
    plan, receipt, correct, book = make_receipt(tmp_path)
    receipt.update(correct)
    receipt['plan_sha256'] = '0' * 64
    stopped = False
    original_read = production._read_json

    def stop_after_receipt_read(path, *args, **kwargs):
        nonlocal stopped
        result = original_read(path, *args, **kwargs)
        if path.name == 'complete.json':
            stopped = True
        return result

    monkeypatch.setattr(production, '_read_json', stop_after_receipt_read)
    with pytest.raises(RenderCancelled):
        verify(tmp_path, plan, receipt, book, cancelled=lambda: stopped,
               reject_plan_conflict=True)

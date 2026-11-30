"""Regression checks for source-pinned pronunciation drafts."""
import json

import pytest

from carr_library.reader.narration_text import NarrationDraft, text_digest


@pytest.mark.parametrize('original', ['замок', 'e\u0301\r\nEnglish — Київ', 'wordword'])
@pytest.mark.parametrize('with_source', [True, False])
def test_saved_source_digest_is_required(original, with_source):
    draft = NarrationDraft(original, source_id='book:1')
    draft.edit_text('New reading copy')
    saved = json.loads(json.dumps(draft.to_dict(), ensure_ascii=False))
    saved['source_sha256'] = None
    kwargs = {'source_text': original} if with_source else {}
    with pytest.raises(ValueError, match='source digest'):
        NarrationDraft.from_dict(saved, **kwargs)


def test_open_unicode_filename_rejects_null_source_digest(tmp_path):
    original = 'Ім’я: Оле́на.\r\n2026.'
    draft = NarrationDraft(original)
    draft.replace_literal('Оле́на', 'Олена')
    path = tmp_path / 'чернетка читання.json'
    saved = draft.to_dict()
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
    assert NarrationDraft.load(path, source_text=original).text == draft.text
    saved['source_sha256'] = None
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(ValueError, match='source digest'):
        NarrationDraft.load(path, source_text=original)


@pytest.mark.parametrize('original', ['За́мок', 'wordword', 'e\u0301\r\n'])
def test_whole_deletion_keeps_approximate_original_bounds(original):
    draft = NarrationDraft(original)
    draft.replace_range(0, len(original), '')
    assert draft.text == ''
    assert draft.source_range(0, 0) == (0, len(original), False)
    assert draft.source_text == original
    assert draft.source_sha256 == text_digest(original)
    assert draft.undo()
    assert draft.source_range(0, 0) == (0, 0, True)
    assert draft.redo()
    assert draft.source_range(0, 0) == (0, len(original), False)


def test_replace_all_deletion_then_insert_replays_conservative_anchors():
    original = 'wordwordword'
    draft = NarrationDraft(original)
    assert draft.replace_literal('word', '') == 3
    assert draft.source_range(0, 0) == (0, len(original), False)
    replacement = 'сло́во'
    assert draft.replace_range(0, 0, replacement)
    assert draft.source_range(0, len(replacement)) == (0, len(original), False)
    reopened = NarrationDraft.from_dict(json.loads(json.dumps(draft.to_dict())), source_text=original)
    assert reopened.spans() == draft.spans()
    assert reopened.undo() and reopened.text == ''
    assert reopened.source_range(0, 0) == (0, len(original), False)
    assert reopened.redo() and reopened.text == replacement
    assert reopened.spans() == draft.spans()
    assert reopened.source_sha256 == text_digest(original)


def test_originally_empty_source_retains_exact_empty_caret():
    draft = NarrationDraft('')
    assert draft.source_range(0, 0) == (0, 0, True)
    draft.edit_text('new')
    assert draft.source_range(0, 3) == (0, 0, False)
    draft.edit_text('')
    assert draft.source_range(0, 0) == (0, 0, True)
    assert NarrationDraft.from_dict(draft.to_dict()).source_range(0, 0) == (0, 0, True)


def test_partial_deletion_preserves_existing_left_caret_policy():
    draft = NarrationDraft('left middle right')
    draft.replace_literal(' middle', '')
    assert draft.source_range(4, 4) == (4, 4, True)
    draft.replace_range(4, 4, ' new')
    assert draft.source_range(5, 8) == (4, 4, False)
    tail = draft.text.index('right')
    assert draft.source_range(tail, tail + 5) == (12, 17, True)


@pytest.mark.parametrize('original', ['', 'Українська English 123', 'a\r\nb\u0301'])
def test_valid_source_digest_and_exact_text_roundtrip(original):
    draft = NarrationDraft(original)
    data = json.loads(json.dumps(draft.to_dict(), ensure_ascii=False))
    restored = NarrationDraft.from_dict(data, source_text=original)
    assert restored.to_dict() == data
    assert restored.source_sha256 == text_digest(original)
    data['source_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='changed'):
        NarrationDraft.from_dict(data, source_text=original)

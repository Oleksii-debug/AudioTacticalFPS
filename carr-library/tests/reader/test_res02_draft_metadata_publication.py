"""Draft metadata, exact source history and create-only publication regressions."""
import json

import pytest

from carr_library.reader.narration_text import NarrationDraft, text_digest


@pytest.mark.parametrize('bad', ['\ud800', 'book:\udfff', 'id\ud800end'])
def test_source_identity_must_be_utf8(bad):
    with pytest.raises(ValueError, match='Unicode'):
        NarrationDraft('Original', source_id=bad)


@pytest.mark.parametrize('field', ['source_id', 'single_reason', 'batch_reason'])
def test_escaped_surrogates_in_saved_metadata_are_rejected(tmp_path, field):
    source = 'замок замок.\r\nNew York 42.'
    draft = NarrationDraft(source)
    if field == 'batch_reason':
        assert draft.replace_literal('замок', 'за́мок') == 2
    else:
        draft.replace_range(0, 5, 'за́мок')
    saved = draft.to_dict()
    if field == 'source_id':
        saved['source_id'] = 'book:\ud800'
    else:
        saved['edits'][0]['reason'] = 'Manual \udfff'
    path = tmp_path / 'draft.json'
    # The JSON file itself is legal UTF-8; JSON escapes decode to invalid metadata.
    path.write_text(json.dumps(saved, ensure_ascii=True), encoding='utf-8')
    original_bytes = path.read_bytes()
    with pytest.raises(ValueError, match='Unicode'):
        NarrationDraft.load(path, source_text=source)
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize('route', ['range', 'edit_text', 'batch'])
def test_invalid_reason_does_not_change_history_or_discard_redo(route):
    draft = NarrationDraft('word word.\r\nСло́во')
    draft.replace_literal('word', 'term')
    assert draft.undo() and draft.can_redo
    previous = draft.to_dict()
    spans = draft.spans()
    with pytest.raises(ValueError, match='Unicode'):
        if route == 'range':
            draft.replace_range(0, 4, 'term', reason='bad\ud800')
        elif route == 'edit_text':
            draft.edit_text('term word.\r\nСло́во', reason='bad\ud800')
        else:
            draft._replace_many(((0, 4, 'word', 'term'), (5, 9, 'word', 'term')),
                                reason='bad\ud800')
    assert draft.to_dict() == previous and draft.spans() == spans and draft.can_redo
    assert draft.redo() and draft.text == 'term term.\r\nСло́во'


@pytest.mark.parametrize('overwrite', [1, 0, None, 'false', [], {}])
@pytest.mark.parametrize('exists', [True, False])
def test_non_boolean_replacement_policy_is_rejected(tmp_path, overwrite, exists):
    target = tmp_path / 'draft.json'
    if exists:
        target.write_bytes(b'previous user data')
    draft = NarrationDraft('Reading copy')
    with pytest.raises(ValueError, match='boolean'):
        draft.save(target, private_root=tmp_path / 'private', overwrite=overwrite)
    if exists:
        assert target.read_bytes() == b'previous user data'
    else:
        assert not target.exists()
    assert not list(tmp_path.glob('.research-export-*'))


def test_destination_appearing_during_serialization_is_never_replaced(tmp_path, monkeypatch):
    target = tmp_path / 'draft.json'
    draft = NarrationDraft('New reading copy')
    serialize = draft.to_dict

    def another_writer():
        target.write_bytes(b'independent newly created document')
        return serialize()

    monkeypatch.setattr(draft, 'to_dict', another_writer)
    # Real shared publisher and filesystem; inject a competing writer precisely
    # between the caller's existence check and publication admission.
    with pytest.raises(FileExistsError):
        draft.save(target, private_root=tmp_path / 'private')
    assert target.read_bytes() == b'independent newly created document'
    assert not list(tmp_path.glob('.research-export-*'))


@pytest.mark.parametrize('cancelled,error', [(lambda: True, TimeoutError), (None, ValueError)])
def test_cancellation_contract_is_checked_before_serializing(tmp_path, monkeypatch, cancelled, error):
    target = tmp_path / 'draft.json'
    target.write_bytes(b'previous data')
    draft = NarrationDraft('New reading copy')
    calls = []
    serialize = draft.to_dict

    def track_serialization():
        calls.append(True)
        return serialize()

    monkeypatch.setattr(draft, 'to_dict', track_serialization)
    with pytest.raises(error):
        draft.save(target, private_root=tmp_path / 'private', overwrite=True, cancelled=cancelled)
    assert not calls
    assert target.read_bytes() == b'previous data'
    assert not list(tmp_path.glob('.research-export-*'))


@pytest.mark.parametrize('source', ['Ім’я, за́мок.\r\nNew York 42.', 'e\u0301 😀.\r\nZámok.'])
def test_valid_unicode_metadata_save_reload_and_approved_replace(tmp_path, source):
    target = tmp_path / 'чернетка.json'
    private = tmp_path / 'private'
    draft = NarrationDraft(source, source_id='книга:😀:e\u0301')
    assert draft.replace_range(0, 1, 'А', reason='Ручний наго́лос 😀')
    draft.save(target, private_root=private)
    previous = target.read_bytes()
    reopened = NarrationDraft.load(target, source_text=source, source_id=draft.source_id)
    assert reopened.to_dict() == draft.to_dict()
    assert reopened.spans() == draft.spans()
    assert reopened.source_sha256 == text_digest(source)
    assert reopened.undo() and reopened.text == source
    assert reopened.redo() and reopened.text == draft.text
    reopened.edit_text(reopened.text + ' 123', reason='Додавання числа')
    with pytest.raises(FileExistsError):
        reopened.save(target, private_root=private)
    assert target.read_bytes() == previous
    reopened.save(target, private_root=private, overwrite=True)
    assert NarrationDraft.load(target, source_text=source).to_dict() == reopened.to_dict()
    assert target.read_bytes() != previous and reopened.source_text == source
    assert not list(tmp_path.glob('.research-export-*'))

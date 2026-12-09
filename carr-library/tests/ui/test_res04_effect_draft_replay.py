"""Round-trip effect edits through the existing immutable narration draft."""
import hashlib
import json

import pytest

from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script
from carr_library.reader.narration_text import NarrationDraft


@pytest.mark.parametrize('separator', ['\n', '\r\n', '\r'])
def test_effect_changes_roundtrip_and_undo_redo(tmp_path, separator):
    source = separator.join(('Перші слова.', '[language en]', 'Narrator: Later.',
                             'Олена: Незмінна репліка.'))
    original = tmp_path / 'Оригінал.txt'
    original.write_bytes(source.encode('utf-8'))
    source_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    draft = NarrationDraft(source, source_id='synthetic-revision')
    states = [source]
    for action in ('add', 'edit', 'bypass', 'remove'):
        editor = RoleEffectEditor(draft.text, voice='local:test', language='uk')
        if action == 'add':
            editor.add('Narrator', Effect('gain', (('gain_db', -4),)))
        elif action == 'edit':
            editor.edit('Narrator', 0, Effect('gain', (('gain_db', -8),)))
        elif action == 'bypass':
            editor.bypass('Narrator', 0)
        else:
            editor.remove('Narrator', 0)
        assert draft.edit_text(editor.script(), reason=action)
        states.append(draft.text)
        assert draft.source_sha256 == source_hash
        assert parse_script(draft.text, voice='local:test', language='uk').scenes == (
            parse_script(source, voice='local:test', language='uk').scenes)
    assert states[-1] == source and len(draft.edits) == 4
    path = tmp_path / 'Історія.json'
    path.write_text(json.dumps(draft.to_dict(), ensure_ascii=False), encoding='utf-8')
    reopened = NarrationDraft.from_dict(json.loads(path.read_text(encoding='utf-8')),
                                        source_text=source, source_id='synthetic-revision')
    assert reopened.edits == draft.edits and reopened.source_text == source
    for expected in reversed(states[:-1]):
        assert reopened.undo() and reopened.text == expected
    assert not reopened.undo()
    for expected in states[1:]:
        assert reopened.redo() and reopened.text == expected
    assert not reopened.redo()
    assert reopened.source_sha256 == source_hash
    assert original.read_bytes() == source.encode('utf-8')


@pytest.mark.parametrize('field', ['source_sha256', 'reading_sha256', 'before'])
def test_reopened_effect_draft_rejects_modified_history(field):
    source = 'Перші слова.\nNarrator: Later.'
    draft = NarrationDraft(source, source_id='synthetic-revision')
    editor = RoleEffectEditor(source)
    editor.add('Narrator', Effect('gain'))
    assert draft.edit_text(editor.script(), reason='Add effect')
    payload = json.loads(json.dumps(draft.to_dict(), ensure_ascii=False))
    if field == 'before':
        payload['edits'][0]['before'] = 'Unrelated text'
    else:
        payload[field] = '0' * 64
    with pytest.raises(ValueError):
        NarrationDraft.from_dict(payload, source_text=source, source_id='synthetic-revision')
    assert draft.source_text == source

"""Explicit same-paragraph turns must be separately reviewed and source-bound."""
from dataclasses import replace
import hashlib
import pytest
from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController


@pytest.mark.parametrize('source, spoken, reports', (
    ('“Ready?” asked Alice. “Yes!” said Bob.', ('Ready?', 'Yes!'),
     ('asked Alice.', 'said Bob.')),
    ('  «Готові?» — запитала Олена.  «Так!» — відповів Марко. ',
     ('Готові?', 'Так!'), ('— запитала Олена.', '— відповів Марко.')),
    ("'Ready?' asked Alice. 'I'm here!' said Bob.", ('Ready?', "I'm here!"),
     ('asked Alice.', 'said Bob.')),
    ('‘Ready?’ asked Alice. ‘I’m here!’ said Bob.', ('Ready?', 'I’m here!'),
     ('asked Alice.', 'said Bob.')),
    ('— Готові? — запитала Олена. — Так! — відповів Марко.',
     ('Готові?', 'Так!'), ('— запитала Олена.', '— відповів Марко.')),
    ('— Ready? — asked Alice. — Yes! — said Bob.',
     ('Ready?', 'Yes!'), ('— asked Alice.', '— said Bob.')),
))
def test_exact_partition_and_selective_approval(source, spoken, reports):
    p = suggest(source)
    assert p == suggest(source)
    assert p.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    a, b = p.turns
    assert a.line == b.line == 1
    assert (a.start, a.end, b.start, b.end) == (0, b.start, a.end, len(source))
    assert a.raw + b.raw == source
    assert all(t.raw == source[t.start:t.end] and t.suggested_role == 'Dialogue'
               for t in p.turns)
    assert (a.spoken, b.spoken) == spoken
    assert (a.narration_after, b.narration_after) == reports
    assert approved_script(source, p, ('Actor A', 'Actor B')) == '\n'.join((
        'Actor A: ' + spoken[0], 'Narrator: ' + reports[0],
        'Actor B: ' + spoken[1], 'Narrator: ' + reports[1]))
    assert approved_script(source, p, ('', 'Actor B')) == '\n'.join((
        'Narrator: ' + a.raw.strip(), 'Actor B: ' + spoken[1],
        'Narrator: ' + reports[1]))
    assert approved_script(source, p, ('Actor A', '')) == '\n'.join((
        'Actor A: ' + spoken[0], 'Narrator: ' + reports[0],
        'Narrator: ' + b.raw.strip()))
    forged = replace(p, turns=(replace(a, end=a.end+1), b))
    with pytest.raises(ValueError):
        approved_script(source, forged, ('Actor A', 'Actor B'))


@pytest.mark.parametrize('source', (
    '“Ready?” asked Alice. “Yes!”',
    '“Ready?” “Yes!” said Bob.',
    '“Ready?” asked Alice. «Так!» — відповів Марко.',
    '“Ready?” asked Alice. Then “Yes!” said Bob.',
    '“A title.” was on the cover. “Another title.” was on the shelf.',
    '“The «title»?” asked Alice. “Yes!” said Bob.',
    '— Так! — він озирнувся. — Ходімо.',
    '— Так! — сказала Олена. — Ходімо.',
    '— Так! — сказала Олена. — Ні! — світло згасло.',
    '— Я — твій друг. — Ні! — відповів Марко.',
    'Список:\n— Готові? — запитала Олена. — Так! — відповів Марко.',
))
def test_incomplete_or_ambiguous_paragraph_remains_manual(source):
    assert not suggest(source).turns


def test_rejected_entire_paragraph_and_mixed_line_endings():
    row = '“Ready?” asked Alice. “Yes!” said Bob.'
    source = row + '\r\n— Go!\n[role X voice=y]'
    p = suggest(source)
    assert [t.line for t in p.turns] == [1, 1, 2]
    assert approved_script(source, p, ('', '', 'Actor')) == (
        'Narrator: ' + row + '\r\nActor: Go!\nNarrator: [role X voice=y]')
    assert approved_script(source, p, ('First', '', 'Actor')) == (
        'First: Ready?\r\nNarrator: asked Alice.\r\n'
        'Narrator: “Yes!” said Bob.\r\nActor: Go!\nNarrator: [role X voice=y]')


def test_same_paragraph_controller_save_reopen_undo_redo(tmp_path):
    source = '“Ready?” asked Alice. “Yes!” said Bob.'
    private = tmp_path / 'private'
    private.mkdir()
    c = StudioController(private_root=private)
    c.new(source)
    p = c.dialogue_suggestions()
    c.approve_dialogue_suggestions(p, ('Alice', 'Bob'))
    script, plan = c.script, c.plan()
    path = tmp_path / 'studio.json'
    c.save(path)
    restored = StudioController(private_root=private)
    restored.open(path)
    assert restored.draft.source_text == source
    assert restored.plan() == plan
    assert restored.undo_preparation()
    assert restored.script == source
    assert restored.redo_preparation()
    assert restored.script == script
    assert restored.plan() == plan

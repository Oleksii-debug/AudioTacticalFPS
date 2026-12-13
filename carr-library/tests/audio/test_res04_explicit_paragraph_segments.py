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


@pytest.mark.parametrize('source, spoken, reports', (
    ('Mira asked: “Is the train here?” Luka replied: “Not yet.”',
     ('Is the train here?', 'Not yet.'), ('Mira asked:', 'Luka replied:')),
    ('  Олена сказала: «Так».  Марко відповів: «Гаразд». ',
     ('Так.', 'Гаразд.'), ('Олена сказала:', 'Марко відповів:')),
    ('Ірина запитала: «Де вокзал?» Петро сказав: «За мостом».',
     ('Де вокзал?', 'За мостом.'), ('Ірина запитала:', 'Петро сказав:')),
    ("Mira asked, 'Are you there?' Luka replied, 'I'm here!'",
     ('Are you there?', "I'm here!"), ('Mira asked,', 'Luka replied,')),
    ('Mira asked, ‘Are you there?’ Luka replied, ‘I’m here!’',
     ('Are you there?', 'I’m here!'), ('Mira asked,', 'Luka replied,')),
    ('The Captain asked, "Are we ready?" Mira replied, "We are."',
     ('Are we ready?', 'We are.'), ('The Captain asked,', 'Mira replied,')),
    ('Олена сказала: «Пам’ятаю». Марко відповів: «Чудово!»',
     ('Пам’ятаю.', 'Чудово!'), ('Олена сказала:', 'Марко відповів:')),
))
def test_pre_attributed_turns_keep_reporting_clauses_in_order(source, spoken, reports):
    proposal = suggest(source)
    assert proposal == suggest(source)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    a, b = proposal.turns
    assert a.line == b.line == 1
    assert (a.start, a.end, b.start, b.end) == (0, b.start, a.end, len(source))
    assert a.raw + b.raw == source
    assert all(t.raw == source[t.start:t.end] and t.suggested_role == 'Dialogue'
               and not t.narration_after for t in (a, b))
    assert (a.spoken, b.spoken) == spoken
    assert (a.narration_before, b.narration_before) == reports
    assert approved_script(source, proposal, ('Actor A', 'Actor B')) == '\n'.join((
        'Narrator: ' + reports[0], 'Actor A: ' + spoken[0],
        'Narrator: ' + reports[1], 'Actor B: ' + spoken[1]))
    assert approved_script(source, proposal, ('', 'Actor B')) == '\n'.join((
        'Narrator: ' + a.raw.strip(), 'Narrator: ' + reports[1],
        'Actor B: ' + spoken[1]))
    assert approved_script(source, proposal, ('Actor A', '')) == '\n'.join((
        'Narrator: ' + reports[0], 'Actor A: ' + spoken[0],
        'Narrator: ' + b.raw.strip()))
    forged = replace(proposal, turns=(replace(a, narration_before='Changed:'), b))
    with pytest.raises(ValueError):
        approved_script(source, forged, ('Actor A', 'Actor B'))


@pytest.mark.parametrize('source', (
    'Mira asked: “Is it here?” “Yes!”',
    'Mira asked: “Is it here?” “Yes!” replied Luka.',
    'Mira asked: “Is it here?”Luka replied: “Yes!”',
    'Mira asked: “Is it here?” The label read: “Yes!”',
    'Mira asked: “Is it here?” Luka replied: «Так!»',
    'Mira asked: “Is it here?” Luka replied: “Yes!” She left.',
    'Mira asked: “Is it here?” Luka replied: “Yes”',
    'Mira asked: “Is it here?” Luka replied: “Yes,”',
    'Mira asked: “Is it here?” Luka replied: “ ”.',
    'Mira asked: “Is it here?”. Luka replied: “Yes!”',
    'Mira asked: “Is it here?” Luka replied: “A ‘title’?”',
    'Mira asked: “Is it here?” Luka did not reply: “Yes!”',
    'Mira asked: “Is it here?” Then Luka replied: “Yes!”',
    'Later Mira asked: “Is it here?” Luka replied: “Yes!”',
    'Олена запитала: «Де вокзал?» Потім Петро відповів: «За мостом».',
    'Згодом Олена запитала: «Де вокзал?» Петро відповів: «За мостом».',
))
def test_partial_or_uncertain_pre_attribution_remains_narration(source):
    assert not suggest(source).turns


def test_three_pre_attributed_turns_round_trip_and_selective_rejection(tmp_path):
    row = 'Олена сказала: «Зачекай». Марко запитав: «Чому?» Олена відповіла: «Надворі дощ».'
    source = row + '\r\n— Гаразд!\n[role X voice=y]'
    private = tmp_path / 'private'
    private.mkdir()
    c = StudioController(private_root=private)
    c.new(source)
    proposal = c.dialogue_suggestions()
    assert [t.line for t in proposal.turns] == [1, 1, 1, 2]
    assert ''.join(t.raw for t in proposal.turns[:3]) == row
    roles = ('Olena', '', 'Olena', 'Marko')
    c.approve_dialogue_suggestions(proposal, roles)
    script, plan = c.script, c.plan()
    assert script == (
        'Narrator: Олена сказала:\r\nOlena: Зачекай.\r\n'
        'Narrator: Марко запитав: «Чому?»\r\n'
        'Narrator: Олена відповіла:\r\nOlena: Надворі дощ.\r\n'
        'Marko: Гаразд!\nNarrator: [role X voice=y]')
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

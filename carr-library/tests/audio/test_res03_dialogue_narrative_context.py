"""Fixed EN/UK reporting-context, separated-name and numeric metadata regressions."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController


CASES = (
    ('en_separated_names', 'Mina Blake: We can leave.\nThe wind stopped.\nDaniel West: At last!', [(1, 'Mina Blake', 'We can leave.', '', ''), (3, 'Daniel West', 'At last!', '', '')]),
    ('uk_separated_names', 'Ірина Савчук: Де він?\nПідлога скрипнула.\nПавло Романюк: Поряд.', [(1, 'Ірина Савчук', 'Де він?', '', ''), (3, 'Павло Романюк', 'Поряд.', '', '')]),
    ('en_three_names', 'Mary Ann Rose: Wait.\nA pause.\nJohn Paul King: Yes!', [(1, 'Mary Ann Rose', 'Wait.', '', ''), (3, 'John Paul King', 'Yes!', '', '')]),
    ('uk_three_names', 'Марія Іванівна Шевчук: Чуєш?\nСтало тихо.\nІван Петрович Гнатюк: Так!', [(1, 'Марія Іванівна Шевчук', 'Чуєш?', '', ''), (3, 'Іван Петрович Гнатюк', 'Так!', '', '')]),
    ('en_structural_prefix', 'Chapter One: The river.\nOrdinary text.\nTitle Page: The map.', []),
    ('uk_structural_prefix', 'Розділ Перший: Опис.\nЗвичайний текст.\nНазва Книги: Місто.', []),
    ('en_numeric_metadata', 'The volume was closed.\nISBN: 0-306-40615-2\nOther details.\nYEAR: 2025', []),
    ('uk_numeric_metadata', 'Опис видання.\nРІК: 2024.\nТекст опису.\nISBN: 978-0-306-40615-7', []),
    ('en_metadata_chain', 'AUTHOR: Dana Reed\nISBN: 9780306406157\nPUBLISHER: River Press', []),
    ('en_numeric_role_control', 'YEAR: It is time.\nISBN: I disagree!', [(1, 'YEAR', 'It is time.', '', ''), (2, 'ISBN', 'I disagree!', '', '')]),
    ('en_prefix', 'After the storm, Nina Cole asked, “Are we safe?”', [(1, 'Dialogue', 'Are we safe?', 'After the storm, Nina Cole asked,', '')]),
    ('uk_prefix', 'Після короткої паузи Ірина запитала: «Де ми?»', [(1, 'Dialogue', 'Де ми?', 'Після короткої паузи Ірина запитала:', '')]),
    ('en_short_prefix', 'Then he whispered, “Follow me.”', [(1, 'Dialogue', 'Follow me.', 'Then he whispered,', '')]),
    ('uk_short_prefix', 'Згодом він мовив: «Починай».', [(1, 'Dialogue', 'Починай.', 'Згодом він мовив:', '')]),
    ('en_after_continuation', '“Go now,” he said, and the light went out.', [(1, 'Dialogue', 'Go now,', '', 'he said, and the light went out.')]),
    ('uk_after_continuation', '«Ходімо», — відповіла вона й підвелася.', [(1, 'Dialogue', 'Ходімо', '', ', — відповіла вона й підвелася.')]),
    ('en_dash_continuation', '— Wait! — exclaimed Nina Cole, and the crowd stopped.', [(1, 'Dialogue', 'Wait!', '', '— exclaimed Nina Cole, and the crowd stopped.')]),
    ('uk_dash_continuation', '— Ні, — відповів він і зачинив вікно.', [(1, 'Dialogue', 'Ні', '', ', — відповів він і зачинив вікно.')]),
    ('en_negative_before', 'After a pause she never said, “Go.”', []),
    ('uk_negative_before', 'Після паузи вона не сказала: «Йди».', []),
    ('en_indirect_title', '“The River,” she said, was a good title.', []),
    ('uk_indirect_title', '«Річка», — сказала вона, була назвою книги.', []),
    ('en_no_boundary', 'The article discussed what Nina Cole said, “Winter”.', []),
    ('uk_no_boundary', 'Він записав те, що Ірина сказала: «Зима».', []),
    ('en_nested', 'After a pause, Nina Cole said, “The «title» is wrong.”', []),
    ('uk_multiple', 'Після паузи Ірина сказала: «Так». Потім «Ні».', []),
)


@pytest.mark.parametrize('name,source,gold', CASES, ids=[case[0] for case in CASES])
def test_narrative_context(name, source, gold):
    p = suggest(source)
    assert p.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert [(t.line, t.suggested_role, t.spoken, t.narration_before, t.narration_after)
            for t in p.turns] == gold
    for t in p.turns:
        assert source[t.start:t.end] == t.raw


SOURCE = ('ISBN: 0-306-40615-2\r\nMina Blake: We can leave.\r\nThe wind stopped.\r\n'
          'Daniel West: At last!\r\nПісля короткої паузи Ірина запитала: «Де ми?»\r\n'
          '— Ні, — відповів він і зачинив вікно.')
PREFIX = ('Narrator: ISBN: 0-306-40615-2\r\nMina: We can leave.\r\nNarrator: The wind stopped.\r\n'
          'Daniel: At last!\r\nNarrator: Після короткої паузи Ірина запитала:\r\nIryna: Де ми?\r\n')


def test_review_approval_and_rejection_preserve_order_and_literal_source():
    proposal = suggest(SOURCE)
    assert tuple(t.line for t in proposal.turns) == (2, 4, 5, 6)
    assert approved_script(SOURCE, proposal, ('Mina', 'Daniel', 'Iryna', '')) == (
        PREFIX + 'Narrator: — Ні, — відповів він і зачинив вікно.')
    assert approved_script(SOURCE, proposal, ('Mina', 'Daniel', 'Iryna', 'Ivan')) == (
        PREFIX + 'Ivan: Ні\nNarrator: , — відповів він і зачинив вікно.')


def test_controller_save_restore_and_undo_preserve_original():
    with TemporaryDirectory() as root:
        root = Path(root)
        private = root / 'private'
        private.mkdir()
        c = StudioController(private_root=private)
        c.new(SOURCE)
        c.approve_dialogue_suggestions(c.dialogue_suggestions(), ('Mina', 'Daniel', 'Iryna', 'Ivan'))
        assert c.draft.source_text == SOURCE
        plan = c.plan()
        target = root / 'studio.json'
        c.save(target)
        restored = StudioController(private_root=private)
        restored.open(target)
        assert restored.draft.source_text == SOURCE
        assert restored.plan() == plan
        assert restored.undo_preparation()
        assert restored.script == SOURCE
        assert restored.redo_preparation()
        assert restored.plan() == plan


@pytest.mark.parametrize('source,spoken,before,after', (
    ("'I’m ready,' said Alice.", 'I’m ready,', '', 'said Alice.'),
    ('‘I am ready,’ said Alice.', 'I am ready,', '', 'said Alice.'),
    ('‘I’m ready,’ said Alice.', 'I’m ready,', '', 'said Alice.'),
    ("‘I'm ready,’ said Alice.", "I'm ready,", '', 'said Alice.'),
    ("O’Neil asked, 'Ready?'", 'Ready?', 'O’Neil asked,', ''),
    ('Олена сказала: ‘Пам’ятаю’.', 'Пам’ятаю.', 'Олена сказала:', ''),
    ('— Я — твій друг.', 'Я — твій друг.', '', ''),
    ('— Зачекай! — сказала Олена.', 'Зачекай!', '', '— сказала Олена.'),
))
def test_lexical_apostrophes_and_explicit_dash_attribution(source, spoken, before, after):
    proposal = suggest(source)
    assert proposal.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert len(proposal.turns) == 1
    turn = proposal.turns[0]
    assert (turn.spoken, turn.narration_before, turn.narration_after) == (spoken, before, after)
    assert source[turn.start:turn.end] == turn.raw == source
    assert turn.suggested_role == 'Dialogue'
    expected = '\n'.join(r + ': ' + v for r, v in (
        ('Narrator', before), ('Actor', spoken), ('Narrator', after)) if v)
    assert approved_script(source, proposal, ('Actor',)) == expected


@pytest.mark.parametrize('source', (
    '— Так! — він озирнувся.',
    '— Wait! — the lights dimmed.',
    '— Ні… — двері зачинилися.',
    '‘A title’ appeared in a catalogue.',
    '‘Go.’ She never said.',
    "‘One.' said Nora.",
    "Nora said, ‘One.’ Then ‘Two.’",
    "Nora said, ‘The 'title' is strange.’",
    "Nora said, 'Unclosed.’",
))
def test_uncertain_dash_and_single_quote_boundaries_remain_original_narration(source):
    text = source + '\r\n— Ready?'
    proposal = suggest(text)
    assert tuple(turn.line for turn in proposal.turns) == (2,)
    assert approved_script(text, proposal, ('Actor',)) == (
        'Narrator: ' + source + '\r\nActor: Ready?')


@pytest.mark.parametrize('source,spoken,report', (
    ('— Wait, — said Alice softly.', 'Wait', ', — said Alice softly.'),
    ('— Так, — сказала вона тихо.', 'Так', ', — сказала вона тихо.'),
    ('— Stop! — Nina replied firmly.', 'Stop!', '— Nina replied firmly.'),
    ('— Ні! — Іван відповів спокійно.', 'Ні!', '— Іван відповів спокійно.'),
    ('— Wait! — exclaimed Nina Cole, and the crowd stopped.',
     'Wait!', '— exclaimed Nina Cole, and the crowd stopped.'),
    ('— Ні, — відповів він і зачинив вікно.', 'Ні', ', — відповів він і зачинив вікно.'),
    ('— Я — твій друг.', 'Я — твій друг.', ''),
    ('— Так — але не зараз.', 'Так — але не зараз.', ''),
))
def test_single_dash_delivery_boundary_keeps_narration_separate(source, spoken, report):
    proposal = suggest(source)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert proposal == suggest(source)
    turn, = proposal.turns
    assert (turn.start, turn.end, turn.raw) == (0, len(source), source)
    assert (turn.spoken, turn.narration_before, turn.narration_after) == (spoken, '', report)
    assert turn.suggested_role == 'Dialogue'
    expected = 'Actor: ' + spoken + ('\nNarrator: ' + report if report else '')
    assert approved_script(source, proposal, ('Actor',)) == expected


@pytest.mark.parametrize('source', (
    '— Wait, — she closed the door.',
    '— Так, — він озирнувся.',
    '— Yes, — not before noon.',
    '— Ні, — але ще не зараз.',
))
def test_unclassified_comma_dash_tail_never_becomes_actor_text(source):
    text = source + '\r\n— Ready?'
    proposal = suggest(text)
    assert tuple(t.line for t in proposal.turns) == (2,)
    assert approved_script(text, proposal, ('Actor',)) == (
        'Narrator: ' + source + '\r\nActor: Ready?')


@pytest.mark.parametrize('source,spoken,before', (
    ('The door clicked. Mara asked, “Ready?”', 'Ready?', 'The door clicked. Mara asked,'),
    ('The bell rang! He whispered, "Stay here."', 'Stay here.', 'The bell rang! He whispered,'),
    ('Двері зачинилися. Олена сказала: «Зачекай».', 'Зачекай.', 'Двері зачинилися. Олена сказала:'),
    ('Чути гуркіт? Він запитав: «Що сталося?»', 'Що сталося?', 'Чути гуркіт? Він запитав:'),
))
def test_explicit_report_after_complete_narrative_sentence(source, spoken, before):
    # Authored cases independent of the external observation corpus.
    proposal = suggest(source)
    turn, = proposal.turns
    assert proposal == suggest(source)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert (turn.start, turn.end, turn.raw) == (0, len(source), source)
    assert (turn.suggested_role, turn.spoken, turn.narration_before, turn.narration_after) == (
        'Dialogue', spoken, before, '')
    assert approved_script(source, proposal, ('Actor',)) == (
        'Narrator: ' + before + '\nActor: ' + spoken)


@pytest.mark.parametrize('source', (
    'The door clicked. Mara never said, “Ready?”',
    'The door clicked. The article discussed what Mara said, “Winter”.',
    'Двері зачинилися. Олена не сказала: «Зачекай».',
    'Двері зачинилися. Він записав те, що Олена сказала: «Зима».',
))
def test_new_sentence_boundary_does_not_authorize_indirect_or_negated_report(source):
    text = source + '\r\n— Ready?'
    proposal = suggest(text)
    assert tuple(turn.line for turn in proposal.turns) == (2,)
    assert approved_script(text, proposal, ('Actor',)) == (
        'Narrator: ' + source + '\r\nActor: Ready?')


@pytest.mark.parametrize('source,spoken,report', (
    ('“The gate is open,” he said quietly.', 'The gate is open,', 'he said quietly.'),
    ("'Take the lantern,' said Mara firmly.", 'Take the lantern,', 'said Mara firmly.'),
    ('‘Are you awake?’ Nora asked softly.', 'Are you awake?', 'Nora asked softly.'),
    ('"Not yet!" she replied calmly.', 'Not yet!', 'she replied calmly.'),
    ('«Зачекай!» — сказала Олена тихо.', 'Зачекай!', '— сказала Олена тихо.'),
    ('«Ти тут?» він запитав тихенько.', 'Ти тут?', 'він запитав тихенько.'),
))
def test_quoted_terminal_delivery_clause_preserves_narrator(source, spoken, report):
    text = 'The lamps went out.\r\n' + source
    proposal = suggest(text)
    turn, = proposal.turns
    assert proposal == suggest(text)
    assert proposal.source_sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert (turn.line, turn.start, turn.end, turn.raw) == (
        2, len('The lamps went out.\r\n'), len(text), source)
    assert (turn.suggested_role, turn.spoken, turn.narration_before, turn.narration_after) == (
        'Dialogue', spoken, '', report)
    assert approved_script(text, proposal, ('Actor',)) == (
        'Narrator: The lamps went out.\r\nActor: ' + spoken + '\nNarrator: ' + report)


@pytest.mark.parametrize('source', (
    '“The Gate” he said quietly.',
    '“Stay here,” he never said quietly.',
    '“Stay here,” he said quietly, was a title.',
    '“Stay here,” he stepped quietly.',
    '«Двері» — сказала Олена тихо.',
    '«Зачекай!» — вона не сказала тихо.',
    '«Зачекай!» — вона підійшла тихо.',
    '«Зачекай!» — сказала Олена тихо, а назва залишилася.',
))
def test_quoted_delivery_clause_does_not_authorize_ambiguous_tail(source):
    text = source + '\r\n— Ready?'
    proposal = suggest(text)
    assert tuple(turn.line for turn in proposal.turns) == (2,)
    assert approved_script(text, proposal, ('Actor',)) == (
        'Narrator: ' + source + '\r\nActor: Ready?')



# Independently authored soft-wrap cases, not extracted from a quality corpus.
@pytest.mark.parametrize('source,spoken,before,after', (
    ('Mara asked, “Will the train\narrive by noon?”',
     'Will the train arrive by noon?', 'Mara asked,', ''),
    ('“We must leave\r\n before dusk,” said Nora.',
     'We must leave before dusk,', '', 'said Nora.'),
    ('Олена сказала: «Я ще\r\nне готова».',
     'Я ще не готова.', 'Олена сказала:', ''),
    ('«Ти мене\nчуєш?» — запитав Марко.',
     'Ти мене чуєш?', '', '— запитав Марко.'),
    ('‘I can’t walk\nany farther!’ said Alice.',
     'I can’t walk any farther!', '', 'said Alice.'),
    ("Nora asked, 'Will we meet\r again?'",
     'Will we meet again?', 'Nora asked,', ''),
))
def test_explicit_quote_crossing_a_physical_line_wrap(source, spoken, before, after):
    prefix = 'An ordinary paragraph.\r\n\r\n'
    suffix = '\r\n\r\n— Ready?'
    text = prefix + source + suffix
    proposal = suggest(text)
    a, b = proposal.turns
    assert proposal == suggest(text)
    assert proposal.source_sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert (a.line, a.start, a.end, a.raw) == (
        3, len(prefix), len(prefix) + len(source), source)
    assert (a.suggested_role, a.spoken, a.narration_before, a.narration_after) == (
        'Dialogue', spoken, before, after)
    assert text[b.start:b.end] == b.raw == '— Ready?'
    first = source.splitlines(keepends=True)[0]
    sep = first[len(first.rstrip('\r\n')):]
    reviewed = sep.join(role + ': ' + value for role, value in (
        ('Narrator', before), ('Actor', spoken), ('Narrator', after)) if value)
    assert approved_script(text, proposal, ('Actor', 'Other')) == (
        'Narrator: An ordinary paragraph.\r\n\r\n' + reviewed
        + '\r\n\r\nOther: Ready?')
    rejected = ''.join('Narrator: ' + row.rstrip('\r\n').strip()
                       + row[len(row.rstrip('\r\n')):]
                       for row in source.splitlines(keepends=True))
    assert approved_script(text, proposal, ('', 'Other')) == (
        'Narrator: An ordinary paragraph.\r\n\r\n' + rejected
        + '\r\n\r\nOther: Ready?')


@pytest.mark.parametrize('source', (
    '“The title\nof this book.”',
    'Mara asked, “Are you\n\nready?”',
    '“We should leave\nnow,” she never said.',
    'Mara asked, “Will the train ar-\nrive?”',
    'Mara said, “The «title»\nis odd.”',
    'Олена не сказала: «Я ще\nне готова».',
    '“A heading\nin a catalogue.” appeared in print.',
    '[role X voice=y]\nMara asked, “Will the train\narrive?”',
))
def test_wrapped_ambiguities_are_not_proposed(source):
    assert not suggest(source).turns


def test_wrapped_pass_does_not_absorb_existing_line_or_other_dialogue():
    source = 'Mara said, “Already recognized.”\nNora asked, “Will we\nleave?”'
    turn, = suggest(source).turns
    assert turn.line == 1 and turn.spoken == 'Already recognized.'


def test_wrapped_quote_controller_save_reopen_undo_redo(tmp_path):
    source = 'Mara asked, “Will the train\r\narrive by noon?”'
    private = tmp_path / 'private'
    private.mkdir()
    c = StudioController(private_root=private)
    c.new(source)
    proposal = c.dialogue_suggestions()
    c.approve_dialogue_suggestions(proposal, ('Actor',))
    script, plan = c.script, c.plan()
    assert script == 'Narrator: Mara asked,\r\nActor: Will the train arrive by noon?'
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


@pytest.mark.parametrize('source,expected', (
    ('“Bring the lamp,” said Mara. The room was dark.',
     [('Bring the lamp,', '', 'said Mara. The room was dark.')]),
    ('«Зачекай!» — сказала Олена. За вікном було темно.',
     [('Зачекай!', '', '— сказала Олена. За вікном було темно.')]),
    ('The door opened. Mara asked, “Ready?” “Yes,” said Nora. The lamp flickered.',
     [('Ready?', 'The door opened. Mara asked,', ''),
      ('Yes,', '', 'said Nora. The lamp flickered.')]),
    ('“I can walk,” said Mara. The room fell silent. Nora asked, “How far?”',
     [('I can walk,', '', 'said Mara.'),
      ('How far?', 'The room fell silent. Nora asked,', '')]),
    ('«Я готова», — сказала Олена. Марко запитав: «Куди?»',
     [('Я готова', '', ', — сказала Олена.'),
      ('Куди?', 'Марко запитав:', '')]),
))
def test_segmented_reporting_boundaries_preserve_raw_partition(source, expected):
    proposal = suggest(source)
    assert [(t.spoken, t.narration_before, t.narration_after)
            for t in proposal.turns] == expected
    assert all(t.suggested_role == 'Dialogue' for t in proposal.turns)
    assert ''.join(t.raw for t in proposal.turns) == source
    assert all(source[t.start:t.end] == t.raw for t in proposal.turns)
    assert proposal == suggest(source)
    roles = tuple('Actor' for _ in expected)
    script = approved_script(source, proposal, roles)
    parts = [(r, s) for spoken, before, after in expected for r, s in
             (('Narrator', before), ('Actor', spoken), ('Narrator', after)) if s]
    assert script == '\n'.join(r + ': ' + s for r, s in parts)


@pytest.mark.parametrize('source', (
    '“The Lamp,” she said, was a title. The room was dark.',
    '“Bring the lamp,” Mara never said. Nora asked, “Ready?”',
    'Mara asked, “Ready?” Then “Unknown.”',
    '“Unknown.” The room was dark. Nora asked, “Ready?”',
    '“Bring the lamp,” Mara walked out. She said nothing.',
    '“Unknown.” She said, “Ready?”',
    '“A title” appeared. Nora asked, “Ready?”',
    '«Назва», — сказала вона, була заголовком. Марко запитав: «Куди?»',
))
def test_segmented_partial_or_indirect_attribution_abstains(source):
    assert not suggest(source).turns


def test_segmented_mixed_review_keeps_rejected_raw_and_exact_original():
    source = '“I can walk,” said Mara. The room fell silent. Nora asked, “How far?”'
    proposal = suggest(source)
    first, second = proposal.turns
    assert first.end == second.start
    assert approved_script(source, proposal, ('', 'Nora')) == (
        'Narrator: ' + first.raw.strip()
        + '\nNarrator: The room fell silent. Nora asked,\nNora: How far?')
    assert approved_script(source, proposal, ('Mara', '')) == (
        'Mara: I can walk,\nNarrator: said Mara.\nNarrator: ' + second.raw.strip())


# Authored independently of the external literary observation labels. The
# paragraph review unit may contain several spans; its raw partition retains
# the exact source even when the approved reading copy joins soft wraps.
@pytest.mark.parametrize('source,expected', (
    ('Mara asked, “Will you\ncome?” Nora replied, “Yes, I will.”',
     [('Will you come?', 'Mara asked,', ''),
      ('Yes, I will.', 'Nora replied,', '')]),
    ('“Keep the lantern\nlit,” said Mara. “Why?” asked Nora.',
     [('Keep the lantern lit,', '', 'said Mara.'),
      ('Why?', '', 'asked Nora.')]),
    ('Олена запитала: «Ти вже\r\nвдома?» Марко відповів: «Так».',
     [('Ти вже вдома?', 'Олена запитала:', ''),
      ('Так.', 'Марко відповів:', '')]),
    ('  Mara asked, “Will you \r\n  come?”\r\n Nora replied, “Yes,\r\n I will.”  ',
     [('Will you come?', 'Mara asked,', ''),
      ('Yes, I will.', 'Nora replied,', '')]),
    ('“Bring the lantern\nhere,” said Mara. The room was dark. Nora asked, “Why?”',
     [('Bring the lantern here,', '', 'said Mara.'),
      ('Why?', 'The room was dark. Nora asked,', '')]),
))
def test_multiple_explicit_wrapped_turns_partition_exact_source(source, expected):
    prefix = 'Narrative introduction.\r\n\r\n'
    suffix = '\r\n\r\n— Ready?'
    text = prefix + source + suffix
    proposal = suggest(text)
    assert proposal == suggest(text)
    assert proposal.source_sha256 == hashlib.sha256(text.encode()).hexdigest()
    first, second, final = proposal.turns
    assert (first.line, second.line) == (3, 3)
    assert (first.start, second.end) == (len(prefix), len(prefix) + len(source))
    assert first.end == second.start
    assert first.raw + second.raw == source
    assert all(text[t.start:t.end] == t.raw for t in proposal.turns)
    assert [(t.spoken, t.narration_before, t.narration_after)
            for t in (first, second)] == expected
    assert all(t.suggested_role == 'Dialogue' for t in (first, second))
    assert final.raw == '— Ready?'
    first_physical = source.splitlines(keepends=True)[0]
    sep = first_physical[len(first_physical.rstrip('\r\n')):]
    for roles in (('A', 'B'), ('', 'B'), ('A', '')):
        parts = []
        for role, turn in zip(roles, (first, second), strict=True):
            if not role:
                parts.extend(('Narrator', row.strip())
                             for row in turn.raw.splitlines() if row.strip())
            else:
                parts.extend((r, v) for r, v in (
                    ('Narrator', turn.narration_before), (role, turn.spoken),
                    ('Narrator', turn.narration_after)) if v)
        expected_copy = sep.join(r + ': ' + v for r, v in parts)
        assert approved_script(text, proposal, roles + ('Other',)) == (
            'Narrator: Narrative introduction.\r\n\r\n' + expected_copy
            + '\r\n\r\nOther: Ready?')
    rejected = ''.join('Narrator: ' + row.rstrip('\r\n').strip()
                       + row[len(row.rstrip('\r\n')):]
                       for row in source.splitlines(keepends=True))
    assert approved_script(text, proposal, ('', '', 'Other')) == (
        'Narrator: Narrative introduction.\r\n\r\n' + rejected
        + '\r\n\r\nOther: Ready?')


@pytest.mark.parametrize('source', (
    'Mara asked, “Will you\ncome?” Then “Unknown\nanswer.”',
    'Mara asked, “Will you\ncome?” Nora never said, “Yes,\nI will.”',
    'Mara asked, “Will you\ncome?” Nora replied, «Так,\nприйду».',
    'Mara asked, “Will you\n\ncome?” Nora replied, “Yes,\nI will.”',
    'Mara asked, “Will you ar-\nrive?” Nora replied, “Yes,\nI will.”',
))
def test_multiple_wrapped_turns_abstain_without_full_evidence(source):
    assert not suggest(source).turns


def test_multiple_wrapped_turns_mixed_review_save_reopen(tmp_path):
    source = 'Mara asked, “Will you\r\ncome?” Nora replied, “Yes, I will.”'
    private = tmp_path / 'private'
    private.mkdir()
    controller = StudioController(private_root=private)
    controller.new(source)
    proposal = controller.dialogue_suggestions()
    assert len(proposal.turns) == 2
    controller.approve_dialogue_suggestions(proposal, ('', 'Nora'))
    script = controller.script
    assert script == ('Narrator: Mara asked, “Will you\r\nNarrator: come?”\r\n'
                      'Narrator: Nora replied,\r\nNora: Yes, I will.')
    plan = controller.plan()
    path = tmp_path / 'wrapped.json'
    controller.save(path)
    restored = StudioController(private_root=private)
    restored.open(path)
    assert restored.draft.source_text == source
    assert restored.plan() == plan
    assert restored.undo_preparation()
    assert restored.script == source
    assert restored.redo_preparation()
    assert restored.plan() == plan

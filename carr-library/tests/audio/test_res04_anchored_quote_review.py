"""Conservative source-bound review of standalone quotes between explicit speech."""
import hashlib
import pytest
from carr_library.audio.dialogue_suggestions import suggest, approved_script


@pytest.mark.parametrize('source, middle, spoken', (
    ("'Ready?' said Nora.\n'Not yet!'\n'Wait here,' said Mark.", 2, 'Not yet!'),
    ('“Ready?” asked Nora.\r\n\r\n“Not yet.”\r\n\r\n“Wait!” said Mark.', 3, 'Not yet.'),
    ('Олена сказала: «Зачекай!»\n«Добре».\n«Гаразд», — відповів Марко.', 2, 'Добре.'),
    ("‘Ready?’ asked Nora.\n‘I’m ready.’\n‘Good!’ said Mark.", 2, 'I’m ready.'),
    ("'Ready?' asked Nora.\n'I can’t stay!'\n'Goodbye!' said Mark.", 2, 'I can’t stay!'),
    ('Nora asked, "Ready?"\n"Yes."\nMark said, "Go!"', 2, 'Yes.'),
))
def test_anchored_quote_is_reviewable_without_inferred_identity(source, middle, spoken):
    p = suggest(source)
    assert p == suggest(source)
    assert p.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert len(p.turns) == 3
    t = p.turns[1]
    assert (t.line, t.spoken, t.suggested_role) == (middle, spoken, 'Dialogue')
    assert (t.narration_before, t.narration_after) == ('', '')
    assert all(source[x.start:x.end] == x.raw for x in p.turns)
    assert 'Actor: ' + spoken in approved_script(source, p, ('First', 'Actor', 'Last'))
    assert 'Narrator: ' + t.raw in approved_script(source, p, ('First', '', 'Last'))


@pytest.mark.parametrize('source', (
    '“A lone quotation.”',
    '“A title.”\n“Another title.”',
    '“Ready?”\n“Yes.”\n“Now?”',
    'Nora said, “Go!”\n“Not yet.”\nThe door closed.',
    'Nora said, “Go!”\n“Not yet.”\n“End.” appeared in a list.',
    'Nora said, “Go!”\n“Not yet.”\n“Stop.” she never said.',
    'Nora said, “Go!”\n“Not yet.”\n\n\nMark said, “Stop!”',
    'Nora said, “Go!”\n‘Not yet.’\nMark said, “Stop!”',
    'Nora said, “Go!”\n“Not yet”\nMark said, “Stop!”',
    'Nora said, “Go!”\n“Not yet.” “Again.”\nMark said, “Stop!”',
    'Nora said, “Go!”\n“Not yet.” — a title\nMark said, “Stop!”',
    'Nora said, “Go!”\n“Not yet.”\nAuthor: Mark Reed',
))
def test_unconfirmed_or_ambiguous_standalone_quote_stays_narration(source):
    p = suggest(source)
    lines = source.splitlines()
    target = 2 if len(lines) > 1 else 1
    assert target not in {t.line for t in p.turns}

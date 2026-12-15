"""Consecutive literary quotation paragraphs require explicit review anchors."""
import hashlib
import pytest
from carr_library.audio.dialogue_suggestions import suggest, approved_script


@pytest.mark.parametrize('source, expected', (
    ('Nora asked, “Ready?”\n“What now?”\n“Wait!”\nMark said, “Go!”',
     [(2, 'What now?'), (3, 'Wait!')]),
    ('Nora asked, “Ready?”\r\n\r\n“What now?”\r\n\r\n“Yes.”\r\n\r\nMark said, “Go!”',
     [(3, 'What now?'), (5, 'Yes.')]),
    ('Олена сказала: «Почнемо?»\n«Так».\n«А де Марко?»\n«Зачекай!» — відповіла Олена.',
     [(2, 'Так.'), (3, 'А де Марко?')]),
    ("'Ready?' asked Nora.\n'What’s next?'\n'I’m here.'\n'Go!' said Mark.",
     [(2, 'What’s next?'), (3, 'I’m here.')]),
    ('‘Ready?’ asked Nora.\n‘What now?’\n‘Yes.’\n‘Go!’ said Mark.',
     [(2, 'What now?'), (3, 'Yes.')]),
))
def test_consecutive_quotes_remain_separately_reviewable(source, expected):
    proposal = suggest(source)
    assert proposal == suggest(source)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    assert len(proposal.turns) == len(expected) + 2
    interior = proposal.turns[1:-1]
    assert [(t.line, t.spoken) for t in interior] == expected
    assert all(t.suggested_role == 'Dialogue' for t in interior)
    assert all((t.narration_before, t.narration_after) == ('', '') for t in interior)
    assert all(source[t.start:t.end] == t.raw for t in proposal.turns)
    script = approved_script(source, proposal, ('First', 'Actor', '', 'Last'))
    assert 'Actor: ' + expected[0][1] in script
    assert 'Narrator: ' + interior[1].raw.strip() in script


@pytest.mark.parametrize('middle', (
    '“A title.”\n“Another title.”',
    '“What now?”\n‘Yes.’',
    '“What now?”\n\n\n“Yes.”',
    '“What now?”\nA paragraph.\n“Yes.”',
    '“What now?”\n“Yes.” — a title',
    '“What now?”\n“Another?” “Again.”',
    '“What now?”\n“Yes”',
    '“What now?”\n“Yes.”\n\n',
))
def test_uncorroborated_quote_runs_stay_narration(middle):
    source = 'Nora asked, “Ready?”\n' + middle + '\nMark said, “Go!”'
    turns = suggest(source).turns
    assert {t.line for t in turns} == {1, len(source.splitlines())}


@pytest.mark.parametrize('source', (
    '“What now?”\n“Yes.”',
    'Nora asked, “Ready?”\n“What now?”\n“Yes.”',
    '“What now?”\n“Yes.”\nMark said, “Go!”',
    'Nora asked, “Ready?”\n“What now?”\n“Yes.”\nMark said, ‘Go!’',
))
def test_missing_or_mismatched_anchor_cannot_propagate_identity(source):
    assert not any(t.spoken in ('What now?', 'Yes.') for t in suggest(source).turns)

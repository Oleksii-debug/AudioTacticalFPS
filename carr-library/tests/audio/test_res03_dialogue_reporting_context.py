"""Independent authored regression cases for explicit reporting and document context.

These fixed cases are not a human-quality benchmark and never infer identity.
"""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController


CASES = (
    ('en_before_full_name', 'Anna Reed said, “Hold the door.”', [(1, 'Hold the door.', 'Anna Reed said,', '')]),
    ('en_after_full_name', '“Not today!” Isaac Bell replied.', [(1, 'Not today!', '', 'Isaac Bell replied.')]),
    ('en_after_inversion', '“Are you sure?” asked Mary Anne Smith.', [(1, 'Are you sure?', '', 'asked Mary Anne Smith.')]),
    ('uk_before_full_name', 'Олена Коваль запитала: «Де лист?»', [(1, 'Де лист?', 'Олена Коваль запитала:', '')]),
    ('uk_after_full_name', '«Зачекай», — відповіла Марія Іванівна Коваль.', [(1, 'Зачекай', '', ', — відповіла Марія Іванівна Коваль.')]),
    ('uk_dash_full_name', '— Добре, — сказала Марія Коваль.', [(1, 'Добре', '', ', — сказала Марія Коваль.')]),
    ('en_dash_full_name', '— Wait! — exclaimed Anna Reed.', [(1, 'Wait!', '', '— exclaimed Anna Reed.')]),
    ('en_blank_before_list', 'Required supplies:\n\n— Rope\n— Lamp\n\n— Are you ready?', [(6, 'Are you ready?', '', '')]),
    ('uk_blank_before_list', 'Потрібні документи:\r\n\r\n— Паспорт\r\n— Квиток\r\nВона повернулася.\r\n— Привіт!', [(6, 'Привіт!', '', '')]),
    ('en_negative_clause', 'She never said, “Go.”', []),
    ('uk_negative_clause', 'Вона не сказала: «Йди».', []),
    ('en_unmarked_title', '“The Blue Moon” Alice Brown listed.', []),
    ('en_nonterminal_clause', '“Come.” Anna Reed said. Then she left.', []),
    ('uk_two_quotes', 'Олена Коваль сказала: «Так». Потім «Ні».', []),
    ('en_plain_single', 'He asked, “Ready?”', [(1, 'Ready?', 'He asked,', '')]),
    ('uk_plain_single', '— Чуєш? — запитала Орися.', [(1, 'Чуєш?', '', '— запитала Орися.')]),
    ('uk_blank_after_first_list_item', 'Обладнання:\n— Мікрофон\n\n— Привіт!', [(4, 'Привіт!', '', '')]),
    ('en_blank_after_speech_intro', 'She whispered:\n\n— Wait here.', [(3, 'Wait here.', '', '')]),
    ('uk_blank_after_speech_intro', 'Вона прошепотіла:\n\n— Зачекай.', [(3, 'Зачекай.', '', '')]),
    ('en_list_prose_terminates', 'Equipment:\n\nThe door opened.\n— Hello!', [(4, 'Hello!', '', '')]),
    ('uk_ambiguous_dash', '— Так — але не зараз.', [(1, 'Так — але не зараз.', '', '')]),
)


@pytest.mark.parametrize('name,source,gold', CASES, ids=[case[0] for case in CASES])
def test_reporting_and_document_context(name, source, gold):
    p = suggest(source)
    assert p.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert [(t.line, t.spoken, t.narration_before, t.narration_after) for t in p.turns] == gold
    for t in p.turns:
        assert source[t.start:t.end] == t.raw
        assert t.suggested_role == 'Dialogue'


SOURCE = ('Required supplies:\r\n\r\n— Rope\r\n— Lamp\r\n'
          'Anna Reed said, “Hold the door.”\r\n— Добре, — сказала Марія Коваль.')
PREFIX = ('Narrator: Required supplies:\r\n\r\nNarrator: — Rope\r\n'
          'Narrator: — Lamp\r\nNarrator: Anna Reed said,\r\nAnna: Hold the door.\r\n')


def test_review_approval_and_rejection_preserve_order_and_literal_source():
    proposal = suggest(SOURCE)
    assert tuple(t.line for t in proposal.turns) == (5, 6)
    assert approved_script(SOURCE, proposal, ('Anna', '')) == (
        PREFIX + 'Narrator: — Добре, — сказала Марія Коваль.')
    assert approved_script(SOURCE, proposal, ('Anna', 'Maria')) == (
        PREFIX + 'Maria: Добре\nNarrator: , — сказала Марія Коваль.')


def test_controller_save_restore_and_undo_preserve_original():
    with TemporaryDirectory() as root:
        root = Path(root)
        private = root / 'private'
        private.mkdir()
        c = StudioController(private_root=private)
        c.new(SOURCE)
        c.approve_dialogue_suggestions(c.dialogue_suggestions(), ('Anna', 'Maria'))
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
    ('“Are you certain?” asked the Captain.', 'Are you certain?', '', 'asked the Captain.'),
    ('“Wait here!” the Doctor insisted.', 'Wait here!', '', 'the Doctor insisted.'),
    ('The Captain said, “Stay.”', 'Stay.', 'The Captain said,', ''),
    ('“Stay!” asked the Captain Smith.', 'Stay!', '', 'asked the Captain Smith.'),
    ('the Captain Smith said, “Stay.”', 'Stay.', 'the Captain Smith said,', ''),
    ("'Good evening!' said Nora.", 'Good evening!', '', 'said Nora.'),
    ("Mara asked, 'Are you ready?'", 'Are you ready?', 'Mara asked,', ''),
    ("'Don't leave,' said Nora.", "Don't leave,", '', 'said Nora.'),
    ("O'Neil said, 'Stay here.'", 'Stay here.', "O'Neil said,", ''),
))
def test_literary_explicit_quote_boundaries(source, spoken, before, after):
    p = suggest(source)
    assert p.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert len(p.turns) == 1
    t = p.turns[0]
    assert (t.spoken, t.narration_before, t.narration_after) == (spoken, before, after)
    assert source[t.start:t.end] == t.raw == source
    assert t.suggested_role == 'Dialogue'
    expected = '\n'.join(r + ': ' + v for r, v in (
        ('Narrator', before), ('Actor', spoken), ('Narrator', after)) if v)
    assert approved_script(source, p, ('Actor',)) == expected


@pytest.mark.parametrize('source', (
    "'A lone quotation.'",
    "She read 'The Lantern'.",
    "She never said, 'Go.'",
    "Mara said, 'One.' Then 'Two.'",
    "'A title' appeared in a catalogue.",
    "Nora said, 'The “title” is strange.'",
    "Nora said, 'Unclosed.",
    '“Go!” the never said.',
    '— Так! — він озирнувся. — Ходімо.',
    '— Wait! — the lights dimmed. — Now.',
))
def test_ambiguous_literary_boundaries_are_not_actor_text(source):
    assert suggest(source).turns == ()


def test_multi_dash_row_remains_literal_narration_in_review():
    source = '— Так! — він озирнувся. — Ходімо.\r\n— Зачекай!'
    p = suggest(source)
    assert tuple(t.line for t in p.turns) == (2,)
    assert approved_script(source, p, ('Actor',)) == (
        'Narrator: — Так! — він озирнувся. — Ходімо.\r\nActor: Зачекай!')


@pytest.mark.parametrize('source,expected', (
    ('Марко. Зачекай! (Відчиняє двері).\r\nОлена. Хто там?',
     [('Марко', 'Зачекай!', '(Відчиняє двері).'), ('Олена', 'Хто там?', '')]),
    ('Мавк а. Добрий день.\nЛука ш. Як ти?\nМавк а. Чудово!',
     [('Мавк а', 'Добрий день.', ''), ('Лука ш', 'Як ти?', ''), ('Мавк а', 'Чудово!', '')]),
    ('Alice. Wait! (Opens the door).\nDavid. Who is there?',
     [('Alice', 'Wait!', '(Opens the door).'), ('David', 'Who is there?', '')]),
))
def test_period_play_blocks_require_corroboration_and_retain_stage_text(source, expected):
    proposal = suggest(source)
    assert [(t.suggested_role, t.spoken, t.narration_after) for t in proposal.turns] == expected
    assert proposal.source_sha256 == hashlib.sha256(source.encode('utf-8')).hexdigest()
    assert all(source[t.start:t.end] == t.raw for t in proposal.turns)
    script = approved_script(source, proposal, tuple(t.suggested_role for t in proposal.turns))
    for role, spoken, stage in expected:
        assert role + ': ' + spoken in script
        if stage:
            assert 'Narrator: ' + stage in script
    rejected = approved_script(source, proposal, ('Actor',) + ('',) * (len(expected) - 1))
    for t in proposal.turns[1:]:
        assert 'Narrator: ' + t.raw in rejected


@pytest.mark.parametrize('source', (
    'Олена. Зачекай! (Відчиняє двері).',
    'Олена. Прийшла додому.\nМарко. Пішов до лісу.',
    'Author. Book title.\nPublisher. Publishing house. (Second edition).',
    'Dr. Smith went home. (It was late).\nMrs. Jones stayed.',
    'Today. It is cold. (Very cold).\nTomorrow. It may be warmer.',
    'Мавк а. Готова?\nЛука ш. Так.',
    'Олена. Почекай (ще трохи) тут.\nМарко. Добре.',
    'Олена. Зачекай! (Відчиняє двері).\n\nМарко. Де він?',
))
def test_unconfirmed_period_labels_remain_narration(source):
    assert suggest(source).turns == ()


@pytest.mark.parametrize('source', (
    'London. Population is rising. (See Appendix).\nParis. Population is declining.',
    'Київ. Населення зростає. (Див. таблицю).\nЛьвів. Населення зменшується.',
    'Олена. Вона повернулася додому. (Вранці).\nМарко. Він залишився у лісі.',
    'Paris. The train arrived. (It was late).\nLondon. The station closed.',
    'Київ. Відкрили новий музей. (Вхід безкоштовний).\nЛьвів. Почався фестиваль.',
    'Station. What changed? (Opens at noon).\nMuseum. What is the price?',
    'Alex. The room was dark. (Opens the door).\nSam. The room was empty.',
    'Alice. Wait! (Opens the door and reads the report).\nDavid. Who is there?',
))
def test_period_parenthetical_without_bounded_theatrical_evidence_stays_narration(source):
    assert suggest(source).turns == ()


@pytest.mark.parametrize('source,role,spoken,stage', (
    ('Степан. Ну, слава Богу — дома! (Роздягається).\nОмелько. Де його поставить?',
     'Степан', 'Ну, слава Богу — дома!', '(Роздягається).'),
    ('Alice. Are you ready? (Sits down).\nDavid. Yes.',
     'Alice', 'Are you ready?', '(Sits down).'),
    ('Олена. Готова? (Підводиться).\nМарко. Так.',
     'Олена', 'Готова?', '(Підводиться).'),
))
def test_bounded_period_stage_actions_preserve_original_and_review(source, role, spoken, stage):
    proposal = suggest(source)
    assert len(proposal.turns) == 2
    first = proposal.turns[0]
    assert (first.suggested_role, first.spoken, first.narration_after) == (role, spoken, stage)
    assert source[first.start:first.end] == first.raw
    assert 'Narrator: ' + stage in approved_script(
        source, proposal, (role, proposal.turns[1].suggested_role))


# The legacy marker classifier remains generic; the ordinary editable review
# now offers a literal explicit name where both reporting boundaries agree.
# These authored cases are not a blind quality benchmark.
@pytest.mark.parametrize('source,expected', (
    ('Lena Brooks said, “Open the gate.”', 'Lena Brooks'),
    ('Lena said: “Open the gate.”', 'Lena'),
    ('“Which road?” asked D’Arcy.', 'D’Arcy'),
    ('Орися запитала: «Де ліхтар?»', 'Орися'),
    ('«Зачекай», — відповіла Марія Коваль.', 'Марія Коваль'),
    ('— Wait! — exclaimed Sam Lee.', 'Sam Lee'),
    ('Mara asked, “Ready?” said Mara.', 'Mara'),
    ('Mara asked, “Ready?” said Nora.', 'Dialogue'),
    ('He said, “Go now.”', 'Dialogue'),
    ('— Where are we?', 'Dialogue'),
    ('The King said, “Wait.”', 'The King'),
    ('That said, “Open the gate.”', 'Dialogue'),
    ('Well said, “Open the gate.”', 'Dialogue'),
    ('Той сказав: «Зачекай.»', 'Dialogue'),
    ('Та сказала: «Зачекай.»', 'Dialogue'),
    ('After the storm, Mara asked, “Are we safe?”', 'Dialogue'),
))
def test_explicit_report_review_role(source, expected):
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    turn = proposal.turns[0]
    assert turn.suggested_role == 'Dialogue'
    assert turn.review_role == expected
    assert turn.raw == source[turn.start:turn.end]
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
    # Choosing the prefill is still an explicit reviewed action.
    copy = approved_script(source, proposal, (turn.review_role,))
    assert expected + ': ' + turn.spoken in copy
    # User correction remains authoritative, even for a named prefill.
    assert 'Corrected: ' + turn.spoken in approved_script(source, proposal, ('Corrected',))


def test_review_role_does_not_infer_pronouns_or_non_names():
    from carr_library.audio.dialogue_suggestions import Turn
    for before, after in (
        ('Never said,', ''), ('No One said,', ''), ('', 'said Nobody.'),
        ('Ніхто сказав:', ''), ('Вона сказала:', ''),
        ('Mara said,', 'she replied.'), ('Narrator said,', ''),
        ('A' * 81 + ' said,', ''), ('', 'Mara said, and she left.'),
        ('', 'Said Asked.'), ('Chapter said,', ''),
    ):
        turn = Turn(1, 0, 0, '', 'Wait.', 'Dialogue', before, after)
        assert turn.review_role == 'Dialogue'
    # Preserve the original normal-consumer regressions: these must pass through
    # suggest(), not only through a manually constructed Turn.
    for before in (
        'As said:', 'Thus said:', 'Indeed said:', 'Later said:',
        'Finally said:', 'First said:',
        'Так сказав:', 'Тож сказав:', 'Отже сказав:', 'Однак сказав:',
        'Але сказала:', 'Як сказав:', 'Коли сказала:', 'Нарешті сказала:',
        'Врешті сказав:', 'Після сказав:',
    ):
        proposal = suggest(before + ' “Open the gate.”')
        assert len(proposal.turns) == 1
        assert proposal.turns[0].suggested_role == 'Dialogue'
        assert proposal.turns[0].review_role == 'Dialogue'
    turn = Turn(1, 0, 0, '', 'Wait.', 'Explicit role', 'Never said,', '')
    assert turn.review_role == 'Explicit role'


def test_named_review_prefill_does_not_change_source_or_approve_automatically(tmp_path):
    source = 'Lena Brooks said, “Open the gate.”\r\n— Why?'
    private = tmp_path / 'private'
    private.mkdir()
    controller = StudioController(private_root=private)
    controller.new(source)
    proposal = controller.dialogue_suggestions()
    assert [turn.review_role for turn in proposal.turns] == ['Lena Brooks', 'Dialogue']
    assert controller.script == source
    controller.approve_dialogue_suggestions(proposal, ('Lena Brooks', 'Other'))
    assert controller.draft.source_text == source
    expected = controller.plan()
    path = tmp_path / 'named-prefill.json'
    controller.save(path)
    restored = StudioController(private_root=private)
    restored.open(path)
    assert restored.draft.source_text == source
    assert restored.plan() == expected


@pytest.mark.parametrize('clause', (
    'As said:', 'Thus said:', 'Indeed said:', 'Later said:', 'Finally said:', 'First said:',
    'Так сказав:', 'Тож сказав:', 'Отже сказав:', 'Однак сказав:',
    'Але сказала:', 'Як сказав:', 'Коли сказала:', 'Нарешті сказала:',
    'Врешті сказав:', 'Після сказав:',
    'Today said:', 'Yesterday said:', 'Tomorrow said:',
    'Сьогодні сказав:', 'Учора сказав:', 'Вчора сказала:', 'Завтра сказала:',
    'Tonight said:', 'Soon said:', 'Незабаром сказав:', 'Вранці сказала:',
    'Увечері відповів:', 'Нині мовив:', 'Пізніше запитав:', 'Зараз сказав:',
    'Recently said:', 'Earlier said:', 'Previously said:', 'Once said:', 'At Last said:', 'Meanwhile said:',
    'Невдовзі сказав:', 'Нещодавно сказав:', 'Щойно сказав:', 'Раніше сказав:',
))
def test_review_role_rejects_discourse_and_temporal_prefills(clause):
    from carr_library.audio.dialogue_suggestions import Turn
    turn = Turn(1, 0, 0, '', 'Wait.', 'Dialogue', clause, '')
    assert turn.review_role == 'Dialogue'

@pytest.mark.parametrize('source', (
    'Today said, “Open the gate.”',
    'Yesterday said, “Open the gate.”',
    'Tomorrow said, “Open the gate.”',
    'Today said: “Open the gate.”',
    'Yesterday said: “Open the gate.”',
    'Tomorrow said: “Open the gate.”',
    'Tonight said, “Open the gate.”',
    'Soon said, “Open the gate.”',
    'Recently said, “Open the gate.”',
    'Earlier said, “Open the gate.”',
    'Previously said, “Open the gate.”',
    'Once said, “Open the gate.”',
    'At Last said, “Open the gate.”',
    'Meanwhile said, “Open the gate.”',
    '“Open the gate.” said Recently.',
    '“Open the gate.” said Earlier.',
    '“Open the gate.” said Previously.',
    '“Open the gate.” said Once.',
    '“Open the gate.” said At Last.',
    '“Open the gate.” said Meanwhile.',
    'Сьогодні сказав: «Відчини ворота.»',
    'Учора сказав: «Відчини ворота.»',
    'Вчора сказала: «Відчини ворота.»',
    'Завтра сказала: «Відчини ворота.»',
    'Незабаром сказав: «Відчини ворота.»',
    'Вранці сказала: «Відчини ворота.»',
    'Увечері відповів: «Відчини ворота.»',
    'Нині мовив: «Відчини ворота.»',
    'Пізніше запитав: «Відчини ворота.»',
    'Зараз сказав: «Відчини ворота.»',
    'Невдовзі сказав: «Відчини ворота.»',
    'Нещодавно сказав: «Відчини ворота.»',
    'Щойно сказав: «Відчини ворота.»',
    'Раніше сказав: «Відчини ворота.»',
    '«Відчини ворота.» сказав Невдовзі.',
    '«Відчини ворота.» сказав Нещодавно.',
    '«Відчини ворота.» сказав Щойно.',
    '«Відчини ворота.» сказав Раніше.'
))
def test_suggest_keeps_date_adverbs_generic_in_normal_consumer(source):
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    turn = proposal.turns[0]
    assert turn.suggested_role == 'Dialogue'
    assert turn.review_role == 'Dialogue'
    assert turn.raw == source
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()


@pytest.mark.parametrize('before,after', (
    ('Long Ago said:', ''), ('At Dawn said:', ''), ('Last Night said:', ''),
    ('At Midnight said:', ''), ('At Noon said:', ''), ('At Sunset said:', ''),
    ('Afterwards said:', ''), ('Afterward said:', ''), ('Subsequently said:', ''),
    ('Beforehand said:', ''), ('Eventually said:', ''), ('Shortly said:', ''),
    ('Last Week said:', ''), ('Last Month said:', ''), ('Next Morning said:', ''),
    ('Next Week said:', ''), ('Next Tuesday said:', ''), ('Next Month said:', ''),
    ('Last Friday said:', ''), ('Last Monday said:', ''), ('Following Weekend said:', ''),
    ('Next Tuesday Morning said:', ''),
    ('At Night said:', ''), ('On Monday said:', ''), ('On Friday said:', ''),
    ('Long Before said:', ''), ('At Sunrise said:', ''),
    ('', 'said Long Ago.'), ('', 'At Dawn said.'), ('', 'said Last Night.'),
    ('', 'At Midnight said.'), ('', 'said At Noon.'), ('', 'At Sunset said.'),
    ('', 'said Afterwards.'), ('', 'said Afterward.'), ('', 'said Subsequently.'),
    ('', 'said Beforehand.'), ('', 'said Eventually.'), ('', 'said Shortly.'),
    ('', 'said Last Week.'), ('', 'said Last Month.'), ('', 'said Next Morning.'),
    ('', 'said Next Week.'), ('', 'said Next Tuesday.'), ('', 'said Next Month.'),
    ('', 'said Last Friday.'), ('', 'said Last Monday.'), ('', 'said Following Weekend.'),
    ('', 'said Next Tuesday Morning.'),
    ('', 'said At Night.'), ('', 'said On Monday.'), ('', 'said On Friday.'),
    ('', 'said Long Before.'), ('', 'said At Sunrise.'),
    ('Позавчора сказав:', ''), ('Післязавтра сказав:', ''),
    ('Опівночі сказав:', ''), ('Вночі сказав:', ''),
    ('Торік сказав:', ''), ('Надвечір сказав:', ''),
    ('', 'сказав Позавчора.'), ('', 'сказав Післязавтра.'),
    ('', 'сказав Опівночі.'), ('', 'сказав Вночі.'),
    ('', 'сказав Торік.'), ('', 'сказав Надвечір.'),
))
def test_review_role_rejects_extended_temporal_prefills(before, after):
    from carr_library.audio.dialogue_suggestions import Turn
    turn = Turn(1, 0, 0, '', 'Wait.', 'Dialogue', before, after)
    assert turn.review_role == 'Dialogue'


@pytest.mark.parametrize('source', (
    'Next Week said, “Open the gate.”',
    'Last Friday said: “Open the gate.”',
    'Next Tuesday said: “Open the gate.”',
    '“Open the gate.” said Next Month.',
    'Next Tuesday Morning said: “Open the gate.”',
    'Long Ago said, “Open the gate.”',
    'At Dawn said: “Open the gate.”',
    '“Open the gate.” said At Dawn.',
    '“Open the gate.” said Afterwards.',
    '“Open the gate.” said Last Night.',
    '“Open the gate.” said On Monday.',
    'Позавчора сказав: «Відчини ворота.»',
    '«Відчини ворота.» сказав Опівночі.',
    'Вночі сказав: «Відчини ворота.»',
    '«Відчини ворота.» сказав Торік.',
))
def test_suggest_keeps_extended_temporal_prefills_generic_in_normal_consumer(source):
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    turn = proposal.turns[0]
    assert turn.suggested_role == 'Dialogue'
    assert turn.review_role == 'Dialogue'
    assert turn.raw == source
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()


@pytest.mark.parametrize('source,expected', (
    ('Dawn said: “Open the gate.”', 'Dawn'),
    ('Monday said: “Open the gate.”', 'Monday'),
    ('“Open the gate.” said Dawn.', 'Dawn'),
    ('“Open the gate.” said Monday.', 'Monday'),
    ('Friday said: “Open the gate.”', 'Friday'),
    ('“Open the gate.” said Spring.', 'Spring'),
))
def test_temporal_phrase_guard_preserves_single_word_character_names(source, expected):
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    assert proposal.turns[0].review_role == expected


@pytest.mark.parametrize("before", ("I", "You", "We", "They", "It", "He", "She"))
def test_review_role_does_not_infer_pronouns_as_speaker_names(before):
    from carr_library.audio.dialogue_suggestions import Turn
    turn = Turn(1, 0, 0, "", "Wait.", "Dialogue", f"{before} said:", "")
    assert turn.review_role == "Dialogue"

@pytest.mark.parametrize('source,expected', (
    ('SAID: Open the gate.', ('SAID',)),
    ('Edward Said: Open the gate.\nEdward Said: Hold position.',
     ('Edward Said', 'Edward Said')),
    ('Edward Said: Open the gate.\nLena: Hold position.',
     ('Edward Said', 'Lena')),
    ('The King: Open the gate.\nThe King: Hold position.',
     ('The King', 'The King')),
))
def test_suggest_preserves_explicit_uppercase_and_corroborated_role_labels(source, expected):
    proposal = suggest(source)
    assert tuple(turn.suggested_role for turn in proposal.turns) == expected
    assert tuple(turn.review_role for turn in proposal.turns) == expected
    assert tuple(turn.raw for turn in proposal.turns) == tuple(
        source[turn.start:turn.end] for turn in proposal.turns)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()


def test_inverted_review_name_allows_article_inside_proper_name():
    from carr_library.audio.dialogue_suggestions import _REVIEW_AFTER_INVERTED, _review_name

    match = _REVIEW_AFTER_INVERTED.search('“Open the gate.” said The King.')
    assert match is not None
    assert _review_name(match) == 'The King'


def test_explicit_role_labels_survive_saved_project_reopen(tmp_path):
    source = (
        'SAID: Open the gate.\r\n'
        'Edward Said: Hold position.\r\n'
        'Edward Said: Move left.'
    )
    expected_roles = ('SAID', 'Edward Said', 'Edward Said')
    private = tmp_path / 'private'
    private.mkdir()
    controller = StudioController(private_root=private)
    controller.new(source)
    proposal = controller.dialogue_suggestions()
    assert tuple(turn.review_role for turn in proposal.turns) == expected_roles
    controller.approve_dialogue_suggestions(proposal, expected_roles)
    expected_plan = controller.plan()
    path = tmp_path / 'explicit-roles.json'
    controller.save(path)

    restored = StudioController(private_root=private)
    restored.open(path)
    assert restored.draft.source_text == source
    assert restored.plan() == expected_plan
    # An approved structured script is not an unedited narration. Reopening
    # must not silently allow approval against an already modified draft.
    with pytest.raises(ValueError, match='unchanged original narration'):
        restored.dialogue_suggestions()
    assert restored.undo_preparation()
    assert restored.script == source
    assert restored.draft.source_text == source
    reopened = restored.dialogue_suggestions()
    assert tuple(turn.review_role for turn in reopened.turns) == expected_roles
    assert restored.redo_preparation()
    assert restored.draft.source_text == source
    assert restored.plan() == expected_plan

@pytest.mark.parametrize('before,after', (
    ('In June said:', ''), ('On January said:', ''),
    ('Early Monday said:', ''), ('Late Friday said:', ''),
    ('During May said:', ''),
    ('', 'In June said.'), ('', 'On January said.'), ('', 'Early Monday said.'),
    ('', 'Late Friday said.'), ('', 'During May said.'), ('', 'In early June said.'),
    ('', 'Early Monday morning said.'), ('', 'Late Friday evening said.'),
    ('', 'said In June.'), ('', 'said On January.'),
    ('', 'said Early Monday.'), ('', 'said Late Friday.'),
    ('', 'said During May.'),
))
def test_review_role_rejects_temporal_preposition_and_adverb_prefills(before, after):
    from carr_library.audio.dialogue_suggestions import Turn
    turn = Turn(1, 0, 0, '', 'Wait.', 'Dialogue', before, after)
    assert turn.review_role == 'Dialogue'


@pytest.mark.parametrize('source', (
    'In June said: “Open the gate.”',
    'On January said: “Open the gate.”',
    'Early Monday said: “Open the gate.”',
    'Late Friday said: “Open the gate.”',
    'During May said: “Open the gate.”',
    '“Open the gate.” In June said.',
    '“Open the gate.” On January said.',
    '“Open the gate.” Early Monday said.',
    '“Open the gate.” Late Friday said.',
    '“Open the gate.” During May said.',
    '“Open the gate.” said In June.',
    '“Open the gate.” said On January.',
    '“Open the gate.” said Early Monday.',
    '“Open the gate.” said Late Friday.',
    '“Open the gate.” said During May.',
))
def test_suggest_keeps_temporal_preposition_and_adverb_prefills_generic(source):
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    turn = proposal.turns[0]
    assert turn.suggested_role == 'Dialogue'
    assert turn.review_role == 'Dialogue'
    assert turn.raw == source
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()


# Lowercase intervening words are not corroborated capitalized names in
# the existing reporting grammar. These ambiguous temporal phrases remain
# literal narration rather than forcing a new dialogue suggestion.
@pytest.mark.parametrize('source', (
    '“Open the gate.” In early June said.',
    '“Open the gate.” Early Monday morning said.',
))
def test_temporal_postquote_with_lowercase_word_remains_literal_narration(source):
    proposal = suggest(source)
    assert not proposal.turns
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()


@pytest.mark.parametrize('label', (
    'In June', 'On January', 'Early Monday', 'Late Friday', 'During May',
    'In early June', 'Early Monday morning', 'Late Friday evening'))
def test_explicit_temporal_preposition_and_adverb_labels_are_not_names(label):
    from carr_library.audio.dialogue_suggestions import _named
    assert _named(f'{label}: Open the gate.') is None


@pytest.mark.parametrize('name', ('May', 'Dawn', 'Spring'))
def test_single_word_calendar_tokens_remain_valid_character_names(name):
    source = f'{name} said: “Open the gate.”\n“Open the gate.” said {name}.'
    proposal = suggest(source)
    assert tuple(turn.review_role for turn in proposal.turns) == (name, name)
    assert tuple(turn.raw for turn in proposal.turns) == tuple(
        source[turn.start:turn.end] for turn in proposal.turns)
@pytest.mark.parametrize('name', ('May', 'Dawn', 'Spring'))
def test_post_quote_subject_single_word_calendar_names_remain_valid(name):
    source = f'“Open the gate.” {name} said.'
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    assert proposal.turns[0].review_role == name
    assert proposal.turns[0].raw == source
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()
def test_post_quote_subject_article_bearing_character_name_remains_valid():
    source = '“Open the gate.” The King said.'
    proposal = suggest(source)
    assert len(proposal.turns) == 1
    assert proposal.turns[0].review_role == 'The King'
    assert proposal.turns[0].raw == source


@pytest.mark.parametrize('source,expected', (
    ('Mara asked, “Will you\ncome?” Nora replied, “Yes, I will.”',
     ('Mara', 'Nora')),
    ('Олена запитала: «Ти вже\r\nвдома?» Марко відповів: «Так».',
     ('Олена', 'Марко')),
    ('“Bring the lantern\nhere,” said Mara. The room was dark. Nora asked, “Why?”',
     ('Mara', 'Dialogue')),
))
def test_wrapped_paragraph_role_prefills_keep_exact_review_boundaries(source, expected):
    proposal = suggest(source)
    assert len(proposal.turns) == 2
    assert tuple(turn.review_role for turn in proposal.turns) == expected
    assert tuple(turn.suggested_role for turn in proposal.turns) == ('Dialogue', 'Dialogue')
    first, second = proposal.turns
    assert first.start == 0 and first.end == second.start and second.end == len(source)
    assert first.raw + second.raw == source
    assert all(source[turn.start:turn.end] == turn.raw for turn in proposal.turns)
    assert proposal.source_sha256 == hashlib.sha256(source.encode()).hexdigest()

"""Authored plain-text dialogue challenge; exact proposal and original binding.

The frozen samples below are correction cases, not held-out human quality,
speaker identity inference, or arbitrary quotation detection.
"""
import hashlib
import unittest

from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController
from tempfile import TemporaryDirectory
from pathlib import Path


POSITIVE = (
    ('Nina asked, "Are you ready?"', 'Are you ready?', 'Nina asked,', ''),
    ('"Almost," Leo replied.', 'Almost,', '', 'Leo replied.'),
    ('"Quiet!" whispered Inez.', 'Quiet!', '', 'whispered Inez.'),
    ('Ruth murmured: "The door is open."', 'The door is open.', 'Ruth murmured:', ''),
    ('Ліда запитала: "Ти тут?"', 'Ти тут?', 'Ліда запитала:', ''),
    ('"Так", — відповів Петро.', 'Так', '', ', — відповів Петро.'),
    ('"Зачекай!" — вигукнула Оля.', 'Зачекай!', '', '— вигукнула Оля.'),
    ('Тарас мовив: "Добраніч".', 'Добраніч.', 'Тарас мовив:', ''),
    ('Nina asked, “Are you ready?”', 'Are you ready?', 'Nina asked,', ''),
    ('«Так», — відповів Петро.', 'Так', '', ', — відповів Петро.'),
)
NEGATIVE = (
    'She read "A book title".',
    '"Title" appeared on the cover.',
    'У каталозі є "Назва книги".',
    'Nina said, "One." Then "Two."',
    'Nina said, “One.” Then "Two."',
    'Nina said, "A «nested quote»."',
    'Nina said, “A "nested quote".”',
    'Nina said, "Unclosed.',
    'Nina said, "   "',
    r'Nina said, \"Escaped\".',
    '"A lone quotation."',
    'Розділ: "Назва"',
)


class PlainQuoteTests(unittest.TestCase):
    def test_explicit_report_and_narration_order(self):
        for source, spoken, before, after in POSITIVE:
            with self.subTest(source=source):
                p = suggest(source)
                self.assertEqual(p.source_sha256, hashlib.sha256(source.encode('utf-8')).hexdigest())
                self.assertEqual(len(p.turns), 1)
                turn = p.turns[0]
                self.assertEqual((turn.line, turn.start, turn.end, turn.raw), (1, 0, len(source), source))
                self.assertEqual((turn.spoken, turn.narration_before, turn.narration_after),
                                 (spoken, before, after))
                self.assertEqual(turn.suggested_role, 'Dialogue')
                expected = '\n'.join(r + ': ' + text for r, text in (
                    ('Narrator', before), ('Actor', spoken), ('Narrator', after)) if text)
                self.assertEqual(approved_script(source, p, ('Actor',)), expected)

    def test_ambiguous_titles_multiple_mixed_and_escaped_are_not_suggested(self):
        for source in NEGATIVE:
            with self.subTest(source=source):
                self.assertEqual(suggest(source).turns, ())

    def test_source_offsets_crlf_and_rejected_rows_are_exact(self):
        source = 'Nina asked, "Ready?"\r\nNina said, “One.” Then "Two."\r\n"Так", — відповів Петро.\r\n[role X voice=y]'
        p = suggest(source)
        self.assertEqual(tuple(turn.line for turn in p.turns), (1, 3))
        for turn in p.turns:
            self.assertEqual(source[turn.start:turn.end], turn.raw)
        self.assertEqual(approved_script(source, p, ('', 'Petro')),
                         'Narrator: Nina asked, "Ready?"\r\n'
                         'Narrator: Nina said, “One.” Then "Two."\r\n'
                         'Petro: Так\r\nNarrator: , — відповів Петро.\r\n'
                         'Narrator: [role X voice=y]')

    def test_studio_persistence_undo_redo_and_literal_original(self):
        source = 'Nina asked, "Ready?"\n"Так", — відповів Петро.'
        with TemporaryDirectory() as root:
            root = Path(root)
            private = root / 'private'
            private.mkdir()
            c = StudioController(private_root=private)
            c.new(source)
            c.approve_dialogue_suggestions(c.dialogue_suggestions(), ('Nina', 'Petro'))
            plan = c.plan()
            path = root / 'studio.json'
            c.save(path)
            restored = StudioController(private_root=private)
            restored.open(path)
            self.assertEqual(restored.draft.source_text, source)
            self.assertEqual(restored.plan(), plan)
            self.assertTrue(restored.undo_preparation())
            self.assertEqual(restored.script, source)
            self.assertTrue(restored.redo_preparation())
            self.assertEqual(restored.plan(), plan)


if __name__ == '__main__':
    unittest.main()

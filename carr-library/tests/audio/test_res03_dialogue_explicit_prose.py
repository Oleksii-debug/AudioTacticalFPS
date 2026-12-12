"""Independent explicit-quotation and separated-label review regressions."""
import unittest
import runpy
from dataclasses import replace
from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController
from tempfile import TemporaryDirectory
from pathlib import Path

CORPUS = runpy.run_path(str(Path(__file__).with_name(
    'test_res03_dialogue_document_context.py')))['CORPUS']


class ExplicitProseTests(unittest.TestCase):
    def test_existing_frozen_corpus_including_previously_missed_rows(self):
        for name, language, source, gold, _ in CORPUS:
            with self.subTest(case=name, language=language):
                proposal = suggest(source)
                self.assertEqual(tuple(t.line for t in proposal.turns), gold)
                for turn in proposal.turns:
                    self.assertEqual(source[turn.start:turn.end], turn.raw)

    def test_unseen_explicit_clauses_and_literal_attribution(self):
        samples = (
            ('Lena whispered, “Stay here.”', 'Stay here.', 'Lena whispered,', ''),
            ('“Not yet!” Pavel exclaimed.', 'Not yet!', '', 'Pavel exclaimed.'),
            ('Олена мовила: «Тихіше».', 'Тихіше.', 'Олена мовила:', ''),
            ('«Ходімо», — прошепотіла Ірина.', 'Ходімо', '', ', — прошепотіла Ірина.'),
        )
        for source, spoken, before, after in samples:
            with self.subTest(source=source):
                proposal = suggest(source)
                self.assertEqual(len(proposal.turns), 1)
                turn = proposal.turns[0]
                self.assertEqual((turn.spoken, turn.narration_before, turn.narration_after),
                                 (spoken, before, after))
                self.assertEqual(turn.suggested_role, 'Dialogue')
                expected = '\n'.join(r + ': ' + t for r, t in (
                    ('Narrator', before), ('Actor', spoken), ('Narrator', after)) if t)
                self.assertEqual(approved_script(source, proposal, ('Actor',)), expected)

    def test_ambiguous_titles_multiple_quotes_and_incomplete_quotes_are_not_guessed(self):
        for source in (
            'She read “The Lantern”.',
            'У каталозі є «Велика книга».',
            '“Title” appeared in the catalogue.',
            'Mara said, “One.” Then “Two.”',
            'Mara said, “The «title» was strange.”',
            'Марта сказала: «Не завершено',
            '“A lone quotation.”',
            'Author: Dana Reed.\nAn illustration.\nPublisher: River Press.',
        ):
            with self.subTest(source=source):
                self.assertFalse(suggest(source).turns)

    def test_rejection_preserves_full_literal_row_and_crlf(self):
        source = 'Lena said, “Stay.”\r\n«Так», — відповіла Олена.\r\n[role X voice=y]'
        p = suggest(source)
        self.assertEqual(approved_script(source, p, ('', 'Oлена')),
                         'Narrator: Lena said, “Stay.”\r\nOлена: Так\r\n'
                         'Narrator: , — відповіла Олена.\r\nNarrator: [role X voice=y]')

    def test_forged_attribution_is_rejected(self):
        source = 'Lena said, “Stay.”'
        p = suggest(source)
        forged = replace(p, turns=(replace(p.turns[0], narration_before='Invented'),))
        with self.assertRaises(ValueError):
            approved_script(source, forged, ('Actor',))

    def test_separated_roles_still_require_corroboration(self):
        self.assertFalse(suggest('Nora: Ready.\nOrdinary text.').turns)
        self.assertFalse(suggest('Nora: Ready\nThe lights went down.\nMax: Go').turns)
        self.assertEqual(tuple(t.line for t in suggest(
            'Nora: Ready?\nThe lights went down.\nMax: Go!').turns), (1, 3))

    def test_controller_save_restore_and_undo_preserve_original(self):
        source = 'Lena said, “Stay.”\n«Так», — відповіла Олена.'
        with TemporaryDirectory() as root:
            root = Path(root)
            private = root / 'private'
            private.mkdir()
            c = StudioController(private_root=private)
            c.new(source)
            c.approve_dialogue_suggestions(c.dialogue_suggestions(), ('Lena', 'Olena'))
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


    def test_explicit_title_reporting_and_single_quoted_contractions(self):
        for source, spoken, narration in (
            ('“Are you ready?” asked the Captain.', 'Are you ready?', 'asked the Captain.'),
            ('“Wait!” the Doctor insisted.', 'Wait!', 'the Doctor insisted.'),
            ("'I can't stay!' said Nora.", "I can't stay!", 'said Nora.'),
            ("'Good morning.' replied Mark.", 'Good morning.', 'replied Mark.'),
        ):
            with self.subTest(source=source):
                p = suggest(source)
                self.assertEqual(len(p.turns), 1)
                turn = p.turns[0]
                self.assertEqual((turn.spoken, turn.narration_after), (spoken, narration))
                self.assertEqual(source[turn.start:turn.end], turn.raw)
                self.assertEqual(approved_script(source, p, ('Actor',)),
                                 'Actor: ' + spoken + '\nNarrator: ' + narration)

    def test_single_quote_and_title_false_positives_stay_narration(self):
        for source in (
            "Nora's book was 'Winter'.",
            "'An isolated quotation.'",
            "'Title A.'\n'Title B.'",
            '“Title” asked the reader.',
            "Nora said, 'One.' Then 'Two.'",
            "'Incomplete",
        ):
            with self.subTest(source=source):
                self.assertEqual(suggest(source).turns, ())
